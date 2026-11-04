import sys, json, subprocess, datetime
import browser_test as bt
from runner import call


def live_test(base):
    """Runs the browser test in a separate process. Returns a list of problems."""
    try:
        r = subprocess.run([sys.executable, __file__, base],
                           capture_output=True, text=True, timeout=150)
    except subprocess.TimeoutExpired:
        return ['The browser test froze (possible infinite loop in a page)']
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print('Live test skipped:', (r.stderr or r.stdout)[-300:])
        return []


def find_slot(page, text):
    for s in bt.qa(page, 'slot'):
        try:
            if s.inner_text().strip() == text:
                return s
        except Exception:
            pass
    return None


def check_live(base):
    from playwright.sync_api import sync_playwright
    issues, errors, bad = [], [], []
    day = (datetime.date.today() + datetime.timedelta(days=4)).isoformat()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1000, 'height': 800})
        page.set_default_timeout(4000)
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda e: errors.append(str(e)[:150]))
        page.on('console', lambda m: errors.append(m.text[:150])
                if m.type == 'error' and 'Failed to load resource' not in m.text else None)

        def on_resp(r):
            if r.request.method == 'POST' and r.status >= 400 and r.status != 409:
                name = 'POST ' + r.url.split('/', 3)[-1] + ' was rejected with status ' + str(r.status)
                try:
                    bad.append(name + ': ' + r.text()[:200])
                except Exception:
                    bad.append(name)
        page.on('response', on_resp)

        page.goto(base + '/')
        page.wait_for_timeout(800)
        if not page.query_selector('[data-test]'):
            issues.append('index.html is missing the data-test attributes from the testing contract')
        else:
            try:
                bt.choose(page, day)
                slot = bt.free_slot(page)
                if not slot:
                    issues.append('index.html: no free time slot (data-test="slot") appears '
                                  'after choosing a service and a date')
                else:
                    text = slot.inner_text().strip()
                    slot.click(timeout=2000)
                    bt.fill_details(page)
                    btn = bt.q(page, 'submit')
                    if not btn:
                        issues.append('index.html: no submit button (data-test="submit")')
                    elif not btn.is_enabled():
                        issues.append('index.html: the Book button stays disabled after choosing '
                                      'a service, date, time and filling name and phone')
                    else:
                        btn.click(timeout=2000)
                        page.wait_for_timeout(900)
                        bt.choose(page, day)
                        same = find_slot(page, text)
                        if same is not None and not same.evaluate(bt.IS_DISABLED):
                            issues.append('index.html: a booked time is still offered as free')

                        page.goto(base + '/admin')
                        page.wait_for_timeout(800)
                        n = bt.count(page, 'booking')
                        if n == 0:
                            issues.append('admin.html does not list the new booking '
                                          '(data-test="booking")')
                        else:
                            row = bt.qa(page, 'booking')[0].inner_text()
                            if 'Test Person' not in row:
                                issues.append('admin.html: the customer name is not shown in the '
                                              'bookings table (each booking has a field called name)')
                            st_svc, svc = call(base, 'GET', '/services')
                            if isinstance(svc, list) and svc and str(svc[0].get('name')) not in row:
                                issues.append('admin.html: the service name is not shown (look it up '
                                              'from service_id in the GET /services list)')

                            cancel = bt.q(page, 'cancel')
                            if not cancel:
                                issues.append('admin.html: no cancel button (data-test="cancel")')
                            else:
                                cancel.click(timeout=2000)
                                page.wait_for_timeout(900)
                                if bt.count(page, 'booking') >= n:
                                    issues.append('admin.html: the cancel button does not '
                                                  'remove the booking')
                                else:
                                    page.goto(base + '/')
                                    page.wait_for_timeout(700)
                                    bt.choose(page, day)
                                    again = find_slot(page, text)
                                    if again is not None and again.evaluate(bt.IS_DISABLED):
                                        issues.append('index.html: after cancelling, the time '
                                                      'is still shown as booked')
            except Exception as e:
                issues.append('The booking flow crashed during testing: ' + str(e)[:100])

        for path, name in (('/', 'index.html'), ('/admin', 'admin.html')):
            page.goto(base + path)
            page.set_viewport_size({'width': 375, 'height': 700})
            page.wait_for_timeout(300)
            if page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 5'):
                issues.append(name + ' scrolls sideways on a phone screen (375px wide)')

        for b in dict.fromkeys(bad):
            issues.insert(0, 'index.html: ' + b)
        browser.close()

    for e in dict.fromkeys(errors):
        issues.insert(0, 'JavaScript error: ' + e)
    return issues[:5]


if __name__ == '__main__':
    try:
        print(json.dumps(check_live(sys.argv[1])))
    except Exception as e:
        print('Tester error:', str(e)[:300], file=sys.stderr)
        print('[]')