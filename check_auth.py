import sys, base64, urllib.request, urllib.error

base, user, pw = sys.argv[1], sys.argv[2], sys.argv[3]


def get(path, auth=None):
    req = urllib.request.Request(base + path)
    if auth:
        req.add_header('Authorization', 'Basic ' + base64.b64encode(auth.encode()).decode())
    try:
        return urllib.request.urlopen(req, timeout=8).status
    except urllib.error.HTTPError as e:
        return e.code


for path in ('/', '/services', '/admin', '/bookings', '/docs'):
    print(path, '| no login ->', get(path), '| with login ->', get(path, user + ':' + pw))
print('wrong password on /admin ->', get('/admin', user + ':wrong'))