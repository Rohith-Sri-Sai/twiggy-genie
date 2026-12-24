"""Offline request-budget checks; no provider calls, DB users or API keys."""
import importlib.util
import unittest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient


class DemoRateLimitTests(unittest.TestCase):
    def client(self, now, chat=2, auth=2):
        self.assertIsNotNone(importlib.util.find_spec('app.core.rate_limit'))
        from app.core.rate_limit import DemoRateLimitMiddleware
        async def endpoint(request):
            return PlainTextResponse('ok')
        app = Starlette(routes=[Route(path, endpoint, methods=['GET', 'POST']) for path in
            ('/api/chat', '/api/eval/token', '/api/auth/login', '/health')])
        return TestClient(DemoRateLimitMiddleware(app, chat_rpm=chat, auth_rpm=auth, clock=lambda: now[0]))

    def test_chat_limit_has_retry_after_without_limiting_health(self):
        with self.client([0]) as client:
            for _ in range(3):
                self.assertEqual(client.get('/health').status_code, 200)
            self.assertEqual(client.post('/api/chat').status_code, 200)
            self.assertEqual(client.post('/api/chat').status_code, 200)
            response = client.post('/api/chat')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers['retry-after'], '60')

    def test_window_expires_without_waiting_in_real_time(self):
        now = [0]
        with self.client(now, chat=1) as client:
            self.assertEqual(client.post('/api/chat').status_code, 200)
            self.assertEqual(client.post('/api/chat').status_code, 429)
            now[0] = 61
            self.assertEqual(client.post('/api/chat').status_code, 200)

    def test_account_endpoints_share_a_separate_budget(self):
        with self.client([0], chat=1, auth=1) as client:
            self.assertEqual(client.post('/api/eval/token').status_code, 200)
            self.assertEqual(client.post('/api/auth/login').status_code, 429)
            self.assertEqual(client.post('/api/chat').status_code, 200)


if __name__ == '__main__':
    unittest.main()
