# General website builder: install

1. Close Streamlit if it is running (Ctrl+C in its terminal).
2. Copy your current `app.py` to `app_old.py` (the new `app.py` replaces it and still contains the older booking builder).
3. Extract this zip INTO your `ai-company` folder, so that you get `ai-company\engine\`, `ai-company\general\`,
   `ai-company\app.py` and `ai-company\build_general.py`. Allow it to overwrite `app.py`.
4. Nothing new to install (it uses fastapi, uvicorn, playwright and streamlit, which you already have).
5. Check it loads, in the terminal (venv active, inside ai-company):
       python -c "from general.company3 import run_general; print('general builder OK')"
6. Start the app:  python -m streamlit run app.py
   Or build from the command line:  python build_general.py "describe the website you want"

Generated projects are written to ai-company\workspace\site-<number>\ . Each one is a normal folder you can run
with the steps in its README.md (ADMIN_EMAIL and ADMIN_PASSWORD environment variables, then uvicorn).

## Update (requirement tracking)
This version breaks your text into numbered requirements (R1, R2, ...), makes sure each one is placed on a page,
gives each page developer the exact requirements for that page, and has an auditor check every page against them.
Missing or partial requirements are sent back for repair. The "Requirements" tab shows the final status of each one.
Files changed since the first version: app.py, general/company3.py, general/spec.py.

## Update 2 (big requirement lists)
- Your text is read in chunks, so long requirement documents are no longer cut off (up to 80 requirements).
- The plan is made in 4 small steps (pages, data model, extra endpoints, sample content). If the AI cannot produce a plan,
  the build now stops with a clear message instead of delivering a one-page site.
- Pages with many requirements are written in small parts and audited part by part; the auditor's answers are verified.
- New for shops and ordering sites: a shopping cart in the browser (window.cart, "Add to cart" buttons via data-cart,
  a Cart link with a live count in the menu bar when a page has the slug cart), picture fields, and trusted lookups
  such as order tracking by id and phone through custom endpoints.
Files changed since update 1: general/company3.py, general/spec.py, general/assemble.py, general/tester.py,
engine/core.py, engine/static/app.js, engine/static/app.css.

## Update 3 (static sites, Bootstrap, site-wide rules)
- "Local storage / no database / no backend" in the requirements now builds a STATIC site: no server needed, data kept in
  the visitor's browser, and a ready folder `static_site/` that opens straight from the file system or any static host.
- "No admin panel" removes the admin page and links. "Bootstrap" loads a bundled Bootstrap 5.3. "Exactly N pages" is enforced.
- Rules about the whole site (colors, fonts, responsive, technology, restrictions) are applied to every page and checked
  separately; the "admin panel" label is only used for requirements that really are about the owner managing data.
- If the auditor's answer for a requirement is unusable, that requirement is checked on its own.
Files changed: general/company3.py, general/spec.py, general/assemble.py, general/tester.py, engine/server.py,
engine/static/app.js, engine/static/app.css, engine/static/bootstrap-compat.css (new), bootstrap files (new), app.py.

## Update 4 (single-file Tailwind sites)
- Requirements such as "everything in a single HTML file", "SPA / switch views without reloading", "Tailwind CSS",
  "vanilla JavaScript", "hamburger menu", "dark/light theme" now build ONE `index.html`:
  Tailwind v4 browser build, a sticky menu, a hamburger button on phones, a dark/light toggle remembered in localStorage,
  a hash-based view router (no page reloads) and a footer. The agents write only the content of each view.
- The zip for such a site contains just `index.html` and `README.md`. It loads Tailwind from the jsDelivr CDN, so it needs
  internet. The live preview inside the builder uses a bundled copy (engine/static/tailwind-browser.js, MIT license).
- QA for these sites checks: views switch without a reload, the hamburger opens the menu at phone width, the theme toggle
  changes the page, the header stays visible, no custom CSS or external libraries, contact forms validate and show a
  success message, no sideways scrolling, no JavaScript errors.
- The auditor now receives the platform facts (single file, doctype, router, sticky header, toggle), so it no longer
  reports them as missing.
New files: engine/single_server.py, engine/static/tailwind-browser.js, engine/static/TAILWIND-LICENSE.txt.
Changed: general/company3.py, general/spec.py, general/assemble.py, general/tester.py, app.py.
Also included: requirements-clean.txt, a portable replacement for a Conda-export requirements.txt.
