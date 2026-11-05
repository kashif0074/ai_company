import json
rows = [json.loads(l) for l in open('data/finetune/test.jsonl', encoding='utf-8') if l.strip()]
dev = [r for r in rows if r['messages'][0]['content'].startswith('You are a Python developer')
       and 'Tests it must pass: ' in r['messages'][1]['content']]
for n in (5, 13):
    print('=== Item', n, '===')
    print(dev[n - 1]['messages'][1]['content'][:1500])
    print()