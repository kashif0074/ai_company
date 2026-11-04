import sys, json, time, atexit, socket, subprocess, datetime, pathlib
import urllib.request, urllib.error

_procs = []


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def call(base, method, path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(base + path, data=body, method=method,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            status, raw = r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return 0, str(e)
    try:
        return status, json.loads(raw)
    except Exception:
        return status, None


def stop_server(proc):
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=4)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def stop_all():
    for p in _procs:
        stop_server(p)


atexit.register(stop_all)


def start_server(folder):
    """Starts the generated server. Returns (process, base_url, error_text)."""
    folder = pathlib.Path(folder).resolve()
    port = free_port()
    base = 'http://127.0.0.1:' + str(port)
    log_path = folder / 'server.log'
    logf = open(log_path, 'w')
    proc = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'server:app',
                             '--host', '127.0.0.1', '--port', str(port)],
                            cwd=str(folder), stdout=logf, stderr=subprocess.STDOUT)
    logf.close()
    _procs.append(proc)
    last = None
    for _ in range(40):
        if proc.poll() is not None:
            break
        last, _data = call(base, 'GET', '/services')
        if last == 200:
            return proc, base, ''
        time.sleep(0.5)
    stop_server(proc)
    try:
        tail = log_path.read_text(errors='replace')[-500:]
    except Exception:
        tail = ''
    return None, base, ('The server failed to start, or GET /services did not return 200 (last status '
                        + str(last) + '). Log: ' + tail)


def slot_time(s):
    return s.get('time') if isinstance(s, dict) else None


def api_test(base):
    """Tests the generated API. Returns a list of problems."""
    issues = []
    day = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()

    st, services = call(base, 'GET', '/services')
    if (st != 200 or not isinstance(services, list) or not services or
            not all(isinstance(s, dict) and {'id', 'name', 'price'} <= set(s) for s in services)):
        return ['GET /services must return a list of {id, name, price}']

    st, slots = call(base, 'GET', '/slots?date=' + day)
    if (st != 200 or not isinstance(slots, list) or not slots or
            not all(isinstance(s, dict) and 'time' in s and 'available' in s for s in slots)):
        return ['GET /slots?date=YYYY-MM-DD must return a list of {time, available}']
    free = [s['time'] for s in slots if s['available']]
    if not free:
        return ['GET /slots shows no available time for a future date']

    body = {'service_id': services[0]['id'], 'date': day, 'time': free[0],
            'name': 'Api Test', 'phone': '3001234567'}
    st, res = call(base, 'POST', '/bookings', body)
    if st != 201 or not isinstance(res, dict) or 'id' not in res:
        return ['POST /bookings with valid data must return status 201 and {id, message} (got '
                + str(st) + ')']
    bid = res['id']

    st2, _x = call(base, 'POST', '/bookings', body)
    if st2 != 409:
        issues.append('Booking the same date and time twice must return 409 (got ' + str(st2) + ')')

    bad = dict(body)
    bad['time'] = free[1] if len(free) > 1 else free[0]
    bad['phone'] = '123456789'
    st3, res3 = call(base, 'POST', '/bookings', bad)
    if st3 not in (400, 422):
        issues.append('A phone number that is not exactly 10 digits must be rejected with 400 (got '
                      + str(st3) + ')')
        if st3 == 201 and isinstance(res3, dict) and 'id' in res3:
            call(base, 'DELETE', '/bookings/' + str(res3['id']))

    st4, lst = call(base, 'GET', '/bookings')
    if (st4 != 200 or not isinstance(lst, list) or
            not any(isinstance(b, dict) and b.get('id') == bid for b in lst)):
        issues.append('GET /bookings must list the new booking')

    st5, slots2 = call(base, 'GET', '/slots?date=' + day)
    if isinstance(slots2, list) and any(isinstance(s, dict) and s.get('time') == free[0]
                                        and s.get('available') for s in slots2):
        issues.append('A booked time must show available=false in GET /slots')

    st6, _y = call(base, 'DELETE', '/bookings/' + str(bid))
    if st6 != 200:
        issues.append('DELETE /bookings/{id} must return 200 (got ' + str(st6) + ')')
    else:
        st7, slots3 = call(base, 'GET', '/slots?date=' + day)
        if isinstance(slots3, list) and any(isinstance(s, dict) and s.get('time') == free[0]
                                            and not s.get('available') for s in slots3):
            issues.append('After cancelling, the time must be available again in GET /slots')

    st8, _z = call(base, 'GET', '/slots?date=not-a-date')
    if st8 not in (400, 422):
        issues.append('GET /slots with an invalid date must return 400 (got ' + str(st8) + ')')

    for path, name in (('/', 'index.html'), ('/admin', 'admin.html')):
        stp, _w = call(base, 'GET', path)
        if stp != 200:
            issues.append('GET ' + path + ' must serve ' + name + ' (got ' + str(stp) + ')')
    return issues[:5]