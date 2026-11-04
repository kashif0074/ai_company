import sys, time, json, re
from phase1 import app, ask, init_db, KEYS, TASKS

CATEGORIES = [
    'string manipulation', 'list and array operations', 'dictionaries and counting',
    'math and number theory', 'recursion', 'sorting and searching',
    'data validation', 'date and time parsing', 'simple classes', 'text parsing',
]


def get_db():
    db = init_db()
    db.execute("create table if not exists tasks "
               "(task text primary key, status text default 'todo')")
    for t in TASKS:
        db.execute("insert or ignore into tasks (task, status) values (?, 'done')", (t,))
    db.commit()
    return db


def gen():
    db = get_db()
    for cat in CATEGORIES:
        p = ('Create 10 different small Python programming tasks in the category: ' + cat + '. '
             'Each task is one sentence, starts with "Write", names the function and its arguments, '
             'and is fully specified so tests can check it. Difficulty: easy to medium. '
             'Return ONLY a JSON list of strings.')
        try:
            text = ask(p)
            items = json.loads(re.search(r'\[.*\]', text, re.S).group(0))
        except Exception as e:
            print('skipped', cat, '->', e)
            continue
        added = 0
        for t in items:
            if isinstance(t, str) and len(t) > 20:
                added += db.execute('insert or ignore into tasks (task) values (?)',
                                    (t.strip(),)).rowcount
        db.commit()
        print(cat, '-> added', added)
    todo = db.execute("select count(*) from tasks where status='todo'").fetchone()[0]
    print('Tasks waiting:', todo)


def run(limit):
    db = get_db()
    todo = [r[0] for r in db.execute(
        "select task from tasks where status='todo' limit ?", (limit,))]
    print('Running', len(todo), 'tasks | keys loaded:', len(KEYS))
    for n, task in enumerate(todo, start=1):
        print('\n[' + str(n) + '/' + str(len(todo)) + ']', task)
        try:
            result = app.invoke({'task': task, 'tests': '', 'code': '',
                                 'report': '', 'passed': False, 'attempts': 0})
        except Exception as e:
            print('   ERROR:', e)
            if 'exhausted' in str(e):
                print('All keys used up. Stop here and try again later.')
                break
            continue
        db.execute('insert into runs (ts, task, passed, attempts, tests, code, report) '
                   'values (?,?,?,?,?,?,?)',
                   (time.ctime(), task, int(result['passed']), result['attempts'],
                    result['tests'], result['code'], result['report'][-500:]))
        db.execute("update tasks set status='done' where task=?", (task,))
        db.commit()
        print('   ', 'PASS' if result['passed'] else 'FAIL', '| attempts:', result['attempts'])
        time.sleep(3)
    good = db.execute('select count(*) from runs where passed=1').fetchone()[0]
    print('\nTotal passing examples saved:', good)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'gen':
        gen()
    elif len(sys.argv) > 1 and sys.argv[1] == 'run':
        run(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        print('Usage: python batch.py gen   |   python batch.py run 20')