/* Prostor na serveru — přihlášení z appky a přechod okna na bránu.
 *
 * Appka má dvě místa, kde může hub běžet: tady na počítači, nebo na serveru
 * v prostoru, který patří jen tobě. Tenhle modul je všechno, co je spojuje:
 *
 *  - `panel()`   adresa a „Přihlásit se“: hub adresu ověří a otevře přihlášení
 *                serveru v prohlížeči. `okno()` je totéž v malém okně.
 *  - `go()`      okno přejde do prostoru na serveru a appka si to zapamatuje.
 *  - `prihlaseni()` celá obrazovka přihlášení: bez něj appka na počítači nejede.
 *  - `gate()`    obrazovka při startu, když se na server nedalo rovnou přejít
 *                (neodpovídá, přihlášení vypršelo).
 *  - `backTo()`  z hubu na serveru zpátky na počítač (`mode`: local, logout,
 *                pocitac = jen změnit přístup Clauda na počítač a vrátit se,
 *                predplatne = propojit Clauda s předplatným a vrátit se).
 *
 * Cesta zpátky: při přechodu na server se do adresy přidá `#local=<adresa
 * hubu na počítači>`. Fragment prohlížeč serveru neposílá, takže token hubu na
 * počítači neskončí v logu nginx; hub na serveru si ho uloží do sessionStorage
 * a „Počítač“ v čipu místa pak vede sem.
 */
'use strict';

(function (global) {

  const LOCAL_KEY = 'hub.localBack';
  // Verze appky na počítači, která okno do prostoru poslala (`#…&app=`).
  // Prostor je vždycky nový, appka u člověka může být starší — a co nezná,
  // to po návratu na počítač tiše přeskočí a okno problikne zpátky.
  const APP_KEY = 'hub.appVersion';
  const CIL_KEY = 'hub.cil';

  /* Místo na serveru vybrané čipem v počítači: {vstoupit: id prostoru (0 = svůj, null = už
     jsme v něm), firma: zkratka nebo null, text rozepsaný na úvodu}. Vybere se jednou. */
  function nechCil(c) {
    try { sessionStorage.setItem(CIL_KEY, JSON.stringify(c)); } catch (_) { /* bez úložiště */ }
  }
  function takeCil() {
    try {
      const v = sessionStorage.getItem(CIL_KEY);
      sessionStorage.removeItem(CIL_KEY);
      return v ? JSON.parse(v) : null;
    } catch (_) { return null; }
  }

  // Věta od serveru (česky) projde; výpadek spojení nebo syrový výpis
  // (Failed to fetch, HTTP 502, Traceback…) se nahradí lidskou větou.
  function friendly(where, e) {
    console.warn('server.js: ' + where, e);
    const msg = (e && e.message) || '';
    if (!msg || e instanceof TypeError || msg.length > 200 ||
        /^HTTP \d|fetch|NetworkError|Traceback|Error:|<html/i.test(msg)) {
      return 'Server teď neodpovídá, zkus to za chvíli.';
    }
    return msg;
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function hostOf(url) {
    try { return new URL(url).host; } catch (_) { return url || ''; }
  }

  /* Okno appky vs. telefon přes Tailscale. Na server se přechází jen z okna
     na počítači — telefon má bránu otevírat napřímo. */
  function isAppWindow() {
    return ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);
  }

  /* ── na serveru: odkud se přišlo ─────────────────────────────────────────── */
  function captureLocal() {
    const m = /(?:^#|&)local=([^&]+)/.exec(location.hash);
    if (!m) return false;
    let back = '';
    try { back = decodeURIComponent(m[1]); } catch (_) { return; }
    // Jen hub na tomhle počítači. Odkaz s `#local=` na cizí web by jinak
    // z „Zpět na počítač" udělal přesměrování kamkoli.
    try {
      const u = new URL(back);
      if (u.protocol !== 'http:' ||
          !['127.0.0.1', 'localhost'].includes(u.hostname)) return;
      sessionStorage.setItem(LOCAL_KEY, u.toString());
      const app = /&app=([0-9.]{1,20})(?:&|$)/.exec(location.hash);
      // Appka před 2.14.1 verzi neposílala — prázdná = starší.
      sessionStorage.setItem(APP_KEY, app ? app[1] : '');
      // Appka chce rovnou do cizího prostoru (Správa předplatného…): hub ho po načtení otevře.
      const vst = /&vstoupit=(\d{1,9})(?:&|$)/.exec(location.hash);
      const fir = /&firma=([a-z0-9_-]{0,40})(?:&|$)/i.exec(location.hash);
      const txt = /&text=([^&]*)/.exec(location.hash);
      if (vst) {
        nechCil({vstoupit: Number(vst[1]), firma: fir ? fir[1] : null,
                 text: txt ? decodeURIComponent(txt[1]) : ''});
      }
      /* Navíc i trvale: sessionStorage zmizí s oknem, a když se appka otevře rovnou na serveru
         (pamatuje si ho) nebo vznikne druhé okno, cesta zpátky na počítač by chyběla. */
      // Jen od 2.120 (stálý port a token hubu na počítači): starší hub po každém restartu
      // dostane jinou adresu a uložený odkaz by vedl na mrtvý port.
      const ver = app ? app[1].split('.').map((n) => parseInt(n, 10) || 0) : [];
      const stabilni = ver.length >= 2 && (ver[0] > 2 || (ver[0] === 2 && ver[1] >= 120));
      try {
        if (stabilni) {
          localStorage.setItem(LOCAL_KEY, u.toString());
          localStorage.setItem(APP_KEY, app[1]);
        } else {
          localStorage.removeItem(LOCAL_KEY);
          localStorage.removeItem(APP_KEY);
        }
      } catch (_) { /* bez localStorage zůstane jen sessionStorage */ }
    } catch (_) { /* bez sessionStorage cesta zpátky prostě nebude */ }
    history.replaceState(null, '', location.pathname + location.search);
    return true;
  }

  function localBack() {
    try {
      const ses = sessionStorage.getItem(LOCAL_KEY);
      if (ses) return ses;
    } catch (_) { /* dál */ }
    try { return localStorage.getItem(LOCAL_KEY) || ''; } catch (_) { return ''; }
  }

  /* Umí appka na počítači, ze které okno přišlo, aspoň verzi `min`? */
  function appAtLeast(min) {
    let have = '';
    try { have = sessionStorage.getItem(APP_KEY) || localStorage.getItem(APP_KEY) || ''; } catch (_) { return false; }
    const num = (v) => String(v).split('.').map((n) => parseInt(n, 10) || 0);
    const a = num(have), b = num(min);
    if (!have) return false;
    for (let i = 0; i < 3; i++) {
      if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
    }
    return true;
  }

  /* Blok „nejdřív aktualizuj appku" pro nastavení v prostoru. */
  function oldAppNote() {
    const box = document.createElement('div');
    const note = document.createElement('div');
    note.className = 'set-warn';
    note.textContent = '! Aplikace v tomhle počítači je starší a tohle ještě neumí.';
    const how = document.createElement('div');
    how.className = 'set-note';
    how.textContent = 'Aktualizuj ji: tlačítkem se vrátíš na počítač, tam Nastavení → ' +
      'Aktualizace → Aktualizovat. Pak aplikaci zavři a otevři znovu.';
    const row = document.createElement('div');
    row.className = 'set-row';
    const b = document.createElement('button');
    b.className = 'btn primary';
    b.textContent = 'Na počítač aktualizovat aplikaci';
    b.onclick = () => backTo('local');
    row.appendChild(b);
    box.append(note, how, row);
    return box;
  }

  /* Odchod okna na jinou adresu (počítač ↔ server, jiný prostor). Appka mezitím drží
     obrázek okna (desktop/main.js, nasadKryt), ať nic neproblikne; jinde se prostě přejde. */
  const PRECHOD_KEY = 'hub.prechod';
  function prisloOdjinud() {                     // jen přechod, ne nové otevření okna
    try {
      const kdy = Number(sessionStorage.getItem(PRECHOD_KEY)) || 0;
      sessionStorage.removeItem(PRECHOD_KEY);
      return Date.now() - kdy < 60000;
    } catch (_) { return false; }
  }

  function zakryj() {
    const app = global.hubApp;
    if (!app || !app.prechod) return null;
    return Promise.race([Promise.resolve(app.prechod()).catch(() => {}), new Promise((r) => setTimeout(r, 1500))]);
  }

  // `kryt` = obrázek už se chystá (zakryj), dokud se čeká na adresu.
  /* Jeden odchod naráz: další klepnutí by rozdělanou navigaci jen utnulo a začalo znovu
     (stalo se 1. 1. 2027: dvanáct přihlášení za devět vteřin a žádná stránka).
     Když se stránka do NACTENI_MS nevymění, zkusí se to ještě jednou; kód v adrese už
     nastavil přihlášení, takže druhý pokus vede rovnou dovnitř. Pak se to řekne. */
  const NACTENI_MS = 12000;
  let odchazi = false;
  async function prejdi(url, kryt) {
    if (odchazi) return;
    odchazi = true;
    global.HUB_LEAVING = true;
    try { sessionStorage.setItem(PRECHOD_KEY, String(Date.now())); } catch (_) { /* bez paměti */ }
    await (kryt || zakryj());
    location.href = url;
    let pokus = 1;
    const hlidac = () => {
      if (pokus++ === 1) {
        location.replace(url);
        setTimeout(hlidac, NACTENI_MS);
        return;
      }
      odchazi = false;
      global.HUB_LEAVING = false;
      if (global.hubApp && global.hubApp.hotovo) global.hubApp.hotovo();
      if (global.toast) {
        global.toast('Stránka se nenačetla. Zkus to znovu, a kdyby to nešlo, Aladina u hodin ukonči a otevři znovu.');
      }
    };
    setTimeout(hlidac, NACTENI_MS);
  }
  // Návrat tlačítkem Zpět vytáhne stránku z paměti i s příznakem „odcházím“.
  global.addEventListener('pageshow', (e) => { if (e.persisted) odchazi = false; });

  /* Nová stránka je vykreslená → appka obrázek sundá, nejdéle po PRECHOD_MS. */
  const PRECHOD_MS = 5000;
  function poNacteni(hotovo) {
    const app = global.hubApp;
    if (!app || !app.hotovo) return;
    const od = Date.now();
    const zkus = () => {
      let je = false;
      try { je = hotovo(); } catch (_) { /* ještě se načítá */ }
      if (!je && Date.now() - od < PRECHOD_MS) { setTimeout(zkus, 40); return; }
      requestAnimationFrame(() => requestAnimationFrame(() => app.hotovo()));
    };
    zkus();
  }

  /* `mode`: 'local' = zůstat na počítači, 'logout' = odhlásit appku. */
  function backTo(mode) {
    const base = localBack();
    if (!base) return false;
    const u = new URL(base);
    if (mode) u.searchParams.set('mode', mode);
    prejdi(u.toString());
    return true;
  }

  /* ── na počítači: přejít na server ───────────────────────────────────────── */
  let bezi = null;
  function go(io, opts) {
    if (odchazi) return Promise.resolve({ok: true});
    if (!bezi) {
      if (io.toast) io.toast('Otevírám server…');
      bezi = prejitNaServer(io, opts).finally(() => { bezi = null; });
    }
    return bezi;
  }

  async function prejitNaServer(io, opts) {
    // Jednou, před prvním vstupem do prostoru: smí Claude ze serveru sahat
    // i na tenhle počítač? Bez odpovědi by o tom člověk nevěděl.
    const cfg = io.state && io.state.config;
    if (global.HubPocitac && cfg && !cfg.gateway_user && !cfg.pocitac_asked) {
      await global.HubPocitac.ask(io);
    }
    // Claude v prostoru bez klíče API a bez přihlášení: propojit ho s
    // předplatným rovnou tady, v prohlížeči stačí kliknout na Authorize.
    if (global.HubPredplatne && cfg && !cfg.gateway_user) {
      await global.HubPredplatne.ensure(io);
    }
    const kryt = zakryj();
    const zustan = () => { if (kryt) kryt.then(() => global.hubApp.hotovo()); };
    let res;
    try { res = await io.api('account', {action: 'connect'}); } catch (e) { zustan(); throw e; }
    if (!res.url) { zustan(); return res; }   // {error, kind}
    const here = new URL(location.href);
    here.hash = '';
    here.searchParams.delete('mode');
    // Odchod je záměr, ne zavírání okna: taby na počítači běží dál a nemá se
    // ptát „opravdu odejít?" ani ukládat postup (viz hub.js, beforeunload).
    const version = (io.state && io.state.version && io.state.version.version) || '';
    await prejdi(res.url + '#local=' + encodeURIComponent(here.toString()) +
      '&app=' + encodeURIComponent(version) +
      (opts && opts.vstoupit !== undefined ? '&vstoupit=' + Number(opts.vstoupit) +
        '&firma=' + encodeURIComponent(opts.firma || '') + '&text=' + encodeURIComponent((opts.text || '').slice(0, 8000)) : ''), kryt);
    return {ok: true};
  }

  /* ── adresa → přihlásit v prohlížeči ─────────────────────────────────────── */
  /* Obrázek, odkud adresu vzít: okno prohlížeče s Aladinem a zvýrazněnou adresou.
     Kreslený, ať sedí ke světlému i tmavému vzhledu a neukazuje ničí server. */
  function kdeJeAdresa() {
    const f = el('figure', 'srv-kde');
    const okno = el('div', 'srv-kde-okno');
    okno.setAttribute('aria-hidden', 'true');
    const karty = el('div', 'srv-kde-karty');
    karty.append(el('i'), el('i'), el('i'), el('span', 'srv-kde-karta', 'Aladin'));
    const lista = el('div', 'srv-kde-lista');
    const adresa = el('span', 'srv-kde-adresa');
    adresa.append(el('b', null, 'https://aladin.firma.cz'), el('span', null, '/'));
    lista.append(el('span', 'srv-kde-sipky', '‹  ›'), adresa);
    okno.append(karty, lista);
    f.append(okno, el('figcaption', null, 'Otevři Aladina v prohlížeči a zkopíruj adresu z horního řádku.'));
    return f;
  }

  /* Jediná cesta k přihlášení v celé appce: adresa a tlačítko. Adresu ověří hub
     (account.browser_start), heslo, Google, passkey, kód i registrace jsou na stránce
     serveru v prohlížeči a tady se jen čeká, až tam člověk skončí.
     opts: {server, onReady(stav účtu), hned: rovnou otevřít prohlížeč,
            onCancel: co po „Zrušit“ (jinak zpátky na adresu)} */
  function panel(io, opts) {
    opts = opts || {};
    const box = el('div', 'srv');
    const form = el('form', 'srv-form');
    const addr = el('input', 'srv-input');
    addr.type = 'text';
    addr.id = 'srv-adresa-' + Math.random().toString(36).slice(2, 8);
    addr.placeholder = 'např. https://aladin.firma.cz';
    addr.autocomplete = 'url';
    addr.inputMode = 'url';
    addr.spellcheck = false;
    addr.setAttribute('autocapitalize', 'off');
    addr.value = opts.server ? hostOrUrl(opts.server) : '';
    const label = el('label', 'srv-label', 'Adresa serveru');
    label.htmlFor = addr.id;
    const err = el('div', 'srv-status err');
    err.setAttribute('role', 'alert');
    err.hidden = true;
    const login = el('button', 'btn primary', 'Přihlásit se');
    login.type = 'submit';
    form.append(kdeJeAdresa(), label, addr, err, login);

    const wait = el('div', 'srv-ceka');
    wait.hidden = true;
    const text = el('div', 'srv-ceka-text', 'Dokonči přihlášení v prohlížeči');
    text.setAttribute('role', 'status');
    // Prohlížeč se nepodařilo otevřít: odkaz ke zkopírování.
    const rucne = el('div', 'srv-odkaz');
    const odkaz = el('input', 'srv-input');
    odkaz.readOnly = true;
    odkaz.setAttribute('aria-label', 'Odkaz na přihlášení');
    odkaz.onfocus = () => odkaz.select();
    const kopie = el('button', 'btn ghost', 'Zkopírovat');
    kopie.type = 'button';
    kopie.onclick = async () => {
      try { await io.copy(odkaz.value); io.toast('Odkaz zkopírován.'); } catch (_) { odkaz.focus(); }
    };
    rucne.append(odkaz, kopie);
    const znovu = el('button', 'btn ghost', 'Otevřít znovu');
    znovu.type = 'button';
    const zrusit = el('button', 'btn ghost', 'Zrušit');
    zrusit.type = 'button';
    const tl = el('div', 'srv-tl');
    tl.append(znovu, zrusit);
    wait.append(text, rucne, tl);
    box.append(form, wait);

    let cekani = 0;                // číslo běžícího čekání, zrušení ho zvedne

    function chyba(veta) {
      err.textContent = veta || '';
      err.hidden = !veta;
    }
    function zpet(veta) {
      cekani++;
      wait.hidden = true;
      form.hidden = false;
      login.disabled = false;
      chyba(veta);
      if (box.isConnected) addr.focus();
    }
    async function otevri(url) {
      let ok = false;
      if (isAppWindow()) {
        try { ok = (await io.api('open-path', {path: url, overit: true})).ok; } catch (_) { /* ukáže se odkaz */ }
      } else {
        ok = !!window.open(url, '_blank');       // appka otevřená z jiného zařízení
      }
      odkaz.value = url;
      rucne.hidden = !!ok;
      text.textContent = ok ? 'Dokonči přihlášení v prohlížeči' : 'Otevři tenhle odkaz v prohlížeči a dokonči přihlášení';
      znovu.hidden = !ok;
    }

    async function start() {
      const mine = ++cekani;
      login.disabled = true;
      chyba('');
      try {
        const st = await io.api('account', {action: 'browser-start', server: addr.value.trim()});
        if (mine !== cekani) return;
        if (st.error) return zpet(st.error);
        rucne.hidden = true;
        form.hidden = true;
        wait.hidden = false;
        znovu.onclick = () => otevri(st.url);
        await otevri(st.url);
        for (let i = 0; i < 300; i++) {                     // asi 10 minut, déle odkaz neplatí
          await new Promise((r) => setTimeout(r, 2000));
          if (mine !== cekani || !box.isConnected) return;
          const res = await io.api('account', {action: 'browser-poll', server: st.server, n: st.n});
          if (mine !== cekani) return;
          if (res.error) return zpet(res.error);
          if (res.stav === 'hotovo') {
            cekani++;
            if (opts.onReady) await opts.onReady(res);
            return;
          }
        }
        zpet('Přihlášení vypršelo. Zkus to znovu.');
      } catch (e) {
        if (mine === cekani) zpet(friendly('login', e));
      }
    }
    form.onsubmit = (ev) => { ev.preventDefault(); if (!login.disabled) start(); };
    addr.oninput = () => chyba('');
    zrusit.onclick = () => { zpet(''); if (opts.onCancel) opts.onCancel(); };

    if (opts.hned && opts.server) {
      form.hidden = true;
      wait.hidden = false;
      rucne.hidden = true;
      start();
    } else setTimeout(() => (addr.value ? login : addr).focus(), 0);
    return box;
  }

  /* Totéž v malém okně: vypršelé přihlášení, další server. Vrátí stav účtu, nebo null. */
  let oknoRoot = null;
  function okno(io, opts) {
    opts = opts || {};
    if (oknoRoot) return Promise.resolve(null);
    return new Promise((resolve) => {
      const root = el('div', 'onb srv-okno');
      const box = el('div', 'onb-box');
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      box.setAttribute('aria-label', 'Přihlášení');
      const head = el('div', 'onb-head');
      const x = el('button', 'set-x', '×');
      x.type = 'button';
      x.title = 'Zavřít (Esc)';
      x.setAttribute('aria-label', 'Zavřít');
      head.append(el('div', 'onb-title', opts.server ? 'Přihlášení' : 'Přidat server'), el('span', 'spacer'), x);
      const telo = el('div', 'onb-body');
      const zavri = (res) => {
        document.removeEventListener('keydown', klavesa, true);
        root.remove();
        oknoRoot = null;
        resolve(res || null);
      };
      const klavesa = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); zavri(); } };
      x.onclick = () => zavri();
      telo.appendChild(panel(io, {server: opts.server, hned: !!opts.server, onReady: zavri,
                                  onCancel: opts.server ? () => zavri() : null}));
      box.append(head, telo);
      root.appendChild(box);
      document.addEventListener('keydown', klavesa, true);
      document.body.appendChild(root);
      oknoRoot = root;
    });
  }

  /* https://host → host; cokoli s cestou nebo portem nechat, jak je. */
  function hostOrUrl(url) {
    try {
      const u = new URL(url);
      return u.protocol === 'https:' && u.pathname === '/' ? u.host : url;
    } catch (_) { return url || ''; }
  }

  /* ── bez přihlášení jen přihlášení ────────────────────────────────────────── */
  /* Celá obrazovka přes appku (hub/account.py, zamceno). `start` = stránka se už
     načetla bez přihlášení, po něm se načte znovu a taby z minula se vrátí. Jinak
     přihlášení skončilo za běhu: stránka pod tím zůstává, jak je — běžící práce jede
     dál a rozepsaný text nezmizí — a po přihlášení se obrazovka jen sundá. */
  let prihlRoot = null;
  let podTim = [];
  function prihlaseni(io, opts) {
    opts = opts || {};
    if (prihlRoot) return prihlRoot;
    const cfg = (io.state && io.state.config) || {};
    const root = el('div', 'onb srv-prihl');
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-modal', 'true');
    root.setAttribute('aria-label', 'Přihlášení');
    root.innerHTML = `
      <div class="srv-prihl-in">
        <svg class="srv-prihl-znak" viewBox="17 25 1220 1220" aria-hidden="true"><use href="#i-aladin"/></svg>
        <h1>Přihlas se do Aladina</h1>
        <div class="srv-prihl-telo"></div>
      </div>`;
    root.dataset.start = opts.start ? '1' : '';
    root.querySelector('.srv-prihl-telo').appendChild(panel(io, {server: cfg.gw_server, onReady: odemkni}));
    // Pod přihlášením se nedá nikam dostat ani klávesnicí.
    podTim = [...document.body.children].filter((n) => !n.inert && !/^(SCRIPT|STYLE|svg)$/.test(n.tagName));
    for (const n of podTim) n.inert = true;
    document.body.appendChild(root);
    prihlRoot = root;
    return root;
  }

  /* Přihlášeno tady, nebo v jiném okně téhle appky. */
  function odemkni() {
    if (!prihlRoot) return;
    if (prihlRoot.dataset.start) {
      global.HUB_LEAVING = true;             // není to odchod, jen nové načtení
      location.reload();
      return;
    }
    prihlRoot.remove();
    prihlRoot = null;
    for (const n of podTim) n.inert = false;
    podTim = [];
  }

  /* ── při startu: na server se nedalo rovnou ──────────────────────────────── */
  /* opts: {onLocal(), note}. Zavře se sama, jen když člověk zvolí počítač —
     jinak z ní okno odchází na server. */
  function gate(io, opts) {
    opts = opts || {};
    const state = io.state || {};
    const cfg = state.config || {};
    const root = el('div', 'onb srv-gate');
    root.innerHTML = `
      <div class="onb-box">
        <div class="onb-head">
          <span class="onb-mark">
            <svg viewBox="0 0 24 24" width="34" height="34"><use href="#i-hub"/></svg>
          </span>
          <div>
            <div class="onb-title">Server</div>
            <div class="onb-sub"></div>
          </div>
        </div>
        <div class="onb-body"></div>
        <div class="onb-foot">
          <button class="btn ghost srv-local">Pracovat na počítači</button>
          <span class="spacer"></span>
          <button class="btn primary srv-retry" hidden>Zkusit znovu</button>
        </div>
      </div>`;
    const sub = root.querySelector('.onb-sub');
    const body = root.querySelector('.onb-body');
    const retry = root.querySelector('.srv-retry');
    sub.textContent = cfg.gw_server ? hostOf(cfg.gw_server) : '';
    document.body.appendChild(root);

    root.querySelector('.srv-local').onclick = async () => {
      try { await io.api('account', {action: 'local'}); } catch (_) { /* jen volba */ }
      if (state.config) state.config.server_mode = false;
      root.remove();
      if (opts.onLocal) opts.onLocal();
    };

    function busy(text) {
      body.textContent = '';
      retry.hidden = true;
      body.appendChild(el('p', 'onb-lead', text));
    }

    function offline(note) {
      body.textContent = '';
      body.appendChild(el('div', 'srv-status err', '! Server teď neodpovídá'));
      body.appendChild(el('p', 'onb-lead', note ||
        'Spojení se serverem se nepodařilo navázat.'));
      body.appendChild(el('p', 'onb-note',
        'Na počítači můžeš pracovat hned. Až bude server zpátky, přejdeš na něj ' +
        'dole u pole na psaní, kde se vybírá, kde chat běží.'));
      retry.hidden = false;
      retry.focus();
    }

    function login(status, note) {
      // Bez přihlášení k žádnému serveru se nepracuje ani na počítači (hub/account.py, zamceno).
      if (status.zamceno || cfg.zamceno) {
        root.remove();
        return prihlaseni(io, {start: true});
      }
      body.textContent = '';
      retry.hidden = true;
      if (note) body.appendChild(el('div', 'srv-status warn', note));
      body.appendChild(panel(io, {
        server: status.server || cfg.gw_server,
        onReady: connect,
      }));
    }

    async function connect() {
      busy('Otevírám tvůj prostor…');
      const res = await go(io).catch((e) => ({error: friendly('go', e), kind: 'offline'}));
      if (res.ok) return;
      if (res.kind === 'auth') return login({}, res.error);
      offline(res.error);
    }

    async function run() {
      busy('Připojuji se k ' + (hostOf(cfg.gw_server) || 'serveru') + '…');
      let st;
      try {
        st = await io.api('account', {action: 'status', quick: true});
      } catch (e) {
        return offline(friendly('status', e));
      }
      if (!st.server) return login(st);
      if (st.offline) return offline(st.note);
      if (!st.logged_in) return login(st, opts.note || st.note);
      return connect();
    }

    retry.onclick = run;
    if (opts.loggedOut) login({}, opts.note); else run();
    return root;
  }

  global.HubServer = {takeCil, nechCil, captureLocal, localBack, backTo, go, prejdi, prisloOdjinud, poNacteni, panel, okno, gate, prihlaseni, odemkni,
                      isAppWindow, hostOf, appAtLeast, oldAppNote, friendly};

})(window);
