import sys, pathlib, datetime
from playwright.sync_api import sync_playwright

path = sys.argv[1]
day = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page()
    page.set_default_timeout(4000)
    page.on('pageerror', lambda e: print('PAGE ERROR:', str(e)[:200]))
    page.on('console', lambda m: print('CONSOLE', m.type + ':', m.text[:200])
            if m.type in ('error', 'warning') else None)
    page.goto(pathlib.Path(path).resolve().as_uri())
    page.wait_for_timeout(500)

    def state(label):
        off = page.evaluate("document.getElementById('bookBtn').disabled")
        print(label, '-> Book button disabled =', off)

    state('start')
    page.click('#services .card')
    state('after service click')
    page.fill('#datePicker', day)
    page.dispatch_event('#datePicker', 'change')
    page.wait_for_timeout(300)
    print('time slots shown:', page.locator('#slots .slot').count())
    state('after date')
    page.locator('#slots .slot:not(.disabled)').first.click()
    state('after slot click')
    page.fill('#name', 'Test Person')
    page.fill('#phone', '3001234567')
    page.wait_for_timeout(300)
    state('after name + phone')
    b.close()