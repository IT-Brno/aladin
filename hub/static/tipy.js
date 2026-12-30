/* Tipy pro tebe (hub/tipy.py): Aladin navrhuje, jak ho používat líp.
 *
 * Tři místa, nikde nevotíravě:
 *  - úvodní obrazovka: jedna malá karta pod polem na psaní (Později = 3 dny,
 *    Už ne = napořád, šipka = další tip),
 *  - Nastavení → O Aladinovi a Statistiky: „Tipy pro tebe“ se všemi
 *    tipy a tlačítkem „Rozbor mého používání“ (vlastní Claude přes claude -p).
 * Rozhoduje hub (pravidla nad historií, přepisy a nastavením); tady se jen
 * kreslí a tlačítko tipu provede svou akci (agent s plánem, nový chat, …).
 * Okno navíc hlásí, co člověk vyzkoušel (mikrofon, hledání, telefon). */
(function (global) {
  'use strict';

  const POZDEJI_DNI = 3;          // × na kartě na úvodu
  const PO_AKCI_DNI = 14;         // tip, na který se kliklo, chvíli mlčí
  let DATA = null;                // poslední odpověď /api/tipy
  let nacitani = null;
  let poradi = 0;                 // který tip je na úvodu (šipka Další)

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function tl(text, cls, run) {
    const b = el('button', 'btn ' + (cls || 'ghost'), text);
    b.type = 'button';
    if (run) b.onclick = run;
    return b;
  }
  function ikona(id) {
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    s.setAttribute('class', 'ico');
    s.setAttribute('aria-hidden', 'true');
    const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    u.setAttribute('href', '#' + (id || 'i-bulb'));
    s.appendChild(u);
    return s;
  }
  const io = () => (typeof global.hubIO === 'function' ? global.hubIO() : null);
  const api = (telo) => io().api('tipy', telo);
  const toast = (t) => { const i = io(); if (i) i.toast(t); };
  const uzky = () => global.matchMedia && global.matchMedia('(max-width: 820px)').matches;

  function klient() {
    let auto = null;
    try { auto = localStorage.getItem('hub.auto:claude') !== '0'; } catch (_) { /* soukromé okno */ }
    const dotyk = global.matchMedia && global.matchMedia('(pointer: coarse)').matches;
    return {auto_model: auto, mobil: !!(dotyk && uzky())};
  }

  /* Tipy ze serveru. Poprvé se fakta počítají na pozadí (přepisy chatů),
     tak se chvíli ptá znovu. */
  async function nacti(obnovit) {
    if (nacitani && !obnovit) return nacitani;
    nacitani = (async () => {
      for (let i = 0; i < 20; i++) {
        try {
          DATA = await api({klient: klient(), obnovit: !!obnovit && i === 0});
        } catch (e) {
          return DATA;
        }
        if (!DATA.pocita || (DATA.tipy && DATA.tipy.length)) break;
        await new Promise((r) => setTimeout(r, 1500));
      }
      return DATA;
    })();
    try { return await nacitani; } finally { nacitani = null; }
  }

  async function skryj(tip, dni) {
    try { await api({akce: 'skryj', id: tip.id, dni: dni || 0}); } catch (e) { toast(e.message); return; }
    if (DATA && DATA.tipy) DATA.tipy = DATA.tipy.filter((t) => t.id !== tip.id);
    prekresli();
  }

  /* ── akce tipů ───────────────────────────────────────────────────────── */

  function vlozDoPole(text) {
    const welcome = document.getElementById('welcome');
    const pole = document.getElementById('welcome-prompt-input');
    const vloz = (input) => {
      input.value = text;
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.focus();
      try { input.setSelectionRange(text.length, text.length); } catch (_) { /* jiné pole */ }
    };
    if (pole && pole.offsetParent && welcome && !welcome.hidden) return vloz(pole);
    if (typeof global.newChatHere !== 'function') return;
    const tab = global.newChatHere();
    if (!tab || !tab.pane) return;
    let pokusu = 0;
    const t = setInterval(() => {
      const input = tab.pane.querySelector('.composer-input');
      if (input || ++pokusu > 40) clearInterval(t);
      if (input) vloz(input);
    }, 250);
  }

  function proved(tip, opts) {
    const a = tip.akce || {};
    const i = io();
    if (!i) return;
    if (opts && opts.zavrit) opts.zavrit();
    if (global.HubStats && opts && opts.zeStatistik) global.HubStats.close();
    const agenti = (pohled) => (global.hubAgenti ? global.hubAgenti(pohled) : null);
    switch (a.typ) {
      case 'agent-navrh': agenti({co: 'editor', id: '', navrh: a.navrh}); break;
      case 'agenti': agenti(); break;
      case 'agenti-popisem': agenti({co: 'editor', id: ''}); break;
      case 'agent': agenti({co: 'detail', id: a.id}); break;
      case 'novy-chat': if (global.newChatHere) global.newChatHere(); break;
      case 'projekty': if (global.showProjekty) global.showProjekty(true); break;
      case 'projekt': {
        const p = ((i.state && i.state.projects) || []).find((x) => x.path === a.path);
        if (p && global.editProject) {
          global.editProject(p);
          setTimeout(() => { const b = document.querySelector('.ed-brief'); if (b) b.focus(); }, 120);
        }
        else if (global.showProjekty) global.showProjekty(true);
        break;
      }
      case 'auto-model':
        try { localStorage.setItem('hub.auto:claude', '1'); } catch (_) { /* soukromé okno */ }
        toast('Model se teď vybírá sám podle úkolu — platí pro nové chaty.');
        break;
      case 'nastaveni': global.HubSettings.open({...i, state: i.state, tab: a.sekce}); break;
      case 'pruvodce': i.openWizard(); break;
      case 'prohlidka': if (global.HubProhlidka) global.HubProhlidka.start(); break;
      case 'hledani': if (global.HubHledani) global.HubHledani.otevri(); break;
      case 'mikrofon': {
        const mic = document.getElementById('welcome-prompt-mic');
        if (mic && mic.offsetParent) { mic.focus(); mic.classList.add('tip-ukaz'); setTimeout(() => mic.classList.remove('tip-ukaz'), 2400); }
        toast('Klepni na mikrofon vedle Odeslat, mluv a klepni znovu.');
        break;
      }
      case 'prompt': vlozDoPole(a.text || ''); break;
      default: return;
    }
    // Na tip, se kterým se něco dělá, chvíli nevyskakovat (kromě úvodu po zavření pozdě).
    if (tip.id) api({akce: 'skryj', id: tip.id, dni: PO_AKCI_DNI}).then(() => {
      if (DATA && DATA.tipy) DATA.tipy = DATA.tipy.filter((t) => t.id !== tip.id);
      prekresli();
    }).catch(() => {});
  }

  /* ── karta tipu ──────────────────────────────────────────────────────── */

  function karta(tip, opts) {
    const k = el('div', 'tip-karta' + (opts && opts.maly ? ' maly' : ''));
    const hl = el('div', 'tip-hlava');
    const ik = el('span', 'tip-ikona');
    ik.appendChild(ikona(tip.ikona));
    hl.append(ik, el('div', 'tip-titulek', tip.titulek));
    k.appendChild(hl);
    k.appendChild(el('div', 'tip-text', tip.text));
    const radek = el('div', 'tip-akce');
    if (tip.tlacitko) radek.appendChild(tl(tip.tlacitko, 'primary tip-hlavni', () => proved(tip, opts)));
    radek.appendChild(tl('Už ne', 'linkbtn tip-uzne', () => skryj(tip, 0)));
    k.appendChild(radek);
    return k;
  }

  /* ── úvodní obrazovka ────────────────────────────────────────────────── */

  let UVOD = null;
  function uvodBox() {
    if (UVOD && UVOD.isConnected) return UVOD;
    UVOD = el('div', 'welcome-tip');
    UVOD.id = 'welcome-tip';
    UVOD.hidden = true;
    const prompt = document.getElementById('welcome-prompt');
    const akce = document.getElementById('welcome-actions');
    const kam = prompt && prompt.offsetParent ? prompt : akce;
    if (!kam || !kam.parentNode) return null;
    kam.parentNode.insertBefore(UVOD, kam.nextSibling);
    return UVOD;
  }

  function kresliUvod() {
    const box = uvodBox();
    if (!box) return;
    const tipy = (DATA && DATA.tipy) || [];
    if (!tipy.length) { box.hidden = true; box.replaceChildren(); return; }
    poradi = poradi % tipy.length;
    const tip = tipy[poradi];
    const k = karta(tip, {uvod: true});
    const ovl = el('div', 'tip-ovl');
    const stitek = el('span', 'tip-stitek');
    stitek.append(ikona('i-bulb'), document.createTextNode('Tip pro tebe' + (tipy.length > 1 ? ` · ${poradi + 1}/${tipy.length}` : '')));
    ovl.appendChild(stitek);
    const vpravo = el('span', 'tip-ovl-vpravo');
    if (tipy.length > 1) {
      const dalsi = el('button', 'tip-ikbtn', '›');
      dalsi.type = 'button';
      dalsi.title = 'Další tip';
      dalsi.setAttribute('aria-label', 'Další tip');
      dalsi.onclick = () => { poradi++; kresliUvod(); };
      vpravo.appendChild(dalsi);
    }
    const x = el('button', 'tip-ikbtn', '×');
    x.type = 'button';
    x.title = 'Teď ne (připomenu za pár dní)';
    x.setAttribute('aria-label', 'Teď ne');
    x.onclick = () => skryj(tip, POZDEJI_DNI);
    vpravo.appendChild(x);
    ovl.appendChild(vpravo);
    k.insertBefore(ovl, k.firstChild);
    box.replaceChildren(k);
    box.hidden = false;
  }

  /* Kam tip patří, se pozná měřením stránky. Hned při kreslení úvodu by si vynutilo
     rozvržení navíc (100 ms při startu) — počká se, až je snímek hotový. */
  const poSnimku = () => new Promise((hotovo) => {
    const t = setTimeout(hotovo, 250);                    // skryté okno snímky nekreslí
    requestAnimationFrame(() => setTimeout(() => { clearTimeout(t); hotovo(); }, 0));
  });

  async function naUvodu() {
    await poSnimku();
    if (!uvodBox()) return;
    if (DATA) kresliUvod();
    await nacti(false);
    kresliUvod();
  }

  /* ── sekce v Nastavení a Statistikách ────────────────────────────────── */

  const SEKCE = new Set();
  function prekresli() {
    if (UVOD && UVOD.isConnected) kresliUvod();
    for (const s of [...SEKCE]) {
      if (!s.box.isConnected) { SEKCE.delete(s); continue; }
      s.kresli();
    }
  }

  function sekce(opts) {
    opts = opts || {};
    const box = el('div', 'tip-sekce' + (opts.kompaktni ? ' kompaktni' : ''));
    const zaznam = {box, kresli: null};
    const seznam = el('div', 'tip-seznam');
    const rozborBox = el('div', 'tip-rozbor');
    const hlava = el('div', 'tip-sekce-hlava');
    if (opts.nadpis !== false) hlava.appendChild(el('div', 'set-title', 'Tipy pro tebe'));
    hlava.appendChild(el('div', 'set-note', 'Aladin se dívá, jak ho používáš, a navrhuje, co by ti ušetřilo práci. ' +
      'Počítá se to jen tady z historie chatů.'));
    box.append(hlava, seznam, rozborBox);

    zaznam.kresli = () => {
      seznam.replaceChildren();
      const tipy = (DATA && DATA.tipy) || [];
      if (!DATA) seznam.appendChild(el('div', 'set-status busy', 'Dívám se, jak Aladina používáš…'));
      else if (!tipy.length) seznam.appendChild(el('div', 'tip-prazdno', 'Teď nemám žádný tip — Aladina používáš naplno. 👏'));
      const kolik = opts.kompaktni ? 3 : tipy.length;
      for (const t of tipy.slice(0, kolik)) seznam.appendChild(karta(t, {maly: true, zavrit: opts.zavrit, zeStatistik: opts.zeStatistik}));
      const pata = el('div', 'tip-pata');
      if (opts.kompaktni && tipy.length > kolik) pata.appendChild(el('span', 'tip-pozn', `a ${tipy.length - kolik} další v Nastavení → O Aladinovi`));
      if (DATA && DATA.skrytych) {
        pata.appendChild(tl(`Ukázat skryté tipy (${DATA.skrytych})`, 'linkbtn', async () => {
          try { await api({akce: 'obnov'}); } catch (e) { return toast(e.message); }
          await nacti(true);
          prekresli();
        }));
      }
      if (pata.childNodes.length) seznam.appendChild(pata);
      kresliRozbor(rozborBox, opts);
    };
    SEKCE.add(zaznam);
    zaznam.kresli();
    nacti(false).then(() => zaznam.kresli());
    return box;
  }

  /* „Rozbor mého používání“: vlastní Claude dostane jen čísla (bez textů zpráv). */
  let rozborBezi = false;
  function kresliRozbor(box, opts) {
    box.replaceChildren();
    const radek = el('div', 'tip-rozbor-radek');
    const b = tl(rozborBezi ? 'Claude přemýšlí…' : 'Rozbor mého používání', 'ghost tip-rozbor-btn');
    b.prepend(ikona('i-chart'));
    b.disabled = rozborBezi;
    b.onclick = () => spustRozbor(opts);
    radek.append(b, el('span', 'tip-pozn', rozborBezi
      ? 'Obvykle do minuty. Claude dostane jen čísla, žádné texty zpráv.'
      : 'Tvůj Claude projde souhrn čísel (žádné texty zpráv ani cesty) a navrhne, co změnit.'));
    box.appendChild(radek);
    const r = DATA && DATA.rozbor;
    if (!r || !r.navrhy) return;
    const vysl = el('div', 'tip-rozbor-vysledek');
    if (r.shrnuti) vysl.appendChild(el('p', 'tip-rozbor-shrnuti', r.shrnuti));
    const ol = el('ol', 'tip-rozbor-navrhy');
    for (const n of r.navrhy) {
      const li = el('li');
      li.appendChild(el('b', null, n.titulek));
      if (n.proc) li.appendChild(el('div', 'tip-text', n.proc));
      if (n.jak) li.appendChild(el('div', 'tip-jak', n.jak));
      if (n.akce) li.appendChild(tl('Ukázat', 'ghost tip-maly-btn', () => proved({akce: n.akce}, opts)));
      ol.appendChild(li);
    }
    vysl.appendChild(ol);
    if (r.cas) {
      const d = new Date(r.cas * 1000);
      vysl.appendChild(el('div', 'tip-pozn', 'Rozbor z ' + d.toLocaleDateString('cs-CZ', {day: 'numeric', month: 'numeric'}) +
        ' ' + d.toLocaleTimeString('cs-CZ', {hour: 'numeric', minute: '2-digit'})));
    }
    box.appendChild(vysl);
  }

  async function spustRozbor() {
    if (rozborBezi) return;
    rozborBezi = true;
    prekresli();
    try {
      let s = await api({akce: 'rozbor', klient: klient()});
      for (let i = 0; i < 120 && s.running; i++) {
        await new Promise((r) => setTimeout(r, 2000));
        s = await api({akce: 'rozbor-stav'});
      }
      const v = s.result || {};
      if (v.ok === false) toast(v.error || 'Rozbor se nepovedl.');
      else if (v.navrhy) { DATA = Object.assign(DATA || {tipy: []}, {rozbor: v}); }
    } catch (e) {
      toast(e.message);
    }
    rozborBezi = false;
    prekresli();
  }

  /* ── co člověk vyzkoušel ─────────────────────────────────────────────── */

  const HLASENO = new Set();
  function hlas(co) {
    if (HLASENO.has(co)) return;
    HLASENO.add(co);
    api({akce: 'pouzito', co}).catch(() => HLASENO.delete(co));
  }
  document.addEventListener('click', (ev) => {
    const t = ev.target && ev.target.closest ? ev.target : null;
    if (!t) return;
    if (t.closest('.composer-mic:not(.nezapnuty), #welcome-prompt-mic:not(.nezapnuty)')) hlas('mic');
    else if (t.closest('#nav-hledat')) hlas('hledani');
  }, true);

  global.HubTipy = {nacti, naUvodu, sekce, proved, klient};
})(window);
