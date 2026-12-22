/* Reakce na zprávy jako ve WhatsAppu (server: hub/reakce.py).
 *
 * Tři cesty ke stejné liště emoji:
 *   - pravé tlačítko na zprávě (nahoře v nabídce s kopírováním a barvami, cteni.js);
 *   - najetí myší: vedle zprávy se ukáže smajlík a po najetí na něj lišta vyběhne;
 *   - dotyk: smajlík u odpovědi, nebo podržení prstu na zprávě.
 * Vybraná reakce visí na spodním okraji zprávy. Stejná podruhé ji zruší.
 *
 * `HubReakce.chat({posli, ja, jmeno})` drží reakce jednoho chatu. Čtení mu předá,
 * co přišlo ze serveru (`prijmi`), a každou vykreslenou zprávu (`pripoj`). */
(function (global) {
  'use strict';

  const RYCHLE = ['👍', '👎', '❤️', '😂', '😮', '😢', '🙏'];
  const DALSI = ['🔥', '🎉', '👏', '💯', '✅', '❌', '👀', '🤔', '😍', '🥰', '😎', '🤩', '😅', '🤣', '😭', '😡',
                 '🙄', '😴', '🤯', '🤝', '👌', '💪', '🚀', '⭐', '💡', '🐛', '⏳', '🎯', '☕', '🍕', '🥳', '🤦'];
  const NAZVY = {'👍': 'Dobrá odpověď', '👎': 'Špatná odpověď'};
  const stejne = (a, b) => String(a || '').replace(/\ufe0f/g, '') === String(b || '').replace(/\ufe0f/g, '');

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function smajlik(cls, titul) {
    const b = el('button', cls);
    b.type = 'button';
    b.title = titul;
    b.setAttribute('aria-label', titul);
    b.innerHTML = '<svg class="ico"><use href="#i-smile"/></svg>';
    return b;
  }

  /* ── lišta emoji ─────────────────────────────────────────────────────── */
  /* Řada tlačítek; `vyber(emoji)` dostane '' při zrušení. „+“ přidá další emoji. */
  function rada(moje, vyber) {
    const box = el('div', 'rk-rada');
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', 'Reakce na zprávu');
    const tlacitko = (e, i) => {
      const on = stejne(e, moje);
      const b = el('button', 'rk-emoji' + (on ? ' on' : ''), e);
      b.type = 'button';
      b.style.setProperty('--i', i);
      b.title = on ? 'Zrušit reakci' : NAZVY[e] || 'Reagovat ' + e;
      b.setAttribute('aria-label', b.title);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.onclick = (ev) => { ev.stopPropagation(); vyber(on ? '' : e); };
      return b;
    };
    const rychle = RYCHLE.slice();
    if (moje && !rychle.some((e) => stejne(e, moje))) rychle.push(moje);
    rychle.forEach((e, i) => box.appendChild(tlacitko(e, i)));
    const vic = el('button', 'rk-emoji rk-vic', '+');
    vic.type = 'button';
    vic.title = 'Další emoji';
    vic.setAttribute('aria-label', 'Další emoji');
    vic.style.setProperty('--i', rychle.length);
    vic.onclick = (ev) => {
      ev.stopPropagation();
      vic.remove();
      DALSI.filter((e) => !stejne(e, moje)).forEach((e) => box.appendChild(tlacitko(e, 0)));
      box.classList.add('cela');
      box.dispatchEvent(new CustomEvent('rk-zmena', {bubbles: true}));
    };
    box.appendChild(vic);
    return box;
  }

  /* Plovoucí lišta — v celém okně nejvýš jedna. */
  let otevrena = null;
  function zavri() {
    if (!otevrena) return;
    const o = otevrena;
    otevrena = null;
    clearTimeout(o.pryc);
    o.box.remove();
    o.uklid();
  }
  function umisti(box, kotva) {
    const w = box.offsetWidth, h = box.offsetHeight;
    const left = kotva.x !== undefined ? kotva.x - w / 2 : kotva.vpravo ? kotva.r.right - w : kotva.r.left;
    const nad = (kotva.r ? kotva.r.top : kotva.y) - h - 8;
    box.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, left)) + 'px';
    box.style.top = Math.max(8, nad >= 8 ? nad : Math.min(window.innerHeight - h - 8,
      (kotva.r ? kotva.r.bottom : kotva.y) + 8)) + 'px';
  }
  function otevri(kotva, chat, rid, {mysi = false} = {}) {
    zavri();
    const box = el('div', 'rk-lista');
    box.appendChild(rada(chat.moje(rid), (e) => { zavri(); chat.nastav(rid, e); }));
    document.body.appendChild(box);
    umisti(box, kotva);
    box.addEventListener('rk-zmena', () => umisti(box, kotva));
    const mimo = (ev) => { if (!box.contains(ev.target) && !ev.target.closest('.rk-najeti')) zavri(); };
    const esc = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); zavri(); } };
    const rolovani = (ev) => { if (!box.contains(ev.target)) zavri(); };
    const t = setTimeout(() => document.addEventListener('pointerdown', mimo, true), 0);
    document.addEventListener('keydown', esc, true);
    document.addEventListener('scroll', rolovani, true);
    otevrena = {box, pryc: null, uklid() {
      clearTimeout(t);
      document.removeEventListener('pointerdown', mimo, true);
      document.removeEventListener('keydown', esc, true);
      document.removeEventListener('scroll', rolovani, true);
    }};
    if (mysi) {
      box.onmouseenter = () => { clearTimeout(otevrena && otevrena.pryc); drz(); };
      box.onmouseleave = () => { zavriZaChvili(); pust(); };
    }
  }
  function zavriZaChvili() {
    if (!otevrena) return;
    clearTimeout(otevrena.pryc);
    otevrena.pryc = setTimeout(zavri, 350);
  }

  /* ── smajlík vedle zprávy pod myší ───────────────────────────────────── */
  let knoflik = null, cil = null, schovat = null;
  const drz = () => clearTimeout(schovat);
  const pust = () => { clearTimeout(schovat); schovat = setTimeout(schovej, 300); };
  function schovej() { if (knoflik) knoflik.hidden = true; cil = null; }
  function ukazKnoflik(zprava, info) {
    if (!knoflik) {
      knoflik = smajlik('rk-najeti', 'Reagovat');
      let casovac = null;
      const ven = () => { if (cil) otevri({r: knoflik.getBoundingClientRect(), vpravo: cil.info.vpravo}, cil.info.chat, cil.info.rid, {mysi: true}); };
      knoflik.onmouseenter = () => { drz(); clearTimeout(otevrena && otevrena.pryc); casovac = setTimeout(() => { if (!otevrena) ven(); }, 110); };
      knoflik.onmouseleave = () => { clearTimeout(casovac); zavriZaChvili(); pust(); };
      knoflik.onclick = (ev) => { ev.stopPropagation(); clearTimeout(casovac); if (!otevrena) ven(); };
      document.body.appendChild(knoflik);
      document.addEventListener('scroll', () => { if (!knoflik.hidden) schovej(); }, true);
    }
    // Odpověď má smajlík v řádku pod textem (cteni.js), vedle ní nic nevyskakuje.
    if (zprava.querySelector(':scope > .cteni-odp-akce')) { pust(); return; }
    drz();
    if (cil && cil.zprava === zprava && !knoflik.hidden) return;
    if (otevrena) return;                          // lišta patří zprávě, ze které vyběhla
    cil = {zprava, info};
    const sc = zprava.closest('.cteni-scroll');
    const r = zprava.getBoundingClientRect();
    const s = sc ? sc.getBoundingClientRect() : {top: 0, bottom: innerHeight, left: 0, right: innerWidth};
    const v = 30;
    knoflik.hidden = false;
    knoflik.classList.toggle('v-okne', !!zprava.closest('.onb'));   // sdílený chat je v okně nad appkou
    // Vedle zprávy (moje jsou vpravo → smajlík vlevo od nich); když vedle není místo, dovnitř rohu.
    let x = info.vpravo ? r.left - v - 4 : r.right + 4, uvnitr = false;
    if (x < s.left + 2 || x + v > s.right - 14) { x = info.vpravo ? r.left + 4 : r.right - v - 4; uvnitr = true; }
    // Dlouhá odpověď: u části, která je vidět. Uvnitř rohu se vyhne tlačítku přehrání.
    const shora = Math.max(r.top, s.top + 6) + (uvnitr && !info.vpravo ? 34 : 2);
    knoflik.style.left = Math.round(x) + 'px';
    knoflik.style.top = Math.round(Math.min(shora, Math.max(r.top, Math.min(r.bottom, s.bottom) - v))) + 'px';
  }
  document.addEventListener('mouseover', (ev) => {
    if (!global.matchMedia('(hover: hover)').matches) return;
    const z = ev.target.closest && ev.target.closest('.rk-zprava');
    if (z && z._rk) ukazKnoflik(z, z._rk);
    else if (cil && !(knoflik && knoflik.contains(ev.target))) pust();
  });

  /* ── reakce jednoho chatu ────────────────────────────────────────────── */
  /* posli(rid, emoji) → odpověď serveru; ja() = můj klíč; jmeno(klíč) = jméno majitele. */
  function chat({posli, ja = () => '', majitel = () => '', notice = null}) {
    const stav = new Map();          // rid → {klíč: [emoji, jméno]}
    const uzly = new Map();          // rid → [{uzel, odznak, posluchac}]
    let n = 0, pocka = 0;
    const kdo = (k, v) => (k === ja() ? 'Ty' : v[1] || (k === '' ? majitel() : '') || 'Kolega');

    function kresli(rid) {
      const lide = stav.get(rid) || {};
      const klice = Object.keys(lide);
      for (const z of uzly.get(rid) || []) {
        if (z.zmena) z.zmena(api.moje(rid));
        if (!klice.length) { if (z.odznak) { z.odznak.remove(); z.odznak = null; z.uzel.classList.remove('ma-reakci'); } continue; }
        const nova = !z.odznak;
        if (nova) {
          z.odznak = el('button', 'rk-odznak');
          z.odznak.type = 'button';
          z.odznak.onclick = (ev) => {
            ev.stopPropagation();
            if (otevrena) return zavri();
            otevri({r: z.odznak.getBoundingClientRect(), vpravo: z.vpravo}, api, rid);
          };
          z.umisti(z.odznak);
          z.uzel.classList.add('ma-reakci');
        }
        const ruzne = [];
        for (const k of klice) if (!ruzne.some((e) => stejne(e, lide[k][0]))) ruzne.push(lide[k][0]);
        z.odznak.textContent = '';
        z.odznak.appendChild(el('span', 'rk-odznak-e', ruzne.slice(0, 4).join('')));
        if (klice.length > 1) z.odznak.appendChild(el('span', 'rk-odznak-n', String(klice.length)));
        z.odznak.classList.toggle('moje', !!lide[ja()]);
        z.odznak.title = klice.map((k) => kdo(k, lide[k]) + ' ' + lide[k][0]).join('\n');
        z.odznak.setAttribute('aria-label', 'Reakce: ' + klice.map((k) => kdo(k, lide[k]) + ' ' + lide[k][0]).join(', '));
      }
    }

    const api = {
      get n() { return n; },
      moje: (rid) => ((stav.get(rid) || {})[ja()] || [''])[0],
      /* Ze serveru: {n, m: {rid: {klíč: [emoji, jméno]}}}. */
      prijmi(d) {
        if (!d || !d.m) return;
        if (pocka) return;                         // vlastní změna je na cestě, přijde s odpovědí
        n = Math.max(n, d.n || 0);
        for (const rid of Object.keys(d.m)) { stav.set(rid, d.m[rid]); kresli(rid); }
      },
      async nastav(rid, emoji) {
        const pred = stav.get(rid) || {};
        const po = Object.assign({}, pred);
        if (emoji) po[ja()] = [emoji, '']; else delete po[ja()];
        stav.set(rid, po);
        kresli(rid);
        pocka++;
        let odp = null;
        try { odp = await posli(rid, emoji); if (odp && odp.error) throw new Error(odp.error); }
        catch (err) {
          stav.set(rid, pred);
          kresli(rid);
          odp = null;
          if (notice) notice('Reakce se neuložila: ' + ((err && err.message) || err));
        }
        pocka--;
        if (odp) api.prijmi(odp);
      },
      /* Zpráva v chatu: `uzel` = .cteni-say nebo .cteni-me, `b` = blok ze serveru. */
      pripoj(uzel, b, {zmena = null} = {}) {
        const rid = b.rid;
        if (!rid) return;
        const vpravo = uzel.classList.contains('cteni-me');
        const bublina = vpravo ? uzel.querySelector('.cteni-bubble') || uzel : uzel;
        const z = {uzel, vpravo, odznak: null, zmena,
                   umisti: (o) => (vpravo ? bublina.after(o) : uzel.appendChild(o))};
        bublina.classList.add('rk-zprava');
        bublina._rk = uzel._rk = {chat: api, rid, vpravo};
        if (!uzly.has(rid)) uzly.set(rid, []);
        uzly.get(rid).push(z);
        if (!vpravo && !uzel.querySelector(':scope > .cteni-odp-akce')) {
          const maly = smajlik('rk-dotyk', 'Reagovat');
          maly.onclick = (ev) => { ev.stopPropagation(); otevri({r: maly.getBoundingClientRect(), vpravo: true}, api, rid); };
          uzel.appendChild(maly);
        }
        if (!b.text) {
          uzel.addEventListener('contextmenu', (ev) => {
            if (ev.target.closest('a, .cteni-img')) return;
            ev.preventDefault();
            otevri({x: ev.clientX, y: ev.clientY}, api, rid);
          });
        }
        podrzeni(bublina, api, rid);
        if (stav.has(rid) || zmena) kresli(rid);
      },
      vyber: (rid, kotva) => otevri({r: kotva.getBoundingClientRect(), vpravo: false}, api, rid),
      rada: (rid, hotovo) => rada(api.moje(rid), (e) => { hotovo(); api.nastav(rid, e); }),
    };
    return api;
  }

  /* Podržení prstu (iPhone událost contextmenu neposílá). Označování textu zůstává. */
  function podrzeni(uzel, api, rid) {
    let t = null, x = 0, y = 0;
    const konec = () => { clearTimeout(t); t = null; };
    uzel.addEventListener('touchstart', (ev) => {
      konec();
      if (ev.touches.length !== 1 || ev.target.closest('a, button, input, textarea, iframe, pre, .cteni-img')) return;
      x = ev.touches[0].clientX; y = ev.touches[0].clientY;
      t = setTimeout(() => {
        t = null;
        if (document.querySelector('.dul-paleta')) return;       // Android: nabídka už je otevřená
        if (navigator.vibrate) { try { navigator.vibrate(12); } catch (_) { /* nic */ } }
        otevri({x, y: y - 12}, api, rid);
      }, 480);
    }, {passive: true});
    uzel.addEventListener('touchmove', (ev) => {
      if (t && (Math.abs(ev.touches[0].clientX - x) > 9 || Math.abs(ev.touches[0].clientY - y) > 9)) konec();
    }, {passive: true});
    uzel.addEventListener('touchend', konec, {passive: true});
    uzel.addEventListener('touchcancel', konec, {passive: true});
  }

  global.HubReakce = {chat, zavri};
})(typeof window !== 'undefined' ? window : globalThis);
