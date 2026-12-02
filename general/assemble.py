"""Writes a complete, runnable project folder from the spec and the agents' output."""
import re, json, html, shutil, pathlib, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / 'engine'
FENCE = chr(96) * 3
CUSTOM_STUB = 'from fastapi import APIRouter\n\nrouter = APIRouter()\n'


def clean_fragment(text):
    """Keeps page content only: no document tags, external scripts, links or @imports."""
    t = text or ''
    m = re.search(FENCE + r'(?:html)?\s*(.*?)' + FENCE, t, re.S)
    if m:
        t = m.group(1)
    m = re.search(r'<main[^>]*>(.*)</main>', t, re.S | re.I)
    if m:
        t = m.group(1)
    t = re.sub(r'<!DOCTYPE[^>]*>', '', t, flags=re.I)
    t = re.sub(r'<title\b.*?</title>', '', t, flags=re.S | re.I)
    t = re.sub(r'<script\b[^>]*\bsrc\s*=[^>]*>\s*</script>', '', t, flags=re.S | re.I)
    t = re.sub(r'<(link|meta)\b[^>]*>', '', t, flags=re.I)
    t = re.sub(r'</?(html|head|body|header|footer|nav|main)\b[^>]*>', '', t, flags=re.I)
    t = re.sub(r'@import[^;]*;', '', t)
    t = re.sub(r'url\(\s*["\']?\s*(https?:)?//[^)]*\)', 'none', t, flags=re.I)
    return t.strip()


def has_content(fragment):
    """True when a page fragment shows something: enough text, or a data widget, or a script."""
    if re.search(r'data-entity-(list|form)|<script', fragment or '', re.I):
        return True
    text = re.sub(r'<script\b.*?</script>|<style\b.*?</style>|<[^>]+>', ' ', fragment or '', flags=re.S)
    return len(text.strip()) > 40


def clean_css(css):
    t = css or ''
    m = re.search(FENCE + r'(?:css)?\s*(.*?)' + FENCE, t, re.S)
    if m:
        t = m.group(1)
    t = re.sub(r'</?style[^>]*>', '', t, flags=re.I)
    t = re.sub(r'@import[^;]*;', '', t)
    t = re.sub(r'url\(\s*["\']?\s*(https?:)?//[^)]*\)', 'none', t, flags=re.I)
    return t.strip()


def clean_python(text):
    t = text or ''
    m = re.search(FENCE + r'(?:python)?\s*(.*?)' + FENCE, t, re.S)
    return (m.group(1) if m else t).strip() + '\n'


def opts(spec):
    return spec.get('options') or {}


def show_login(spec):
    o = opts(spec)
    if o.get('static_mode'):
        return False
    needs_auth = any(p['requires_login'] for p in spec['pages']) or any(
        e['access'].get(a) in ('auth', 'owner') for e in spec['entities'] for a in e['access'])
    return o.get('admin_enabled', True) or needs_auth


def page_href(slug, rel):
    if rel:
        return 'index.html' if slug == 'index' else slug + '.html'
    return '/' if slug == 'index' else '/' + slug


def relativize(text, spec):
    """Turns /slug links into slug.html so a static project works when opened from a folder."""
    out = text.replace('"/static/', '"static/').replace("'/static/", "'static/").replace('`/static/', '`static/')
    for p in spec['pages']:
        slug = p['slug']
        if slug == 'index':
            out = re.sub(r'(["\'`])/(?=["\'`?#])', r'\1index.html', out)
            continue
        out = re.sub(r'(["\'`])/' + re.escape(slug) + r'(?=[?#"\'`])', r'\1' + slug + '.html', out)
    return out


def nav_html(spec, current, rel=False):
    links = []
    for p in spec['pages']:
        cls = ' class="active"' if p['slug'] == current else ''
        label = html.escape(p['title'])
        if p['slug'] == 'cart':
            label += ' <span class="cart-badge" id="cart-count">0</span>'
        links.append('<a href="%s"%s>%s</a>' % (page_href(p['slug'], rel), cls, label))
    if show_login(spec):
        links.append('<a id="auth-link" href="/account">Login</a>')
        links.append('<a id="admin-link" href="/admin" hidden>Admin</a>')
    return ('<header class="site-header"><div class="container site-bar">'
            '<a class="brand" href="%s">%s</a><nav class="site-nav">%s</nav></div></header>'
            % (page_href('index', rel), html.escape(spec['title']), ''.join(links)))


def footer_html(spec):
    tag = '<p class="muted">%s</p>' % html.escape(spec['tagline']) if spec['tagline'] else ''
    return ('<footer class="site-footer"><div class="container"><p>&copy; %s</p>%s</div></footer>'
            % (html.escape(spec['title']), tag))


def hex_rgb(h):
    return ','.join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5))


def page_html(spec, page, fragment, rel=False):
    st = spec['style']
    pre = '' if rel else '/'
    root = ':root{--primary:%s;--accent:%s;--bg:%s;--text:%s;--bs-primary-rgb:%s}' % (
        st['primary'], st['accent'], st['bg'], st['text'], hex_rgb(st['primary']))
    boot_css = boot_js = ''
    if opts(spec).get('bootstrap'):
        boot_css = ('<link rel="stylesheet" href="%sstatic/bootstrap.min.css">\n'
                    '<link rel="stylesheet" href="%sstatic/bootstrap-compat.css">\n' % (pre, pre))
        boot_js = '<script src="%sstatic/bootstrap.bundle.min.js"></script>\n' % pre
    frag = relativize(fragment, spec) if rel else fragment
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s</title>\n<link rel="stylesheet" href="%sstatic/app.css">\n%s<style>%s</style>\n'
            '<link rel="stylesheet" href="%sstatic/theme.css">\n'
            '<script src="%sstatic/spec.js"></script>\n<script src="%sstatic/app.js"></script>\n'
            '</head>\n<body>\n%s\n<main>\n%s\n</main>\n%s\n%s</body>\n</html>\n'
            % (html.escape(page['title'] + ' - ' + spec['title']), pre, boot_css, root, pre, pre, pre,
               nav_html(spec, page['slug'], rel), frag, footer_html(spec), boot_js))


def spec_js(spec):
    o = opts(spec)
    if not o.get('static_mode'):
        return 'window.SITE_SPEC = null;\n'
    public = {'title': spec['title'], 'currency': spec['currency'], 'options': o,
              'pages': [{'slug': p['slug'], 'title': p['title']} for p in spec['pages']],
              'entities': [{'name': e['name'], 'label': e['label'], 'fields': e['fields'],
                            'unique_together': e['unique_together'], 'seed': e['seed'],
                            'access': e['access']} for e in spec['entities']]}
    return 'window.SITE_SPEC = ' + json.dumps(public, ensure_ascii=False) + ';\n'


def readme(spec, passed):
    o = opts(spec)
    if o.get('static_mode'):
        return ('# %s\n\n%s\n\n## Open it\n\nThis is a static website. Everything is stored in the visitor\'s browser '
                '(localStorage), so no server or database is needed.\n\n- Easiest: open `static_site/index.html` in a browser.\n'
                '- To put it online, upload the contents of `static_site/` to any static host.\n'
                '- The folders next to it (server.py, pages/...) are only used for the builder\'s live preview.\n\n'
                'Note: data saved in localStorage stays on that one browser and device.\n\n'
                'Automatic checks passed: %s\n' % (spec['title'], spec['summary'], passed))
    return ('# %s\n\n%s\n\n## Run on your computer (PowerShell)\n\n'
            '    python -m pip install fastapi uvicorn\n'
            '    $env:ADMIN_EMAIL="you@example.com"\n'
            '    $env:ADMIN_PASSWORD="a-long-password"\n'
            '    python -m uvicorn server:app --port 8000\n\n'
            'Website: http://localhost:8000\nAdmin panel: http://localhost:8000/admin '
            '(log in with the email and password above)\n\n'
            '## Put it online\n\n'
            '- Set ADMIN_EMAIL and ADMIN_PASSWORD as environment variables on the host, never in files.\n'
            '- Use HTTPS (hosts normally provide it).\n'
            '- Set SITE_DB to a file on a persistent disk, or the database is lost when the host restarts.\n'
            '- Start command: python -m uvicorn server:app --host 0.0.0.0 --port $PORT\n\n'
            'Automatic checks passed: %s\n' % (spec['title'], spec['summary'], passed))


def copy_assets(spec, dest):
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name in ('app.js', 'app.css'):
        shutil.copy(ENGINE / 'static' / name, dest / name)
    if opts(spec).get('bootstrap'):
        for name in ('bootstrap.min.css', 'bootstrap.bundle.min.js', 'bootstrap-compat.css', 'BOOTSTRAP-LICENSE.txt'):
            shutil.copy(ENGINE / 'static' / name, dest / name)


def write_project(folder, spec, fragments, theme_css='', custom_code='', passed=False):
    folder = pathlib.Path(folder)
    (folder / 'pages').mkdir(parents=True, exist_ok=True)
    for name in ('core.py', 'server.py', 'admin.html', 'account.html'):
        shutil.copy(ENGINE / name, folder / name)
    copy_assets(spec, folder / 'static')
    css = clean_css(theme_css)
    (folder / 'static' / 'theme.css').write_text(css, encoding='utf-8')
    (folder / 'static' / 'spec.js').write_text(spec_js(spec), encoding='utf-8')
    (folder / 'spec.json').write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding='utf-8')
    frags = {}
    for p in spec['pages']:
        frag = clean_fragment(fragments.get(p['slug'], ''))
        if not frag:
            frag = '<section class="section"><div class="container"><h1>%s</h1></div></section>' % html.escape(p['title'])
        frags[p['slug']] = frag
        (folder / 'pages' / (p['slug'] + '.html')).write_text(page_html(spec, p, frag), encoding='utf-8')
    (folder / 'custom.py').write_text(custom_code or CUSTOM_STUB, encoding='utf-8')
    (folder / 'requirements.txt').write_text('fastapi\nuvicorn\n', encoding='utf-8')
    (folder / 'README.md').write_text(readme(spec, passed), encoding='utf-8')
    if opts(spec).get('static_mode'):
        site = folder / 'static_site'
        copy_assets(spec, site / 'static')
        (site / 'static' / 'theme.css').write_text(css, encoding='utf-8')
        (site / 'static' / 'spec.js').write_text(spec_js(spec), encoding='utf-8')
        for p in spec['pages']:
            (site / page_href(p['slug'], True)).write_text(page_html(spec, p, frags[p['slug']], rel=True), encoding='utf-8')


def make_zip(folder, only=None):
    folder = pathlib.Path(folder)
    zip_path = folder / 'project.zip'
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob('*')):
            rel = f.relative_to(folder).as_posix()
            if not f.is_file() or f.name in ('project.zip', 'site.db', 'server.log') or '__pycache__' in f.parts:
                continue
            if only is not None and rel not in only:
                continue
            z.write(f, rel)
    return zip_path


# --------------------------------------------------------------- single-file site

TAILWIND_CDN = 'https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4'
NAV_LINK = ('rounded-full px-3 py-1.5 text-sm font-medium transition-colors duration-300 '
            'hover:bg-slate-100 dark:hover:bg-slate-800')
SINGLE_SCRIPT = r"""
  // ---- View router: shows one view at a time, driven by the address hash, no page reload ----
  (function () {
    var views = Array.prototype.slice.call(document.querySelectorAll('[data-view]'));
    var links = Array.prototype.slice.call(document.querySelectorAll('[data-nav]'));
    var menu = document.getElementById('mobile-menu');
    var menuBtn = document.getElementById('menu-btn');
    var first = views[0].dataset.view;

    function setMenu(open) {
      menu.hidden = !open;
      menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    function show(name) {
      if (!views.some(function (v) { return v.dataset.view === name; })) name = first;
      views.forEach(function (v) {
        var on = v.dataset.view === name;
        v.hidden = !on;
        if (on) {
          // fade the view in
          v.classList.add('opacity-0');
          requestAnimationFrame(function () { requestAnimationFrame(function () { v.classList.remove('opacity-0'); }); });
        }
      });
      links.forEach(function (a) {
        var on = a.dataset.nav === name;
        a.classList.toggle('bg-primary', on);
        a.classList.toggle('text-white', on);
        a.setAttribute('aria-current', on ? 'page' : 'false');
      });
      document.title = TITLES[name] + ' - ' + SITE_NAME;
      window.scrollTo(0, 0);
      setMenu(false);
    }

    window.addEventListener('hashchange', function () { show(location.hash.slice(1)); });
    menuBtn.addEventListener('click', function () { setMenu(menu.hidden); });
    show(location.hash.slice(1));
  })();

  // ---- Dark / light theme toggle, remembered in localStorage ----
  (function () {
    var btn = document.getElementById('theme-btn');
    var icon = document.getElementById('theme-icon');
    function paint() {
      var dark = document.documentElement.classList.contains('dark');
      icon.textContent = dark ? '\u2600\ufe0f' : '\ud83c\udf19';
      btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
    }
    btn.addEventListener('click', function () {
      var dark = document.documentElement.classList.toggle('dark');
      try { localStorage.setItem('theme', dark ? 'dark' : 'light'); } catch (e) {}
      paint();
    });
    paint();
  })();
"""


def view_id(slug):
    return 'home' if slug == 'index' else slug


def single_html(spec, fragments):
    """The complete one-file site: Tailwind, sticky menu, hamburger, theme toggle, view router, footer."""
    st = spec['style']
    titles = {view_id(p['slug']): p['title'] for p in spec['pages']}
    desk = ''.join('<a href="#%s" data-nav="%s" class="%s">%s</a>' % (
        view_id(p['slug']), view_id(p['slug']), NAV_LINK, html.escape(p['title'])) for p in spec['pages'])
    mob = ''.join('<a href="#%s" data-nav="%s" class="block %s">%s</a>' % (
        view_id(p['slug']), view_id(p['slug']), NAV_LINK, html.escape(p['title'])) for p in spec['pages'])
    views = ''
    for p in spec['pages']:
        vid = view_id(p['slug'])
        frag = clean_fragment(fragments.get(p['slug'], '')) or (
            '<section class="mx-auto max-w-5xl px-4 py-16"><h1 class="text-3xl font-bold">%s</h1></section>' % html.escape(p['title']))
        views += ('<!-- begin view %s -->\n<section id="view-%s" data-view="%s" class="transition-opacity duration-300" hidden>\n'
                  '%s\n</section>\n<!-- end view %s -->\n' % (vid, vid, vid, frag, vid))
    tag = ' &middot; %s' % html.escape(spec['tagline']) if spec['tagline'] else ''
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>%(title)s</title>\n'
            '<script>\n  /* Apply the saved theme before the page paints, to avoid a flash of the wrong theme */\n'
            "  try { var t = localStorage.getItem('theme'); if (t === 'dark' || (!t && matchMedia('(prefers-color-scheme: dark)').matches)) document.documentElement.classList.add('dark'); } catch (e) {}\n"
            '</script>\n<script src="%(cdn)s"></script>\n'
            '<style type="text/tailwindcss">\n  @custom-variant dark (&:where(.dark, .dark *));\n'
            '  @theme {\n    --color-primary: %(primary)s;\n    --color-accent: %(accent)s;\n  }\n</style>\n</head>\n'
            '<body class="flex min-h-screen flex-col bg-white text-slate-900 transition-colors duration-300 dark:bg-slate-950 dark:text-slate-100">\n'
            '<!-- Sticky navigation bar -->\n'
            '<header class="sticky top-0 z-50 border-b border-slate-200 bg-white/90 backdrop-blur transition-colors duration-300 dark:border-slate-800 dark:bg-slate-950/90">\n'
            '  <div class="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3">\n'
            '    <a href="#home" data-nav-brand class="text-lg font-bold text-primary">%(title)s</a>\n'
            '    <nav class="hidden items-center gap-1 md:flex" aria-label="Main">%(desk)s</nav>\n'
            '    <div class="flex items-center gap-2">\n'
            '      <button id="theme-btn" type="button" aria-label="Toggle dark mode" class="rounded-full p-2 transition-colors duration-300 hover:bg-slate-100 dark:hover:bg-slate-800"><span id="theme-icon" aria-hidden="true"></span></button>\n'
            '      <button id="menu-btn" type="button" aria-label="Open menu" aria-expanded="false" aria-controls="mobile-menu" class="rounded-lg p-2 transition-colors duration-300 hover:bg-slate-100 md:hidden dark:hover:bg-slate-800">\n'
            '        <span class="block h-0.5 w-6 bg-current"></span><span class="mt-1.5 block h-0.5 w-6 bg-current"></span><span class="mt-1.5 block h-0.5 w-6 bg-current"></span>\n'
            '      </button>\n    </div>\n  </div>\n'
            '  <nav id="mobile-menu" hidden class="space-y-1 border-t border-slate-200 px-4 py-3 md:hidden dark:border-slate-800" aria-label="Mobile">%(mob)s</nav>\n'
            '</header>\n\n<main class="flex-1">\n%(views)s</main>\n\n'
            '<footer class="border-t border-slate-200 py-8 text-center text-sm text-slate-600 dark:border-slate-800 dark:text-slate-400">\n'
            '  <p>&copy; %(title)s%(tag)s</p>\n</footer>\n\n'
            '<script>\n  var SITE_NAME = %(site_js)s;\n  var TITLES = %(titles_js)s;\n%(script)s</script>\n</body>\n</html>\n'
            % {'title': html.escape(spec['title']), 'cdn': TAILWIND_CDN, 'primary': st['primary'], 'accent': st['accent'],
               'desk': desk, 'mob': mob, 'views': views, 'tag': tag, 'script': SINGLE_SCRIPT,
               'site_js': json.dumps(spec['title']), 'titles_js': json.dumps(titles)})


def single_readme(spec, passed):
    return ('# %s\n\n%s\n\n## Open it\n\nThis whole website is one file: `index.html`.\n\n'
            '- Double-click `index.html` to open it in a browser (it needs an internet connection, because Tailwind CSS '
            'is loaded from the jsDelivr CDN).\n- To put it online, upload `index.html` to any static host.\n\n'
            'It uses Tailwind CSS, vanilla JavaScript, a hash-based view router (no page reloads), a sticky menu with a '
            'mobile hamburger button and a dark/light toggle saved in localStorage.\n\n'
            'Automatic checks passed: %s\n' % (spec['title'], spec['summary'], passed))


def write_single(folder, spec, fragments, passed=False):
    folder = pathlib.Path(folder)
    (folder / 'static').mkdir(parents=True, exist_ok=True)
    (folder / 'index.html').write_text(single_html(spec, fragments), encoding='utf-8')
    shutil.copy(ENGINE / 'single_server.py', folder / 'server.py')
    shutil.copy(ENGINE / 'static' / 'tailwind-browser.js', folder / 'static' / 'tailwind-browser.js')
    (folder / 'spec.json').write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding='utf-8')
    (folder / 'README.md').write_text(single_readme(spec, passed), encoding='utf-8')
