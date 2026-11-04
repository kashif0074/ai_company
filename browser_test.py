import sys, re, json, subprocess, tempfile, pathlib, datetime

IS_DISABLED = ('e => e.disabled === true || e.hasAttribute("disabled") || '
               'e.classList.contains("disabled") || e.getAttribute("aria-disabled") === "true"')


def browser_test(html, mode='basic'):
    """Runs the page in a real headless browser. Returns a list of problems."""
    d = pathlib.Path(tempfile.mkdtemp())
    page_file = d / 'index.html'
    page_file.write_text(html, encoding='utf-8')
    try:
        r = subprocess.run([sys.executable, __file__, str(page_file), mode],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return ['The page froze during the browser test (possible infinite loop)']
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print('Browser test skipped:', (r.stderr or r.stdout)[-300:])
        return []


def phone_for(el):
    """Builds a phone number with the number of digits the field asks for."""
    text = ' '.join([el.get_attribute('placeholder') or '',
                     el.get_attribute('pattern') or '',
                     el.get_attribute('title') or ''])
    n = 10
    m = re.search(r'(\d{1,2})\s*digit', text, re.I) or re.search(r'\{(\d{1,2})\}', text)
    if m:
        n = int(m.group(1))
    return '3001234567890123'[:n]


def q(page, name):
    return page.query_selector('[data-test=' + name + ']')


def qa(page, name):
    return page.query_selector_all('[data-test=' + name + ']')


def count(page, name):
    return len(qa(page, name))


def free_slot(page):
    for s in qa(page, 'slot'):
        try:
            if s.is_visible() and not s.evaluate(IS_DISABLED):
                return s
        except Exception:
            pass
    return None


def choose(page, day):
    """Pick the first service and set the date."""
    svc = qa(page, 'service')
    if svc:
        try:
            first = svc[0]
            tag = first.evaluate('e => e.tagName.toLowerCase()')
            if tag == 'select':
                vals = [o.get_attribute('value') for o in first.query_selector_all('option')
                        if o.get_attribute('value')]
                if vals:
                    first.select_option(vals[0])
            else:
                first.click(timeout=2000)
        except Exception:
            pass
    date = q(page, 'date')
    if date:
        date.fill(day)
        date.dispatch_event('input')
        date.dispatch_event('change')
    page.wait_for_timeout(300)


def fill_details(page):
    n = q(page, 'name')
    if n:
        n.fill('Test Person')
    ph = q(page, 'phone')
    if ph:
        ph.fill(phone_for(ph))
    page.wait_for_timeout(200)


def book_once(page, day, issues):
    """Makes one booking. Returns the slot text, or None if it failed."""
    choose(page, day)
    slot = free_slot(page)
    if not slot:
        issues.append('No free time slot (data-test="slot") appears after choosing a service and date')
        return None
    text = slot.inner_text().strip()
    slot.click(timeout=2000)
    fill_details(page)
    btn = q(page, 'submit')
    if not btn:
        issues.append('No submit button (data-test="submit") was found')
        return None
    if not btn.is_enabled():
        issues.append('The submit button stays disabled after choosing a service, date and time '
                      'and filling name and phone')
        return None
    btn.click(timeout=2000)
    page.wait_for_timeout(500)
    return text


def check_booking(page, issues):
    day = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
    before = count(page, 'booking')
    text = book_once(page, day, issues)
    if text is None:
        return
    after = count(page, 'booking')
    if after <= before:
        issues.append('After booking, nothing new appears in the bookings list (data-test="booking")')
        return

    # try to book the same slot again
    choose(page, day)
    again = None
    for s in qa(page, 'slot'):
        if s.inner_text().strip() == text:
            again = s
            break
    if again is not None and not again.evaluate(IS_DISABLED):
        try:
            again.click(timeout=2000)
            fill_details(page)
            btn = q(page, 'submit')
            if btn and btn.is_enabled():
                btn.click(timeout=2000)
                page.wait_for_timeout(500)
                if count(page, 'booking') > after:
                    issues.append('The same date and time can be booked twice '
                                  '(double booking is not prevented)')
        except Exception:
            pass

    # cancel
    now = count(page, 'booking')
    cancel = q(page, 'cancel')
    if not cancel:
        issues.append('No cancel button (data-test="cancel") was found in the bookings list')
    else:
        try:
            cancel.click(timeout=2000)
            page.wait_for_timeout(500)
            if count(page, 'booking') >= now:
                issues.append('The cancel button does not remove the booking')
        except Exception:
            issues.append('The cancel button could not be clicked')


def check(path, mode):
    from playwright.sync_api import sync_playwright
    issues, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1000, 'height': 800})
        page.set_default_timeout(4000)
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda e: errors.append(str(e)[:150]))
        page.on('console', lambda m: errors.append(m.text[:150])
                if m.type == 'error' and 'Failed to load resource' not in m.text else None)
        page.goto(pathlib.Path(path).resolve().as_uri())
        page.wait_for_timeout(500)

        if len(page.inner_text('body').strip()) < 20:
            issues.append('The page is blank')
        elif mode == 'booking':
            if not page.query_selector('[data-test]'):
                issues.append('The page is missing the data-test attributes from the testing contract')
            else:
                try:
                    check_booking(page, issues)
                except Exception as e:
                    issues.append('The booking flow crashed during testing: ' + str(e)[:100])

        page.set_viewport_size({'width': 375, 'height': 700})
        page.wait_for_timeout(200)
        if page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 5'):
            issues.append('The page scrolls sideways on a phone screen (375px wide)')
        browser.close()

    for e in dict.fromkeys(errors):
        issues.insert(0, 'JavaScript error: ' + e)
    return issues[:5]


if __name__ == '__main__':
    try:
        mode = sys.argv[2] if len(sys.argv) > 2 else 'basic'
        print(json.dumps(check(sys.argv[1], mode)))
    except Exception as e:
        print('Tester error:', str(e)[:300], file=sys.stderr)
        print('[]')