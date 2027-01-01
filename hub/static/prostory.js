/* The strip of places on the left of the chat panel, like the server bar in Discord:
   All · this computer · a folder for every server (my space, company spaces, colleagues'
   spaces inside) · add a server.
   One click switches the chat list and the place of new chats. The person can drag the
   circles into their own order and give places and folders their own name, colour, icon
   or picture, like in Discord (all of it on this device only). The places themselves, and how to
   switch to them, come from hub.js. */
(function (global) {
  'use strict';
  const ORDER = 'hub.prostory-poradi';
  const OPEN = 'hub.prostory-slozky';
  const LOOK = 'hub.prostory-vzhled';
  const ICONS = ['i-user', 'i-users', 'i-firma', 'i-folder', 'i-hub', 'i-laptop', 'i-star', 'i-bolt', 'i-bulb', 'i-globe',
                 'i-book', 'i-chart', 'i-mail', 'i-bell', 'i-phone', 'i-disk', 'i-terminal', 'i-agent', 'i-smile'];
  const BARVY = ['#d97757', '#7c3aed', '#1d4ed8', '#0f766e', '#be185d', '#b45309', '#4d7c0f', '#0369a1'];
  let box = null, list = [], sig = '', drag = null, skipClick = false;

  const load = () => { try { const v = JSON.parse(localStorage.getItem(ORDER) || '[]'); return Array.isArray(v) ? v : []; } catch (_) { return []; } };
  const save = (keys) => { try { localStorage.setItem(ORDER, JSON.stringify(keys)); } catch (_) { /* private window */ } };

  const opened = () => { try { return JSON.parse(localStorage.getItem(OPEN) || '{}') || {}; } catch (_) { return {}; } };

  const looks = () => { try { return JSON.parse(localStorage.getItem(LOOK) || '{}') || {}; } catch (_) { return {}; } };
  /* What the person chose for a place or a folder: {name, color, ico, img}. `ico` may be 'text' (initials). */
  function setLook(key, look) {
    const all = looks();
    if (look && Object.values(look).some(Boolean)) all[key] = look;
    else delete all[key];
    try { localStorage.setItem(LOOK, JSON.stringify(all)); } catch (_) { toast_('Vzhled se nepodařilo uložit.'); return; }
    redraw();
  }
  const toast_ = (text) => { if (global.toast) global.toast(text); };
  /* The place or folder with the person's choices over it. */
  function dressed(key, p) {
    const own = looks()[key] || {};
    return {name: own.name || p.name, color: own.color || p.color || '', img: own.img || '',
            ico: own.img ? '' : own.ico === 'text' ? '' : own.ico || (own.name && p.kind !== 'vse' && !p.ico ? '' : p.ico || '')};
  }
  /* Picture, icon or initials inside a circle. */
  function face(b, look) {
    if (look.img) b.appendChild(Object.assign(document.createElement('img'), {src: look.img, alt: '', draggable: false}));
    else if (look.ico) b.innerHTML = svg(look.ico);
    else b.textContent = initials(look.name);
  }

  /* The strip as a tree: single places and folders ({folder, items}). Saved order first,
     whatever appeared since then behind it in its natural order. */
  function tree() {
    const order = load();
    const top = [], folders = {};
    list.filter((p) => p.kind !== 'add').forEach((p) => {
      if (!p.folder) return top.push({key: p.key, place: p});
      let f = folders[p.folder.key];
      if (!f) top.push(f = folders[p.folder.key] = {key: p.folder.key, folder: p.folder, items: []});
      f.items.push({key: p.key, place: p});
    });
    const sort = (nodes) => {
      const at = (n, i) => {
        const own = order.indexOf(n.key);
        const ks = own >= 0 ? [own] : (n.items || []).map((x) => order.indexOf(x.key)).filter((k) => k >= 0);
        return ks.length ? Math.min(...ks) : order.length + i;
      };
      return nodes.map((n, i) => [n, at(n, i)]).sort((a, b) => a[1] - b[1]).map((x) => x[0]);
    };
    for (const f of Object.values(folders)) f.items = sort(f.items);
    return sort(top);
  }
  const flat = (nodes) => nodes.flatMap((n) => [n.key, ...(n.items ? flat(n.items) : [])]);
  /* A folder is open when the person opened it; one never touched opens by itself
     when the selected place is inside. */
  function isOpen(f) {
    const v = opened()[f.key];
    return v === undefined ? f.items.some((x) => x.place.on) : !!v;
  }
  function toggle(key, open) {
    const v = opened();
    v[key] = open;
    try { localStorage.setItem(OPEN, JSON.stringify(v)); } catch (_) { /* private window */ }
    redraw();
  }
  function initials(name) {
    const words = String(name || '?').replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean);
    if (words.length > 1) return (words[0][0] + words[1][0]).toUpperCase();
    return String(words[0] || '?').slice(0, 2);
  }
  /* The same place has the same colour whatever the order is. */
  function color(key) {
    let h = 0;
    for (const c of key) h = (h * 31 + c.charCodeAt(0)) | 0;
    return BARVY[Math.abs(h) % BARVY.length];
  }
  function svg(id) { return '<svg class="ico"><use href="#' + id + '"/></svg>'; }

  function circle(p) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'pr-it' + (p.on ? ' on' : '') + (p.kind === 'kolega' ? ' kolega' : '') + (p.kind === 'vse' ? ' vse' : '') + (p.kind === 'add' ? ' add' : '');
    b.dataset.key = p.key;
    const look = dressed(p.key, p);
    const what = look.name !== p.name && p.popis ? p.popis : p.sub;
    b.title = look.name + (what ? '\n' + what : '') + (p.ceka ? '\nČeká na tebe: ' + p.ceka : p.dot ? '\nPracuje' : '');
    b.setAttribute('aria-label', look.name + (p.ceka ? ', čeká na tebe: ' + p.ceka : ''));
    b.setAttribute('aria-pressed', p.on ? 'true' : 'false');
    if (p.kind === 'vse') b.textContent = 'Vše';
    else if (p.kind === 'add') b.innerHTML = svg(p.ico);
    else {
      face(b, look);
      b.style.background = look.color || color(p.key);
    }
    badge(b, p);
    b.onclick = (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (skipClick) { skipClick = false; return; }
      (list.find((x) => x.key === p.key) || p).run();     // the newest closure, the circle may be older
    };
    if (p.kind !== 'add') {
      b.addEventListener('pointerdown', (ev) => start(ev, b));
      b.oncontextmenu = (ev) => { ev.preventDefault(); ev.stopPropagation(); menu(ev, p.key, look.name, p.kind !== 'vse' ? p : null); };
    }
    return b;
  }
  function badge(b, p) {
    if (p.ceka) b.appendChild(Object.assign(document.createElement('i'), {className: 'pr-n', textContent: String(p.ceka)}));
    else if (p.dot) b.appendChild(Object.assign(document.createElement('i'), {className: 'pr-dot'}));
  }

  /* A server: closed it shows the colours of its places, open it holds them on one background. */
  function folder(f) {
    const open = isOpen(f);
    const inside = f.items.map((x) => x.place);
    const box = document.createElement('div');
    box.className = 'pr-folder' + (open ? ' open' : '');
    box.dataset.key = f.key;
    const head = document.createElement('button');
    head.type = 'button';
    head.className = 'pr-it pr-head' + (!open && inside.some((p) => p.on) ? ' on' : '');
    const look = dressed(f.key, f.folder);
    const own = look.img || look.ico;
    head.title = look.name + (look.name !== f.folder.name ? '\nServer: ' + f.folder.name : '') + '\n' + (open ? 'Sbalit' : inside.map((p) => dressed(p.key, p).name).join(', '));
    head.setAttribute('aria-label', 'Server ' + look.name);
    if (look.color) box.style.setProperty('--pr-folder', look.color);
    head.setAttribute('aria-expanded', open ? 'true' : 'false');
    head.classList.toggle('own', !!own);
    if (own) face(head, look);
    else if (open) head.innerHTML = svg('i-folder');
    else {
      for (const p of inside.slice(0, 4)) {
        const mini = document.createElement('b');
        mini.style.background = dressed(p.key, p).color || color(p.key);
        head.appendChild(mini);
      }
    }
    if (!open) {
      badge(head, {ceka: inside.reduce((n, p) => n + (p.ceka || 0), 0), dot: inside.some((p) => p.dot)});
    }
    head.onclick = (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (skipClick) { skipClick = false; return; }
      toggle(f.key, !open);
    };
    head.addEventListener('pointerdown', (ev) => start(ev, box));
    head.oncontextmenu = (ev) => { ev.preventDefault(); ev.stopPropagation(); menu(ev, f.key, look.name, f.folder); };
    box.appendChild(head);
    if (open) box.append(...inside.map(circle));
    return box;
  }

  /* Places move among those at the same level: inside their server, or next to the folders. */
  function move(key, by) {
    const top = tree();
    const level = [top, ...top.filter((n) => n.items).map((n) => n.items)].find((l) => l.some((n) => n.key === key));
    const i = level ? level.findIndex((n) => n.key === key) : -1, j = i + by;
    if (i < 0 || j < 0 || j >= level.length) return;
    [level[i], level[j]] = [level[j], level[i]];
    save(flat(top));
    redraw();
  }
  function menu(ev, key, name, item) {
    if (!global.showMenu) return;
    global.showMenu(ev.clientX, ev.clientY, [
      {heading: name},
      ...(item ? [{icon: 'i-compose', label: 'Upravit vzhled', run: () => edit(key, item)}] : []),
      {icon: 'i-up', label: 'Posunout nahoru', run: () => move(key, -1)},
      {icon: 'i-download', label: 'Posunout dolů', run: () => move(key, 1)},
      {icon: 'i-refresh', label: 'Výchozí pořadí', run: () => { save([]); redraw(); }},
    ]);
  }
  /* Name, colour, icon or picture of one place or folder. */
  function edit(key, item) {
    const el = (tag, cls, text) => Object.assign(document.createElement(tag), {className: cls || '', textContent: text || ''});
    const look = {...(looks()[key] || {})};
    const wrap = el('div', 'hd-wrap');
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', 'Vzhled: ' + item.name);
    const card = el('div', 'hd-box pr-edit');
    const name = el('input', 'hd-pole');
    name.type = 'text';
    name.maxLength = 40;
    name.value = look.name || '';
    name.placeholder = item.name;
    const colors = el('div', 'pr-volby');
    const icons = el('div', 'pr-volby');
    const choice = (row, on, label, fill, pick) => {
      const b = el('button', 'pr-volba' + (on ? ' on' : ''));
      b.type = 'button';
      b.title = label;
      b.setAttribute('aria-label', label);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      fill(b);
      b.onclick = () => { pick(); paint(); };
      row.appendChild(b);
    };
    const paint = () => {
      colors.textContent = '';
      icons.textContent = '';
      choice(colors, !look.color, 'Výchozí barva', (b) => { b.textContent = 'A'; }, () => { delete look.color; });
      BARVY.forEach((c, i) => choice(colors, look.color === c, 'Barva ' + (i + 1), (b) => { b.style.background = c; }, () => { look.color = c; }));
      const custom = !!look.color && !BARVY.includes(look.color);
      const own = el('input', 'pr-volba pr-barva' + (custom ? ' on' : ''));
      own.type = 'color';
      own.title = 'Vlastní barva';
      own.setAttribute('aria-label', 'Vlastní barva');
      own.value = look.color || '#d97757';
      own.onchange = () => { look.color = own.value; paint(); };
      colors.appendChild(own);
      const icon = (v) => () => { delete look.img; if (v) look.ico = v; else delete look.ico; };
      choice(icons, !look.img && !look.ico, 'Výchozí ikonka', (b) => { b.textContent = 'A'; }, icon(''));
      choice(icons, look.ico === 'text', 'Písmena z názvu', (b) => { b.textContent = initials(name.value || item.name); }, icon('text'));
      ICONS.forEach((id) => choice(icons, look.ico === id, id.slice(2), (b) => { b.innerHTML = svg(id); }, icon(id)));
      if (look.img) choice(icons, true, 'Vlastní obrázek', (b) => b.appendChild(Object.assign(el('img'), {src: look.img, alt: ''})), () => {});
    };
    const file = el('input');
    file.type = 'file';
    file.accept = 'image/*';
    file.hidden = true;
    const upload = el('button', 'btn ghost', 'Vlastní obrázek…');
    upload.type = 'button';
    upload.onclick = () => file.click();
    file.onchange = async () => {
      if (!file.files[0]) return;
      try {
        const pic = await createImageBitmap(file.files[0]);
        const side = Math.min(pic.width, pic.height), canvas = Object.assign(document.createElement('canvas'), {width: 96, height: 96});
        canvas.getContext('2d').drawImage(pic, (pic.width - side) / 2, (pic.height - side) / 2, side, side, 0, 0, 96, 96);
        look.img = canvas.toDataURL('image/png');
        delete look.ico;
        paint();
      } catch (_) { toast_('Tenhle soubor nejde otevřít jako obrázek.'); }
    };
    const close = () => { document.removeEventListener('keydown', keys, true); wrap.remove(); };
    const ok = () => { setLook(key, {...look, name: name.value.trim()}); close(); };
    const keys = (ev) => {
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); close(); }
      else if (ev.key === 'Enter' && ev.target === name) { ev.preventDefault(); ev.stopPropagation(); ok(); }
    };
    const buttons = el('div', 'hd-btns');
    const reset = el('button', 'btn ghost pr-reset', 'Výchozí');
    const cancel = el('button', 'btn ghost', 'Zrušit');
    const save_ = el('button', 'btn primary', 'Uložit');
    reset.onclick = () => { setLook(key, null); close(); };
    cancel.onclick = close;
    save_.onclick = ok;
    buttons.append(reset, cancel, save_);
    card.append(el('div', 'hd-title', 'Upravit vzhled'), el('div', 'pr-popis', 'Název'), name,
                el('div', 'pr-popis pr-co', item.popis || (item.key && item.key.startsWith('srv:') ? 'Server: ' + item.name : item.name)),
                el('div', 'pr-popis', 'Barva'), colors, el('div', 'pr-popis', 'Ikonka'), icons, upload, file,
                el('div', 'pr-popis', 'Uloží se jen na tomhle zařízení.'), buttons);
    wrap.appendChild(card);
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap) close(); });
    document.addEventListener('keydown', keys, true);
    document.body.appendChild(wrap);
    paint();
    name.focus();
  }

  /* The order on the screen; places hidden in a closed folder keep theirs. */
  function saveShown() {
    const top = tree();
    const shown = (parent, nodes) => [...parent.children]
      .map((el) => nodes.find((n) => n.key === el.dataset.key)).filter(Boolean)
      .map((n) => {
        if (!n.items) return n;
        const el = [...parent.children].find((x) => x.dataset.key === n.key);
        return el.classList.contains('open') ? {...n, items: shown(el, n.items)} : n;
      });
    save(flat(shown(box, top)));
  }

  /* Dragging with the mouse starts after a few pixels, with a finger after holding the circle,
     so that a swipe over the strip still scrolls. A folder moves with everything in it. */
  function start(ev, b) {
    if (ev.button !== 0 || drag) return;
    skipClick = false;
    const d = {b, y: ev.clientY, moving: false, touch: ev.pointerType === 'touch', timer: 0};
    drag = d;
    const lift = () => { d.moving = true; b.classList.add('drag'); };
    const stop = (e) => { if (d.moving) e.preventDefault(); };
    if (d.touch) d.timer = setTimeout(lift, 350);
    const onMove = (e) => {
      if (!d.moving) {
        if (Math.abs(e.clientY - d.y) < 6) return;
        if (d.touch) return end(false);
        lift();
      }
      const parent = b.parentElement;
      const rest = [...parent.children].filter((n) => n !== b && !n.matches('.add, .pr-head'));
      const next = rest.find((n) => { const r = n.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
      const before = next || parent.querySelector(':scope > .pr-it.add');
      if (b.nextElementSibling !== before) parent.insertBefore(b, before);
    };
    const end = (ok) => {
      clearTimeout(d.timer);
      document.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', cancel);
      document.removeEventListener('touchmove', stop);
      drag = null;
      if (!d.moving) return;
      b.classList.remove('drag');
      skipClick = true;
      setTimeout(() => { skipClick = false; }, 300);
      if (ok) saveShown();
      redraw();
    };
    const up = () => end(true);
    const cancel = () => end(false);
    document.addEventListener('pointermove', onMove);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', cancel);
    document.addEventListener('touchmove', stop, {passive: false});
  }

  /* The strip stays put while the panel scrolls: a zero-height sticky anchor holds it. */
  function mount() {
    const side = document.querySelector('.sidebar');
    if (!side) return null;
    let anchor = side.querySelector(':scope > .pr-anchor');
    if (!anchor) {
      anchor = document.createElement('div');
      anchor.className = 'pr-anchor';
      box = document.createElement('nav');
      box.className = 'prostory';
      box.setAttribute('aria-label', 'Prostory');
      anchor.appendChild(box);
      side.prepend(anchor);
      const fit = () => side.style.setProperty('--pr-h', side.clientHeight + 'px');
      if (global.ResizeObserver) new ResizeObserver(fit).observe(side);
      fit();
    }
    return box;
  }
  function redraw() { sig = ''; set(list); }

  /* `places`: [{key, name, sub, kind, ico, color, on, dot, ceka, run, folder: {key, name}}].
     Returns whether the strip is shown. */
  function set(places) {
    list = places;
    const show = places.filter((p) => p.kind !== 'vse' && p.kind !== 'add').length > 1;
    if (drag) return show;
    document.documentElement.classList.toggle('ma-prostory', show);
    if (!show) { if (box) box.textContent = ''; sig = ''; return show; }
    if (!mount()) return show;
    const top = tree();
    const next = JSON.stringify([flat(top), opened(), looks(), places.map((p) => [p.key, p.name, p.sub, p.on, p.dot, p.ceka, p.ico])]);
    if (next === sig && box.childElementCount) return show;
    sig = next;
    box.replaceChildren(...top.map((n) => (n.items ? folder(n) : circle(n.place))),
                        ...places.filter((p) => p.kind === 'add').map(circle));
    return show;
  }

  global.HubProstory = {set};
})(window);
