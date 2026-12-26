"""Offline transport checks: no provider calls, credentials or database writes."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.main import app
from app.api.deps import get_current_user
from app.api import chat


class ChatProviderTests(unittest.TestCase):
    def setUp(self):
        self.user = SimpleNamespace(id='provider-fixture', email=None, address='Demo Road Bengaluru',
            diet='veg', allergens=[], city='Bengaluru', budget=500)
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = TestClient(app)
        self.headers = {'Authorization': 'Bearer offline-fixture'}
        self.env = patch.dict(os.environ, {'GOOGLE_API_KEY':'offline-fixture', 'GROQ_API_KEY':'offline-fixture'})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        app.dependency_overrides.clear()
        chat.conversations.clear()

    def test_available_providers_are_server_configured_not_keys(self):
        response = self.client.get('/api/chat/providers', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        providers = response.json()['providers']
        self.assertEqual({p['id'] for p in providers}, {'gemini', 'groq'})
        self.assertTrue(all(p['available'] for p in providers))
        self.assertNotIn('offline-fixture', response.text)

    def test_switch_invalidates_preview_without_replaying_a_turn(self):
        cid, session = chat.get_conversation(self.user.id, None)
        session.provider = 'gemini'
        session.order_state.update(confirmation_id='old-preview', awaiting_confirmation=True)
        session.history = [{'role':'user', 'content':'add dosa to my cart'}]
        with patch.object(chat, 'load_tools', new=AsyncMock()) as load:
            response = self.client.post('/api/chat/provider', headers=self.headers,
                json={'conversation_id':cid, 'provider':'groq'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['switched'])
        self.assertEqual(session.provider, 'groq')
        self.assertFalse(session.order_state['awaiting_confirmation'])
        self.assertIsNone(session.order_state['confirmation_id'])
        self.assertEqual(session.history[0]['content'], 'add dosa to my cart')
        load.assert_not_awaited()
        session.active = True
        self.assertEqual(self.client.post('/api/chat/provider', headers=self.headers,
            json={'conversation_id':cid,'provider':'gemini'}).status_code,409)
        self.user.id = 'another-user'
        self.assertEqual(self.client.post('/api/chat/provider', headers=self.headers,
            json={'conversation_id':cid,'provider':'gemini'}).status_code,404)

    def test_failed_turn_has_conversation_and_never_auto_falls_back(self):
        class ResourceExhausted(Exception):
            code = 429
        with patch.object(chat, 'load_tools', new=AsyncMock(side_effect=ResourceExhausted())) as load:
            response = self.client.post('/api/chat', headers=self.headers,
                json={'message':'show my cart','provider':'groq'})
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
        self.assertEqual(events[0]['type'], 'provider')
        self.assertEqual(events[-1]['provider'], 'groq')
        self.assertEqual(next(e for e in events if e['type']=='error')['code'],'provider_rate_limit')
        self.assertEqual(load.await_count, 1)
        self.assertIn((self.user.id,events[-1]['conversation_id']),chat.conversations)
        history = chat.conversations[(self.user.id,events[-1]['conversation_id'])].history
        self.assertEqual(history[-2], {'role':'user','content':'show my cart'})
        self.assertIn('interrupted',history[-1]['content'].lower())
        self.assertIn('do not repeat',history[-1]['content'].lower())

    def test_unconfigured_or_unknown_provider_cannot_change_a_session(self):
        cid, session = chat.get_conversation(self.user.id, None)
        session.provider = 'gemini'
        with patch.dict(os.environ, {'GROQ_API_KEY':''}):
            response = self.client.post('/api/chat/provider',headers=self.headers,
                json={'conversation_id':cid,'provider':'groq'})
        self.assertEqual(response.status_code,503)
        self.assertEqual(session.provider,'gemini')
        self.assertEqual(self.client.post('/api/chat/provider',headers=self.headers,
            json={'conversation_id':cid,'provider':'arbitrary-model'}).status_code,422)

    def test_provider_is_bound_to_conversation_not_global_configuration(self):
        from agent import main
        original_default = main.LLM_PROVIDER
        first_id, first = chat.get_conversation(self.user.id,None)
        _, second = chat.get_conversation(self.user.id,None)
        first.provider = second.provider = 'gemini'
        self.client.post('/api/chat/provider',headers=self.headers,
            json={'conversation_id':first_id,'provider':'groq'}).raise_for_status()
        self.assertEqual(first.provider,'groq')
        self.assertEqual(second.provider,'gemini')
        self.assertEqual(main.LLM_PROVIDER,original_default)


if __name__ == '__main__':
    unittest.main()
