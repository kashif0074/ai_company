"""QA for any generated site. Every issue is {'target': 'page:<slug>' | 'custom' | 'site', 'msg': '...'}.

- 'page:<slug>' issues go back to the Frontend Developer of that page,
- 'custom' issues go back to the Backend Developer (custom.py),
- 'site' issues are problems in the fixed engine or the spec and cannot be repaired by an agent.

Run as a script, this file performs the browser part: python -m general.tester browser <folder> <base> <token>
"""
import sys, os, re, json, time, atexit, socket, pathlib, subprocess, datetime
import urllib.request, urllib.error, urllib.parse

from general import spec as S

ROOT = pathlib.Path(__file__).resolve().parent.parent
_procs = []


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http(base, method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, raw = r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return 0, str(e)
    try:
        return status, json.loads(raw)
    except Exception:
        return status, raw


def stop_proc(proc):
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _stop_all():
    for p in _procs:
        stop_proc(p)


atexit.register(_stop_all)


def start_project(folder, email, password):
    """Starts the generated site on a free port. Returns (process, base_url, error_text)."""
    folder = pathlib.Path(folder).resolve()
    port = free_port()
    base = 'http://127.0.0.1:%d' % port
    env = dict(os.environ, ADMIN_EMAIL=email, ADMIN_PASSWORD=password, SITE_DB=str(folder / 'site.db'))
    log = open(folder / 'server.log', 'w')
    proc = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1',
                             '--port', str(port)], cwd=str(folder), env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    log.close()
    _procs.append(proc)
    for _ in range(60):
        if proc.poll() is not None:
            break
        status, _body = http(base, 'GET', '/api/health')
        if status == 200:
            return proc, base, ''
        time.sleep(0.4)
    stop_proc(proc)
    try:
        tail = (folder / 'server.log').read_text(errors='replace')[-600:]
    except Exception:
        tail = ''
    return None, base, 'The site failed to start. Log: ' + tail


def add(out, target, msg):
    out.append({'target': target, 'msg': str(msg)[:300]})


# ----------------------------------------------------------- static checks

def static_issues(folder, spec):
    out = []
    folder = pathlib.Path(folder)
    slugs = {p['slug'] for p in spec['pages']}
    ok_paths = {'/', '/admin', '/account'} | {'/' + s for s in slugs}
    for p in spec['pages']:
        target = 'page:' + p['slug']
        f = folder / 'pages' / (p['slug'] + '.html')
        if not f.exists():
            add(out, target, 'the page file is missing')
            continue
        text = f.read_text(encoding='utf-8')
        main = re.search(r'<main[^>]*>(.*)</main>', text, re.S)
        body = re.sub(r'<script\b.*?</script>|<style\b.*?</style>|<[^>]+>', ' ', main.group(1) if main else '', flags=re.S)
        dynamic = re.search(r'data-entity-(list|form)|<script', main.group(1) if main else '', re.I)
        if len(body.strip()) < 40 and not dynamic:
            add(out, target, 'the page has almost no visible content')
        for pat, what in ((r'<script[^>]+src=["\']https?:', 'an external script'),
                          (r'<img[^>]+src=["\']https?:', 'an external image'),
                          (r'<link[^>]+href=["\']https?:', 'an external stylesheet'),
                          (r'url\(\s*["\']?https?:', 'an external CSS resource')):
            if re.search(pat, text, re.I):
                add(out, target, 'uses ' + what + ' (not allowed, everything must be self-contained)')
        if re.search(r'\beval\s*\(|document\.write\s*\(', text):
            add(out, target, 'uses eval() or document.write(), which is not allowed')
        main_text = main.group(1) if main else text
        o = spec.get('options') or {}
        if o.get('static_mode') and re.search(r'''['"`]/api/''', main_text):
            add(out, target, 'calls /api/... but this site has no server: use the api helpers (localStorage) instead')
        if (o.get('static_mode') or not o.get('admin_enabled', True)) and re.search(r'href=["\']/(admin|account)\b', main_text):
            add(out, target, 'links to /admin or /account, which do not exist on this site')
        if re.search(r'''\.innerHTML\s*\+?=\s*[^;\n]*(?:\$\{|['"`]\s*\+|\+\s*['"`])''', main_text):
            add(out, target, 'builds innerHTML from data; create elements with ui.el and textContent instead')
        for href in re.findall(r'<a\b[^>]*\bhref=["\']([^"\'#]*)["\']', main_text, re.I):
            if href.startswith('/') and not href.startswith('//'):
                path = href.split('?')[0].rstrip('/') or '/'
                if path not in ok_paths and not path.startswith('/static/'):
                    add(out, target, 'has a link to %s, which is not a page of this site' % href)
    return out


# --------------------------------------------------------------- API checks

def api_issues(base, spec, email, password):
    out = []
    status, health = http(base, 'GET', '/api/health')
    if status != 200:
        add(out, 'site', 'the server did not answer /api/health')
        return out, ''
    if isinstance(health, dict) and health.get('custom_error'):
        add(out, 'custom', 'custom.py could not be loaded: ' + health['custom_error'][-400:])

    status, res = http(base, 'POST', '/api/auth/login', {'email': email, 'password': password})
    if status != 200 or not isinstance(res, dict) or 'token' not in res:
        add(out, 'site', 'admin login failed (%s)' % status)
        return out, ''
    token = res['token']
    status, _b = http(base, 'POST', '/api/auth/login', {'email': email, 'password': 'wrong-password-123'})
    if status != 401:
        add(out, 'site', 'a wrong password must be rejected with 401 (got %s)' % status)
    status, reg = http(base, 'POST', '/api/auth/register',
                       {'email': 'qa%d@example.com' % int(time.time()), 'password': 'qa-password-1', 'name': 'QA'})
    user_token = reg.get('token') if isinstance(reg, dict) else None
    if status != 201 or not user_token:
        add(out, 'site', 'registering a new account failed (%s)' % status)

    for ent in spec['entities']:
        name, acc = ent['name'], ent['access']
        path = '/api/e/' + name
        label = "entity '%s'" % name
        rec = S.sample_record(ent, 0)
        status, created = http(base, 'POST', path, rec, token)
        if status != 201 or not isinstance(created, dict) or 'id' not in created:
            add(out, 'site', '%s: creating a valid sample record failed (%s %s)' % (label, status, str(created)[:120]))
            continue
        rid = created['id']
        status, items = http(base, 'GET', path + '?limit=500', None, token)
        if status != 200 or not isinstance(items, list) or not any(i.get('id') == rid for i in items):
            add(out, 'site', '%s: the new record is not in the list' % label)
        status, _b = http(base, 'GET', '%s/%s' % (path, rid), None, token)
        if status != 200:
            add(out, 'site', '%s: reading one record failed (%s)' % (label, status))
        first_text = next((f for f in ent['fields'] if f['type'] in ('text', 'textarea')), None)
        if first_text:
            status, _b = http(base, 'PUT', '%s/%s' % (path, rid), {first_text['name']: 'Updated value'}, token)
            if status != 200:
                add(out, 'site', '%s: updating a record failed (%s)' % (label, status))
        required = [f for f in ent['fields'] if f.get('required') and f['type'] != 'boolean']
        if required:
            bad = dict(rec)
            bad.pop(required[0]['name'], None)
            status, _b = http(base, 'POST', path, bad, token)
            if status != 400:
                add(out, 'site', '%s: a missing required field must give 400 (got %s)' % (label, status))
        if ent['unique_together'] or any(f.get('unique') for f in ent['fields']):
            status, _b = http(base, 'POST', path, rec, token)
            if status != 409:
                add(out, 'site', '%s: a duplicate must give 409 (got %s)' % (label, status))
        status, anon = http(base, 'POST', path, S.sample_record(ent, 5))
        if acc['create'] == 'public':
            if status != 201:
                add(out, 'site', '%s: visitors should be able to create records (got %s)' % (label, status))
            elif isinstance(anon, dict) and 'id' in anon:
                http(base, 'DELETE', '%s/%s' % (path, anon['id']), None, token)
        elif status not in (401, 403):
            add(out, 'site', '%s: creating without login should be refused (got %s)' % (label, status))
        status, _b = http(base, 'DELETE', '%s/%s' % (path, rid), None, token)
        if status != 200:
            add(out, 'site', '%s: deleting a record failed (%s)' % (label, status))
        status, _b = http(base, 'GET', '%s/%s' % (path, rid), None, token)
        if status != 404:
            add(out, 'site', '%s: a deleted record must give 404 (got %s)' % (label, status))

    for ep in spec['custom_endpoints']:
        url = '/api/x' + re.sub(r'\{[^}]+\}', '1', ep['path'])
        example = ep['example_request']
        body = example if ep['method'] in ('POST', 'PUT') else None
        if ep['method'] in ('GET', 'DELETE') and example:
            url += '?' + urllib.parse.urlencode({k: v for k, v in example.items() if not isinstance(v, (dict, list))})
        tok = None if ep['auth'] == 'public' else token
        status, res = http(base, ep['method'], url, body, tok)
        what = 'custom endpoint %s %s' % (ep['method'], url)
        missing_route = status == 404 and isinstance(res, dict) and res.get('detail') == 'Not Found'
        if missing_route or status == 405:
            add(out, 'custom', '%s does not exist (status %s); define it in custom.py on the router' % (what, status))
        elif status == 422:
            add(out, 'custom', '%s rejects its own example request %s: %s' % (what, json.dumps(example), str(res)[:160]))
        elif status >= 500 or status == 0:
            add(out, 'custom', '%s crashed with status %s: %s' % (what, status, str(res)[:160]))
        elif status in (401, 403) and tok:
            add(out, 'custom', '%s refused the admin login (status %s)' % (what, status))
    return out, token


def route_issues(base, folder, spec):
    """Every /api/... address that a page's JavaScript uses must exist on the server."""
    out = []
    status, oa = http(base, 'GET', '/openapi.json')
    if status != 200 or not isinstance(oa, dict):
        return out
    regexes, prefixes = [], []
    for p in oa.get('paths', {}):
        prefixes.append(p)
        segs = [('[^/]+' if s.startswith('{') else re.escape(s)) for s in p.split('/')]
        regexes.append(re.compile('^' + '/'.join(segs) + '$'))
    for p in spec['pages']:
        f = pathlib.Path(folder) / 'pages' / (p['slug'] + '.html')
        if not f.exists():
            continue
        text = f.read_text(encoding='utf-8')
        seen = set()
        for raw in re.findall(r'''['"`](/api/[^'"`\s?#]*)''', text):
            url = re.sub(r'\$\{[^}]*\}', '1', raw)
            if url in seen:
                continue
            seen.add(url)
            if url.endswith('/'):
                ok = any(pp.startswith(url) for pp in prefixes)
            else:
                ok = any(r.match(url) for r in regexes)
            if not ok:
                add(out, 'page:' + p['slug'], 'the JavaScript calls %s, which does not exist on the server. '
                    'Use only the endpoints listed in the backend description' % raw)
    return out


# ------------------------------------------------------------ browser checks

def run_browser(folder, base, token):
    """Starts a subprocess for the browser part. Returns (issues, ran_ok)."""
    try:
        r = subprocess.run([sys.executable, '-m', 'general.tester', 'browser', str(folder), base, token],
                           capture_output=True, text=True, timeout=240, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        return [{'target': 'site', 'msg': 'the browser test froze (maybe an endless loop in a page)'}], True
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print('Browser test skipped:', (r.stderr or r.stdout)[-400:])
        return [], False
    if isinstance(data, dict):
        print('Browser test skipped:', data.get('error', ''))
        return [], False
    return data, True


def _fill(page, el, n=0):
    tag = el.evaluate('e => e.tagName.toLowerCase()')
    typ = (el.get_attribute('type') or 'text').lower()
    hint = ((el.get_attribute('name') or '') + (el.get_attribute('id') or '')
            + (el.get_attribute('placeholder') or '')).lower()
    if typ in ('checkbox', 'radio'):
        el.check()
        return
    if typ in ('hidden', 'submit', 'button', 'file'):
        return
    if tag == 'select':
        vals = [o.get_attribute('value') for o in el.query_selector_all('option') if o.get_attribute('value')]
        if vals:
            el.select_option(vals[0])
    elif typ == 'date':
        el.fill((datetime.date.today() + datetime.timedelta(days=3 + n)).isoformat())
    elif typ == 'email' or 'email' in hint:
        el.fill('tester%d@example.com' % n)
    elif typ == 'password':
        el.fill('Tester-pass-123')
    elif typ == 'tel' or 'phone' in hint:
        el.fill('+1 555 0123')
    elif typ == 'number':
        lo = el.get_attribute('min')
        el.fill(str(int(float(lo))) if lo not in (None, '') else '2')
    elif typ == 'url':
        el.fill('https://example.com')
    elif tag == 'textarea':
        el.fill('This is a test message from the automatic QA.')
    else:
        el.fill('Test Person')
    el.dispatch_event('input')
    el.dispatch_event('change')


def browser_check(folder, base, token):
    from playwright.sync_api import sync_playwright
    spec = json.loads((pathlib.Path(folder) / 'spec.json').read_text(encoding='utf-8'))
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for pg_def in spec['pages']:
            slug = pg_def['slug']
            target = 'page:' + slug
            url = base + ('/' if slug == 'index' else '/' + slug)
            ctx = browser.new_context(viewport={'width': 1100, 'height': 800})
            if pg_def.get('requires_login'):
                ctx.add_init_script("try{localStorage.setItem('site_token','%s')}catch(e){}" % token)
            page = ctx.new_page()
            page.set_default_timeout(4000)
            errors, bad = [], []
            page.on('dialog', lambda d: d.accept())
            page.on('pageerror', lambda e: errors.append(str(e)[:160]))
            page.on('console', lambda m: errors.append(m.text[:160])
                    if m.type == 'error' and 'Failed to load resource' not in m.text else None)

            def on_resp(r):
                u = r.url
                if '/api/' not in u or r.status < 400 or r.status == 409:
                    return
                if r.status == 401 and u.endswith('/api/auth/me'):
                    return
                try:
                    body = r.text()[:140]
                except Exception:
                    body = ''
                bad.append('%s %s answered %s %s' % (r.request.method, u.split('/api/', 1)[1] and '/api/' + u.split('/api/', 1)[1], r.status, body))
            page.on('response', on_resp)

            try:
                page.goto(url)
                page.wait_for_timeout(900)
            except Exception as e:
                add(out, target, 'the page did not load: ' + str(e)[:100])
                ctx.close()
                continue
            if len(page.inner_text('body').strip()) < 40:
                add(out, target, 'the page is blank in the browser')
            for b in dict.fromkeys(bad):
                add(out, target, 'while loading, ' + b)
            bad.clear()

            forms = [f for f in page.query_selector_all('form') if f.is_visible()]
            for form in forms:
                try:
                    for el in form.query_selector_all('input, textarea, select'):
                        if el.is_visible() and el.is_enabled():
                            _fill(page, el)
                    btn = form.query_selector('button[type=submit], input[type=submit], button:not([type])')
                    if not btn:
                        add(out, target, 'a form on this page has no submit button')
                        continue
                    btn.click(timeout=3000)
                    page.wait_for_timeout(900)
                except Exception as e:
                    add(out, target, 'could not submit a form: ' + str(e)[:100])
                    continue
                for b in dict.fromkeys(bad):
                    if not re.search(r'answered (401|403)', b):
                        add(out, target, 'submitting a form with valid-looking data failed: ' + b)
                bad.clear()

            for e in dict.fromkeys(errors):
                add(out, target, 'JavaScript error: ' + e)
            page.set_viewport_size({'width': 375, 'height': 700})
            page.wait_for_timeout(250)
            if page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 5'):
                add(out, target, 'the page scrolls sideways on a phone screen (375px wide)')
            ctx.close()
        if (spec.get('options') or {}).get('static_mode'):
            site = pathlib.Path(folder) / 'static_site'
            for pg_def in spec['pages']:
                page = browser.new_page(viewport={'width': 1100, 'height': 800})
                page.set_default_timeout(4000)
                errs = []
                page.on('pageerror', lambda e: errs.append(str(e)[:160]))
                href = 'index.html' if pg_def['slug'] == 'index' else pg_def['slug'] + '.html'
                try:
                    page.goto((site / href).resolve().as_uri())
                    page.wait_for_timeout(500)
                    if len(page.inner_text('body').strip()) < 40:
                        add(out, 'page:' + pg_def['slug'], 'the downloadable static version of this page is blank')
                    for a in page.query_selector_all('.site-nav a'):
                        h = a.get_attribute('href') or ''
                        if h.startswith('/') or not (site / h.split('?')[0].split('#')[0]).exists():
                            add(out, 'site', 'static export: the menu link %s does not point to a file' % h)
                            break
                except Exception as e:
                    add(out, 'page:' + pg_def['slug'], 'the static version failed to open: ' + str(e)[:100])
                for e in dict.fromkeys(errs):
                    add(out, 'page:' + pg_def['slug'], 'JavaScript error in the static version: ' + e)
                page.close()
        browser.close()
    return out[:14]


def collect(folder, base, spec, email, password):
    """All checks against a running site. Returns (issues, browser_ran)."""
    issues = static_issues(folder, spec)
    static = (spec.get('options') or {}).get('static_mode')
    if static:
        token = 'static'
    else:
        found, token = api_issues(base, spec, email, password)
        issues += found
        issues += route_issues(base, folder, spec)
    ran = False
    if token:
        found, ran = run_browser(folder, base, token)
        issues += found
    return issues, ran


# ======================================================= single-file site (index.html)

def view_ids(spec):
    return [('home' if p['slug'] == 'index' else p['slug'], p['slug']) for p in spec['pages']]


def split_views(text):
    """{view_id: html} from the begin/end markers the template writes."""
    return {m.group(1): m.group(2) for m in re.finditer(r'<!-- begin view (\S+) -->(.*?)<!-- end view \1 -->', text, re.S)}


def single_static_issues(folder, spec):
    out = []
    f = pathlib.Path(folder) / 'index.html'
    if not f.exists():
        add(out, 'site', 'index.html is missing')
        return out
    text = f.read_text(encoding='utf-8')
    if not re.match(r'\s*<!DOCTYPE html>', text, re.I) or '<html' not in text.lower():
        add(out, 'site', 'the file does not start with the HTML5 doctype and an <html> element')
    ids = dict(view_ids(spec))
    views = split_views(text)
    for vid, slug in ids.items():
        target = 'page:' + slug
        body = views.get(vid)
        if body is None:
            add(out, 'site', 'the view "%s" is missing from index.html' % vid)
            continue
        if re.search(r'<style\b', body, re.I) or re.search(r'\sstyle\s*=', body, re.I):
            add(out, target, 'uses a <style> block or style="..." attributes; style everything with Tailwind utility classes only')
        if re.search(r'<script\b[^>]*\bsrc\s*=', body, re.I):
            add(out, target, 'loads an external script; only vanilla JavaScript written in the page is allowed')
        if re.search(r'<(img|link|iframe)\b[^>]+(src|href)=["\']https?:', body, re.I):
            add(out, target, 'uses an external image, stylesheet or frame (everything must be self-contained)')
        if re.search(r'\beval\s*\(|document\.write\s*\(', body):
            add(out, target, 'uses eval() or document.write(), which is not allowed')
        if re.search(r"""\.innerHTML\s*\+?=\s*[^;\n]*(?:\$\{|['"`]\s*\+|\+\s*['"`])""", body):
            add(out, target, 'builds innerHTML from data; create elements with textContent instead')
        if re.search(r'\bfetch\s*\(|XMLHttpRequest', body):
            add(out, target, 'calls a server (fetch/XMLHttpRequest) but this site has no server')
        for href in re.findall(r'<a\b[^>]*\bhref=["\']([^"\']*)["\']', body, re.I):
            if href.startswith('#') and len(href) > 1 and href[1:] not in ids:
                add(out, target, 'has a link to %s, which is not a view of this site' % href)
            elif href.startswith('/') and not href.startswith('//'):
                add(out, target, 'has a link to %s; this is a single file, link to views with #name' % href)
    return out


def scripted_views(folder):
    text = (pathlib.Path(folder) / 'index.html').read_text(encoding='utf-8')
    return [v for v, body in split_views(text).items() if '<script' in body]


def single_check(folder, base):
    from playwright.sync_api import sync_playwright
    folder = pathlib.Path(folder)
    spec = json.loads((folder / 'spec.json').read_text(encoding='utf-8'))
    views = view_ids(spec)
    slug_of = dict(views)
    scripted = [slug_of[v] for v in scripted_views(folder) if v in slug_of] or [views[0][1]]
    out, errors = [], []
    state = {'view': None}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1100, 'height': 800})
        page.set_default_timeout(5000)
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda e: errors.append((state['view'], str(e)[:160])))
        page.on('console', lambda m: errors.append((state['view'], m.text[:160]))
                if m.type == 'error' and 'Failed to load resource' not in m.text else None)
        page.goto(base + '/')
        page.wait_for_timeout(1500)

        if page.evaluate("getComputedStyle(document.querySelector('header')).position") != 'sticky':
            add(out, 'site', 'Tailwind did not apply (the header should be sticky); check the Tailwind script')
        page.evaluate('window.__marker = 42')

        for vid, slug in views:
            target = 'page:' + slug
            state['view'] = slug
            link = page.query_selector('header nav[aria-label=Main] [data-nav="%s"]' % vid)
            if not link:
                add(out, 'site', 'the menu has no link to the view "%s"' % vid)
                continue
            link.click()
            page.wait_for_timeout(500)
            shown = page.evaluate("Array.from(document.querySelectorAll('[data-view]')).filter(v => !v.hidden).map(v => v.dataset.view)")
            if shown != [vid]:
                add(out, target, 'clicking its menu link did not show only this view (visible: %s)' % shown)
            if page.evaluate('window.__marker') != 42:
                add(out, 'site', 'the page reloaded when switching views, so it is not a single-page app')
                page.evaluate('window.__marker = 42')
            if len(page.inner_text('[data-view="%s"]' % vid).strip()) < 40:
                add(out, target, 'the view is almost blank')
            for form in page.query_selector_all('[data-view="%s"] form' % vid):
                if not form.is_visible() or not form.query_selector('input[type=email], textarea'):
                    continue
                btn = form.query_selector('button[type=submit], input[type=submit], button:not([type])')
                if not btn:
                    add(out, target, 'a contact form has no submit button')
                    continue
                matches = ("(() => { const v = document.querySelector('[data-view=\"%s\"]'); return Array.from(v.querySelectorAll('*'))"
                           ".filter(e => !e.closest('[hidden]') && e.offsetParent !== null && e.children.length === 0 && "
                           "/\\b(thank you|thanks|success|successful|successfully|received|message sent|sent successfully|submitted|"
                           "we(?:'|\u2019)ll be in touch|we will (?:get back|contact|be in touch)|will be in touch)\\b/i.test(e.textContent))"
                           ".map(e => e.textContent.trim().slice(0, 80)); })()" % vid)
                try:
                    already = set(page.evaluate(matches))
                    btn.click(timeout=3000)
                    page.wait_for_timeout(500)
                    if set(page.evaluate(matches)) - already:
                        add(out, target, 'the form shows a success message even though required fields are empty (add validation)')
                    for el in form.query_selector_all('input, textarea, select'):
                        if el.is_visible() and el.is_enabled():
                            _fill(page, el)
                    btn.click(timeout=3000)
                    page.wait_for_timeout(700)
                    if not (set(page.evaluate(matches)) - already):
                        add(out, target, 'after submitting the form with valid data no success message appears')
                except Exception as e:
                    add(out, target, 'could not use the form: ' + str(e)[:100])

        state['view'] = None
        before = page.evaluate("document.documentElement.classList.contains('dark')")
        bg1 = page.evaluate("getComputedStyle(document.body).backgroundColor")
        page.click('#theme-btn')
        page.wait_for_timeout(700)
        after = page.evaluate("document.documentElement.classList.contains('dark')")
        bg2 = page.evaluate("getComputedStyle(document.body).backgroundColor")
        if before == after or bg1 == bg2:
            add(out, 'site', 'the dark/light toggle does not change the page')
        page.click('#theme-btn')
        page.wait_for_timeout(400)

        page.evaluate("location.hash = '#%s'" % views[0][0])
        page.wait_for_timeout(400)
        if page.evaluate('document.documentElement.scrollHeight') > 1300:
            page.evaluate('window.scrollTo(0, 900)')
            page.wait_for_timeout(300)
            if page.evaluate("document.querySelector('header').getBoundingClientRect().top") > 2:
                add(out, 'site', 'the navigation bar does not stay visible while scrolling')

        page.set_viewport_size({'width': 375, 'height': 700})
        page.wait_for_timeout(400)
        if not page.is_visible('#menu-btn'):
            add(out, 'site', 'the hamburger button is not visible on a phone screen')
        else:
            page.click('#menu-btn')
            page.wait_for_timeout(300)
            if page.evaluate("document.getElementById('mobile-menu').hidden"):
                add(out, 'site', 'the hamburger button does not open the menu')
        for vid, slug in views:
            state['view'] = slug
            page.evaluate("location.hash = '#%s'" % vid)
            page.wait_for_timeout(450)
            if page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 5'):
                add(out, 'page:' + slug, 'the view scrolls sideways on a phone screen (375px wide)')
        browser.close()

    for slug, msg in dict.fromkeys(errors):
        if slug:
            add(out, 'page:' + slug, 'JavaScript error: ' + msg)
        else:
            for s in scripted[:2]:
                add(out, 'page:' + s, 'JavaScript error: ' + msg)
    return out[:14]


def run_single_browser(folder, base):
    try:
        r = subprocess.run([sys.executable, '-m', 'general.tester', 'single', str(folder), base],
                           capture_output=True, text=True, timeout=300, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        return [{'target': 'site', 'msg': 'the browser test froze (maybe an endless loop in a view)'}], True
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print('Browser test skipped:', (r.stderr or r.stdout)[-400:])
        return [], False
    if isinstance(data, dict):
        print('Browser test skipped:', data.get('error', ''))
        return [], False
    return data, True


def single_collect(folder, base, spec):
    issues = single_static_issues(folder, spec)
    found, ran = run_single_browser(folder, base)
    return issues + found, ran


if __name__ == '__main__':
    try:
        if len(sys.argv) >= 5 and sys.argv[1] == 'browser':
            print(json.dumps(browser_check(sys.argv[2], sys.argv[3], sys.argv[4])))
        elif len(sys.argv) >= 4 and sys.argv[1] == 'single':
            print(json.dumps(single_check(sys.argv[2], sys.argv[3])))
        else:
            print('usage: python -m general.tester browser <folder> <base_url> <token>')
    except Exception as e:
        print(json.dumps({'error': str(e)[:300]}))
