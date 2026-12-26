"""Small shared per-process request budgets for the single-worker public demo.

Not a distributed/per-user abuse-control system. No forwarded IP headers are trusted.
"""
from collections import deque
from math import ceil
import time
from starlette.responses import JSONResponse


class DemoRateLimitMiddleware:
    def __init__(self, app, chat_rpm=20, auth_rpm=60, clock=time.monotonic):
        if chat_rpm <= 0 or auth_rpm <= 0:
            raise ValueError('Demo request budgets must be positive')
        self.app, self.clock = app, clock
        self.limits = {'chat': chat_rpm, 'account': auth_rpm}
        self.buckets = {'chat': deque(), 'account': deque()}

    async def __call__(self, scope, receive, send):
        group = None
        if scope['type'] == 'http' and scope.get('method') == 'POST':
            if scope.get('path') == '/api/chat':
                group = 'chat'
            elif scope.get('path') in {'/api/eval/token', '/api/auth/signup', '/api/auth/login'}:
                group = 'account'
        if group:
            now = self.clock()
            bucket = self.buckets[group]
            while bucket and bucket[0] <= now - 60:
                bucket.popleft()
            if len(bucket) >= self.limits[group]:
                retry = max(1, ceil(60 - (now - bucket[0])))
                response = JSONResponse({'detail': 'Shared demo request limit reached. Retry shortly.'},
                    status_code=429, headers={'Retry-After': str(retry)})
                await response(scope, receive, send)
                return
            # No await before reservation: atomic within this single event loop.
            bucket.append(now)
        await self.app(scope, receive, send)
