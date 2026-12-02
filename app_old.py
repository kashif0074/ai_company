import threading, time, pathlib
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title='AI Software Company', layout='wide')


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


def worker(job, goal):
    def log(agent, msg):
        job['logs'].append(agent + ': ' + msg)
    try:
        from general.company3 import run_general
        job['result'] = run_general(goal, log)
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
            st.info('This site has no admin panel, as you asked.' + (
                ' It is a static site: its data lives in each visitor\'s browser (localStorage). Download the zip and '
                'open static_site/index.html, or upload the static_site folder to any static host.'
                if opts.get('static_mode') else ''))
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
        st.subheader('Build and verification plan')
        for stage in r.get('development_plan', []):
            st.markdown('#### ' + stage['stage'])
            for item in stage['items']:
                st.markdown('- ' + item)
        st.subheader('Requirements as understood by the CEO')
        st.text(r['analysis'])
        st.subheader('Architecture (spec.json)')
        st.json(r['spec'])
    with t5:
        for p in r['spec']['pages']:
            with st.expander('pages/' + p['slug'] + '.html'):
                st.code(read(folder / 'pages' / (p['slug'] + '.html')), language='html')
        with st.expander('custom.py'):
            st.code(read(folder / 'custom.py'), language='python')
        with st.expander('static/theme.css'):
            st.code(read(folder / 'static' / 'theme.css'), language='css')
    with open(r['zip'], 'rb') as f:
        st.download_button('Download the project (zip)', f.read(), file_name='project.zip')
    st.caption('Saved in: ' + r['folder'])


st.title('AI Software Company')
st.caption('Describe the website or web app you want, as short or as detailed as you like. '
           'The agents plan the architecture, build the pages and backend, test the project, and show it below.')

job = jobs.get('current')
running = bool(job) and not job['done']

goal = st.text_area(
    'Your requirements', height=230, disabled=running,
    placeholder='Describe any website or web app: its purpose, users, pages, features, data, design, and integrations. '
                'You can include detailed or multi-section requirements.')

if st.button('Build it', type='primary', disabled=running or not goal.strip()):
    stop_preview(job)
    job = {'logs': [], 'done': False, 'result': None, 'error': None}
    jobs['current'] = job
    threading.Thread(target=worker, args=(job, goal), daemon=True).start()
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
    else:
        show_general(job['result'])
