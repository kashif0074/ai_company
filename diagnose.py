import re, pathlib
from runner import start_server, stop_server, call

folders = sorted([p for p in pathlib.Path('workspace').iterdir() if (p / 'server.py').exists()],
                 key=lambda p: p.stat().st_mtime, reverse=True)
if not folders:
    raise SystemExit('No generated project with server.py found in workspace')
f = folders[0]
print('Project:', f)

server = (f / 'server.py').read_text(encoding='utf-8')
index = (f / 'index.html').read_text(encoding='utf-8')

print('\n--- What the SERVER expects (Pydantic model) ---')
for m in re.finditer(r'class\s+\w+\(BaseModel\):.*?(?=\n\S|\Z)', server, re.S):
    print(m.group(0))

print('\n--- What the PAGE sends (code around JSON.stringify) ---')
for m in re.finditer(r'JSON\.stringify', index):
    print(index[max(0, m.start() - 300): m.end() + 300])
    print('-----')

print('\n--- Asking the server what it requires ---')
proc, base, err = start_server(f)
if err:
    print('Server did not start:', err)
else:
    status, reply = call(base, 'POST', '/bookings', {})
    print('POST /bookings with an empty body ->', status)
    print(reply)
    stop_server(proc)