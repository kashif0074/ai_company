"""Command-line builder: python build_general.py "describe the website you want" """
import sys

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass
from general.company3 import run_general
from general.tester import stop_proc


def log(agent, msg):
    print('  ' + agent + ': ' + msg, flush=True)


goal = ' '.join(sys.argv[1:]).strip()
if not goal:
    goal = input('Describe the website you want: ').strip()

result = run_general(goal, log)
print('\nFolder:', result['folder'])
print('Passed all checks:', result['passed'])
for i in result['issues']:
    print(' - open issue:', i)
for n in result['notes']:
    print(' - note:', n)
if result['url']:
    print('Live preview: %s  (admin: %s / %s)' % (result['url'], result['admin_email'], result['admin_password']))
    input('Press Enter to stop the preview...')
stop_proc(result['proc'])
