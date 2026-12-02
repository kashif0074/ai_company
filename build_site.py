import re, json, html, shutil, pathlib

HERE = pathlib.Path(__file__).parent
FENCE = chr(96) * 3
RESERVED = {'admin', 'api', 'docs', 'redoc', 'openapi', 'style', 'theme', 'site', 'static'}
FIELD_TYPES = {'text', 'email', 'tel', 'date', 'number', 'textarea', 'select'}
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
ON_ATTR = re.compile(r"""\son\w+\s*=\s*("[^"]*"|'[^']*')""", re.I)
DEFAULT_COLORS = {'primary': '#2f5d62', 'accent': '#e07a5f', 'bg': '#fbf8f3', 'text': '#2b2b2b'}


def slugify(text, sep='-'):
    s = re.sub(r'[^a-z0-9]+', sep, str(text).lower()).strip(sep)
    return s or 'x'


def default_form(name):
    return {'name': name, 'title': name.replace('_', ' ').title(), 'submit_label': 'Send',
            'success': 'Thank you! We will get back to you soon.',
            'fields': [{'name': 'name', 'label': 'Your name', 'type': 'text', 'required': True},
                       {'name': 'email', 'label': 'Email', 'type': 'email', 'required': True},
                       {'name': 'message', 'label': 'Message', 'type': 'textarea', 'required': True}]}


def normalize(plan, data):
    """Turns the agents' plan and data into a safe, complete site description."""
    colors = dict(DEFAULT_COLORS)
    for k, v in (plan.get('colors') or {}).items():
        if k in colors and isinstance(v, str) and HEX.match(v):
            colors[k] = v

    pages, used = [], set()
    for p in (plan.get('pages') or [])[:6]:
        if not isinstance(p, dict):
            continue
        title = str(p.get('title') or 'Page')[:40]
        if not pages:
            slug = 'index'
        else:
            slug = slugify(p.get('slug') or title)
            if slug == 'index':
                slug = 'home'
            if slug in RESERVED:
                slug += '-page'
            while slug in used:
                slug += '-2'
        used.add(slug)
        pages.append({'slug': slug, 'title': title, 'purpose': str(p.get('purpose') or '')[:300],
                      'forms': [slugify(n, '_') for n in (p.get('forms') or []) if isinstance(n, str)],
                      'catalog': bool(p.get('catalog')), 'contact': bool(p.get('contact'))})
    if not pages:
        pages = [{'slug': 'index', 'title': 'Home', 'purpose': 'Welcome', 'forms': [],
                  'catalog': False, 'contact': False},
                 {'slug': 'contact', 'title': 'Contact', 'purpose': 'How to reach us',
                  'forms': ['contact'], 'catalog': False, 'contact': True}]

    forms = []
    for f in (data.get('forms') or [])[:6]:
        if not isinstance(f, dict):
            continue
        name = slugify(f.get('name') or f.get('title') or 'form', '_')
        fields, seen = [], set()
        for fd in (f.get('fields') or [])[:8]:
            if not isinstance(fd, dict):
                continue
            fname = slugify(fd.get('name') or fd.get('label') or 'field', '_')
            if fname in seen:
                continue
            seen.add(fname)
            ftype = fd.get('type') if fd.get('type') in FIELD_TYPES else 'text'
            field = {'name': fname, 'label': str(fd.get('label') or fname)[:40],
                     'type': ftype, 'required': bool(fd.get('required'))}
            if ftype == 'select':
                opts = [str(o)[:40] for o in (fd.get('options') or []) if isinstance(o, (str, int))][:10]
                if opts:
                    field['options'] = opts
                else:
                    field['type'] = 'text'
            if ftype == 'number':
                for k in ('min', 'max'):
                    v = fd.get(k)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        field[k] = v
            fields.append(field)
        if fields and name not in [x['name'] for x in forms]:
            forms.append({'name': name, 'title': str(f.get('title') or name)[:60],
                          'submit_label': str(f.get('submit_label') or 'Send')[:30],
                          'success': str(f.get('success') or 'Thank you!')[:160],
                          'fields': fields})
    names = {f['name'] for f in forms}
    for p in pages:
        for n in p['forms']:
            if n not in names:
                forms.append(default_form(n))
                names.add(n)

    catalog, total = [], 0
    for c in (data.get('catalog') or [])[:8]:
        if not isinstance(c, dict):
            continue
        items = []
        for it in (c.get('items') or []):
            if not isinstance(it, dict) or total >= 40:
                continue
            price = it.get('price')
            if isinstance(price, bool) or not isinstance(price, (int, float, str)):
                price = ''
            items.append({'name': str(it.get('name') or 'Item')[:60],
                          'description': str(it.get('description') or '')[:160], 'price': price})
            total += 1
        if items:
            catalog.append({'category': str(c.get('category') or 'Items')[:40], 'items': items})
    for p in pages:
        if p['catalog'] and not catalog:
            p['catalog'] = False

    cd = data.get('contact') if isinstance(data.get('contact'), dict) else {}
    contact = {k: str(cd.get(k) or '')[:120] for k in ('address', 'phone', 'email', 'hours')}

    return {'business': str(plan.get('business') or 'My Business')[:60],
            'tagline': str(plan.get('tagline') or '')[:120],
            'currency': str(plan.get('currency') or '$')[:3],
            'colors': colors, 'pages': pages, 'forms': forms,
            'catalog': catalog, 'contact': contact}


def clean_fragment(text):
    """Keeps only safe page content: no scripts, styles, document tags or inline handlers."""
    t = text
    m = re.search(FENCE + r'(?:html)?\s*(.*?)' + FENCE, t, re.S)
    if m:
        t = m.group(1)
    m = re.search(r'<main[^>]*>(.*)</main>', t, re.S | re.I)
    if m:
        t = m.group(1)
    t = re.sub(r'<(script|style)\b.*?</\1>', '', t, flags=re.S | re.I)
    t = re.sub(r'</?(html|head|body|header|footer|nav|main)\b[^>]*>', '', t, flags=re.I)
    t = re.sub(r'<!DOCTYPE[^>]*>', '', t, flags=re.I)
    t = ON_ATTR.sub('', t)
    return t.strip()


def clean_css(css):
    m = re.search(FENCE + r'(?:css)?\s*(.*?)' + FENCE, css, re.S)
    if m:
        css = m.group(1)
    css = re.sub(r'@import[^;]*;', '', css)
    css = re.sub(r'url\(\s*["\']?\s*(https?:)?//[^)]*\)', 'none', css, flags=re.I)
    return css.strip()


def ensure_blocks(frag, site, page):
    extra = ''
    for name in page['forms']:
        if not re.search('data-form=["\']' + re.escape(name) + '["\']', frag):
            extra += ('<section class="section"><div class="container">'
                      '<form data-form="%s"></form></div></section>' % name)
    if page['catalog'] and 'data-catalog' not in frag:
        extra += '<section class="section"><div class="container"><div data-catalog></div></div></section>'
    if page['contact'] and 'data-contact' not in frag:
        extra += '<section class="section"><div class="container"><div data-contact></div></div></section>'
    return frag + extra


def nav_html(site, current):
    links = []
    for p in site['pages']:
        href = '/' if p['slug'] == 'index' else '/' + p['slug']
        cls = ' class="active"' if p['slug'] == current else ''
        links.append('<a href="%s"%s>%s</a>' % (href, cls, html.escape(p['title'])))
    return ('<header class="site-header"><div class="container site-bar">'
            '<a class="brand" href="/">%s</a><nav class="site-nav">%s</nav></div></header>'
            % (html.escape(site['business']), ''.join(links)))


def footer_html(site):
    c = site['contact']
    line = ' &middot; '.join(html.escape(x) for x in (c['address'], c['phone']) if x)
    return ('<footer class="site-footer"><div class="container"><p>&copy; %s</p>%s</div></footer>'
            % (html.escape(site['business']), '<p class="muted">%s</p>' % line if line else ''))


def page_html(site, page, fragment):
    c = site['colors']
    root = ':root{--primary:%s;--accent:%s;--bg:%s;--text:%s}' % (
        c['primary'], c['accent'], c['bg'], c['text'])
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s</title>\n<link rel="stylesheet" href="/style.css">\n<style>%s</style>\n'
            '<link rel="stylesheet" href="/theme.css">\n</head>\n<body>\n%s\n<main>\n%s\n</main>\n%s\n'
            '<script src="/site.js"></script>\n</body>\n</html>\n'
            % (html.escape(page['title'] + ' - ' + site['business']), root,
               nav_html(site, page['slug']), fragment, footer_html(site)))


def write_site(folder, site, fragments, theme_css=''):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'site.json').write_text(json.dumps(site, indent=2, ensure_ascii=False), encoding='utf-8')
    for p in site['pages']:
        frag = ensure_blocks(clean_fragment(fragments.get(p['slug'], '')), site, p)
        (folder / (p['slug'] + '.html')).write_text(page_html(site, p, frag), encoding='utf-8')
    (folder / 'theme.css').write_text(clean_css(theme_css), encoding='utf-8')
    for src, dst in (('site_server.py', 'server.py'), ('base.css', 'style.css'),
                     ('site.js', 'site.js'), ('admin.html', 'admin.html')):
        shutil.copy(HERE / 'templates' / src, folder / dst)
    if (HERE / 'wrapper_template.py').exists():
        shutil.copy(HERE / 'wrapper_template.py', folder / 'deploy_wrapper.py')