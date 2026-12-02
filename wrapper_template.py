import os, sys, base64, secrets, asyncio
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

USER = os.environ.get('ADMIN_USER', '')
PASS = os.environ.get('ADMIN_PASS', '')
if not USER or len(PASS) < 10:
    sys.exit('Set ADMIN_USER and ADMIN_PASS (at least 10 characters) before starting.')

from server import app

DOCS = ('/docs', '/redoc', '/openapi.json')


class AdminAuth(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        p = request.url.path
        protected = (p == '/admin' or p.startswith('/admin/') or p in DOCS
                     or p.startswith('/api/submissions')
                     or (p.startswith('/bookings') and request.method in ('GET', 'DELETE')))
        if protected:
            ok = False
            h = request.headers.get('authorization', '')
            if h.startswith('Basic '):
                try:
                    u, _, pw = base64.b64decode(h[6:]).decode().partition(':')
                    ok = (secrets.compare_digest(u.encode(), USER.encode()) and
                          secrets.compare_digest(pw.encode(), PASS.encode()))
                except Exception:
                    ok = False
            if not ok:
                await asyncio.sleep(1)
                return Response('Login required', status_code=401,
                                headers={'WWW-Authenticate': 'Basic realm="admin"'})
        return await call_next(request)


app.add_middleware(AdminAuth)