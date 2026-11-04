import re, time, pathlib, zipfile
from phase1 import ask
from browser_test import browser_test

MAX_FIXES = 2

CONTRACT = ('Testing contract (required): put these attributes on the elements. '
            'Each service choice: data-test="service". The date input: data-test="date". '
            'Every time slot element: data-test="slot" (a booked slot must get the disabled '
            'attribute or the class disabled). The name input: data-test="name". '
            'The phone input: data-test="phone". The submit button: data-test="submit". '
            'Every saved booking in the list: data-test="booking". '
            'The cancel button inside each booking: data-test="cancel". ')


def extract_html(text):
    low = text.lower()
    s = low.find('<!doctype')
    if s == -1:
        s = low.find('<html')
    e = low.rfind('</html>')
    if s == -1 or e == -1:
        return ''
    return text[s:e + 7]


def auto_fix(html):
    meta = '<meta name="viewport" content="width=device-width, initial-scale=1">'
    if 'name="viewport"' not in html.lower() and "name='viewport'" not in html.lower():
        m = re.search(r'<head[^>]*>', html, re.I)
        if m:
            html = html[:m.end()] + meta + html[m.end():]
        else:
            html = html.replace('<html>', '<html><head>' + meta + '</head>', 1)
    return html


def security_scan(html):
    issues = []
    low = html.lower()
    if 'eval(' in low:
        issues.append('Uses eval()')
    if 'document.write' in low:
        issues.append('Uses document.write')
    if re.search(r'<script[^>]+src=', low):
        issues.append('Loads an external script')
    if re.search(r'<link[^>]+href=.http', low):
        issues.append('Loads an external stylesheet')
    return issues


def run_company(goal, log):
    t0 = int(time.time())
    slug = re.sub(r'[^a-z0-9]+', '-', goal.lower())[:30].strip('-') or 'project'
    folder = pathlib.Path('workspace') / (slug + '-' + str(t0))
    folder.mkdir(parents=True, exist_ok=True)

    is_booking = any(w in goal.lower() for w in ('book', 'appointment', 'reserv', 'schedul'))
    mode = 'booking' if is_booking else 'basic'
    contract = CONTRACT if is_booking else ''

    log('CEO', 'Reading the request and planning...')
    plan = ask('You are the CEO of a small software company. Client request: ' + goal +
               ' Write a short plan listing the 4-6 key features of a single-page website. '
               'Plain bullet points, max 120 words.')

    log('Product Manager', 'Writing requirements...')
    reqs = ask('You are a product manager. Client request: ' + goal + ' Plan: ' + plan +
               ' Write clear requirements as short user stories and acceptance criteria. '
               'The site is a single HTML file with data in localStorage: no payments, no email, '
               'no server. Max 150 words.')

    log('Architect', 'Designing the page...')
    design = ask('You are a software architect. Requirements: ' + reqs +
                 ' Describe the page layout, the data stored in the browser (localStorage), '
                 'and the main JavaScript functions needed. Max 150 words.')

    spec = (plan + ' ' + reqs + ' ' + design)[:2500]

    build = ('You are a senior front-end developer. Client request: ' + goal + ' Spec: ' + spec +
             ' Build a complete single-file website: one index.html with inline CSS and inline '
             'JavaScript. No external libraries, fonts, images or links. Compact: under 200 lines. '
             'If the site takes bookings or data, store it in localStorage inside try/catch, validate '
             'the form, prevent double booking of the same date and time, and show existing bookings '
             'with a cancel button. Never overwrite document.body. Responsive, clean modern look. '
             + contract +
             'Return only the HTML, starting with <!DOCTYPE html>.')

    log('Developer', 'Writing the website code...')
    html = extract_html(ask(build))
    if not html:
        log('Developer', 'Answer was cut off, retrying with a shorter version...')
        html = extract_html(ask(build + ' Keep it SHORT, under 150 lines.'))
    if not html:
        raise RuntimeError('Developer could not produce a complete page. Please try again.')
    html = auto_fix(html)

    passed = False
    issues = []
    for rnd in range(1, MAX_FIXES + 2):
        log('QA', 'Testing the page in a real browser (round ' + str(rnd) + ')...')
        issues = browser_test(html, mode)
        log('Security', 'Scanning the code...')
        issues += security_scan(html)
        if not issues:
            passed = True
            log('QA', 'All checks passed.')
            break
        log('QA', str(len(issues)) + ' issues: ' + '; '.join(issues))
        if rnd > MAX_FIXES:
            break

        log('Developer', 'Fixing the issues...')
        fix_prompt = ('Apply ALL of these fixes to the website and return the complete corrected HTML only, '
                      'starting with <!DOCTYPE html> and ending with </html>. No explanations. '
                      'Do not remove existing features. Keep it under 200 lines. ' + contract +
                      'Issues: ' + '; '.join(issues) + ' Current HTML: ' + html)
        fixed = ''
        for attempt in range(2):
            reply = ask(fix_prompt)
            fixed = extract_html(reply)
            if fixed:
                break
            log('Developer', 'The reply was not a full page (' + str(len(reply)) +
                ' characters, ends with: ' + reply[-40:].replace('\n', ' ') + '). Retrying...')
        if fixed:
            html = auto_fix(fixed)
        else:
            log('Developer', 'Could not get a complete fixed page, keeping the previous version.')
            break

    log('DevOps', 'Saving the project files...')
    spec_md = '# Spec\n\n## Plan\n' + plan + '\n\n## Requirements\n' + reqs + '\n\n## Design\n' + design
    (folder / 'index.html').write_text(html, encoding='utf-8')
    (folder / 'spec.md').write_text(spec_md, encoding='utf-8')
    (folder / 'README.md').write_text(
        '# ' + goal + '\n\nOpen index.html in a browser.\n\nQA passed: ' + str(passed) + '\n',
        encoding='utf-8')
    zip_path = folder / 'project.zip'
    with zipfile.ZipFile(zip_path, 'w') as z:
        for name in ('index.html', 'spec.md', 'README.md'):
            z.write(folder / name, name)

    log('CEO', 'Project delivered.' if passed else 'Delivered, with some open issues.')
    return {'folder': str(folder), 'html': html, 'spec': spec_md,
            'zip': str(zip_path), 'passed': passed, 'issues': issues}