"""Core of the generated site: database, validation, accounts and access rules.

This file is the same for every generated website. The website-specific parts
(entities, fields, access rules, seed data) come from spec.json.
"""
import os, re, json, math, sqlite3, hashlib, secrets, datetime, pathlib, threading

HERE = pathlib.Path(__file__).parent
SPEC = json.loads((HERE / 'spec.json').read_text(encoding='utf-8'))
DB_PATH = os.environ.get('SITE_DB') or str(HERE / 'site.db')
ENTITIES = {e['name']: e for e in SPEC.get('entities', [])}
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
TEL_RE = re.compile(r'^[0-9+\-\s()]{7,20}$')
URL_RE = re.compile(r'^(https?://|/)\S*$')
SESSION_DAYS = 7
CUSTOM_ERROR = ''
# Internal admin identity for trusted lookups inside custom.py (for example tracking an order by id and phone).
SYSTEM = {'id': 0, 'email': 'system@internal', 'name': 'System', 'role': 'admin'}
LOCK = threading.Lock()


class ValidationError(Exception):
    pass


class ConflictError(Exception):
    pass


class NotFound(Exception):
    pass


class Unauthorized(Exception):
    pass


class Forbidden(Exception):
    pass


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 120000).hex()


def init_db():
    con = db()
    con.execute('create table if not exists users (id integer primary key autoincrement, '
                'email text unique, name text, role text, salt text, pw text, created text)')
    con.execute('create table if not exists sessions (token text primary key, user_id integer, created text)')
    con.execute('create table if not exists records (id integer primary key autoincrement, '
                'entity text, owner integer, data text, created text, updated text)')
    con.execute('create index if not exists idx_records_entity on records(entity)')
    con.commit()

    email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
    password = os.environ.get('ADMIN_PASSWORD', '')
    if email and len(password) >= 8:
        salt = secrets.token_hex(16)
        row = con.execute('select id from users where email=?', (email,)).fetchone()
        if row:
            con.execute('update users set role=?, salt=?, pw=? where id=?',
                        ('admin', salt, hash_pw(password, salt), row['id']))
        else:
            con.execute('insert into users (email, name, role, salt, pw, created) values (?,?,?,?,?,?)',
                        (email, 'Admin', 'admin', salt, hash_pw(password, salt), now()))
        con.commit()

    for name, ent in ENTITIES.items():
        count = con.execute('select count(*) c from records where entity=?', (name,)).fetchone()['c']
        if count == 0:
            for rec in ent.get('seed', []):
                try:
                    data = clean(ent, rec, seeding=True)
                except ValidationError:
                    continue
                con.execute('insert into records (entity, owner, data, created, updated) values (?,?,?,?,?)',
                            (name, None, json.dumps(data, ensure_ascii=False), now(), now()))
    con.commit()
    con.close()


# ---------------------------------------------------------------- validation

def label_of(ent, name):
    for f in ent.get('fields', []):
        if f['name'] == name:
            return f.get('label', name)
    return name


def clean(ent, body, partial=False, seeding=False):
    if not isinstance(body, dict):
        raise ValidationError('Invalid data')
    out = {}
    for f in ent.get('fields', []):
        name = f['name']
        label = f.get('label', name)
        kind = f.get('type', 'text')
        present = name in body
        value = body.get(name)
        empty = value is None or (isinstance(value, str) and not value.strip())
        if partial and not present:
            continue
        if empty:
            if kind == 'boolean':
                out[name] = False
            elif f.get('required'):
                raise ValidationError(label + ' is required')
            continue
        if kind == 'boolean':
            out[name] = value if isinstance(value, bool) else str(value).lower() in ('true', '1', 'yes', 'on')
            continue
        if kind == 'number':
            if isinstance(value, bool):
                raise ValidationError(label + ' must be a number')
            try:
                num = float(value)
            except (TypeError, ValueError):
                raise ValidationError(label + ' must be a number')
            if not math.isfinite(num):
                raise ValidationError(label + ' must be a number')
            if 'min' in f and num < f['min']:
                raise ValidationError(label + ' must be at least ' + str(f['min']))
            if 'max' in f and num > f['max']:
                raise ValidationError(label + ' must be at most ' + str(f['max']))
            out[name] = int(num) if num == int(num) else num
            continue
        text = str(value).strip()
        if len(text) > (4000 if kind == 'textarea' else 300):
            raise ValidationError(label + ' is too long')
        if kind == 'email' and not EMAIL_RE.match(text):
            raise ValidationError(label + ' must be a valid email address')
        if kind == 'tel' and not TEL_RE.match(text):
            raise ValidationError(label + ' must be a valid phone number')
        if kind == 'url' and not URL_RE.match(text):
            raise ValidationError(label + ' must be a valid link')
        if kind == 'date':
            try:
                day = datetime.date.fromisoformat(text)
            except ValueError:
                raise ValidationError(label + ' must be a valid date (YYYY-MM-DD)')
            if f.get('future_only') and not seeding and day < datetime.date.today():
                raise ValidationError(label + ' cannot be in the past')
        if kind == 'select' and text not in f.get('options', []):
            raise ValidationError('Please choose a valid option for ' + label)
        out[name] = text
    return out


def check_unique(con, ent, data, exclude_id=None):
    singles = [f['name'] for f in ent.get('fields', []) if f.get('unique')]
    groups = [g for g in ent.get('unique_together', []) if g]
    if not singles and not groups:
        return
    for row in con.execute('select id, data from records where entity=?', (ent['name'],)):
        if exclude_id is not None and row['id'] == exclude_id:
            continue
        old = json.loads(row['data'])

        def same(n):
            return str(old.get(n, '')).strip().lower() == str(data.get(n, '')).strip().lower()
        for n in singles:
            if n in data and same(n):
                raise ConflictError('That ' + label_of(ent, n) + ' is already taken')
        for g in groups:
            if all(n in data for n in g) and all(same(n) for n in g):
                raise ConflictError('That ' + ' and '.join(label_of(ent, n) for n in g) +
                                    ' combination is already taken')


# ------------------------------------------------------------------- access

def rule(ent, action):
    default = 'public' if action == 'read' else 'admin'
    return (ent.get('access') or {}).get(action, default)


def allow(ent, action, user):
    r = rule(ent, action)
    if r == 'public':
        return
    if user is None:
        raise Unauthorized('Please log in first')
    if r in ('auth', 'owner'):
        return
    if user['role'] != 'admin':
        raise Forbidden('Only the site admin can do this')


def own_only(ent, action, user):
    return rule(ent, action) == 'owner' and user is not None and user['role'] != 'admin'


def get_entity(name):
    ent = ENTITIES.get(name)
    if not ent:
        raise NotFound('Unknown entity: ' + str(name))
    return ent


def row_out(row):
    data = json.loads(row['data'])
    data['id'] = row['id']
    data['owner'] = row['owner']
    data['created'] = row['created']
    return data


# ------------------------------------------------------------------ records

def list_records(name, user, q='', filters=None, sort='', limit=200):
    ent = get_entity(name)
    allow(ent, 'read', user)
    restrict = own_only(ent, 'read', user)
    con = db()
    rows = con.execute('select * from records where entity=? order by id desc', (name,)).fetchall()
    con.close()
    items = [row_out(r) for r in rows if not restrict or r['owner'] == user['id']]
    if q:
        needle = q.lower()
        items = [i for i in items if any(needle in str(v).lower() for k, v in i.items()
                                         if k not in ('id', 'owner', 'created'))]
    for key, val in (filters or {}).items():
        items = [i for i in items if str(i.get(key, '')).lower() == str(val).lower()]
    if sort:
        key = sort.lstrip('-')

        def sort_key(i):
            v = i.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return (0, v, '')
            return (1, 0, str(v if v is not None else '').lower())
        items.sort(key=sort_key, reverse=sort.startswith('-'))
    try:
        limit = max(1, min(int(limit), 500))
    except (TypeError, ValueError):
        limit = 200
    return items[:limit]


def get_record(name, rid, user):
    ent = get_entity(name)
    allow(ent, 'read', user)
    con = db()
    row = con.execute('select * from records where id=? and entity=?', (rid, name)).fetchone()
    con.close()
    if not row or (own_only(ent, 'read', user) and row['owner'] != user['id']):
        raise NotFound('Not found')
    return row_out(row)


def create_record(name, body, user):
    ent = get_entity(name)
    allow(ent, 'create', user)
    data = clean(ent, body)
    with LOCK:
        con = db()
        try:
            check_unique(con, ent, data)
            cur = con.execute('insert into records (entity, owner, data, created, updated) values (?,?,?,?,?)',
                              (name, user['id'] if user else None,
                               json.dumps(data, ensure_ascii=False), now(), now()))
            con.commit()
            rid = cur.lastrowid
        finally:
            con.close()
    return get_record_raw(name, rid)


def get_record_raw(name, rid):
    con = db()
    row = con.execute('select * from records where id=? and entity=?', (rid, name)).fetchone()
    con.close()
    return row_out(row) if row else None


def update_record(name, rid, body, user):
    ent = get_entity(name)
    allow(ent, 'update', user)
    with LOCK:
        con = db()
        try:
            row = con.execute('select * from records where id=? and entity=?', (rid, name)).fetchone()
            if not row or (own_only(ent, 'update', user) and row['owner'] != user['id']):
                raise NotFound('Not found')
            merged = json.loads(row['data'])
            merged.update(clean(ent, body, partial=True))
            check_unique(con, ent, merged, exclude_id=rid)
            con.execute('update records set data=?, updated=? where id=?',
                        (json.dumps(merged, ensure_ascii=False), now(), rid))
            con.commit()
        finally:
            con.close()
    return get_record_raw(name, rid)


def delete_record(name, rid, user):
    ent = get_entity(name)
    allow(ent, 'delete', user)
    with LOCK:
        con = db()
        try:
            row = con.execute('select * from records where id=? and entity=?', (rid, name)).fetchone()
            if not row or (own_only(ent, 'delete', user) and row['owner'] != user['id']):
                raise NotFound('Not found')
            con.execute('delete from records where id=?', (rid,))
            con.commit()
        finally:
            con.close()
    return {'message': 'Deleted'}


# ----------------------------------------------------------------- accounts

def user_out(row):
    return {'id': row['id'], 'email': row['email'], 'name': row['name'], 'role': row['role']}


def new_session(user_id):
    token = secrets.token_urlsafe(32)
    con = db()
    con.execute('insert into sessions (token, user_id, created) values (?,?,?)', (token, user_id, now()))
    row = con.execute('select * from users where id=?', (user_id,)).fetchone()
    con.commit()
    con.close()
    return {'token': token, 'user': user_out(row)}


def register(email, password, name):
    email = (email or '').strip().lower()
    if not EMAIL_RE.match(email):
        raise ValidationError('Please enter a valid email address')
    if not isinstance(password, str) or len(password) < 8:
        raise ValidationError('Password must be at least 8 characters')
    name = (name or '').strip()[:60] or email.split('@')[0]
    salt = secrets.token_hex(16)
    with LOCK:
        con = db()
        try:
            if con.execute('select 1 from users where email=?', (email,)).fetchone():
                raise ConflictError('An account with this email already exists')
            cur = con.execute('insert into users (email, name, role, salt, pw, created) values (?,?,?,?,?,?)',
                              (email, name, 'user', salt, hash_pw(password, salt), now()))
            con.commit()
            uid = cur.lastrowid
        finally:
            con.close()
    return new_session(uid)


def login(email, password):
    email = (email or '').strip().lower()
    con = db()
    row = con.execute('select * from users where email=?', (email,)).fetchone()
    con.close()
    ok = False
    if row and isinstance(password, str):
        ok = secrets.compare_digest(hash_pw(password, row['salt']), row['pw'])
    if not ok:
        raise Unauthorized('Wrong email or password')
    return new_session(row['id'])


def user_from_token(token):
    if not token:
        return None
    con = db()
    row = con.execute('select u.*, s.created as sc from sessions s join users u on u.id = s.user_id '
                      'where s.token=?', (token,)).fetchone()
    con.close()
    if not row:
        return None
    try:
        age = datetime.datetime.now() - datetime.datetime.fromisoformat(row['sc'])
    except ValueError:
        return None
    if age > datetime.timedelta(days=SESSION_DAYS):
        return None
    return user_out(row)


def user_from_header(authorization):
    """Use this in custom endpoints: user = core.user_from_header(authorization)"""
    if authorization and authorization.lower().startswith('bearer '):
        return user_from_token(authorization[7:].strip())
    return None


def logout(token):
    if token:
        con = db()
        con.execute('delete from sessions where token=?', (token,))
        con.commit()
        con.close()


def list_users(user):
    if user is None:
        raise Unauthorized('Please log in first')
    if user['role'] != 'admin':
        raise Forbidden('Only the site admin can do this')
    con = db()
    rows = con.execute('select * from users order by id').fetchall()
    con.close()
    return [dict(user_out(r), created=r['created']) for r in rows]


def public_spec():
    ents = [{'name': e['name'], 'label': e.get('label', e['name']),
             'fields': e.get('fields', []), 'access': e.get('access', {})}
            for e in SPEC.get('entities', [])]
    return {'title': SPEC.get('title', ''), 'tagline': SPEC.get('tagline', ''),
            'currency': SPEC.get('currency', '$'), 'pages': SPEC.get('pages', []), 'entities': ents}
