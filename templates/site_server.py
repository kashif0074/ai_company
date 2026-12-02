import json, re, sqlite3, datetime, pathlib
from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

HERE = pathlib.Path(__file__).parent
DB = HERE / 'site.db'
SITE = json.loads((HERE / 'site.json').read_text(encoding='utf-8'))
FORMS = {f['name']: f for f in SITE.get('forms', [])}
PAGES = {p['slug'] for p in SITE.get('pages', [])}
EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
TEL = re.compile(r'^[0-9+\-\s()]{7,20}$')

app = FastAPI(title='Site API')


def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute('create table if not exists submissions '
                '(id integer primary key autoincrement, form text, data text, created text)')
    return con


def clean(form, body):
    out = {}
    for f in form.get('fields', []):
        name, label = f['name'], f.get('label', f['name'])
        value = body.get(name)
        if value is None or not str(value).strip():
            if f.get('required'):
                raise HTTPException(400, label + ' is required')
            continue
        value = str(value).strip()
        kind = f.get('type', 'text')
        if len(value) > (1000 if kind == 'textarea' else 200):
            raise HTTPException(400, label + ' is too long')
        if kind == 'email' and not EMAIL.match(value):
            raise HTTPException(400, label + ' must be a valid email address')
        if kind == 'tel' and not TEL.match(value):
            raise HTTPException(400, label + ' must be a valid phone number')
        if kind == 'date':
            try:
                d = datetime.date.fromisoformat(value)
            except ValueError:
                raise HTTPException(400, label + ' must be a valid date')
            if d < datetime.date.today():
                raise HTTPException(400, label + ' cannot be in the past')
        if kind == 'number':
            try:
                n = float(value)
            except ValueError:
                raise HTTPException(400, label + ' must be a number')
            if 'min' in f and n < f['min']:
                raise HTTPException(400, label + ' must be at least ' + str(f['min']))
            if 'max' in f and n > f['max']:
                raise HTTPException(400, label + ' must be at most ' + str(f['max']))
        if kind == 'select' and value not in f.get('options', []):
            raise HTTPException(400, 'Please choose a valid option for ' + label)
        out[name] = value
    return out


def send(name):
    return FileResponse(HERE / name)


@app.get('/api/site')
def site():
    return SITE


@app.post('/api/forms/{name}', status_code=201)
def submit(name: str, body: Dict[str, Any]):
    form = FORMS.get(name)
    if not form:
        raise HTTPException(404, 'Unknown form')
    data = clean(form, body)
    con = connect()
    cur = con.execute('insert into submissions (form, data, created) values (?,?,?)',
                      (name, json.dumps(data, ensure_ascii=False),
                       datetime.datetime.now().isoformat()))
    con.commit()
    con.close()
    return {'id': cur.lastrowid, 'message': form.get('success', 'Thank you!')}


@app.get('/api/submissions')
def submissions():
    con = connect()
    rows = [{'id': r['id'], 'form': r['form'], 'data': json.loads(r['data']),
             'created': r['created']}
            for r in con.execute('select * from submissions order by id desc')]
    con.close()
    return rows


@app.delete('/api/submissions/{sid}')
def delete_submission(sid: int):
    con = connect()
    cur = con.execute('delete from submissions where id=?', (sid,))
    con.commit()
    con.close()
    if cur.rowcount == 0:
        raise HTTPException(404, 'Not found')
    return {'message': 'Deleted'}


@app.get('/style.css')
def style_css():
    return send('style.css')


@app.get('/theme.css')
def theme_css():
    return send('theme.css')


@app.get('/site.js')
def site_js():
    return send('site.js')


@app.get('/admin')
def admin_page():
    return send('admin.html')


@app.get('/')
def home():
    return send('index.html')


@app.get('/{slug}')
def page(slug: str):
    if slug not in PAGES:
        raise HTTPException(404, 'Page not found')
    return send(slug + '.html')