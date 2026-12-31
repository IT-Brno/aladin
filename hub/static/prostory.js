/* The strip of places on the left of the chat panel, like the spaces bar in Beeper:
   All · this computer · my space · company spaces · colleagues' spaces · add a server.
   One click switches the chat list and the place of new chats. The person can drag the
   circles into their own order (this device only). The places themselves, and how to
   switch to them, come from hub.js. */
(function (global) {
  'use strict';
  const ORDER = 'hub.prostory-poradi';
  const BARVY = ['#d97757', '#7c3aed', '#1d4ed8', '#0f766e', '#be185d', '#b45309', '#4d7c0f', '#0369a1'];
  let box = null, list = [], sig = '', drag = null, skipClick = false;

  const load = () => { try { const v = JSON.parse(localStorage.getItem(ORDER) || '[]'); return Array.isArray(v) ? v : []; } catch (_) { return []; } };
  const save = (keys) => { try { localStorage.setItem(ORDER, JSON.stringify(keys)); } catch (_) { /* private window */ } };

  /* Saved order first, places that appeared since then behind it in their natural order. */
  function sorted(places) {
    const order = load();
    const at = (p, i) => { const k = order.indexOf(p.key); return k < 0 ? order.length + i : k; };
    return places.map((p, i) => [p, at(p, i)]).sort((a, b) => a[1] - b[1]).map((x) => x[0]);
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
    b.title = p.name + (p.sub ? '\n' + p.sub : '') + (p.ceka ? '\nČeká na tebe: ' + p.ceka : p.dot ? '\nPracuje' : '');
    b.setAttribute('aria-label', p.name + (p.ceka ? ', čeká na tebe: ' + p.ceka : ''));
    b.setAttribute('aria-pressed', p.on ? 'true' : 'false');
    if (p.kind === 'vse') b.textContent = 'Vše';
    else if (p.ico) b.innerHTML = svg(p.ico);
    else b.textContent = initials(p.name);
    if (p.kind !== 'vse' && p.kind !== 'add') b.style.background = p.color || color(p.key);
    if (p.ceka) b.appendChild(Object.assign(document.createElement('i'), {className: 'pr-n', textContent: String(p.ceka)}));
    else if (p.dot) b.appendChild(Object.assign(document.createElement('i'), {className: 'pr-dot'}));
    b.onclick = (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      if (skipClick) { skipClick = false; return; }
      (list.find((x) => x.key === p.key) || p).run();     // the newest closure, the circle may be older
    };
    if (p.kind !== 'add') {
      b.addEventListener('pointerdown', (ev) => start(ev, b));
      b.oncontextmenu = (ev) => { ev.preventDefault(); ev.stopPropagation(); menu(ev, p); };
    }
    return b;
  }

  function move(key, by) {
    const keys = sorted(list.filter((p) => p.kind !== 'add')).map((p) => p.key);
    const i = keys.indexOf(key), j = i + by;
    if (i < 0 || j < 0 || j >= keys.length) return;
    [keys[i], keys[j]] = [keys[j], keys[i]];
    save(keys);
    redraw();
  }
  function menu(ev, p) {
    if (!global.showMenu) return;
    global.showMenu(ev.clientX, ev.clientY, [
      {heading: p.name},
      {icon: 'i-up', label: 'Posunout nahoru', run: () => move(p.key, -1)},
      {icon: 'i-download', label: 'Posunout dolů', run: () => move(p.key, 1)},
      {icon: 'i-refresh', label: 'Výchozí pořadí', run: () => { save([]); redraw(); }},
    ]);
  }

  /* Dragging with the mouse starts after a few pixels, with a finger after holding the circle,
     so that a swipe over the strip still scrolls. */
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
      const rest = [...box.querySelectorAll('.pr-it:not(.add)')].filter((n) => n !== b);
      const next = rest.find((n) => { const r = n.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
      const before = next || box.querySelector('.pr-it.add');
      if (b.nextElementSibling !== before) box.insertBefore(b, before);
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
      if (ok) save([...box.querySelectorAll('.pr-it:not(.add)')].map((n) => n.dataset.key));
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

  /* `places`: [{key, name, sub, kind, ico, color, on, dot, ceka, run}] */
  function set(places) {
    list = places;
    if (drag) return;
    const show = places.filter((p) => p.kind !== 'vse' && p.kind !== 'add').length > 1;
    document.documentElement.classList.toggle('ma-prostory', show);
    if (!show) { if (box) box.textContent = ''; sig = ''; return; }
    if (!mount()) return;
    const all = [...sorted(places.filter((p) => p.kind !== 'add')), ...places.filter((p) => p.kind === 'add')];
    const next = JSON.stringify(all.map((p) => [p.key, p.name, p.sub, p.on, p.dot, p.ceka, p.ico]));
    if (next === sig && box.childElementCount) return;
    sig = next;
    box.replaceChildren(...all.map(circle));
  }

  global.HubProstory = {set};
})(window);
