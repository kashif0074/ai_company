import sys, pathlib
from company2 import run_full
from runner import stop_server

GOALS = [
    'Make an online booking system for a dental clinic with an admin page',
    'Make an online booking system for a barber shop with an admin page',
    'Make an online booking system for a yoga studio with an admin page',
    'Make an online booking system for a car wash with an admin page',
    'Make an online booking system for a massage spa with an admin page',
    'Make an online booking system for a tutoring center with an admin page',
    'Make an online booking system for a pet grooming salon with an admin page',
    'Make an online booking system for a photography studio with an admin page',
    'Make an online booking system for a physiotherapy clinic with an admin page',
    'Make an online booking system for a nail salon with an admin page',
    'Make an online booking system for a driving school with an admin page',
    'Make an online booking system for a tattoo studio with an admin page',
    'Make an online booking system for a veterinary clinic with an admin page',
    'Make an online booking system for a personal training gym with an admin page',
    'Make an online booking system for a music lessons school with an admin page',
    'Make an online booking system for an eye care clinic with an admin page',
    'Make an online booking system for a bike repair shop with an admin page',
    'Make an online booking system for a legal consultation office with an admin page',
    'Make an online booking system for a language school with an admin page',
    'Make an online booking system for a mobile phone repair shop with an admin page',
]

done_file = pathlib.Path('built_goals.txt')
done = set(done_file.read_text(encoding='utf-8').splitlines()) if done_file.exists() else set()

count = int(sys.argv[1]) if len(sys.argv) > 1 else 3
todo = [g for g in GOALS if g not in done][:count]
print('Builds to run:', len(todo))


def log(agent, msg):
    print('   ', agent + ':', msg[:160], flush=True)


passed = 0
for n, goal in enumerate(todo, 1):
    print('\n[' + str(n) + '/' + str(len(todo)) + ']', goal, flush=True)
    try:
        r = run_full(goal, log)
    except KeyboardInterrupt:
        print('Stopped by you.')
        break
    except Exception as e:
        print('   ERROR:', str(e)[:200])
        if 'exhausted' in str(e).lower():
            print('All Groq keys are used up. Try again later.')
            break
        continue
    if r.get('proc'):
        stop_server(r['proc'])
    with open(done_file, 'a', encoding='utf-8') as f:
        f.write(goal + '\n')
    passed += int(r['passed'])
    print('   ', 'PASSED, saved 3 examples' if r['passed'] else 'FAILED: ' + '; '.join(i[:100] for i in r['issues'][:2]))

print('\nPassed', passed, 'of', len(todo))