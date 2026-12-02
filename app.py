import threading, time, pathlib
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title='AI Software Company', layout='wide')

MODE_GENERAL = 'Any website or web app (new general builder)'
MODE_BOOKING = 'Appointment booking system (older builder)'


@st.cache_resource
def get_jobs():
    return {}


jobs = get_jobs()


def stop_preview(job):
    proc = ((job or {}).get('result') or {}).get('proc')
    if proc is not None:
        try:
            proc.terminate()
        except Exception:
            pass


def worker(job, goal, mode):
    def log(agent, msg):
        job['logs'].append(agent + ': ' + msg)
    try:
        if mode == MODE_GENERAL:
            from general.company3 import run_general
            job['result'] = run_general(goal, log)
        else:
            from company2 import run_full
            job['result'] = run_full(goal, log)
    except Exception as e:
        job['error'] = str(e)
    job['done'] = True


def show_page(url, height=800):
    try:
        st.iframe(url, height=height)
    except AttributeError:
        components.iframe(url, height=height)


def read(path):
    try:
        return pathlib.Path(path).read_text(encoding='utf-8')
    except Exception:
        return ''


def show_general(r):
    folder = pathlib.Path(r['folder'])
    alive = r.get('proc') is not None and r['proc'].poll() is None
    if r['passed']:
        st.success('All automatic checks passed.')
    else:
        st.warning('Delivered with open issues:\n\n' + '\n'.join('- ' + i[:220] for i in r['issues'][:6]))
    cov = r.get('coverage') or []
    if cov:
        done = sum(1 for c in cov if c['status'] in ('done', 'platform'))
        st.metric('Requirements implemented', '%d of %d' % (done, len(cov)))
    for n in r['notes']:
        st.info(n)
    if not alive:
        st.warning('The live preview is not running. Download the zip below and follow README.md.')
    t1, t2, t3, t4, t5 = st.tabs(['Website', 'Admin panel', 'Requirements', 'Plan', 'Code'])
    with t1:
        if alive:
            st.markdown('[Open in a new tab](' + r['url'] + '/)')
            show_page(r['url'] + '/')
    with t2:
        opts = r['spec'].get('options') or {}
        if opts.get('static_mode') or not opts.get('admin_enabled', True):
            if opts.get('single_file'):
                extra = (' The whole site is one file: download the zip and double-click index.html '
                         '(it loads Tailwind from the internet), or upload index.html to any static host.')
            elif opts.get('static_mode'):
                extra = (' It is a static site: its data lives in each visitor\'s browser (localStorage). Download the zip '
                         'and open static_site/index.html, or upload the static_site folder to any static host.')
            else:
                extra = ''
            st.info('This site has no admin panel, as you asked.' + extra)
        elif alive:
            st.markdown('Preview login: **' + r['admin_email'] + '** / **' + r['admin_password'] +
                        '** (valid for this preview only)')
            st.markdown('[Open in a new tab](' + r['url'] + '/admin)')
            show_page(r['url'] + '/admin')
    with t3:
        icons = {'done': '✅ done', 'platform': '🧩 admin panel', 'partial': '⚠️ partial',
                 'missing': '❌ missing', 'unchecked': '❔ not checked'}
        st.caption('Every requirement from your text, where it was built, and whether the auditor found it implemented.')
        rows = [{'ID': c['id'], 'Requirement': c['text'], 'Status': icons.get(c['status'], c['status']),
                 'Built on': ', '.join(c['pages']), 'Note': c['note']} for c in cov]
        try:
            st.dataframe(rows, width='stretch', hide_index=True)
        except TypeError:
            st.dataframe(rows, use_container_width=True, hide_index=True)
    with t4:
        st.subheader('Requirements as understood by the CEO')
        st.text(r['analysis'])
        st.subheader('Architecture (spec.json)')
        st.json(r['spec'])
    with t5:
        if (r['spec'].get('options') or {}).get('single_file'):
            with st.expander('index.html (the whole site)', expanded=True):
                st.code(read(folder / 'index.html'), language='html')
        for p in ([] if (r['spec'].get('options') or {}).get('single_file') else r['spec']['pages']):
            with st.expander('pages/' + p['slug'] + '.html'):
                st.code(read(folder / 'pages' / (p['slug'] + '.html')), language='html')
        if not (r['spec'].get('options') or {}).get('single_file'):
            with st.expander('custom.py'):
                st.code(read(folder / 'custom.py'), language='python')
            with st.expander('static/theme.css'):
                st.code(read(folder / 'static' / 'theme.css'), language='css')
    with open(r['zip'], 'rb') as f:
        st.download_button('Download the project (zip)', f.read(), file_name='project.zip')
    st.caption('Saved in: ' + r['folder'])


def show_booking(r):
    folder = pathlib.Path(r['folder'])
    alive = r.get('proc') is not None and r['proc'].poll() is None
    if r['passed']:
        st.success('All API, browser and security checks passed.')
    else:
        st.warning('Delivered with open issues: ' + '; '.join(i[:200] for i in r['issues'][:4]))
    tab1, tab2, tab3 = st.tabs(['Live website', 'Admin page', 'Code'])
    with tab1:
        if alive:
            show_page(r['url'] + '/')
    with tab2:
        if alive:
            show_page(r['url'] + '/admin')
    with tab3:
        for name, lang in (('server.py', 'python'), ('index.html', 'html'), ('admin.html', 'html')):
            st.subheader(name)
            st.code(read(folder / name), language=lang)
    with open(r['zip'], 'rb') as f:
        st.download_button('Download project (zip)', f.read(), file_name='project.zip')


st.title('AI Software Company')
st.caption('Describe the website or web app you want, as short or as detailed as you like. '
           'The agents plan it, build the backend and the pages, test it in a real browser, and show it below.')

job = jobs.get('current')
running = bool(job) and not job['done']

mode = st.radio('What do you want to build?', [MODE_GENERAL, MODE_BOOKING], horizontal=True, disabled=running)
goal = st.text_area(
    'Your requirements', height=230, disabled=running,
    placeholder='Example: A website for my restaurant with 5 pages (home, menu, reservations, about, contact). '
                'Customers can book a table for a date and time, and the same table cannot be booked twice. '
                'The menu has categories and prices that I can edit in an admin panel. Warm, rustic look.')

if st.button('Build it', type='primary', disabled=running or not goal.strip()):
    stop_preview(job)
    job = {'logs': [], 'done': False, 'result': None, 'error': None, 'mode': mode}
    jobs['current'] = job
    threading.Thread(target=worker, args=(job, goal, mode), daemon=True).start()
    st.rerun()

if job:
    st.subheader('Finished' if job['done'] else 'The agents are working...')
    for line in job['logs']:
        st.write(line)
    if not job['done']:
        time.sleep(2)
        st.rerun()
    elif job['error']:
        st.error(job['error'])
    elif job.get('mode') == MODE_GENERAL:
        show_general(job['result'])
    else:
        show_booking(job['result'])
