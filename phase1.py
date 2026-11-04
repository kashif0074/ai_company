import os, re, sys, time, subprocess, tempfile, pathlib
from typing import TypedDict
from dotenv import load_dotenv
from groq import RateLimitError
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END

try:
    import pytest  # makes sure pytest is installed in THIS Python
except ImportError:
    sys.exit('pytest is missing. Run: python -m pip install pytest')

load_dotenv()

KEYS = [os.getenv('GROQ_API_KEY_' + str(i)) for i in range(1, 5)]
KEYS = [k for k in KEYS if k]
MODEL = 'openai/gpt-oss-120b'   # if "model not found", pick a current name in the Groq console
MAX_ATTEMPTS = 4
FENCE = chr(96) * 3

cooldown = {}


def ask(prompt):
    if not KEYS:
        raise RuntimeError('No keys found. Check your .env file.')
    for _ in range(len(KEYS) * 3):
        now = time.time()
        free = [i for i in range(len(KEYS)) if cooldown.get(i, 0) <= now]
        if not free:
            wait = min(cooldown.values()) - now
            print('All keys limited, waiting', int(wait) + 1, 'seconds')
            time.sleep(wait + 1)
            continue
        i = free[0]
        try:
            llm = ChatGroq(model=MODEL, temperature=0, api_key=KEYS[i], max_retries=0)
            return llm.invoke(prompt).content
        except RateLimitError as e:
            long_wait = 'per day' in str(e).lower()
            cooldown[i] = time.time() + (6 * 3600 if long_wait else 65)
            print('Key', i + 1, 'limited, switching to the next key')
    raise RuntimeError('All keys exhausted')


class State(TypedDict):
    task: str
    tests: str
    code: str
    report: str
    passed: bool
    attempts: int


def grab(text):
    m = re.search(FENCE + r'(?:python)?\s*(.*?)' + FENCE, text, re.S)
    return m.group(1) if m else text


def qa_writer(state):
    p = ('Write pytest tests for this task, saved as test_solution.py. '
         'Start with: from solution import *. Return one python code block only. '
         'Only test behavior stated in the task. Do not test ambiguous cases '
         'such as punctuation unless the task mentions it. Keep it to 5-8 simple tests. '
         'Task: ' + state['task'])
    return {'tests': grab(ask(p)), 'report': '', 'attempts': 0}


def developer(state):
    p = ('Task: ' + state['task'] + ' Write solution.py. Return one python code block only. '
         'Only write the solution function. Do not import or fake pytest, and do not edit the tests. '
         'Never hard-code test inputs or special-case them. Write a general solution. '
         'If a test itself looks wrong, still write the correct general solution.')
    if state['report']:
        p += ' Your previous code: ' + state['code'] + ' It failed: ' + state['report'] + ' Fix it.'
    p += ' Tests it must pass: ' + state['tests']
    return {'code': grab(ask(p)), 'attempts': state['attempts'] + 1}


def run_tests(state):
    d = pathlib.Path(tempfile.mkdtemp())
    (d / 'solution.py').write_text(state['code'], encoding='utf-8')
    (d / 'test_solution.py').write_text(state['tests'], encoding='utf-8')
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-x', '-q'], cwd=d,
                           capture_output=True, text=True, timeout=30)
        return {'passed': r.returncode == 0, 'report': (r.stdout + r.stderr)[-2000:]}
    except subprocess.TimeoutExpired:
        return {'passed': False, 'report': 'Timed out'}


def route(state):
    if state['passed'] or state['attempts'] >= MAX_ATTEMPTS:
        return END
    return 'developer'


g = StateGraph(State)
g.add_node('qa_writer', qa_writer)
g.add_node('developer', developer)
g.add_node('run_tests', run_tests)
g.set_entry_point('qa_writer')
g.add_edge('qa_writer', 'developer')
g.add_edge('developer', 'run_tests')
g.add_conditional_edges('run_tests', route)
app = g.compile()

import sqlite3
import json


def init_db():
    db = sqlite3.connect('runs.db')
    db.execute('create table if not exists runs ('
               'id integer primary key autoincrement, ts text, task text, '
               'passed integer, attempts integer, tests text, code text, report text)')
    db.commit()
    return db


TASKS = [
    'Write is_palindrome(s) that ignores case and spaces',
    'Write fizzbuzz(n) that returns a list of strings for numbers 1 to n',
    'Write word_count(text) that returns a dict of word frequencies, ignoring case',
    'Write factorial(n) that returns n factorial and raises ValueError for negative n',
    'Write is_prime(n) that returns True if n is a prime number',
    'Write reverse_words(s) that reverses the order of words in a sentence',
    'Write flatten(lst) that flattens a nested list of any depth into one list',
    'Write fibonacci(n) that returns the first n Fibonacci numbers as a list',
    'Write is_anagram(a, b) that checks if two strings are anagrams, ignoring case and spaces',
    'Write celsius_to_fahrenheit(c) that converts a temperature',
]


if __name__ == '__main__':
    print('Keys loaded:', len(KEYS))
    print('Using Python:', sys.executable)
    db = init_db()
    passed_count = 0

    for n, task in enumerate(TASKS, start=1):
        print('\n[' + str(n) + '/' + str(len(TASKS)) + ']', task)
        try:
            result = app.invoke({'task': task, 'tests': '', 'code': '',
                                 'report': '', 'passed': False, 'attempts': 0})
        except Exception as e:
            print('   ERROR:', e)
            continue

        db.execute('insert into runs (ts, task, passed, attempts, tests, code, report) '
                   'values (?,?,?,?,?,?,?)',
                   (time.ctime(), task, int(result['passed']), result['attempts'],
                    result['tests'], result['code'], result['report'][-500:]))
        db.commit()

        if result['passed']:
            passed_count += 1
        print('   ', 'PASS' if result['passed'] else 'FAIL', '| attempts:', result['attempts'])
        time.sleep(3)  # gentle on the free rate limits

    print('\nDone:', passed_count, 'of', len(TASKS), 'passed. Saved in runs.db')
    print('Keys loaded:', len(KEYS))
    print('Using Python:', sys.executable)
    result = app.invoke({'task': 'Write is_palindrome(s) that ignores case and spaces',
                         'tests': '', 'code': '', 'report': '', 'passed': False, 'attempts': 0})
    print('Passed:', result['passed'], '| Attempts:', result['attempts'])
    print('--- Final code ---')
    print(result['code'])
    print('--- Tests ---')
    print(result['tests'])
    print('--- Last test report ---')
    print(result['report'])