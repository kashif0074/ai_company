(function () {
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  var today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

  function renderCatalog(box, site) {
    box.classList.add('catalog');
    (site.catalog || []).forEach(function (cat) {
      var sec = el('div', 'cat');
      sec.appendChild(el('h3', 'cat-title', cat.category));
      (cat.items || []).forEach(function (it) {
        var row = el('div', 'cat-item');
        var left = el('div');
        left.appendChild(el('div', 'cat-name', it.name));
        if (it.description) left.appendChild(el('div', 'cat-desc muted', it.description));
        row.appendChild(left);
        if (it.price !== '' && it.price !== undefined) {
          row.appendChild(el('div', 'cat-price', (site.currency || '$') + it.price));
        }
        sec.appendChild(row);
      });
      box.appendChild(sec);
    });
  }

  function renderContact(box, site) {
    var c = site.contact || {};
    var ul = el('ul', 'contact-list');
    [['Address', c.address], ['Phone', c.phone], ['Email', c.email], ['Hours', c.hours]]
      .forEach(function (pair) {
        if (pair[1]) ul.appendChild(el('li', '', pair[0] + ': ' + pair[1]));
      });
    box.appendChild(ul);
  }

  function renderForm(form, site) {
    var def = (site.forms || []).find(function (f) { return f.name === form.dataset.form; });
    if (!def) return;
    form.classList.add('form-card');
    form.appendChild(el('h3', 'form-title', def.title));
    def.fields.forEach(function (f) {
      var wrap = el('div', 'field');
      var id = 'f_' + def.name + '_' + f.name;
      var label = el('label', '', f.label);
      label.htmlFor = id;
      var input;
      if (f.type === 'textarea') {
        input = el('textarea');
      } else if (f.type === 'select') {
        input = el('select');
        input.appendChild(new Option('Choose...', ''));
        (f.options || []).forEach(function (o) { input.appendChild(new Option(o, o)); });
      } else {
        input = el('input');
        input.type = f.type || 'text';
      }
      input.id = id;
      input.name = f.name;
      if (f.required) input.required = true;
      if (f.type === 'date') input.min = today;
      if (f.type === 'number') {
        if (f.min !== undefined) input.min = f.min;
        if (f.max !== undefined) input.max = f.max;
      }
      wrap.appendChild(label);
      wrap.appendChild(input);
      form.appendChild(wrap);
    });
    var btn = el('button', 'btn', def.submit_label || 'Send');
    btn.type = 'submit';
    var msg = el('div', 'message');
    msg.setAttribute('role', 'status');
    form.appendChild(btn);
    form.appendChild(msg);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var data = {};
      new FormData(form).forEach(function (v, k) { data[k] = v; });
      btn.disabled = true;
      fetch('/api/forms/' + def.name, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
      }).then(function (r) {
        return r.json().then(function (j) { return { ok: r.ok, j: j }; });
      }).then(function (res) {
        msg.className = 'message ' + (res.ok ? 'ok' : 'err');
        if (res.ok) {
          msg.textContent = res.j.message || 'Thank you!';
          form.reset();
        } else {
          msg.textContent = typeof res.j.detail === 'string' ? res.j.detail : 'Please check the form';
        }
      }).catch(function () {
        msg.className = 'message err';
        msg.textContent = 'Network error, please try again';
      }).then(function () { btn.disabled = false; });
    });
  }

  fetch('/api/site').then(function (r) { return r.json(); }).then(function (site) {
    document.querySelectorAll('[data-catalog]').forEach(function (b) { renderCatalog(b, site); });
    document.querySelectorAll('[data-contact]').forEach(function (b) { renderContact(b, site); });
    document.querySelectorAll('form[data-form]').forEach(function (f) { renderForm(f, site); });
  }).catch(function () {});
})();