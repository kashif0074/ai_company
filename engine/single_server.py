"""Preview server for a single-file site. The downloadable index.html loads Tailwind from a CDN;
this preview swaps in the bundled copy so it also works offline."""
import pathlib
from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

HERE = pathlib.Path(__file__).parent
CDN = 'https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4'
app = FastAPI()


@app.get('/api/health')
def health():
    return {'ok': True, 'custom_error': ''}


@app.get('/favicon.ico')
def favicon():
    return Response(status_code=204)


@app.get('/')
def home():
    page = (HERE / 'index.html').read_text(encoding='utf-8').replace(CDN, '/static/tailwind-browser.js')
    return HTMLResponse(page)


(HERE / 'static').mkdir(exist_ok=True)
app.mount('/static', StaticFiles(directory=str(HERE / 'static')), name='static')
