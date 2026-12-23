/* Rozložení okna — přeskládání bloků (hub/rozlozeni.py, /api/rozlozeni).
 *
 * Okno má tři sloupce (chaty, chat, pravý panel) a horní lištu. V režimu úprav
 * (`uprav()`, tlačítko Rozložení v panelu vpravo a Nastavení → Vzhled)
 * jde sloupce prohodit, lištu dát dolů a bloky pravého panelu přetáhnout do
 * kteréhokoli sloupce, změnit jim velikost nebo je schovat. Tlačítka z lišty
 * a z nabídky nad chaty jdou přeskládat, přetáhnout z jednoho do druhého a odložit.
 *
 * Dokud si to nikdo nezmění (`N === null`), nic se tu neděje a okno skládá CSS
 * jako dřív. Se změnou dostane <body> třídu `rz`: Průběh se z #prehled rozdělí
 * do přihrádek `.rz-slot` a ty se i se sekcemi `.pvp-sekce` rozmístí do zón.
 * Sidebar, .main ani #actionbar se v DOM nestěhují (telefon, zoom a prohlížeč
 * s nimi počítají); místo nad a pod nimi dělá okraj podle výšky zóny.
 *
 * Šířky sloupců dál drží panely.js zvlášť pro každé zařízení. Na telefonu
 * (≤ 820 px) se nepoužívá nic z toho.
 */
'use strict';

(function (global) {
  const UZKE = window.matchMedia('(max-width: 820px)');
  const LS = 'hub-rozlozeni';
  const PRUBEH = {ukol: 'Úkol', postup: 'Postup', agenti: 'Agenti', pozadi: 'Na pozadí', soubory: 'Soubory',
                  poznamky: 'Poznámky', sdileni: 'Sdílení', prenos: 'Přenos', ostatni: 'Další'};
  const SEKCE = {akce: 'Rychlé akce', stopky: 'Stopky'};
  const PODLE_NAZVU = {'Úkol': 'ukol', 'Postup': 'postup', 'Kroky': 'postup', 'Agenti': 'agenti', 'Claudíci': 'agenti',
                       'Na pozadí': 'pozadi', 'Soubory': 'soubory', 'Poznámky': 'poznamky', 'Sdílení': 'sdileni', 'Přenos': 'prenos'};
  // Tlačítka lišty a nabídky: id prvku, název, kam patří. Pořadí tady = výchozí pořadí.
  const TLAC = {
    zvonek: ['btn-zvonek', 'Oznámení', 'lista'], obnovit: ['btn-refresh', 'Obnovit', 'lista'],
    motiv: ['btn-theme', 'Světlý / tmavý', 'lista'], stazeni: ['btn-stazeni', 'Stažení', 'lista'],
    nahravani: ['btn-nahravat', 'Nahrát obrazovku', 'lista'], statistiky: ['btn-stats', 'Statistiky', 'lista'], tabule: ['btn-tabule', 'Tabule', 'lista'],
    nastaveni: ['btn-settings', 'Nastavení', 'lista'], chyba: ['btn-verxee', 'Chyba a Návrh', 'lista'],
    novy: ['btn-drawer-new', 'Nový chat', 'menu'], firma: ['btn-drawer-firma', 'Firemní chat', 'menu'],
    hledat: ['nav-hledat', 'Hledat', 'menu'], projekty: ['nav-projekty', 'Projekty', 'menu'],
    agenti: ['nav-agenti', 'Agenti', 'menu'], obsidian: ['btn-brain', 'Obsidian', 'menu'],
    prizpusobit: ['nav-customize', 'Přizpůsobit', 'menu'], terminal: ['nav-terminal', 'Terminál', 'menu']};
  const KAMY = ['lista', 'menu'];
  const ZONY = ['levy_nad', 'levy_pod', 'hlavni_nad', 'hlavni_pod', 'pravy'];
  const VYSKA = [80, 900], SIRKA = [160, 1600];

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const kopie = (x) => (x ? JSON.parse(JSON.stringify(x)) : null);
  const layout = () => document.querySelector('.layout');
  const hlavni = {levy: () => document.querySelector('.layout > .sidebar'),
                  hlavni: () => document.querySelector('.layout > .main'), pravy: () => $('actionbar')};

  let io = null;
  let N = null;                    // uložené rozložení, null = výchozí
  let uprava = null;               // běžící režim úprav
  const sloty = {};                // přihrádky Průběhu
  const zony = {};                 // zóny nad / pod chaty a chatem
  let hlidac = null;               // ResizeObserver zón a sloupců

  try { N = JSON.parse(localStorage.getItem(LS) || 'null'); } catch (_) { /* soukromé okno */ }
  if (N && !(N.zony && Array.isArray(N.sloupce) && N.rozmery && Array.isArray(N.skryte))) N = null;

  const aktivni = () => !!(N || uprava) && !UZKE.matches;
  const pvp = (id) => document.querySelector('.pvp-sekce[data-sekce="' + CSS.escape(id) + '"]');
  const nazev = (id) => PRUBEH[id] || SEKCE[id] ||
    ((pvp(id) && pvp(id).querySelector('.barlabel')) || {}).textContent || 'Plugin';

  /* Všechny bloky, které teď existují: Průběh, sekce a sekce pluginů. */
  function znameBloky() {
    const P = global.HubPravyPanel;
    const poradi = P ? P.nastaveni.sekce.slice() : ['prehled', 'akce', 'stopky'];
    for (const w of document.querySelectorAll('.pvp-sekce')) if (!poradi.includes(w.dataset.sekce)) poradi.push(w.dataset.sekce);
    const out = [];
    for (const s of poradi) {
      if (s === 'prehled') out.push(...Object.keys(PRUBEH));
      else if (pvp(s)) out.push(s);
    }
    return out;
  }
  function vychozi() {
    return {lista: 'nahore', sloupce: ['levy', 'hlavni', 'pravy'],
            zony: {levy_nad: [], levy_pod: [], hlavni_nad: [], hlavni_pod: [], pravy: znameBloky()},
            rozmery: {}, skryte: [],
            tlacitka: {lista: vychoziTlac('lista'), menu: vychoziTlac('menu'), skryte: []}};
  }
  const vychoziTlac = (kam) => Object.keys(TLAC).filter((id) => TLAC[id][2] === kam);
  /* Bloky, o kterých uložené rozložení neví (nový plugin), patří na konec vpravo. */
  function doplnene(n) {
    const v = kopie(n) || vychozi();
    for (const z of ZONY) v.zony[z] = v.zony[z] || [];
    const ma = new Set(ZONY.flatMap((z) => v.zony[z]));
    for (const id of znameBloky()) if (!ma.has(id)) v.zony.pravy.push(id);
    const t = v.tlacitka = v.tlacitka || {};
    for (const k of [...KAMY, 'skryte']) t[k] = t[k] || [];
    for (const id of Object.keys(TLAC)) if (!KAMY.some((k) => t[k].includes(id))) t[TLAC[id][2]].push(id);
    return v;
  }
  const kde = (n, id) => ZONY.find((z) => n.zony[z].includes(id));

  function blok(id) {
    if (!PRUBEH[id]) return pvp(id);
    if (!sloty[id]) {
      sloty[id] = el('div', 'rz-slot');
      sloty[id].dataset.blok = id;
    }
    return sloty[id];
  }
  function zona(z) {
    if (z === 'pravy') return $('actionbar');
    if (!zony[z]) {
      zony[z] = el('div', 'rz-zona');
      zony[z].dataset.zona = z;
      layout().appendChild(zony[z]);
      if (hlidac) hlidac.observe(zony[z]);
    }
    return zony[z];
  }

  /* ── tlačítka lišty a nabídky ─────────────────────────────────────────── */
  const krabice = (kam) => document.querySelector(kam === 'lista' ? '.topbar-actions' : '.side-nav');
  const tlac = (id) => $(TLAC[id][0]);
  /* Prvky se stěhují i s obsluhou; hýbe se jen tím, co leží jinde, ať nespadne fokus. */
  function rozdejTlacitka(t) {
    for (const kam of KAMY) {
      const box = krabice(kam);
      if (!box) continue;
      const maji = t[kam].map(tlac).filter(Boolean);
      const ted = Array.from(box.children).filter((x) => maji.includes(x));
      if (ted.length !== maji.length || ted.some((x, i) => x !== maji[i])) {
        // Nový chat a ⋯ v liště jsou jen pro telefon a zůstávají na konci.
        const konecBoxu = kam === 'lista' ? $('btn-new-top') : null;
        for (const x of maji) box.insertBefore(x, konecBoxu);
      }
      for (const id of t[kam]) {
        const b = tlac(id);
        if (!b) continue;
        const jinde = TLAC[id][2] !== kam;
        b.classList.toggle('rz-do-menu', jinde && kam === 'menu');
        b.classList.toggle('rz-do-listy', jinde && kam === 'lista');
        b.classList.toggle('rz-tl-skryte', t.skryte.includes(id));
        if (jinde && kam === 'menu' && id !== 'chyba' && !b.querySelector('.rz-popisek')) b.appendChild(el('span', 'rz-popisek', TLAC[id][1]));
        if (jinde && kam === 'lista' && !b.title) { b.title = TLAC[id][1]; b.dataset.rzTitle = '1'; }
        if (!jinde && b.dataset.rzTitle) { b.removeAttribute('title'); delete b.dataset.rzTitle; }
      }
    }
  }
  /* Název chatu v liště smí jen k prvnímu tlačítku. */
  function misto() {
    const w = document.querySelector('.topbar-tabwrap'), a = krabice('lista');
    if (!w || !a || getComputedStyle(w).position !== 'absolute') return;
    nastavStyl(w, 'maxWidth', Math.max(0, a.getBoundingClientRect().left - w.getBoundingClientRect().left - 16) + 'px');
  }

  /* ── skládání ────────────────────────────────────────────────────────── */
  function aplikuj() {
    if (!layout() || !$('actionbar')) return;
    if (!aktivni()) return vrat();
    const bylo = document.body.classList.contains('rz');
    const n = doplnene(N);
    document.body.classList.add('rz');
    document.body.classList.toggle('rz-dole', n.lista === 'dole');
    rozdejTlacitka(n.tlacitka);
    for (const z of ZONY) {
      const kam = zona(z);
      let pred = null;
      for (const id of n.zony[z]) {
        const b = blok(id);
        if (!b) continue;
        const ma = pred ? pred.nextElementSibling === b : b.parentElement === kam;
        if (b.parentElement !== kam || !ma) kam.insertBefore(b, pred ? pred.nextSibling : prvniMisto(kam));
        pred = b;
        const r = n.rozmery[id] || {};
        b.style.height = r.v ? r.v + 'px' : '';
        b.style.flex = z.startsWith('hlavni') && r.s ? '0 1 ' + r.s + 'px' : '';
        b.classList.toggle('rz-vyska', !!r.v);
        b.classList.toggle('rz-skryty', n.skryte.includes(id));
      }
    }
    if (!bylo) prekresliPrubeh();
    srovnej();
  }
  const prvniMisto = (kam) => {
    const h = kam.querySelector(':scope > .pvp-hlava');
    return h ? h.nextSibling : kam.firstChild;
  };

  /* Zpátky na výchozí okno: všechno domů do #actionbar a pryč s inline styly. */
  function vrat() {
    if (!document.body.classList.contains('rz')) return;
    document.body.classList.remove('rz', 'rz-dole');
    rozdejTlacitka(vychozi().tlacitka);
    { const w = document.querySelector('.topbar-tabwrap'); if (w) w.style.maxWidth = ''; }
    const bar = $('actionbar');
    for (const w of document.querySelectorAll('.pvp-sekce')) {
      w.style.height = w.style.flex = '';
      w.classList.remove('rz-vyska', 'rz-skryty', 'rz-prazdny');
      bar.appendChild(w);
    }
    for (const id of Object.keys(sloty)) { sloty[id].remove(); delete sloty[id]; }
    for (const z of Object.keys(zony)) { zony[z].remove(); delete zony[z]; }
    const l = layout();
    l.style.gridTemplateColumns = '';
    for (const s of Object.keys(hlavni)) {
      const p = hlavni[s]();
      if (p) p.style.gridColumn = p.style.gridRow = p.style.marginTop = p.style.marginBottom = '';
    }
    for (const u of document.querySelectorAll('.tahlo, .panel-toggle')) { u.style.left = u.style.right = u.style.top = ''; delete u.dataset.hrana; }
    prekresliPrubeh();
    if (global.HubPravyPanel) HubPravyPanel.aplikuj();
    window.dispatchEvent(new Event('resize'));
  }
  function prekresliPrubeh() {
    const box = $('prehled');
    if (box) { delete box.dataset.podpis; box.textContent = ''; }
    if (io) io.showActionbar();
  }

  /* hub.js po vykreslení Průběhu: sekce z #prehled do přihrádek. */
  function rozmisti(box, neco) {
    if (!aktivni() || !document.body.classList.contains('rz')) return;
    if (!box.firstChild && neco) return;           // beze změny, sekce už jsou v přihrádkách
    for (const id of Object.keys(sloty)) sloty[id].textContent = '';
    while (box.firstChild) {
      const s = box.firstChild;
      const id = s.classList.contains('pr-ceka') ? 'ukol' : PODLE_NAZVU[s.dataset.nazev] || 'ostatni';
      blok(id).appendChild(s);
    }
  }
  const drzi = (n) => Object.values(sloty).some((s) => s.contains(n));

  function maObsah(id, b) {
    if (PRUBEH[id]) return b.childElementCount > 0;
    if (b.hidden || b.classList.contains('pvp-skryta')) return false;
    return Array.from(b.children).some((c) => !c.hidden && !c.classList.contains('barlabel') &&
      (c.childElementCount || c.textContent.trim()));
  }
  /* Má pravý sloupec co ukázat? (hub.js showActionbar; bez úprav rozhoduje hub.js) */
  function pravyHidden(jinak) {
    if (!aktivni()) return jinak;
    if (uprava) return false;
    const n = doplnene(N);
    return !n.zony.pravy.some((id) => { const b = blok(id); return b && !n.skryte.includes(id) && maObsah(id, b); });
  }

  /* Sloupce, okraje kolem zón a úchytky podle toho, co je právě vidět. */
  function srovnej() {
    if (!aktivni() || !document.body.classList.contains('rz')) return;
    const n = doplnene(N);
    const l = layout();
    const telo = document.body.classList;
    for (const z of ZONY) {
      let vidi = false;
      for (const id of n.zony[z]) {
        const b = blok(id);
        if (!b) continue;
        const prazdny = !maObsah(id, b);
        b.classList.toggle('rz-prazdny', prazdny);
        b.dataset.rzNazev = nazev(id);
        if (uprava || (!prazdny && !n.skryte.includes(id))) vidi = true;
      }
      if (z !== 'pravy') zona(z).hidden = !vidi || (z.startsWith('levy') && telo.contains('bez-leveho') && !uprava);
    }
    const bar = $('actionbar');
    const videt = {levy: uprava || !telo.contains('bez-leveho'), hlavni: true,
                   pravy: uprava || (!bar.hidden && !telo.contains('bez-praveho'))};
    const sl = n.sloupce.filter((s) => videt[s]);
    const sirky = {levy: 'var(--sidebar-w)', hlavni: 'minmax(0, 1fr)', pravy: 'auto'};
    nastavStyl(l, 'gridTemplateColumns', sl.map((s) => sirky[s]).join(' '));
    const mezera = parseFloat(getComputedStyle(l).columnGap) || 0;
    l.style.setProperty('--rz-mezera', mezera + 'px');
    for (const s of sl) {
      const p = hlavni[s]();
      const sloupec = String(sl.indexOf(s) + 1);
      nastavStyl(p, 'gridColumn', sloupec);
      nastavStyl(p, 'gridRow', '1');
      if (s === 'pravy') continue;
      for (const [kus, okraj] of [['_nad', 'marginTop'], ['_pod', 'marginBottom']]) {
        const zn = zona(s + kus);
        nastavStyl(zn, 'gridColumn', sloupec);
        nastavStyl(p, okraj, zn.hidden ? '' : zn.offsetHeight + mezera + 'px');
      }
    }
    uchytky(n, videt, mezera);
    misto();
  }
  function nastavStyl(p, k, v) { if (p.style[k] !== v) p.style[k] = v; }

  /* Tahlo a tlačítko schování na té hraně panelu, která míří k chatu. */
  function uchytky(n, videt, mezera) {
    const lay = layout().getBoundingClientRect();
    const stred = hlavni.hlavni().getBoundingClientRect();
    const naKraji = {vlevo: 0, vpravo: 0};
    for (const s of ['levy', 'pravy']) {
      const tahlo = document.querySelector('.tahlo-' + s), tl = $('btn-panel-' + s);
      if (!tahlo || !tl) continue;
      const vlevo = n.sloupce.indexOf(s) < n.sloupce.indexOf('hlavni');
      tahlo.dataset.hrana = vlevo ? 'prava' : 'leva';
      if (videt[s]) {
        const r = hlavni[s]().getBoundingClientRect();
        const x = (r.left < stred.left ? r.right + mezera / 2 : r.left - mezera / 2) - lay.left;
        nastavStyl(tahlo, 'left', x - 4 + 'px');
        nastavStyl(tahlo, 'right', 'auto');
        nastavStyl(tl, 'left', x - (tl.offsetWidth || 12) / 2 + 'px');
        nastavStyl(tl, 'right', 'auto');
        nastavStyl(tl, 'top', '');
      } else {
        const strana = vlevo ? 'vlevo' : 'vpravo';
        nastavStyl(tl, 'left', vlevo ? '4px' : 'auto');
        nastavStyl(tl, 'right', vlevo ? 'auto' : '4px');
        nastavStyl(tl, 'top', naKraji[strana]++ ? 'calc(50% + 60px)' : '');
      }
    }
  }

  /* ── uložení ─────────────────────────────────────────────────────────── */
  let fronta = Promise.resolve();
  function uloz() {
    const stejne = N && JSON.stringify(doplnene(N)) === JSON.stringify(vychozi());
    const d = stejne ? null : kopie(N);
    try { if (d) localStorage.setItem(LS, JSON.stringify(d)); else localStorage.removeItem(LS); } catch (_) { /* plné */ }
    fronta = fronta.then(async () => {
      try {
        const o = await io.api('rozlozeni', {nastaveni: d});
        if (o && o.error) throw new Error(o.error);
      } catch (e) { io.toast('Rozložení se neuložilo: ' + (e.message || 'server neodpovídá')); }
    });
    return fronta;
  }
  function zmen(fn) {
    N = doplnene(N);
    fn(N);
    aplikuj();
    uloz();
  }

  /* ── režim úprav ─────────────────────────────────────────────────────── */
  function presun(n, id, z, i) {
    for (const k of ZONY) n.zony[k] = n.zony[k].filter((x) => x !== id);
    n.zony[z].splice(Math.max(0, Math.min(i, n.zony[z].length)), 0, id);
  }
  function presunTlac(n, id, kam, pred) {
    const t = n.tlacitka;
    for (const k of KAMY) t[k] = t[k].filter((x) => x !== id);
    const i = pred ? t[kam].indexOf(pred) : -1;
    t[kam].splice(i < 0 ? t[kam].length : i, 0, id);
    t.skryte = t.skryte.filter((x) => x !== id);
  }
  function odlozTlac(id) {
    if (id === 'nastaveni') return io && io.toast('Nastavení musí zůstat vidět, jinak by se k němu nedalo dostat.');
    zmen((n) => { if (!n.tlacitka.skryte.includes(id)) n.tlacitka.skryte.push(id); });
  }
  /* Tlačítka, která jsou v liště / nabídce teď opravdu vidět, v pořadí. */
  const viditelna = (n, kam) => n.tlacitka[kam].filter((id) => { const b = tlac(id); return b && b.offsetWidth > 0; });

  /* Odložená tlačítka v pruhu dole: klepnutím se vrátí na svoje místo. */
  function odlozena(n) {
    const box = uprava.odlozene, podpis = n.tlacitka.skryte.join();
    if (box.dataset.podpis === podpis) return;
    box.dataset.podpis = podpis;
    box.replaceChildren();
    box.hidden = !podpis;
    if (!podpis) return;
    box.appendChild(el('span', 'rz-odl-popis', 'Odložené:'));
    for (const id of n.tlacitka.skryte) {
      const b = el('button', 'rz-odl', '+ ' + TLAC[id][1]);
      b.type = 'button';
      b.title = 'Vrátit';
      b.onclick = () => zmen((q) => { q.tlacitka.skryte = q.tlacitka.skryte.filter((x) => x !== id); });
      box.appendChild(b);
    }
  }

  const skryty = (n, id) => n.skryte.includes(id) || (!PRUBEH[id] && global.HubPravyPanel && !HubPravyPanel.ukazuje(id)) ||
    (!!PRUBEH[id] && global.HubPravyPanel && !HubPravyPanel.ukazuje('prehled'));
  function prepniSkryti(id) {
    const ukaz = skryty(doplnene(N), id);
    zmen((n) => { n.skryte = n.skryte.filter((x) => x !== id); if (!ukaz) n.skryte.push(id); });
    // Sekce schovaná v okně „Upravit panel vpravo“ se musí ukázat i tam.
    const P = global.HubPravyPanel;
    const sekce = PRUBEH[id] ? 'prehled' : id;
    if (ukaz && P && !P.ukazuje(sekce)) {
      P.uloz({skryte_sekce: P.nastaveni.skryte_sekce.filter((x) => x !== sekce)}).catch((e) => io.toast(e.message));
    }
  }

  function uprav() {
    if (uprava) return;
    if (UZKE.matches) { if (io) io.toast('Rozložení jde měnit jen na počítači v širším okně.'); return; }
    const vrstva = el('div', 'rz-vrstva');
    const znacka = el('div', 'rz-znacka');
    znacka.hidden = true;
    const pruh = el('div', 'rz-pruh');
    pruh.setAttribute('role', 'toolbar');
    pruh.setAttribute('aria-label', 'Úprava rozložení');
    const text = el('span', 'rz-pruh-text', 'Přetáhni blok nebo tlačítko, kam chceš. Za okraj bloku měníš velikost, tlačítko odložíš křížkem.');
    const reset = el('button', 'btn ghost', 'Vrátit výchozí');
    const hotovo = el('button', 'btn primary', 'Hotovo');
    reset.type = hotovo.type = 'button';
    const odl = el('div', 'rz-odlozene');
    odl.hidden = true;
    pruh.append(text, reset, hotovo, odl);
    document.body.append(vrstva, znacka, pruh);
    uprava = {vrstva, znacka, pruh, odlozene: odl, kryty: new Map(), tah: null, raf: 0};
    document.body.classList.add('rz-upravy');
    reset.onclick = () => {
      N = null;
      if (global.HubPanely) { HubPanely.vychozi('levy'); HubPanely.vychozi('pravy'); }
      aplikuj();
      uloz();
    };
    hotovo.onclick = konec;
    document.addEventListener('keydown', klavesy, true);
    if (io) io.showActionbar();
    aplikuj();
    smycka();
    hotovo.focus();
  }

  function konec() {
    if (!uprava) return;
    cancelAnimationFrame(uprava.raf);
    uprava.vrstva.remove(); uprava.znacka.remove(); uprava.pruh.remove();
    document.removeEventListener('keydown', klavesy, true);
    document.body.classList.remove('rz-upravy');
    uprava = null;
    if (N && JSON.stringify(doplnene(N)) === JSON.stringify(vychozi())) N = null;
    aplikuj();
    if (io) io.showActionbar();
    srovnej();
    window.dispatchEvent(new Event('resize'));
  }

  function polozky() {
    const n = doplnene(N);
    const out = [{klic: 'lista', typ: 'lista', nazev: 'Horní lišta', prvek: document.querySelector('.topbar')},
                 {klic: 'levy', typ: 'sloupec', nazev: 'Chaty', prvek: hlavni.levy()},
                 {klic: 'hlavni', typ: 'sloupec', nazev: 'Chat', prvek: hlavni.hlavni()}];
    for (const z of ZONY) {
      for (const id of n.zony[z]) {
        const b = blok(id);
        if (b) out.push({klic: 'b:' + id, id, zona: z, typ: 'blok', nazev: nazev(id), prvek: b, okno: zona(z), skryty: skryty(n, id)});
      }
    }
    for (const kam of KAMY) {
      for (const id of viditelna(n, kam)) out.push({klic: 't:' + id, id, kam, typ: 'tlac', nazev: TLAC[id][1], prvek: tlac(id)});
    }
    return out;
  }

  /* Kryty leží nad bloky (bloky se samy překreslují), každý snímek na svém místě. */
  function smycka() {
    if (!uprava) return;
    const videt = new Set();
    odlozena(doplnene(N));
    for (const p of polozky()) {
      let k = uprava.kryty.get(p.klic);
      if (!k) { k = kryt(p); uprava.kryty.set(p.klic, k); uprava.vrstva.appendChild(k.el); }
      k.p = p;
      videt.add(p.klic);
      const r = p.prvek.getBoundingClientRect();
      let {left, top, right, bottom} = r;
      if (p.okno) {
        const o = p.okno.getBoundingClientRect();
        top = Math.max(top, o.top); bottom = Math.min(bottom, o.bottom);
        left = Math.max(left, o.left); right = Math.min(right, o.right);
      }
      const st = [left, top, Math.max(0, right - left), Math.max(0, bottom - top), p.skryty, p.zona].join();
      if (k.st !== st) {
        k.st = st;
        Object.assign(k.el.style, {left: left + 'px', top: top + 'px', width: Math.max(0, right - left) + 'px',
                                   height: Math.max(0, bottom - top) + 'px'});
        // Odrolovaný blok jde pořád vybrat klávesnicí (focus ho dorovná na oči).
        k.el.classList.toggle('mimo', bottom - top < 6 || right - left < 6);
        k.el.classList.toggle('skryty', !!p.skryty);
        k.el.classList.toggle('v-rade', !!p.zona && p.zona.startsWith('hlavni'));
        if (k.oko) {
          k.oko.textContent = p.skryty ? 'Ukázat' : 'Schovat';
          k.oko.setAttribute('aria-label', k.oko.textContent + ' ' + p.nazev);
        }
      }
    }
    for (const [klic, k] of uprava.kryty) if (!videt.has(klic)) { k.el.remove(); uprava.kryty.delete(klic); }
    uprava.raf = requestAnimationFrame(smycka);
  }

  function kryt(p) {
    const k = {el: el('div', 'rz-kryt rz-' + p.typ), p, st: ''};
    k.el.tabIndex = 0;
    k.el.dataset.klic = p.klic;
    k.el.setAttribute('role', 'group');
    k.el.setAttribute('aria-label', p.nazev + ' — přesun šipkami');
    const stitek = el('span', 'rz-stitek');
    stitek.innerHTML = '<svg viewBox="0 0 10 16" aria-hidden="true"><circle cx="3" cy="3" r="1.4"/><circle cx="7" cy="3" r="1.4"/>' +
      '<circle cx="3" cy="8" r="1.4"/><circle cx="7" cy="8" r="1.4"/><circle cx="3" cy="13" r="1.4"/><circle cx="7" cy="13" r="1.4"/></svg>';
    stitek.appendChild(el('span', '', p.nazev));
    if (p.typ !== 'tlac') k.el.appendChild(stitek);
    else {
      k.el.title = p.nazev;
      if (p.id !== 'nastaveni') {
        const x = el('button', 'rz-odloz', '×');
        x.type = 'button';
        x.tabIndex = -1;                          // z klávesnice Delete
        x.title = 'Odložit ' + p.nazev;
        x.setAttribute('aria-label', x.title);
        x.onpointerdown = (ev) => ev.stopPropagation();
        x.onclick = () => odlozTlac(p.id);
        k.el.appendChild(x);
      }
    }
    if (p.typ === 'blok') {
      k.oko = el('button', 'rz-oko', 'Schovat');
      k.oko.type = 'button';
      k.oko.onpointerdown = (ev) => ev.stopPropagation();
      k.oko.onclick = () => prepniSkryti(p.id);
      const v = el('span', 'rz-hrana rz-hrana-v'), s = el('span', 'rz-hrana rz-hrana-s');
      v.title = 'Táhni pro výšku · dvojklik vrátí původní';
      s.title = 'Táhni pro šířku · dvojklik vrátí původní';
      velikost(v, k, 'v');
      velikost(s, k, 's');
      k.el.append(k.oko, v, s);
      k.el.addEventListener('wheel', (ev) => { k.p.okno.scrollTop += ev.deltaY; }, {passive: true});
    }
    k.el.addEventListener('pointerdown', (ev) => zacniTah(ev, k));
    k.el.addEventListener('focus', () => naOci(k.p));
    return k;
  }

  function naOci(p) {
    if (!p.okno) return;
    const o = p.okno.getBoundingClientRect(), r = p.prvek.getBoundingClientRect();
    if (r.top < o.top) p.okno.scrollTop -= o.top - r.top + 8;
    else if (r.bottom > o.bottom) p.okno.scrollTop += Math.min(r.bottom - o.bottom + 8, r.top - o.top);
  }

  /* Velikost bloku: tah za spodní, v řadě u chatu i za pravou hranu. */
  function velikost(uch, k, osa) {
    uch.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault(); ev.stopPropagation();
      uch.setPointerCapture(ev.pointerId);
      const r = k.p.prvek.getBoundingClientRect();
      const start = osa === 'v' ? ev.clientY : ev.clientX, bylo = osa === 'v' ? r.height : r.width;
      const meze = osa === 'v' ? VYSKA : SIRKA;
      const id = k.p.id;
      let nove = null;
      const pohyb = (e) => {
        const c = Math.round(bylo + (osa === 'v' ? e.clientY : e.clientX) - start);
        nove = Math.max(meze[0], Math.min(meze[1], c));
        N = doplnene(N);
        (N.rozmery[id] = N.rozmery[id] || {})[osa] = nove;
        aplikuj();
      };
      const pust = () => {
        uch.removeEventListener('pointermove', pohyb);
        uch.removeEventListener('lostpointercapture', pust);
        if (nove !== null) uloz();
      };
      uch.addEventListener('pointermove', pohyb);
      uch.addEventListener('lostpointercapture', pust);
    });
    uch.addEventListener('dblclick', (ev) => {
      ev.stopPropagation();
      const id = k.p.id;
      zmen((n) => { if (n.rozmery[id]) { delete n.rozmery[id][osa]; if (!Object.keys(n.rozmery[id]).length) delete n.rozmery[id]; } });
    });
  }

  function zacniTah(ev, k) {
    if (ev.button !== 0 || uprava.tah) return;
    ev.preventDefault();
    k.el.focus();
    k.el.setPointerCapture(ev.pointerId);
    const t = uprava.tah = {k, x: ev.clientX, y: ev.clientY, jede: false, cil: null, zrusen: false};
    const pohyb = (e) => {
      if (t.zrusen) return;
      if (!t.jede) {
        if (Math.hypot(e.clientX - t.x, e.clientY - t.y) < 5) return;
        t.jede = true;
        t.duch = el('div', 'rz-duch', k.p.nazev);
        document.body.appendChild(t.duch);
        k.el.classList.add('tazeny');
      }
      t.duch.style.transform = 'translate(' + (e.clientX + 12) + 'px,' + (e.clientY + 12) + 'px)';
      t.cil = najdiCil(k.p, e.clientX, e.clientY);
      ukazZnacku(t.cil);
      if (k.p.typ === 'blok') posunOkno(e.clientX, e.clientY);
    };
    const pust = () => {
      k.el.removeEventListener('pointermove', pohyb);
      k.el.removeEventListener('lostpointercapture', pust);
      k.el.classList.remove('tazeny');
      if (t.duch) t.duch.remove();
      if (uprava) { uprava.znacka.hidden = true; uprava.tah = null; }
      if (t.jede && t.cil && !t.zrusen) t.cil.proved();
    };
    t.zrus = () => { t.zrusen = true; pust(); };
    k.el.addEventListener('pointermove', pohyb);
    k.el.addEventListener('lostpointercapture', pust);
  }
  function posunOkno(x, y) {
    for (const z of ['pravy', 'levy_nad', 'levy_pod']) {
      const p = zona(z), r = p.getBoundingClientRect();
      if (p.hidden || x < r.left || x > r.right) continue;
      if (y > r.bottom - 36 && y < r.bottom + 20) p.scrollTop += 10;
      else if (y < r.top + 36 && y > r.top - 20) p.scrollTop -= 10;
    }
  }

  /* Kam by blok, sloupec nebo lišta dopadly: značka na obrazovce a změna. */
  function najdiCil(p, x, y) {
    const n = doplnene(N);
    const m = 4;
    if (p.typ === 'lista') {
      const dole = y > innerHeight / 2;
      const l = layout().getBoundingClientRect();
      return {r: {left: l.left + 12, width: l.width - 24, top: dole ? innerHeight - 10 : 6, height: m},
              proved: () => zmen((s) => { s.lista = dole ? 'dole' : 'nahore'; })};
    }
    if (p.typ === 'sloupec') {
      const jine = n.sloupce.filter((s) => s !== p.klic);
      const boxy = jine.map((s) => hlavni[s]().getBoundingClientRect());
      const i = boxy.filter((r) => x > r.left + r.width / 2).length;
      const hr = i < boxy.length ? boxy[i].left - 6 : boxy[boxy.length - 1].right + 2;
      const nove = jine.slice(0, i).concat(p.klic, jine.slice(i));
      return {r: {left: Math.max(4, Math.min(innerWidth - 8, hr)), width: m, top: boxy[0].top, height: boxy[0].height},
              proved: () => zmen((s) => { s.sloupce = nove; })};
    }
    if (p.typ === 'tlac') return cilTlac(p, n, x, y);
    // Sloupec pod kurzorem, mimo něj ten nejbližší.
    const vzdal = (s) => { const r = hlavni[s]().getBoundingClientRect(); return x < r.left ? r.left - x : x > r.right ? x - r.right : 0; };
    const s = n.sloupce.slice().sort((a, b) => vzdal(a) - vzdal(b))[0];
    let z = 'pravy';
    if (s !== 'pravy') {
      const r = hlavni[s]().getBoundingClientRect();
      const nad = y < r.top + r.height * .33, pod = y > r.top + r.height * .67;
      if (!nad && !pod) return null;                    // doprostřed chatu blok nepatří
      z = s + (nad ? '_nad' : '_pod');
    }
    const rada = z.startsWith('hlavni');
    const bloky = n.zony[z].filter((id) => id !== p.id).map((id) => [id, blok(id)]).filter(([, b]) => b);
    const boxy = bloky.map(([, b]) => b.getBoundingClientRect());
    const i = boxy.filter((r) => (rada ? x > r.left + r.width / 2 : y > r.top + r.height / 2)).length;
    const okno = zona(z).hidden || !boxy.length ? null : zona(z).getBoundingClientRect();
    let r;
    if (!boxy.length) {
      const h = hlavni[s]().getBoundingClientRect();
      r = {left: h.left + 8, width: h.width - 16, top: z.endsWith('_pod') ? h.bottom - 8 : h.top + 4, height: m};
    } else if (rada) {
      const b = boxy[Math.min(i, boxy.length - 1)];
      r = {left: i < boxy.length ? b.left - 6 : b.right + 2, width: m, top: b.top, height: b.height};
    } else {
      const b = boxy[Math.min(i, boxy.length - 1)];
      const t = i < boxy.length ? b.top - 8 : b.bottom + 4;
      r = {left: b.left, width: b.width, top: Math.max(okno.top, Math.min(okno.bottom - m, t)), height: m};
    }
    return {r, proved: () => zmen((q) => presun(q, p.id, z, i))};
  }
  function cilTlac(p, n, x, y) {
    const pr = uprava.pruh.getBoundingClientRect();
    if (x > pr.left && x < pr.right && y > pr.top - 10 && y < pr.bottom + 10) {
      return p.id === 'nastaveni' ? null : {r: {left: pr.left, width: pr.width, top: pr.top - 6, height: 4}, proved: () => odlozTlac(p.id)};
    }
    const l = document.querySelector('.topbar').getBoundingClientRect(), m = krabice('menu').getBoundingClientRect();
    const kam = y > l.top - 20 && y < l.bottom + 8 ? 'lista' : x > m.left - 10 && x < m.right + 10 && y > m.top - 20 && y < m.bottom + 50 ? 'menu' : '';
    if (!kam) return null;
    const jine = viditelna(n, kam).filter((id) => id !== p.id), boxy = jine.map((id) => tlac(id).getBoundingClientRect());
    const i = boxy.filter((r) => (kam === 'lista' ? x > r.left + r.width / 2 : y > r.top + r.height / 2)).length;
    const b = boxy[Math.min(i, boxy.length - 1)] || krabice(kam).getBoundingClientRect();
    const r = kam === 'lista' ? {left: i < boxy.length ? b.left - 4 : b.right + 1, width: 3, top: b.top, height: b.height}
      : {left: m.left + 8, width: m.width - 16, top: i < boxy.length ? b.top - 3 : b.bottom, height: 3};
    return {r, proved: () => zmen((q) => presunTlac(q, p.id, kam, jine[i]))};
  }
  function ukazZnacku(c) {
    const z = uprava.znacka;
    z.hidden = !c;
    if (c) Object.assign(z.style, {left: c.r.left + 'px', top: c.r.top + 'px', width: c.r.width + 'px', height: c.r.height + 'px'});
  }

  /* Klávesnice: Esc ukončí tah nebo úpravy, šipky posunou označený blok. */
  function klavesy(ev) {
    if (!uprava) return;
    if (ev.key === 'Escape') {
      ev.preventDefault(); ev.stopPropagation();
      if (uprava.tah) uprava.tah.zrus(); else konec();
      return;
    }
    const kr = document.activeElement && document.activeElement.classList.contains('rz-kryt') ? document.activeElement : null;
    if (kr && (ev.key === 'Delete' || ev.key === 'Backspace')) {
      const q = uprava.kryty.get(kr.dataset.klic).p;
      if (q.typ === 'tlac') { ev.preventDefault(); ev.stopPropagation(); odlozTlac(q.id); }
      return;
    }
    if (!kr || !/^Arrow/.test(ev.key)) return;
    ev.preventDefault(); ev.stopPropagation();
    const p = uprava.kryty.get(kr.dataset.klic).p;
    const [dx, dy] = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[ev.key];
    zmen((n) => {
      if (p.typ === 'lista') { if (dy) n.lista = dy > 0 ? 'dole' : 'nahore'; return; }
      if (p.typ === 'sloupec') {
        const i = n.sloupce.indexOf(p.klic), j = i + dx;
        if (dx && j >= 0 && j < 3) [n.sloupce[i], n.sloupce[j]] = [n.sloupce[j], n.sloupce[i]];
        return;
      }
      if (p.typ === 'tlac') {
        const rada = viditelna(n, p.kam), i = rada.indexOf(p.id), krok = p.kam === 'lista' ? dx : dy;
        if (krok < 0 && i > 0) presunTlac(n, p.id, p.kam, rada[i - 1]);
        else if (krok > 0 && i < rada.length - 1) presunTlac(n, p.id, p.kam, rada[i + 2]);
        else if (p.kam === 'lista' && dy) presunTlac(n, p.id, 'menu', viditelna(n, 'menu')[0]);
        else if (p.kam === 'menu' && dx > 0) presunTlac(n, p.id, 'lista', viditelna(n, 'lista')[0]);
        return;
      }
      const z = kde(n, p.id), i = n.zony[z].indexOf(p.id), rada = z.startsWith('hlavni');
      const krok = rada ? dx : dy;
      if (krok && i + krok >= 0 && i + krok < n.zony[z].length) return presun(n, p.id, z, i + krok);
      const s = z.split('_')[0];
      if (dx) {
        const cil = n.sloupce[n.sloupce.indexOf(s) + dx];
        if (cil) presun(n, p.id, cil === 'pravy' ? 'pravy' : cil + '_pod', 99);
      } else if (s !== 'pravy') {
        presun(n, p.id, s + (dy > 0 ? '_pod' : '_nad'), dy > 0 ? 0 : 99);
      }
    });
    if (p.typ === 'blok') naOci(polozky().find((x) => x.klic === p.klic) || p);
  }

  /* ── start ───────────────────────────────────────────────────────────── */
  function start(x) {
    io = x;
    if (global.ResizeObserver) {
      hlidac = new ResizeObserver(() => requestAnimationFrame(srovnej));
      for (const s of Object.keys(hlavni)) if (hlavni[s]()) hlidac.observe(hlavni[s]());
      hlidac.observe(layout());
      for (const z of Object.values(zony)) hlidac.observe(z);
    }
    new MutationObserver(srovnej).observe(document.body, {attributes: true, attributeFilter: ['class']});
    new MutationObserver(srovnej).observe($('actionbar'), {attributes: true, attributeFilter: ['hidden']});
    UZKE.addEventListener('change', () => { if (UZKE.matches) konec(); aplikuj(); });
    aplikuj();
    io.api('rozlozeni').then((d) => {
      if (!d || d.error || d.nastaveni === undefined || uprava) return;
      N = d.nastaveni;
      try { if (N) localStorage.setItem(LS, JSON.stringify(N)); else localStorage.removeItem(LS); } catch (_) { /* plné */ }
      aplikuj();
      io.showActionbar();
    }).catch(() => { /* starší hub — zůstane, co je v prohlížeči */ });
  }

  /* Tlačítko do Nastavení → Vzhled. */
  function tlacitko(pred) {
    const b = el('button', 'btn ghost', 'Upravit rozložení');
    b.type = 'button';
    b.onclick = () => { if (pred) pred(); uprav(); };
    return b;
  }

  global.HubRozlozeni = {start, uprav, konec, aplikuj, srovnej, rozmisti, drzi, pravyHidden, tlacitko,
                         aktivni, get nastaveni() { return N; }};
})(window);
