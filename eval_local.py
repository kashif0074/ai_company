import sys, re, json, time, subprocess, tempfile, pathlib, urllib.request

FENCE = chr(96) * 3


def chat(model, system, prompt):
    body = json.dumps({'model': model, 'stream': False, 'keep_alive': '30m',
                       'options': {'temperature': 0, 'num_predict': 900},
                       'messages': [{'role': 'system', 'content': system},
                                    {'role': 'user', 'content': prompt}]}).encode()
    req = urllib.request.Request('http://localhost:11434/api/chat', data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())['message']['content']


def grab(text):
    m = re.search(FENCE + r'(?:python)?\s*(.*?)' + FENCE, text, re.S)
    return m.group(1) if m else text


def passes(code, tests):
    d = pathlib.Path(tempfile.mkdtemp())
    (d / 'solution.py').write_text(code, encoding='utf-8')
    (d / 'test_solution.py').write_text(tests, encoding='utf-8')
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-x', '-q'], cwd=d,
                           capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def evaluate(model, items, results):
    results[model] = [0, 0]          # passed, tried
    for i, (system, user, tests) in enumerate(items, 1):
        t0 = time.time()
        try:
            code = grab(chat(model, system, user))
            good = passes(code, tests)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            print(' ', i, 'error:', str(e)[:80])
            good = False
        results[model][0] += int(good)
        results[model][1] += 1
        print(' ', i, 'PASS' if good else 'FAIL', '(' + str(int(time.time() - t0)) + 's)', flush=True)


args = sys.argv[1:]
limit = None
stdlib = False
models = []
while args:
    a = args.pop(0)
    if a == '--n':
        limit = int(args.pop(0))
    elif a == '--stdlib':
        stdlib = True
    else:
        models.append(a)
if not models:
    sys.exit('Usage: python eval_local.py [--n 6] [--stdlib] MODEL [MODEL ...]')

rows = [json.loads(l) for l in open('data/finetune/test.jsonl', encoding='utf-8') if l.strip()]
items = []
for r in rows:
    system, user = r['messages'][0]['content'], r['messages'][1]['content']
    if system.startswith('You are a Python developer') and 'Tests it must pass: ' in user:
        head, tests = user.split('Tests it must pass: ', 1)
        if stdlib:
            head += ' Use only the Python standard library (for time zones use zoneinfo). '
        items.append((system, head + 'Tests it must pass: ' + tests, tests))
if limit:
    items = items[:limit]

print('Test items:', len(items), '| stdlib hint:', stdlib)
results = {}
try:
    for model in models:
        print('\nModel:', model)
        evaluate(model, items, results)
except KeyboardInterrupt:
    print('\nStopped early (Ctrl+C). Partial results below.')

print('\n=== Scoreboard ===')
for model, (ok, tried) in results.items():
    print(model, '->', ok, 'of', tried, 'passed')