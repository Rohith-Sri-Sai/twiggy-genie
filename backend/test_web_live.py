"""Opt-in live MCP/Groq HTTP smoke. Deletes only its newly created account."""
import json
import secrets
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, func
from app.main import app
from app.api.chat import conversations
from app.core.database import SessionLocal
from app.models import User, Cart, CartItem, Order, OrderItem, OrderConfirmation
from app.models.commerce import AuthSession


def main():
    client = TestClient(app)
    email = 'web-smoke-' + secrets.token_hex(6) + '@example.com'
    created = client.post('/api/auth/signup', json=dict(email=email, password=secrets.token_urlsafe(24),
        address='RGIPT Bengaluru Main Road', diet='veg', allergens=['egg'], city='Bengaluru', budget=3000))
    created.raise_for_status()
    headers = {'Authorization': 'Bearer ' + created.json()['token']}
    with SessionLocal() as db:
        user_id = db.scalar(select(User.id).where(User.email == email))
    try:
        def turn(message, cid=None):
            response = client.post('/api/chat', headers=headers, json={'message':message, **({'conversation_id':cid} if cid else {})})
            response.raise_for_status()
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
            print(json.dumps({'message':message, 'events':events}, ensure_ascii=True))
            assert events[-1]['type'] == 'done'
            return events[-1]['conversation_id'], events
        cid, events = turn('Please show my current cart using the tool.')
        # Verify deterministic direct Python approvals over real MCP and persisted orders.
        client.post('/api/cart/items', headers=headers, json={'dish_id':'D0001','quantity':6}).raise_for_status()
        preview = client.post('/api/orders/preview', headers=headers, json={'delivery_address':'RGIPT Bengaluru Main Road'})
        preview.raise_for_status()
        state = conversations[(user_id,cid)]
        state.cart_signature = ''
        state.order_state.update(confirmation_id=preview.json()['confirmation_id'], awaiting_confirmation=True)
        cid, first = turn('yes',cid)
        with SessionLocal() as db:
            count = db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))
        assert count == 0, 'First high-value approval placed an order!'
        assert state.order_state['awaiting_confirmation']
        cid, second = turn('yes',cid)
        assert any(event['type']=='order' for event in second), 'No order readback after second approval'
        with SessionLocal() as db:
            count = db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))
        assert count == 1
        print('LIVE VERIFIED: high-value first approval=0 orders; second=1 order; cart and order readbacks emitted')
        turn('egg fried rice please',cid)
    finally:
        with SessionLocal() as db:
            orders = select(Order.id).where(Order.user_id == user_id)
            carts = select(Cart.id).where(Cart.user_id == user_id)
            db.execute(delete(OrderItem).where(OrderItem.order_id.in_(orders)))
            db.execute(delete(OrderConfirmation).where(OrderConfirmation.user_id == user_id))
            db.execute(delete(Order).where(Order.user_id == user_id))
            db.execute(delete(CartItem).where(CartItem.cart_id.in_(carts)))
            db.execute(delete(Cart).where(Cart.user_id == user_id))
            db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
            assert db.get(User,user_id) is None
        print('LIVE CLEANUP VERIFIED')


if __name__ == '__main__':
    main()
