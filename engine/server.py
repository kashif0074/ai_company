"""Server of the generated site. The same file is used for every website."""
import traceback
from typing import Any, Dict, Optional
from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import core

HERE = core.HERE
app = FastAPI(title=core.SPEC.get('title') or 'Site')
core.init_db()


def bearer(authorization):
    if authorization and authorization.lower().startswith('bearer '):
        return authorization[7:].strip()
    return ''


def who(authorization):
    return core.user_from_token(bearer(authorization))


def fail(status):
    def handler(request, exc):
        return JSONResponse(status_code=status, content={'detail': str(exc)})
    return handler


app.add_exception_handler(core.ValidationError, fail(400))
app.add_exception_handler(core.Unauthorized, fail(401))
app.add_exception_handler(core.Forbidden, fail(403))
app.add_exception_handler(core.NotFound, fail(404))
app.add_exception_handler(core.ConflictError, fail(409))


@app.get('/api/health')
def health():
    return {'ok': True, 'custom_error': core.CUSTOM_ERROR}


@app.get('/api/spec')
def spec():
    return core.public_spec()


# ------------------------------------------------------------------ accounts

@app.post('/api/auth/register', status_code=201)
def register(body: Dict[str, Any]):
    return core.register(body.get('email'), body.get('password'), body.get('name'))


@app.post('/api/auth/login')
def login(body: Dict[str, Any]):
    return core.login(body.get('email'), body.get('password'))


@app.get('/api/auth/me')
def me(authorization: Optional[str] = Header(None)):
    user = who(authorization)
    if user is None:
        raise core.Unauthorized('Not logged in')
    return user


@app.post('/api/auth/logout')
def logout(authorization: Optional[str] = Header(None)):
    core.logout(bearer(authorization))
    return {'message': 'Logged out'}


@app.get('/api/admin/users')
def users(authorization: Optional[str] = Header(None)):
    return core.list_users(who(authorization))


# ------------------------------------------------------------------- records

@app.get('/api/e/{entity}')
def list_items(entity: str, request: Request, q: str = '', sort: str = '', limit: int = 200,
               authorization: Optional[str] = Header(None)):
    filters = {k: v for k, v in request.query_params.items() if k not in ('q', 'sort', 'limit')}
    return core.list_records(entity, who(authorization), q, filters, sort, limit)


@app.get('/api/e/{entity}/{rid}')
def get_item(entity: str, rid: int, authorization: Optional[str] = Header(None)):
    return core.get_record(entity, rid, who(authorization))


@app.post('/api/e/{entity}', status_code=201)
def create_item(entity: str, body: Dict[str, Any], authorization: Optional[str] = Header(None)):
    return core.create_record(entity, body, who(authorization))


@app.put('/api/e/{entity}/{rid}')
def update_item(entity: str, rid: int, body: Dict[str, Any], authorization: Optional[str] = Header(None)):
    return core.update_record(entity, rid, body, who(authorization))


@app.delete('/api/e/{entity}/{rid}')
def delete_item(entity: str, rid: int, authorization: Optional[str] = Header(None)):
    return core.delete_record(entity, rid, who(authorization))


# ----------------------------------------------------- custom endpoints (optional)

try:
    import custom
    app.include_router(custom.router, prefix='/api/x')
except Exception:
    core.CUSTOM_ERROR = traceback.format_exc()[-700:]
    print('custom.py could not be loaded:\n' + core.CUSTOM_ERROR)


# --------------------------------------------------------------------- pages

(HERE / 'static').mkdir(exist_ok=True)
(HERE / 'pages').mkdir(exist_ok=True)
app.mount('/static', StaticFiles(directory=str(HERE / 'static')), name='static')
PAGE_SLUGS = {p['slug'] for p in core.SPEC.get('pages', [])}
OPTIONS = core.SPEC.get('options') or {}
ADMIN_ON = OPTIONS.get('admin_enabled', True) and not OPTIONS.get('static_mode')


@app.get('/favicon.ico')
def favicon():
    return Response(status_code=204)


@app.get('/admin')
def admin_page():
    if not ADMIN_ON:
        raise core.NotFound('Page not found')
    return FileResponse(HERE / 'admin.html')


@app.get('/account')
def account_page():
    if OPTIONS.get('static_mode'):
        raise core.NotFound('Page not found')
    return FileResponse(HERE / 'account.html')


@app.get('/')
def home():
    return FileResponse(HERE / 'pages' / 'index.html')


@app.get('/{slug}')
def page(slug: str):
    target = HERE / 'pages' / (slug + '.html')
    if slug in PAGE_SLUGS and target.exists():
        return FileResponse(target)
    raise core.NotFound('Page not found')
