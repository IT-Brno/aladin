/* Tabule — společná kreslicí plocha člověka a Clauda u jednoho chatu (hub/tabule.py).
 *
 * Vlevo plátno: člověk kreslí perem, obdélníky, elipsy, šipky, text, lístečky
 * a sekce; výběrem je přesouvá, gumou maže, Ctrl+Z vrací. Dole je pole na
 * zprávu s diktováním a hovorem. S novou kresbou se k ní přiloží PNG a server
 * složí přesný popis (co je kde, co vede kam), beze změny odejde jen text.
 * „Zeptat se na část“ pošle jen označený výřez.
 *
 * Písmena vždycky píšou: do otevřeného textu, do vybraného tvaru, jinak do
 * zprávy. Nástroje proto mají zkratky s Altem — holé písmeno dřív místo psaní
 * tiše přepnulo nástroj.
 *
 * Claude kreslí blokem ```tabule {"prvky":[…]} ve své odpovědi. Tabule ho
 * najde ve čtení přepisu a nakreslí postupně: Claudík (u agenta jeho postavička
 * v jeho barvě) jede s perem po čáře, obrys se odkrývá, text se dopisuje a nad
 * ním je popisek, co zrovna kreslí. Omezení pohybu = hotový obrázek hned.
 *
 * Vpravo „Rozhovor“: zprávy z chatu a mezi nimi nástroje jako karty (čte, píše, spouští,
 * hledá, prohlížeč), podagenti jako postavičky, které při práci poskakují
 * a po dokončení se zaradují, a kliky ve vestavěném prohlížeči jako snímek
 * karty se značkou místa, kam Claude klikl (br-akce → /api/tabule-snimek).
 */
(function (global) {
  'use strict';

  const NS = 'http://www.w3.org/2000/svg';
  const TOKEN = new URLSearchParams(location.search).get('t') || '';
  const BARVY = ['#1b1b1f', '#e0356b', '#2563eb', '#16a34a', '#ea580c', '#7c3aed'];
  const LISTKY = ['#fde68a', '#bbf7d0', '#bfdbfe', '#fbcfe8'];
  const AGENT_BARVY = {Explore: '#0891b2', Plan: '#7c3aed', 'general-purpose': '#ea580c', 'claude-code-guide': '#16a34a'};
  const NASTROJE = [
    ['vyber', 'Výběr a přesun (Alt+V)', 'v', '<path d="M5 3l12 7-5.5 1.5L14 18l-2.5 1-2.5-6L5 16z"/>'],
    ['pero', 'Pero (Alt+P)', 'p', '<path d="M4 20c3-1 5-4 8-8l4-4 2 2-4 4c-4 3-7 5-10 6z"/><path d="M15 6l3 3"/>'],
    ['box', 'Obdélník (Alt+R)', 'r', '<rect x="4" y="6" width="16" height="12" rx="2"/>'],
    ['elipsa', 'Elipsa (Alt+O)', 'o', '<ellipse cx="12" cy="12" rx="8" ry="6"/>'],
    ['sipka', 'Šipka (Alt+A)', 'a', '<path d="M4 18L19 6"/><path d="M12 6h7v7"/>'],
    ['text', 'Text (Alt+T)', 't', '<path d="M5 6h14M12 6v13"/>'],
    ['listek', 'Lísteček (Alt+N)', 'n', '<path d="M5 4h14v10l-5 6H5z"/><path d="M14 20v-6h5"/>'],
    ['sekce', 'Sekce (Alt+S)', 's', '<rect x="3" y="5" width="18" height="15" rx="2" stroke-dasharray="3 2"/><path d="M3 9h8"/>'],
    ['guma', 'Guma (Alt+E)', 'e', '<path d="M8 20h12"/><path d="M4 15l8-8 6 6-6 6H8z"/>'],
    ['ruka', 'Posun plochy (Alt+H, nebo mezerník)', 'h', '<path d="M8 12V6a1.5 1.5 0 013 0v5M11 11V4.5a1.5 1.5 0 013 0V11M14 11V6a1.5 1.5 0 013 0v7c0 4-2.5 7-6 7-2.5 0-4-1.5-5.5-4L4 12.5a1.5 1.5 0 012.5-1.5z"/>'],
    ['oblast', 'Zeptat se na část tabule', 'q', '<rect x="4" y="4" width="11" height="11" stroke-dasharray="3 2"/><path d="M14 14l6 6"/>'],
  ];

  let IO = {};
  const DESKY = {};          // klíč tabule → stav
  let D = null;              // otevřená tabule
  let root = null, svg = null, svet = null, vrstvaVyber = null, kreslicEl = null, railEl = null;
  let nastroj = 'pero', barva = BARVY[0];
  const tlacitka = {};

  /* ── pomocníci ─────────────────────────────────────────────────────────── */
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function sv(tag, attrs) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] != null) n.setAttribute(k, attrs[k]);
    return n;
  }
  function ikona(cesta) {
    return '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + cesta + '</svg>';
  }
  async function api(path, body) {
    const url = '/api/' + path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(TOKEN);
    const r = await fetch(url, body === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    let data = {};
    try { data = await r.json(); } catch (_) { /* prázdno */ }
    if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
    return data;
  }
  function toast(t) { if (IO.toast) IO.toast(t); }
  function bezPohybu() {
    return document.documentElement.dataset.vpohyb === 'off' ||
      (global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  const nid = () => 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const cislo = (v, d) => { const f = Number(v); return Number.isFinite(f) ? f : (d || 0); };
  function klicTabu(tab) {
    const c = tab && (tab.chat || tab.resume);
    if (c && /^[A-Za-z0-9_-]{1,80}$/.test(c)) return c;
    return tab && tab.id ? 'tab-' + tab.id : '';
  }
  function hash(s) {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return (h >>> 0).toString(36);
  }

  /* ── blok ```tabule v odpovědi Clauda ─────────────────────────────────── */
  const BLOK = /(`{3,}|~{3,})[ \t]*tabule[^\n]*\n([\s\S]*?)\n?\1/g;
  function bloky(text) {
    const out = [];
    String(text || '').replace(BLOK, (_, __, json) => {
      try {
        let d = JSON.parse(json);
        if (Array.isArray(d)) d = {prvky: d};
        if (d && typeof d === 'object') out.push({data: d, hash: hash(json)});
      } catch (_) { /* rozbitý JSON — v chatu zůstane jako text */ }
      return '';
    });
    return out;
  }
  /* V chatu (cteni.js, markdown) se blok ukáže jen jako řádek, ne jako JSON. */
  function bezZnacky(text) {
    if (!/tabule/.test(String(text || ''))) return text;
    return String(text).replace(BLOK, (cely, _, json) => {
      let n = 0, popis = '';
      try { const d = JSON.parse(json); n = (Array.isArray(d) ? d : d.prvky || []).length; popis = d.popis || ''; } catch (_) { return cely; }
      return '\n> *Nakresleno na tabuli' + (popis ? ': ' + String(popis).slice(0, 120) : '') + ' (' + n + ' ' +
        (n === 1 ? 'prvek' : n < 5 ? 'prvky' : 'prvků') + ').*\n';
    });
  }

  function normalizuj(p, kdo) {
    if (!p || typeof p !== 'object') return null;
    const typ = ({rect: 'box', rectangle: 'box', ellipse: 'elipsa', circle: 'elipsa', arrow: 'sipka', line: 'cara',
      path: 'cara', note: 'listek', sticky: 'listek', frame: 'sekce', section: 'sekce', table: 'tabulka', image: 'obrazek'})[p.typ || p.type] || p.typ || p.type;
    if (!['box', 'elipsa', 'sipka', 'cara', 'text', 'listek', 'sekce', 'tabulka', 'obrazek'].includes(typ)) return null;
    const q = {id: nid(), typ, barva: /^#[0-9a-f]{3,8}$/i.test(p.barva || p.color || '') ? (p.barva || p.color) : '',
      text: String(p.text || p.label || '').slice(0, 500), odClauda: true, kdo: kdo || ''};
    if (p.popis) q.popis = String(p.popis).slice(0, 120);
    if (typ === 'obrazek') {
      // Claude dává cestu k souboru; server ho při kreslení převezme (nactiObrazek).
      q.soubor = String(p.soubor || p.file || p.path || '').slice(0, 500);
      if (!q.soubor) return null;
      q.x = cislo(p.x); q.y = cislo(p.y); q.w = Math.max(40, Math.min(4000, cislo(p.w || p.width, 400)));
      q.h = cislo(p.h || p.height, 0) || q.w * 0.62;
      q.volnaVyska = !cislo(p.h || p.height, 0);
      return q;
    }
    if (typ === 'tabulka') {
      const radky = p.radky || p.rows;
      q.radky = (Array.isArray(radky) ? radky : []).filter(Array.isArray).slice(0, 60)
        .map((r) => r.slice(0, 8).map((b) => String(b == null ? '' : b).slice(0, 200)));
      if (!q.radky.length || !q.radky[0].length) return null;
      q.x = cislo(p.x); q.y = cislo(p.y); q.w = Math.max(80, Math.min(4000, cislo(p.w || p.width, 600)));
      q.h = rozvrhTabulky(q).reduce((s, r) => s + r.v, 0);
      return q;
    }
    if (typ === 'sipka' || (typ === 'cara' && (p.od || p.from))) {
      const od = p.od || p.from || [0, 0], dd = p.do || p.to || [0, 0];
      q.typ = typ;
      q.body = [[cislo(od[0]), cislo(od[1])], [cislo(dd[0]), cislo(dd[1])]];
    } else if (typ === 'cara') {
      q.body = (Array.isArray(p.body || p.points) ? (p.body || p.points) : []).slice(0, 2000)
        .filter((b) => Array.isArray(b)).map((b) => [cislo(b[0]), cislo(b[1])]);
      if (q.body.length < 2) return null;
    } else {
      q.x = cislo(p.x); q.y = cislo(p.y);
      if (typ === 'text') { q.vel = Math.max(10, Math.min(72, cislo(p.vel || p.size, 20))); }
      else { q.w = cislo(p.w || p.width, typ === 'listek' ? 170 : 160); q.h = cislo(p.h || p.height, typ === 'listek' ? 110 : 70); }
    }
    return q;
  }

  /* ── stav tabule ───────────────────────────────────────────────────────── */
  const volna = (klic) => String(klic).startsWith('volna-');
  function deska(tab, jiny) {
    const klic = jiny || klicTabu(tab);
    if (!klic) return null;
    if (!DESKY[klic]) {
      DESKY[klic] = {klic, tab, prvky: [], zpet: [], vpred: [], hotove: [], poucen: false, cteni: {next: 0, src: ''},
        karty: [], agenti: {}, fronta: [], kresli: false, view: {x: 0, y: 0, z: 1}, nacteno: false, zmenaOd: 0,
        poslano: '', pocatek: [0, 0]};
    }
    DESKY[klic].tab = tab;
    return DESKY[klic];
  }
  function ulozit() {
    if (!D) return;
    const d = D;
    clearTimeout(d.ulozT);              // každá tabule zvlášť, přepnutí nesmí zahodit neuložené
    d.ulozT = setTimeout(() => {
      if (d.smazana) return;
      if (sdilena(d.klic)) return void ulozSdilenou(d);
      api('tabule', {klic: d.klic, data: {prvky: d.prvky, hotove: d.hotove.slice(-200), poucen: d.poucen, view: d.view, pocatek: d.pocatek,
        nazev: d.nazev}}).catch((e) => toast('Tabule se neuložila: ' + e.message));
    }, 600);
  }
  function zmena(fn) {
    D.zpet.push(JSON.stringify(D.prvky));
    if (D.zpet.length > 100) D.zpet.shift();
    D.vpred = [];
    fn();
    D.zmenaOd = Date.now();
    kresli();
    ulozit();
    naplanujAuto();
  }
  function zpet() {
    if (!D.zpet.length) return;
    D.vpred.push(JSON.stringify(D.prvky));
    D.prvky = JSON.parse(D.zpet.pop());
    vybrane = []; kresli(); ulozit();
  }
  function vpred() {
    if (!D.vpred.length) return;
    D.zpet.push(JSON.stringify(D.prvky));
    D.prvky = JSON.parse(D.vpred.pop());
    kresli(); ulozit();
  }

  /* ── kreslení prvků (SVG) ──────────────────────────────────────────────── */
  function zalom(text, sirka, vel) {
    const max = Math.max(4, Math.floor(sirka / (vel * 0.56)));
    const out = [];
    for (const odst of String(text || '').split('\n')) {
      let r = '';
      for (const slovo of odst.split(/\s+/)) {
        if (!slovo) continue;
        if ((r + ' ' + slovo).trim().length > max && r) { out.push(r); r = slovo; } else r = (r + ' ' + slovo).trim();
      }
      out.push(r);
    }
    return out;
  }
  function textEl(radky, x, y, vel, barvaTextu, stred) {
    const t = sv('text', {x, y, 'font-size': vel, fill: barvaTextu, 'text-anchor': stred ? 'middle' : 'start',
      'font-family': 'system-ui, sans-serif', class: 'tb-txt'});
    radky.forEach((r, i) => {
      const s = sv('tspan', {x, dy: i ? vel * 1.25 : 0});
      s.textContent = r;
      t.appendChild(s);
    });
    return t;
  }
  function sipkaHrot(a, b, c) {
    const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), L = 14;
    return sv('path', {d: `M${b[0] - L * Math.cos(ang - 0.45)},${b[1] - L * Math.sin(ang - 0.45)} L${b[0]},${b[1]} ` +
      `L${b[0] - L * Math.cos(ang + 0.45)},${b[1] - L * Math.sin(ang + 0.45)}`, fill: 'none', stroke: c,
      'stroke-width': 2.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', class: 'tb-hrot'});
  }
  function cesta(body) {
    if (!body.length) return '';
    let d = 'M' + body[0][0] + ',' + body[0][1];
    for (let i = 1; i < body.length - 1; i++) {
      const mx = (body[i][0] + body[i + 1][0]) / 2, my = (body[i][1] + body[i + 1][1]) / 2;
      d += ` Q${body[i][0]},${body[i][1]} ${mx},${my}`;
    }
    const z = body[body.length - 1];
    return d + ` L${z[0]},${z[1]}`;
  }

  /* ── vzhled: plátno (světlé / tmavé / podle motivu), tvary (obrys / plné karty)
     a vlastní pokyn, jak má Aladin kreslit. Uložené v hub-tabule/vzhled.nastaveni.json. ── */
  const VZHLED = {platno: 'svetle', tvary: 'obrys', pokyn: ''};
  const SVETLE = {tmave: false, papir: '#ffffff', inkoust: '#1b1b1f', claude: '#c2410c', karta: '#ffffff', plna: '#e4e1d9',
    sekce: '#f3f1ea', sekceOkraj: '#a8a294', mrizka: '#d9d6cf', hlavicka: '#efece4', bunka: '#ffffff', rozhodnout: '#fed7aa'};
  const TMAVE = {tmave: true, papir: '#1a1a1a', inkoust: '#e5e5e5', claude: '#fb923c', karta: '#242424', plna: '#c4c4c4',
    sekce: '#1f1f1f', sekceOkraj: '#777777', mrizka: '#3a3a3a', hlavicka: '#2a2a2a', bunka: '#1b1b1b', rozhodnout: '#57200a'};
  let V = SVETLE;
  function svetlost(hex) {
    const h = hex.slice(1), d = h.length < 6 ? [...h.slice(0, 3)].map((z) => z + z) : h.match(/../g);
    return d.slice(0, 3).reduce((s, z, i) => s + parseInt(z, 16) * [0.299, 0.587, 0.114][i], 0);
  }
  function plne() { return VZHLED.tvary === 'plne'; }
  /* Vlastní barva prvku; '' = základní pero, které má na každém plátně barvu, co je vidět. */
  function vlastniBarva(p) { return p.barva && p.barva.toLowerCase() !== BARVY[0] ? p.barva : ''; }
  function naPlatne(hex) {
    const j = svetlost(hex);
    return (V.tmave ? j < 60 : j > 225) ? V.inkoust : hex;
  }
  function pouzijVzhled() {
    if (!root) return;
    let tmave = VZHLED.platno === 'tmave';
    if (VZHLED.platno === 'motiv') {
      const m = (getComputedStyle(root).backgroundColor.match(/[\d.]+/g) || [255, 255, 255]).map(Number);
      tmave = m[0] * 0.299 + m[1] * 0.587 + m[2] * 0.114 < 128;
    }
    V = tmave ? TMAVE : SVETLE;
    root.classList.toggle('tmava', tmave);
    const prvni = root.querySelector('.tb-barva');
    if (prvni) prvni.style.setProperty('--c', V.inkoust);
    if (D) kresli();
  }
  function vezmiVzhled(d) {
    if (!d || typeof d !== 'object') return;
    if (['svetle', 'tmave', 'motiv'].includes(d.platno)) VZHLED.platno = d.platno;
    if (['obrys', 'plne'].includes(d.tvary)) VZHLED.tvary = d.tvary;
    if (typeof d.pokyn === 'string') VZHLED.pokyn = d.pokyn;
  }
  let vzhledNacten = null;
  function nactiVzhled() {
    vzhledNacten = vzhledNacten || api('tabule-vzhled').then((r) => vezmiVzhled(r.vzhled), () => { vzhledNacten = null; });
    return vzhledNacten;
  }
  /* Ovládání vzhledu: totéž v tabuli (tlačítko Vzhled) i v Nastavení → Vzhled. */
  function vzhledEl() {
    const box = el('div', 'tb-vz');
    const uloz = async () => {
      pouzijVzhled();
      try { vezmiVzhled((await api('tabule-vzhled', {vzhled: VZHLED})).vzhled); } catch (e) { toast('Vzhled tabule se neuložil: ' + e.message); }
    };
    const volba = (popis, klic, moznosti) => {
      const r = el('div', 'tb-vz-r');
      r.appendChild(el('span', 'tb-vz-p', popis));
      const seg = el('div', 'tb-vz-seg');
      seg.setAttribute('role', 'group');
      seg.setAttribute('aria-label', popis);
      for (const [id, text] of moznosti) {
        const b = el('button', null, text);
        b.type = 'button';
        b.dataset.v = id;
        b.onclick = () => { VZHLED[klic] = id; ukaz(); uloz(); };
        seg.appendChild(b);
      }
      const ukaz = () => seg.querySelectorAll('button').forEach((b) => {
        b.classList.toggle('on', b.dataset.v === VZHLED[klic]);
        b.setAttribute('aria-pressed', b.dataset.v === VZHLED[klic]);
      });
      ukaz();
      r.appendChild(seg);
      box.appendChild(r);
      return ukaz;
    };
    const u1 = volba('Plátno', 'platno', [['svetle', 'Světlé'], ['tmave', 'Tmavé'], ['motiv', 'Podle motivu']]);
    const u2 = volba('Tvary', 'tvary', [['obrys', 'Obrys'], ['plne', 'Plné karty']]);
    const l = el('label', 'tb-vz-pokyn');
    l.appendChild(el('span', 'tb-vz-p', 'Jak má Aladin kreslit'));
    const ta = el('textarea');
    ta.maxLength = 500;
    ta.rows = 3;
    ta.placeholder = 'Třeba: málo barev, kroky zleva doprava, čísla před názvy';
    ta.addEventListener('keydown', (ev) => ev.stopPropagation());
    ta.onchange = () => { VZHLED.pokyn = ta.value.trim(); uloz(); };
    l.appendChild(ta);
    box.appendChild(l);
    const auto = el('label', 'tb-vz-auto');
    const cb = el('input');
    cb.type = 'checkbox';
    cb.checked = samo();
    cb.onchange = () => {
      try { localStorage.setItem('hub-tabule-auto', cb.checked ? '1' : '0'); } catch (_) { /* soukromé okno */ }
      if (D) naplanujAuto();
    };
    auto.append(el('span', null, 'Poslat kresbu samo, když přestanu kreslit'), cb);
    box.appendChild(auto);
    ta.value = VZHLED.pokyn;
    nactiVzhled().then(() => { u1(); u2(); if (document.activeElement !== ta) ta.value = VZHLED.pokyn; });
    return box;
  }

  function rozvrhTabulky(p) {
    const sl = p.radky[0].length, sirka = p.w / sl;
    return p.radky.map((r) => {
      const bunky = Array.from({length: sl}, (_, i) => {
        const t = String(r[i] || ''), rozhodnout = t.startsWith('!');
        return {rozhodnout, radky: zalom(rozhodnout ? t.slice(1) : t, sirka - 16, 14)};
      });
      return {bunky, v: 14 + 17.5 * Math.max(...bunky.map((b) => b.radky.length))};
    });
  }
  function tabulkaSvg(g, p) {
    const sirka = p.w / p.radky[0].length;
    let y = p.y;
    rozvrhTabulky(p).forEach((r, j) => {
      r.bunky.forEach((b, i) => {
        const x = p.x + i * sirka;
        g.appendChild(sv('rect', {x, y, width: sirka, height: r.v, stroke: V.mrizka,
          fill: b.rozhodnout ? V.rozhodnout : j ? V.bunka : V.hlavicka}));
        const t = textEl(b.radky, x + 8, y + 20, 14, V.inkoust, false);
        t.removeAttribute('class');            // celá tabulka naráz, ne písmeno po písmenu
        if (!j) t.setAttribute('font-weight', 600);
        g.appendChild(t);
      });
      y += r.v;
    });
    g.appendChild(sv('rect', {x: p.x, y: p.y, width: p.w, height: p.h, fill: 'none', stroke: V.sekceOkraj, class: 'tb-obrys'}));
  }
  function prvekSvg(p) {
    const g = sv('g', {'data-id': p.id, class: 'tb-p tb-' + p.typ + (p.odClauda ? ' tb-claude' : '')});
    const vlastni = vlastniBarva(p);
    const c = vlastni ? naPlatne(vlastni) : (p.odClauda && !p.barva && !plne() ? V.claude : V.inkoust);
    if (p.typ === 'cara' || p.typ === 'sipka') {
      g.appendChild(sv('path', {d: cesta(p.body), fill: 'none', stroke: c, 'stroke-width': p.sirka || 2.5,
        'stroke-linecap': 'round', 'stroke-linejoin': 'round', class: 'tb-obrys'}));
      // Široký neviditelný tah, ať jde tenká čára chytit prstem.
      g.appendChild(sv('path', {d: cesta(p.body), fill: 'none', stroke: 'transparent', 'stroke-width': 16, class: 'tb-chyt'}));
      if (p.typ === 'sipka' && p.body.length >= 2) {
        g.appendChild(sipkaHrot(p.body[p.body.length - 2], p.body[p.body.length - 1], c));
        if (p.text) {
          const a = p.body[0], b = p.body[p.body.length - 1];
          const t = textEl([p.text], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 8, 14, c, true);
          t.setAttribute('paint-order', 'stroke'); t.setAttribute('stroke', V.papir); t.setAttribute('stroke-width', 4);
          g.appendChild(t);
        }
      }
    } else if (p.typ === 'box' || p.typ === 'elipsa' || p.typ === 'sekce') {
      const x = Math.min(p.x, p.x + p.w), y = Math.min(p.y, p.y + p.h), w = Math.abs(p.w), h = Math.abs(p.h);
      const tvar = p.typ === 'elipsa'
        ? sv('ellipse', {cx: x + w / 2, cy: y + h / 2, rx: w / 2, ry: h / 2})
        : sv('rect', {x, y, width: w, height: h, rx: p.typ === 'sekce' ? 14 : 8});
      const vypln = plne() ? (p.typ === 'sekce' ? V.sekce : vlastni || V.plna) : (p.typ === 'sekce' ? 'rgba(120,120,140,.06)' : V.karta);
      tvar.setAttribute('fill', vypln);
      tvar.setAttribute('stroke', !plne() ? c : p.typ === 'sekce' ? (vlastni ? c : V.sekceOkraj) : vypln);
      tvar.setAttribute('stroke-width', plne() || p.typ === 'sekce' ? 1.5 : 2.5);
      if (p.typ === 'sekce' && !plne()) tvar.setAttribute('stroke-dasharray', '8 6');
      tvar.setAttribute('class', 'tb-obrys');
      g.appendChild(tvar);
      if (p.text) {
        if (p.typ === 'sekce') g.appendChild(textEl([p.text], x + (plne() ? 8 : 12), y - 10, plne() ? 22 : 15, c, false));
        else {
          const radky = zalom(p.text, w - 16, 17);
          g.appendChild(textEl(radky, x + w / 2, y + h / 2 - (radky.length - 1) * 10.6 + 6, 17,
            svetlost(plne() ? vypln : V.karta) > 110 ? '#1b1b1f' : '#f5f5f5', true));
        }
      }
    } else if (p.typ === 'tabulka') {
      tabulkaSvg(g, p);
    } else if (p.typ === 'obrazek') {
      const data = OBR[p.src];
      if (data) g.appendChild(sv('image', {href: data, x: p.x, y: p.y, width: p.w, height: p.h, preserveAspectRatio: 'none'}));
      else {
        g.appendChild(sv('rect', {x: p.x, y: p.y, width: p.w, height: p.h, rx: 8, fill: V.sekce, stroke: V.sekceOkraj}));
        g.appendChild(textEl([selhalo(p) ? 'obrázek nejde načíst' : 'obrázek se načítá…'], p.x + p.w / 2, p.y + p.h / 2, 14, V.inkoust, true));
        nactiObrazek(p);
      }
    } else if (p.typ === 'listek') {
      const fill = p.barva && LISTKY.includes(p.barva) ? p.barva : (p.odClauda ? '#fed7aa' : LISTKY[0]);
      g.appendChild(sv('rect', {x: p.x + 3, y: p.y + 4, width: p.w, height: p.h, rx: 4, fill: 'rgba(0,0,0,.12)'}));
      g.appendChild(sv('rect', {x: p.x, y: p.y, width: p.w, height: p.h, rx: 4, fill, class: 'tb-obrys'}));
      g.appendChild(textEl(zalom(p.text, p.w - 20, 15), p.x + 10, p.y + 24, 15, '#1b1b1f', false));
    } else if (p.typ === 'text') {
      g.appendChild(textEl(String(p.text || '').split('\n'), p.x, p.y + p.vel, p.vel, c, false));
    }
    return g;
  }
  function kresli() {
    if (!svet) return;
    spojSipky();
    svet.textContent = '';
    // Sekce dospod, ať nepřekrývají, co je v nich.
    const razeni = D.prvky.slice().sort((a, b) => (b.typ === 'sekce') - (a.typ === 'sekce'));
    for (const p of razeni) if (!p.skryty) svet.appendChild(prvekSvg(p));
    kresliVyber();
    pohled();
    const prazdno = root.querySelector('.tb-prazdno');
    if (prazdno) prazdno.hidden = D.prvky.length > 0;
  }

  /* ── pohled: posun a zoom ──────────────────────────────────────────────── */
  function pohled() {
    const v = D.view;
    svet.parentNode.setAttribute('transform', `translate(${v.x},${v.y}) scale(${v.z})`);
    if (kreslicEl && kreslicEl.dataset.wx) umistiKreslice(+kreslicEl.dataset.wx, +kreslicEl.dataset.wy);
  }
  function naSvet(ev) {
    const r = svg.getBoundingClientRect();
    return [(ev.clientX - r.left - D.view.x) / D.view.z, (ev.clientY - r.top - D.view.y) / D.view.z];
  }
  function naObrazovku(x, y) {
    return [x * D.view.z + D.view.x, y * D.view.z + D.view.y];
  }
  function zoom(f, cx, cy) {
    const v = D.view, z = Math.max(0.2, Math.min(4, v.z * f));
    v.x = cx - (cx - v.x) * z / v.z; v.y = cy - (cy - v.y) * z / v.z; v.z = z;
    pohled();
  }

  /* ── ram prvku (pro výběr, gumu a export) ──────────────────────────────── */
  function ram(p) {
    if (p.body) {
      const xs = p.body.map((b) => b[0]), ys = p.body.map((b) => b[1]);
      return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    }
    if (p.typ === 'text') {
      const r = String(p.text || '').split('\n');
      return [p.x, p.y, p.x + Math.max(...r.map((s) => s.length)) * p.vel * 0.56, p.y + r.length * p.vel * 1.25 + 4];
    }
    return [Math.min(p.x, p.x + p.w), Math.min(p.y, p.y + p.h) - (p.typ === 'sekce' && p.text ? (plne() ? 34 : 26) : 0),
      Math.max(p.x, p.x + p.w), Math.max(p.y, p.y + p.h)];
  }
  function obsahRam(prvky) {
    if (!prvky.length) return [0, 0, 800, 500];
    const r = prvky.map(ram);
    return [Math.min(...r.map((q) => q[0])), Math.min(...r.map((q) => q[1])),
      Math.max(...r.map((q) => q[2])), Math.max(...r.map((q) => q[3]))];
  }
  function posun(p, dx, dy) {
    if (p.body) p.body = p.body.map((b) => [b[0] + dx, b[1] + dy]);
    else { p.x += dx; p.y += dy; }
  }

  /* ── výběr ─────────────────────────────────────────────────────────────── */
  let vybrane = [];                 // id vybraných prvků
  const vybranePrvky = () => D.prvky.filter((p) => vybrane.includes(p.id));
  const jedenVybrany = () => (vybrane.length === 1 ? D.prvky.find((q) => q.id === vybrane[0]) : null);
  function kresliVyber() {
    vrstvaVyber.textContent = '';
    const vyb = vybranePrvky();
    vybrane = vyb.map((p) => p.id);
    const z = D.view.z;
    for (const p of vyb) {
      const r = ram(p);
      vrstvaVyber.appendChild(sv('rect', {x: r[0] - 6, y: r[1] - 6, width: r[2] - r[0] + 12, height: r[3] - r[1] + 12,
        fill: 'none', stroke: '#2563eb', 'stroke-width': 1.5 / z, 'stroke-dasharray': '5 4', rx: 4}));
    }
    const p = vyb.length === 1 ? vyb[0] : null;
    if (p && MENI_VELIKOST.includes(p.typ)) {
      const r = ram(p), s = 12 / z;
      vrstvaVyber.appendChild(sv('rect', {x: r[2] + 6 - s / 2, y: r[3] + 6 - s / 2, width: s, height: s, rx: s / 4,
        fill: '#2563eb', class: 'tb-velikost'}));
    } else if (p && p.typ === 'sipka') {
      // Za konce se šipka přepojuje na jiný tvar.
      [p.body[0], p.body[p.body.length - 1]].forEach((b, i) => vrstvaVyber.appendChild(sv('circle',
        {cx: b[0], cy: b[1], r: 7 / z, fill: '#ffffff', stroke: '#2563eb', 'stroke-width': 2.5 / z, class: 'tb-konec', 'data-konec': i})));
    }
  }
  /* Ukáže tvar, kterého se konec šipky právě chytne. */
  function zvyrazniCil(bod, sipka) {
    const q = tvarPod(bod, sipka);
    if (!q) return;
    const r = ram(q);
    vrstvaVyber.appendChild(sv('rect', {x: r[0] - 5, y: r[1] - 5, width: r[2] - r[0] + 10, height: r[3] - r[1] + 10, rx: 10,
      fill: 'rgba(37,99,235,.08)', stroke: '#2563eb', 'stroke-width': 2.5 / D.view.z}));
  }

  /* ── ovládání plátna ───────────────────────────────────────────────────── */
  let tah = null;                 // rozdělaný tah {typ, ...}
  const prsty = new Map();        // dva prsty = posun a zoom
  let mezernik = false;

  function prvekPod(ev) {
    const n = document.elementFromPoint(ev.clientX, ev.clientY);
    const g = n && n.closest && n.closest('[data-id]');
    return g ? D.prvky.find((p) => p.id === g.dataset.id) : null;
  }
  function onDown(ev) {
    if (!D) return;
    if (D.kresli && !bezPohybu()) { dokresliHned(); }
    try { svg.setPointerCapture(ev.pointerId); } catch (_) { /* pero mimo plochu — nevadí */ }
    prsty.set(ev.pointerId, [ev.clientX, ev.clientY]);
    if (prsty.size === 2) {
      // Druhý prst: rozdělaný tah se zahodí, plocha se posouvá a zoomuje.
      if (tah && tah.p) { D.prvky = D.prvky.filter((q) => q !== tah.p); kresli(); }
      const [a, b] = [...prsty.values()];
      tah = {typ: 'stipek', d: Math.hypot(a[0] - b[0], a[1] - b[1]), s: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]};
      return;
    }
    const [x, y] = naSvet(ev);
    const n = ev.button === 1 || mezernik || nastroj === 'ruka' ? 'ruka' : nastroj;
    if (n === 'ruka') { tah = {typ: 'ruka', s: [ev.clientX, ev.clientY], v: {...D.view}}; return; }
    if (n === 'vyber') {
      const uchyt = document.elementFromPoint(ev.clientX, ev.clientY);
      const trida = (uchyt && uchyt.getAttribute && uchyt.getAttribute('class')) || '';
      const sam = jedenVybrany();
      if (sam && (trida === 'tb-velikost' || trida === 'tb-konec')) {
        D.zpet.push(JSON.stringify(D.prvky)); D.vpred = [];
        if (trida === 'tb-velikost') tah = {typ: 'velikost', p: sam, s: [x, y], w: sam.w, h: sam.h};
        else {
          const i = +uchyt.getAttribute('data-konec');
          sam[i ? 'na' : 'z'] = null;
          tah = {typ: 'konec', p: sam, i};
        }
        return;
      }
      const p = prvekPod(ev);
      if (p && ev.shiftKey) {                       // přidat do výběru / vyndat z něj
        vybrane = vybrane.includes(p.id) ? vybrane.filter((i) => i !== p.id) : [...vybrane, p.id];
        kresliVyber();
        return;
      }
      if (p) {
        if (!vybrane.includes(p.id)) vybrane = [p.id];
        kresliVyber();
        const prvky = vyber();                      // sekce veze i to, co v ní leží
        const veze = new Set(prvky.map((q) => q.id));
        D.zpet.push(JSON.stringify(D.prvky)); D.vpred = [];
        for (const q of prvky) {
          if (q.typ !== 'sipka') continue;
          if (!veze.has(q.z)) q.z = null;
          if (!veze.has(q.na)) q.na = null;
        }
        tah = {typ: 'presun', p, prvky, s: [x, y], posl: [x, y]};
        return;
      }
      // Prázdné místo: myší se táhne výběrový rám, prstem se posouvá plocha.
      const puvodni = ev.shiftKey ? vybrane : [];
      vybrane = puvodni.slice();
      kresliVyber();
      tah = ev.pointerType === 'touch' ? {typ: 'ruka', s: [ev.clientX, ev.clientY], v: {...D.view}} : {typ: 'ram', s: [x, y], puvodni};
      return;
    }
    if (n === 'guma') { tah = {typ: 'guma', smazano: false}; gumuj(ev); return; }
    if (n === 'text' || n === 'listek') {
      const p = prvekPod(ev);
      if (p && (p.typ === 'listek' || p.typ === 'text' || p.typ === 'box' || p.typ === 'elipsa')) { upravText(p); return; }
      const novy = n === 'text' ? {id: nid(), typ: 'text', x, y: y - 12, vel: 20, text: '', barva}
        : {id: nid(), typ: 'listek', x: x - 85, y: y - 20, w: 170, h: 110, text: '', barva: LISTKY[BARVY.indexOf(barva) % LISTKY.length] || LISTKY[0]};
      zmena(() => D.prvky.push(novy));
      upravText(novy, true);
      return;
    }
    const p = {id: nid(), typ: n === 'oblast' ? 'box' : n, barva};
    if (n === 'pero') { p.typ = 'cara'; p.body = [[x, y]]; }
    else if (n === 'sipka') p.body = [[x, y], [x, y]];
    else { p.x = x; p.y = y; p.w = 0; p.h = 0; }
    if (n === 'oblast') { tah = {typ: 'oblast', s: [x, y], el: null}; return; }
    D.zpet.push(JSON.stringify(D.prvky)); D.vpred = [];
    D.prvky.push(p);
    tah = {typ: 'novy', p, s: [x, y]};
  }
  function onMove(ev) {
    if (!D || !tah) return;
    if (prsty.has(ev.pointerId)) prsty.set(ev.pointerId, [ev.clientX, ev.clientY]);
    if (tah.typ === 'stipek') {
      if (prsty.size < 2) return;
      const [a, b] = [...prsty.values()];
      const d = Math.hypot(a[0] - b[0], a[1] - b[1]), s = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      const r = svg.getBoundingClientRect();
      D.view.x += s[0] - tah.s[0]; D.view.y += s[1] - tah.s[1];
      zoom(d / (tah.d || d), s[0] - r.left, s[1] - r.top);
      tah.d = d; tah.s = s;
      return;
    }
    if (tah.typ === 'ruka') {
      D.view.x = tah.v.x + ev.clientX - tah.s[0]; D.view.y = tah.v.y + ev.clientY - tah.s[1];
      pohled();
      return;
    }
    const [x, y] = naSvet(ev);
    if (tah.typ === 'guma') { gumuj(ev); return; }
    if (tah.typ === 'presun') {
      if (Math.hypot(x - tah.s[0], y - tah.s[1]) * D.view.z > 3) tah.hnuto = true;
      if (!tah.hnuto) return;
      tah.prvky.forEach((q) => posun(q, x - tah.posl[0], y - tah.posl[1]));
      tah.posl = [x, y];
      kresli();
      return;
    }
    if (tah.typ === 'konec') {
      tah.p.body[tah.i ? tah.p.body.length - 1 : 0] = [x, y];
      kresli();
      zvyrazniCil([x, y], tah.p);
      return;
    }
    if (tah.typ === 'ram') {
      const r = [Math.min(tah.s[0], x), Math.min(tah.s[1], y), Math.max(tah.s[0], x), Math.max(tah.s[1], y)];
      const uvnitr = D.prvky.filter((q) => { const s = ram(q); return s[0] >= r[0] && s[1] >= r[1] && s[2] <= r[2] && s[3] <= r[3]; });
      vybrane = [...new Set([...tah.puvodni, ...uvnitr.map((q) => q.id)])];
      kresliVyber();
      vrstvaVyber.appendChild(sv('rect', {x: r[0], y: r[1], width: r[2] - r[0], height: r[3] - r[1],
        fill: 'rgba(37,99,235,.08)', stroke: '#2563eb', 'stroke-width': 1 / D.view.z}));
      return;
    }
    if (tah.typ === 'velikost') {
      const p = tah.p;
      p.w = Math.max(30, tah.w + x - tah.s[0]);
      // Obrázek drží poměr stran (Shift ho pustí), tvary se mění volně.
      p.h = p.typ === 'obrazek' && !ev.shiftKey ? p.w * tah.h / tah.w : Math.max(30, tah.h + y - tah.s[1]);
      kresli();
      return;
    }
    if (tah.typ === 'oblast') {
      if (!tah.el) { tah.el = sv('rect', {fill: 'rgba(37,99,235,.08)', stroke: '#2563eb', 'stroke-dasharray': '6 4'}); vrstvaVyber.appendChild(tah.el); }
      const [x1, y1] = tah.s;
      tah.r = [Math.min(x1, x), Math.min(y1, y), Math.max(x1, x), Math.max(y1, y)];
      tah.el.setAttribute('x', tah.r[0]); tah.el.setAttribute('y', tah.r[1]);
      tah.el.setAttribute('width', tah.r[2] - tah.r[0]); tah.el.setAttribute('height', tah.r[3] - tah.r[1]);
      return;
    }
    const p = tah.p;
    if (p.typ === 'cara') {
      const z = p.body[p.body.length - 1];
      if (Math.hypot(z[0] - x, z[1] - y) > 1.5 / D.view.z) p.body.push([Math.round(x * 10) / 10, Math.round(y * 10) / 10]);
    } else if (p.typ === 'sipka') { p.body[1] = [x, y]; kresli(); zvyrazniCil([x, y], p); return; }
    else {
      p.w = x - tah.s[0]; p.h = y - tah.s[1];
      if (ev.shiftKey) { const m = Math.max(Math.abs(p.w), Math.abs(p.h)); p.w = Math.sign(p.w || 1) * m; p.h = Math.sign(p.h || 1) * m; }
      p.x = tah.s[0];
      p.y = tah.s[1];
    }
    kresli();
  }
  function onUp(ev) {
    prsty.delete(ev.pointerId);
    if (!D || !tah) return;
    const t = tah;
    if (t.typ === 'stipek') { if (prsty.size < 2) tah = null; ulozit(); return; }
    tah = null;
    if (t.typ === 'ruka') { ulozit(); return; }
    if (t.typ === 'guma') { if (t.smazano) { D.zmenaOd = Date.now(); ulozit(); naplanujAuto(); } return; }
    if (t.typ === 'ram') { kresliVyber(); return; }
    if (t.typ === 'presun' && !t.hnuto) {          // jen klepnutí: nic se nezměnilo
      D.prvky = JSON.parse(D.zpet.pop());
      vybrane = [t.p.id];
      kresli();
      return;
    }
    if (t.typ === 'presun' || t.typ === 'velikost' || t.typ === 'konec') {
      // Přesunutá šipka se znovu chytí toho, u čeho teď končí.
      for (const q of t.prvky || [t.p]) if (q.typ === 'sipka') navaz(q);
      kresli();
      D.zmenaOd = Date.now(); ulozit(); naplanujAuto(); return;
    }
    if (t.typ === 'oblast') { if (t.r && t.r[2] - t.r[0] > 12) zeptatSeNa(t.r, t.el); else if (t.el) t.el.remove(); return; }
    const p = t.p;
    const r = ram(p);
    const malo = p.body ? (p.typ === 'sipka' ? Math.hypot(r[2] - r[0], r[3] - r[1]) < 8 : false) : Math.abs(p.w) < 6 && Math.abs(p.h) < 6;
    if (malo) {
      // Klepnutí s nástrojem tvaru = tvar ve výchozí velikosti.
      if (p.typ === 'sipka') { D.prvky.pop(); D.zpet.pop(); kresli(); return; }
      if (!p.body) { p.w = p.typ === 'sekce' ? 360 : 160; p.h = p.typ === 'sekce' ? 240 : 70; p.x -= p.w / 2; p.y -= p.h / 2; }
    }
    if (!p.body) {
      const x = Math.min(p.x, p.x + p.w), y = Math.min(p.y, p.y + p.h);
      Object.assign(p, {x, y, w: Math.abs(p.w), h: Math.abs(p.h)});
    }
    D.zmenaOd = Date.now();
    if (p.typ === 'sipka') navaz(p);
    kresli();
    ulozit();
    if (p.typ === 'box' || p.typ === 'elipsa' || p.typ === 'sekce') upravText(p, true);
    else naplanujAuto();
  }
  function gumuj(ev) {
    const p = prvekPod(ev);
    if (!p) return;
    if (!tah.smazano) { D.zpet.push(JSON.stringify(D.prvky)); D.vpred = []; }
    tah.smazano = true;
    D.prvky = D.prvky.filter((q) => q !== p);
    kresli();
  }

  /* Text do tvaru / lístečku / textu: pole přímo na místě. */
  function upravText(p, novy) {
    root.querySelectorAll('.tb-edit').forEach((n) => n.remove());
    const r = ram(p);
    const [sx, sy] = naObrazovku(r[0], r[1]);
    const ta = el('textarea', 'tb-edit');
    ta.value = p.text || '';
    ta.placeholder = p.typ === 'sekce' ? 'Název sekce' : mamHlas ? 'Napiš, nebo namluv…' : 'Napiš…';
    ta._prvek = p;
    const plocha = svg.getBoundingClientRect(), base = root.querySelector('.tb-plocha').getBoundingClientRect();
    Object.assign(ta.style, {left: (sx + plocha.left - base.left) + 'px', top: (sy + plocha.top - base.top) + 'px',
      width: Math.max(140, (r[2] - r[0]) * D.view.z) + 'px', height: Math.max(40, Math.min(160, (r[3] - r[1]) * D.view.z)) + 'px'});
    root.querySelector('.tb-plocha').appendChild(ta);
    const puvodni = p.text || '';
    let hotovo = false;
    const konec = (ulozit_) => {
      if (hotovo) return;
      if (ta._diktuje) return;                 // přepis se teprve doplní
      hotovo = true;
      const text = ta.value.trim();
      ta.remove();
      if (!ulozit_) { if (novy && !puvodni && (p.typ === 'text' || p.typ === 'listek')) { D.prvky = D.prvky.filter((q) => q !== p); kresli(); } return; }
      if (!text && (p.typ === 'text')) { D.prvky = D.prvky.filter((q) => q !== p); kresli(); ulozit(); return; }
      if (text === puvodni) { kresli(); return; }
      if (novy) { p.text = text; kresli(); ulozit(); D.zmenaOd = Date.now(); naplanujAuto(); } else zmena(() => { p.text = text; });
    };
    ta.addEventListener('keydown', (ev) => {
      ev.stopPropagation();
      if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); konec(true); }
      if (ev.key === 'Escape') konec(false);
    });
    ta.addEventListener('blur', () => konec(true));
    setTimeout(() => { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }, 0);
    return ta;
  }

  /* ── obrázky: Ctrl+V, přetažení, soubor, a cesta od Aladina ────────────── */
  const OBR = {};                 // jméno → data: URL
  const nacitani = new Map();
  /* Failed loads (name → time). Kept here, never on the element: that is saved and synced. */
  const chybneObr = new Map();
  const ZNOVU_MS = 10000;
  const selhalo = (p) => Date.now() - (chybneObr.get(p.src || p.soubor) || 0) < ZNOVU_MS;
  function nactiObrazek(p) {
    if (p.src && OBR[p.src]) return Promise.resolve();
    const klic = p.src || p.soubor;
    if (!klic || selhalo(p)) return Promise.resolve();
    const deskaKlic = D && D.klic;          // the board may be switched while loading
    if (!nacitani.has(klic)) {
      nacitani.set(klic, stahniObrazek(p, deskaKlic)
        .then((r) => { OBR[r.jmeno] = r.data; return r; }).finally(() => nacitani.delete(klic)));
    }
    return nacitani.get(klic).then(async (r) => {
      if (!p.src) {
        if (deskaKlic) await obrazekNaBranu(deskaKlic, r.data).catch((e) => toast(e.message));
        p.src = r.jmeno; delete p.soubor;
        if (p.volnaVyska) { const v = await rozmery(r.data); p.h = p.w * v.h / v.w; delete p.volnaVyska; }
        ulozit();
      }
      kresli();
    }, () => {
      chybneObr.set(klic, Date.now());
      if (D) kresli();
      // A board member may still be uploading it: draw again later, which retries.
      setTimeout(() => { if (D) kresli(); }, ZNOVU_MS + 50);
    });
  }
  const rozmery = (url) => new Promise((ok, chyba) => {
    const img = new Image();
    img.onload = () => ok({w: img.naturalWidth || 1, h: img.naturalHeight || 1, img});
    img.onerror = () => chyba(new Error('Obrázek nejde otevřít.'));
    img.src = url;
  });
  function stred() {
    const r = svg.getBoundingClientRect();
    return [(r.width / 2 - D.view.x) / D.view.z, (r.height / 2 - D.view.y) / D.view.z];
  }
  function postavObrazek(jmeno, data, w, h, bod) {
    OBR[jmeno] = data;
    const k = Math.min(1, 640 / w, 480 / h), [x, y] = bod || stred();
    const p = {id: nid(), typ: 'obrazek', src: jmeno, x: x - w * k / 2, y: y - h * k / 2, w: w * k, h: h * k};
    zmena(() => D.prvky.push(p));
    vyberNastroj('vyber');
    vybrane = [p.id];
    kresliVyber();
  }
  async function vlozSoubory(soubory, bod) {
    for (const f of soubory.filter((s) => /^image\/(png|jpe?g|gif|webp|bmp|svg)/.test(s.type))) {
      try {
        let data = await new Promise((ok, chyba) => {
          const c = new FileReader();
          c.onload = () => ok(c.result); c.onerror = () => chyba(new Error('Soubor nejde přečíst.'));
          c.readAsDataURL(f);
        });
        let {w, h, img} = await rozmery(data);
        // Velké snímky obrazovky se zmenší, ať tabule zůstane svižná.
        if (Math.max(w, h) > 1800 || f.size > 3e6 || !/^data:image\/(png|jpeg|gif|webp)/.test(data)) {
          const k = Math.min(1, 1800 / Math.max(w, h)), c = document.createElement('canvas');
          c.width = Math.round(w * k); c.height = Math.round(h * k);
          c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
          data = c.toDataURL(f.type === 'image/jpeg' ? 'image/jpeg' : 'image/png', 0.9);
          w = c.width; h = c.height;
        }
        const r = await api('tabule-obr', {data});
        if (!D) return;
        await obrazekNaBranu(D.klic, r.data);
        postavObrazek(r.jmeno, r.data, w, h, bod);
      } catch (e) { toast(e.message); }
    }
  }
  /* Ctrl+V: kde stránka ke schránce nesmí (WebKit na počítači), událost paste nepřijde — zeptá se serveru. */
  let vlozT = null;
  function cekejNaVlozeni(vPoli) {
    clearTimeout(vlozT);
    vlozT = setTimeout(async () => {
      if (!D || root.hidden) return;
      try {
        const c = await api('clipboard?which=clipboard');
        if (c.image) {
          const r = await api('tabule-obr', {soubor: c.image});
          const v = await rozmery(r.data);
          await obrazekNaBranu(D.klic, r.data);
          postavObrazek(r.jmeno, r.data, v.w, v.h);
        } else if (!vPoli) vlozText(c.text);
      } catch (_) { if (!vPoli) vlozPrvky(schranka); }
    }, 200);
  }
  const ZNACKA = 'aladin-tabule:';
  let schranka = [];
  /* Vybrané prvky; sekce bere i to, co v ní leží. */
  function vyber() {
    const vyb = vybranePrvky();
    const ramy = vyb.filter((p) => p.typ === 'sekce').map(ram);
    return D.prvky.filter((q) => vybrane.includes(q.id) || ramy.some((r) => {
      const s = ram(q);
      return s[0] >= r[0] - 4 && s[1] >= r[1] - 4 && s[2] <= r[2] + 4 && s[3] <= r[3] + 4;
    }));
  }
  function vlozPrvky(prvky, posunout) {
    if (!D || !prvky || !prvky.length) return;
    const nova = {};
    const kopie = JSON.parse(JSON.stringify(prvky)).filter((p) => p && typeof p === 'object' && typeof p.typ === 'string');
    // A pasted text must not make the window read a file from disk.
    kopie.forEach((p) => { const id = nid(); nova[p.id] = id; p.id = id; p.odClauda = false; delete p.soubor; });
    kopie.forEach((p) => {
      for (const k of ['z', 'na']) if (p[k]) p[k] = nova[p[k]] || null;    // šipka se drží kopií, ne originálů
    });
    if (posunout === undefined) {
      const r = obsahRam(kopie), [x, y] = stred();
      kopie.forEach((p) => posun(p, x - (r[0] + r[2]) / 2, y - (r[1] + r[3]) / 2));
    } else kopie.forEach((p) => posun(p, posunout, posunout));
    zmena(() => D.prvky.push(...kopie));
    if (sdilena(D.klic)) prenesObrazky(D.klic, kopie);
    vyberNastroj('vyber');
    vybrane = kopie.map((p) => p.id);
    kresliVyber();
  }
  /* Pictures pasted from another board have to reach the shared board too. */
  async function prenesObrazky(klic, prvky) {
    for (const p of prvky.filter((q) => q.typ === 'obrazek' && q.src)) {
      try {
        const data = OBR[p.src] || (await api('tabule-obr?jmeno=' + encodeURIComponent(p.src))).data;
        await obrazekNaBranu(klic, data);
      } catch (e) { toast(e.message); }
    }
  }
  /* Do schránky přes server (na počítači stránka ke schránce nesmí), jinak přes prohlížeč. */
  function kopiruj(vystrihnout) {
    const v = vyber();
    if (!v.length || String(global.getSelection() || '')) return;
    schranka = JSON.parse(JSON.stringify(v));
    const text = ZNACKA + JSON.stringify(schranka);
    const pres = () => api('clipboard', {text, which: 'clipboard'}).catch(() => {});
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).catch(pres);
    else pres();
    if (vystrihnout) zmena(() => { D.prvky = D.prvky.filter((p) => !v.some((q) => q.id === p.id)); vybrane = []; });
  }
  function duplikuj() {
    const v = vyber();
    if (!v.length) { toast('Nejdřív něco vyber (nástroj Výběr).'); return; }
    vlozPrvky(v, 24);
  }
  function vlozText(text) {
    text = String(text || '');
    if (text.startsWith(ZNACKA)) {
      try { vlozPrvky(JSON.parse(text.slice(ZNACKA.length))); } catch (_) { /* rozbité */ }
    } else if (text.trim()) {
      const [x, y] = stred();
      zmena(() => D.prvky.push({id: nid(), typ: 'listek', x: x - 110, y: y - 70, w: 220, h: 140, text: text.trim().slice(0, 500), barva: LISTKY[0]}));
    }
  }
  function pripojSchranku() {
    const vPoli = (t) => t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
    document.addEventListener('paste', (ev) => {
      if (!D || root.hidden) return;
      const obrazky = [...((ev.clipboardData && ev.clipboardData.items) || [])]
        .filter((i) => i.kind === 'file' && i.type.startsWith('image/')).map((i) => i.getAsFile()).filter(Boolean);
      const text = (ev.clipboardData && ev.clipboardData.getData('text/plain')) || '';
      if (obrazky.length || text) clearTimeout(vlozT);           // prázdná událost: obrázek dodá server
      if (!obrazky.length && (vPoli(ev.target) || !text)) return;   // text do pole se píše normálně
      ev.preventDefault(); ev.stopImmediatePropagation();
      if (obrazky.length) vlozSoubory(obrazky);
      else vlozText(text);
    }, true);
    const plocha = root.querySelector('.tb-plocha');
    plocha.addEventListener('dragover', (ev) => { ev.preventDefault(); ev.stopPropagation(); ev.dataTransfer.dropEffect = 'copy'; });
    plocha.addEventListener('drop', (ev) => {
      ev.preventDefault(); ev.stopPropagation();
      if (D) vlozSoubory([...ev.dataTransfer.files], naSvet(ev));
    });
  }

  /* ── šipky se drží tvarů ───────────────────────────────────────────────── */
  const MENI_VELIKOST = ['box', 'elipsa', 'sekce', 'listek', 'obrazek'];
  function tvarPod(bod, krome) {
    let nej = null, plocha = Infinity;
    for (const q of D.prvky) {
      if (q === krome || q.body || q.typ === 'sekce') continue;
      const r = ram(q), o = 14;
      if (bod[0] < r[0] - o || bod[0] > r[2] + o || bod[1] < r[1] - o || bod[1] > r[3] + o) continue;
      const s = (r[2] - r[0]) * (r[3] - r[1]);
      if (s < plocha) { plocha = s; nej = q; }
    }
    return nej;
  }
  function navaz(p) {
    const a = tvarPod(p.body[0], p), b = tvarPod(p.body[p.body.length - 1], p);
    p.z = a ? a.id : null;
    p.na = b && b !== a ? b.id : null;
  }
  /* Bod na okraji tvaru směrem k druhému konci šipky. */
  function naOkraji(q, k) {
    const r = ram(q), cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2, rx = (r[2] - r[0]) / 2 + 4, ry = (r[3] - r[1]) / 2 + 4;
    const dx = k[0] - cx, dy = k[1] - cy;
    if (!dx && !dy) return [cx, cy];
    const t = q.typ === 'elipsa' ? 1 / Math.hypot(dx / rx, dy / ry) : 1 / Math.max(Math.abs(dx) / rx, Math.abs(dy) / ry);
    return [cx + dx * Math.min(1, t), cy + dy * Math.min(1, t)];
  }
  function spojSipky() {
    const podle = new Map(D.prvky.map((p) => [p.id, p]));
    const stredem = (q) => { const r = ram(q); return [(r[0] + r[2]) / 2, (r[1] + r[3]) / 2]; };
    for (const p of D.prvky) {
      if (p.typ !== 'sipka' || !p.body || p.body.length < 2) continue;
      // Aladinovy šipky (a šablony) se chytí samy; co nakreslil člověk, rozhodne se při puštění.
      if (p.z === undefined && p.na === undefined && p.odClauda) { const a = tvarPod(p.body[0], p), b = tvarPod(p.body[p.body.length - 1], p); if (a && b && a !== b) { p.z = a.id; p.na = b.id; } }
      const a = p.z && podle.get(p.z), b = p.na && podle.get(p.na);
      if (!a && !b) continue;
      const od = a ? stredem(a) : p.body[0], kam = b ? stredem(b) : p.body[p.body.length - 1];
      p.body = [a ? naOkraji(a, kam) : p.body[0], b ? naOkraji(b, od) : p.body[p.body.length - 1]];
    }
  }

  /* ── šablony ───────────────────────────────────────────────────────────── */
  const tvar = (id, typ, x, y, w, h, text) => ({id, typ, x, y, w, h, text, barva: BARVY[0]});
  const spoj = (a, b) => ({id: 's' + a + b, typ: 'sipka', z: a, na: b, body: [[0, 0], [1, 1]], barva: BARVY[0]});
  const SABLONY = [
    ['Schéma', () => [tvar('a', 'box', 0, 0, 180, 80, 'Začátek'), tvar('b', 'box', 280, 0, 180, 80, 'Krok'),
      tvar('c', 'box', 560, 0, 180, 80, 'Výsledek'), spoj('a', 'b'), spoj('b', 'c')]],
    ['Myšlenková mapa', () => [tvar('s', 'elipsa', 300, 190, 220, 110, 'Téma'),
      ...[[0, 0], [620, 0], [0, 420], [620, 420]].flatMap(([x, y], i) => [tvar('m' + i, 'box', x, y, 200, 70, 'Nápad ' + (i + 1)), spoj('s', 'm' + i)])]],
    ['Náčrt obrazovky', () => [tvar('r', 'sekce', 0, 0, 900, 560, 'Obrazovka'), tvar('h', 'box', 20, 20, 860, 60, 'Horní lišta'),
      tvar('n', 'box', 20, 100, 200, 440, 'Menu'), tvar('o', 'box', 240, 100, 640, 90, 'Nadpis a tlačítka'),
      tvar('k1', 'box', 240, 210, 310, 150, 'Karta'), tvar('k2', 'box', 570, 210, 310, 150, 'Karta'), tvar('t', 'box', 240, 380, 640, 160, 'Seznam')]],
  ];
  function okenko(trida) {
    const stare = root.querySelector('.' + trida);
    root.querySelectorAll('.tb-menu').forEach((n) => n.remove());
    if (stare) return null;
    const m = el('div', 'tb-menu ' + trida);
    root.appendChild(m);
    setTimeout(() => document.addEventListener('pointerdown', function ven(ev) {
      if (m.contains(ev.target)) return;
      m.remove(); document.removeEventListener('pointerdown', ven, true);
    }, true), 0);
    return m;
  }
  function uTlacitka(m, b) {
    const r = b.getBoundingClientRect(), z = root.getBoundingClientRect();
    m.style.left = Math.max(8, Math.min(z.width - 240, r.left - z.left)) + 'px';
    m.style.top = Math.min(z.height - m.offsetHeight - 8, r.bottom - z.top + 6) + 'px';
  }
  function ukazSablony(ev) {
    const b = ev.currentTarget, m = okenko('tb-sablony');
    if (!m) return;
    for (const [nazev, prvky] of SABLONY) {
      const p = el('button', null, nazev);
      p.onclick = () => { m.remove(); vlozPrvky(prvky()); ukazNa(obsahRam(D.prvky)); };
      m.appendChild(p);
    }
    uTlacitka(m, b);
  }

  /* ── samostatné tabule: nepatří chatu, otevřou se z kteréhokoli ────────── */
  function ukazPrepinac() {
    const b = root.querySelector('.tb-prepinac');
    b.textContent = (volna(D.klic) || sdilena(D.klic) ? D.nazev || 'Bez názvu' : 'Tabule tohoto chatu') + ' ▾';
  }
  async function prepni(klic, nazev) {
    const tab = D.tab;
    dokresliHned(); ulozit(); zrusOblast();
    root.querySelectorAll('.tb-edit').forEach((n) => n.blur());
    vybrane = []; clearInterval(cteniT);
    if (klic && nazev) deska(tab, klic).nazev = nazev;
    await otevri(tab, klic);
    if (nazev && !sdilena(klic)) ulozit();
  }
  async function ukazTabule(ev) {
    const b = ev.currentTarget, m = okenko('tb-tabule-menu');
    if (!m) return;
    const volba = (text, klic) => {
      const p = el('button', D.klic === (klic || klicTabu(D.tab)) ? 'on' : null, text);
      p.onclick = () => { m.remove(); prepni(klic); };
      m.appendChild(p);
    };
    volba('Tabule tohoto chatu');
    let sdilene = null;
    try { sdilene = await brana(''); } catch (_) { /* appka na počítači bez brány: sdílet není přes co */ }
    try { for (const t of (await api('tabule-seznam')).tabule) volba(t.nazev, t.klic); } catch (e) { toast(e.message); }
    if (sdilene) {
      for (const t of sdilene.tabule) volba(t.nazev + ' · sdílená', t.id);
      const s = el('button', 'tb-sdilet', sdilena(D.klic) ? 'Kdo tabuli vidí…' : 'Sdílet tuhle tabuli…');
      s.onclick = () => { m.remove(); ukazSdileni(b, sdilene); };
      m.appendChild(s);
    }
    const nova = el('input');
    nova.placeholder = 'Nová tabule: napiš název a Enter';
    nova.maxLength = 80;
    nova.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Escape') m.remove();
      if (e.key !== 'Enter' || !nova.value.trim()) return;
      m.remove();
      prepni('volna-' + Date.now().toString(36), nova.value.trim());
    });
    m.appendChild(nova);
    if (volna(D.klic)) {
      const pryc = el('button', 'tb-menu-pryc', 'Smazat tuhle tabuli');
      pryc.onclick = async () => {
        if (!pryc.dataset.jiste) { pryc.dataset.jiste = '1'; pryc.textContent = 'Opravdu? Klepni znovu'; return; }
        const d = D;
        d.smazana = true;               // rozdělané uložení by ji založilo znovu
        try { await api('tabule', {klic: d.klic, smazat: true}); m.remove(); await prepni(); delete DESKY[d.klic]; }
        catch (e) { d.smazana = false; toast(e.message); }
      };
      m.appendChild(pryc);
    }
    uTlacitka(m, b);
  }

  /* ── sdílené tabule: drží je brána (gateway/tabule_sdilene.py) ─────────── */
  const sdilena = (klic) => String(klic).startsWith('sdil-');
  let pres = false;                 // appka na počítači: před stránkou žádná brána není
  async function brana(dotaz, telo) {
    if (pres) return api('tabule-brana', {dotaz, telo});
    const r = await fetch('/gw/tabule' + dotaz, telo === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(telo)});
    let data;
    try { data = await r.json(); } catch (_) { data = null; }
    // No gateway in front of us: the local hub answers a plain „404“, which brana.js turns into `stara_brana`.
    if (r.status === 404 && (!data || typeof data !== 'object' || data.stara_brana)) { pres = true; return brana(dotaz, telo); }
    if (!r.ok || !data || data.error) throw new Error((data && data.error) || ('HTTP ' + r.status));
    return data;
  }
  const otisky = (prvky) => new Map(prvky.map((p) => [p.id, JSON.stringify(p)]));
  /* What other members sent never carries a file path to read. */
  const odJinych = (prvky) => (prvky || []).map((p) => { const q = {...p}; delete q.soubor; return q; });
  async function obrazekNaBranu(klic, data) {
    if (sdilena(klic)) await brana('', {akce: 'obrazek', id: klic, data});
  }
  async function stahniObrazek(p, klic) {
    if (!p.src) return api('tabule-obr', {soubor: p.soubor});
    if (!sdilena(klic)) return api('tabule-obr?jmeno=' + encodeURIComponent(p.src));
    const r = await brana('?id=' + klic + '&obr=' + encodeURIComponent(p.src));
    api('tabule-obr', {data: r.data}).catch(() => {});      // kopie pro Aladina, ať ho umí otevřít
    return r;
  }
  async function nactiSdilenou(d) {
    const t = await brana('?id=' + d.klic);
    d.nazev = t.nazev; d.verze = t.verze;
    d.prvky = odJinych(t.prvky);
    d.zaklad = otisky(d.prvky);
    return {};
  }
  /* Co udělali ostatní, se promítne do plátna i do historie Zpět — vrácení mé změny nesmaže cizí. */
  function prevezmi(d, t) {
    const nove = otisky(odJinych(t.prvky));
    const mazat = new Set([...d.zaklad.keys()].filter((id) => !nove.has(id)));
    const menit = new Map([...nove].filter(([id, v]) => d.zaklad.get(id) !== v));
    const slouc = (prvky, drzMoje) => {
      const out = prvky.filter((p) => !mazat.has(p.id)).map((p) => {
        if (!menit.has(p.id) || (drzMoje && d.zaklad.get(p.id) !== JSON.stringify(p))) return p;
        return JSON.parse(menit.get(p.id));
      });
      const mam = new Set(out.map((p) => p.id));
      // Co jsem sám smazal a ještě neodeslal, se nevrací.
      for (const [id, v] of menit) if (!mam.has(id) && !d.zaklad.has(id)) out.push(JSON.parse(v));
      return out;
    };
    d.prvky = slouc(d.prvky, true);
    d.zpet = d.zpet.map((s) => JSON.stringify(slouc(JSON.parse(s), false)));
    d.vpred = d.vpred.map((s) => JSON.stringify(slouc(JSON.parse(s), false)));
    d.zaklad = nove; d.verze = t.verze; d.nazev = t.nazev;
  }
  const rozdelano = () => tah || root.querySelector('.tb-edit') || (D && D.kresli);
  async function obnovSdilenou(d) {
    if (d.ptaSe || !d.zaklad || rozdelano()) return;
    d.ptaSe = true;
    try {
      const t = await brana('?id=' + d.klic + '&verze=' + d.verze);
      if (t.prvky && D === d && !rozdelano() && !d.posilaZmeny) { prevezmi(d, t); kresli(); }
    } catch (e) {
      if (/nemáš/.test(e.message) && D === d) { toast('Sdílení téhle tabule skončilo.'); delete DESKY[d.klic]; prepni(); }
    } finally { d.ptaSe = false; }
  }
  async function ulozSdilenou(d) {
    if (!d.zaklad) return;
    if (d.posilaZmeny) { d.znovu = true; return; }
    // A picture still being loaded from disk goes out once it has its name.
    const ted = otisky(d.prvky.filter((p) => p.typ !== 'obrazek' || p.src));
    const zmeny = [...ted].filter(([id, v]) => d.zaklad.get(id) !== v).map(([, v]) => JSON.parse(v));
    const smazane = [...d.zaklad.keys()].filter((id) => !ted.has(id));
    if (!zmeny.length && !smazane.length) return;
    d.posilaZmeny = true;
    try {
      const t = await brana('', {akce: 'ulozit', id: d.klic, zmeny, smazane});
      // Odeslané je teď společný základ; co přibylo mezitím, pošle se příště.
      zmeny.forEach((p) => d.zaklad.set(p.id, JSON.stringify(p)));
      smazane.forEach((id) => d.zaklad.delete(id));
      if (D === d && !rozdelano()) { prevezmi(d, t); kresli(); }
    } catch (e) {
      toast('Tabule se neuložila: ' + e.message);
    } finally {
      d.posilaZmeny = false;
      if (d.znovu) { d.znovu = false; ulozSdilenou(d); }
    }
  }
  function ukazSdileni(tlacitko, sdilene) {
    const m = okenko('tb-sdileni');
    if (!m) return;
    const t = sdilene.tabule.find((x) => x.id === D.klic);
    if (t && !t.spravuje) {
      m.appendChild(el('div', 'tb-menu-p', 'Vidí ji: ' + t.clenove.map((c) => c.name || c.email).join(', ')));
    } else {
      m.appendChild(el('div', 'tb-menu-p', sdilene.lide.length ? 'Komu tabuli nasdílet' : 'V týmu zatím nikdo další není.'));
    }
    const volby = [];
    if (!t || t.spravuje) {
      for (const c of sdilene.lide) {
        const l = el('label', 'tb-menu-volba');
        const cb = el('input');
        cb.type = 'checkbox'; cb.value = c.email;
        cb.checked = !!t && t.clenove.some((x) => x.email === c.email);
        l.append(cb, el('span', null, c.name || c.email));
        volby.push(cb);
        m.appendChild(l);
      }
      const ok = el('button', 'tb-menu-ok', t ? 'Uložit' : 'Nasdílet');
      ok.hidden = !sdilene.lide.length;
      ok.onclick = async () => {
        const emaily = volby.filter((c) => c.checked).map((c) => c.value);
        if (!t && !emaily.length) { toast('Vyber aspoň jednoho člověka.'); return; }
        ok.disabled = true;
        try {
          if (t) await brana('', {akce: 'clenove', id: t.id, emaily});
          else await nasdilej(emaily);
          m.remove();
          toast('Sdílení uloženo. Ostatní tabuli najdou v přepínači nahoře.');
        } catch (e) { toast(e.message); ok.disabled = false; }
      };
      m.appendChild(ok);
    }
    if (t) {
      const tlPryc = (text, vsem) => {
        const pryc = el('button', 'tb-menu-pryc', text);
        pryc.onclick = async () => {
          if (!pryc.dataset.jiste) { pryc.dataset.jiste = '1'; pryc.textContent = 'Opravdu? Klepni znovu'; return; }
          try { await brana('', {akce: 'smazat', id: t.id, vsem}); m.remove(); delete DESKY[t.id]; await prepni(); }
          catch (e) { toast(e.message); }
        };
        m.appendChild(pryc);
      };
      tlPryc(t.muj ? 'Smazat tabuli všem' : 'Odejít z tabule', false);
      if (!t.muj && t.spravuje) tlPryc('Smazat tabuli všem', true);
    }
    uTlacitka(m, tlacitko);
  }
  /* Z tabule chatu nebo samostatné udělá sdílenou: přenesou se prvky i obrázky. */
  async function nasdilej(emaily) {
    const puvodni = D.klic;
    const nazev = volna(puvodni) ? D.nazev : (D.tab && D.tab.title) || 'Tabule';
    const obrazky = D.prvky.filter((p) => p.typ === 'obrazek');
    await Promise.all(obrazky.map(nactiObrazek));
    const t = await brana('', {akce: 'zalozit', nazev, emaily, prvky: D.prvky.filter((p) => p.typ !== 'obrazek' || p.src)});
    for (const p of obrazky) if (OBR[p.src]) await brana('', {akce: 'obrazek', id: t.id, data: OBR[p.src]});
    await prepni(t.id, t.nazev);
    if (volna(puvodni)) { delete DESKY[puvodni]; api('tabule', {klic: puvodni, smazat: true}).catch(() => {}); }
  }

  /* ── export do PNG a odeslání ──────────────────────────────────────────── */
  async function png(oblast) {
    await Promise.all(D.prvky.filter((p) => p.typ === 'obrazek').map(nactiObrazek));
    const vse = D.prvky.filter((p) => !p.skryty);
    const r = oblast || obsahRam(vse);
    const pad = oblast ? 0 : 40;
    const x = r[0] - pad, y = r[1] - pad;
    const w = Math.max(oblast ? 40 : 480, r[2] - r[0] + 2 * pad), h = Math.max(oblast ? 40 : 320, r[3] - r[1] + 2 * pad);
    const skala = Math.min(2, 1600 / w, 1600 / h);
    const s = sv('svg', {xmlns: NS, width: Math.round(w * skala), height: Math.round(h * skala), viewBox: `${x} ${y} ${w} ${h}`});
    s.appendChild(sv('rect', {x, y, width: w, height: h, fill: V.papir}));
    for (const p of vse.slice().sort((a, b) => (b.typ === 'sekce') - (a.typ === 'sekce'))) s.appendChild(prvekSvg(p));
    const data = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(s));
    return new Promise((ok, chyba) => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas');
        c.width = Math.round(w * skala); c.height = Math.round(h * skala);
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        ok({png: c.toDataURL('image/png'), x, y, w, h});
      };
      img.onerror = () => chyba(new Error('Tabuli se nepodařilo vyfotit.'));
      img.src = data;
    });
  }
  function proPopis(prvky, x, y, oblast) {
    return prvky.filter((p) => {
      if (!oblast) return true;
      const r = ram(p);
      return r[0] < oblast[2] && r[2] > oblast[0] && r[1] < oblast[3] && r[3] > oblast[1];
    }).map((p) => {
      const q = JSON.parse(JSON.stringify(p));
      posun(q, -x, -y);
      delete q.id;
      return q;
    });
  }
  /* Pošle zprávu z tabule. `sama` = odchází z hovoru nebo po pauze: rozepsaný text v poli nechá být. */
  let odesila = false;
  async function poslat(poznamka, oblast, sama) {
    if (!D || odesila) return false;
    const d = D, tab = d.tab, pole = root.querySelector('.tb-pozn');
    if (!tab || !tab.composer || !tab.id) { toast('Chat teď neběží, tabuli nemá komu poslat.'); return false; }
    const lidske = JSON.stringify(d.prvky.filter((p) => !p.odClauda));
    const kresba = !!oblast || (lidske !== '[]' && lidske !== d.poslano);
    if (!kresba && !poznamka) {
      toast(lidske === '[]' ? 'Napiš zprávu, nebo něco nakresli.' : 'Tuhle kresbu už Aladin má. Napiš, co s ní.');
      pole.focus();
      return false;
    }
    odesila = true;
    const tl = root.querySelector('.tb-poslat');
    tl.disabled = true;
    try {
      let text = poznamka, f = null;
      if (kresba) {
        f = await png(oblast);
        text = (await api('tabule-poslat', {png: f.png, prvky: proPopis(d.prvky, f.x, f.y, oblast), w: f.w, h: f.h,
          poznamka: (oblast ? 'Otázka k označené části tabule: ' : '') + (poznamka || (oblast ? 'Co si o téhle části myslíš?' : '')),
          navod: !d.poucen, sdilena: sdilena(d.klic)})).text;
      } else if (!d.poucen) text = (await api('tabule-poslat', {poznamka})).text;
      const ok = IO.posli ? IO.posli(tab, text) : false;
      if (ok === false) throw new Error('Zprávu teď nejde odeslat. Vrať se do chatu a zkus to tam.');
      d.poucen = true;
      if (f) {
        // Popis i obrázek mají souřadnice od levého horního rohu výřezu — Claude
        // v nich odpoví, tak se jeho kresba posune zpátky na tabuli.
        d.pocatek = [f.x, f.y];
        if (!oblast) d.poslano = lidske;
      }
      ulozit();
      if (!sama) { pole.value = ''; vyskaPole(); }
      zrusOblast();
      d.posledni = {co: 'premysli', text: 'čte tvou zprávu', at: Date.now()};
      schovejBublinu();
      kresliRail();
      return true;
    } catch (e) {
      toast(e.message || String(e));
      return false;
    } finally {
      odesila = false;
      tl.disabled = false;
    }
  }
  /* Označená část: zůstane vyznačená a dotaz se píše dole do pole. */
  let oblast = null, oblastEl = null;
  function zeptatSeNa(r, ram_) {
    zrusOblast();
    oblast = r; oblastEl = ram_;
    root.querySelector('.tb-oblast').hidden = false;
    root.querySelector('.tb-pozn').focus();
    vyberNastroj('vyber');
  }
  function zrusOblast() {
    if (oblastEl) oblastEl.remove();
    oblast = null; oblastEl = null;
    if (root) root.querySelector('.tb-oblast').hidden = true;
  }
  /* „Poslat sám po pauze“: když člověk přestane kreslit, Claude to dostane. */
  let autoT = null;
  const samo = () => { try { return localStorage.getItem('hub-tabule-auto') === '1'; } catch (_) { return false; } };
  function naplanujAuto() {
    clearTimeout(autoT);
    if (!D || !samo()) return;
    autoT = setTimeout(() => {
      if (!D || tah || root.querySelector('.tb-edit')) return naplanujAuto();
      const lidske = JSON.stringify(D.prvky.filter((p) => !p.odClauda));
      if (lidske !== D.poslano && lidske !== '[]' && !root.querySelector('.tb-pozn').value.trim()) poslat('', null, true);
    }, 4000);
  }
  async function stahnout() {
    try {
      const f = await png();
      const a = el('a');
      a.href = f.png;
      a.download = 'tabule.png';
      document.body.appendChild(a); a.click(); a.remove();
    } catch (e) { toast(e.message); }
  }

  /* ── Claude kreslí: postupné vykreslení s Claudíkem u pera ─────────────── */
  function postava(kdo) {
    const chat = D.tab && (D.tab.chat || D.tab.resume);
    let a = null;
    if (kdo && global.HubPostavy && global.HubPostavy.seznam) {
      const k = String(kdo).toLocaleLowerCase('cs');
      a = (global.HubPostavy.seznam() || []).find((x) => String(x.nazev || '').toLocaleLowerCase('cs') === k) || null;
    }
    if (!a && !kdo && global.HubPostavy && global.HubPostavy.proChat) a = global.HubPostavy.proChat(chat);
    return {jmeno: (a && a.nazev) || kdo || 'Aladin', barva: (a && a.barva) || AGENT_BARVY[kdo] || '#d97757'};
  }
  function claudikSvg(typ) {
    return global.HubCteni && global.HubCteni.claudik ? global.HubCteni.claudik(typ || '') : '';
  }
  function umistiKreslice(wx, wy) {
    if (!kreslicEl) return;
    kreslicEl.dataset.wx = wx; kreslicEl.dataset.wy = wy;
    const [x, y] = naObrazovku(wx, wy);
    kreslicEl.style.transform = `translate(${x}px, ${y}px)`;
  }
  function ukazKreslice(post, popis) {
    kreslicEl.hidden = false;
    kreslicEl.style.setProperty('--kdo', post.barva);
    kreslicEl.querySelector('.tb-kr-jmeno').textContent = post.jmeno;
    kreslicEl.querySelector('.tb-kr-co').textContent = popis;
    kreslicEl.classList.remove('hotovo');
    kreslicEl.classList.add('kresli');
  }
  function schovejKreslice() {
    if (!kreslicEl) return;
    kreslicEl.classList.remove('kresli');
    kreslicEl.classList.add('hotovo');
    clearTimeout(kreslicEl._t);
    kreslicEl._t = setTimeout(() => { if (!D || !D.kresli) kreslicEl.hidden = true; }, 1600);
  }
  const NAZEV = {box: 'rámeček', elipsa: 'elipsu', sipka: 'šipku', cara: 'čáru', text: 'text', listek: 'lísteček', sekce: 'sekci', tabulka: 'tabulku'};
  function popisPrvku(p, celek) {
    if (p.popis) return p.popis;
    const t = p.text ? ' „' + p.text.slice(0, 28) + (p.text.length > 28 ? '…' : '') + '“' : '';
    return (celek ? celek + ' — ' : '') + 'kreslím ' + NAZEV[p.typ] + t;
  }
  function animuj(trvani, krok) {
    return new Promise((ok) => {
      const zac = performance.now();
      const tik = (now) => {
        if (!D || D.preskoc) { krok(1); ok(); return; }
        const t = Math.min(1, (now - zac) / trvani);
        krok(t);
        if (t < 1) requestAnimationFrame(tik); else ok();
      };
      requestAnimationFrame(tik);
    });
  }
  function bodyObrysu(p) {
    if (p.body) return p.body;
    const r = ram(p);
    if (p.typ === 'elipsa') {
      const cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2, rx = (r[2] - r[0]) / 2, ry = (r[3] - r[1]) / 2;
      return Array.from({length: 33}, (_, i) => [cx + rx * Math.cos(-Math.PI / 2 + i * Math.PI / 16), cy + ry * Math.sin(-Math.PI / 2 + i * Math.PI / 16)]);
    }
    const y0 = p.typ === 'sekce' ? p.y : r[1];
    return [[r[0], y0], [r[2], y0], [r[2], r[3]], [r[0], r[3]], [r[0], y0]];
  }
  async function nakresliJeden(p, post, celek) {
    D.prvky.push(p);
    kresli();
    const g = svet.querySelector(`[data-id="${p.id}"]`);
    if (!g) return;
    ukazKreslice(post, popisPrvku(p, celek));
    const obrys = g.querySelector('.tb-obrys');
    const texty = [...g.querySelectorAll('.tb-txt')];
    const hrot = g.querySelector('.tb-hrot');
    texty.forEach((t) => { t.dataset.plny = t.textContent; t.style.opacity = 0; });
    if (hrot) hrot.style.opacity = 0;
    const body = bodyObrysu(p);
    // Pero dojede na začátek.
    const odkud = kreslicEl.dataset.wx ? [+kreslicEl.dataset.wx, +kreslicEl.dataset.wy] : body[0];
    await animuj(350, (t) => umistiKreslice(odkud[0] + (body[0][0] - odkud[0]) * t, odkud[1] + (body[0][1] - odkud[1]) * t));
    if (p.typ === 'listek') {
      g.style.transformOrigin = `${p.x + p.w / 2}px ${p.y + p.h / 2}px`;
      await animuj(260, (t) => { g.style.transform = `scale(${0.6 + 0.4 * t})`; g.style.opacity = t; });
      g.style.transform = '';
    } else if (obrys && obrys.getTotalLength) {
      const L = obrys.getTotalLength() || 1;
      obrys.style.strokeDasharray = L + ' ' + L;
      const vypln = obrys.getAttribute('fill');
      if (vypln && vypln !== 'none') obrys.setAttribute('fill-opacity', 0);
      await animuj(Math.max(350, Math.min(1500, L * 2.2)), (t) => {
        obrys.style.strokeDashoffset = L * (1 - t);
        const b = obrys.getPointAtLength(L * t);
        umistiKreslice(b.x, b.y);
      });
      obrys.style.strokeDasharray = ''; obrys.style.strokeDashoffset = '';
      if (vypln && vypln !== 'none') obrys.removeAttribute('fill-opacity');
    }
    if (hrot) hrot.style.opacity = 1;
    for (const t of texty) {
      const plny = t.dataset.plny;
      const spany = [...t.querySelectorAll('tspan')];
      const radky = spany.map((s) => s.textContent);
      spany.forEach((s) => { s.textContent = ''; });
      t.style.opacity = 1;
      const bb = t.getBBox ? t.getBBox() : {x: 0, y: 0};
      await animuj(Math.max(250, Math.min(1400, plny.length * 35)), (k) => {
        let zbyva = Math.round(plny.length * k);
        spany.forEach((s, i) => { const n = Math.min(radky[i].length, Math.max(0, zbyva)); s.textContent = radky[i].slice(0, n); zbyva -= radky[i].length; });
        const b2 = t.getBBox ? t.getBBox() : bb;
        umistiKreslice(b2.x + b2.width, b2.y + b2.height);
      });
    }
  }
  async function prehrajFrontu() {
    if (!D || D.kresli) return;
    D.kresli = true;
    const d = D;
    while (D === d && d.fronta.length) {
      const z = d.fronta.shift();
      const post = postava(z.kdo);
      if (z.smazat) d.prvky = d.prvky.filter((p) => !p.odClauda);
      const celek = z.popis || '';
      d.posledni = {co: 'pise', text: 'kreslí na tabuli' + (celek ? ': ' + celek : ''), at: Date.now()};
      kresliRail();
      if (bezPohybu() || d.preskoc) {
        d.prvky.push(...z.prvky);
        kresli();
      } else {
        // Ať je vidět, kde se kreslí: pohled se posune na místo kresby.
        ukazNa(obsahRam(z.prvky));
        for (const p of z.prvky) {
          if (D !== d) break;
          await nakresliJeden(p, post, celek);
          await new Promise((ok) => setTimeout(ok, d.preskoc ? 0 : 120));
        }
      }
      if (!d.hotove.includes(z.hash)) d.hotove.push(z.hash);
      ulozit();
    }
    d.kresli = false;
    d.preskoc = false;
    schovejKreslice();
    
  }
  function dokresliHned() { if (D) D.preskoc = true; }
  function ukazNa(r) {
    const s = svg.getBoundingClientRect();
    const [a, b] = naObrazovku(r[0], r[1]), [c, e] = naObrazovku(r[2], r[3]);
    if (a >= 0 && b >= 0 && c <= s.width && e <= s.height) return;
    const z = Math.min(D.view.z, 1.2, Math.max(0.3, Math.min(s.width / (r[2] - r[0] + 120), s.height / (r[3] - r[1] + 120))));
    D.view.z = z;
    D.view.x = s.width / 2 - (r[0] + r[2]) / 2 * z;
    D.view.y = s.height / 2 - (r[1] + r[3]) / 2 * z;
    pohled();
  }
  function prijmiKresbu(blok, kdo, animovat) {
    if (D.hotove.includes(blok.hash) || D.fronta.some((f) => f.hash === blok.hash)) return;
    if ((volna(D.klic) || sdilena(D.klic)) && !animovat) { D.hotove.push(blok.hash); return; }
    const d = blok.data;
    const prvky = (Array.isArray(d.prvky) ? d.prvky : Array.isArray(d.elements) ? d.elements : []).slice(0, 400)
      .map((p) => normalizuj(p, d.kdo || kdo)).filter(Boolean);
    const [ox, oy] = Array.isArray(D.pocatek) ? D.pocatek : [0, 0];
    if (!d.absolutne) prvky.forEach((p) => posun(p, ox, oy));
    const z = {hash: blok.hash, prvky, kdo: d.kdo || kdo || '', popis: String(d.popis || '').slice(0, 120), smazat: !!d.smazat};
    if (!animovat) {
      if (z.smazat) D.prvky = D.prvky.filter((p) => !p.odClauda);
      D.prvky.push(...prvky);
      D.hotove.push(blok.hash);
      return;
    }
    D.fronta.push(z);
  }

  /* ── co Aladin dělá: čtení přepisu ─────────────────────────────────────── */
  function druh(b) {
    const n = b.name || '';
    if (n === 'Read') return ['cte', 'čte', '<path d="M4 5h6a3 3 0 013 3v11a2 2 0 00-2-2H4z"/><path d="M20 5h-6a3 3 0 00-3 3v11a2 2 0 012-2h7z"/>'];
    if (/^(Edit|Write|MultiEdit|NotebookEdit)$/.test(n)) return ['pise', 'píše', '<path d="M4 20h4L19 9l-4-4L4 16z"/>'];
    if (n === 'Bash' || /BashOutput|KillShell/.test(n)) return ['prikaz', 'spouští', '<path d="M4 6l6 6-6 6M12 18h8"/>'];
    if (/^(Grep|Glob)$/.test(n)) return ['hleda', 'hledá', '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>'];
    if (/^Web/.test(n)) return ['web', 'čte web', '<circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c3 3 3 13 0 16M12 4c-3 3-3 13 0 16"/>'];
    if (/^mcp__playwright__|^mcp__pocitac__prohlizec|^mcp__.*browser/.test(n)) return ['prohlizec', 'v prohlížeči', '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18"/>'];
    if (/^mcp__pocitac__(ui_|snimek|otevrit|schranka)/.test(n)) return ['pocitac', 'na počítači', '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'];
    if (n === 'TodoWrite') return ['plan', 'plánuje', '<path d="M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>'];
    return ['jine', 'pracuje', '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>'];
  }
  let cteniT = null, cteniBezi = false;
  async function nactiCteni(prvni) {
    if (!D || cteniBezi) return;
    const d = D, tab = d.tab;
    cteniBezi = true;
    try {
      const chat = tab.chat || tab.resume;
      const q = tab.id && !tab.exited ? 'id=' + encodeURIComponent(tab.id) : chat ? 'chat=' + encodeURIComponent(chat) : '';
      if (!q) return;
      const out = await api('cteni?' + q + '&from=' + d.cteni.next + (d.cteni.src ? '&src=' + encodeURIComponent(d.cteni.src) : ''));
      if (D !== d) return;
      const prvniCteni = !d.cteni.next;
      d.cteni.next = out.next || d.cteni.next;
      d.cteni.src = out.src || d.cteni.src;
      for (const b of out.blocks || []) zpracujBlok(b, !prvniCteni);
      if (prvniCteni) { kresli(); kresliRail(); }
      else kresliRail();
      if (d.fronta.length) prehrajFrontu();
    } catch (_) { /* příště znovu */ } finally {
      cteniBezi = false;
    }
  }
  /* Obrázek z výsledku nástroje (snímek obrazovky, screenshot prohlížeče) — přepis
     ho má, čtení ho vynechává; dotáhne se zvlášť (hub/tabule.py, obrazek_vysledku). */
  function dotahniObrazek(k) {
    if (!D || k.obrazekCeka || k.snimek) return;
    k.obrazekCeka = true;
    const tab = D.tab, chat = tab.chat || tab.resume;
    const q = tab.id && !tab.exited ? 'id=' + encodeURIComponent(tab.id) : 'chat=' + encodeURIComponent(chat || '');
    api('tabule-obrazek?' + q + '&nastroj=' + encodeURIComponent(k.id))
      .then((o) => { k.snimek = o; kresliRail(); }).catch(() => {});
  }
  const NA_OBRAZOVCE = /na obrazovce (\d+),\s*(\d+)/;
  function zpracujBlok(b, zivy) {
    const d = D;
    const ts = Date.now();
    if (b.kind === 'say') {
      for (const blok of bloky(b.text)) prijmiKresbu(blok, '', zivy);
      if (String(b.text || '').trim()) {
        const z = {zprava: true, od: 'aladin', text: String(b.text), at: ts, stav: 'hotovo'};
        d.karty.push(z);
        if (zivy) ukazBublinu(z);
      }
      if (zivy) d.posledni = {co: 'premysli', text: 'píše odpověď', at: ts};
    } else if (b.kind === 'tool') {
      const [cls, sloveso, ik] = druh(b);
      d.karty.push({id: b.id, cls, sloveso, ik, title: b.title || b.name, meta: b.meta || '', stav: 'bezi', at: ts, zivy});
      if (zivy) d.posledni = {co: cls, text: b.title || sloveso, at: ts};
      // Klik z mostu prohlížeče přijde dřív než zápis nástroje do přepisu — dostane jeho popis.
      if (zivy && cls === 'prohlizec' && /klikl/.test(b.title || '')) {
        const br = [...d.karty].reverse().find((x) => x.br && x.br.typ === 'klik' && /^(dvoj)?klik$/.test(x.title) && ts - x.at < 20000);
        if (br) { br.title = b.title; d.karty[d.karty.length - 1].sloucena = true; }   // jedna karta na klik
      }
    } else if (b.kind === 'agent') {
      d.karty.push({id: b.id, cls: 'agent', typ: b.type, title: b.title || b.type, meta: b.type, stav: 'bezi', at: ts, zivy, agent: true});
      if (zivy) d.posledni = {co: 'agent', text: 'pustil agenta ' + (b.title || ''), at: ts};
    } else if (b.kind === 'res' || b.kind === 'task') {
      const k = d.karty.find((x) => x.id === b.id);
      if (k) {
        const naPozadi = b.agent && b.agent.async && b.kind === 'res';
        if (!naPozadi) { k.stav = b.ok === false ? 'chyba' : 'hotovo'; k.konec = ts; }
        const detail = String(b.detail || '');
        if (b.kind === 'res' && !k.agent && /\(obrázek\)/.test(detail)) {
          const m = NA_OBRAZOVCE.exec(detail);
          if (m) k.bod = {x: +m[1], y: +m[2]};          // ui_klik: kam se na obrazovce klikalo
          dotahniObrazek(k);
        }
      }
      if (b.kind === 'res' && !d.karty.some((x) => x.stav === 'bezi' && !x.agent)) {
        if (zivy && d.posledni) d.posledni = {co: 'premysli', text: 'přemýšlí', at: ts};
      }
    } else if (b.kind === 'me') {
      const t = mojeZprava(b);
      if (t) d.karty.push({zprava: true, od: 'ja', text: t, at: ts, stav: 'hotovo'});
      if (zivy) d.posledni = {co: 'premysli', text: 'čte tvou zprávu', at: ts};
    }
    if (d.karty.length > 120) d.karty.splice(0, d.karty.length - 120);
  }
  /* Moje zpráva do rozhovoru: u zprávy z tabule jen to, co člověk napsal — cestu
     k obrázku, popis prvků a návod čte Claude, ne on. */
  function mojeZprava(b) {
    const t = String(b.text || '').trim();
    if (!t || b.tichy || b.prikaz || /^\[hub\] /.test(t)) return '';
    return (/^\[Tabule\] /.test(t) ? t.slice(9).split('\n')[0] : t).slice(0, 1500);
  }
  function zpravaEl(k) {
    if (k._el) return k._el;
    const n = el('div', 'tb-zpr ' + k.od);
    const V_ = global.HubVault;
    let html = '';
    if (k.od === 'aladin' && V_ && V_.render) {
      let t = bezZnacky(k.text);
      if (global.HubHlas && global.HubHlas.bezZnacky) t = global.HubHlas.bezZnacky(t, false);
      try { html = V_.render(t, {resolve: () => '', image: () => '', breaks: true}).html; } catch (_) { /* holý text */ }
    }
    if (html) n.innerHTML = html; else n.textContent = k.text;
    k._el = n;
    return n;
  }
  /* Zavřený rozhovor (telefon): odpověď se ukáže jako bublina nad polem. */
  function ukazBublinu(z) {
    const n = root && root.querySelector('.tb-odpoved');
    if (!n || !root.classList.contains('bez-railu')) return;
    n.querySelector('.tb-odp-tx').replaceChildren(zpravaEl({...z, _el: null}));
    n.hidden = false;
  }
  function schovejBublinu() { const n = root && root.querySelector('.tb-odpoved'); if (n) n.hidden = true; }

  /* ── kliky ve vestavěném prohlížeči (br-akce) ──────────────────────────── */
  function naAkce(msg) {
    if (!D || !D.tab || !D.tab.id) return;
    if (!String(msg.tab || '').endsWith(':' + D.tab.id)) return;
    for (const a of msg.akce || []) {
      if (a.typ !== 'klik' && a.typ !== 'jdi' && a.typ !== 'psani') continue;
      const posl = D.karty[D.karty.length - 1];
      let k = posl && posl.br && posl.br.karta === a.karta && Date.now() - posl.at < 1500 && a.typ === 'psani' && posl.br.typ === 'psani' ? posl : null;
      if (!k) {
        k = {id: 'br' + Date.now() + Math.random(), cls: 'prohlizec', sloveso: 'v prohlížeči', ik: druh({name: 'mcp__playwright__x'})[2],
          title: a.typ === 'klik' ? (a.pocet > 1 ? 'dvojklik' : 'klik') : a.typ === 'jdi' ? 'otevírá ' + String(a.url || '').replace(/^https?:\/\/(www\.)?/, '').slice(0, 60) : 'píše',
          stav: 'hotovo', at: Date.now(), zivy: true, br: {typ: a.typ, karta: a.karta, x: a.x, y: a.y, text: ''}};
        // Klik přebere popis od posledního nástroje prohlížeče („klikl na „Přihlásit““).
        const nastroj = [...D.karty].reverse().find((x) => !x.br && x.cls === 'prohlizec' && Date.now() - x.at < 20000);
        if (a.typ === 'klik' && nastroj && /klikl/.test(nastroj.title) && !nastroj.sloucena) { k.title = nastroj.title; nastroj.sloucena = true; }
        D.karty.push(k);
      }
      if (a.typ === 'psani') { k.br.text = (k.br.text + (a.text || '')).slice(-80); k.title = 'píše „' + k.br.text + '“'; }
      D.posledni = {co: 'prohlizec', text: k.title, at: Date.now()};
      if (a.pred) {
        // Most stránku vyfotil těsně PŘED kliknutím (prohlizec_proxy.uloz_snimek).
        const kd = k;
        api('tabule-snimek?soubor=' + encodeURIComponent(a.pred)).then((s) => { kd.pred = s; kresliRail(); }).catch(() => {});
      }
      if (a.karta) {
        const kd = k;
        clearTimeout(kd._t);
        // Snímek PO akci; během načítání nové stránky Chromium snímek odmítne — zkusí se znovu.
        const vyfot = (pokus) => api('tabule-snimek?karta=' + encodeURIComponent(a.karta))
          .then((s) => { kd.snimek = s; kresliRail(); })
          .catch(() => { if (pokus < 3) kd._t = setTimeout(() => vyfot(pokus + 1), 1500); });
        kd._t = setTimeout(() => vyfot(1), a.typ === 'jdi' ? 1600 : 700);
      }
    }
    kresliRail();
  }

  /* ── podagenti: vlastní dráhy s jejich kroky (/api/cteni-agenti) ──────── */
  let agentiBezi = false, agentiAt = 0;
  async function nactiAgenty() {
    if (!D || agentiBezi || !D.karty.some((k) => k.agent)) return;
    const vsichniHotovi = D.karty.filter((k) => k.agent).every((k) => k.stav !== 'bezi');
    if (vsichniHotovi && D.agentiHotovo && Date.now() - agentiAt < 30000) return;
    const d = D, tab = d.tab, chat = tab.chat || tab.resume;
    const q = tab.id && !tab.exited ? 'id=' + encodeURIComponent(tab.id) : chat ? 'chat=' + encodeURIComponent(chat) : '';
    if (!q) return;
    agentiBezi = true;
    try {
      const out = await api('cteni-agenti?' + q);
      if (D !== d) return;
      agentiAt = Date.now();
      d.agentiHotovo = vsichniHotovi;
      for (const a of out.agents || []) {
        const k = d.karty.find((x) => x.agent && x.id === a.id);
        if (!k) continue;
        k.kroky = k.kroky || [];
        for (const krok of a.last || []) {
          if (!k.kroky.some((x) => x.ts === krok.ts && x.title === krok.title)) k.kroky.push(krok);
        }
        if (k.kroky.length > 30) k.kroky.splice(0, k.kroky.length - 30);
        k.nastroju = a.tools || 0;
        k.textAgenta = a.text || '';
        if (a.konec && k.stav === 'bezi') { k.stav = 'hotovo'; k.konec = Date.now(); }
      }
      kresliRail();
    } catch (_) { /* příště */ } finally {
      agentiBezi = false;
    }
  }

  /* ── panel „Co Aladin dělá“ ────────────────────────────────────────────── */
  function obrazekSeZnackou(s, bod, popis) {
    const sn = el('figure', 'tb-snimek');
    const img = el('img');
    img.alt = popis;
    img.addEventListener('load', () => {
      // Obrázek změnil výšku seznamu — kdo byl dole, zůstane dole.
      const sez = railEl && railEl.querySelector('.tb-karty');
      if (sez && D && D.railDole !== false) sez.scrollTop = sez.scrollHeight;
    });
    img.src = s.img;
    sn.appendChild(img);
    if (bod) {
      const m = el('span', 'tb-klik');
      const umisti = () => {
        const w = s.w || img.naturalWidth, h = s.h || img.naturalHeight;
        if (!w || !h) return;
        m.style.left = (100 * bod.x / w) + '%';
        m.style.top = (100 * bod.y / h) + '%';
      };
      if (s.w) umisti(); else img.addEventListener('load', umisti);
      sn.appendChild(m);
    }
    sn.appendChild(el('figcaption', '', popis));
    sn.onclick = () => sn.classList.toggle('velky');
    return sn;
  }
  function kartaEl(k) {
    const sig = [k.stav, k.title, !!k.pred, !!(k.snimek && k.snimek.img)].join('|');
    if (k._el && k._sig === sig) return k._el;
    const c = el('div', 'tb-karta ' + k.cls + ' ' + k.stav + (k._el ? ' bez-letu' : ''));
    const ik = el('span', 'tb-k-ik');
    ik.innerHTML = ikona(k.ik || '');
    const tx = el('div', 'tb-k-tx');
    tx.appendChild(el('div', 'tb-k-sl', k.sloveso + (k.stav === 'bezi' ? '…' : '')));
    tx.appendChild(el('div', 'tb-k-co', k.title));
    c.append(ik, tx);
    const bodBr = k.br && k.br.typ === 'klik' ? {x: k.br.x, y: k.br.y} : null;
    if (k.pred && k.pred.img || k.snimek && k.snimek.img) {
      const obr = el('div', 'tb-obrazky' + (k.pred && k.snimek ? ' dva' : ''));
      if (k.pred && k.pred.img) obr.appendChild(obrazekSeZnackou(k.pred, bodBr, 'před kliknutím'));
      if (k.snimek && k.snimek.img) {
        obr.appendChild(obrazekSeZnackou(k.snimek, k.pred ? null : (bodBr || k.bod),
          k.br ? (k.br.typ === 'klik' ? 'po kliknutí' : 'stránka') : k.cls === 'pocitac' ? 'obrazovka' : 'snímek'));
      }
      c.appendChild(obr);
    }
    k._el = c; k._sig = sig;
    return c;
  }
  function drahaEl(k) {
    const sig = [k.stav, k.title, (k.kroky || []).length, k.nastroju || 0].join('|');
    if (k._el && k._sig === sig) return k._el;
    const ted = Date.now();
    const d = el('div', 'tb-draha ' + k.stav + (k.zivy && k.stav !== 'bezi' && ted - (k.konec || 0) < 4000 ? ' prave' : ''));
    d.style.setProperty('--kdo', AGENT_BARVY[k.typ] || '#64748b');
    const hl = el('div', 'tb-dr-hlava');
    const f = el('div', 'tb-fig-svg');
    f.innerHTML = claudikSvg(k.typ);
    const jm = el('div', 'tb-dr-jm');
    jm.appendChild(el('b', '', k.title || k.typ));
    jm.appendChild(el('span', '', (k.typ || 'agent') + ' · ' + (k.stav === 'bezi' ? 'pracuje' : k.stav === 'chyba' ? 'chyba' : 'hotovo') +
      (k.nastroju ? ' · ' + k.nastroju + ' krok' + (k.nastroju === 1 ? '' : k.nastroju < 5 ? 'y' : 'ů') : '')));
    hl.append(f, jm);
    d.appendChild(hl);
    const kroky = el('div', 'tb-dr-kroky');
    for (const krok of (k.kroky || []).slice(-8)) {
      const [cls, sloveso, ik] = druh(krok);
      const r = el('div', 'tb-krok ' + cls);
      const i = el('span', 'tb-k-ik');
      i.innerHTML = ikona(ik);
      const t = el('span', 'tb-krok-t', krok.title || sloveso);
      t.title = krok.title || '';
      r.append(i, t);
      kroky.appendChild(r);
    }
    if (!(k.kroky || []).length) kroky.appendChild(el('div', 'tb-nic', k.stav === 'bezi' ? 'začíná…' : 'bez kroků'));
    d.appendChild(kroky);
    k._el = d; k._sig = sig;
    requestAnimationFrame(() => { kroky.scrollTop = kroky.scrollHeight; });
    return d;
  }
  function kresliRail() {
    if (!railEl || !D) return;
    const d = D;
    const scena = railEl.querySelector('.tb-scena');
    const ted = Date.now();
    const p = d.posledni && ted - d.posledni.at < 25000 ? d.posledni : null;
    const post = postava('');
    scena.style.setProperty('--kdo', post.barva);
    scena.className = 'tb-scena ' + (p ? 'co-' + p.co : 'co-klid');
    scena.querySelector('.tb-sc-jmeno').textContent = post.jmeno;
    scena.querySelector('.tb-sc-co').textContent = p ? p.text : 'teď nic nedělá';
    // Podagenti: každý vlastní dráha (sloupec) s postavičkou a kroky.
    const tlupa = railEl.querySelector('.tb-tlupa');
    const agenti = d.karty.filter((k) => k.agent).slice(-8).reverse();     // nejnovější vlevo
    tlupa.hidden = !agenti.length;
    const nove = agenti.map(drahaEl);
    if (nove.length !== tlupa.children.length || nove.some((n, i) => tlupa.children[i] !== n)) tlupa.replaceChildren(...nove);
    // Karty nástrojů.
    const seznam = railEl.querySelector('.tb-karty');
    if (!seznam.dataset.hlida) {
      seznam.dataset.hlida = '1';
      seznam.addEventListener('scroll', () => { if (D) D.railDole = seznam.scrollHeight - seznam.scrollTop - seznam.clientHeight < 60; });
    }
    const dole = d.railDole !== false;
    const posl = d.karty.filter((k) => !k.agent && !k.sloucena).slice(-60);
    const karty = posl.length ? posl.map((k) => (k.zprava ? zpravaEl(k) : kartaEl(k)))
      : [el('div', 'tb-nic', 'Tady uvidíš rozhovor a co Aladin právě dělá.')];
    const cekaNaMe = root.querySelector('.tb-ceka');
    cekaNaMe.hidden = !(d.tab && d.tab.ceka);
    if (karty.length !== seznam.children.length || karty.some((n, i) => seznam.children[i] !== n)) seznam.replaceChildren(...karty);
    if (dole) seznam.scrollTop = seznam.scrollHeight;
  }

  /* ── okno tabule ───────────────────────────────────────────────────────── */
  function postav() {
    root = el('div', 'tb');
    root.hidden = true;
    root.innerHTML =
      '<div class="tb-hlava"><div class="tb-nazev"><b>Tabule</b><span class="tb-chat"></span></div><button class="tb-btn tb-prepinac" title="Přepnout na jinou tabuli nebo založit novou"></button>' +
      '<div class="tb-hl-akce"><button class="tb-btn tb-vz-prep" title="Barva plátna, tvary a jak má Aladin kreslit" aria-expanded="false">Vzhled</button>' +
      '<button class="tb-btn tb-rail-prep" title="Rozhovor a co Aladin dělá">Rozhovor</button>' +
      '<button class="tb-btn tb-export" title="Stáhnout tabuli jako PNG">PNG</button>' +
      '<button class="tb-x" title="Zavřít (Esc)" aria-label="Zavřít">×</button></div></div>' +
      '<div class="tb-telo"><div class="tb-plocha">' +
      '<div class="tb-nastroje" role="toolbar"></div>' +
      '<div class="tb-prazdno">Kresli, lep lístečky, nebo rovnou piš. Zpráva jde do pole dole a Aladin umí odpovědět i kresbou.</div>' +
      '<div class="tb-kreslic" hidden><div class="tb-kr-fig"></div><svg class="tb-kr-pero" viewBox="0 0 24 24" width="16" height="16">' +
      '<path d="M3 21l3-1 12-12-2-2L4 18z" fill="currentColor"/></svg>' +
      '<div class="tb-kr-bublina"><b class="tb-kr-jmeno"></b> <span class="tb-kr-co"></span></div></div>' +
      '<div class="tb-dole"><div class="tb-odpoved" hidden><div class="tb-odp-tx"></div>' +
      '<button class="tb-odp-x" title="Schovat" aria-label="Schovat odpověď">×</button></div>' +
      '<button class="tb-ceka" hidden>Aladin čeká na tvoji volbu. Otevřít chat</button>' +
      '<div class="tb-pole"><button class="tb-oblast" hidden title="Zrušit označení">Označená část <span aria-hidden="true">×</span></button>' +
      '<textarea class="tb-pozn" rows="1" placeholder="Napiš Aladinovi…" aria-label="Zpráva Aladinovi" maxlength="4000"></textarea>' +
      '<button class="composer-hovor tb-hovor" title="Hovor s Aladinem: mluv, po pauze se to pošle a odpověď se přečte" aria-label="Hovor s Aladinem" hidden><svg class="ico"><use href="#i-hovor"/></svg></button>' +
      '<button class="composer-mic tb-mic" title="Diktovat: klikni, mluv, klikni znovu" aria-label="Diktovat" hidden><svg class="ico"><use href="#i-mic"/></svg></button>' +
      '<button class="tb-mic-zap" title="Zapnout diktování a hovor" aria-label="Zapnout diktování a hovor" hidden><svg class="ico"><use href="#i-mic"/></svg></button>' +
      '<button class="tb-poslat" title="Poslat (Enter)" aria-label="Poslat"><svg class="ico"><use href="#i-up"/></svg></button></div></div>' +
      '</div><aside class="tb-rail"><div class="tb-rail-h">Rozhovor</div>' +
      '<div class="tb-scena co-klid"><div class="tb-sc-fig"></div><div class="tb-sc-tx"><b class="tb-sc-jmeno">Aladin</b>' +
      '<span class="tb-sc-co"></span></div><div class="tb-sc-rekv"><i></i><i></i><i></i></div></div>' +
      '<div class="tb-tlupa" hidden></div><div class="tb-karty"></div></aside></div>';
    document.body.appendChild(root);

    const lista = root.querySelector('.tb-nastroje');
    for (const [id, title, , path] of NASTROJE) {
      const b = el('button', 'tb-n');
      b.title = title;
      b.setAttribute('aria-label', title);
      b.innerHTML = ikona(path);
      b.onclick = () => vyberNastroj(id);
      tlacitka[id] = b;
      lista.appendChild(b);
    }
    lista.appendChild(el('span', 'tb-odd'));
    for (const c of BARVY) {
      const b = el('button', 'tb-barva');
      b.style.setProperty('--c', c);
      b.title = 'Barva';
      b.onclick = () => { barva = c; lista.querySelectorAll('.tb-barva').forEach((x) => x.classList.toggle('on', x === b));
        const vyb = D ? vybranePrvky() : [];
        if (vyb.length) zmena(() => { for (const p of vyb) p.barva = p.typ === 'listek' ? LISTKY[BARVY.indexOf(c) % LISTKY.length] : c; }); };
      if (c === barva) b.classList.add('on');
      lista.appendChild(b);
    }
    lista.appendChild(el('span', 'tb-odd'));
    const soubor = el('input');
    soubor.type = 'file'; soubor.accept = 'image/*'; soubor.multiple = true; soubor.hidden = true;
    soubor.onchange = () => { vlozSoubory([...soubor.files]); soubor.value = ''; };
    root.appendChild(soubor);
    const akce = [['Vložit obrázek (nebo Ctrl+V, nebo přetáhni)', '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="M4 18l5-5 4 4 3-3 4 4"/>', () => soubor.click()],
      ['Duplikovat vybrané (Ctrl+D)', '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 00-1-1H5a1 1 0 00-1 1v10a1 1 0 001 1h3"/>', () => duplikuj()],
      ['Šablony', '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/>', (ev) => ukazSablony(ev)],
      ['Zpět (Ctrl+Z)', '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>', () => zpet()],
      ['Znovu (Ctrl+Shift+Z)', '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 000 12h3"/>', () => vpred()],
      ['Smazat vše', '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>', () => {
        if (!D.prvky.length) return;
        zmena(() => { D.prvky = []; });
        toast('Tabule je prázdná. Ctrl+Z ji vrátí.');
      }]];
    for (const [title, path, fn] of akce) {
      const b = el('button', 'tb-n');
      b.title = title; b.setAttribute('aria-label', title);
      b.innerHTML = ikona(path);
      b.onclick = fn;
      lista.appendChild(b);
    }

    svg = sv('svg', {class: 'tb-svg'});
    const kam = sv('g');
    svet = sv('g');
    vrstvaVyber = sv('g');
    kam.append(svet, vrstvaVyber);
    svg.appendChild(kam);
    root.querySelector('.tb-plocha').prepend(svg);
    kreslicEl = root.querySelector('.tb-kreslic');
    railEl = root.querySelector('.tb-rail');

    svg.addEventListener('pointerdown', onDown);
    svg.addEventListener('pointermove', onMove);
    svg.addEventListener('pointerup', onUp);
    svg.addEventListener('pointercancel', onUp);
    // Dvojklik: do tvaru se píše, na prázdném místě vznikne text.
    svg.addEventListener('dblclick', (ev) => {
      const p = prvekPod(ev);
      if (p && p.typ !== 'cara' && p.typ !== 'tabulka') upravText(p);
      else if (!p && nastroj === 'vyber') {
        const [x, y] = naSvet(ev);
        const novy = {id: nid(), typ: 'text', x, y: y - 12, vel: 20, text: '', barva};
        zmena(() => D.prvky.push(novy));
        upravText(novy, true);
      }
    });
    svg.addEventListener('wheel', (ev) => {
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      if (ev.ctrlKey || ev.metaKey) zoom(Math.exp(-ev.deltaY * 0.01), ev.clientX - r.left, ev.clientY - r.top);
      else { D.view.x -= ev.deltaX; D.view.y -= ev.deltaY; pohled(); }
      ulozit();
    }, {passive: false});
    root.querySelector('.tb-x').onclick = zavri;
    root.querySelector('.tb-prepinac').onclick = ukazTabule;
    const pole = root.querySelector('.tb-pozn');
    root.querySelector('.tb-poslat').onclick = () => poslat(pole.value.trim(), oblast);
    root.querySelector('.tb-oblast').onclick = zrusOblast;
    root.querySelector('.tb-odp-x').onclick = schovejBublinu;
    root.querySelector('.tb-ceka').onclick = zavri;
    pole.addEventListener('input', vyskaPole);
    pole.addEventListener('keydown', (ev) => {
      ev.stopPropagation();
      if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); poslat(pole.value.trim(), oblast); }
      else if (ev.key === 'Escape' && !hlasBezi()) { ev.preventDefault(); if (oblast) zrusOblast(); else if (pole.value) pole.blur(); else zavri(); }
    });
    pripojHlas(pole);
    root.querySelector('.tb-export').onclick = stahnout;
    root.querySelector('.tb-vz-prep').onclick = (ev) => {
      const stary = root.querySelector('.tb-vz-okno');
      ev.currentTarget.setAttribute('aria-expanded', !stary);
      if (stary) { stary.remove(); return; }
      const okno = el('div', 'tb-vz-okno');
      okno.appendChild(vzhledEl());
      root.querySelector('.tb-plocha').appendChild(okno);
    };
    svg.addEventListener('pointerdown', (ev) => {
      const okno = root.querySelector('.tb-vz-okno');
      if (okno) { ev.stopImmediatePropagation(); okno.remove(); root.querySelector('.tb-vz-prep').setAttribute('aria-expanded', 'false'); }
    }, true);
    root.querySelector('.tb-rail-prep').onclick = () => { root.classList.toggle('bez-railu'); schovejBublinu(); kresliRail(); };
    root.querySelector('.tb-sc-fig').innerHTML = claudikSvg('');
    kreslicEl.querySelector('.tb-kr-fig').innerHTML = claudikSvg('');
    if (global.matchMedia && global.matchMedia('(max-width: 760px)').matches) root.classList.add('bez-railu');

    document.addEventListener('keydown', (ev) => {
      if (!D || root.hidden) return;
      const t = ev.target;
      const vPoli = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
      const ctrl = (ev.ctrlKey || ev.metaKey) && !ev.altKey ? ev.key.toLowerCase() : '';
      if (ctrl === 'v') { cekejNaVlozeni(vPoli); return; }
      if (vPoli) return;
      if (ctrl === 'c' || ctrl === 'x') { kopiruj(ctrl === 'x'); return; }
      if (ev.key === 'Escape') { if (hlasBezi()) return; if (tah) tah = null; else if (oblast) zrusOblast(); else zavri(); ev.preventDefault(); return; }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') { ev.preventDefault(); if (ev.shiftKey) vpred(); else zpet(); return; }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'y') { ev.preventDefault(); vpred(); return; }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'd') { ev.preventDefault(); duplikuj(); return; }
      if (ctrl === 'a') { ev.preventDefault(); vyberNastroj('vyber'); vybrane = D.prvky.map((p) => p.id); kresliVyber(); return; }
      if ((ev.key === 'Delete' || ev.key === 'Backspace') && vybrane.length) {
        ev.preventDefault();
        zmena(() => { D.prvky = D.prvky.filter((p) => !vybrane.includes(p.id)); vybrane = []; });
        return;
      }
      if (ev.key === ' ') { mezernik = true; ev.preventDefault(); return; }
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey) {
        const n = NASTROJE.find((x) => 'Key' + x[2].toUpperCase() === ev.code);
        if (n) { vyberNastroj(n[0]); ev.preventDefault(); }
        return;
      }
      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.key === 'Enter' && t && t.tagName === 'BUTTON') return;      // tlačítko si Enter zpracuje samo
      const p = jedenVybrany();
      const jdePsat = p && p.typ !== 'cara' && p.typ !== 'tabulka';
      if (ev.key === 'Enter') { if (jdePsat) { ev.preventDefault(); upravText(p); } return; }
      if (ev.key.length !== 1) return;
      // Písmeno píše: do vybraného tvaru, jinak do zprávy (znak doputuje do pole, které dostalo zaměření).
      if (jdePsat) { ev.preventDefault(); const ta = upravText(p); ta.value += ev.key; ta.focus(); } else pole.focus();
    }, true);
    document.addEventListener('keyup', (ev) => { if (ev.key === ' ') mezernik = false; });
    global.addEventListener('resize', () => { if (D && !root.hidden) pohled(); });
    pripojSchranku();
  }
  function vyskaPole() {
    const p = root.querySelector('.tb-pozn');
    p.style.height = 'auto';
    p.style.height = Math.min(140, p.scrollHeight) + 'px';
  }

  /* ── hlas: diktování a hovor (hlas.js) ─────────────────────────────────── */
  let mamHlas = false;
  const hlasBezi = () => !!root.querySelector('.tb-mic.rec, .tb-hovor.on');
  /* Diktuje se tam, kde člověk zrovna píše: do otevřeného lístečku, jinak do zprávy. */
  function pripojHlas(pole) {
    const H = global.HubHlas, micB = root.querySelector('.tb-mic'), hov = root.querySelector('.tb-hovor'), zap = root.querySelector('.tb-mic-zap');
    if (!H) return;
    let cil = pole;
    const zivy = () => (cil.isConnected ? cil : pole);
    for (const b of [micB, hov]) b.addEventListener('mousedown', (ev) => ev.preventDefault());   // otevřený text se nezavře
    micB.addEventListener('click', () => {
      if (micB.classList.contains('rec')) return;
      cil = root.querySelector('.tb-edit') || pole;
      if (cil !== pole) cil._diktuje = true;
    }, true);
    const vstup = {
      get placeholder() { return zivy().placeholder; }, set placeholder(t) { zivy().placeholder = t; },
      get value() { return zivy().value; }, set value(t) { zivy().value = t; },
      dispatchEvent: (e) => zivy().dispatchEvent(e), focus: () => zivy().focus(),
      setSelectionRange: (a, b) => zivy().setSelectionRange(a, b),
    };
    H.mic(micB, vstup, {notice: toast, zapnout: false});
    // Konec nahrávání i přepisu: text se zase smí zavřít kliknutím jinam.
    new MutationObserver(() => {
      if (!micB.classList.contains('rec') && !micB.classList.contains('busy') && cil !== pole) cil._diktuje = false;
    }).observe(micB, {attributes: true, attributeFilter: ['class']});
    H.hovor(hov, pole, {notice: toast, odeslat: (t) => poslat(t, oblast, true), pracuje: () => !!(D && D.tab && D.tab.pracuje)});
    H.ready().then((ok) => { mamHlas = !!ok; zap.hidden = !!ok || !IO.nastaveni; }).catch(() => {});
    zap.onclick = () => { zavri(); IO.nastaveni('hlas'); };
  }
  function vyberNastroj(id) {
    nastroj = id;
    for (const k in tlacitka) tlacitka[k].classList.toggle('on', k === id);
    svg.dataset.nastroj = id;
    if (id !== 'vyber') { vybrane = []; if (D) kresliVyber(); }
  }

  async function otevri(tab, klic) {
    if (!tab) return;
    if (!root) postav();
    const d = deska(tab, klic);
    if (!d) { toast('Tenhle tab nemá chat, ke kterému by tabule patřila.'); return; }
    D = d;
    root.hidden = false;
    document.body.classList.add('ma-tabuli');
    root.querySelector('.tb-chat').textContent = tab.title ? ' · ' + tab.title : '';
    vyberNastroj(nastroj);
    pouzijVzhled();
    nactiVzhled().then(() => { if (D === d) pouzijVzhled(); });
    if (!d.nacteno) {
      d.nacteno = true;
      try {
        const s = sdilena(d.klic) ? await nactiSdilenou(d) : (await api('tabule?klic=' + encodeURIComponent(d.klic))).data || {};
        if (Array.isArray(s.prvky) && !d.prvky.length) d.prvky = s.prvky;
        if (Array.isArray(s.hotove)) d.hotove = s.hotove;
        if (s.poucen) d.poucen = true;
        if (s.nazev) d.nazev = String(s.nazev);
        if (Array.isArray(s.pocatek)) d.pocatek = s.pocatek;
        if (s.view && Number.isFinite(s.view.z)) d.view = s.view;
      } catch (e) { if (sdilena(d.klic)) { d.nacteno = false; toast(e.message); } /* jinak nová tabule */ }
      if (D !== d) return;
    }
    kresli();
    // A new member has no saved view; bring what others drew onto the screen (phones).
    if (sdilena(d.klic) && d.prvky.length) ukazNa(obsahRam(d.prvky));
    kresliRail();
    ukazPrepinac();
    // Na počítači se dá hned psát; na telefonu by vyjela klávesnice přes plátno.
    if (!global.matchMedia || global.matchMedia('(hover: hover) and (pointer: fine)').matches) root.querySelector('.tb-pozn').focus();
    nactiCteni(true);
    clearInterval(cteniT);
    sleduj(true);
    let tik = 0;
    cteniT = setInterval(() => {
      if (!D || root.hidden || document.hidden) return;
      tik++;
      nactiCteni(false);
      if (tik % 2 === 0) nactiAgenty();
      if (tik % 4 === 0) sleduj(true);
      if (sdilena(D.klic)) obnovSdilenou(D);
      kresliRail();
    }, 1500);
  }
  /* Most prohlížeče fotí stránku i PŘED kliknutím, jen když se tabule dívá (hub/tabule.py, sleduj). */
  function sleduj(on) {
    if (D && D.tab && D.tab.id) api('tabule-sleduj', {id: D.tab.id, on}).catch(() => {});
  }
  function zavri() {
    if (!root) return;
    const hov = root.querySelector('.tb-hovor.on');
    if (hov) hov.click();
    zrusOblast();
    schovejBublinu();
    if (D) { dokresliHned(); ulozit(); sleduj(false); }
    root.hidden = true;
    document.body.classList.remove('ma-tabuli');
    clearInterval(cteniT);
    D = null;
  }

  /* Tlačítko v horní liště (na počítači) — u chatu, na který se kouká. */
  function tlacitkoNahore() {
    const kam = document.getElementById('btn-settings');
    if (!kam || document.getElementById('btn-tabule')) return;
    const b = el('button', 'iconbtn topbar-tabule');
    b.id = 'btn-tabule';
    b.title = 'Tabule — kresli Aladinovi a sleduj, co dělá';
    b.setAttribute('aria-label', 'Tabule');
    b.innerHTML = ikona('<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M7 21l2-4M17 21l-2-4M7 13l3-3 3 2 4-4"/>')
      .replace('width="18" height="18"', 'class="ico"');
    b.onclick = () => { const t = IO.aktivni && IO.aktivni(); if (t) otevri(t); else toast('Otevři nejdřív chat.'); };
    kam.parentNode.insertBefore(b, kam);
    if (global.HubRozlozeni) global.HubRozlozeni.aplikuj();      // může mít svoje místo
  }

  global.HubTabule = {
    install(io) { IO = io || {}; tlacitkoNahore(); },
    otevri, zavri, naAkce, bezZnacky, vzhledEl,
    otevreno: () => !!(D && root && !root.hidden),
    _bloky: bloky, _normalizuj: normalizuj, _d: () => D,     // zkoušky
  };
})(window);
