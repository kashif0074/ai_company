import re, ast, json, time, pathlib, zipfile, shutil
from phase1 import ask, grab
from company import extract_html, auto_fix, security_scan
from runner import start_server, stop_server, api_test
from live_test import live_test

MAX_FIXES = 3
FENCE = chr(96) * 3
HERE = pathlib.Path(__file__).parent

DEFAULT = {'business': 'Hair Salon',
           'services': [{'id': 1, 'name': 'Cut & Style', 'price': 30},
                        {'id': 2, 'name': 'Color', 'price': 45},
                        {'id': 3, 'name': 'Treatment', 'price': 25}],
           'open': '09:00', 'close': '18:00', 'slot_minutes': 30, 'color': '#6c4cf1'}

API_RULES = (
    'Write ONE file server.py using FastAPI and the sqlite3 standard library, with exactly this API. '
    'GET /services returns the list of services from the configuration as [{id, name, price}]. '
    'GET /slots?date=YYYY-MM-DD returns [{time: "HH:MM", available: true or false}] for every slot '
    'between open and close using slot_minutes; invalid date returns 400. '
    'POST /bookings takes JSON {service_id, date, time, name, phone} and returns status 201 with '
    '{id, message}. Use a UNIQUE(date, time) constraint and catch sqlite3.IntegrityError to return 409 '
    'when that date and time is taken. Return 400 for: invalid date, date in the past, unknown service, '
    'time that is not a valid slot, empty name, phone that is not exactly 10 digits. '
    'GET /bookings returns all bookings as [{id, service_id, date, time, name, phone}]. '
    'DELETE /bookings/{id} returns {message}, or 404. '
    'GET / returns FileResponse of index.html and GET /admin returns FileResponse of admin.html, '
    'both located next to server.py (use pathlib.Path(__file__).parent). '
    'Keep the database file bookings.db next to server.py and create the table automatically. '
    'Use plain def endpoints, a Pydantic BaseModel for the POST body and HTTPException for errors. '
    'Under 110 lines. Return one python code block only.')

FRONT_RULES = (
    'Write ONE file index.html (inline CSS and JavaScript, no external resources, under 130 lines, '
    'responsive, clean modern look using the brand color, the business name as the heading). '
    'It is the customer booking page and talks to the API on the same origin with fetch: '
    'GET /services, GET /slots?date=..., POST /bookings with a JSON body that has exactly these keys '
    'in snake_case: service_id (a number), date (YYYY-MM-DD), time (HH:MM), name and phone (strings). '
    'Never use camelCase keys such as serviceId. '
    'Layout: choose a service, pick a date, '
    'choose a time slot, enter name and phone (10 digits), Book button. Load the slots on the date '
    'input change event. Show a success message with the booking id, or the server error message '
    '(on 409 reload the slots). After a booking, reload the slots. Slots with available=false must '
    'be greyed out, not clickable, and have the CSS class disabled. The Book button is disabled until '
    'a service, date, slot, name and a 10-digit phone are all set. Never put user text in innerHTML. '
    'Required attributes: each service choice data-test="service"; date input data-test="date"; '
    'every time slot data-test="slot"; name input data-test="name"; phone input data-test="phone" '
    'with placeholder "Phone (10 digits)"; submit button data-test="submit". '
    'Return only HTML starting with <!DOCTYPE html>.')

ADMIN_RULES = (
    'Write ONE file admin.html (inline CSS and JavaScript, no external resources, under 70 lines, '
    'responsive, uses the brand color). It is the owner page: fetch GET /services and GET /bookings '
    'and show a table of all bookings. Each booking object has exactly these keys: id, service_id, '
    'date, time, name, phone. Columns: date, time, service name (find it by matching service_id with '
    'the id in the GET /services list), customer name (the name key), phone, inside a '
    'container with overflow-x:auto. Each row (tr) has data-test="booking" and contains a Cancel '
    'button with data-test="cancel" that asks confirm(), calls DELETE /bookings/{id}, then reloads '
    'the list. Show a message when there are no bookings. Never put user text in innerHTML. '
    'Return only HTML starting with <!DOCTYPE html>.')


def get_config(reqs):
    p = ('You are a software architect. Return ONLY JSON shaped like ' + json.dumps(DEFAULT) +
         ' with the business name, 3 to 5 services (integer ids starting at 1, integer prices), '
         'opening and closing time (HH:MM), slot_minutes (15, 30 or 60) and a brand color, '
         'fitting these requirements: ' + reqs)
    try:
        cfg = json.loads(re.search(r'\{.*\}', ask(p), re.S).group(0))
        out = dict(DEFAULT)
        out.update({k: cfg[k] for k in DEFAULT if k in cfg})
        ok = (isinstance(out['services'], list) and out['services'] and
              all(isinstance(s, dict) and {'id', 'name', 'price'} <= set(s) for s in out['services']))
        return out if ok else DEFAULT
    except Exception:
        return DEFAULT


def gen_backend(prompt):
    for _ in range(2):
        code = grab(ask(prompt)).strip()
        if 'FastAPI' in code and 'def ' in code:
            return code
    return ''


def gen_html(prompt):
    for _ in range(2):
        h = extract_html(ask(prompt))
        if h:
            return auto_fix(h)
    return ''


def py_issues(code):
    try:
        ast.parse(code)
    except SyntaxError as e:
        return ['server.py has a syntax error on line ' + str(e.lineno) + ': ' + str(e.msg)]
    return ['server.py uses ' + w for w in ('os.system', 'subprocess', 'eval(', 'exec(', '__import__')
            if w in code]


def contract_issues(index):
    """Free check (no model call): the page must send the field name the server expects."""
    out = []
    if 'service_id' not in index:
        out.append('index.html: the JSON sent to POST /bookings must use the key service_id '
                   '(snake_case), not serviceId')
    return out


def save_build(prompts, files):
    """Saves a build that passed every check as training examples (prompt -> final code)."""
    out_dir = HERE / 'data' / 'finetune'
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / 'builds.jsonl', 'a', encoding='utf-8') as f:
        for name, prompt in prompts.items():
            code = files[name]
            answer = (FENCE + 'python\n' + code + '\n' + FENCE) if name == 'server.py' else code
            f.write(json.dumps({'messages': [
                {'role': 'user', 'content': prompt},
                {'role': 'assistant', 'content': answer}]}, ensure_ascii=False) + '\n')


def run_full(goal, log):
    t0 = int(time.time())
    slug = re.sub(r'[^a-z0-9]+', '-', goal.lower())[:30].strip('-') or 'project'
    folder = HERE / 'workspace' / (slug + '-' + str(t0))
    folder.mkdir(parents=True, exist_ok=True)

    log('CEO', 'Reading the request and planning...')
    plan = ask('You are the CEO of a small software company. Client request: ' + goal +
               ' Write a short plan (max 80 words) for an online booking system with a customer '
               'page, an owner admin page, a backend API and a database.')

    log('Product Manager', 'Writing requirements...')
    reqs = ask('You are a product manager. Request: ' + goal + ' Plan: ' + plan +
               ' Write the requirements as short user stories (max 100 words). No payments or email.')

    log('Architect', 'Designing the services and data...')
    cfg_text = json.dumps(get_config(reqs))

    log('Backend Developer', 'Writing server.py (FastAPI + SQLite)...')
    bp = 'You are a senior backend developer. Configuration: ' + cfg_text + ' ' + API_RULES
    server = gen_backend(bp)
    if not server:
        raise RuntimeError('The Backend Developer could not produce a server.py. Please try again.')

    log('Frontend Developer', 'Writing the customer page...')
    ip = 'You are a senior front-end developer. Configuration: ' + cfg_text + ' ' + FRONT_RULES
    index = gen_html(ip)
    log('Frontend Developer', 'Writing the admin page...')
    ap = 'You are a senior front-end developer. Configuration: ' + cfg_text + ' ' + ADMIN_RULES
    admin = gen_html(ap)
    if not index or not admin:
        raise RuntimeError('The Frontend Developer could not produce a complete page. Please try again.')

    passed, issues = False, []
    for rnd in range(1, MAX_FIXES + 2):
        (folder / 'server.py').write_text(server, encoding='utf-8')
        (folder / 'index.html').write_text(index, encoding='utf-8')
        (folder / 'admin.html').write_text(admin, encoding='utf-8')
        try:
            (folder / 'bookings.db').unlink()
        except Exception:
            pass

        log('QA', 'Starting the server and testing it (round ' + str(rnd) + ')...')
        be = py_issues(server)
        fe = []
        if not be:
            proc, base, err = start_server(folder)
            if err:
                be.append(err)
            else:
                be += api_test(base)
                if not be:
                    log('QA', 'API works. Testing the website in a real browser...')
                    fe += live_test(base)
                stop_server(proc)
        log('Security', 'Scanning the code...')
        fe += ['index.html: ' + i for i in security_scan(index)]
        fe += ['admin.html: ' + i for i in security_scan(admin)]
        fe += contract_issues(index)

        issues = be + fe
        if not issues:
            passed = True
            log('QA', 'All checks passed.')
            break
        log('QA', str(len(issues)) + ' issues: ' + '; '.join(i[:160] for i in issues))
        if rnd > MAX_FIXES:
            break

        if be:
            log('Backend Developer', 'Fixing the backend...')
            fixed = gen_backend('Fix these problems in server.py and return the complete corrected file '
                                'as one python code block only. Keep the same API. ' + API_RULES +
                                ' Problems: ' + '; '.join(be) + ' Current code: ' + server)
            if fixed:
                server = fixed
            else:
                log('Backend Developer', 'Could not get a complete fixed file, keeping the old one.')

        admin_issues = [i for i in fe if i.startswith('admin.html')]
        index_issues = [i for i in fe if not i.startswith('admin.html')]
        if index_issues:
            log('Frontend Developer', 'Fixing the customer page...')
            fixed = gen_html('Fix these problems in index.html and return the complete corrected HTML only. '
                             + FRONT_RULES + ' Problems: ' + '; '.join(index_issues) +
                             ' Current HTML: ' + index)
            if fixed:
                index = fixed
        if admin_issues:
            log('Frontend Developer', 'Fixing the admin page...')
            fixed = gen_html('Fix these problems in admin.html and return the complete corrected HTML only. '
                             + ADMIN_RULES + ' Problems: ' + '; '.join(admin_issues) +
                             ' Current HTML: ' + admin)
            if fixed:
                admin = fixed

    if passed:
        save_build({'server.py': bp, 'index.html': ip, 'admin.html': ap},
                   {'server.py': server, 'index.html': index, 'admin.html': admin})
        log('DevOps', 'Saved this passing build as 3 training examples.')

    log('DevOps', 'Saving the project and starting the live site...')
    spec_md = '# Spec\n\n## Plan\n' + plan + '\n\n## Requirements\n' + reqs + '\n\n## Configuration\n' + cfg_text
    (folder / 'spec.md').write_text(spec_md, encoding='utf-8')
    (folder / 'requirements.txt').write_text('fastapi\nuvicorn\n', encoding='utf-8')
    shutil.copy(HERE / 'wrapper_template.py', folder / 'deploy_wrapper.py')
    (folder / 'README.md').write_text(
        '# ' + goal + '\n\n## Run on your computer (PowerShell)\n\n'
        '    python -m pip install fastapi uvicorn\n'
        '    $env:ADMIN_USER="owner"\n'
        '    $env:ADMIN_PASS="a-long-password"\n'
        '    python -m uvicorn deploy_wrapper:app --port 8000\n\n'
        'Customer page: http://localhost:8000\n'
        'Admin page (login required): http://localhost:8000/admin\n\n'
        '## Run on a host\n\n'
        'Set ADMIN_USER and ADMIN_PASS as environment variables, use HTTPS, keep bookings.db on a '
        'persistent disk, and start with:\n\n'
        '    python -m uvicorn deploy_wrapper:app --host 0.0.0.0 --port $PORT\n\n'
        'QA passed: ' + str(passed) + '\n', encoding='utf-8')
    zip_path = folder / 'project.zip'
    with zipfile.ZipFile(zip_path, 'w') as z:
        for name in ('server.py', 'index.html', 'admin.html', 'deploy_wrapper.py',
                     'spec.md', 'requirements.txt', 'README.md'):
            z.write(folder / name, name)
    try:
        (folder / 'bookings.db').unlink()
    except Exception:
        pass
    proc, url, err = start_server(folder)
    if err:
        log('DevOps', 'The live site could not start: ' + err[:200])
        proc = None

    log('CEO', 'Project delivered.' if passed else 'Delivered, with some open issues.')
    return {'folder': str(folder), 'passed': passed, 'issues': issues, 'spec': spec_md,
            'zip': str(zip_path), 'proc': proc, 'url': url if proc else ''}