import sys, re, json, subprocess, tempfile, pathlib, urllib.request

FENCE = chr(96) * 3


def chat(model, system, prompt):
    body = json.dumps({'model': model, 'stream': False,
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


model, n = sys.argv[1], int(sys.argv[2])
rows = [json.loads(l) for l in open('data/finetune/test.jsonl', encoding='utf-8') if l.strip()]
dev = [r for r in rows if r['messages'][0]['content'].startswith('You are a Python developer')
       and 'Tests it must pass: ' in r['messages'][1]['content']]
system, user = dev[n - 1]['messages'][0]['content'], dev[n - 1]['messages'][1]['content']
tests = user.split('Tests it must pass: ', 1)[1]

code = grab(chat(model, system, user))
print('=== Model answer ===')
print(code)

d = pathlib.Path(tempfile.mkdtemp())
(d / 'solution.py').write_text(code, encoding='utf-8')
(d / 'test_solution.py').write_text(tests, encoding='utf-8')
r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--tb=short'], cwd=d,
                   capture_output=True, text=True, timeout=60)
print('=== pytest result ===')
print((r.stdout + r.stderr)[-1800:])