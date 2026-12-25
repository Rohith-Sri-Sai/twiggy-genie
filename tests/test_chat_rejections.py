"""Regression for cross-restaurant dessert rejection and empty agent replies."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.main import app
from app.api import chat
from app.api.deps import get_current_user


class ChatRejectionTests(unittest.TestCase):
    def setUp(self):
        self.user = SimpleNamespace(id='cart-rejection-fixture', email=None,
            address='Demo Road Bengaluru',diet='veg',allergens=[],city='Bengaluru',budget=500)
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = TestClient(app)
        self.cart = {'items':[{'dish_id':'D1812','name':'Chole Bhature (Regular)',
                     'quantity':1,'unit_price':272,'line_total':272}],
                     'total':272,'within_budget':True,'budget':500}

    def tearDown(self):
        app.dependency_overrides.clear()
        chat.conversations.clear()

    def run_generation(self, items):
        class OfflineGeneration:
            async def astream_events(self, *args, **kwargs):
                for item in items:
                    yield item
        tool = SimpleNamespace(name='view_cart',ainvoke=AsyncMock(return_value=self.cart))
        with patch.object(chat,'load_tools',new=AsyncMock(return_value=[tool])), \
             patch.object(chat,'build_agent',return_value=OfflineGeneration()), \
             patch.object(chat,'configured_providers',return_value={'gemini':True,'groq':True}):
            response = self.client.post('/api/chat',headers={'Authorization':'Bearer offline-fixture'},
                json={'provider':'gemini','message':'add dessert from biryani express31 to my cart'})
        self.assertEqual(response.status_code,200,response.text)
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
        return events

    def test_cross_restaurant_rejection_explained_and_cart_preserved(self):
        events = self.run_generation([{'event':'on_tool_end','name':'add_to_cart','data':{
            'output':'Error executing tool add_to_cart: 400: Your cart contains items from another restaurant. Clear it first.'}}])
        text = ''.join(e['text'] for e in events if e['type']=='token')
        self.assertIn('one restaurant',text.lower())
        self.assertIn('nothing has been cleared',text.lower())
        self.assertFalse(any(e['type']=='error' for e in events))
        carts = [e['cart'] for e in events if e['type']=='cart']
        self.assertEqual(carts[-1],self.cart)
        state = next(iter(chat.conversations.values()))
        self.assertFalse(state.order_state['awaiting_confirmation'])
        self.assertEqual(state.history[-1]['content'],text)

    def test_empty_generation_returns_no_success_claim_and_real_cart_total(self):
        events = self.run_generation([])
        text = ''.join(e['text'] for e in events if e['type']=='token')
        self.assertIn('272',text)
        self.assertIn('couldn’t complete',text.lower())
        self.assertNotIn('added',text.lower())

    def test_unknown_mcp_errors_still_fail_without_exposing_details(self):
        events = self.run_generation([{'event':'on_tool_end','name':'add_to_cart','data':{
            'output':'Error executing tool add_to_cart: secret-fixture-credential'}}])
        errors = [e for e in events if e['type']=='error']
        self.assertTrue(errors)
        self.assertNotIn('secret-fixture-credential',errors[0]['message'])
