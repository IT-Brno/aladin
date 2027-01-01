/* Claude na vlastním předplatném — a na víc předplatných jednoho člověka
 * (hub/predplatne.py, gateway/predplatna.py, /gw/claude).
 *
 * Aby Claude v prostoru na serveru fungoval bez klíče API, propojí ho appka na
 * počítači s předplatným toho člověka: spustí `claude setup-token`, v prohlížeči
 * stačí kliknout na Authorize a token odejde rovnou bráně.
 *
 * Předplatných může mít člověk víc (Max v práci, Pro doma). Když jednomu dojde
 * týdenní limit, přepne jedním klikem na druhé a po obnovení zpátky. U každého
 * je vidět skutečný limit (5 h a týden) — počítá ho brána, token z ní neodejde.
 * Na počítači totéž pro Claude Code v tabech: běžné přihlášení (/login) zůstává
 * výchozí, další předplatná si appka pamatuje jen na tomhle počítači.
 *
 * Tenhle modul je všechno, co z toho je vidět:
 *
 *  - `ensure(io)`      před vstupem do prostoru (server.js, go): když Claude
 *                      v prostoru nemá na čem jet, rovnou spustí propojení.
 *  - `connect(io)`     karta s průběhem — čeká na prohlížeč, nabídne odkaz
 *                      a pole na kód, kdyby se prohlížeč neotevřel.
 *  - `panel(io)`       na počítači v Nastavení → Předplatné: předplatná v prostoru.
 *  - `lokalBlock(io)`  na počítači v Nastavení → Předplatné: předplatná pro Claude
 *                      Code na tomhle počítači.
 *  - `serverBlock(io)` v prostoru v Nastavení → Předplatné.
 *
 * Vedle vlastních předplatných má server svoje (spravují je administrátoři
 * tamtéž, predplatne-sprava.js). Člověk vidí jeden seznam: „Předplatné
 * serveru“ se stavem a společným limitem a pod ním osobní (`zeServeru`);
 * používá se právě jedno.
 *  - `notice(io)`      v prostoru po načtení: předplatné je připojené, ale
 *                      běžící prostor ho dostane až restartem.
 *  - `hlidej(io)`      po načtení: drží seznam pro rychlé přepnutí
 *                      (`menuItem` v ⋯ a v nabídce modelu) a navrhne přepnutí,
 *                      když aktivnímu předplatnému dochází týdenní limit.
 */
'use strict';

(function (global) {

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  // Technický detail chyby (HTTP 502, Failed to fetch…) patří do konzole,
  // člověk dostane lidskou větu.
  // Věta od serveru (česky) projde; výpadek spojení nebo syrový výpis
  // (Failed to fetch, HTTP 502, Traceback…) se nahradí lidskou větou.
  function friendly(where, e) {
    console.warn('predplatne.js: ' + where, e);
    const msg = (e && e.message) || '';
    if (!msg || e instanceof TypeError || msg.length > 200 ||
        /^HTTP \d|fetch|NetworkError|Traceback|Error:|<html/i.test(msg)) {
      return 'Server teď neodpovídá, zkus to za chvíli.';
    }
    return msg;
  }

  function date(ts) {
    const d = new Date(ts * 1000);
    return d.getDate() + '. ' + (d.getMonth() + 1) + '. ' + d.getFullYear();
  }

  const MODES = {
    predplatne: 'Claude v prostoru jede na tvém předplatném Claude.',
    api: 'Claude v prostoru jede na firemním účtu.',
    ucet: 'Claude je v prostoru přihlášený tvým účtem.',
    zadne: 'Claude v prostoru ještě není přihlášený.',
  };

  function popisRezimu(st) {
    if (st.zdroj === 'server' && st.server_chybi) return 'Předplatné serveru teď není k dispozici.';
    if (st.zdroj === 'server' && st.mode === 'predplatne') return 'Claude v prostoru jede na předplatném serveru.';
    if (st.zdroj === 'server' && st.mode === 'api') return 'Claude v prostoru jede na klíči API serveru.';
    return MODES[st.mode];
  }

  const DNY = ['po', 'út', 'st', 'čt', 'pá', 'so', 'ne'];
  // Od kolika % týdenního limitu aktivního předplatného navrhnout přepnutí —
  // a pod kolika % má jiné předplatné „volno“.
  const NAVRH_OD = 90;
  const VOLNO_POD = 75;
  const HLIDAT_MS = 10 * 60 * 1000;
  const ZAMITNUTO_KEY = 'hub-predplatne-navrh-ne';

  /* ── limity ──────────────────────────────────────────────────────────────── */
  function procenta(okno) {
    return okno && typeof okno.pct === 'number' ? Math.round(okno.pct) : null;
  }

  function kdyObnovi(iso) {
    const t = Date.parse(iso || '');
    if (!t) return '';
    const min = Math.max(0, Math.round((t - Date.now()) / 60000));
    if (min < 60) return 'obnoví se za ' + min + ' min';
    const h = Math.floor(min / 60);
    if (h < 24) return 'obnoví se za ' + h + ' h ' + (min % 60) + ' min';
    const d = new Date(t);
    return 'obnoví se ' + DNY[(d.getDay() + 6) % 7] + ' ' + d.getDate() + '. ' + (d.getMonth() + 1) +
      '. v ' + d.getHours() + ':' + String(d.getMinutes()).padStart(2, '0');
  }

  /* „týden 82 %, 5 h 10 %“ */
  function limitKratce(l) {
    if (!l || !l.ok) return '';
    const out = [];
    const w = procenta(l.week);
    const s = procenta(l.session);
    // Pevné mezery: v úzké nabídce se nesmí zalomit „5 h“ ani „82 %“.
    if (w != null) out.push('týden ' + w + ' %');
    if (s != null) out.push('5 h ' + s + ' %');
    return out.join(', ');
  }

  function stupen(p) {
    return p == null ? '' : p >= 95 ? 'nad' : p >= 80 ? 'blizko' : '';
  }

  function meter(nazev, okno) {
    const p = procenta(okno);
    const m = el('div', 'pd-meter ' + stupen(p));
    m.appendChild(el('span', 'pd-meter-k', nazev));
    const track = el('span', 'pd-meter-t');
    const fill = el('span', 'pd-meter-f');
    fill.style.width = Math.max(2, Math.min(100, p)) + '%';
    track.appendChild(fill);
    m.appendChild(track);
    m.appendChild(el('span', 'pd-meter-p', p + ' %'));
    // Na řádku jen krátce („za 2 h“, „čt 22:41“), celé po najetí myší.
    m.appendChild(el('span', 'pd-meter-kdy', kdyKratce(okno.resets)));
    const kdy = kdyObnovi(okno.resets);
    if (kdy) m.title = nazev + ' ' + p + ' % — ' + kdy;
    return m;
  }

  function kdyKratce(iso) {
    const t = Date.parse(iso || '');
    if (!t) return '';
    const min = Math.max(0, Math.round((t - Date.now()) / 60000));
    if (min < 60) return 'za ' + min + ' min';
    if (min < 24 * 60) return 'za ' + Math.round(min / 60) + ' h';
    const d = new Date(t);
    if (min < 6 * 24 * 60) return DNY[(d.getDay() + 6) % 7] + ' ' + d.getHours() + ':' + String(d.getMinutes()).padStart(2, '0');
    return d.getDate() + '. ' + (d.getMonth() + 1) + '.';
  }

  /* ── předplatné serveru a moje osobní v jednom seznamu ───────────────────── */
  const SERVER_CHYBI = {
    chybi: 'administrátor aktivní předplatné serveru odebral',
    neplatne: 'přihlášení předplatného serveru už neplatí',
    porucha: 'uložené údaje serveru jsou poškozené',
  };
  const JINE = {klic: 'Vlastní klíč API', prihlaseni: 'Vlastní přihlášení v prostoru'};

  /* Jedna věta k limitu: stačí, dochází, je pryč. */
  function limitVeta(l) {
    if (!l) return '';
    if (!l.ok) return l.chyba || 'Limit se nepodařilo zjistit.';
    const w = procenta(l.week);
    const s = procenta(l.session);
    const kdy = (o) => { const t = kdyObnovi(o.resets); return t ? ', ' + t : ''; };
    if (w != null && w >= 100) return 'Týdenní limit je vyčerpaný' + kdy(l.week) + '.';
    if (s != null && s >= 100) return 'Pětihodinový limit je vyčerpaný' + kdy(l.session) + '.';
    if (w != null && w >= 80) return 'Týdenní limit dochází, vyčerpáno ' + w + ' %' + kdy(l.week) + '.';
    if (s != null && s >= 80) return 'Pětihodinový limit dochází, vyčerpáno ' + s + ' %' + kdy(l.session) + '.';
    return w == null ? '' : 'Limit stačí, za týden vyčerpáno ' + w + ' %.';
  }

  function stupenLimitu(l) {
    if (!l) return '';
    if (!l.ok) return l.druh === 'vyprselo' ? 'nad' : 'blizko';
    const p = Math.max(procenta(l.week) || 0, procenta(l.session) || 0);
    return p >= 100 ? 'nad' : p >= 80 ? 'blizko' : '';
  }

  /* Pruh nahoře: na čem se teď jede a jestli to vystačí. `stupen`: '' | blizko | nad. */
  function pruh(zacatek, nazev, veta, jakMoc) {
    const b = el('div', 'pd-pruh ' + (jakMoc || ''));
    b.setAttribute('role', 'status');
    const t = el('div', 'pd-pruh-t', zacatek);
    if (nazev) t.appendChild(el('b', '', nazev));
    b.appendChild(t);
    if (veta) b.appendChild(el('div', 'pd-pruh-v', veta));
    return b;
  }

  /* Oba limity jednoho předplatného, nebo proč nejdou zjistit. */
  function limity(l) {
    const lim = el('div', 'pd-limits');
    if (l && l.ok) {
      if (l.week) lim.appendChild(meter('týden', l.week));
      if (l.session) lim.appendChild(meter('5 h', l.session));
    } else if (l) {
      lim.appendChild(el('span', 'pd-sub', l.chyba || 'Limit se nepodařilo zjistit.'));
    }
    return lim;
  }

  /* Název a e-mail předplatného. Resolve {label, email}, nebo null. */
  function upravit(it, opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      const root = el('div', 'onb pd-card');
      const box = el('form', 'onb-box');
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-label', opts.title || 'Upravit předplatné');
      const head = el('div', 'onb-head');
      head.appendChild(el('div', 'onb-title', opts.title || 'Upravit předplatné'));
      const body = el('div', 'onb-body pd-uprava');
      const pole = (popis, hodnota, misto, typ) => {
        const l = el('label', 'pd-pole');
        const i = el('input', 'set-input');
        i.type = typ || 'text';
        i.value = hodnota || '';
        i.placeholder = misto;
        i.maxLength = 120;
        i.autocomplete = 'off';
        l.append(el('span', '', popis), i);
        body.appendChild(l);
        return i;
      };
      const nazev = pole('Název, podle kterého ho poznáš', it.label, 'třeba Max práce');
      nazev.maxLength = 80;
      const email = pole('E-mail účtu Claude', it.email, 'nepovinné', 'email');
      if (!it.email) {
        body.appendChild(el('div', 'set-note', 'Claude u připojeného předplatného e-mail neprozradí, proto ho Aladin ' +
          'umí doplnit sám, jen když jsi tím účtem byl někdy přihlášený na tomhle počítači.'));
      }
      const foot = el('div', 'onb-foot');
      const zrusit = el('button', 'btn ghost', opts.nove ? 'Nechat tak' : 'Zrušit');
      zrusit.type = 'button';
      const ok = el('button', 'btn primary', 'Uložit');
      ok.type = 'submit';
      foot.append(zrusit, el('span', 'spacer'), ok);
      box.append(head, body, foot);
      root.appendChild(box);
      document.body.appendChild(root);
      nazev.focus();
      nazev.select();
      const konec = (x) => { document.removeEventListener('keydown', esc, true); root.remove(); resolve(x); };
      const esc = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); konec(null); } };
      document.addEventListener('keydown', esc, true);
      zrusit.onclick = () => konec(null);
      box.onsubmit = (ev) => {
        ev.preventDefault();
        if (!nazev.value.trim()) { nazev.focus(); return; }
        konec({label: nazev.value.trim(), email: email.value.trim()});
      };
    });
  }

  // Účet jede na serveru a server něco má (jinak platí běžné zobrazení účtu).
  function naServeru(st) {
    return !!st && st.zdroj === 'server' && !!st.server && st.server.stav !== 'zadne';
  }

  function maServer(st) {
    return !!st.server_povolen && !!st.server && st.server.stav !== 'zadne';
  }

  /* Výběr, na čem jet dál, když člověk odebírá používané. `volby` = [{id, label}].
     Resolve id, nebo null. */
  function vyberDalsi(nazev, volby) {
    return new Promise((resolve) => {
      const root = el('div', 'onb pd-card');
      const box = el('div', 'onb-box');
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-label', 'Na čem má Claude jet dál?');
      const head = el('div', 'onb-head');
      const titles = el('div');
      titles.appendChild(el('div', 'onb-title', 'Na čem má Claude jet dál?'));
      titles.appendChild(el('div', 'onb-sub', '„' + nazev + '“ se právě používá. Po odebrání se token smaže.'));
      head.appendChild(titles);
      const body = el('div', 'onb-body pd-list');
      const foot = el('div', 'onb-foot');
      const zrusit = el('button', 'btn ghost', 'Zrušit');
      const ok = el('button', 'btn primary', 'Odebrat a přepnout');
      ok.disabled = true;
      foot.append(zrusit, el('span', 'spacer'), ok);
      let vybrane = '';
      for (const v of volby) {
        const r = el('label', 'pd-item pd-volba');
        const i = el('input');
        i.type = 'radio';
        i.name = 'pd-dalsi';
        i.onchange = () => { vybrane = v.id; ok.disabled = false; };
        r.append(i, el('span', 'pd-label', v.label));
        body.appendChild(r);
      }
      const konec = (x) => { root.remove(); resolve(x); };
      zrusit.onclick = () => konec(null);
      ok.onclick = () => konec(vybrane);
      box.append(head, body, foot);
      root.appendChild(box);
      document.body.appendChild(root);
    });
  }

  /* ── jednotný tvar seznamu ───────────────────────────────────────────────── */
  /* {kde, items: [{id, label, sub, active, expires, expiring, pevne}], limity, pocita, raw}
     kde: 'server' = předplatná v prostoru (drží je brána),
          'lokal'  = Claude Code na tomhle počítači (id '' = běžné přihlášení). */
  function zeServeru(st) {
    st = st || {};
    // E-mail a tarif účtu zadává člověk (z tokenu je nezjistí ani Claude Code).
    let items = (st.predplatna || []).map((p) => Object.assign(
      {sub: [p.tarif_nazev, p.email].filter(Boolean).join(' · ')}, p));
    const limity = Object.assign({}, st.limity || {});
    const srv = st.server || {};
    if (!items.length && JINE[st.vlastni_jine]) {
      items = [{id: 'vlastni', label: JINE[st.vlastni_jine], pevne: true, odpojit: st.vlastni_jine,
                sub: st.vlastni_jine === 'klic' ? 'platí se podle spotřeby' : '',
                active: st.zdroj !== 'server' || !maServer(st)}];
    }
    if (maServer(st)) {
      items.unshift({id: 'server', label: 'Předplatné serveru', pevne: true, server: srv.stav,
        active: st.zdroj === 'server',
        sub: SERVER_CHYBI[srv.stav] ? 'Teď není k dispozici: ' + SERVER_CHYBI[srv.stav] + '.'
          : srv.stav === 'api' ? 'Klíč API serveru'
          : 'Limit je společný pro všechny, kdo na něm jedou.'});
      if (srv.limit) limity.server = srv.limit;
    }
    return {kde: 'server', items, limity,
            pocita: !!st.limity_pocita || (srv.stav === 'ok' && st.zdroj === 'server' && !srv.limit), raw: st};
  }

  function zPocitace(st) {
    st = st || {};
    const u = st.ucet || {};
    const dalsi = st.predplatna || [];
    const items = [];
    // Odhlášené běžné přihlášení jen překáží, když je na čem jiném jet.
    if (u.email || !dalsi.length || !st.aktivni) {
      items.push({id: '', label: 'Přihlášení v počítači', pevne: true, prihlaseni: true, prihlaseny: !!u.email,
                  active: !st.aktivni, email: u.email || '',
                  sub: u.email ? [u.plan, u.email].filter(Boolean).join(' · ') : 'Nikdo není přihlášený'});
    }
    for (const p of dalsi) items.push(Object.assign({sub: [p.tarif_nazev, p.email].filter(Boolean).join(' · ')}, p));
    return {kde: 'lokal', items, limity: st.limity || {}, pocita: !!st.limity_pocita, raw: st};
  }

  // Seznam se mění z víc míst (Nastavení, ⋯, návrh na přepnutí) — ať všechna
  // místa ukazují totéž, jde každá změna ven jako událost.
  function oznam(d) {
    global.dispatchEvent(new CustomEvent('hub-predplatne', {detail: d}));
  }

  // Odpověď na změnu (POST) limity nenese — nechat ty, co už jsou známé.
  function spoj(stare, nove) {
    if (!stare) return nove;
    return Object.assign({}, nove, {limity: Object.assign({}, stare.limity, nove.limity)});
  }

  function chyba(d) {
    if (d && d.error) throw new Error(d.error);
    return d;
  }

  /* ── odkud seznam bere data ──────────────────────────────────────────────── */
  /* V prostoru: okno mluví s bránou samo (cookie). */
  function srcProstor(io) {
    return {
      kde: 'server',
      load: async (limity, obnovit) => zeServeru(await gwClaude(undefined,
        limity ? '?limity=1&cekat=6' + (obnovit ? '&obnovit=1' : '') : '')),
      use: async (id) => zeServeru(await gwClaude(id === 'server' || id === 'vlastni'
        ? {zdroj: id} : {activate: id})),
      rename: async (id, label, email) => zeServeru(await gwClaude({rename: id, label, email})),
      odpojit: async (co) => zeServeru(await gwClaude(co === 'klic' ? {odpojit_klic: true} : {odhlasit_ucet: true})),
      remove: async (id, dalsi) => zeServeru(await gwClaude({remove: true, id, dalsi})),
      add: (replace) => pridatVProstoru(io, {replace}),
    };
  }

  /* Na počítači: předplatná v prostoru přes appku (token zařízení). */
  function srcPcServer(io) {
    async function stav(q) {
      const st = await io.api('predplatne' + q);
      const srv = (st && st.server) || {};
      if (srv.error) throw new Error(srv.error);
      return zeServeru(srv);
    }
    const post = async (payload) => zeServeru(chyba(await io.api('predplatne', payload)));
    return {
      kde: 'server',
      load: (limity, obnovit) => stav(limity ? '?limity=1' + (obnovit ? '&obnovit=1' : '') : ''),
      use: (id) => post(id === 'server' || id === 'vlastni'
        ? {action: 'server-zdroj', zdroj: id} : {action: 'server-aktivni', id}),
      rename: (id, label, email) => post({action: 'server-prejmenovat', id, label, email}),
      odpojit: (co) => post({action: 'server-odpojit', co}),
      remove: (id, dalsi) => post({action: 'server-odebrat', id, dalsi}),
      add: (replace) => connect(io, {cil: 'server', replace, dalsi: true}),
    };
  }

  /* Na počítači: předplatná pro Claude Code v tabech. */
  function srcLokal(io) {
    const post = async (payload) => zPocitace(chyba(await io.api('predplatne', payload)));
    return {
      kde: 'lokal',
      load: async (limity, obnovit) => zPocitace(chyba(await io.api('predplatne?lokal=1' +
        (limity ? '&limity=1' + (obnovit ? '&obnovit=1' : '') : '')))),
      use: (id) => post({action: 'lokal-aktivni', id}),
      rename: (id, label, email) => post({action: 'lokal-prejmenovat', id, label, email}),
      remove: (id, dalsi) => post(id ? {action: 'lokal-odebrat', id} : {action: 'lokal-odhlasit', dalsi}),
      add: (replace) => connect(io, {cil: 'lokal', replace, dalsi: true}),
    };
  }

  /* Přepnutí — ze seznamu, z nabídky i z návrhu. Nové zprávy jdou hned na
     nové předplatné; chaty, které zrovna pracují, doběhnou na původním a
     přepnou se, až skončí (hub Hub.prenacti_chaty). */
  async function prepni(io, src, id, label) {
    const d = await src.use(id);
    // Kdo si sám vybral téměř vyčerpané předplatné, ví proč — návrh na
    // přepnutí jinam ho do obnovení limitu otravovat nemá.
    const l = (d.limity && d.limity[id]) || (W.data && W.data.kde === src.kde && W.data.limity[id]);
    if (l && l.ok && procenta(l.week) >= NAVRH_OD) {
      try { localStorage.setItem(ZAMITNUTO_KEY, src.kde + '|' + id + '|' + (l.week.resets || '')); } catch (_) { /* soukromé okno */ }
    }
    oznam(d);
    const st = d.raw || {};
    let text = 'Nové zprávy půjdou z „' + label + '“. Rozdělaná práce doběhne na původním.';
    if (src.kde === 'server' && st.needs_restart) {
      text = 'Přepnuto na „' + label + '“ — projeví se po restartu prostoru (Nastavení → Předplatné).';
    } else if (src.kde === 'server' && st.running === false) {
      text = 'Claude v prostoru pojede na „' + label + '“.';
    }
    io.toast(text);
    return d;
  }

  function potvrdOdpojit() {
    return potvrd('Token se smaže; kdykoli ho můžeš připojit znovu.',
      {title: 'Odpojit předplatné?', ok: 'Odpojit', danger: true});
  }

  function potvrd(text, opts) {
    if (global.HubDialog) return global.HubDialog.confirm(text, opts);
    return Promise.resolve(global.confirm(text));
  }

  /* ── seznam předplatných (Nastavení → Předplatné) ────────────────────────── */
  /* opts.onData(d) — panel kolem seznamu se podle něj překreslí (režim, tlačítka). */
  function seznam(io, src, opts) {
    opts = opts || {};
    const box = el('div', 'pd-seznam');
    let data = null;
    let timer = null;
    let pokusy = 0;

    function prijmi(d) {
      data = spoj(data, d);
      kresli();
      if (opts.onData) opts.onData(data);
    }

    async function nacti(limity, obnovit) {
      clearTimeout(timer);
      try {
        prijmi(await src.load(limity, obnovit));
      } catch (e) {
        if (!data) {
          box.textContent = '';
          box.appendChild(el('div', 'set-note', friendly('load ' + src.kde, e)));
        }
        return;
      }
      // Limity zjišťuje server na pozadí — za chvíli se zeptat znovu, nejvýš párkrát.
      if (limity && data.pocita && pokusy++ < 6) {
        timer = setTimeout(() => { if (box.isConnected) nacti(true); }, 4000);
      }
    }

    function link(text, run, cls) {
      const b = el('button', 'pd-link' + (cls ? ' ' + cls : ''), text);
      b.type = 'button';
      b.onclick = run;
      return b;
    }

    function radek(it) {
      const r = el('div', 'pd-item' + (it.active ? ' on' : ''));
      const radio = el('button', 'pd-radio');
      radio.type = 'button';
      radio.setAttribute('role', 'radio');
      radio.setAttribute('aria-checked', it.active ? 'true' : 'false');
      radio.setAttribute('aria-label', (it.active ? 'Používá se: ' : 'Použít ') + it.label);
      radio.title = it.active ? 'Na tomhle teď Claude jede' : 'Přepnout na tohle';
      radio.onclick = () => { if (!it.active) pouzij(it); };
      r.appendChild(radio);

      const main = el('div', 'pd-main');
      const name = el('div', 'pd-name');
      name.appendChild(el('span', 'pd-label', it.label));
      if (it.active) name.appendChild(el('span', 'pd-tag', 'používá se'));
      main.appendChild(name);
      const sub = [];
      if (it.sub) sub.push(it.sub);
      if (it.expires) sub.push((it.expiring ? 'brzy vyprší, platí do ' : 'platí do ') + date(it.expires));
      if (sub.length) {
        main.appendChild(el('div', 'pd-sub' + (it.expiring || SERVER_CHYBI[it.server] ? ' warn' : ''), sub.join(' · ')));
      }

      const l = data.limity[it.id];
      const lim = limity(l);
      if (!l && data.pocita && it.id !== 'vlastni' && it.prihlaseny !== false && (!it.server || it.server === 'ok')) {
        lim.appendChild(el('span', 'pd-sub', 'Zjišťuji limit…'));
      }
      if (lim.children.length) main.appendChild(lim);

      if (it.prihlaseni && it.prihlaseny) {
        const acts = el('div', 'pd-acts');
        acts.append(link('Přepnout účet', () => prihlas()), link('Odebrat', () => odhlas(it), 'danger'));
        main.appendChild(acts);
      } else if (it.odpojit && src.odpojit) {
        const acts = el('div', 'pd-acts');
        acts.appendChild(link('Odebrat', () => odpoj(it), 'danger'));
        main.appendChild(acts);
      }
      if (!it.pevne) {
        const acts = el('div', 'pd-acts');
        acts.appendChild(link(it.email ? 'Upravit' : 'Doplnit e-mail', () => uprav(it)));
        // Token platí rok — znovu připojit má smysl, když vyprší nebo přestal platit.
        if (src.add && (it.expiring || (l && l.druh === 'vyprselo'))) {
          acts.appendChild(link('Připojit znovu', () => pridej(it.id)));
        }
        acts.appendChild(link('Odebrat', () => odeber(it), 'danger'));
        main.appendChild(acts);
      }
      r.appendChild(main);

      if (it.prihlaseni && !it.prihlaseny) {
        const b = el('button', 'btn ' + (data.items.length > 1 ? 'ghost' : 'primary') + ' pd-use', 'Přihlásit');
        b.onclick = () => prihlas();
        r.appendChild(b);
      } else if (!it.active) {
        const b = el('button', 'btn ghost pd-use', 'Použít');
        b.onclick = () => pouzij(it, b);
        r.appendChild(b);
      }
      return r;
    }

    function kresli() {
      box.textContent = '';
      const prazdne = !data.items.length;
      const sServerem = data.items.some((x) => x.id === 'server');
      if (!prazdne) {
        const list = el('div', 'pd-list');
        list.setAttribute('role', 'radiogroup');
        list.setAttribute('aria-label', 'Na kterém předplatném Claude jede');
        for (const it of data.items) {
          list.appendChild(radek(it));
          if (it.id === 'server' && data.items.length > 1) list.appendChild(el('div', 'pd-nadpis', 'Moje osobní'));
        }
        box.appendChild(list);
      }
      if (opts.pred) opts.pred(box, data);
      const row = el('div', 'pd-row pd-foot');
      if (src.add && opts.pridat !== false) {
        const b = el('button', 'btn ghost', sServerem ? '+ Přidat osobní předplatné'
          : '+ Přidat předplatné');
        b.onclick = () => pridej('');
        row.appendChild(b);
      }
      if (!prazdne) {
        const o = el('button', 'btn ghost pd-refresh', 'Obnovit limity');
        o.title = 'Zeptat se Anthropicu znovu (jinak se limity drží 5 minut)';
        o.onclick = () => { pokusy = 0; nacti(true, true); };
        row.appendChild(o);
      }
      if (row.children.length) box.appendChild(row);
    }

    async function pouzij(it, btn) {
      if (btn) btn.disabled = true;
      try {
        await prepni(io, src, it.id, it.label);
      } catch (e) {
        io.toast('Přepnout se nepovedlo: ' + friendly('use', e));
        if (btn) btn.disabled = false;
      }
    }

    async function uprav(it, nove) {
      const u = await upravit(it, nove ? {title: 'Předplatné je přidané', nove: true} : {});
      if (!u || (u.label === it.label && u.email === (it.email || ''))) return;
      try {
        oznam(await src.rename(it.id, u.label, u.email));
      } catch (e) {
        io.toast('Uložit se nepovedlo: ' + friendly('rename', e));
      }
    }

    function prihlas() {
      if (global.HubSettings && global.HubSettings.close) global.HubSettings.close();
      io.login();
    }

    /* Běžné přihlášení Claude Code odebrat = odhlásit ho z počítače. */
    async function odhlas(it) {
      const jine = data.items.filter((x) => x.id);
      let dalsi = '';
      if (it.active && jine.length > 1) {
        dalsi = await vyberDalsi(it.label, jine);
        if (!dalsi) return;
      } else {
        const text = 'Claude Code se na tomhle počítači odhlásí z účtu ' + it.email + ', i v terminálu. Zmizí i konektory ' +
          'z claude.ai, které k tomu účtu patří. ' + (!it.active ? ''
            : jine.length ? 'Nové chaty pak pojedou na „' + jine[0].label + '“.'
            : 'Jiné předplatné tu není, takže Claude nebude odpovídat, dokud se znovu nepřihlásíš.');
        if (!(await potvrd(text, {title: 'Odhlásit účet z počítače?', ok: 'Odhlásit', danger: true}))) return;
        dalsi = it.active && jine.length ? jine[0].id : '';
      }
      try {
        oznam(await src.remove('', dalsi));
        io.toast('Účet ' + it.email + ' je z počítače odhlášený.');
      } catch (e) {
        io.toast('Odhlásit se nepovedlo: ' + friendly('logout', e));
      }
    }

    /* Vlastní klíč API nebo přihlášení v prostoru. */
    async function odpoj(it) {
      const klic = it.odpojit === 'klic';
      if (!(await potvrd(klic ? 'Klíč patřící tomuhle účtu se ze serveru smaže. Zpátky ho může nastavit jen správce serveru.'
        : 'Claude v prostoru se odhlásí. Přihlásit se můžeš kdykoli znovu.',
        {title: 'Odebrat „' + it.label + '“?', ok: 'Odebrat', danger: true}))) return;
      try {
        oznam(await src.odpojit(it.odpojit));
        io.toast('Odebráno.');
      } catch (e) {
        io.toast('Odebrat se nepovedlo: ' + friendly('odpojit', e));
      }
    }

    async function odeber(it) {
      let text = 'Token se smaže; kdykoli ho můžeš přidat znovu.';
      let dalsi = '';
      // Používané osobní předplatné v prostoru: nic se nevybere samo.
      const volby = it.active && data.kde === 'server'
        ? data.items.filter((x) => x.id !== it.id && x.id !== 'vlastni' && (!x.server || !SERVER_CHYBI[x.server])) : [];
      if (volby.length > 1) {
        dalsi = await vyberDalsi(it.label, volby);
        if (!dalsi) return;
      } else {
        if (it.active && data.kde === 'lokal') {
          const pak = data.items.find((x) => x.id !== it.id && x.prihlaseny !== false);
          text = pak ? 'Nové chaty na tomhle počítači pak pojedou na „' + pak.label + '“.'
            : 'Jiné předplatné tu není, takže Claude nebude odpovídat, dokud se nepřihlásíš nebo nepřidáš jiné.';
        } else if (volby.length) {
          dalsi = volby[0].id;
          text = 'Claude pak pojede na „' + volby[0].label + '“.';
        } else if (it.active) {
          text = 'Claude v prostoru pak pojede přes firemní přístup, nebo se bude muset přihlásit.';
        }
        if (!(await potvrd(text, {title: 'Odebrat „' + it.label + '“?', ok: 'Odebrat', danger: true}))) return;
      }
      try {
        oznam(await src.remove(it.id, dalsi));
        io.toast('Předplatné „' + it.label + '“ je odebrané.');
      } catch (e) {
        io.toast('Odebrat se nepovedlo: ' + friendly('remove', e));
      }
    }

    async function pridej(replace) {
      const r = await src.add(replace || '');
      if (!r || !r.done) return;
      pokusy = 0;
      await nacti(true);
      // Nové předplatné hned pojmenovat a doplnit e-mail, když ho Aladin nepoznal sám.
      const it = !replace && r.id && data && data.items.find((x) => x.id === r.id);
      if (it) uprav(it, true);
    }

    const onEv = (ev) => {
      if (!box.isConnected && data) {
        global.removeEventListener('hub-predplatne', onEv);
        return;
      }
      if (ev.detail && ev.detail.kde === src.kde) prijmi(ev.detail);
    };
    global.addEventListener('hub-predplatne', onEv);

    box.appendChild(el('div', 'set-note', 'Zjišťuji předplatná…'));
    // Napřed rychle bez limitů, pak limity (ty se ptají Anthropicu).
    (async () => {
      await nacti(false);
      if (data && data.items.length > (data.kde === 'lokal' ? 1 : 0)) nacti(true);
    })();
    box.nacti = nacti;
    return box;
  }

  /* ── na počítači: karta s propojením ─────────────────────────────────────── */
  /* opts.auto = spuštěno samo před vstupem do prostoru („Teď ne" se zapamatuje).
     opts.cil = 'server' (předplatné pro prostor) | 'lokal' (pro Claude Code na
     tomhle počítači); opts.replace = id předplatného, kterému se obnovuje
     přihlášení; opts.dalsi = přidává se další (jiný účet). Resolve {done, id}. */
  function connect(io, opts) {
    opts = opts || {};
    const cfg = (io.state && io.state.config) || {};
    const lokal = opts.cil === 'lokal';
    return new Promise((resolve) => {
      const root = el('div', 'onb pd-card');
      const box = el('div', 'onb-box');
      const head = el('div', 'onb-head');
      const mark = el('span', 'onb-mark');
      mark.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30"><use href="#i-hub"/></svg>';
      head.appendChild(mark);
      const titles = el('div');
      titles.appendChild(el('div', 'onb-title', opts.replace ? 'Připojit předplatné znovu'
        : opts.dalsi ? 'Přidat předplatné Claude' : 'Claude na tvém předplatném'));
      titles.appendChild(el('div', 'onb-sub', lokal ? 'Pro chaty na tomhle počítači'
        : global.HubServer ? global.HubServer.hostOf(cfg.gw_server || '') : ''));
      head.appendChild(titles);
      box.appendChild(head);
      const body = el('div', 'onb-body');
      box.appendChild(body);
      const foot = el('div', 'onb-foot');
      const later = el('button', 'btn ghost', opts.auto ? 'Teď ne' : 'Zrušit');
      foot.appendChild(later);
      foot.appendChild(el('span', 'spacer'));
      const again = el('button', 'btn primary', 'Zkusit znovu');
      again.hidden = true;
      foot.appendChild(again);
      box.appendChild(foot);
      root.appendChild(box);
      document.body.appendChild(root);

      let timer = null;
      let finished = false;
      let shownUrl = '';

      function finish(done, id) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        root.remove();
        resolve({done, id: id || ''});
      }

      const lead = el('p', 'onb-lead');
      if (opts.dalsi || opts.replace) {
        lead.append('V prohlížeči se otevřela stránka Claude. Přihlas se účtem, jehož předplatné ' +
          (opts.replace ? 'obnovuješ' : 'chceš přidat') + ', a klikni na ');
        lead.appendChild(el('b', '', 'Authorize (Povolit)'));
        lead.append('.');
      } else {
        lead.append('Aby Claude ve tvém prostoru na serveru fungoval, propojí se s tvým ' +
          'předplatným Claude (Pro, Max, Team). V prohlížeči se otevřela stránka Claude — ' +
          'přihlas se, když ještě nejsi, a klikni na ');
        lead.appendChild(el('b', '', 'Authorize (Povolit)'));
        lead.append('. Nic dalšího není potřeba.');
      }
      const line = el('div', 'pd-line');
      const help = el('details', 'pd-help');
      help.appendChild(el('summary', '', opts.dalsi ? 'Prohlížeč se neotevřel, nebo je v něm jiný účet?'
        : 'Prohlížeč se neotevřel?'));
      const helpBody = el('div', 'pd-help-body');
      const openBtn = el('button', 'btn ghost', 'Otevřít přihlášení');
      openBtn.disabled = true;
      openBtn.onclick = () => shownUrl && io.open(shownUrl);
      const copyBtn = el('button', 'btn ghost', 'Kopírovat odkaz');
      copyBtn.disabled = true;
      copyBtn.onclick = () => {
        if (!shownUrl) return;
        if (io.copy) io.copy(shownUrl);
        else if (navigator.clipboard) navigator.clipboard.writeText(shownUrl).catch(() => {});
        io.toast('Odkaz zkopírovaný — otevři ho v anonymním okně prohlížeče.');
      };
      helpBody.appendChild(el('div', 'set-note', opts.dalsi
        ? 'Stránka Claude použije účet, kterým jsi v prohlížeči přihlášený na claude.ai. Chceš ' +
          'přidat jiný? Zkopíruj odkaz, otevři ho v anonymním okně a přihlas se tam druhým účtem. ' +
          'Po kliknutí na Authorize (Povolit) ukáže stránka kód — vlož ho sem.'
        : 'Otevři přihlášení ručně. Po kliknutí na Authorize (Povolit) ukáže stránka kód — vlož ho sem.'));
      const row = el('div', 'pd-row');
      row.appendChild(openBtn);
      if (opts.dalsi) row.appendChild(copyBtn);
      helpBody.appendChild(row);
      const row2 = el('div', 'pd-row');
      const code = el('input', 'srv-input pd-code');
      code.placeholder = 'kód ze stránky';
      code.autocomplete = 'off';
      row2.appendChild(code);
      const send = el('button', 'btn primary', 'Odeslat');
      row2.appendChild(send);
      helpBody.appendChild(row2);
      help.appendChild(helpBody);
      const note = el('p', 'onb-note', lokal
        ? 'Token se uloží jen na tomhle počítači a jen pro tebe. Tvoje běžné přihlášení ' +
          'zůstává, mezi předplatnými přepínáš v Nastavení → Předplatné nebo v chatu u výběru modelu.'
        : 'Propojení platí rok a patří jen tvému účtu na serveru. ' +
          'Na počítači se neukládá. Předplatné se mezi lidmi nesdílí — každý připojuje svoje.');
      body.append(lead, line, help, note);

      send.onclick = async () => {
        if (!code.value.trim()) return code.focus();
        send.disabled = true;
        try { await io.api('predplatne', {action: 'code', code: code.value}); } catch (_) {}
        code.value = '';
        send.disabled = false;
        say('busy', 'Ověřuji kód…');
      };
      code.onkeydown = (ev) => { if (ev.key === 'Enter') send.onclick(); };

      function say(kind, text) {
        line.className = 'pd-line ' + kind;
        line.textContent = text;
      }

      function draw(st) {
        const c = st.connect || {};
        if (c.url && c.url !== shownUrl) {
          shownUrl = c.url;
          openBtn.disabled = copyBtn.disabled = false;
        }
        again.hidden = c.state !== 'error';
        if (c.state === 'done') {
          lead.hidden = help.hidden = true;
          say('ok', lokal
            ? '✓ Hotovo. Nové chaty na tomhle počítači pojedou na tomhle předplatném.'
            : '✓ Hotovo. Claude v prostoru teď jede na ' + (opts.dalsi ? 'tomhle' : 'tvém') + ' předplatném.' +
              (c.restarted === false ? ' Projeví se po restartu prostoru.' : ''));
          if (!lokal) cfg.predplatne_skip = false;
          setTimeout(() => finish(true, c.id), 1500);
          return false;
        }
        if (c.state === 'error') {
          say('err', '! ' + (c.error || 'Nepovedlo se.'));
          return false;
        }
        say('busy', c.state === 'saving' ? (lokal ? 'Ukládám…' : 'Ukládám na server…')
          : 'Čekám na potvrzení v prohlížeči…');
        return true;
      }

      async function poll() {
        if (finished) return;
        let more = true;
        try { more = draw(await io.api('predplatne?quick=1')); } catch (_) { /* zkusit znovu */ }
        if (more) timer = setTimeout(poll, 1000);
      }

      async function run() {
        again.hidden = true;
        lead.hidden = help.hidden = false;
        say('busy', 'Spouštím přihlášení…');
        try {
          const st = await io.api('predplatne', {action: 'start', cil: opts.cil || 'server',
                                                 replace: opts.replace || ''});
          if (draw({connect: st}) !== false) poll();
        } catch (e) {
          say('err', '! ' + friendly('start', e));
          again.hidden = false;
        }
      }

      later.onclick = async () => {
        try {
          await io.api('predplatne', {action: 'cancel'});
          // Samo se to už ptát nebude; připojit jde kdykoli v Nastavení → Předplatné.
          if (opts.auto) {
            await io.api('predplatne', {action: 'skip'});
            cfg.predplatne_skip = true;
          }
        } catch (_) { /* jen volba */ }
        finish(false);
      };
      again.onclick = run;
      run();
    });
  }

  /* Před vstupem do prostoru: propojit, jen když tam Claude nemá na čem jet. */
  async function ensure(io) {
    const cfg = (io.state && io.state.config) || {};
    if (cfg.predplatne_skip) return;
    let st;
    try { st = await io.api('predplatne'); } catch (_) { return; }
    if (!st.claude || st.skip || !st.server || st.server.mode !== 'zadne' || st.server.server_chybi) return;
    await connect(io, {auto: true});
  }

  /* ── na počítači: Nastavení → Předplatné ─────────────────────────────────── */
  function panel(io) {
    const box = el('div', 'acc-sec pd-panel');
    const body = el('div', 'set-note', 'Zjišťuji, na čem Claude v prostoru jede…');
    box.appendChild(body);

    async function load() {
      let st;
      try { st = await io.api('predplatne'); } catch (e) {
        body.textContent = friendly('load', e);
        return;
      }
      draw(st);
    }

    function draw(st) {
      body.textContent = '';
      body.className = '';
      const srv = st.server || {};
      if (srv.error) {
        body.appendChild(el('div', 'set-note', srv.kind === 'unsupported'
          ? 'Server předplatné ještě neumí — aktualizuje se sám v noci.' : srv.error));
        return;
      }
      const stav = el('div');
      body.appendChild(stav);
      function hlava(s) {
        stav.textContent = '';
        // Co je vybrané, je vidět v seznamu; věta jen když tam není.
        if (s.mode === 'zadne' || !(s.predplatna || []).length && !maServer(s) && !JINE[s.vlastni_jine]) {
          stav.appendChild(el('div', s.mode === 'zadne' ? 'set-warn' : 'set-note', popisRezimu(s)));
        }
        if (s.chyba) stav.appendChild(el('div', 'set-warn', '! ' + s.chyba));
        if (s.mode !== 'predplatne' && !naServeru(s)) {
          stav.appendChild(el('div', 'set-note',
            'Claude v prostoru jede na tvém předplatném Claude (Pro, Max, Team). ' +
            'Aplikace ho propojí sama — v prohlížeči jen klikneš na Authorize (Povolit).'));
        }
      }
      hlava(srv);
      // Brána, která umí víc předplatných, posílá seznam.
      if (Array.isArray(srv.predplatna) && (maServer(srv) || JINE[srv.vlastni_jine] || (srv.predplatna.length && st.claude))) {
        body.appendChild(seznam(io, srcPcServer(io), {pridat: !!st.claude, onData: (d) => hlava(d.raw)}));
        return;
      }
      if (srv.mode === 'predplatne' && srv.expires) {
        body.appendChild(el('div', 'set-note',
          (srv.expiring ? 'Brzy vyprší — připoj ho znovu. ' : '') + 'Platí do ' + date(srv.expires) + '.'));
      }
      const row = el('div', 'set-row');
      if (st.claude) {
        const b = el('button', srv.mode === 'predplatne' ? 'btn ghost' : 'btn primary',
          srv.mode === 'predplatne' ? 'Připojit znovu' : 'Použít moje předplatné');
        b.onclick = async () => {
          const r = await connect(io);
          if (r.done) load();
        };
        row.appendChild(b);
      } else {
        row.appendChild(el('span', 'set-dim',
          'Na tomhle počítači chybí Claude. Přihlásíš ho přímo v prostoru: otevři tam ' +
          'rozhovor s Claudem a zvol „Přihlásit Claude“.'));
      }
      if (srv.mode === 'predplatne') {
        const off = el('button', 'btn ghost', 'Odpojit');
        off.onclick = async () => {
          if (!(await potvrdOdpojit())) return;
          off.disabled = true;
          try {
            const r = await io.api('predplatne', {action: 'disconnect'});
            if (r.error) throw new Error(r.error);
            io.toast('Předplatné odpojené.');
          } catch (e) { io.toast('Odpojit se nepovedlo: ' + friendly('disconnect', e)); }
          load();
        };
        row.appendChild(off);
      }
      body.appendChild(row);
    }

    load();
    return box;
  }

  /* Pruh „na čem teď jedeš“ podle dat seznamu. */
  function pruhSeznamu(d, zacatek, prazdno) {
    const it = d.items.find((x) => x.active);
    if (!it || it.prihlaseny === false) return pruh(prazdno, '', 'Přihlas se, nebo přidej předplatné.', 'nad');
    const l = d.limity[it.id];
    const vadny = SERVER_CHYBI[it.server];
    return pruh(zacatek, it.label, vadny ? 'Teď nefunguje: ' + vadny + '. Vyber jiné, nebo napiš administrátorovi.'
      : limitVeta(l), vadny ? 'nad' : stupenLimitu(l));
  }

  /* Na počítači: předplatná pro taby na tomhle počítači (i běžné přihlášení Claude Code). */
  function lokalBlock(io, opts) {
    const box = el('div', 'pd-lokal');
    box.appendChild(seznam(io, srcLokal(io), {onData: (opts || {}).onData}));
    return box;
  }

  /* ── v prostoru na serveru ───────────────────────────────────────────────── */
  async function gwClaude(payload, query) {
    const r = await fetch('/gw/claude' + (query || ''), payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      console.warn('predplatne.js: /gw/claude HTTP ' + r.status, data);
      throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
    }
    return data;
  }

  function restart(why) {
    if (typeof global.restartSpace === 'function') return global.restartSpace(why);
    return null;
  }

  /* Přidání předplatného přímo v prostoru, bez appky na počítači:
     `claude setup-token` běží v prostoru (gateway/server.py, _predplatne_pridat),
     člověk otevře odkaz, klikne na Authorize a vloží kód ze stránky. Token
     zůstane u brány. Resolve {done, id}. */
  function pridatVProstoru(io, opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      const root = el('div', 'onb pd-card');
      const box = el('div', 'onb-box');
      const head = el('div', 'onb-head');
      const mark = el('span', 'onb-mark');
      mark.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30"><use href="#i-hub"/></svg>';
      head.appendChild(mark);
      const titles = el('div');
      titles.appendChild(el('div', 'onb-title', opts.replace ? 'Připojit předplatné znovu' : 'Přidat předplatné Claude'));
      titles.appendChild(el('div', 'onb-sub', opts.cil === 'server' ? 'Pro celý server' : 'Claude v tvém prostoru'));
      head.appendChild(titles);
      box.appendChild(head);
      const body = el('div', 'onb-body');
      box.appendChild(body);
      const foot = el('div', 'onb-foot');
      const zrusit = el('button', 'btn ghost', 'Zrušit');
      foot.appendChild(zrusit);
      foot.appendChild(el('span', 'spacer'));
      const again = el('button', 'btn primary', 'Zkusit znovu');
      again.hidden = true;
      foot.appendChild(again);
      box.appendChild(foot);
      root.appendChild(box);
      document.body.appendChild(root);

      const steps = el('ol', 'pd-steps');
      function krok(cislo, titulek, popis) {
        const li = el('li');
        li.appendChild(el('span', 'pd-num', String(cislo)));
        const d = el('div', 'pd-krok');
        d.appendChild(el('div', 'pd-krok-t', titulek));
        if (popis) d.appendChild(el('div', 'pd-krok-d', popis));
        li.appendChild(d);
        steps.appendChild(li);
        return d;
      }
      const k1 = krok(1, 'Otevři přihlášení Claude',
        'Přihlas se účtem, jehož předplatné ' + (opts.replace ? 'obnovuješ' : 'chceš přidat') + '.');
      const odkazy = el('div', 'pd-row');
      const otevrit = el('button', 'btn primary', 'Otevřít přihlášení Claude ↗');
      otevrit.disabled = true;
      const kopirovat = el('button', 'btn ghost', 'Kopírovat odkaz');
      kopirovat.disabled = true;
      odkazy.append(otevrit, kopirovat);
      k1.appendChild(odkazy);
      k1.appendChild(el('div', 'pd-tip', 'Stránka použije účet, kterým jsi v prohlížeči přihlášený na ' +
        'claude.ai. Jsi tam jiným? Zkopíruj odkaz a otevři ho v anonymním okně.'));
      krok(2, 'Klikni na Authorize (Povolit)', 'Stránka pak ukáže kód.');
      const k3 = krok(3, 'Vlož kód sem');
      const row = el('div', 'pd-row');
      const code = el('input', 'srv-input pd-code');
      code.placeholder = 'kód ze stránky Claude';
      code.autocomplete = 'off';
      const send = el('button', 'btn primary', 'Odeslat');
      row.append(code, send);
      k3.appendChild(row);
      const line = el('div', 'pd-line');
      const note = el('p', 'onb-note', opts.cil === 'server'
        ? 'Token platí rok a zůstane u serveru — v aplikaci ho nikdo nepřečte. Na tomhle předplatném pak ' +
          'jedou účty, které mají zvolené Předplatné serveru, a limit mají společný.'
        : 'Token platí rok, zůstane u serveru a patří jen tvému účtu.');
      body.append(steps, line, note);

      let url = '';
      let timer = null;
      let finished = false;

      function say(kind, text) {
        line.className = 'pd-line ' + kind;
        line.textContent = text;
      }

      function finish(done, id) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        root.remove();
        resolve({done, id: id || ''});
      }

      function draw(st) {
        const p = (st && st.pridani) || {};
        if (st && Array.isArray(st.predplatna)) oznam(zeServeru(st));
        if (p.url && p.url !== url) {
          url = p.url;
          otevrit.disabled = kopirovat.disabled = false;
        }
        again.hidden = p.state !== 'error';
        if (p.state === 'done') {
          steps.hidden = true;
          say('ok', opts.cil === 'server' ? '✓ Hotovo. Předplatné je v seznamu serveru.'
            : '✓ Hotovo. Claude v prostoru teď jede na tomhle předplatném.');
          setTimeout(() => finish(true, p.id), 1500);
          return false;
        }
        if (p.state === 'error') {
          say('err', '! ' + (p.error || 'Nepovedlo se.'));
          return false;
        }
        if (p.state === 'idle') {
          say('err', '! Přihlášení se přerušilo — zkus to znovu.');
          again.hidden = false;
          return false;
        }
        say('busy', p.state === 'token' ? 'Ukládám…' : url ? 'Čekám na kód ze stránky Claude…' : 'Připravuji přihlášení…');
        return true;
      }

      async function poll() {
        if (finished) return;
        let more = true;
        try { more = draw(await gwClaude(undefined, '?pridani=1')); } catch (_) { /* zkusit znovu */ }
        if (more) timer = setTimeout(poll, 2000);
      }

      async function run() {
        again.hidden = true;
        steps.hidden = false;
        url = '';
        otevrit.disabled = kopirovat.disabled = true;
        say('busy', 'Připravuji přihlášení…');
        try {
          if (draw(await gwClaude({pridat: 'start', replace: opts.replace || '', cil: opts.cil || ''})) !== false) {
            timer = setTimeout(poll, 1500);
          }
        } catch (e) {
          say('err', '! ' + friendly('pridat start', e));
          again.hidden = false;
        }
      }

      otevrit.onclick = () => url && io.open(url);
      kopirovat.onclick = () => {
        if (!url) return;
        if (io.copy) io.copy(url);
        else if (navigator.clipboard) navigator.clipboard.writeText(url).catch(() => {});
        io.toast('Odkaz zkopírovaný — otevři ho v anonymním okně prohlížeče.');
      };
      send.onclick = async () => {
        if (!code.value.trim()) return code.focus();
        send.disabled = true;
        clearTimeout(timer);
        say('busy', 'Ověřuji kód…');
        try {
          const st = await gwClaude({pridat: 'kod', kod: code.value.trim()});
          code.value = '';
          if (draw(st) !== false) timer = setTimeout(poll, 1500);
        } catch (e) {
          say('err', '! ' + friendly('pridat kod', e));
        }
        send.disabled = false;
      };
      code.onkeydown = (ev) => { if (ev.key === 'Enter') send.onclick(); };
      zrusit.onclick = async () => {
        clearTimeout(timer);
        try { await gwClaude({pridat: 'zrusit'}); } catch (_) { /* jen úklid */ }
        finish(false);
      };
      again.onclick = run;
      run();
    });
  }

  function serverBlock(io, opts) {
    const box = el('div', 'acc-sec pd-panel');
    const body = el('div', 'set-note', 'Zjišťuji…');
    box.appendChild(body);
    // Z appky, která propojení umí — starší by návrat na počítač tiše přeskočila.
    const fromApp = !!(global.HubServer && global.HubServer.localBack() &&
                       global.HubServer.appAtLeast('2.14.1'));
    const oldApp = !!(global.HubServer && global.HubServer.localBack()) && !fromApp;
    const src = srcProstor(io);
    let list = null;
    let pokusy = 0;

    async function obnov(limity) {
      try {
        const st = await gwClaude(undefined, limity ? '?limity=1&cekat=6' : '');
        redraw(st);
        // Limit zjišťuje brána na pozadí — pár pokusů a dost.
        if (naServeru(st) && st.server.stav === 'ok' && !st.server.limit && pokusy++ < 4) {
          setTimeout(() => { if (box.isConnected) obnov(true); }, 3000);
        }
      } catch (e) {
        if (!posledni) body.textContent = 'Server tohle ještě neumí.';
      }
    }

    function draw(st) {
      body.textContent = '';
      body.className = '';
      const server = naServeru(st);
      // Účet z veřejné registrace nejede na firemním účtu, ale na zkušebním limitu.
      const gu = (io.state && io.state.config && io.state.config.gateway_user) || {};
      const popis = st.mode === 'api' && gu.verejny
        ? 'Claude v prostoru jede na zkušebním týdenním limitu Aladina. Bez limitu pojedeš na svém předplatném — přidej ho níž.'
        : popisRezimu(st);
      // Co je vybrané, ukazuje pruh nahoře a seznam; věta jen když v seznamu není.
      const vadny = server && SERVER_CHYBI[st.server.stav];
      const vSeznamu = (st.predplatna || []).length || maServer(st) || JINE[st.vlastni_jine];
      if (vadny) {
        body.appendChild(el('div', 'set-warn', 'Předplatné serveru teď není k dispozici: ' + vadny + '. Nic jiného se ' +
          'místo něj samo nepoužije, požádej administrátora, nebo si vyber osobní.'));
      } else if (st.mode === 'zadne' || !vSeznamu) {
        body.appendChild(el('div', st.mode === 'zadne' ? 'set-warn' : 'set-note', popis));
      }
      if (st.chyba) body.appendChild(el('div', 'set-warn', '! ' + st.chyba));
      const vic = Array.isArray(st.predplatna);
      if (st.mode === 'predplatne' && st.expires && !vic) {
        body.appendChild(el('div', 'set-note',
          (st.expiring ? 'Brzy vyprší — připoj ho znovu z aplikace na počítači. ' : '') +
          'Platí do ' + date(st.expires) + '.'));
      }
      // Kdo je přihlášený a jaké má předplatné (e-mail, tarif, organizace).
      const ucet = el('div', 'pd-ucet');
      body.appendChild(ucet);
      if (io.api && !server && st.mode !== 'predplatne') io.api('claude-ucet').then(({account: a}) => {
        if (!a || !a.email) return;
        const radek = (k, v) => { const r = el('div', 'pd-ucet-r'); r.append(el('span', 'pd-ucet-k', k), el('span', 'pd-ucet-v', v)); ucet.appendChild(r); };
        radek('E-mail', a.email);
        radek('Předplatné', a.plan || 'neznámé');
        if (a.org) radek('Organizace', a.org);
      }).catch(() => {});
      if (oldApp && !server && st.mode !== 'ucet') body.appendChild(global.HubServer.oldAppNote());
      if (st.mode === 'zadne' && !server && !fromApp && !oldApp) {
        body.appendChild(el('div', 'set-note',
          'Otevři prostor v Aladinovi z počítače — propojí ho s tvým předplatným ' +
          'sama. Nebo předplatné přidej tady (níž), případně v rozhovoru s Claudem zvol ' +
          'přihlášení účtem Claude.'));
      }
      const row = el('div', 'set-row');
      if (st.needs_restart) {
        const b = el('button', 'btn primary', 'Restartovat prostor');
        b.onclick = () => restart('Změna přihlášení Clauda se projeví po restartu prostoru.');
        row.appendChild(b);
      }
      if (fromApp && st.mode === 'zadne' && !server) {
        const b = el('button', 'btn primary', 'Použít moje předplatné');
        b.title = 'Okno se na chvíli vrátí do aplikace na počítači, v prohlížeči klikneš na ' +
          'Authorize (Povolit) a vrátíš se sem.';
        b.onclick = () => global.HubServer.backTo('predplatne');
        row.appendChild(b);
      }
      if (!vic) {
        // Starší brána: jedno předplatné jako dřív.
        if (fromApp && st.mode === 'predplatne') {
          const b = el('button', 'btn ghost', 'Připojit znovu');
          b.onclick = () => global.HubServer.backTo('predplatne');
          row.appendChild(b);
        }
        if (st.mode === 'predplatne') {
          const off = el('button', 'btn ghost', 'Odpojit předplatné');
          off.onclick = async () => {
            if (!(await potvrdOdpojit())) return;
            off.disabled = true;
            try { draw(await gwClaude({remove: true})); io.toast('Předplatné odpojené.'); }
            catch (e) { io.toast('Odpojit se nepovedlo: ' + friendly('gw disconnect', e)); off.disabled = false; }
          };
          row.appendChild(off);
        }
      }
      // Vlastní klíč API a účet přihlášený v prostoru si odpojí každý sám.
      const odpojeni = (popis, nazev, text, payload) => {
        const b = el('button', 'btn ghost', nazev);
        b.onclick = async () => {
          if (!(await potvrd(text, {title: popis, ok: 'Odpojit', danger: true}))) return;
          b.disabled = true;
          try { draw(await gwClaude(payload)); io.toast('Odpojeno.'); }
          catch (e) { io.toast('Odpojit se nepovedlo: ' + friendly('gw disconnect', e)); b.disabled = false; }
        };
        row.appendChild(b);
      };
      if (st.vlastni_klic && st.vlastni_jine !== 'klic') {
        odpojeni('Odpojit klíč API?', 'Odpojit klíč API',
          'Klíč patřící tomuhle účtu se ze serveru smaže. Zpátky ho může nastavit jen správce serveru.',
          {odpojit_klic: true});
      }
      if (st.mode === 'ucet' && !server && st.vlastni_jine !== 'prihlaseni') {
        odpojeni('Odhlásit účet Claude?', 'Odhlásit účet Claude',
          'Claude v prostoru se odhlásí. Kdykoli se můžeš přihlásit znovu.', {odhlasit_ucet: true});
      }
      if (row.children.length) body.appendChild(row);
      // Z appky bez předplatného vede „Použít moje předplatné“ — druhé tlačítko
      // na totéž by jen mátlo.
      if (vic && !(fromApp && st.mode === 'zadne' && !st.predplatna.length && !maServer(st))) {
        // Seznam se kreslí jednou a překresluje sám (událost hub-predplatne);
        // hlavička nad ním se jen přepíše.
        if (!list) list = seznam(io, src, {onData: (d) => {
          if (d.raw && d.raw.mode) redraw(d.raw);
          if (opts && opts.onData) opts.onData(d);
        }});
        body.appendChild(list);
        box.classList.toggle('pd-siroky', st.predplatna.length + (maServer(st) ? 1 : 0) > 1);
      }
    }

    let posledni = '';
    function redraw(st) {
      // Odpověď na změnu seznamu stav serveru nenese — zdroj se jí ale mohl změnit.
      // Hlavičku překreslit jen při změně — seznam se jinak zbytečně přesouvá.
      const klic = [st.mode, st.zdroj, st.vlastni_klic, st.needs_restart, (st.predplatna || []).length,
                    JSON.stringify(st.server || null)].join('|');
      if (klic === posledni) return;
      posledni = klic;
      draw(st);
    }

    obnov(false).then(() => obnov(true));
    return box;
  }

  /* Po načtení prostoru: nové přihlášení čeká na restart. Jednou za načtení. */
  async function notice(io) {
    let st;
    try { st = await gwClaude(); } catch (_) { return; }
    if (st.needs_restart) {
      restart('Claude teď může jet na tvém předplatném — projeví se po restartu prostoru.');
    }
  }

  /* ── rychlé přepnutí a návrh, když dochází limit ─────────────────────────── */
  const W = {io: null, src: null, data: null, timer: 0, kdy: 0, karta: null};

  function hlidej(io) {
    if (W.io || !io || (io.state && io.state.guest)) return;
    W.io = io;
    const naServeru = !!(io.state && io.state.config && io.state.config.gateway_user);
    W.src = naServeru ? srcProstor(io) : srcLokal(io);
    global.addEventListener('hub-predplatne', (ev) => {
      if (!ev.detail || ev.detail.kde !== W.src.kde) return;
      W.data = spoj(W.data, ev.detail);
      zkontroluj();
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && Date.now() - W.kdy > HLIDAT_MS) obhlidka();
    });
    // Až po prvním vykreslení — start appky má přednost.
    setTimeout(obhlidka, 4000);
  }

  async function obhlidka() {
    clearTimeout(W.timer);
    W.kdy = Date.now();
    let pocita = false;
    try {
      let d = await W.src.load(false);
      // Limity (dotaz na Anthropic) jen u toho, kdo má mezi čím přepínat.
      if (d.items.length >= 2) d = await W.src.load(true);
      W.data = spoj(W.data, d);
      pocita = d.pocita;
      zkontroluj();
    } catch (_) { /* příště */ }
    W.timer = setTimeout(() => { if (!document.hidden) obhlidka(); }, pocita ? 20000 : HLIDAT_MS);
  }

  function navrh(d) {
    const akt = d.items.find((x) => x.active);
    const la = akt && d.limity[akt.id];
    const w = la && la.ok ? procenta(la.week) : null;
    if (w == null || w < NAVRH_OD) return null;
    let best = null;
    for (const it of d.items) {
      const l = d.limity[it.id];
      if (it.active || !l || !l.ok) continue;
      const pw = procenta(l.week);
      const ps = procenta(l.session);
      if (pw == null || pw >= VOLNO_POD || (ps != null && ps >= 90)) continue;
      if (!best || pw < best.pw) best = {it, pw};
    }
    return best && {akt, w, resets: la.week.resets || '', it: best.it, pw: best.pw};
  }

  function zamitnuto() {
    try { return localStorage.getItem(ZAMITNUTO_KEY) || ''; } catch (_) { return ''; }
  }

  function zkontroluj() {
    const n = W.data && navrh(W.data);
    const klic = n ? W.data.kde + '|' + n.akt.id + '|' + n.resets : '';
    if (!n || zamitnuto() === klic) {
      if (W.karta) { W.karta.remove(); W.karta = null; }
      return;
    }
    if (W.karta && W.karta.dataset.klic === klic + '|' + n.it.id) return;
    ukazNavrh(n, klic);
  }

  function ukazNavrh(n, klic) {
    if (W.karta) W.karta.remove();
    const k = el('div', 'pd-navrh');
    k.setAttribute('role', 'status');
    k.dataset.klic = klic + '|' + n.it.id;
    const head = el('div', 'pd-navrh-head');
    head.innerHTML = '<svg class="ico"><use href="#i-bolt"/></svg>';
    head.appendChild(el('span', '', 'Dochází týdenní limit'));
    const x = el('button', 'pd-navrh-x', '×');
    x.setAttribute('aria-label', 'Zavřít');
    head.appendChild(x);
    k.appendChild(head);
    const kdy = kdyObnovi(n.resets);
    k.appendChild(el('div', 'pd-navrh-text', '„' + n.akt.label + '“ má vyčerpáno ' + n.w + ' % týdne' +
      (kdy ? ' (' + kdy + ')' : '') + '. „' + n.it.label + '“ má volno — týden ' + n.pw + ' %.'));
    const btns = el('div', 'pd-navrh-btns');
    const ano = el('button', 'btn primary', 'Přepnout na „' + n.it.label + '“');
    const ne = el('button', 'btn ghost', 'Teď ne');
    btns.append(ano, ne);
    k.appendChild(btns);
    ano.onclick = async () => {
      ano.disabled = true;
      try {
        await prepni(W.io, W.src, n.it.id, n.it.label);
        k.remove();
        if (W.karta === k) W.karta = null;
      } catch (e) {
        W.io.toast('Přepnout se nepovedlo: ' + friendly('navrh', e));
        ano.disabled = false;
      }
    };
    // „Teď ne“ platí do obnovení limitu (nebo do přepnutí jinam).
    ne.onclick = x.onclick = () => {
      try { localStorage.setItem(ZAMITNUTO_KEY, klic); } catch (_) { /* soukromé okno */ }
      k.remove();
      if (W.karta === k) W.karta = null;
    };
    document.body.appendChild(k);
    W.karta = k;
  }

  /* Položka do nabídky (⋯ v liště, výběr modelu v bublině) — jen když je mezi
     čím přepínat. `open(polozky)` otevře podnabídku na stejném místě. */
  function menuItem(open) {
    const d = W.data;
    if (!d || !W.src || d.items.length < 2) return null;
    const akt = d.items.find((x) => x.active) || d.items[0];
    return {
      icon: 'i-user',
      label: 'Předplatné: ' + akt.label + ' ▸',
      run: () => {
        open(polozky());
        if (Date.now() - W.kdy > 60000) obhlidka();
      },
    };
  }

  function polozky() {
    const d = W.data;
    const out = d.items.map((it) => {
      const lim = limitKratce(d.limity[it.id]);
      return {
        icon: 'i-user', on: it.active,
        label: it.label + (lim ? ' — ' + lim : ''),
        run: () => {
          if (it.active) return;
          prepni(W.io, W.src, it.id, it.label)
            .catch((e) => W.io.toast('Přepnout se nepovedlo: ' + friendly('menu', e)));
        },
      };
    });
    out.push({icon: 'i-gear', label: 'Spravovat předplatná…', run: () => {
      if (global.HubSettings) global.HubSettings.open(Object.assign({}, W.io, {state: W.io.state, tab: 'predplatne'}));
    }});
    return out;
  }

  /* Věta k limitu ve Statistikách: limit serveru je společný. */
  async function spolecnyText() {
    const st = await gwClaude();
    return st.zdroj === 'server' && st.mode === 'predplatne'
      ? 'Limit předplatného serveru je společný pro všechny, kdo na něm jedou.' : '';
  }

  /* Průvodce po prvním přihlášení: říct, že Claude už má na čem jet. */
  async function pruvodceText() {
    const st = await gwClaude();
    return st.zdroj === 'server' && (st.mode === 'predplatne' || st.mode === 'api')
      ? 'Claude tu jede na předplatném serveru. Nic připojovat nemusíš — limit je společný.' : '';
  }

  /* Nové předplatné serveru (Nastavení → Předplatné, administrátor): stejné přihlášení, token
     skončí v seznamu serveru. */
  function pridatServeru(io, opts) {
    return pridatVProstoru(io, Object.assign({cil: 'server'}, opts));
  }

  /* Proč Claude nemá na čem jet (tečka u stránky v menu Nastavení), nebo ''. */
  async function problem(io) {
    if (io.state && io.state.config && io.state.config.gateway_user) {
      if (io.state.guest) return '';
      const st = await gwClaude();
      return st.mode === 'zadne' || (naServeru(st) && SERVER_CHYBI[st.server.stav]) ? 'Claude v prostoru nemá na čem jet' : '';
    }
    const st = await io.api('predplatne?lokal=1');
    return !st.error && !st.aktivni && !(st.ucet || {}).email ? 'Aladin není přihlášený ke Claudovi' : '';
  }

  /* ── stránka Nastavení → Předplatné ──────────────────────────────────────── */
  /* `skupina(nadpis, uzly, popis)` a `vyber` dává settings.js. Nahoře vždycky jedna věta,
     na čem se jede; pod ní seznamy. */
  function stranka(io, dily) {
    const box = el('div', 'pd-stranka');
    const cfg = (io.state && io.state.config) || {};
    const misto = el('div');
    const ukaz = (zacatek, prazdno) => (d) => { misto.textContent = ''; misto.appendChild(pruhSeznamu(d, zacatek, prazdno)); };
    box.appendChild(misto);
    if (cfg.gateway_user) {
      if (io.state.guest) {
        misto.appendChild(el('div', 'set-note', 'Jsi v prostoru, který patří někomu jinému. Svoje předplatné spravuješ ve vlastním prostoru.'));
        return box;
      }
      const admin = cfg.gateway_user.role === 'admin' && global.HubPredplatneSprava;
      box.appendChild(dily.skupina('Chaty v mém prostoru', [serverBlock(io, {onData: ukaz('Ty teď jedeš na: ', 'Claude tu nemá na čem jet')})]));
      if (admin) {
        const cely = el('div', 'pd-cely');
        cely.append(el('div', 'set-title', 'Celý server'), el('div', 'set-note', 'Tohle vidí jen administrátoři.'),
          global.HubPredplatneSprava.blok(io, dily));
        box.appendChild(cely);
      }
      return box;
    }
    box.appendChild(dily.skupina('Chaty na tomhle počítači',
      [lokalBlock(io, {onData: ukaz('Tady teď jedeš na: ', 'Claude tu není přihlášený')})]));
    if (cfg.gw_logged_in || cfg.gw_server) {
      box.appendChild(dily.skupina('Chaty v mém prostoru na serveru', [panel(io)]));
    }
    return box;
  }

  global.HubPredplatne = {stranka, problem, pruh, limity, limitVeta, stupenLimitu, upravit, potvrd, date, vyberDalsi, pridatServeru, spolecnyText, pruvodceText, connect, ensure, panel, lokalBlock, serverBlock, notice, hlidej, menuItem};

})(window);
