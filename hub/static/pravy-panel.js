/* Panel vpravo — úprava (hub/pravy_panel.py, /api/pravy-panel).
 *
 * Panel vpravo (#actionbar) má sekce `.pvp-sekce[data-sekce]`: Průběh
 * (`prehled`), Rychlé akce (`akce`), Stopky (`stopky`) a sekce pluginů appky
 * (`plugin:<id>`, `registrujSekci`). Tady se:
 *  - sekce řadí a schovávají (`aplikuj`), hub.js se ptá `ukazuje(id)`,
 *  - rychlé akce řadí, schovávají a doplňují o vlastní (`akce(kandidati)`
 *    volá hub.js renderActions se seznamem vestavěných a pluginových akcí),
 *  - kreslí okno „Upravit panel vpravo“ (`uprav`) — tlačítko nahoře v panelu,
 *    Nastavení → Vzhled a Nastavení → Odpovědi a paměť.
 *
 * Nastavení drží hub (hub-config, klíč `pravy_panel`), takže v prostoru na
 * serveru má každý své. Poslední stav se navíc pamatuje v localStorage, aby
 * panel při načtení neposkočil do výchozího pořadí.
 */
'use strict';

(function (global) {
  const LS = 'hub-pravy-panel';
  const ZAKLAD = {sekce: ['prehled', 'akce', 'stopky'], skryte_sekce: [], poradi_akci: [], skryte_akce: [], vlastni: []};
  const NAZVY = {
    prehled: ['Průběh', 'Postup, soubory a poznámky chatu, sdílení a přenos na server.'],
    akce: ['Rychlé akce', 'Tlačítka v chatu s Claudem — vestavěné, z pluginů i tvoje.'],
    stopky: ['Stopky', 'Měření času do Clockify u otevřené složky.'],
  };
  const TYPY = [
    ['prompt', 'Poslat zprávu do chatu'],
    ['slash', 'Spustit příkaz (/…)'],
    ['url', 'Otevřít odkaz'],
    ['agent', 'Nový chat s agentem'],
  ];
  // Stejné jako hub/pravy_panel.py IKONY — server jiné nevezme.
  let IKONY = ['i-bolt', 'i-star', 'i-note', 'i-bulb', 'i-chart', 'i-globe', 'i-mail', 'i-image',
               'i-folder', 'i-book', 'i-search', 'i-deploy', 'i-push', 'i-status', 'i-terminal',
               'i-agent', 'i-users', 'i-clock', 'i-bell', 'i-check', 'i-compose', 'i-download',
               'i-save', 'i-play', 'i-phone', 'i-laptop', 'i-hub', 'i-plus'];
  let LIMITY = {vlastni: 20, nazev: 40, text: 2000, slash: 300, url: 2000};

  let io = null;                 // hub.js: api, toast, runSlash, openUrl, novyChat, renderActions, showActionbar
  let N = nactiMistne();         // nastavení (vždy úplné)
  let posledni = [];             // poslední kandidáti z hub.js (i schované), seřazení
  const pluginSekce = new Map(); // 'plugin:…' → {nazev, wrap, telo}

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  const ico = (name) => '<svg class="ico" aria-hidden="true"><use href="#' + name + '"/></svg>';
  const api = (cesta, telo) => (io && io.api ? io.api(cesta, telo) : global.api(cesta, telo));
  const toast = (t) => (io && io.toast ? io.toast(t) : global.toast && global.toast(t));
  // Id akce z pluginu a sekce pluginu: jen [a-z0-9._-] (hub/pravy_panel.py AKCE_RE).
  const slug = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9._-]+/g, '-').replace(/^[^a-z0-9]+|-+$/g, '').slice(0, 60) || 'x';
  const vlozitJen = (t) => /[:…]\s*$/.test(String(t || ''));

  function uplne(n) {
    const o = {};
    for (const k of Object.keys(ZAKLAD)) o[k] = Array.isArray(n && n[k]) ? n[k].slice() : ZAKLAD[k].slice();
    return o;
  }
  function nactiMistne() {
    try { return uplne(JSON.parse(localStorage.getItem(LS) || 'null')); } catch (_) { return uplne(null); }
  }
  function prevezmi(d) {
    if (!d || !d.nastaveni) return;
    N = uplne(d.nastaveni);
    if (Array.isArray(d.ikony) && d.ikony.length) IKONY = d.ikony;
    if (d.limity) LIMITY = Object.assign({}, LIMITY, d.limity);
    try { localStorage.setItem(LS, JSON.stringify(N)); } catch (_) { /* plné / soukromé okno */ }
    aplikuj();
    if (io && io.renderActions) io.renderActions();
  }
  async function nacti() {
    try { prevezmi(await api('pravy-panel')); } catch (_) { /* starší hub — zůstane výchozí */ }
    return N;
  }
  async function uloz(zmena, nahradit) {
    const d = await api('pravy-panel', {nastaveni: zmena || {}, nahradit: !!nahradit});
    if (d && d.error) throw new Error(d.error);
    prevezmi(d);
    return N;
  }

  /* ── Panel: pořadí a viditelnost sekcí ───────────────────────────────── */

  const bar = () => document.getElementById('actionbar');
  const ukazuje = (id) => !N.skryte_sekce.includes(id);

  function hlava() {
    const b = bar();
    if (!b) return;
    let h = b.querySelector(':scope > .pvp-hlava');
    if (!h) {
      h = el('div', 'pvp-hlava');
      const u = el('button', 'pvp-upravit');
      u.type = 'button';
      u.id = 'pvp-upravit';
      u.title = 'Upravit panel vpravo: sekce, pořadí a vlastní akce';
      u.setAttribute('aria-label', 'Upravit panel vpravo');
      u.innerHTML = ico('i-compose') + '<span>Upravit</span>';
      u.onclick = () => uprav();
      h.appendChild(u);
      if (global.HubRozlozeni) {
        const r = el('button', 'pvp-upravit');
        r.type = 'button';
        r.id = 'pvp-rozlozeni';
        r.title = 'Přeskládat okno: přesunout bloky a změnit jejich velikost';
        r.innerHTML = ico('i-rozlozeni') + '<span>Rozložení</span>';
        r.onclick = () => HubRozlozeni.uprav();
        h.appendChild(r);
      }
      b.prepend(h);
    }
  }

  function aplikuj() {
    const b = bar();
    if (!b) return;
    hlava();
    // Přeskládané okno řadí a rozmisťuje bloky samo (rozlozeni.js), tady zbývá jen schování.
    const RZ = global.HubRozlozeni && HubRozlozeni.aktivni() ? HubRozlozeni : null;
    const wraps = Array.from(RZ ? document.querySelectorAll('.pvp-sekce') : b.querySelectorAll(':scope > .pvp-sekce'));
    const pos = (w, i) => { const k = N.sekce.indexOf(w.dataset.sekce); return k < 0 ? 1000 + i : k; };
    const chci = wraps.map((w, i) => [pos(w, i), w]).sort((a, c) => a[0] - c[0]).map(([, w]) => w);
    // Přesouvat jen při změně — přesun v DOM by vzal fokus poli v Průběhu.
    if (!RZ && chci.some((w, i) => w !== wraps[i])) chci.forEach((w) => b.appendChild(w));
    for (const w of wraps) w.classList.toggle('pvp-skryta', !ukazuje(w.dataset.sekce));
    if (RZ) RZ.aplikuj();
    if (io && io.showActionbar) io.showActionbar();
  }

  /* Sekce pluginu appky (pluginy.js api.sekce): vrátí prvek, do kterého si
     plugin kreslí. Panel se ukáže, jakmile v něm něco je. */
  function registrujSekci(pluginId, opts) {
    const id = 'plugin:' + slug(pluginId) + (opts && opts.id ? ':' + slug(opts.id) : '');
    if (pluginSekce.has(id)) return pluginSekce.get(id).telo;
    const nazev = String((opts && (opts.nazev || opts.label)) || pluginId);
    const wrap = el('div', 'pvp-sekce pvp-plugin');
    wrap.dataset.sekce = id;
    const lbl = el('div', 'barlabel', nazev);
    const telo = el('div', 'pvp-plugin-telo');
    wrap.append(lbl, telo);
    const b = bar();
    if (b) b.appendChild(wrap);
    pluginSekce.set(id, {nazev, wrap, telo});
    new MutationObserver(() => { if (io && io.showActionbar) io.showActionbar(); })
      .observe(telo, {childList: true});
    aplikuj();
    return telo;
  }
  /* Má některá viditelná sekce pluginu obsah? (hub.js showActionbar) */
  function pluginyMajiObsah() {
    let neco = false;
    for (const [id, s] of pluginSekce) {
      const ma = s.telo.childElementCount > 0;
      s.wrap.hidden = !ma;
      if (ma && ukazuje(id)) neco = true;
    }
    return neco;
  }

  /* ── Rychlé akce ─────────────────────────────────────────────────────── */

  /* Kandidáti z hub.js ({id, label, icon, run, title, cls}) + vlastní akce,
     seřazené podle uloženého pořadí. Vrací jen viditelné; všechny si pamatuje
     pro okno Upravit. */
  function akce(kandidati) {
    const list = (kandidati || []).map((a) => {
      const id = String(a.id || '');
      const m = /^plugin:([^:]*):(.*)$/.exec(id);
      return Object.assign({}, a, {id: m ? 'plugin:' + slug(m[1]) + ':' + slug(m[2]) : id});
    });
    for (const v of N.vlastni) {
      list.push({id: 'vlastni:' + v.id, label: v.nazev, icon: v.ikona || 'i-bolt', vlastni: v,
                 title: popisVlastni(v), cls: 'pvp-vlastni', run: () => spust(v)});
    }
    const por = N.poradi_akci;
    posledni = list.map((a, i) => [por.indexOf(a.id) < 0 ? 1000 + i : por.indexOf(a.id), a])
      .sort((x, y) => x[0] - y[0]).map(([, a]) => a);
    return posledni.filter((a) => !N.skryte_akce.includes(a.id));
  }

  function popisVlastni(v) {
    const t = String(v.text || '');
    if (v.typ === 'url') return 'Otevře ' + t;
    if (v.typ === 'slash') return 'Spustí ' + t;
    if (v.typ === 'agent') {
      const a = agentPodleId(v.agent);
      return 'Nový chat s agentem ' + (a ? a.nazev : '') + (t ? ': ' + t : '');
    }
    return (vlozitJen(t) ? 'Vloží do pole: ' : 'Pošle do chatu: ') + t;
  }

  function agentPodleId(id) {
    const P = global.HubPostavy;
    if (P && P.agent) return P.agent(id);
    return null;
  }

  /* Spuštění vlastní akce. Zpráva končící „:“ nebo „…“ se jen vloží do pole
     k dopsání (stejně jako rychlé zprávy na úvodu a úvodní zprávy agentů). */
  async function spust(v) {
    const t = String(v.text || '');
    if (!io) return;
    if (v.typ === 'prompt') {
      io.runSlash(vlozitJen(t) ? t.replace(/\s*$/, ' ') : t + '\r');
    } else if (v.typ === 'slash') {
      io.runSlash(vlozitJen(t) ? t.replace(/\s*[:…]\s*$/, '') + ' ' : t + '\r');
    } else if (v.typ === 'url') {
      if (!/^https?:\/\/[^\s]+$/i.test(t)) return toast('Odkaz musí začínat http:// nebo https://.');
      io.openUrl(t);
    } else if (v.typ === 'agent') {
      let a = agentPodleId(v.agent);
      if (!a) {
        try { a = ((await api('agenti')).agenti || []).find((x) => x.id === v.agent) || null; } catch (_) { a = null; }
      }
      if (!a) return toast('Agent pro akci „' + v.nazev + '“ už neexistuje — uprav ji v panelu vpravo.');
      const vloz = t && vlozitJen(t);
      const tab = io.novyChat(a, vloz ? '' : t);
      if (vloz && tab) {
        let pokusu = 0;
        const c = setInterval(() => {
          if (++pokusu > 60) return clearInterval(c);
          if (tab.composer && tab.composer.run(t.replace(/\s*$/, ' '))) clearInterval(c);
        }, 250);
      }
    }
  }

  /* ── Okno „Upravit panel vpravo“ ─────────────────────────────────────── */

  let okno = null;
  let poZavreni = [];            // čekající na zavření okna (uprav() vrací Promise)

  function uprav() {
    if (okno) { okno.focus(); return new Promise((r) => poZavreni.push(r)); }
    const zavreno = new Promise((r) => poZavreni.push(r));
    const wrap = el('div', 'onb pvp-modal');
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-labelledby', 'pvp-titulek');
    const box = el('div', 'onb-box pvp-box');
    box.tabIndex = -1;
    const head = el('div', 'onb-head');
    const tt = el('div');
    const t = el('div', 'onb-title', 'Upravit panel vpravo');
    t.id = 'pvp-titulek';
    tt.append(t, el('div', 'onb-sub', 'Co v panelu vidíš, v jakém pořadí a tvoje vlastní akce. Ukládá se samo.'));
    const x = el('button', 'pvp-x', '×');
    x.type = 'button';
    x.title = 'Zavřít';
    x.setAttribute('aria-label', 'Zavřít');
    head.append(tt, el('span', 'spacer'), x);
    const telo = el('div', 'onb-body pvp-telo');
    const stav = el('div', 'pvp-stav', '');
    stav.setAttribute('role', 'status');
    const foot = el('div', 'pvp-foot');
    const reset = el('button', 'btn ghost', 'Vrátit na výchozí');
    reset.type = 'button';
    const hotovo = el('button', 'btn primary', 'Hotovo');
    hotovo.type = 'button';
    foot.append(reset, el('span', 'spacer'), stav, hotovo);
    box.append(head, telo, foot);
    wrap.appendChild(box);
    document.body.appendChild(wrap);
    const predtim = document.activeElement;
    okno = box;

    const zavri = () => {
      wrap.remove();
      const cekaji = poZavreni;
      poZavreni = [];
      for (const r of cekaji) r(N);
      okno = null;
      document.removeEventListener('keydown', esc, true);
      if (predtim && predtim.focus && document.contains(predtim)) predtim.focus();
    };
    const esc = (ev) => {
      if (!okno) return;
      if (ev.key === 'Tab') {
        // Fokus zůstává v okně (Tab z posledního prvku jde na první a naopak).
        const prvky = Array.from(box.querySelectorAll('button, input, select, textarea, [tabindex="0"]'))
          .filter((n) => !n.disabled && n.offsetParent !== null);
        if (!prvky.length) return;
        const prvni = prvky[0], konecny = prvky[prvky.length - 1];
        if (ev.shiftKey && (document.activeElement === prvni || !box.contains(document.activeElement))) {
          ev.preventDefault(); konecny.focus();
        } else if (!ev.shiftKey && (document.activeElement === konecny || !box.contains(document.activeElement))) {
          ev.preventDefault(); prvni.focus();
        }
        return;
      }
      if (ev.key !== 'Escape') return;
      // Esc v rozepsaném formuláři zavře jen formulář.
      const f = telo.querySelector('.pvp-form');
      ev.stopPropagation();
      ev.preventDefault();
      if (f && f.contains(document.activeElement)) { f.zrus(); return; }
      zavri();
    };
    document.addEventListener('keydown', esc, true);
    x.onclick = zavri;
    hotovo.onclick = zavri;
    let dolu = false;
    wrap.addEventListener('pointerdown', (ev) => { dolu = ev.target === wrap; });
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap && dolu) zavri(); });

    const hlas = (text, druh) => {
      stav.textContent = text;
      stav.className = 'pvp-stav' + (druh ? ' ' + druh : '');
    };
    let fronta = Promise.resolve();
    const ulozit = (zmena, nahradit) => {
      hlas('Ukládám…');
      fronta = fronta.then(async () => {
        try {
          await uloz(zmena, nahradit);
          hlas('Uloženo ✓', 'ok');
          return true;
        } catch (err) {
          hlas('Neuloženo: ' + err.message, 'chyba');
          await nacti();
          return false;
        }
      });
      return fronta;
    };

    reset.onclick = async () => {
      if (!reset.dataset.jiste) {
        reset.dataset.jiste = '1';
        reset.textContent = 'Opravdu? Smaže i vlastní akce';
        setTimeout(() => { delete reset.dataset.jiste; reset.textContent = 'Vrátit na výchozí'; }, 4000);
        return;
      }
      delete reset.dataset.jiste;
      reset.textContent = 'Vrátit na výchozí';
      if (await ulozit({}, true)) kresli();
    };

    function kresli() {
      const fokus = document.activeElement && document.activeElement.dataset
        ? document.activeElement.dataset.pvpFokus : '';
      telo.textContent = '';
      telo.append(skupinaSekci(), skupinaAkci());
      if (fokus) {
        const f = telo.querySelector('[data-pvp-fokus="' + CSS.escape(fokus) + '"]');
        if (f && !f.disabled) f.focus();
        else if (f) { const r = f.closest('.pvp-radek'); const b = r && r.querySelector('.pvp-posun:not([disabled])'); if (b) b.focus(); }
      }
    }

    /* Sekce: zaškrtnutí = vidět, tah nebo šipky = pořadí. */
    function skupinaSekci() {
      const sk = el('section', 'pvp-skupina');
      const h = el('h3', 'pvp-skupina-nazev', 'Sekce');
      h.id = 'pvp-h-sekce';
      sk.appendChild(h);
      const b = bar();
      const ids = N.sekce.slice();
      for (const w of (b ? document.querySelectorAll('.pvp-sekce') : [])) {
        if (!ids.includes(w.dataset.sekce)) ids.push(w.dataset.sekce);
      }
      const radky = ids.filter((id) => NAZVY[id] || pluginSekce.has(id)).map((id) => ({
        id,
        nazev: NAZVY[id] ? NAZVY[id][0] : pluginSekce.get(id).nazev,
        popis: NAZVY[id] ? NAZVY[id][1] : 'Sekce z pluginu appky.',
        videt: ukazuje(id),
      }));
      sk.appendChild(seznam(radky, 'pvp-h-sekce', {
        prepni: (id, on) => ulozit({skryte_sekce: on ? N.skryte_sekce.filter((s) => s !== id) : N.skryte_sekce.concat(id)}),
        serad: (poradi) => ulozit({sekce: poradi}),
      }));
      return sk;
    }

    /* Rychlé akce: vestavěné a z pluginů jen schovat a řadit, vlastní i upravit a smazat. */
    function skupinaAkci() {
      const sk = el('section', 'pvp-skupina');
      const h = el('h3', 'pvp-skupina-nazev', 'Rychlé akce');
      h.id = 'pvp-h-akce';
      sk.appendChild(h);
      sk.appendChild(el('p', 'pvp-pozn',
        'Ukazují se v chatu s Claudem. Zpráva končící dvojtečkou nebo „…“ se jen vloží do pole, ať ji dopíšeš.'));
      const radky = posledni.map((a) => ({
        id: a.id, nazev: a.label, ikona: a.icon || 'i-bolt', vlastni: a.vlastni || null,
        popis: a.vlastni ? popisVlastni(a.vlastni) : (a.id.startsWith('plugin:') ? 'Z pluginu appky' : a.title || ''),
        videt: !N.skryte_akce.includes(a.id),
      }));
      if (radky.length) {
        sk.appendChild(seznam(radky, 'pvp-h-akce', {
          prepni: (id, on) => ulozit({skryte_akce: on ? N.skryte_akce.filter((s) => s !== id) : N.skryte_akce.concat(id)}),
          serad: (poradi) => ulozit({poradi_akci: poradi}),
          uprav: (r) => formular(sk, r.vlastni),
          smaz: (r) => ulozit({vlastni: N.vlastni.filter((v) => v.id !== r.vlastni.id)}).then(kresli),
        }));
      } else {
        sk.appendChild(el('p', 'pvp-pozn', 'Zatím tu žádné akce nejsou.'));
      }
      const pridat = el('button', 'btn ghost pvp-pridat', '+ Přidat vlastní akci');
      pridat.type = 'button';
      pridat.dataset.pvpFokus = 'pridat';
      pridat.disabled = N.vlastni.length >= LIMITY.vlastni;
      if (pridat.disabled) pridat.title = 'Vlastních akcí může být nejvýš ' + LIMITY.vlastni + '.';
      pridat.onclick = () => formular(sk, null);
      sk.appendChild(pridat);
      return sk;
    }

    /* Seznam řádků s tahem (myš i prst — pointer events, ne HTML5 drag, ten na
       dotyku nejede), zaškrtnutím a šipkami nahoru/dolů pro klávesnici. */
    function seznam(radky, nadpisId, ops) {
      const ul = el('ul', 'pvp-seznam');
      ul.setAttribute('aria-labelledby', nadpisId);
      const poradi = () => Array.from(ul.children).map((li) => li.dataset.id);
      radky.forEach((r, i) => {
        const li = el('li', 'pvp-radek' + (r.videt ? '' : ' vypnuto'));
        li.dataset.id = r.id;
        const tah = el('span', 'pvp-tah');
        tah.innerHTML = '<svg viewBox="0 0 10 16" aria-hidden="true"><circle cx="3" cy="3" r="1.4"/><circle cx="7" cy="3" r="1.4"/>' +
          '<circle cx="3" cy="8" r="1.4"/><circle cx="7" cy="8" r="1.4"/><circle cx="3" cy="13" r="1.4"/><circle cx="7" cy="13" r="1.4"/></svg>';
        tah.title = 'Přetáhni pro změnu pořadí';
        const lbl = el('label', 'pvp-zaskrt');
        const cb = el('input');
        cb.type = 'checkbox';
        cb.checked = r.videt;
        cb.dataset.pvpFokus = 'cb:' + r.id;
        cb.onchange = () => { li.classList.toggle('vypnuto', !cb.checked); ops.prepni(r.id, cb.checked); };
        const txt = el('span', 'pvp-text');
        const nazev = el('span', 'pvp-nazev');
        if (r.ikona) nazev.insertAdjacentHTML('afterbegin', ico(r.ikona));
        nazev.appendChild(el('span', null, r.nazev));
        if (r.vlastni) nazev.appendChild(el('span', 'pvp-stitek', 'vlastní'));
        txt.appendChild(nazev);
        if (r.popis) { const p = el('span', 'pvp-popis', r.popis); p.title = r.popis; txt.appendChild(p); }
        lbl.append(cb, txt);
        const ovl = el('span', 'pvp-ovl');
        const posun = (smer) => {
          const b = el('button', 'pvp-posun');
          b.type = 'button';
          b.innerHTML = smer < 0 ? '<span aria-hidden="true">↑</span>' : '<span aria-hidden="true">↓</span>';
          const co = (smer < 0 ? 'Posunout nahoru: ' : 'Posunout dolů: ') + r.nazev;
          b.title = co;
          b.setAttribute('aria-label', co);
          b.dataset.pvpFokus = (smer < 0 ? 'nahoru:' : 'dolu:') + r.id;
          b.disabled = smer < 0 ? i === 0 : i === radky.length - 1;
          b.onclick = () => {
            const p = poradi();
            const k = p.indexOf(r.id);
            const j = k + smer;
            if (j < 0 || j >= p.length) return;
            [p[k], p[j]] = [p[j], p[k]];
            ops.serad(p).then(() => { kresli(); hlas('Posunuto ✓', 'ok'); });
          };
          return b;
        };
        ovl.append(posun(-1), posun(1));
        if (r.vlastni && ops.uprav) {
          const u = el('button', 'pvp-posun');
          u.type = 'button';
          u.innerHTML = ico('i-compose');
          u.title = 'Upravit: ' + r.nazev;
          u.setAttribute('aria-label', 'Upravit: ' + r.nazev);
          u.onclick = () => ops.uprav(r);
          const s = el('button', 'pvp-posun pvp-smaz', '×');
          s.type = 'button';
          s.title = 'Smazat: ' + r.nazev;
          s.setAttribute('aria-label', 'Smazat: ' + r.nazev);
          s.onclick = () => {
            if (!s.dataset.jiste) {
              s.dataset.jiste = '1';
              s.classList.add('jiste');
              s.textContent = 'Smazat?';
              setTimeout(() => { delete s.dataset.jiste; s.classList.remove('jiste'); s.textContent = '×'; }, 3500);
              return;
            }
            ops.smaz(r);
          };
          ovl.append(u, s);
        }
        li.append(tah, lbl, ovl);
        ul.appendChild(li);
        tahni(ul, li, tah, () => ops.serad(poradi()).then(kresli));
      });
      return ul;
    }

    /* Formulář vlastní akce (nová, nebo úprava `v`). */
    function formular(sk, v) {
      const stary = telo.querySelector('.pvp-form');
      if (stary) stary.zrus();
      const f = el('form', 'pvp-form');
      f.noValidate = true;
      f.appendChild(el('div', 'pvp-form-nazev', v ? 'Upravit akci' : 'Nová akce'));
      const pole = (popis, vstup, pozn) => {
        const l = el('label', 'pvp-f');
        l.append(el('span', 'pvp-f-popis', popis), vstup);
        if (pozn) l.appendChild(el('small', 'pvp-f-pozn', pozn));
        f.appendChild(l);
        return l;
      };
      const naz = el('input', 'set-input');
      naz.type = 'text';
      naz.maxLength = LIMITY.nazev;
      naz.required = true;
      naz.placeholder = 'Třeba „Shrň den“';
      naz.value = v ? v.nazev : '';
      pole('Popisek', naz);

      // Ikona: skupina přepínačů (šipky mezi nimi jako u radio buttonů).
      let ikona = (v && v.ikona) || 'i-bolt';
      const mriz = el('div', 'pvp-ikony');
      mriz.setAttribute('role', 'radiogroup');
      mriz.setAttribute('aria-label', 'Ikona');
      const kresliIkony = () => {
        for (const b of mriz.children) {
          const on = b.dataset.ikona === ikona;
          b.classList.toggle('on', on);
          b.setAttribute('aria-checked', on ? 'true' : 'false');
          b.tabIndex = on ? 0 : -1;
        }
      };
      IKONY.forEach((ik) => {
        const b = el('button', 'pvp-ikona');
        b.type = 'button';
        b.dataset.ikona = ik;
        b.setAttribute('role', 'radio');
        b.setAttribute('aria-label', ik.replace(/^i-/, ''));
        b.title = ik.replace(/^i-/, '');
        b.innerHTML = ico(ik);
        b.onclick = () => { ikona = ik; kresliIkony(); };
        b.onkeydown = (ev) => {
          const k = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[ev.key];
          if (!k) return;
          ev.preventDefault();
          const i = (IKONY.indexOf(ikona) + k + IKONY.length) % IKONY.length;
          ikona = IKONY[i];
          kresliIkony();
          mriz.children[i].focus();
        };
        mriz.appendChild(b);
      });
      kresliIkony();
      const lIk = el('div', 'pvp-f');
      lIk.append(el('span', 'pvp-f-popis', 'Ikona'), mriz);
      f.appendChild(lIk);

      const typ = el('select', 'set-select');
      for (const [k, t] of TYPY) typ.appendChild(Object.assign(el('option', null, t), {value: k}));
      typ.value = (v && v.typ) || 'prompt';
      pole('Co udělá', typ);

      const agentSel = el('select', 'set-select');
      const agentPole = pole('Agent', agentSel);
      const text = el('textarea', 'set-input pvp-textarea');
      text.rows = 3;
      text.value = v ? (v.text || '') : '';
      const textPole = pole('Zpráva', text);
      const textPopis = textPole.querySelector('.pvp-f-popis');
      const textPozn = el('small', 'pvp-f-pozn');
      textPole.appendChild(textPozn);

      const nactiAgenty = async () => {
        let list = (global.HubPostavy && HubPostavy.seznam && HubPostavy.seznam()) || [];
        if (!list.length) { try { list = (await api('agenti')).agenti || []; } catch (_) { list = []; } }
        agentSel.textContent = '';
        if (!list.length) {
          agentSel.appendChild(Object.assign(el('option', null, 'Zatím nemáš žádného agenta'), {value: ''}));
        }
        for (const a of list) {
          agentSel.appendChild(Object.assign(el('option', null, a.nazev), {value: a.id}));
        }
        if (v && v.agent) agentSel.value = v.agent;
      };
      const podleTypu = () => {
        const k = typ.value;
        agentPole.hidden = k !== 'agent';
        if (k === 'agent') nactiAgenty();
        text.rows = k === 'prompt' || k === 'agent' ? 3 : 1;
        text.maxLength = k === 'slash' ? LIMITY.slash : k === 'url' ? LIMITY.url : LIMITY.text;
        text.inputMode = k === 'url' ? 'url' : 'text';
        textPopis.textContent = {prompt: 'Zpráva', slash: 'Příkaz', url: 'Adresa', agent: 'První zpráva (nepovinná)'}[k];
        text.placeholder = {prompt: 'Třeba „Shrň, co jsme dnes udělali.“ nebo „Přelož do angličtiny:“',
                            slash: '/status, nebo /screenshot… (s „…“ jen vloží a doplníš)',
                            url: 'https://…', agent: 'Prázdné = jen otevře chat'}[k];
        textPozn.textContent = k === 'url' ? 'Jen odkazy http:// a https://.'
          : k === 'slash' ? 'Končí-li „:“ nebo „…“, příkaz se jen napíše do pole, ať doplníš zbytek.'
          : 'Končí-li dvojtečkou nebo „…“, zpráva se jen vloží do pole k dopsání.';
      };
      typ.onchange = podleTypu;
      podleTypu();

      const chyba = el('div', 'pvp-chyba');
      chyba.setAttribute('role', 'alert');
      chyba.hidden = true;
      const tl = el('div', 'pvp-form-tl');
      const zrus = el('button', 'btn ghost', 'Zrušit');
      zrus.type = 'button';
      const ok = el('button', 'btn primary', v ? 'Uložit akci' : 'Přidat akci');
      ok.type = 'submit';
      tl.append(zrus, ok);
      f.append(chyba, tl);
      const kotva = sk.querySelector('.pvp-pridat');
      f.zrus = () => {
        f.remove();
        if (kotva) { kotva.hidden = false; kotva.focus(); }
      };
      zrus.onclick = f.zrus;
      const ukazChybu = (t, kde) => { chyba.textContent = t; chyba.hidden = false; if (kde) kde.focus(); };
      f.onsubmit = async (ev) => {
        ev.preventDefault();
        chyba.hidden = true;
        const k = typ.value;
        const nova = {id: v ? v.id : '', nazev: naz.value.trim(), ikona, typ: k, text: text.value.trim()};
        if (!nova.nazev) return ukazChybu('Napiš popisek.', naz);
        if (k === 'agent') {
          nova.agent = agentSel.value;
          if (!nova.agent) return ukazChybu('Vyber agenta (nejdřív si ho založ v Agentech vlevo).', agentSel);
        } else if (!nova.text) {
          return ukazChybu(k === 'url' ? 'Napiš adresu.' : k === 'slash' ? 'Napiš příkaz.' : 'Napiš zprávu.', text);
        }
        if (k === 'url' && !/^https?:\/\/[^\s/?#]+/i.test(nova.text)) {
          return ukazChybu('Odkaz musí začínat http:// nebo https:// a mít doménu.', text);
        }
        const seznamV = v ? N.vlastni.map((x) => (x.id === v.id ? nova : x)) : N.vlastni.concat(nova);
        ok.disabled = true;
        try {
          const d = await api('pravy-panel', {nastaveni: {vlastni: seznamV}});
          if (d && d.error) throw new Error(d.error);
          prevezmi(d);
          hlas('Uloženo ✓', 'ok');
          kresli();
          const p = telo.querySelector('.pvp-pridat');
          if (p) p.focus();
        } catch (err) {
          ukazChybu(err.message);
        } finally {
          ok.disabled = false;
        }
      };
      sk.insertBefore(f, kotva);
      if (kotva) kotva.hidden = true;
      f.scrollIntoView({block: 'nearest'});
      naz.focus();
    }

    kresli();
    box.focus();
    // Čerstvý stav ze serveru (jiné okno mohlo mezitím změnit).
    nacti().then(() => { if (okno === box && !telo.querySelector('.pvp-form')) kresli(); });
    return zavreno;
  }

  /* Tah řádku: pointer events s capture, takže jede myš, pero i prst. Řádek
     se přesouvá v DOM hned, uloží se při puštění. */
  function tahni(ul, li, tah, hotovo) {
    tah.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0 && ev.pointerType === 'mouse') return;
      ev.preventDefault();
      tah.setPointerCapture(ev.pointerId);
      const start = Array.from(ul.children).indexOf(li);
      li.classList.add('tazeny');
      ul.classList.add('tahne');
      const pohyb = (e) => {
        const y = e.clientY;
        // Přesouvají se sousedé, ne tažený řádek: vyjmutí z DOM by mu sebralo
        // pointer capture a tah by skončil hned po prvním kroku.
        const deti = Array.from(ul.children);
        const ja = deti.indexOf(li);
        let cil = ja;
        deti.forEach((jiny, i) => {
          if (jiny === li) return;
          const r = jiny.getBoundingClientRect();
          if (i < ja && y < r.top + r.height / 2 && i < cil) cil = i;
          if (i > ja && y > r.top + r.height / 2) cil = Math.max(cil, i);
        });
        for (let k = ja; k > cil; k--) ul.insertBefore(li.previousElementSibling, li.nextElementSibling);
        for (let k = ja; k < cil; k++) ul.insertBefore(li.nextElementSibling, li);
        // Okraj okna: posouvat seznam, ať jde táhnout i v dlouhém seznamu.
        const sc = ul.closest('.pvp-telo');
        if (sc) {
          const r = sc.getBoundingClientRect();
          if (y < r.top + 30) sc.scrollTop -= 8;
          else if (y > r.bottom - 30) sc.scrollTop += 8;
        }
      };
      const konec = () => {
        tah.removeEventListener('pointermove', pohyb);
        tah.removeEventListener('pointerup', konec);
        tah.removeEventListener('pointercancel', konec);
        tah.removeEventListener('lostpointercapture', konec);
        li.classList.remove('tazeny');
        ul.classList.remove('tahne');
        if (Array.from(ul.children).indexOf(li) !== start) hotovo();
      };
      tah.addEventListener('pointermove', pohyb);
      tah.addEventListener('pointerup', konec);
      tah.addEventListener('pointercancel', konec);
      tah.addEventListener('lostpointercapture', konec);
    });
  }

  /* Jedna věta do Nastavení: co je vidět a kolik vlastních akcí. */
  function shrnuti() {
    const ids = N.sekce.filter((id) => NAZVY[id] || pluginSekce.has(id));
    const vidi = ids.filter(ukazuje).map((id) => (NAZVY[id] ? NAZVY[id][0] : pluginSekce.get(id).nazev));
    const n = N.vlastni.length;
    return (vidi.length ? 'Vidíš: ' + vidi.join(', ') : 'Všechny sekce jsou schované') +
      (n ? ' · ' + (n === 1 ? '1 vlastní akce' : n < 5 ? n + ' vlastní akce' : n + ' vlastních akcí') : '') + '.';
  }

  /* Tlačítko do Nastavení → Vzhled, které otevře úpravu. Po
     zavření okna přepíše shrnutí v řádku Nastavení (`[data-pvp-shrnuti]`). */
  function tlacitko(text) {
    const b = el('button', 'btn ghost', text || 'Upravit panel vpravo…');
    b.type = 'button';
    b.onclick = () => uprav().then(() => {
      const sk = b.closest('.set-row, .prz-skupina');
      const p = sk && sk.querySelector('[data-pvp-shrnuti], .set-row-desc');
      if (p) p.textContent = shrnuti() + (p.dataset.pvpShrnuti ? ' ' + p.dataset.pvpShrnuti : '');
    });
    return b;
  }

  /* hub.js po startu: funkce, kterými se akce spouští a panel překresluje. */
  function start(opts) {
    io = opts || null;
    aplikuj();
    return nacti();
  }

  global.HubPravyPanel = {
    start, nacti, uloz, uprav, aplikuj, akce, ukazuje, registrujSekci, pluginyMajiObsah, shrnuti, tlacitko,
    get nastaveni() { return N; },
  };

  // Pořadí z paměti prohlížeče hned, ať panel při načtení neposkočí.
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => aplikuj());
  else aplikuj();
})(window);
