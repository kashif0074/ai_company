"""General website builder: any requirements in, a working multi-page site with a backend out.

Agents:  CEO (requirements) -> Architect (4 small steps) -> Designer -> Backend Developer (custom endpoints)
         -> Frontend Developers (pages written in small parts) -> QA + Auditor -> repairs -> DevOps
"""

import re, ast, json, time, hashlib, secrets, pathlib

from phase1 import ask, grab
from general import spec as S
from general import assemble as A
from general import tester as T

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAX_FIXES = 3
MAX_GOAL = 24000
CHUNK_CHARS = 3200
PART_SIZE = 5
FENCE = chr(96) * 3

def parse_json(text):
    m = re.search(r'\{.*\}', text or '', re.S)
    if not m:
        return None
    raw = m.group(0)
    for attempt in (raw, re.sub(r',\s*([}\]])', r'\1', raw)):
        try:
            return json.loads(attempt)
        except Exception:
            pass
    return None


def rm_db(folder):
    """Deletes the test database (ignored if Windows still has it open)."""
    try:
        (folder / 'site.db').unlink(missing_ok=True)
    except OSError:
        pass


def py_problems(code):
    try:
        ast.parse(code)
    except SyntaxError as e:
        return 'syntax error on line %s: %s' % (e.lineno, e.msg)
    for bad in ('os.system', 'subprocess', 'eval(', 'exec(', '__import__', 'open('):
        if bad in code:
            return 'uses %s, which is not allowed' % bad
    if 'router' not in code:
        return 'there is no variable named router'
    return ''


# ----------------------------------------------------------------- the agents


def parse_list(text):
    m = re.search(r'\[.*\]', text or '', re.S)
    if not m:
        return None
    for attempt in (m.group(0), re.sub(r',\s*([}\]])', r'\1', m.group(0))):
        try:
            data = json.loads(attempt)
            return data if isinstance(data, list) else None
        except Exception:
            pass
    return None


# ----------------------------------------------------------- the CEO (requirements)

def split_goal(goal, size=CHUNK_CHARS):
    chunks, cur = [], ''
    for line in goal.splitlines(True):
        while len(line) > size:
            if cur:
                chunks.append(cur)
                cur = ''
            chunks.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) > size and cur:
            chunks.append(cur)
            cur = ''
        cur += line
    if cur.strip():
        chunks.append(cur)
    return chunks or [goal]


def reqs_text(reqs):
    return '\n'.join('%s: %s' % (r['id'], r['text']) for r in reqs)


def ceo_requirements(goal, log):
    """Reads the client's text in chunks and returns atomic, numbered requirements. Nothing is dropped."""
    chunks = split_goal(goal)
    raw_items, unavailable = [], []
    for n, chunk in enumerate(chunks, 1):
        prompt = (
            'You are the CEO of a web agency. Below is part %d of %d of what a client wrote about their website. It may '
            'be long, vague or badly formatted. List every individual requirement in it as an ATOMIC item: one thing '
            'the finished website must have or do (a page, a section, a feature, a rule, a piece of data, a '
            'permission, a style or brand demand). Rules: keep every detail (names, numbers, prices, colors, exact '
            'wording of headlines); do not merge unrelated things; do not drop anything; a heading is context for the '
            'lines under it, not a requirement by itself; lines of one list or one quote belong to one item. '
            'Give each item a scope: "global" for rules that apply to the whole site (colors, fonts, look and feel, responsiveness, '
            'technology such as Bootstrap or localStorage, restrictions such as "no admin panel" or "no database", the '
            'number of pages, navigation rules) and "page" for things a visitor sees or does on a specific page. '
            'Return ONLY JSON: {"requirements": [{"text": "...", "scope": "page|global"}], "unavailable": ["requirement that needs an outside '
            'service we cannot connect (real payments, real emails or SMS, maps or GPS, live chat, third-party logins, '
            'video calls, real photographs) and what we build instead"]}\n\nClient text, part %d of %d:\n%s'
            % (n, len(chunks), n, len(chunks), chunk))
        data = None
        for _ in range(2):
            data = parse_json(ask(prompt))
            if isinstance(data, dict) and data.get('requirements'):
                break
            prompt += '\nReturn ONLY valid JSON.'
        if isinstance(data, dict) and data.get('requirements'):
            raw_items += data['requirements']
            unavailable += [str(x)[:160] for x in (data.get('unavailable') or [])]
        else:
            log('CEO', 'Part %d of your text could not be read as JSON, so it is split by lines instead.' % n)
            raw_items += S.requirements_from_text(chunk, as_texts=True)
    reqs = S.normalize_requirements(raw_items)
    seen, uniq = set(), []
    for u in unavailable:
        if u.lower() not in seen:
            seen.add(u.lower())
            uniq.append(u)
    return reqs, uniq[:10]


# --------------------------------------------------------- the Architect (4 small steps)

def ask_json(prompt, kind=parse_json, tries=2):
    for _ in range(tries):
        data = kind(ask(prompt))
        if data:
            return data
        prompt += '\nReturn ONLY valid JSON, with no text before or after it.'
    return None


def plan_outline(goal, reqs, unavailable):
    """Step 1: title, style and the pages, with every requirement id assigned to a page."""
    shape = {'title': 'name', 'tagline': 'short tagline', 'summary': 'two sentences', 'currency': '$',
             'style': {'mood': 'three words', 'primary': '#hex', 'accent': '#hex', 'bg': '#hex', 'text': '#hex'},
             'pages': [{'slug': 'index', 'title': 'Home', 'purpose': 'what the page is for',
                        'covers': ['R1', 'R2'], 'requires_login': False}],
             'platform_covered': ['ids of requirements the built-in admin panel or accounts already satisfy']}
    page_reqs = [r for r in reqs if r.get('scope') != 'global']
    rules = [r['text'] for r in reqs if r.get('scope') == 'global']
    o = S.detect_options(reqs, goal)
    extra = ''
    if o['page_count']:
        extra += '- The client wants EXACTLY %d pages, no more and no fewer, named as the client listed them.\n' % o['page_count']
    if o['static_mode']:
        extra += '- The site has no server and no database; data is kept in the visitor\'s browser. No accounts, no login pages.\n'
    if o['single_file']:
        extra += ('- The whole site is ONE HTML file with one view per page, shown one at a time by a built-in router '
                  '(no page reloads). The menu, hamburger button, dark/light toggle, sticky header, footer, Tailwind '
                  'styling and responsiveness are built in: never make pages for them. A view for every page the client '
                  'named, in the order given.\n')
    if not o['admin_enabled']:
        extra += '- The client does not want an admin panel; do not create admin pages and leave platform_covered empty.\n'
    for limit in (170, 90):
        listing = '\n'.join('%s: %s' % (r['id'], r['text'][:limit]) for r in page_reqs)
        prompt = (
            'You are the software architect of a web agency. Step 1 of 4: the site outline. The platform gives every '
            'site accounts (register, login, an admin account), a database with an admin panel where the admin can '
            'view, add, edit and delete every record, and pages written in HTML/CSS/JavaScript.\n'
            'Return ONLY JSON shaped like this: ' + json.dumps(shape) + '\nRules:\n'
            '- EVERY requirement id below must appear in the "covers" of at least one page, or in "platform_covered" '
            'when it is only about the admin managing data (editing prices, viewing orders, deleting messages). '
            'Do not invent ids.\n'
            '- At most 7 requirements per page: when a page would have more, create more pages. Maximum 12 pages. '
            'Honor a page count the client asked for. The first page has slug index.\n'
            '- A shop or ordering site normally has: home, menu or products, deals, cart (slug cart: the site then '
            'adds a Cart link with a live item count to the menu bar), checkout, order tracking, about, contact.\n'
            '- Pages that need a logged-in user have requires_login true.\n'
            '- Choose colors from the client text if given (blue, white and grey mean real blue/white/grey hex values), '
            'otherwise ones that suit the subject; hex only.\n' + extra +
            '- Site-wide rules (they apply to every page; do NOT put them in covers): ' + (' | '.join(r[:120] for r in rules) or 'none') +
            '\n\nRequirements:\n' + listing + '\n\nNot available as real services:\n' + ('\n'.join(unavailable) or 'none'))
        data = ask_json(prompt)
        if isinstance(data, dict) and data.get('pages'):
            n = len([p for p in data['pages'] if isinstance(p, dict)])
            if o['page_count'] and n != o['page_count']:
                fixed = ask_json(prompt + '\nYour previous answer had %d pages but exactly %d are required. Return the '
                                 'complete corrected JSON.' % (n, o['page_count']))
                if isinstance(fixed, dict) and len([p for p in fixed.get('pages', []) if isinstance(p, dict)]) == o['page_count']:
                    data = fixed
            return data
    raise RuntimeError('The Architect could not produce a plan. This usually means the AI model refused or hit its '
                       'free-tier limit. Wait a minute and press Build again, or use a model with a higher limit.')


def plan_data(outline, reqs):  # noqa
    """Step 2: the data tables (entities), access rules and which page uses which."""
    pages = '\n'.join('%s (%s): %s' % (p.get('slug'), p.get('title'), p.get('purpose')) for p in outline['pages']
                      if isinstance(p, dict))
    listing = '\n'.join('%s: %s' % (r['id'], r['text'][:150]) for r in reqs)
    shape = {'entities': [{'name': 'snake_case', 'label': 'Label',
                           'fields': [{'name': 'field_name', 'label': 'Label',
                                       'type': 'text|textarea|email|tel|url|number|boolean|date|select',
                                       'required': True, 'options': ['only for select'], 'min': 0, 'max': 10,
                                       'future_only': False, 'unique': False}],
                           'access': {'read': 'public|auth|owner|admin', 'create': 'public|auth|owner|admin',
                                      'update': 'public|auth|owner|admin', 'delete': 'public|auth|owner|admin'},
                           'unique_together': [['field_a', 'field_b']], 'show_to_visitors': True}],
             'uses': {'page_slug': ['entity_name']}}
    prompt = (
        'You are the software architect. Step 2 of 4: the data model. Return ONLY JSON shaped like this: ' +
        json.dumps(shape) + '\nRules:\n'
        '- Entities are the data the site stores or shows: menu items, products, deals, categories, orders, '
        'reservations, messages, subscribers, reviews, team members, posts, listings... Give each realistic fields '
        '(max 10). Use a select field for categories and statuses (with options). Add an image url field called '
        'image for anything shown with a picture.\n'
        '- Access: contact forms, newsletter sign-ups, guest orders: create=public, read=admin. Content shown to '
        'visitors (menu, deals, products): read=public, create/update/delete=admin. Data users own: create=auth, '
        'read=owner, update=owner, delete=owner. Use unique_together for slots that must not be double-booked.\n'
        '- An ordering site needs an order entity: customer name, phone, address, an items field (textarea holding '
        'the cart as JSON), total (number), payment_method (select: Cash on delivery, Card (demo)), status (select: '
        'Received, Preparing, Out for delivery, Delivered) and notes. Guests may order: create=public, read=admin; '
        'customers track an order through a custom endpoint, so no extra read access is needed.\n'
        '- "show_to_visitors" is true for entities whose records visitors see (they get sample content).\n'
        + ('- This site is stored in the visitor\'s browser: bookings, orders and messages are entities too (for example '
           'booking: customer_name, phone, package/destination as a select or text, travel_date, travelers number, '
           'total_price number, status select with options Pending, Confirmed). Everything is public.\n'
           if S.detect_options(reqs).get('static_mode') else '') +
        '- "uses": for every page slug list the entities it needs.\n\nPages:\n' + pages + '\n\nRequirements:\n' + listing)
    return ask_json(prompt) or {}


def plan_endpoints(outline, entities, reqs):
    """Step 3: extra Python endpoints for logic that plain create/read/update/delete cannot do."""
    listing = '\n'.join('%s: %s' % (r['id'], r['text'][:150]) for r in reqs)
    names = ', '.join('%s(%s)' % (e.get('name'), ', '.join(str(f.get('name')) for f in e.get('fields', [])
                                                             if isinstance(f, dict))) for e in entities if isinstance(e, dict))
    shape = {'custom_endpoints': [{'method': 'POST', 'path': '/quote', 'purpose': 'what it computes', 'auth': 'public',
                                   'example_request': {'key': 'value'}}]}
    prompt = (
        'You are the software architect. Step 3 of 4: extra endpoints. The data tables already support create, read, '
        'update and delete. Extra endpoints are only for logic they cannot do: price or delivery-fee calculation, '
        'applying a discount or coupon code, placing an order with server-side total check, tracking an order by id and '
        'phone, search with rules, reports, sending a status update. Return ONLY JSON: ' + json.dumps(shape) +
        ' Use {"custom_endpoints": []} when none are needed. Maximum 5, short paths, valid example_request, auth is '
        'public, auth or admin.\n\nEntities: ' + names + '\n\nRequirements:\n' + listing)
    data = ask_json(prompt)
    return data.get('custom_endpoints', []) if isinstance(data, dict) else []


def plan_seed(entity, outline):
    """Step 4: believable sample rows for one entity that visitors see."""
    fields = '; '.join('%s (%s%s)' % (f.get('name'), f.get('type', 'text'),
                                      ', options: ' + '/'.join(str(o) for o in f.get('options', [])) if f.get('options') else '')
                       for f in entity.get('fields', []) if isinstance(f, dict))
    prompt = (
        'You are the content writer of a web agency. Step 4 of 4: sample content. Site: %s. %s Write 6 to 9 realistic '
        'rows for the "%s" table, with specific names, descriptions and prices that fit this business. Use ONLY these '
        'fields: %s. For select fields use exactly one of the listed options. Leave image url fields out. Return ONLY a '
        'JSON list of objects.' % (outline.get('title', ''), outline.get('summary', ''), entity.get('name'), fields))
    rows = ask_json(prompt, kind=parse_list)
    return [r for r in (rows or []) if isinstance(r, dict)][:10]


def architect_extend(raw, gaps, reqs):
    by_id = {r['id']: r['text'] for r in reqs}
    pages = ', '.join('%s (%s)' % (p.get('title'), p.get('slug')) for p in raw.get('pages', []) if isinstance(p, dict))
    names = ', '.join(str(e.get('name')) for e in raw.get('entities', []) if isinstance(e, dict))
    prompt = (
        'You are the software architect. The plan has pages: %s. Entities: %s.\n'
        'These requirements are not covered by any page yet:\n%s\n'
        'Return ONLY JSON with these keys: "covers_add": {"<page slug>": ["R5"]} to attach a requirement to an '
        'existing page that has room, "new_pages": [full page objects {slug,title,purpose,covers}], '
        '"platform_covered": ["ids the built-in admin panel already satisfies"]. Use [] or {} for unused keys. '
        'Every id above must appear somewhere.' % (
            pages, names, '\n'.join('%s: %s' % (g, by_id[g][:200]) for g in gaps)))
    return parse_json(ask(prompt)) or {}


def merge_additions(raw, add):
    if not isinstance(add, dict):
        return raw
    pages = raw.setdefault('pages', [])
    for slug, ids in (add.get('covers_add') or {}).items():
        for p in pages:
            if isinstance(p, dict) and str(slug).lower() in (str(p.get('slug', '')).lower(), str(p.get('title', '')).lower()):
                p['covers'] = list(p.get('covers') or []) + list(ids if isinstance(ids, list) else [ids])
    pages.extend(x for x in (add.get('new_pages') or []) if isinstance(x, dict))
    raw['platform_covered'] = list(raw.get('platform_covered') or []) + list(add.get('platform_covered') or [])
    return raw


def architect_plan(goal, reqs, unavailable, log):
    log('Architect', 'Step 1 of 4: pages and style...')
    raw = plan_outline(goal, reqs, unavailable)
    if S.detect_options(reqs, goal)['single_file']:
        raw['entities'], raw['custom_endpoints'] = [], []
        for p in raw.get('pages', []):
            if isinstance(p, dict):
                p['uses'] = []
        return raw
    log('Architect', 'Step 2 of 4: data model...')
    data = plan_data(raw, reqs)
    entities = [e for e in (data.get('entities') or []) if isinstance(e, dict)]
    raw['entities'] = entities
    uses = data.get('uses') if isinstance(data.get('uses'), dict) else {}
    for p in raw.get('pages', []):
        if isinstance(p, dict):
            p['uses'] = uses.get(p.get('slug'), p.get('uses') or [])
    if S.detect_options(reqs, goal)['static_mode']:
        raw['custom_endpoints'] = []
    else:
        log('Architect', 'Step 3 of 4: extra endpoints...')
        raw['custom_endpoints'] = plan_endpoints(raw, entities, reqs)
    shown = [e for e in entities if e.get('show_to_visitors')
             or (isinstance(e.get('access'), dict) and e['access'].get('read') == 'public')][:6]
    for e in shown:
        log('Architect', 'Step 4 of 4: sample content for "%s"...' % e.get('name'))
        e['seed'] = plan_seed(e, raw)
    return raw


def designer_css(spec, issues=None, current=''):
    reply = ask(
        'You are the designer of a web agency. Write theme.css for this site. The base stylesheet and the '
        'CSS variables --primary, --accent, --bg, --text already exist. Make the site look distinctive and '
        'suited to its subject, not generic. Choose a type style with system font stacks only (for example '
        'Georgia or "Palatino Linotype" serif, or system-ui sans), set --font-head and --font-body on :root, '
        'and restyle .hero, .page-title, .card, .btn, .section-title, .site-header, .site-footer, .grid. '
        'Use CSS gradients, borders and shapes for visual interest. No images, no @import, no external URLs. '
        'Keep text readable and the layout responsive. Maximum 60 lines. Return only CSS.\n' + S.spec_brief(spec) +
        ' Colors: ' + json.dumps(spec['style']) + ' Site-wide client rules that the look must follow: ' +
        (' | '.join(text for _, text in S.global_requirements(spec)) or 'none') + ' ' + S.mode_notes(spec) +
        ' (theme.css is loaded after Bootstrap when Bootstrap is used, so your rules win).' +
        ('\nFix these problems and return the complete corrected CSS:\n- ' + '\n- '.join(issues) +
         '\n\nCurrent CSS:\n' + current if issues else ''))
    return A.clean_css(reply)


def backend_custom(spec, issues=None, current=''):
    eps = '\n'.join('- %s %s (access: %s): %s; example request %s' % (
        c['method'], c['path'], c['auth'], c['purpose'], json.dumps(c['example_request']))
        for c in spec['custom_endpoints'])
    prompt = (
        'You are the backend developer of a web agency. Write the file custom.py for a FastAPI site. It must define '
        'router = APIRouter() and these endpoints (paths are relative to the router, which is mounted at /api/x):\n'
        + eps + '\n'
        'You may use: from fastapi import APIRouter, HTTPException, Header; from typing import Any, Dict, Optional; '
        'import core. Data helpers (all raise errors that become proper HTTP responses): '
        'core.list_records(entity, user, q="", filters=None, sort="", limit=200) returns a list of dicts; '
        'core.get_record(entity, id, user); core.create_record(entity, body, user); '
        'core.update_record(entity, id, body, user); core.delete_record(entity, id, user). '
        'Get the logged-in user (or None) with: user = core.user_from_header(authorization) where the endpoint has the '
        'parameter authorization: Optional[str] = Header(None). For admin-only logic, check user and '
        'user["role"] == "admin", else raise HTTPException(403, "Only the site admin can do this"); '
        'for logged-in logic raise HTTPException(401, "Please log in first") when user is None. '
        'For POST endpoints take the JSON body as body: Dict[str, Any]. Validate input and return plain dicts. '
        'Use plain def functions. Do not use files, the network, subprocess, eval or exec. Do not read or write the '
        'database directly. For trusted lookups that a visitor may do without login (for example tracking an order by '
        'its id and the phone number it was placed with) you may pass core.SYSTEM as the user, but only return the '
        'one matching record and never other customers\' data. The data:\n' + '\n'.join(S.entity_reference(e) for e in spec['entities']) +
        '\nReturn one python code block only.')
    if issues:
        prompt += '\nFix these problems and return the complete file: ' + '; '.join(issues) + '\nCurrent code:\n' + current
    for _ in range(2):
        code = A.clean_python(grab(ask(prompt)))
        if not py_problems(code):
            return code
        prompt += '\nYour last answer had a problem: ' + py_problems(code) + '. Return a corrected complete file.'
    return ''



# --------------------------------------------------- Frontend Developers (pages in small parts)

def headings_of(html):
    found = re.findall(r'<h[1-3][^>]*>(.*?)</h[1-3]>', html or '', re.S | re.I)
    return [re.sub(r'<[^>]+>', '', h).strip() for h in found if re.sub(r'<[^>]+>', '', h).strip()][:12]


def page_chunks(reqs, size=PART_SIZE):
    ids = [r for r in reqs]
    return [ids[i:i + size] for i in range(0, len(ids), size)] or [[]]


def frontend_part(spec, page, chunk, idx, total, before, issues=None, current=''):
    """Writes one part of a page (at most PART_SIZE requirements, so the answer is never cut off)."""
    path = '/' if page['slug'] == 'index' else '/' + page['slug']
    limit = min(240, 100 + 30 * len(chunk))
    where = ''
    if total > 1:
        where = 'This is part %d of %d of the page.' % (idx + 1, total)
        if idx == 0:
            where += ' Start the page with its title section or hero.'
        else:
            where += (' The earlier parts already contain sections titled: %s. Do NOT repeat them and do not add a '
                      'hero or page title; write only the next sections.' % ('; '.join(before) or 'none'))
    elif page['slug'] == 'index':
        where = 'This is the home page: start with a strong hero section.'
    req_block = ''
    if chunk:
        req_block = ('\nYou MUST implement EVERY requirement below in this part, fully and working, with the exact '
                     'details the client gave (names, numbers, prices, colors, wording). No placeholders, no skipped '
                     'items. If one needs an outside service, build the closest working simulation and say so in '
                     'one short line.\n' + '\n'.join('%s: %s' % (rid, text) for rid, text in chunk) + '\n')
    single = bool(spec.get('options', {}).get('single_file'))
    rules = S.global_requirements(spec)
    rule_block = ''
    if rules or S.mode_notes(spec):
        rule_block = ('\nSite-wide rules from the client that this page must follow too: ' +
                      ' | '.join(text for _, text in rules) + ' ' + S.mode_notes(spec) + '\n')
    prompt = (
        'You are a senior front-end developer of a web agency. Write part of the content of one page of a website.\n' +
        S.spec_brief(spec) + '\nThis page: "%s" at %s. Purpose: %s. %s\n' % (page['title'], path, page['purpose'], where) +
        req_block + rule_block +
        'Return ONLY the HTML that goes inside <main>: <section> elements. The site already adds the navigation bar, '
        'footer, stylesheet and scripts, so do not write <html>, <head>, <body>, <header>, <nav>, <footer>, <link> or '
        '<meta>. Write real, specific copy for this business (no lorem ipsum). Use CSS, inline SVG or emoji for '
        'visuals; no external images, fonts, libraries or links to other websites. Responsive and professional. '
        'Maximum %d lines.\nThe pages of the site (you may link to them): ' % limit +
        ', '.join('%s %s' % (p['title'], ('#' + A.view_id(p['slug'])) if single else ('/' if p['slug'] == 'index' else '/' + p['slug']))
                  for p in spec['pages']) +
        ('' if single else '\n\n' + S.api_reference(spec, page['uses']) + '\n\n' + S.runtime_doc(spec)))
    if page['requires_login'] and idx == 0:
        prompt += ('\nThis page needs a logged-in user. In your script call auth.me(); if it returns null, redirect with '
                   'location.href = "/account?next=%s".' % path)
    if issues:
        prompt += ('\n\nThe automatic checks found these problems in this part. Fix all of them and return the complete '
                   'corrected HTML of this part again, with nothing else:\n- ' + '\n- '.join(issues) +
                   '\n\nCurrent HTML of this part:\n' + current)
    for _ in range(2):
        frag = A.clean_fragment(ask(prompt))
        if A.has_content(frag):
            return frag
    return ''


def write_page(spec, page, log):
    """Returns the page as a list of parts: [{'ids': [...], 'html': '...'}]."""
    reqs = S.page_requirements(spec, page)
    chunks = page_chunks(reqs)
    parts, before = [], []
    for i, chunk in enumerate(chunks):
        if len(chunks) > 1:
            log('Frontend Developer', 'Writing "%s", part %d of %d...' % (page['title'], i + 1, len(chunks)))
        html = frontend_part(spec, page, chunk, i, len(chunks), before)
        parts.append({'ids': [rid for rid, _ in chunk], 'html': html})
        before += headings_of(html)
    return parts


def page_html_of(parts):
    return '\n'.join(p['html'] for p in parts)


def locate(parts, msg):
    """Which parts of a page does a page-level problem belong to?"""
    paths = re.findall(r'(/[A-Za-z0-9_\-/.?=&]{2,})', msg)
    hits = [i for i, p in enumerate(parts) if any(k.rstrip('.') in p['html'] for k in paths)]
    if not hits and re.search(r'JavaScript|while loading|submitting|form', msg, re.I):
        hits = [i for i, p in enumerate(parts) if re.search(r'<script|data-entity-', p['html'])]
    if not hits and re.search(r'external|innerHTML|eval', msg, re.I):
        hits = [i for i, p in enumerate(parts) if re.search(r'https?://|innerHTML|eval\(', p['html'])]
    return (hits or list(range(len(parts))))[:2]


# --------------------------------------------------------------------- the auditor

RANK = {'done': 0, 'partial': 1, 'missing': 2}


def words(text, n):
    return re.findall(r'[a-z0-9#]+', (text or '').lower())[:n]


def starts_ok(starts, text):
    want, got = words(text, 3), set(words(starts, 5))
    return bool(want) and len(set(want) & got) >= min(2, len(want))


NOTES = ('Notes: the site automatically adds the top menu with links to all pages, the Login/Account link, the Cart '
         'link with live count, the footer and the viewport tag, so do not ask for them. Real payments, real maps or '
         'GPS, real emails and real photographs are impossible: a clearly working simulation (demo payment step, order '
         'status steps, picture slots, SVG or CSS illustrations instead of photos) counts as done.\n')


def audit_reqs(reqs, material, backend):
    """Judges requirements against some HTML/CSS. Answers are verified: each must quote the start of its requirement."""
    if not reqs or not material:
        return []
    by_id = dict(reqs)
    prompt = (
        'You are the QA auditor of a web agency. Below are requirements, and the material (HTML with JavaScript, '
        'and/or CSS) that must implement them. For each requirement decide: "done" only if the material really shows '
        'or does it; "partial" if something is there but details are wrong or missing; "missing" if it is absent. '
        'Be strict and specific.\n' + NOTES +
        'Reply ONLY with JSON: {"results": [{"id": "R1", "starts": "the first three words of that requirement, copied '
        'exactly", "status": "done|partial|missing", "missing": "one sentence saying exactly what is absent or wrong '
        '(empty if done)"}]} with one entry per requirement, in the same order.\n\nRequirements:\n' +
        '\n'.join('%s: %s' % (rid, text) for rid, text in reqs) + '\n\nBackend:\n' + backend +
        '\n\nMaterial:\n' + material[:13000])
    good = {}
    for _ in range(2):
        data = parse_json(ask(prompt))
        for item in (data.get('results') if isinstance(data, dict) else None) or []:
            if not isinstance(item, dict):
                continue
            rid = str(item.get('id', '')).upper()
            if rid in by_id and rid not in good and starts_ok(item.get('starts'), by_id[rid]):
                status = str(item.get('status', 'partial')).lower()
                good[rid] = {'id': rid, 'status': status if status in RANK else 'partial',
                             'note': str(item.get('missing') or '')[:240]}
        if len(good) == len(reqs):
            return list(good.values())
    for rid, text in [r for r in reqs if r[0] not in good][:4]:
        one = parse_json(ask(
            'You are the QA auditor of a web agency. Is this ONE requirement implemented by the material below? '
            'Be strict. ' + NOTES + 'Reply ONLY with JSON {"status": "done|partial|missing", "missing": "one sentence"}.'
            '\n\nRequirement: ' + text + '\n\nMaterial:\n' + material[:13000]))
        if isinstance(one, dict):
            status = str(one.get('status', 'partial')).lower()
            good[rid] = {'id': rid, 'status': status if status in RANK else 'partial',
                         'note': str(one.get('missing') or '')[:240]}
    return list(good.values())


def audit_part(spec, page, part):
    by_id = dict(S.page_requirements(spec, page))
    reqs = [(rid, by_id[rid]) for rid in part['ids'] if rid in by_id]
    return audit_reqs(reqs, part['html'], S.api_reference(spec, page['uses']))


def audit_globals(spec, parts, theme, cache, log):
    """One check of the site-wide rules against the theme CSS and the home page."""
    rules = S.global_requirements(spec)
    home = parts.get('index') or next(iter(parts.values()), [])
    o = spec.get('options', {})
    facts = ('FACTS added by the platform and true for every page: ' +
             ('Bootstrap 5.3 CSS and JS are loaded. ' if o.get('bootstrap') else '') +
             'The viewport meta tag is present and the layout files are responsive. ' +
             ('There is no admin panel and no login. ' if not o.get('admin_enabled', True) else '') +
             ('Data is stored in localStorage; there is no database or server. ' if o.get('static_mode') else '') +
             'The site has %d pages: %s. A menu on every page links them all.' % (
                 len(spec['pages']), ', '.join(p['title'] for p in spec['pages'])))
    if o.get('single_file'):
        facts += (' The whole site is one index.html file with the HTML5 doctype and an <html> element, written by the platform '
                  'and checked by automatic tests. Tailwind CSS v4 (browser build) is loaded by one script tag and is the only '
                  'styling. A vanilla JavaScript router shows one view at a time without reloading the page. The header is '
                  'sticky, a hamburger button opens the menu on phones, a dark/light toggle is remembered in localStorage, all '
                  'elements have Tailwind transition classes in the template, and the template code is commented. The views '
                  'below are only the page content.')
    material = facts + '\n\nTHEME CSS:\n' + theme + '\n\nHOME PAGE HTML:\n' + page_html_of(home)
    h = hashlib.md5(material.encode('utf-8')).hexdigest()
    if cache.get('globals', (None, []))[0] != h:
        log('QA', 'Checking the %d site-wide rules (look, colors, responsiveness)...' % len(rules))
        results = []
        for i in range(0, len(rules), 6):
            results += audit_reqs(rules[i:i + 6], material, S.mode_notes(spec))
        cache['globals'] = (h, results)
    by_id = dict(rules)
    return [{'target': 'site-style', 'msg': 'Site-wide rule %s ("%s") is %s: %s' % (
        r['id'], by_id[r['id']][:120], r['status'], r['note'] or 'not followed')}
        for r in cache['globals'][1] if r['status'] != 'done']


def run_audits(spec, parts, cache, log, theme=''):
    """Audits every part that changed since its last audit. Returns (issues, coverage)."""
    issues = []
    for page in spec['pages']:
        by_id = dict(S.page_requirements(spec, page))
        for i, part in enumerate(parts[page['slug']]):
            if not part['ids']:
                continue
            key = (page['slug'], i)
            h = hashlib.md5(part['html'].encode('utf-8')).hexdigest()
            if cache.get(key, (None, []))[0] != h:
                log('QA', 'Checking "%s"%s against its requirements...' % (
                    page['title'], ' (part %d)' % (i + 1) if len(parts[page['slug']]) > 1 else ''))
                cache[key] = (h, audit_part(spec, page, part))
            for r in cache[key][1]:
                if r['status'] != 'done':
                    issues.append({'target': 'part:%s:%d' % (page['slug'], i), 'msg': 'Requirement %s ("%s") is %s: %s' % (
                        r['id'], by_id[r['id']][:140], r['status'], r['note'] or 'not implemented properly')})
    if S.global_requirements(spec):
        issues += audit_globals(spec, parts, theme, cache, log)
    return issues, coverage_of(spec, parts, cache)


def coverage_of(spec, parts, cache):
    rows = []
    for r in spec['requirements']:
        if r.get('scope') == 'global':
            continue
        status, note, where = 'unchecked', '', []
        if r['id'] in spec['platform_covered']:
            status, note = 'platform', 'handled by the built-in admin panel / accounts'
        worst = None
        for page in spec['pages']:
            if r['id'] in page['covers']:
                where.append(page['title'])
                for i, part in enumerate(parts.get(page['slug'], [])):
                    for res in cache.get((page['slug'], i), (None, []))[1]:
                        if res['id'] == r['id'] and (worst is None or RANK[res['status']] > RANK[worst['status']]):
                            worst = res
        if worst:
            status, note = worst['status'], worst['note']
        rows.append({'id': r['id'], 'text': r['text'], 'status': status, 'note': note, 'pages': where})
    for rid, text in S.global_requirements(spec):
        res = next((r for r in cache.get('globals', (None, []))[1] if r['id'] == rid), None)
        rows.append({'id': rid, 'text': text, 'status': res['status'] if res else 'unchecked',
                     'note': res['note'] if res else 'site-wide rule', 'pages': ['whole site']})
    rows.sort(key=lambda r: int(r['id'][1:]))
    return rows


def reconcile_access(spec, fragments, log):
    """A form placed on a page must be usable by that page's visitors."""
    ents = {e['name']: e for e in spec['entities']}
    for page in spec['pages']:
        for name in re.findall(r'data-entity-form=["\']([a-z0-9_]+)["\']', fragments.get(page['slug'], '')):
            ent = ents.get(name)
            if ent and ent['access']['create'] == 'admin':
                want = 'auth' if page['requires_login'] else 'public'
                ent['access']['create'] = want
                log('Architect', "The form on '%s' needs create access, so '%s' is now open to %s."
                    % (page['title'], name, 'logged-in users' if want == 'auth' else 'visitors'))


# ---------------------------------------------------------------- the pipeline

def run_general(goal, log):
    goal = (goal or '').strip()
    if not goal:
        raise RuntimeError('Please describe the website you want.')
    long_note = ''
    if len(goal) > MAX_GOAL:
        goal = goal[:MAX_GOAL]
        long_note = 'Your requirements were very long, so only the first %d characters were used.' % MAX_GOAL

    t0 = int(time.time())
    folder = ROOT / 'workspace' / ('site-' + str(t0))
    folder.mkdir(parents=True, exist_ok=True)

    log('CEO', 'Reading your text and breaking it into individual requirements...')
    reqs, unavailable = ceo_requirements(goal, log)
    if not reqs:
        raise RuntimeError('No requirements could be found in your text. Please describe the website in a few sentences.')
    log('CEO', 'Found %d requirements.' % len(reqs))

    raw = architect_plan(goal, reqs, unavailable, log)
    spec = S.normalize_spec(raw, goal, reqs)
    for attempt in range(2):
        gaps = S.coverage_gaps(spec)
        if not gaps:
            break
        log('Architect', '%d requirements are not placed yet (%s). Extending the plan...' % (len(gaps), ', '.join(gaps[:8])))
        raw = merge_additions(raw, architect_extend(raw, gaps, reqs))
        spec = S.normalize_spec(raw, goal, reqs)
    if S.coverage_gaps(spec):
        S.assign_gaps(spec)
    if not spec['unavailable']:
        spec['unavailable'] = unavailable
    n_parts = sum(len(page_chunks(S.page_requirements(spec, p))) for p in spec['pages'])
    log('Architect', 'Plan: %d pages in %d parts, %d data entities, %d custom endpoints, %d requirements placed.' % (
        len(spec['pages']), n_parts, len(spec['entities']), len(spec['custom_endpoints']), len(reqs)))

    log('Designer', 'Designing the look...')
    single = bool(spec['options'].get('single_file'))
    theme = '' if single else designer_css(spec)

    custom = ''
    if spec['custom_endpoints']:
        log('Backend Developer', 'Writing custom.py (%d extra endpoints)...' % len(spec['custom_endpoints']))
        custom = backend_custom(spec)
        if not custom:
            log('Backend Developer', 'Could not produce valid code; the extra endpoints are skipped.')
            spec['custom_endpoints'] = []

    parts = {}
    for page in spec['pages']:
        log('Frontend Developer', 'Writing the "%s" page (%d requirements)...' % (page['title'], len(page['covers'])))
        parts[page['slug']] = write_page(spec, page, log)

    email = 'admin@example.com'
    password = secrets.token_urlsafe(9)
    passed, issues, browser_ran, coverage = False, [], False, []
    cache = {}
    for rnd in range(1, MAX_FIXES + 2):
        fragments = {s: page_html_of(p) for s, p in parts.items()}
        reconcile_access(spec, fragments, log)
        rm_db(folder)
        if single:
            A.write_single(folder, spec, fragments)
        else:
            A.write_project(folder, spec, fragments, theme, custom)
        log('QA', 'Starting the site and testing it (round %d)...' % rnd)
        proc, base, err = T.start_project(folder, email, password)
        if err:
            found = [{'target': 'custom' if 'custom' in err.lower() else 'site', 'msg': err[:300]}]
        else:
            try:
                if single:
                    found, browser_ran = T.single_collect(folder, base, spec)
                else:
                    found, browser_ran = T.collect(folder, base, spec, email, password)
            finally:
                T.stop_proc(proc)
        audit_found, coverage = run_audits(spec, parts, cache, log, theme)
        issues = found + audit_found
        if not issues:
            passed = True
            unchecked = sum(1 for c in coverage if c['status'] == 'unchecked')
            log('QA', 'All checks passed.' + (' %d requirements could not be verified by the auditor.' % unchecked
                                              if unchecked else ' Every requirement is implemented.'))
            break
        done = sum(1 for c in coverage if c['status'] in ('done', 'platform'))
        log('QA', '%d issues (%d of %d requirements done): %s' % (
            len(issues), done, len(coverage), '; '.join('[%s] %s' % (i['target'], i['msg'][:100]) for i in issues[:3])))
        if rnd > MAX_FIXES:
            break

        groups = {}
        for i in issues:
            tgt = i['target']
            if tgt.startswith('page:'):
                slug = tgt[5:]
                for idx in locate(parts.get(slug, []), i['msg']):
                    groups.setdefault(('part', slug, idx), []).append(i['msg'])
            elif tgt.startswith('part:'):
                _, slug, idx = tgt.split(':')
                groups.setdefault(('part', slug, int(idx)), []).append(i['msg'])
            else:
                groups.setdefault((tgt,), []).append(i['msg'])
        fixable = False
        for key, msgs in groups.items():
            if key[0] == 'part':
                _, slug, idx = key
                page = next((p for p in spec['pages'] if p['slug'] == slug), None)
                if not page or idx >= len(parts[slug]):
                    continue
                chunks = page_chunks(S.page_requirements(spec, page))
                chunk = chunks[idx] if idx < len(chunks) else []
                before = [h for k in range(idx) for h in headings_of(parts[slug][k]['html'])]
                log('Frontend Developer', 'Fixing "%s"%s (%d problems)...' % (
                    page['title'], ' part %d' % (idx + 1) if len(chunks) > 1 else '', len(msgs)))
                fixed = frontend_part(spec, page, chunk, idx, len(chunks), before, msgs[:10], parts[slug][idx]['html'])
                if fixed:
                    parts[slug][idx]['html'] = fixed
                    fixable = True
            elif key[0] == 'site-style':
                log('Designer', 'Adjusting the look (%d problems)...' % len(msgs))
                fixed = designer_css(spec, msgs[:6], theme)
                if fixed:
                    theme = fixed
                    fixable = True
            elif key[0] == 'custom' and spec['custom_endpoints']:
                log('Backend Developer', 'Fixing custom.py...')
                fixed = backend_custom(spec, msgs[:6], custom)
                if fixed:
                    custom = fixed
                    fixable = True
        if not fixable:
            log('QA', 'The remaining issues cannot be repaired automatically.')
            break

    fragments = {s: page_html_of(p) for s, p in parts.items()}
    if passed:
        try:
            save_training(spec, goal, fragments, custom)
        except Exception:
            pass

    log('DevOps', 'Packaging the project and starting the live preview...')
    rm_db(folder)
    if single:
        A.write_single(folder, spec, fragments, passed)
        zip_path = A.make_zip(folder, only=['index.html', 'README.md'])
    else:
        A.write_project(folder, spec, fragments, theme, custom, passed)
        zip_path = A.make_zip(folder)
    live_email, live_password = 'admin@example.com', secrets.token_urlsafe(9)
    proc, url, err = T.start_project(folder, live_email, live_password)
    if err:
        log('DevOps', 'The live preview could not start: ' + err[:200])
        proc, url = None, ''

    notes = list(spec['unavailable'])
    if long_note:
        notes.append(long_note)
    if single:
        notes.append('The downloadable index.html loads Tailwind CSS from the jsDelivr CDN, so it needs an internet '
                     'connection; the live preview here uses a bundled copy.')
    if not browser_ran:
        notes.append('The real-browser test did not run on this computer (Playwright), so only the server, '
                     'links and API were tested.')
    log('CEO', 'Project delivered.' if passed else 'Delivered, with some open issues.')
    return {'folder': str(folder), 'passed': passed, 'spec': spec, 'analysis': reqs_text(reqs), 'notes': notes,
            'coverage': coverage,
            'issues': ['[%s] %s' % (i['target'], i['msg']) for i in issues], 'zip': str(zip_path),
            'proc': proc, 'url': url, 'admin_email': live_email, 'admin_password': live_password}


def save_training(spec, goal, fragments, custom):
    """A build that passed every check is kept as examples (prompt -> page / custom.py)."""
    out = ROOT / 'data' / 'finetune'
    out.mkdir(parents=True, exist_ok=True)
    with open(out / 'general_builds.jsonl', 'a', encoding='utf-8') as f:
        for p in spec['pages']:
            prompt = 'Write the page "%s" for this site. %s' % (p['title'], S.spec_brief(spec))
            f.write(json.dumps({'messages': [{'role': 'user', 'content': prompt},
                                             {'role': 'assistant', 'content': fragments.get(p['slug'], '')}]},
                               ensure_ascii=False) + '\n')
        if custom:
            f.write(json.dumps({'messages': [{'role': 'user', 'content': 'Write custom.py. ' + json.dumps(spec['custom_endpoints'])},
                                             {'role': 'assistant', 'content': custom}]}, ensure_ascii=False) + '\n')
