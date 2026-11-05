import sys, re, json, time, pathlib, urllib.request
from company import extract_html, auto_fix
from company2 import DEFAULT, API_RULES, FRONT_RULES, ADMIN_RULES, py_issues, contract_issues
from runner import start_server, stop_server, api_test
from live_test import live_test

FENCE = chr(96) * 3


def chat(model, prompt):
    body = json.dumps({'model': model, 'stream': False, 'keep_alive': '30m',
                       'options': {'temperature': 0, 'num_predict': 3500, 'num_ctx': 6144},
                       'messages': [{'role': 'user', 'content': prompt}]}).encode()
    req = urllib.request.Request('http://localhost:11434/api/chat', data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read())['message']['content']


def grab(text):
    m = re.search(FENCE + r'(?:python)?\s*(.*?)' + FENCE, text, re.S)
    return m.group(1) if m else text


model = sys.argv[1]
cfg = json.dumps(DEFAULT)
folder = pathlib.Path('workspace') / ('baseline-' + model.replace(':', '-') + '-' + str(int(time.time())))
folder.mkdir(parents=True, exist_ok=True)

t0 = time.time()
print('Model:', model)
print('Writing server.py ...', flush=True)
server = grab(chat(model, 'You are a senior backend developer. Configuration: ' + cfg + ' ' + API_RULES)).strip()
print('  done in', int(time.time() - t0), 's', flush=True)
print('Writing index.html ...', flush=True)
index = extract_html(chat(model, 'You are a senior front-end developer. Configuration: ' + cfg + ' ' + FRONT_RULES))
print('Writing admin.html ...', flush=True)
admin = extract_html(chat(model, 'You are a senior front-end developer. Configuration: ' + cfg + ' ' + ADMIN_RULES))
print('Generation took', int(time.time() - t0), 'seconds')

issues = []
if not index:
    issues.append('index.html is missing or cut off')
if not admin:
    issues.append('admin.html is missing or cut off')
issues += py_issues(server)
if not issues:
    index, admin = auto_fix(index), auto_fix(admin)
    (folder / 'server.py').write_text(server, encoding='utf-8')
    (folder / 'index.html').write_text(index, encoding='utf-8')
    (folder / 'admin.html').write_text(admin, encoding='utf-8')
    proc, base, err = start_server(folder)
    if err:
        issues.append(err[:300])
    else:
        issues += api_test(base)
        if not issues:
            issues += live_test(base)
        stop_server(proc)
    issues += contract_issues(index)

print('\n=== Round-1 result for', model, '===')
print('PASSED all checks' if not issues else 'FAILED: ')
for i in issues:
    print(' -', i[:200])