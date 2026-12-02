import sys, pathlib
from company2 import py_issues, contract_issues
from runner import start_server, stop_server, api_test
from live_test import live_test

folder = pathlib.Path(sys.argv[1])
(folder / 'bookings.db').unlink(missing_ok=True)

server = (folder / 'server.py').read_text(encoding='utf-8-sig')
index = (folder / 'index.html').read_text(encoding='utf-8-sig')
issues = py_issues(server)
if not issues:
    proc, base, err = start_server(folder)
    if err:
        issues.append(err[:300])
    else:
        issues += api_test(base)
        if not issues:
            issues += live_test(base)
        stop_server(proc)
issues += contract_issues(index)
print('PASSED all checks' if not issues else 'FAILED:')
for i in issues:
    print(' -', i[:200])