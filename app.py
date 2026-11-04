import threading, time, pathlib
import streamlit as st
import streamlit.components.v1 as components
from company2 import run_full
from runner import start_server, stop_server

st.set_page_config(page_title='AI Software Company', layout='wide')


@st.cache_resource
def get_jobs():
    return {}


jobs = get_jobs()


def worker(job, goal):
    def log(agent, msg):
        job['logs'].append(agent + ': ' + msg)
    try:
        job['result'] = run_full(goal, log)
    except Exception as e:
        job['error'] = str(e)
    job['done'] = True


def show_page(url):
    try:
        st.iframe(url, height=800)
    except AttributeError:
        components.iframe(url, height=800)


st.title('AI Software Company')
st.caption('Type a booking-system request. The agents build the backend and frontend, '
           'test them in a real browser, and the live site appears below.')

job = jobs.get('current')
running = bool(job) and not job['done']

goal = st.text_area('CEO request',
                    'Make an online booking system for a hair salon with an admin page', height=90)

if st.button('Build it', type='primary', disabled=running):
    if job and job.get('result') and job['result'].get('proc'):
        stop_server(job['result']['proc'])
    job = {'logs': [], 'done': False, 'result': None, 'error': None}
    jobs['current'] = job
    threading.Thread(target=worker, args=(job, goal), daemon=True).start()
    st.rerun()

if job:
    st.subheader('Finished' if job['done'] else 'Agents are working...')
    for line in job['logs']:
        st.write(line)
    if not job['done']:
        time.sleep(2)
        st.rerun()
    elif job['error']:
        st.error(job['error'])
    else:
        r = job['result']
        folder = pathlib.Path(r['folder'])
        alive = r.get('proc') is not None and r['proc'].poll() is None
        if r['passed']:
            st.success('All API, browser and security checks passed.')
        else:
            st.warning('Delivered with open issues: ' + '; '.join(i[:200] for i in r['issues'][:4]))
        if not alive:
            st.warning('The live site is not running.')
            if st.button('Start the live site'):
                proc, url, err = start_server(r['folder'])
                if err:
                    st.error(err)
                else:
                    r['proc'], r['url'] = proc, url
                    st.rerun()
        tab1, tab2, tab3, tab4 = st.tabs(['Live website', 'Admin page', 'Code', 'Specs'])
        with tab1:
            if alive:
                st.markdown('[Open in a new tab](' + r['url'] + '/)')
                show_page(r['url'] + '/')
        with tab2:
            if alive:
                st.markdown('[Open in a new tab](' + r['url'] + '/admin)')
                show_page(r['url'] + '/admin')
        with tab3:
            for name, lang in (('server.py', 'python'), ('index.html', 'html'), ('admin.html', 'html')):
                st.subheader(name)
                st.code((folder / name).read_text(encoding='utf-8'), language=lang)
        with tab4:
            st.markdown(r['spec'])
        with open(r['zip'], 'rb') as f:
            st.download_button('Download project (zip)', f.read(), file_name='project.zip')
        st.caption('Saved in: ' + r['folder'])