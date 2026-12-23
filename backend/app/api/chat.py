"""Authenticated HTTP transport for the existing Groq + MCP agent.

Single-process, bounded conversational memory. Placement is Python-only.
"""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import json
import secrets
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from app.api.deps import bearer_scheme, get_current_user
from app.api.auth import profile
from app.schemas.web import ChatRequest
from agent.main import (MCP_URL, MultiServerMCPClient, build_agent, handle_order_approval,
                        is_explicit_yes, is_explicit_no, reset_pending_order,
                        output_text, parse_payload, checked_payload)

router = APIRouter(prefix='/api')
MAX_SESSIONS = 256
MAX_PER_USER = 8
TTL_SECONDS = 3600


@dataclass
class Conversation:
    user_id: str
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    history: list = field(default_factory=list)
    order_state: dict = field(default_factory=lambda: dict(confirmation_id=None,
        awaiting_confirmation=False, approvals_received=0, approvals_required=1))
    touched: float = field(default_factory=time.monotonic)
    profile_signature: str = ''
    cart_signature: str = ''
    active: bool = False


conversations: OrderedDict[tuple[str, str], Conversation] = OrderedDict()


def get_conversation(user_id, conversation_id):
    now = time.monotonic()
    for key, value in list(conversations.items()):
        if not value.active and now - value.touched > TTL_SECONDS:
            del conversations[key]
    if conversation_id:
        value = conversations.get((user_id, conversation_id))
        if value is None:
            raise HTTPException(404, 'Conversation not found or expired')
        return conversation_id, value
    own_all = [key for key in conversations if key[0] == user_id]
    own = [key for key in own_all if not conversations[key].active]
    if len(own_all) >= MAX_PER_USER:
        if not own:
            raise HTTPException(429, 'Too many active conversations')
        del conversations[own[0]]
    if len(conversations) >= MAX_SESSIONS:
        victim = next((key for key, value in conversations.items() if not value.active), None)
        if victim is None:
            raise HTTPException(503, 'Chat capacity reached; retry shortly')
        del conversations[victim]
    conversation_id = secrets.token_hex(16)
    value = Conversation(user_id)
    conversations[(user_id, conversation_id)] = value
    return conversation_id, value


async def load_tools(token):
    client = MultiServerMCPClient({'twiggy': {'transport': 'streamable_http',
        'url': MCP_URL, 'headers': {'Authorization': f'Bearer {token}'}}})
    return await client.get_tools()


def event(kind, **payload):
    return 'data: ' + json.dumps({'type': kind, **payload}, ensure_ascii=False, default=str) + '\n\n'


def safe_error(exc):
    # Do not send exception strings: HTTP/client errors can embed auth headers.
    name = type(exc).__name__.lower()
    if 'ratelimit' in name or 'quota' in name:
        return 'The model provider quota or rate limit was reached. Please retry later.'
    if 'authentication' in name:
        return 'The model provider credentials are missing or invalid. Check server configuration.'
    return f'Agent request failed ({type(exc).__name__}). Check MCP/model availability and server configuration; no success is assumed.'


@router.post('/chat')
async def chat(request: ChatRequest, http_request: Request,
               user=Depends(get_current_user), credentials=Depends(bearer_scheme)):
    conversation_id, session = get_conversation(user.id, request.conversation_id)
    # Reject overlap instead of queueing unbounded work. Different users remain independent.
    if session.active:
        raise HTTPException(409, 'A turn is already running for this conversation')
    session.active = True
    current_profile = json.dumps(profile(user), sort_keys=True)
    if session.profile_signature and session.profile_signature != current_profile:
        reset_pending_order(session.order_state)
    session.profile_signature = current_profile

    async def generate():
        response_text = ''
        try:
            async with session.lock:
                async with asyncio.timeout(120):
                    tools = await load_tools(credentials.credentials)
                    tool_map = {tool.name: tool for tool in tools}
                    current_cart = checked_payload(await tool_map['view_cart'].ainvoke({}))
                    signature = json.dumps(current_cart, sort_keys=True, default=str)
                    if session.cart_signature and session.cart_signature != signature:
                        reset_pending_order(session.order_state)
                    if session.order_state['awaiting_confirmation'] and (is_explicit_yes(request.message) or is_explicit_no(request.message)):
                        # Wrap only for traces; the shared Python handler retains full authority.
                        class PlacementTrace:
                            result = None
                            async def ainvoke(self, arguments):
                                self.result = await tool_map['place_order'].ainvoke(arguments)
                                return self.result
                        placement = PlacementTrace()
                        if is_explicit_yes(request.message):
                            yield event('tool_start', name='place_order', input={'confirmation_id':session.order_state['confirmation_id']})
                        response_text = await handle_order_approval(session.order_state, placement, request.message)
                        if placement.result is not None:
                            payload = parse_payload(placement.result)
                            yield event('tool_end', name='place_order', output=payload)
                            if isinstance(payload, dict) and payload.get('order_id'):
                                order = parse_payload(await tool_map['track_order'].ainvoke({'order_id':payload['order_id']}))
                                yield event('order', order=order)
                        yield event('token', text=response_text)
                    else:
                        # Any non-approval message can edit the cart/address; old preview cannot authorize it.
                        if session.order_state['awaiting_confirmation']:
                            reset_pending_order(session.order_state)
                        agent = build_agent(tools, session.order_state)
                        messages = session.history[-6:] + [{'role':'user', 'content':request.message}]
                        stream = agent.astream_events({'messages': messages}, version='v2', config={'recursion_limit':24})
                        try:
                            async for item in stream:
                                if await http_request.is_disconnected():
                                    return
                                kind, name, data = item['event'], item.get('name',''), item.get('data',{})
                                if kind == 'on_chat_model_stream':
                                    chunk = data.get('chunk')
                                    content = getattr(chunk, 'content', '')
                                    if content:
                                        text = content if isinstance(content, str) else ''.join(block.get('text','') for block in content if isinstance(block,dict))
                                        if text:
                                            response_text += text
                                            yield event('token', text=text)
                                elif kind == 'on_tool_start':
                                    yield event('tool_start', name=name, input=data.get('input',{}))
                                elif kind == 'on_tool_end':
                                    payload = parse_payload(data.get('output'))
                                    yield event('tool_end', name=name, output=payload)
                                    checked_payload(data.get('output'))
                                    if name in {'add_to_cart','set_cart_quantity','remove_from_cart','clear_cart','view_cart'}:
                                        cart = checked_payload(await tool_map['view_cart'].ainvoke({}))
                                        yield event('cart', cart=cart)
                                    if name == 'preview_order' and session.order_state['awaiting_confirmation']:
                                        # End execution at the preview. Never resume the model to act on it.
                                        text = '\nOrder preview:\n' + output_text(payload) + "\nSay yes to place this order, or tell me what to change."
                                        response_text += text
                                        yield event('token', text=text)
                                        break
                        finally:
                            await stream.aclose()
                    cart = checked_payload(await tool_map['view_cart'].ainvoke({}))
                    session.cart_signature = json.dumps(cart, sort_keys=True, default=str)
                    yield event('cart', cart=cart)
                    session.history = (session.history + [{'role':'user','content':request.message},
                        {'role':'assistant','content':response_text[-12000:]}])[-6:]
        except asyncio.CancelledError:
            reset_pending_order(session.order_state)
            raise
        except Exception as exc:
            reset_pending_order(session.order_state)
            yield event('error', message=safe_error(exc))
        finally:
            session.active = False
            session.touched = time.monotonic()
        yield event('done', conversation_id=conversation_id)

    return StreamingResponse(generate(), media_type='text/event-stream', headers={
        'Cache-Control':'no-cache, no-store', 'X-Accel-Buffering':'no'})
