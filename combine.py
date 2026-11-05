import pathlib

d = pathlib.Path('data/finetune')
lines = []
for name in ('train.jsonl', 'builds.jsonl'):
    f = d / name
    if f.exists():
        part = [l for l in f.read_text(encoding='utf-8').splitlines() if l.strip()]
        print(name + ':', len(part), 'examples')
        lines += part
    else:
        print(name + ': not found, skipping')

(d / 'train_all.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('train_all.jsonl:', len(lines), 'examples')