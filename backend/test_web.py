"""Focused web integration tests; isolated PostgreSQL savepoints roll back writes."""
import unittest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app
from app.api.deps import get_db
from app.models.base import Base


class WebTests(unittest.TestCase):
    def setUp(self):
        from app.core.database import engine
        from sqlalchemy.orm import Session
        self.connection = engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection, join_transaction_mode='create_savepoint')
        def db():
            yield self.db
        app.dependency_overrides[get_db] = db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def signup(self, email='one@example.com'):
        return self.client.post('/api/auth/signup', json=dict(email=email, password='long-password123', address='123 Main Road', diet='nonveg', allergens=[], city='Bengaluru', budget=500))

    def test_cart_routes_menu_and_order_history(self):
        data = self.signup().json()
        h = {'Authorization': 'Bearer ' + data['token']}
        menu = self.client.get('/api/restaurants/R001/menu', headers=h)
        self.assertEqual(menu.status_code, 200, menu.text)
        self.assertIn('eligible_for_user', menu.json()['dishes'][0])
        self.assertIn('spice_level', menu.json()['dishes'][0])
        self.assertEqual(self.client.post('/api/cart/items', headers=h, json={'dish_id':'D0001','quantity':2}).status_code, 200)
        edited = self.client.put('/api/cart/items/D0001', headers=h, json={'quantity':3})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(self.client.get('/api/cart', headers=h).json()['items'][0]['quantity'], 3)
        self.assertEqual(self.client.delete('/api/cart/items/D0001?quantity=1', headers=h).status_code, 200)
        self.assertEqual(self.client.get('/api/cart', headers=h).json()['items'][0]['quantity'], 2)
        self.assertEqual(self.client.delete('/api/cart', headers=h).status_code, 200)
        self.assertEqual(self.client.get('/api/cart', headers=h).json()['items'], [])
        self.assertEqual(self.client.get('/api/orders', headers=h).json(), [])

    def test_chat_sse_auth_and_failure_contract(self):
        from unittest.mock import AsyncMock, patch
        self.assertEqual(self.client.post('/api/chat', json={'message':'hi'}).status_code, 401)
        token = self.signup().json()['token']
        with patch('app.api.chat.load_tools', new=AsyncMock(side_effect=RuntimeError('offline fixture unavailable'))):
            response = self.client.post('/api/chat', headers={'Authorization':'Bearer '+token}, json={'message':'hi'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('text/event-stream', response.headers['content-type'])
        import json
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
        self.assertTrue(any(event['type'] == 'error' for event in events))
        self.assertEqual(events[-1]['type'], 'done')
        conversation_id = events[-1]['conversation_id']
        other = self.signup('other@example.com').json()['token']
        forbidden = self.client.post('/api/chat', headers={'Authorization':'Bearer '+other}, json={'message':'hello', 'conversation_id':conversation_id})
        self.assertEqual(forbidden.status_code, 404)

    def test_mcp_profile_and_legacy_token_resolution(self):
        from app.api.auth import resolve_user
        from app.models import User
        from sqlalchemy import select
        from unittest.mock import patch
        import asyncio
        from mcp_server import server
        from contextlib import contextmanager
        result = self.signup().json()
        user = self.db.scalar(select(User).where(User.email == 'one@example.com'))
        self.assertIsNone(resolve_user(self.db, user.id))
        self.assertEqual(resolve_user(self.db, result['token']).id, user.id)
        @contextmanager
        def db_context():
            yield self.db
        context = server.current_user_token.set(result['token'])
        try:
            with patch.object(server, 'SessionLocal', db_context):
                actual = asyncio.run(server.get_profile())
            self.assertEqual(actual['allergens'], [])
            self.assertEqual(actual['address'], '123 Main Road')
        finally:
            server.current_user_token.reset(context)
        legacy = self.client.post('/api/eval/token', json={'diet':'veg','city':'Bengaluru'}).json()
        self.assertEqual(resolve_user(self.db, legacy['token']).id, legacy['user_id'])

    def test_encoded_mcp_error_is_not_success(self):
        from agent.main import checked_payload
        for value in ({'isError': True, 'content': [{'text':'denied'}]},
                      [{'type':'text', 'text':'Error executing tool add_to_cart: denied'}],
                      {'error':'denied'}):
            with self.assertRaises(ValueError):
                checked_payload(value)

    def test_expired_sessions_and_profile_invalidates_preview(self):
        from datetime import datetime, timedelta, timezone
        from app.api.auth import token_digest
        from app.models.commerce import AuthSession
        data = self.signup().json()
        h = {'Authorization': 'Bearer ' + data['token']}
        self.client.post('/api/cart/items', headers=h, json={'dish_id':'D0001','quantity':1}).raise_for_status()
        preview = self.client.post('/api/orders/preview', headers=h, json={'delivery_address':'123 Main Road'}).json()
        self.client.patch('/api/profile', headers=h, json={'diet':'jain'}).raise_for_status()
        self.assertEqual(self.client.post('/api/orders/place', headers=h, json={'confirmation_id':preview['confirmation_id']}).status_code, 400)
        session = self.db.get(AuthSession, token_digest(data['token']))
        self.assertNotEqual(session.token_hash, data['token'])
        session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(self.client.get('/api/profile', headers=h).status_code, 401)

    def test_sse_preview_stops_and_pending_edit_reaches_agent(self):
        # Only generation/MCP transport is an offline fixture; real commerce persists
        # preview/cart state and the HTTP streaming controller must stop iteration.
        import json
        from unittest.mock import patch, AsyncMock
        from app.api import chat as module
        from app.services import commerce
        from app.models import User
        from sqlalchemy import select
        data = self.signup().json()
        h = {'Authorization':'Bearer '+data['token']}
        user = self.db.scalar(select(User).where(User.email == 'one@example.com'))
        commerce.add_to_cart(self.db, user, 'D0001', 1)
        test = self
        class CartTool:
            name = 'view_cart'
            async def ainvoke(self, arguments):
                return commerce.view_cart(test.db, user)
        class OfflineGeneration:
            advanced_past_preview = False
            def __init__(self, state):
                self.state = state
            async def astream_events(self, *args, **kwargs):
                preview = commerce.preview_order(test.db,user,'123 Main Road')
                self.state.update(confirmation_id=preview['confirmation_id'],awaiting_confirmation=True)
                yield {'event':'on_tool_end','name':'preview_order','data':{'output':preview}}
                self.advanced_past_preview = True
                raise AssertionError('Stream continued after preview')
        generations = []
        def offline_build(tools,state,provider=None):
            instance = OfflineGeneration(state)
            generations.append(instance)
            return instance
        with patch.object(module,'load_tools',new=AsyncMock(return_value=[CartTool()])), patch.object(module,'build_agent',side_effect=offline_build):
            first = self.client.post('/api/chat',headers=h,json={'message':'preview the order'})
            events = [json.loads(line[6:]) for line in first.text.splitlines() if line.startswith('data: ')]
            self.assertFalse(any(e['type']=='error' for e in events),first.text)
            cid = events[-1]['conversation_id']
            old = module.conversations[(user.id,cid)].order_state['confirmation_id']
            edited = self.client.post('/api/chat',headers=h,json={'message':'change address to 456 Another Road','conversation_id':cid})
            self.assertEqual(edited.status_code,200,edited.text)
            self.assertEqual(len(generations),2)
            self.assertNotEqual(module.conversations[(user.id,cid)].order_state['confirmation_id'],old)
            self.assertTrue(all(not item.advanced_past_preview for item in generations))

    def test_signup_login_profile_isolation(self):
        response = self.signup()
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        headers = {'Authorization': 'Bearer ' + data['token']}
        self.assertEqual(data['profile']['email'], 'one@example.com')
        self.assertEqual(self.client.post('/api/auth/login', json={'email':'one@example.com','password':'wrong'}).status_code, 401)
        login = self.client.post('/api/auth/login', json={'email':'ONE@example.com','password':'long-password123'})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertNotEqual(login.json()['token'], data['token'])
        self.assertEqual(self.client.patch('/api/profile', headers=headers, json={'address':'456 New Road'}).json()['address'], '456 New Road')
        other = self.signup('other@example.com').json()
        self.assertEqual(self.client.get('/api/profile', headers={'Authorization':'Bearer '+other['token']}).json()['address'], '123 Main Road')
        self.assertEqual(self.client.get('/api/profile').status_code, 401)


if __name__ == '__main__':
    unittest.main()
