import sqlite3, json, random, pathlib

FENCE = chr(96) * 3

QA_PROMPT = ('Write pytest tests for this task, saved as test_solution.py. '
             'Start with: from solution import *. Return one python code block only. '
             'Only test behavior stated in the task. Do not test ambiguous cases '
             'such as punctuation unless the task mentions it. Keep it to 5-8 simple tests. '
             'Task: ')

DEV_PROMPT = (' Write solution.py. Return one python code block only. '
              'Only write the solution function. Do not import or fake pytest, and do not edit the tests. '
              'Never hard-code test inputs or special-case them. Write a general solution. '
              'If a test itself looks wrong, still write the correct general solution.')


def block(code):
    return FENCE + 'python\n' + code.strip() + '\n' + FENCE


def good(task, tests, code):
    if not tests or not code:
        return False
    if 'def ' not in code and 'class ' not in code:
        return False
    if 'def test' not in tests:
        return False
    if 'sys.modules' in code:          # fake pytest hack
        return False
    if len(code) > 6000 or len(tests) > 6000:
        return False
    return True


db = sqlite3.connect('runs.db')
rows = db.execute('select task, tests, code from runs where passed=1').fetchall()

seen, examples = set(), []
for task, tests, code in rows:
    if task in seen or not good(task, tests, code):
        continue
    seen.add(task)
    examples.append({'messages': [
        {'role': 'system', 'content': 'You are a QA agent that writes pytest tests.'},
        {'role': 'user', 'content': QA_PROMPT + task},
        {'role': 'assistant', 'content': block(tests)}]})
    examples.append({'messages': [
        {'role': 'system', 'content': 'You are a Python developer agent.'},
        {'role': 'user', 'content': 'Task: ' + task + DEV_PROMPT + ' Tests it must pass: ' + tests},
        {'role': 'assistant', 'content': block(code)}]})

random.seed(42)
random.shuffle(examples)
n_test = max(2, len(examples) // 10) if len(examples) >= 20 else 0
test, train = examples[:n_test], examples[n_test:]

out = pathlib.Path('data/finetune')
out.mkdir(parents=True, exist_ok=True)
for name, data in (('train.jsonl', train), ('test.jsonl', test)):
    with open(out / name, 'w', encoding='utf-8') as f:
        for ex in data:
            f.write(json.dumps(ex, ensure_ascii=False) + '\n')

print('Passing rows in database:', len(rows))
print('Unique clean tasks used:', len(seen))
print('Training examples:', len(train), '| Test examples:', len(test))
print('Saved to', out)