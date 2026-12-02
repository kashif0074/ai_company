/* Runtime shared by every generated page: window.api, window.auth, window.ui and two widgets. */
(function () {
  var TOKEN_KEY = 'site_token';
  var specPromise = null;
  var SITE = window.SITE_SPEC || null;
  var STATIC = !!(SITE && SITE.options && SITE.options.static_mode);

  function getToken() {
    try { return localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { return ''; }
  }
  function setToken(t) {
    try { if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY); } catch (e) {}
  }

  function request(method, url, body) {
    var opt = { method: method, headers: {} };
    var t = getToken();
    if (t) opt.headers['Authorization'] = 'Bearer ' + t;
    if (body !== undefined) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    return fetch(url, opt).then(function (r) {
      return r.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : null; } catch (e) {}
        if (!r.ok) {
          var msg = 'Request failed (' + r.status + ')';
          if (data && typeof data.detail === 'string') msg = data.detail;
          else if (data && Array.isArray(data.detail) && data.detail[0] && data.detail[0].msg) msg = data.detail[0].msg;
          var err = new Error(msg);
          err.status = r.status;
          throw err;
        }
        return data;
      });
    });
  }

  function query(params) {
    var parts = [];
    Object.keys(params || {}).forEach(function (k) {
      if (params[k] !== undefined && params[k] !== null && params[k] !== '') {
        parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(params[k]));
      }
    });
    return parts.length ? '?' + parts.join('&') : '';
  }

  var api = {
    get: function (url) { return request('GET', url); },
    post: function (url, body) { return request('POST', url, body === undefined ? {} : body); },
    put: function (url, body) { return request('PUT', url, body); },
    del: function (url) { return request('DELETE', url); },
    list: function (entity, params) { return request('GET', '/api/e/' + entity + query(params)); },
    getOne: function (entity, id) { return request('GET', '/api/e/' + entity + '/' + id); },
    create: function (entity, data) { return request('POST', '/api/e/' + entity, data); },
    update: function (entity, id, data) { return request('PUT', '/api/e/' + entity + '/' + id, data); },
    remove: function (entity, id) { return request('DELETE', '/api/e/' + entity + '/' + id); },
    spec: function () {
      if (!specPromise) specPromise = request('GET', '/api/spec');
      return specPromise;
    }
  };

  var auth = {
    user: null,
    me: function () {
      if (!getToken()) { auth.user = null; return Promise.resolve(null); }
      return request('GET', '/api/auth/me').then(function (u) { auth.user = u; return u; })
        .catch(function () { setToken(''); auth.user = null; return null; });
    },
    login: function (email, password) {
      return request('POST', '/api/auth/login', { email: email, password: password }).then(function (r) {
        setToken(r.token); auth.user = r.user; return r.user;
      });
    },
    register: function (email, password, name) {
      return request('POST', '/api/auth/register', { email: email, password: password, name: name }).then(function (r) {
        setToken(r.token); auth.user = r.user; return r.user;
      });
    },
    logout: function () {
      return request('POST', '/api/auth/logout', {}).catch(function () {}).then(function () {
        setToken(''); auth.user = null;
      });
    }
  };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }

  function today() {
    return new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  }

  var toastTimer = null;
  function toast(msg, ok) {
    var old = document.querySelector('.toast');
    if (old) old.remove();
    var t = el('div', 'toast' + (ok === false ? ' err' : ''), msg);
    t.setAttribute('role', 'status');
    document.body.appendChild(t);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.remove(); }, 3500);
  }

  // Builds the labelled inputs for an entity's fields inside a form. record = existing values (optional).
  function entityFields(form, entity, record) {
    entity.fields.forEach(function (f) {
      var wrap = el('div', 'field');
      var id = 'f_' + entity.name + '_' + f.name + '_' + Math.floor(Math.random() * 1e6);
      var label = el('label', '', f.label || f.name);
      label.htmlFor = id;
      var input;
      var type = f.type || 'text';
      if (type === 'textarea') {
        input = el('textarea');
        input.rows = 4;
      } else if (type === 'select') {
        input = el('select');
        input.appendChild(new Option('Choose...', ''));
        (f.options || []).forEach(function (o) { input.appendChild(new Option(o, o)); });
      } else if (type === 'boolean') {
        input = el('input');
        input.type = 'checkbox';
      } else {
        input = el('input');
        input.type = { email: 'email', tel: 'tel', url: 'text', number: 'number', date: 'date' }[type] || 'text';
      }
      input.id = id;
      input.name = f.name;
      if (f.required && type !== 'boolean') input.required = true;
      if (type === 'date' && f.future_only) input.min = today();
      if (type === 'number') {
        if (f.min !== undefined) input.min = f.min;
        if (f.max !== undefined) input.max = f.max;
        input.step = 'any';
      }
      if (record && record[f.name] !== undefined && record[f.name] !== null) {
        if (type === 'boolean') input.checked = !!record[f.name];
        else input.value = record[f.name];
      }
      if (type === 'boolean') { wrap.appendChild(input); wrap.appendChild(label); wrap.className = 'field row'; }
      else { wrap.appendChild(label); wrap.appendChild(input); }
      form.appendChild(wrap);
    });
  }

  // Reads a form built by entityFields into a plain object (empty values are left out).
  function readForm(form, entity) {
    var data = {};
    entity.fields.forEach(function (f) {
      var input = form.elements[f.name];
      if (!input) return;
      if (f.type === 'boolean') { data[f.name] = input.checked; return; }
      var v = (input.value || '').trim();
      if (v === '') return;
      data[f.name] = f.type === 'number' ? Number(v) : v;
    });
    return data;
  }

  var ui = {
    el: el, toast: toast, entityFields: entityFields, readForm: readForm, today: today,
    esc: function (s) {
      return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
      });
    }
  };

  // ------------------------------------------------------------ shopping cart (kept in the browser)
  var CART_KEY = 'site_cart';
  function readCart() {
    try { return JSON.parse(localStorage.getItem(CART_KEY) || '[]'); } catch (e) { return []; }
  }
  function saveCart(list) {
    try { localStorage.setItem(CART_KEY, JSON.stringify(list)); } catch (e) {}
    updateBadge();
  }
  function updateBadge() {
    var n = cart.count();
    document.querySelectorAll('#cart-count').forEach(function (b) { b.textContent = n; });
  }
  var cart = {
    items: readCart,
    add: function (item, qty) {
      qty = Number(qty) || 1;
      var key = item.key || ((item.entity || 'item') + ':' + (item.id !== undefined ? item.id : item.name));
      var list = readCart();
      var found = list.find(function (i) { return i.key === key; });
      if (found) found.qty += qty;
      else list.push({ key: key, id: item.id, entity: item.entity, name: String(item.name), price: Number(item.price) || 0, qty: qty, note: item.note || '' });
      saveCart(list);
    },
    setQty: function (key, qty) {
      var list = readCart().map(function (i) { if (i.key === key) i.qty = Math.max(0, Number(qty) || 0); return i; })
        .filter(function (i) { return i.qty > 0; });
      saveCart(list);
    },
    remove: function (key) { saveCart(readCart().filter(function (i) { return i.key !== key; })); },
    clear: function () { saveCart([]); },
    count: function () { return readCart().reduce(function (n, i) { return n + i.qty; }, 0); },
    total: function () { return Math.round(readCart().reduce(function (s, i) { return s + i.price * i.qty; }, 0) * 100) / 100; }
  };

  window.api = api;
  window.auth = auth;
  window.ui = ui;
  window.cart = cart;

  // ------------------------------------------- static mode: no server, data lives in localStorage
  if (STATIC) {
    var EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/, TEL_RE = /^[0-9+\-\s()]{7,20}$/, URL_RE = /^(https?:\/\/|\/)\S*$/;
    var failWith = function (status, msg) { var e = new Error(msg); e.status = status; return e; };
    var entityNamed = function (name) {
      var e = SITE.entities.find(function (x) { return x.name === name; });
      if (!e) throw failWith(404, 'Unknown entity: ' + name);
      return e;
    };
    var cleanRecord = function (ent, body, partial, seeding) {
      if (!body || typeof body !== 'object') throw failWith(400, 'Invalid data');
      var out = {};
      ent.fields.forEach(function (f) {
        var name = f.name, label = f.label || name, kind = f.type || 'text';
        var present = Object.prototype.hasOwnProperty.call(body, name);
        var value = body[name];
        var empty = value === undefined || value === null || (typeof value === 'string' && !value.trim());
        if (partial && !present) return;
        if (empty) {
          if (kind === 'boolean') out[name] = false;
          else if (f.required) throw failWith(400, label + ' is required');
          return;
        }
        if (kind === 'boolean') {
          out[name] = value === true || ['true', '1', 'yes', 'on'].indexOf(String(value).toLowerCase()) >= 0;
          return;
        }
        if (kind === 'number') {
          var num = Number(value);
          if (typeof value === 'boolean' || !isFinite(num)) throw failWith(400, label + ' must be a number');
          if (f.min !== undefined && num < f.min) throw failWith(400, label + ' must be at least ' + f.min);
          if (f.max !== undefined && num > f.max) throw failWith(400, label + ' must be at most ' + f.max);
          out[name] = num;
          return;
        }
        var text = String(value).trim();
        if (text.length > (kind === 'textarea' ? 4000 : 300)) throw failWith(400, label + ' is too long');
        if (kind === 'email' && !EMAIL_RE.test(text)) throw failWith(400, label + ' must be a valid email address');
        if (kind === 'tel' && !TEL_RE.test(text)) throw failWith(400, label + ' must be a valid phone number');
        if (kind === 'url' && !URL_RE.test(text)) throw failWith(400, label + ' must be a valid link');
        if (kind === 'date') {
          if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || isNaN(Date.parse(text))) throw failWith(400, label + ' must be a valid date');
          if (f.future_only && !seeding && text < today()) throw failWith(400, label + ' cannot be in the past');
        }
        if (kind === 'select' && (f.options || []).indexOf(text) < 0) throw failWith(400, 'Please choose a valid option for ' + label);
        out[name] = text;
      });
      return out;
    };
    var saveRows = function (ent, rows) {
      try { localStorage.setItem('site_data_' + ent.name, JSON.stringify(rows)); } catch (e) {}
    };
    var loadRows = function (ent) {
      var raw = null;
      try { raw = localStorage.getItem('site_data_' + ent.name); } catch (e) {}
      if (raw === null) {
        var rows = [];
        (ent.seed || []).forEach(function (row) {
          try {
            var d = cleanRecord(ent, row, false, true);
            d.id = rows.length + 1;
            d.owner = null;
            d.created = new Date().toISOString();
            rows.push(d);
          } catch (e) {}
        });
        saveRows(ent, rows);
        return rows;
      }
      try { return JSON.parse(raw) || []; } catch (e) { return []; }
    };
    var checkUnique = function (ent, rows, data, excludeId) {
      var singles = ent.fields.filter(function (f) { return f.unique; }).map(function (f) { return f.name; });
      var groups = ent.unique_together || [];
      var norm = function (v) { return String(v === undefined || v === null ? '' : v).trim().toLowerCase(); };
      rows.forEach(function (old) {
        if (excludeId !== undefined && old.id === excludeId) return;
        singles.forEach(function (n) {
          if (n in data && norm(old[n]) === norm(data[n])) throw failWith(409, 'That ' + n.replace(/_/g, ' ') + ' is already taken');
        });
        groups.forEach(function (g) {
          if (g.every(function (n) { return n in data; }) && g.every(function (n) { return norm(old[n]) === norm(data[n]); })) {
            throw failWith(409, 'That ' + g.join(' and ').replace(/_/g, ' ') + ' combination is already taken');
          }
        });
      });
    };
    var asPromise = function (fn) {
      return new Promise(function (resolve, reject) { try { resolve(fn()); } catch (e) { reject(e); } });
    };
    api.spec = function () { return Promise.resolve(SITE); };
    api.list = function (name, params) {
      return asPromise(function () {
        params = params || {};
        var ent = entityNamed(name);
        var items = loadRows(ent).slice().reverse();
        if (params.q) {
          var needle = String(params.q).toLowerCase();
          items = items.filter(function (i) {
            return Object.keys(i).some(function (k) { return k !== 'id' && k !== 'owner' && k !== 'created' && String(i[k]).toLowerCase().indexOf(needle) >= 0; });
          });
        }
        Object.keys(params).forEach(function (k) {
          if (k === 'q' || k === 'sort' || k === 'limit' || params[k] === '' || params[k] === undefined) return;
          items = items.filter(function (i) { return String(i[k] === undefined ? '' : i[k]).toLowerCase() === String(params[k]).toLowerCase(); });
        });
        if (params.sort) {
          var key = String(params.sort).replace(/^-/, ''), rev = String(params.sort).charAt(0) === '-';
          items.sort(function (a, b) {
            var x = a[key], y = b[key];
            var r = (typeof x === 'number' && typeof y === 'number') ? x - y : String(x === undefined ? '' : x).toLowerCase().localeCompare(String(y === undefined ? '' : y).toLowerCase());
            return rev ? -r : r;
          });
        }
        return items.slice(0, Math.max(1, Math.min(Number(params.limit) || 200, 500)));
      });
    };
    api.getOne = function (name, id) {
      return asPromise(function () {
        var rec = loadRows(entityNamed(name)).find(function (r) { return String(r.id) === String(id); });
        if (!rec) throw failWith(404, 'Not found');
        return rec;
      });
    };
    api.create = function (name, body) {
      return asPromise(function () {
        var ent = entityNamed(name), rows = loadRows(ent), data = cleanRecord(ent, body, false, false);
        checkUnique(ent, rows, data);
        data.id = rows.reduce(function (m, r) { return Math.max(m, r.id); }, 0) + 1;
        data.owner = null;
        data.created = new Date().toISOString();
        rows.push(data);
        saveRows(ent, rows);
        return data;
      });
    };
    api.update = function (name, id, body) {
      return asPromise(function () {
        var ent = entityNamed(name), rows = loadRows(ent);
        var rec = rows.find(function (r) { return String(r.id) === String(id); });
        if (!rec) throw failWith(404, 'Not found');
        var merged = Object.assign({}, rec, cleanRecord(ent, body, true, false));
        checkUnique(ent, rows, merged, rec.id);
        Object.assign(rec, merged);
        saveRows(ent, rows);
        return rec;
      });
    };
    api.remove = function (name, id) {
      return asPromise(function () {
        var ent = entityNamed(name), rows = loadRows(ent);
        var left = rows.filter(function (r) { return String(r.id) !== String(id); });
        if (left.length === rows.length) throw failWith(404, 'Not found');
        saveRows(ent, left);
        return { message: 'Deleted' };
      });
    };
    auth.me = function () { return Promise.resolve(null); };
    auth.login = auth.register = function () { return Promise.reject(new Error('Accounts are not available on this site')); };
  }


  // ------------------------------------------------ widget: <form data-entity-form="name">
  function initEntityForm(form, spec) {
    var entity = spec.entities.find(function (e) { return e.name === form.dataset.entityForm; });
    if (!entity) { form.appendChild(el('p', 'message err', 'Unknown form: ' + form.dataset.entityForm)); return; }
    form.classList.add('form-card');
    form.noValidate = false;
    if (form.dataset.title) form.appendChild(el('h3', '', form.dataset.title));
    entityFields(form, entity);
    var btn = el('button', 'btn btn-primary', form.dataset.submit || 'Send');
    btn.type = 'submit';
    var msg = el('div', 'message');
    msg.setAttribute('role', 'status');
    form.appendChild(btn);
    form.appendChild(msg);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      btn.disabled = true;
      api.create(entity.name, readForm(form, entity)).then(function (rec) {
        msg.className = 'message ok';
        msg.textContent = form.dataset.success || 'Thank you! Your submission was received.';
        form.reset();
        form.dispatchEvent(new CustomEvent('entity:created', { detail: rec, bubbles: true }));
      }).catch(function (err) {
        msg.className = 'message err';
        msg.textContent = err.status === 401 ? 'Please log in first (see the Login page).' : err.message;
      }).then(function () { btn.disabled = false; });
    });
  }

  // ------------------------------------------------ widget: <div data-entity-list="name">
  function initEntityList(box, spec) {
    var entity = spec.entities.find(function (e) { return e.name === box.dataset.entityList; });
    if (!entity) { box.appendChild(el('p', 'message err', 'Unknown list: ' + box.dataset.entityList)); return; }
    box.classList.add('entity-list');
    var params = { limit: box.dataset.limit || 50, sort: box.dataset.sort || '' };
    if (box.dataset.filter) {
      var parts = box.dataset.filter.split('=');
      if (parts.length === 2) params[parts[0].trim()] = parts[1].trim();
    }
    var titleField = box.dataset.titleField || (entity.fields.find(function (f) {
      return f.type === 'text' || f.type === 'select';
    }) || entity.fields[0]).name;
    var priceField = (entity.fields.find(function (f) {
      return f.type === 'number' && /price|cost|amount|fee|rate/i.test(f.name);
    }) || {}).name;
    api.list(entity.name, params).then(function (items) {
      if (!items.length) { box.appendChild(el('div', 'empty', 'Nothing here yet.')); return; }
      items.forEach(function (item) {
        var card = el('div', 'card entity-item');
        var imgField = entity.fields.find(function (f) { return f.type === 'url' && /image|photo|picture|img/i.test(f.name); });
        if (imgField && item[imgField.name]) {
          var img = el('img', 'entity-img');
          img.src = item[imgField.name];
          img.alt = String(item[titleField] || '');
          img.loading = 'lazy';
          card.appendChild(img);
        }
        card.appendChild(el('h3', '', item[titleField]));
        entity.fields.forEach(function (f) {
          var v = item[f.name];
          if (f.name === titleField || v === undefined || v === null || v === '') return;
          if (imgField && f.name === imgField.name) return;
          if (f.type === 'number' && /price|cost|amount|fee|rate/i.test(f.name)) {
            card.appendChild(el('div', 'price', (spec.currency || '$') + v));
          } else if (f.type === 'textarea') {
            card.appendChild(el('p', '', v));
          } else if (f.type === 'boolean') {
            if (v) card.appendChild(el('span', 'badge', f.label || f.name));
          } else {
            card.appendChild(el('div', 'meta', (f.label || f.name) + ': ' + v));
          }
        });
        if (box.hasAttribute('data-cart') && priceField) {
          var add = el('button', 'btn btn-primary btn-small', 'Add to cart');
          add.type = 'button';
          add.addEventListener('click', function () {
            cart.add({ id: item.id, entity: entity.name, name: item[titleField], price: item[priceField] }, 1);
            ui.toast('Added to cart: ' + item[titleField], true);
          });
          card.appendChild(add);
        }
        box.appendChild(card);
      });
    }).catch(function (err) {
      box.appendChild(el('div', 'message err', err.status === 401 ? 'Please log in to see this.' : err.message));
    });
  }

  function initNav() {
    auth.me().then(function (u) {
      var a = document.getElementById('auth-link');
      if (a) a.textContent = u ? 'Account' : 'Login';
      var ad = document.getElementById('admin-link');
      if (ad && u && u.role === 'admin') ad.hidden = false;
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initNav();
    updateBadge();
    var forms = document.querySelectorAll('form[data-entity-form]');
    var lists = document.querySelectorAll('[data-entity-list]');
    if (!forms.length && !lists.length) return;
    api.spec().then(function (spec) {
      forms.forEach(function (f) { initEntityForm(f, spec); });
      lists.forEach(function (b) { initEntityList(b, spec); });
    });
  });
})();
