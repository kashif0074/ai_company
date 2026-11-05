import json

rows = [l for l in open('data/finetune/builds.jsonl', encoding='utf-8') if l.strip()]
print('Examples:', len(rows))
for i, line in enumerate(rows, 1):
    d = json.loads(line)
    m = d['messages']
    ok = (len(m) == 2 and m[0]['role'] == 'user' and m[1]['role'] == 'assistant'
          and len(m[1]['content']) > 200)
    print(i, 'OK' if ok else 'BAD', '| prompt', len(m[0]['content']), 'chars | answer', len(m[1]['content']), 'chars')