"""The site specification: cleaning what the Architect agent returns, plus helpers for prompts and tests."""
import re, json, datetime

RESERVED_PAGES = {'admin', 'account', 'api', 'docs', 'redoc', 'openapi', 'static', 'favicon'}
RESERVED_FIELDS = {'id', 'owner', 'created', 'updated'}
FIELD_TYPES = {'text', 'textarea', 'email', 'tel', 'url', 'number', 'boolean', 'date', 'select'}
ACCESS = {'public', 'auth', 'owner', 'admin'}
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
DEFAULT_STYLE = {'primary': '#1f4e5f', 'accent': '#d9822b', 'bg': '#faf9f7', 'text': '#22262a'}
DEFAULT_ACCESS = {'read': 'public', 'create': 'admin', 'update': 'admin', 'delete': 'admin'}

TYPE_ALIASES = {'string': 'text', 'longtext': 'textarea', 'text_area': 'textarea', 'integer': 'number',
                'int': 'number', 'float': 'number', 'decimal': 'number', 'price': 'number',
                'phone': 'tel', 'bool': 'boolean', 'checkbox': 'boolean', 'dropdown': 'select',
                'enum': 'select', 'link': 'url', 'image': 'url', 'datetime': 'date', 'time': 'text'}


def slugify(text, sep='-'):
    s = re.sub(r'[^a-z0-9]+', sep, str(text).lower()).strip(sep)
    return s or 'x'


def _s(v, n, default=''):
    return str(v if v not in (None, '') else default)[:n]


MAX_REQS = 80


def norm_ids(values, ids):
    out = []
    for x in values or []:
        s = str(x).strip().upper()
        if s.isdigit():
            s = 'R' + s
        if s in ids and s not in out:
            out.append(s)
    return out


def _merge_to_limit(texts, limit):
    while len(texts) > limit:
        size = -(-len(texts) // limit)
        texts = ['; '.join(texts[i:i + size]) for i in range(0, len(texts), size)]
    return texts


PAGE_WORD = re.compile(r'\b(?!the\b|this\b|a\b|an\b|each\b|every\b|all\b|one\b|single\b|whole\b|exactly\b)[a-z]+ page\b', re.I)
GLOBAL_RE = re.compile(r"\b(colou?rs?|fonts?|typography|layout|responsive|mobile[- ]friendly|screen sizes?|clean|style|theme|"
                       r"bootstrap|html|css|javascript|technology|stack|local ?storage|session ?storage|database|backend|"
                       r"simple|beginner|attractive|navigation|do not|don't|must not|exactly \w+ pages|no admin|without)\b", re.I)
ADMIN_RE = re.compile(r"\b(admin|owner|manager|staff|dashboard|moderat\w*|manage)\b|view (?:all )?(?:orders|bookings|messages|submissions)|"
                      r"edit(?:ing)? (?:the )?(?:menu|prices|content|products)", re.I)
NUMBER_WORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8,
                'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12}


def is_global_text(text):
    """Site-wide rules (colors, fonts, technology, responsiveness, restrictions) vs. things on a page."""
    return bool(GLOBAL_RE.search(text)) and not PAGE_WORD.search(text)


def normalize_requirements(raw):
    """Turns a list of strings or {'text', 'scope'} into [{'id', 'text', 'scope'}] without duplicates."""
    items, seen = [], set()
    for item in (raw or []):
        scope = ''
        if isinstance(item, dict):
            text, scope = item.get('text'), str(item.get('scope') or '').lower()
        else:
            text = item
        if not isinstance(text, str):
            continue
        text = re.sub(r'\s+', ' ', text).strip()
        key = text.lower()
        if len(text) > 3 and key not in seen:
            seen.add(key)
            items.append((text, scope))
    texts = _merge_to_limit([x[0] for x in items], MAX_REQS)
    scopes = {x[0]: x[1] for x in items}
    out = []
    for i, text in enumerate(texts):
        scope = scopes.get(text) or ('global' if is_global_text(text) else 'page')
        out.append({'id': 'R%d' % (i + 1), 'text': text[:400], 'scope': 'global' if scope == 'global' else 'page'})
    return out


SINGLE_PLATFORM_RE = re.compile(r"hamburger|sticky|navigation bar|nav bar|dark ?/ ?light|dark and light|dark mode|theme|"
                                r"without reload|single[- ]page|single html|tailwind|vanilla|html5|responsive|transitions?|"
                                r"clean, modular|comments", re.I)


def detect_options(reqs, goal=''):
    """Reads technology and restriction demands in the client's text (no AI involved)."""
    text = ' '.join([r['text'] for r in reqs] + [goal or '']).lower()
    raw_text = ' '.join([r['text'] for r in reqs] + [goal or ''])
    opts = {'static_mode': False, 'admin_enabled': True, 'bootstrap': False, 'page_count': 0, 'single_file': False}
    if re.search(r"local ?storage|session ?storage|no database|without (?:a |any )?(?:database|backend|server)|no backend|"
                 r"client[- ]side only|database (?:is )?not (?:required|needed)|no database required", text):
        opts['static_mode'] = True
    if re.search(r"(?:do not|don't|dont|no|without|exclude)\s+(?:include\s+|add\s+|need\s+|have\s+)?(?:an?\s+)?admin", text):
        opts['admin_enabled'] = False
    if (re.search(r"single(?:,? clean)?(?: html)? file|one html file|contained in a single|only one html file|"
                  r"without (?:a )?(?:full )?(?:page )?reload|no page reload", text) or re.search(r'\bSPA\b', raw_text)):
        opts['single_file'] = True
    if opts['single_file']:
        opts['static_mode'] = True
        opts['bootstrap'] = False
    if opts['static_mode']:
        opts['admin_enabled'] = False
    if 'bootstrap' in text and not opts['single_file'] and not re.search(r"(?:no|without|not use|don't use|do not use)\s+bootstrap", text):
        opts['bootstrap'] = True
    m = re.search(r'\bexactly\s+(\w+)\s+pages?\b', text) or re.search(r'\b(\w+)\s+pages?\s*:', text)
    if m:
        n = NUMBER_WORDS.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else 0)
        opts['page_count'] = n if 1 <= n <= 12 else 0
    return opts


def requirements_from_text(goal, as_texts=False):
    """Fallback when the model's JSON is unusable. Headings give context to the lines below them, short list
    lines under a heading become one item, and quoted text split over several lines stays together."""
    items, heading, bucket = [], '', []

    def flush():
        if bucket:
            items.append((heading + ': ' if heading else '') + '; '.join(bucket))
            bucket.clear()

    for line in (goal or '').splitlines():
        s = re.sub(r'^\s*(?:[-*\u2022]|\d+[.)])\s*', '', line).strip()
        if not s:
            flush()
            heading = ''
            continue
        if items and items[-1].count('"') % 2 == 1:
            items[-1] += ' ' + s
            continue
        if s.endswith(':') and len(s) < 90:
            flush()
            heading = s.rstrip(':').strip()
            continue
        if len(s) < 45 and not re.search(r'[.!?)]$', s) and ':' not in s:
            if heading:
                bucket.append(s)
            else:
                flush()
                heading = s
            continue
        if heading and len(s) < 40:
            bucket.append(s)
            continue
        flush()
        items.append((heading + ': ' + s) if heading and heading.lower() not in s.lower() else s)
    flush()
    if len(items) <= 2:
        items = [x.strip() for x in re.split(r'(?<=[.!?])\s+', goal or '') if len(x.strip()) > 12]
    return items if as_texts else normalize_requirements(items)


def coverage_gaps(spec):
    covered = set(spec.get('platform_covered', []))
    for p in spec['pages']:
        covered.update(p.get('covers', []))
    return [r['id'] for r in spec.get('requirements', []) if r['id'] not in covered and r.get('scope') != 'global']


def assign_gaps(spec):
    """Requirements still unplaced go to the page whose words match best (home page if none)."""
    for rid in coverage_gaps(spec):
        text = next(r['text'] for r in spec['requirements'] if r['id'] == rid).lower()
        words = set(re.findall(r'[a-z]{4,}', text))
        best, score = spec['pages'][0], -1
        for p in spec['pages']:
            hay = set(re.findall(r'[a-z]{4,}', (p['title'] + ' ' + p['purpose'] + ' ' + ' '.join(p['features'])).lower()))
            if len(words & hay) > score:
                best, score = p, len(words & hay)
        best['covers'].append(rid)


def page_requirements(spec, page):
    by_id = {r['id']: r['text'] for r in spec.get('requirements', []) if r.get('scope') != 'global'}
    return [(rid, by_id[rid]) for rid in page.get('covers', []) if rid in by_id]


def global_requirements(spec):
    return [(r['id'], r['text']) for r in spec.get('requirements', []) if r.get('scope') == 'global']


def normalize_fields(raw_fields):
    fields, seen = [], set()
    for f in (raw_fields or [])[:12]:
        if not isinstance(f, dict):
            continue
        name = slugify(f.get('name') or f.get('label') or 'field', '_')
        if name in RESERVED_FIELDS:
            name += '_value'
        if name in seen:
            continue
        seen.add(name)
        kind = str(f.get('type') or 'text').lower()
        kind = TYPE_ALIASES.get(kind, kind)
        if kind not in FIELD_TYPES:
            kind = 'text'
        field = {'name': name, 'label': _s(f.get('label'), 40, name.replace('_', ' ').title()),
                 'type': kind, 'required': bool(f.get('required'))}
        if kind == 'select':
            opts = [str(o)[:40] for o in (f.get('options') or []) if isinstance(o, (str, int, float))][:12]
            if opts:
                field['options'] = opts
            else:
                field['type'] = 'text'
        if kind == 'number':
            for k in ('min', 'max'):
                v = f.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    field[k] = v
        if kind == 'date' and f.get('future_only'):
            field['future_only'] = True
        if f.get('unique'):
            field['unique'] = True
        fields.append(field)
    return fields


def normalize_entity(raw):
    if not isinstance(raw, dict):
        return None
    name = slugify(raw.get('name') or raw.get('label') or 'item', '_')
    fields = normalize_fields(raw.get('fields'))
    if not fields:
        return None
    names = {f['name'] for f in fields}
    access = dict(DEFAULT_ACCESS)
    for k, v in (raw.get('access') or {}).items():
        if k in access and v in ACCESS:
            access[k] = v
    groups = []
    for g in (raw.get('unique_together') or [])[:3]:
        if isinstance(g, list):
            g = [slugify(x, '_') for x in g if isinstance(x, str)]
            if g and all(x in names for x in g):
                groups.append(g)
    ent = {'name': name, 'label': _s(raw.get('label'), 40, name.replace('_', ' ').title()),
           'fields': fields, 'access': access, 'unique_together': groups, 'seed': []}
    for rec in (raw.get('seed') or [])[:12]:
        if isinstance(rec, dict):
            row = {slugify(k, '_'): v for k, v in rec.items() if slugify(k, '_') in names}
            if row:
                ent['seed'].append(row)
    return ent


def normalize_spec(raw, goal='', reqs=None):
    raw = raw if isinstance(raw, dict) else {}
    reqs = reqs or []
    options = detect_options(reqs, goal)
    if options['single_file']:
        for r in reqs:
            if SINGLE_PLATFORM_RE.search(r['text']) and not PAGE_WORD.search(r['text']):
                r['scope'] = 'global'
    ids = {r['id'] for r in reqs if r.get('scope') != 'global'}
    style = dict(DEFAULT_STYLE)
    rs = raw.get('style') if isinstance(raw.get('style'), dict) else {}
    for k in style:
        if isinstance(rs.get(k), str) and HEX.match(rs[k]):
            style[k] = rs[k]
    style['mood'] = _s(rs.get('mood'), 120, 'clean, modern, friendly')

    entities, enames = [], set()
    for e in (raw.get('entities') or [])[:12]:
        ent = normalize_entity(e)
        if ent and ent['name'] not in enames:
            entities.append(ent)
            enames.add(ent['name'])

    pages, used = [], set()
    for p in (raw.get('pages') or [])[:12]:
        if not isinstance(p, dict):
            continue
        title = _s(p.get('title'), 40, 'Page')
        if not pages:
            slug = 'index'
        else:
            slug = slugify(p.get('slug') or title)
            if slug == 'index':
                slug = 'home'
            if slug in RESERVED_PAGES:
                slug += '-page'
            while slug in used:
                slug += '-2'
        used.add(slug)
        feats = [_s(x, 160) for x in (p.get('features') or []) if isinstance(x, (str, int, float))][:12]
        uses = [slugify(x, '_') for x in (p.get('uses') or []) if isinstance(x, str)]
        pages.append({'slug': slug, 'title': title, 'purpose': _s(p.get('purpose'), 300),
                      'features': feats, 'uses': [u for u in uses if u in enames],
                      'requires_login': bool(p.get('requires_login')),
                      'covers': norm_ids(p.get('covers'), ids)})
    if not pages:
        pages = [{'slug': 'index', 'title': 'Home', 'purpose': 'Welcome visitors and explain the site',
                  'features': [], 'uses': [], 'requires_login': False, 'covers': []}]
    if not entities and len(pages) > 1:
        entities.append(normalize_entity({
            'name': 'message', 'label': 'Message',
            'fields': [{'name': 'name', 'label': 'Your name', 'type': 'text', 'required': True},
                       {'name': 'email', 'label': 'Email', 'type': 'email', 'required': True},
                       {'name': 'message', 'label': 'Message', 'type': 'textarea', 'required': True}],
            'access': {'create': 'public'}}))
        enames.add('message')
        pages[-1]['uses'] = ['message']

    custom = []
    for c in (raw.get('custom_endpoints') or [])[:5]:
        if not isinstance(c, dict):
            continue
        method = str(c.get('method') or 'GET').upper()
        path = '/' + re.sub(r'[^a-z0-9_{}/-]+', '', str(c.get('path') or '').lower()).strip('/')
        if method not in ('GET', 'POST', 'PUT', 'DELETE') or path == '/':
            continue
        auth = c.get('auth') if c.get('auth') in ('public', 'auth', 'admin') else 'public'
        ex = c.get('example_request') if isinstance(c.get('example_request'), dict) else {}
        custom.append({'method': method, 'path': path, 'purpose': _s(c.get('purpose'), 240),
                       'auth': auth, 'example_request': ex})

    spec = {'title': _s(raw.get('title'), 60, 'My Website'), 'tagline': _s(raw.get('tagline'), 120),
            'summary': _s(raw.get('summary'), 500, goal[:300]), 'currency': _s(raw.get('currency'), 3, '$'),
            'style': style, 'pages': pages, 'entities': entities, 'custom_endpoints': custom,
            'unavailable': [_s(x, 160) for x in (raw.get('integrations_unavailable') or []) if isinstance(x, str)][:8],
            'requirements': reqs, 'options': options, 'platform_covered': []}
    by_text = {r['id']: r['text'] for r in reqs}
    spec['platform_covered'] = [i for i in norm_ids(raw.get('platform_covered'), ids)
                                if options['admin_enabled'] and ADMIN_RE.search(by_text.get(i, ''))]
    if options['single_file']:
        spec['entities'] = []
        for pg in spec['pages']:
            pg['uses'] = []
    if options['static_mode']:
        spec['custom_endpoints'] = []
        for ent in spec['entities']:
            ent['access'] = {'read': 'public', 'create': 'public', 'update': 'public', 'delete': 'public'}
        for pg in spec['pages']:
            pg['requires_login'] = False
    return spec


# ------------------------------------------------------------- prompt helpers

RUNTIME_DOC = """Page runtime (already loaded in <head>, do NOT include it):
- window.api: api.list(entity, {q, sort, limit, <field>: value}) -> Promise of an array of records;
  api.getOne(entity, id); api.create(entity, data); api.update(entity, id, data); api.remove(entity, id);
  api.get(url); api.post(url, body); api.put(url, body); api.del(url). Failed calls reject with an Error whose
  message is readable. Records include id, created and owner besides their fields.
- window.auth: auth.me() -> Promise of the logged-in user {id,email,name,role} or null; auth.login(email, password);
  auth.register(email, password, name); auth.logout(). Send people to /account?next=/this-page to log in.
- window.cart (shopping cart kept in the browser): cart.add({id, name, price, entity}, qty=1); cart.items() ->
  [{key,id,name,price,qty}]; cart.setQty(key, qty); cart.remove(key); cart.clear(); cart.count(); cart.total().
  Every change updates the cart count in the menu bar automatically.
- window.ui: ui.el(tag, className, text); ui.toast(message, ok); ui.esc(text).
Ready-made widgets (prefer them when they fit; they render, validate and submit by themselves):
- <form data-entity-form="ENTITY" data-title="Heading" data-submit="Button text" data-success="Thank-you text"></form>
  builds a form with all fields of the entity and creates a record on submit.
- <div data-entity-list="ENTITY" data-limit="12" data-sort="-id" data-filter="field=value" data-title-field="name"
  data-cart></div> shows the records as cards. A url field called image/photo/picture shows as a picture.
  With the data-cart attribute every card gets an "Add to cart" button (uses the price field).
The site ALREADY adds: the top menu with links to all pages, the Login/Account link, the Cart link with a live item
count (when a page with slug cart exists), and the footer. Never build those yourself.
Real payments, real maps/GPS, real email/SMS and real photographs are not available. Build working simulations: a
payment step that records the chosen method and marks the order paid (demo), order status steps stored in the data
and updated by the admin, picture slots that show the url field when set and a CSS/SVG/emoji illustration when empty.
Rules for custom JavaScript: put one <script> at the END of your HTML, wrap code in
document.addEventListener('DOMContentLoaded', function(){ ... }) inside an immediately-invoked function so names do not
clash with other parts of the page; build DOM with textContent / ui.el, never innerHTML with data; handle errors with
ui.toast(err.message, false); no external libraries, fonts or images.
CSS classes available: container, hero (+ center), page-title, section, section-title, grid, split, stack, row, card,
btn, btn-secondary, btn-small, badge, muted, center, price, list, form-card, field, message, table-wrap, tabs, tab, empty."""


STATIC_NOTE = ("This site has NO server and NO database: everything is stored in the visitor's browser (localStorage). "
               "The api helpers and the ready-made widgets still work and save to localStorage. There are no accounts or "
               "login, no custom endpoints, no admin panel and no /api/ addresses: never call fetch() on /api/ and never "
               "link to /account or /admin. To pass data to another page (for example a booking id to a confirmation "
               "page) put it in the address, e.g. /confirmation?id=3, read it with new URLSearchParams(location.search)"
               ".get('id') and load the record with api.getOne('entity', id). Do all calculations (totals, discounts) "
               "in JavaScript.")
BOOTSTRAP_NOTE = ("Bootstrap 5.3 (CSS and JS bundle) is already loaded on every page: use its grid (container, row, "
                  "col-md-6), cards, buttons (btn btn-primary), forms, badges and utilities for layout and components.")


SINGLE_NOTE = ("The whole site is ONE HTML file with one view (a <section>) per page; a router shows one view at a time "
               "without reloading. You write ONLY the content of the sections of this view. The sticky menu, the hamburger "
               "button, the dark/light toggle, the router and the footer are added automatically: do not build them. Link "
               "to other views with href=\"#slug\" (for example #services). Use only vanilla JavaScript (no libraries, no "
               "fetch to servers), comment non-obvious code, and keep it clean and modular.")
TAILWIND_NOTE = ("Style EVERYTHING with Tailwind CSS utility classes (the Tailwind v4 browser build is loaded). Do not write "
                 "custom CSS, <style> blocks or style attributes. Brand colors exist as utilities: primary and accent (for "
                 "example bg-primary, text-primary, border-accent, from-primary to-accent). Dark mode uses the class "
                 "strategy: write dark: variants (for example bg-white dark:bg-slate-900, text-slate-900 dark:text-slate-100). "
                 "Add smooth transitions to interactive elements (transition duration-300 ease-in-out).")


def mode_notes(spec):
    o = spec.get('options', {})
    notes = []
    if o.get('single_file'):
        notes.append(SINGLE_NOTE + ' ' + TAILWIND_NOTE)
    if o.get('static_mode'):
        notes.append(STATIC_NOTE)
    if o.get('bootstrap'):
        notes.append(BOOTSTRAP_NOTE)
    if not o.get('admin_enabled', True):
        notes.append('The site has no admin panel and must not mention or link to one.')
    return ' '.join(notes)


def runtime_doc(spec):
    doc = RUNTIME_DOC
    if spec.get('options', {}).get('static_mode'):
        doc = re.sub(r'- window\.auth:.*?\n(?=- window\.cart)', '', doc, flags=re.S)
        doc = doc.replace('the Login/Account link, ', '')
    return doc


def entity_reference(ent):
    fields = []
    for f in ent['fields']:
        bit = f['name'] + ' (' + f['type'] + (', required' if f.get('required') else '')
        if f.get('options'):
            bit += ', options: ' + '/'.join(f['options'])
        fields.append(bit + ')')
    a = ent['access']
    lines = ["Entity '%s' (%s): fields: %s." % (ent['name'], ent['label'], '; '.join(fields)),
             "  Access: read=%s, create=%s, update=%s, delete=%s (public=anyone, auth=logged-in user, "
             "owner=own records only, admin=admin only)." % (a['read'], a['create'], a['update'], a['delete']),
             "  GET /api/e/%s?q=&sort=-id&limit=50&<field>=<value>  POST /api/e/%s  GET|PUT|DELETE /api/e/%s/{id}"
             % (ent['name'], ent['name'], ent['name'])]
    return '\n'.join(lines)


def api_reference(spec, only=None):
    """Text describing the data and the backend, for the Frontend and Backend agents."""
    names = set(only) if only else None
    if spec.get('options', {}).get('single_file'):
        return 'No backend and no stored data: plain HTML, Tailwind classes and vanilla JavaScript in one file.'
    if spec.get('options', {}).get('static_mode'):
        parts = ['Data (stored in the browser, used only through the api helpers, no HTTP calls):']
        for ent in spec['entities']:
            if names is None or ent['name'] in names:
                fields = '; '.join(f['name'] + ' (' + f['type'] + (', required' if f.get('required') else '') +
                                   (', options: ' + '/'.join(f['options']) if f.get('options') else '') + ')'
                                   for f in ent['fields'])
                parts.append("Entity '%s' (%s): fields: %s. Use api.list('%s'), api.create('%s', data), "
                             "api.getOne('%s', id), api.update(...), api.remove(...). Records get id and created."
                             % (ent['name'], ent['label'], fields, ent['name'], ent['name'], ent['name']))
        return '\n'.join(parts)
    parts = ['Backend (same origin, JSON in and out, errors are {"detail": "message"} with status 400/401/403/404/409).',
             'Accounts: POST /api/auth/register {email,password,name} and POST /api/auth/login {email,password} '
             'both return {token,user}; GET /api/auth/me. Use the window.auth helpers instead of calling these.']
    for ent in spec['entities']:
        if names is None or ent['name'] in names:
            parts.append(entity_reference(ent))
    for c in spec['custom_endpoints']:
        parts.append('Custom endpoint: %s /api/x%s  access=%s  purpose: %s  example request: %s'
                     % (c['method'], c['path'], c['auth'], c['purpose'], json.dumps(c['example_request'])))
    return '\n'.join(parts)


def spec_brief(spec):
    pages = '; '.join('%s (%s)' % (p['title'], '/' if p['slug'] == 'index' else '/' + p['slug'])
                      for p in spec['pages'])
    return ('Site: %s. Tagline: %s. Summary: %s Mood: %s. Currency: %s. Pages: %s.'
            % (spec['title'], spec['tagline'], spec['summary'], spec['style']['mood'], spec['currency'], pages))


# ----------------------------------------------------------------- test data

def sample_value(f, n=0):
    kind = f['type']
    label = f.get('label', f['name'])
    if kind == 'email':
        return 'tester%d@example.com' % n
    if kind == 'tel':
        return '+1 555 01%02d' % (n % 100)
    if kind == 'url':
        return 'https://example.com/%d' % n
    if kind == 'number':
        lo = f.get('min', 1)
        hi = f.get('max')
        v = lo + n if hi is None or lo + n <= hi else lo
        return v
    if kind == 'boolean':
        return True
    if kind == 'date':
        return (datetime.date.today() + datetime.timedelta(days=3 + n)).isoformat()
    if kind == 'select':
        opts = f.get('options', [''])
        return opts[n % len(opts)]
    if kind == 'textarea':
        return 'This is a sample %s number %d for testing.' % (label.lower(), n)
    return 'Sample %s %d' % (label, n)


def sample_record(ent, n=0):
    return {f['name']: sample_value(f, n) for f in ent['fields']}
