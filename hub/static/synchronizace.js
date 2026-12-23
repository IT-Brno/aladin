/* Synchronizace nastavení přes server a vzhled zvlášť pro počítač a telefon
 * (hub/synchronizace.py).
 *
 * Tři věci:
 *
 *  1. Profil zařízení. Okno pozná, jestli je telefon (mobilní prohlížeč,
 *     appka z plochy telefonu, dotyková úzká obrazovka) nebo počítač, a vezme
 *     si vzhled z profilu `pc` nebo `telefon` v hubu (`STATE.zarizeni`).
 *     Se „Stejný vzhled všude“ platí pro obojí profil počítače.
 *
 *  2. Volby, které dřív byly jen v paměti prohlížeče (písmo, velikost, šířka,
 *     animace, stavový řádek, oznámení, předčítání), se zrcadlí do profilu
 *     v hubu — odtud je bere synchronizace na server. Porovnává se třícestně
 *     se `zaklad` (co bylo naposledy společné): změna tady se pošle, změna
 *     v hubu se sem zapíše. Moduly, které ty volby čtou, se nemusely měnit.
 *
 *  3. Nastavení → Data a synchronizace: stav, vypínač, co se posílá, historie a
 *     první otázka „Stáhnout / Nahrát / Sloučit“.
 */
'use strict';

(function (global) {

  const UI = {
    pismo: 'hub-pismo-odpovedi', velikost: 'hub-velikost-textu', sirka: 'hub-sirka-konverzace',
    pohyb: 'hub-pohyb', stavradek: 'hub-stavradek-zap',
    upozorneni: 'hub-upozorneni', predcitat: 'hub-hlas-predcitat', ladeni: 'hub-hlas-ladeni',
  };
  const VZHLED = ['motiv', 'rezim', 'pismo', 'velikost', 'sirka', 'pohyb', 'stavradek'];
  const UPOZ = ['aplikace', 'zvuk', 'hotovo', 'otazka', 'chyba', 'jenPryc'];
  const LADENI = ['stability', 'similarity_boost', 'style', 'speed', 'use_speaker_boost'];
  const KLIC_ZAKLAD = 'hub-sync-zaklad';
  const ZRCADLO_MS = 3000;
  const STAV_MS = 30000;

  let io = null;
  let zmenaVidena = null;
  let otazkaUkazana = false;
  let zrcadloBezi = false;
  let bezZrcadleni = false;   // zkušební hub: zrcadlení odmítl (`ignorovano`)

  const ls = {
    get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (_) { /* soukromé okno */ } },
  };

  /* ── třída zařízení ─────────────────────────────────────────────────── */
  function trida() {
    const ua = navigator.userAgent || '';
    if (/Android|iPhone|iPad|iPod|Mobile|Windows Phone/i.test(ua)) return 'telefon';
    // iPadOS se hlásí jako Mac — pozná se podle dotyku.
    if (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) return 'telefon';
    // Appka z plochy na dotykové úzké obrazovce. Úzké okno na počítači (myš) telefon není.
    if (matchMedia('(pointer: coarse)').matches && matchMedia('(max-width: 820px)').matches) return 'telefon';
    return 'pc';
  }

  function profily(state) {
    const st = state || (io && io.state);
    const p = (st && st.zarizeni) || {};
    return {stejny: p.stejny !== false, pc: p.pc || {}, telefon: p.telefon || {}, motiv_telefon: p.motiv_telefon};
  }
  /* Odkud tohle zařízení bere klíč `k`: vzhled se řídí „Stejný vzhled všude“. */
  function profilPro(k, state) {
    const t = trida();
    if (t === 'pc') return 'pc';
    return VZHLED.includes(k) && profily(state).stejny ? 'pc' : 'telefon';
  }

  /* ── převod hodnot mezi pamětí prohlížeče a profilem ─────────────────── */
  function filtr(obj, klice) {
    const out = {};
    for (const k of klice) if (k in obj && (typeof obj[k] === 'boolean' || typeof obj[k] === 'number')) out[k] = obj[k];
    return out;
  }
  function zPameti(k) {
    const s = ls.get(UI[k]);
    if (k === 'stavradek' || k === 'predcitat') return s === '1';
    if (k === 'upozorneni' || k === 'ladeni') {
      if (s == null) return undefined;
      try {
        const o = JSON.parse(s);
        return o && typeof o === 'object' ? filtr(o, k === 'upozorneni' ? UPOZ : LADENI) : undefined;
      } catch (_) { return undefined; }
    }
    return s || '';
  }
  function doPameti(k, v) {
    if (v === undefined) return;
    if (k === 'stavradek' || k === 'predcitat') return ls.set(UI[k], v ? '1' : '0');
    if (k === 'upozorneni') {
      // Povolení systémových oznámení (`system`) patří zařízení — zůstává.
      let ted = {};
      try { ted = JSON.parse(ls.get(UI[k]) || '{}') || {}; } catch (_) { ted = {}; }
      return ls.set(UI[k], JSON.stringify({...ted, ...v}));
    }
    if (k === 'ladeni') return ls.set(UI[k], JSON.stringify(v));
    return ls.set(UI[k], v || null);
  }
  function stejne(a, b) {
    const s = (x) => (x && typeof x === 'object'
      ? JSON.stringify(Object.keys(x).sort().reduce((o, k) => { o[k] = x[k]; return o; }, {})) : JSON.stringify(x));
    return s(a) === s(b);
  }

  /* ── zrcadlení paměti prohlížeče ↔ profil v hubu ─────────────────────── */
  async function zrcadli() {
    if (!io || !io.state || !io.state.zarizeni || zrcadloBezi || bezZrcadleni) return;
    zrcadloBezi = true;
    try {
      const p = profily();
      let zaklad = {};
      try { zaklad = JSON.parse(ls.get(KLIC_ZAKLAD) || '{}') || {}; } catch (_) { zaklad = {}; }
      const poslat = {pc: {}, telefon: {}};
      let zmenenoTady = false;
      for (const k of Object.keys(UI)) {
        const kde = profilPro(k);
        const bk = kde + '.' + k;
        const tady = zPameti(k);
        const tam = p[kde][k];
        if (stejne(tady, tam)) { zaklad[bk] = tady; continue; }
        const b = zaklad[bk];
        // Poprvé v tomhle prohlížeči: platí, co už je v hubu (třeba ze serveru).
        const tadyZmena = b !== undefined && !stejne(tady, b);
        if ((tadyZmena || tam === undefined) && tady !== undefined) {
          poslat[kde][k] = tady;
          zaklad[bk] = tady;
        } else if (tam !== undefined) {
          doPameti(k, tam);
          zaklad[bk] = tam;
          zmenenoTady = true;
        }
      }
      ls.set(KLIC_ZAKLAD, JSON.stringify(zaklad));
      for (const kde of ['pc', 'telefon']) {
        if (!Object.keys(poslat[kde]).length) continue;
        try {
          // `auto`: zkušební hub (--test) nad opravdovým nastavením si tohle samo nezapíše.
          const r = await io.api('synchronizace', {akce: 'profil', profil: kde, zmena: poslat[kde], auto: true});
          if (r && r.ignorovano) { bezZrcadleni = true; return; }
          if (r && r.profily && io.state) io.state.zarizeni = r.profily;
        } catch (_) { /* příště znovu */ }
      }
      if (zmenenoTady) {
        if (global.HubVzhled) global.HubVzhled.nacti();
        document.dispatchEvent(new CustomEvent('hub-stavradek'));
      }
    } finally { zrcadloBezi = false; }
  }

  /* ── motiv a režim podle zařízení (volá hub.js) ──────────────────────── */
  function motiv(state) {
    const st = state || (io && io.state) || {};
    if (profilPro('motiv', st) === 'pc') return st.motiv;
    const p = profily(st);
    const id = p.telefon.motiv;
    if (id === undefined || id === p.pc.motiv) return st.motiv;
    if (p.motiv_telefon && p.motiv_telefon.id === id) return p.motiv_telefon;
    return {id: ''};
  }
  /* Režim telefonu s vlastním vzhledem ('' = podle systému), null = platí hub (`theme`). */
  function rezim(state) {
    const st = state || (io && io.state) || {};
    if (!st.zarizeni || profilPro('rezim', st) === 'pc') return null;
    const r = profily(st).telefon.rezim;
    return r === 'dark' || r === 'light' ? r : '';
  }
  /* Přepnutí režimu tlačítkem: na telefonu s vlastním vzhledem do profilu
     telefonu (true = vyřízeno), jinak to hub.js uloží jako dřív. */
  function ulozRezim(r) {
    if (!io || rezim() === null) return false;
    ulozProfil('telefon', {rezim: r});
    return true;
  }
  async function ulozProfil(kde, zmena) {
    const r = await io.api('synchronizace', {akce: 'profil', profil: kde, zmena});
    if (r && r.error) throw new Error(r.error);
    if (r && r.profily && io.state) io.state.zarizeni = r.profily;
    return r;
  }

  /* ── stav a první otázka ─────────────────────────────────────────────── */
  async function hlidej() {
    if (!io) return;
    let s = null;
    try { s = await io.api('synchronizace'); } catch (_) { return; }
    if (!s || s.error) return;
    if (zmenaVidena !== null && s.zmena !== zmenaVidena && io.refreshState) {
      // Ze serveru přišlo něco nového — okno si znovu načte stav (motiv, panel…).
      try { await io.refreshState(); } catch (_) { /* příště */ }
      zrcadli();
    }
    zmenaVidena = s.zmena;
    if (s.rozhodnout && !otazkaUkazana && !s.prostor) {
      otazkaUkazana = true;
      zeptejSe();
    }
  }

  async function zeptejSe() {
    if (!global.HubDialog || !global.HubDialog.vyber) return null;
    const volba = await global.HubDialog.vyber({
      title: 'Nastavení na serveru',
      text: 'Na serveru už máš uložené nastavení z jiného zařízení a tady máš něco nastaveného po svém. Co s tím?',
      volby: [
        {id: 'stahnout', label: 'Stáhnout nastavení ze serveru', popis: 'Tady se nastaví stejně jako na tvých ostatních zařízeních.', primary: true},
        {id: 'nahrat', label: 'Nahrát tyto ze zařízení', popis: 'Na server se uloží nastavení odsud a ostatní zařízení ho převezmou.'},
        {id: 'sloucit', label: 'Sloučit', popis: 'Nic se neztratí: agenti a rychlé zprávy z obou míst zůstanou, jinak platí server.'},
      ],
      zrusit: 'Rozhodnu se později',
    });
    if (!volba) return null;
    try {
      // Mezitím to mohl vyřešit někdo v Nastavení → Data a synchronizace.
      const ted = await io.api('synchronizace');
      if (ted && !ted.rozhodnout) return ted;
      const r = await io.api('synchronizace', {akce: 'rozhodnout', volba});
      if (r && r.chyba && io.notice) io.notice(r.chyba);
      else if (io.notice) io.notice('Nastavení je synchronizované.');
      await poZmene(r);
      return r;
    } catch (err) { if (io.notice) io.notice(err.message); return null; }
  }

  let spusteno = false;
  /* Po stažení ze serveru: okno si znovu načte stav (motiv, režim, panel…). */
  async function poZmene(s) {
    if (s && typeof s.zmena === 'number') zmenaVidena = s.zmena;
    if (io && io.refreshState) { try { await io.refreshState(); } catch (_) { /* příště */ } }
    await zrcadli();
  }

  function init(hubIo) {
    io = hubIo;              // hub.js volá init při každém reload() — spustí se jednou
    if (spusteno) return;
    spusteno = true;
    zrcadli();
    setInterval(zrcadli, ZRCADLO_MS);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') zrcadli(); });
    // Jiný tab téhož prohlížeče změnil volbu → hned dál.
    global.addEventListener('storage', (ev) => { if (Object.values(UI).includes(ev.key)) zrcadli(); });
    setTimeout(hlidej, 4000);
    setInterval(hlidej, STAV_MS);
  }

  /* ── Nastavení → Vzhled: který profil se upravuje ─────────────────────── */
  let upravuji = null;     // 'pc' | 'telefon' — vybraný v Nastavení → Vzhled
  function vzhledProfil(hubIo) {
    io = io || hubIo;
    const p = () => profily();
    if (!upravuji) upravuji = trida();
    const efektivni = () => (p().stejny ? 'pc' : upravuji);
    // Upravuje se profil, ve kterém tohle okno právě je → změna platí hned tady.
    const zive = () => efektivni() === profilPro('pismo');
    return {
      trida,
      upravuji: () => (p().stejny ? 'pc' : upravuji),
      stejny: () => p().stejny,
      zive,
      nastavUpravuji(t) { upravuji = t === 'telefon' ? 'telefon' : 'pc'; },
      async nastavStejny(v) {
        const r = await io.api('synchronizace', {akce: 'stejny', stejny: !!v});
        if (r && r.profily && io.state) io.state.zarizeni = r.profily;
        await aplikujVse();
      },
      hodnota(k, vychozi) {
        if (zive() && k in UI) {
          const v = zPameti(k);
          return v === undefined ? vychozi : v;
        }
        const v = p()[efektivni()][k];
        return v === undefined ? vychozi : v;
      },
      async nastav(k, v) {
        if (zive() && k in UI) {
          doPameti(k, v);
          // Výslovná změna se do profilu zapíše hned (ne až zrcadlením).
          try { await ulozProfil(profilPro(k), {[k]: zPameti(k)}); } catch (_) { /* zrcadlení to zkusí znovu */ }
          await zrcadli();
          if (global.HubVzhled) global.HubVzhled.nacti();
          if (k === 'stavradek') document.dispatchEvent(new CustomEvent('hub-stavradek'));
          return;
        }
        await ulozProfil(efektivni(), {[k]: v});
        if (zive()) await aplikujVse();
      },
      motiv: () => p()[efektivni()].motiv,
      async nastavMotiv(id) {
        if (efektivni() === 'pc') {
          // Počítač: motiv drží hub jako dřív (Aladin Market → Motivy).
          const r = await io.api('pluginy', {akce: 'motiv-nastav', id});
          if (r.ok === false) throw new Error(r.message || 'Motiv se nezapnul.');
          if (io.refreshState) await io.refreshState();
          if (zive() && io.setMotiv) io.setMotiv(motiv());
          return;
        }
        await ulozProfil('telefon', {motiv: id});
        if (io.refreshState) await io.refreshState();
        if (zive() && io.setMotiv) io.setMotiv(motiv());
      },
      rezim: () => p()[efektivni()].rezim || '',
      async nastavRezim(r) {
        if (zive()) {
          if (r === '') {
            if (efektivni() === 'pc') {
              ls.set('hub-theme', null);
              io.api('config', {theme: ''}).catch(() => {});
            } else await ulozProfil('telefon', {rezim: ''});
            io.setTheme(!matchMedia('(prefers-color-scheme: light)').matches, false);
          } else {
            io.setTheme(r === 'dark', true);
          }
          // The save runs in the background; update the local profile now so the
          // re-rendered Settings highlight the mode that was just picked.
          if (io.state) {
            const z = io.state.zarizeni = io.state.zarizeni || {};
            z[efektivni()] = {...z[efektivni()], rezim: r};
          }
          return;
        }
        if (efektivni() === 'pc') await io.api('config', {theme: r});
        else await ulozProfil('telefon', {rezim: r});
        if (io.refreshState) await io.refreshState();
      },
    };
  }

  async function aplikujVse() {
    if (io && io.refreshState) { try { await io.refreshState(); } catch (_) { /* nic */ } }
    if (io && io.setMotiv) io.setMotiv(motiv());
    await zrcadli();
  }

  /* Řádek „Vzhled pro: Počítač | Telefon“ + „Stejný vzhled všude“ nahoru do
     Nastavení → Vzhled. `prekresli` nakreslí sekci znovu (jiný profil). */
  function vzhledHlavicka(hubIo, radek, prekresli) {
    const P = vzhledProfil(hubIo);
    const frag = document.createDocumentFragment();
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.checked = P.stejny();
    cb.onchange = async () => {
      try { await P.nastavStejny(cb.checked); } catch (err) { if (io.notice) io.notice(err.message); }
      prekresli();
    };
    frag.appendChild(radek('Stejný vzhled všude',
      'Vypni, když chceš na telefonu jiný motiv, režim nebo velikost textu než na počítači.', cb));
    if (!P.stejny()) {
      const seg = document.createElement('div');
      seg.className = 'set-seg sync-seg';
      for (const [t, ico, nazev] of [['pc', 'i-laptop', 'Počítač'], ['telefon', 'i-phone', 'Telefon']]) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'set-seg-btn sync-seg-btn' + (P.upravuji() === t ? ' on' : '');
        b.innerHTML = '<svg class="ico"><use href="#' + ico + '"/></svg>';
        b.appendChild(document.createTextNode(nazev + (trida() === t ? ' (toto)' : '')));
        b.setAttribute('aria-pressed', P.upravuji() === t ? 'true' : 'false');
        b.onclick = () => { P.nastavUpravuji(t); prekresli(); };
        seg.appendChild(b);
      }
      frag.appendChild(radek('Upravuješ vzhled pro',
        P.zive() ? 'Změny se projeví hned tady.' : 'Změny se projeví na ' + (P.upravuji() === 'telefon' ? 'telefonu.' : 'počítači.'), seg));
    }
    return {frag, P};
  }

  /* ── Nastavení → Data a synchronizace ───────────────────────────────────────── */
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function pred(t) {
    if (!t) return 'zatím nikdy';
    const s = Math.max(0, Math.round(Date.now() / 1000 - t));
    if (s < 60) return 'před chvílí';
    if (s < 3600) return 'před ' + Math.round(s / 60) + ' min';
    if (s < 86400) return 'před ' + Math.round(s / 3600) + ' h';
    return new Date(t * 1000).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit'});
  }
  function cas(t) {
    return new Date(t * 1000).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit'});
  }
  function radek(nazev, popis, ovladani) {
    const r = el('div', 'set-row');
    const l = el('div', 'set-row-text');
    l.appendChild(el('div', 'set-row-name', nazev));
    if (popis) l.appendChild(el('div', 'set-row-desc', popis));
    r.append(l, ovladani);
    return r;
  }

  function sekce(hubIo) {
    io = io || hubIo;
    const box = el('div', 'set-sec sync-sec');
    box.appendChild(el('div', 'set-title', 'Synchronizace'));
    box.appendChild(el('div', 'set-note',
      'Tvoje nastavení se ukládá i na server, ke kterému je appka přihlášená. Na jiném počítači se po přihlášení stáhne samo ' +
      'a telefon dostane svůj vzhled.'));
    const telo = el('div');
    box.appendChild(telo);

    async function nakresli(s) {
      telo.textContent = '';
      if (!s) {
        try { s = await hubIo.api('synchronizace'); } catch (err) { telo.appendChild(el('div', 'set-note', err.message)); return; }
      }
      if (s.error) { telo.appendChild(el('div', 'set-note', s.error)); return; }

      // Stav jednou větou.
      const stav = el('div', 'sync-stav');
      const tecka = el('span', 'sync-tecka');
      let text;
      if (!s.prihlaseno) { text = s.test ? 'Zkušební okno se k serveru nepřipojuje.' : 'Nejsi přihlášený k serveru.'; tecka.classList.add('vyp'); }
      else if (!s.zapnuto) { text = 'Vypnuto'; tecka.classList.add('vyp'); }
      else if (s.rozhodnout) { text = 'Čeká na tvoje rozhodnutí'; tecka.classList.add('ceka'); }
      else if (s.chyba) { text = s.chyba; tecka.classList.add('chyba'); }
      else if (s.prostor && !s.naposledy) { text = 'Čeká, až nastavení pošle appka na počítači'; tecka.classList.add('ceka'); }
      else { text = 'Synchronizováno ' + pred(s.naposledy); tecka.classList.add('ok'); }
      stav.append(tecka, el('span', null, text));
      telo.appendChild(stav);

      if (!s.prihlaseno) {
        if (!s.test) {
          telo.appendChild(el('div', 'set-note', 'Přihlas se v Nastavení → Účet a nastavení se začne ukládat i na server.'));
          const b = el('button', 'btn', 'Otevřít Účet');
          b.type = 'button';
          b.onclick = () => { if (global.HubSettings) global.HubSettings.open({...hubIo, state: hubIo.state, tab: 'ucet'}); };
          telo.appendChild(b);
        }
        telo.appendChild(skupinyBlok(s, true));
        return;
      }

      if (s.rozhodnout) {
        const k = el('div', 'sync-otazka');
        k.appendChild(el('div', 'set-row-name', 'Na serveru už je nastavení z jiného zařízení.'));
        const tl = el('div', 'sync-tlacitka');
        for (const [id, t, prim] of [['stahnout', 'Stáhnout ze serveru', true], ['nahrat', 'Nahrát tyto ze zařízení'], ['sloucit', 'Sloučit']]) {
          const b = el('button', 'btn' + (prim ? ' primary' : ''), t);
          b.type = 'button';
          b.onclick = async () => {
            tl.querySelectorAll('button').forEach((x) => { x.disabled = true; });
            try {
              const r = await hubIo.api('synchronizace', {akce: 'rozhodnout', volba: id});
              await poZmene(r);
              nakresli(r);
            } catch (err) { if (hubIo.notice) hubIo.notice(err.message); nakresli(); }
          };
          tl.appendChild(b);
        }
        k.appendChild(tl);
        telo.appendChild(k);
      }

      const rows = el('div', 'set-rows');
      const zap = el('input');
      zap.type = 'checkbox';
      zap.checked = !!s.zapnuto;
      zap.onchange = async () => { nakresli(await hubIo.api('synchronizace', {akce: 'nastav', zapnuto: zap.checked})); };
      rows.appendChild(radek('Synchronizovat nastavení přes server',
        s.server && s.server.zmeneno ? 'Naposledy změněno na serveru ' + pred(s.server.zmeneno) + (s.server.zarizeni ? ' (' + s.server.zarizeni + ')' : '') + '.' : null, zap));
      telo.appendChild(rows);

      const tl = el('div', 'sync-tlacitka');
      const ted = el('button', 'btn primary', 'Synchronizovat teď');
      ted.type = 'button';
      ted.disabled = !s.zapnuto || s.rozhodnout;
      ted.onclick = async () => {
        ted.disabled = true;
        ted.textContent = 'Synchronizuji…';
        try {
          const r = await hubIo.api('synchronizace', {akce: 'ted'});
          await poZmene(r);
          nakresli(r);
        } catch (err) { if (hubIo.notice) hubIo.notice(err.message); nakresli(); }
      };
      const hist = el('button', 'btn', 'Obnovit předchozí…');
      hist.type = 'button';
      tl.append(ted, hist);
      telo.appendChild(tl);
      const histBox = el('div', 'sync-historie');
      telo.appendChild(histBox);
      hist.onclick = () => historie(histBox);

      telo.appendChild(skupinyBlok(s, false));
      if (s.vynechano && s.vynechano.length) {
        telo.appendChild(el('div', 'set-note sync-varovani',
          'Neposláno, protože to vypadá jako heslo nebo klíč: ' + s.vynechano.join(', ') + '. Uprav to a pošle se samo.'));
      }
      const smaz = el('button', 'btn danger sync-smazat', 'Smazat nastavení ze serveru');
      smaz.type = 'button';
      smaz.onclick = async () => {
        const ok = global.HubDialog
          ? await global.HubDialog.confirm('Nastavení i jeho historie zmizí ze serveru a synchronizace se tady vypne. Na tomhle zařízení zůstane, jak je.',
            {title: 'Smazat nastavení ze serveru', ok: 'Smazat', danger: true})
          : false;
        if (!ok) return;
        nakresli(await hubIo.api('synchronizace', {akce: 'smazat-server'}));
      };
      telo.appendChild(smaz);
    }

    function skupinyBlok(s, jenInfo) {
      const wrap = el('div');
      wrap.appendChild(el('div', 'sync-podnadpis', 'Co se synchronizuje'));
      const rows = el('div', 'set-rows');
      for (const g of s.skupiny || []) {
        const cb = el('input');
        cb.type = 'checkbox';
        cb.checked = !!g.zapnuto;
        cb.disabled = jenInfo;
        cb.onchange = async () => { nakresli(await hubIo.api('synchronizace', {akce: 'nastav', skupiny: {[g.id]: cb.checked}})); };
        rows.appendChild(radek(g.nazev, g.popis, cb));
      }
      wrap.appendChild(rows);
      wrap.appendChild(el('div', 'set-note',
        'Nikdy se neposílá: hesla, klíče a přihlášení ke službám, cesty ke složkám, poloha a velikost oken, přiblížení ' +
        'a šířka panelů. Ty patří jen tomuhle zařízení.'));
      return wrap;
    }

    async function historie(cil) {
      cil.textContent = '';
      cil.appendChild(el('div', 'set-note', 'Načítám historii…'));
      let r;
      try { r = await hubIo.api('synchronizace', {akce: 'historie'}); } catch (err) { r = {error: err.message}; }
      cil.textContent = '';
      if (!r || r.ok === false || r.error) { cil.appendChild(el('div', 'set-note', (r && r.error) || 'Historie teď není k dispozici.')); return; }
      if (!(r.historie || []).length) { cil.appendChild(el('div', 'set-note', 'Zatím tu nic není — předchozí stavy se začnou ukládat s první změnou.')); return; }
      const rows = el('div', 'set-rows');
      for (const h of r.historie) {
        const b = el('button', 'btn', 'Obnovit');
        b.type = 'button';
        b.onclick = async () => {
          const ok = global.HubDialog
            ? await global.HubDialog.confirm('Nastavení se vrátí do stavu z ' + cas(h.cas) + ' na všech zařízeních. I tenhle krok půjde vrátit.',
              {title: 'Obnovit předchozí nastavení', ok: 'Obnovit'})
            : true;
          if (!ok) return;
          b.disabled = true;
          try {
            const res = await hubIo.api('synchronizace', {akce: 'obnovit', id: h.id});
            if (res && res.ok === false && hubIo.notice) hubIo.notice(res.error || 'Obnova se nepovedla.');
            if (hubIo.refreshState) await hubIo.refreshState();
            await zrcadli();
            nakresli();
          } catch (err) { if (hubIo.notice) hubIo.notice(err.message); b.disabled = false; }
        };
        const n = h.polozek;
        const slovo = n === 1 ? 'položka' : (n >= 2 && n <= 4 ? 'položky' : 'položek');
        rows.appendChild(radek(cas(h.cas), [h.zarizeni, n + ' ' + slovo].filter(Boolean).join(' · '), b));
      }
      cil.appendChild(rows);
    }

    nakresli();
    return box;
  }

  global.HubSynchronizace = {init, trida, motiv, rezim, ulozRezim, vzhledProfil, vzhledHlavicka, sekce, zrcadli, zeptejSe};
})(window);
