/* Pluginy — jedna plocha pro napojení, pluginy a postupy (Nastavení → Napojení a pluginy).
 *
 * Postavená podle plochy Pluginy v Claude: nahoře „Tvoje pluginy“ (napojení i pluginy
 * v jednom seznamu), nabídka Přidat, „Oblíbené“, postupy (skilly) a Komunita; klik na
 * položku otevře detail se záložkami Přehled / Oprávnění / Napojení.
 *
 * Nic tu nenahrazuje stávající logiku: přihlášení, účty a repa GitHubu dělají
 * původní karty služeb (settings.js → sluzby), katalogy a skilly pluginy.js,
 * Komunita komunita.js. Tohle je jen obal; settings.js mu předá `deps`.
 *   HubPluginyPlocha.panel({io, state, sluzby, soucastAppky, stare, komunita,
 *                           staryPohled, P})
 * Třídy mají předponu plx-.
 */
'use strict';

(function (global) {
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const svg = (id) => '<svg class="ico" aria-hidden="true"><use href="#' + id + '"/></svg>';
  const ikonaBtn = (id, text, cls) => {
    const b = el('button', cls || 'plx-btn');
    b.type = 'button';
    b.innerHTML = (id ? svg(id) : '') + '<span></span>';
    b.querySelector('span').textContent = text || '';
    return b;
  };
  const host = (u) => { try { return new URL(String(u).replace(/ \(.*$/, '')).hostname; } catch (_) { return ''; } };
  const bezDoplnku = (t) => String(t || '').replace(/ \((HTTP|SSE|stdio)\)$/i, '');
  const POPIS_REZIMU = {allow: 'Vždy povolit', ask: 'Ptát se', deny: 'Zakázat'};
  const STAVY = {
    ok: ['plx-ok', 'Připojeno'], auth: ['plx-warn', 'Vyžaduje přihlášení'], err: ['plx-bad', 'Nepřipojeno'],
    unknown: ['plx-dim', 'Zjišťuji…'], off: ['plx-dim', 'Vypnuto'], zap: ['plx-ok', 'Zapnutý'], vyp: ['plx-dim', 'Vypnutý'],
  };

  function panel(d) {
    const io = d.io, P = d.P || global.HubPluginy;
    const root = el('div', 'plx');
    const D = {sluzby: null, mcp: null, plug: null, skilly: null, perm: {allow: [], deny: []},
               katalog: null, market: null, nacita: true,
               vyp: {servery: [], claudeai_vse: false}, akt: {nove: {}, aladin: {pluginy: {}, motivy: {}}, bezi: false}};
    let pohled = {typ: 'seznam'};
    let filtr = 'vse', dotaz = '', vsechny = false, tik = 0;
    let zrusene = false;

    const api = (n, body) => io.api(n, body);
    const toast = (t) => io.toast(t);

    /* ── data ────────────────────────────────────────────────────────────── */
    async function nactiMcp(obnovit) {
      let x = await api('mcp' + (obnovit ? '?refresh=1' : ''));
      for (let i = 0; x.running && i < 60 && root.isConnected; i++) {
        D.mcp = D.mcp || x;
        await new Promise((r) => setTimeout(r, 1200));
        x = await api('mcp');
      }
      if (!x.running) D.mcp = x;
    }

    async function nacti(obnovit) {
      const mine = ++tik;
      D.nacita = true;
      const ukoly = [
        api('connect' + (obnovit ? '?refresh=1' : '')).then((x) => { D.sluzby = x; }),
        nactiMcp(obnovit),
        api('pluginy' + (obnovit ? '?refresh=1' : '')).then((x) => { D.plug = x; }),
        api('mcp', {action: 'perm-all'}).then((x) => { D.perm = x; }),
        api('mcp', {action: 'vypnuta'}).then((x) => { D.vyp = x; }),
        nactiAkt(obnovit),
        api('pluginy?jen=skilly&zdroj=moje').then((x) => { D.skilly = x.skills || []; }),
      ];
      // Doporučení se berou potichu — bez nich plocha funguje, jen je v Oblíbených méně.
      api('pluginy?jen=napojeni').then((x) => { D.katalog = x.items || []; kresliJenSeznam(); }, () => { D.katalog = []; });
      api('pluginy?jen=market').then((x) => { D.market = x.pluginy || []; kresliJenSeznam(); }, () => { D.market = []; });
      for (const u of ukoly) {
        u.then(() => { if (mine === tik) kresliJenSeznam(); }, () => {});
      }
      await Promise.allSettled(ukoly);
      if (mine === tik) { D.nacita = false; kresli(); }
    }

    /* Nové verze: kontrola je rychlá (disk), obnova marketplace běží na pozadí a stav se dotáhne znovu. */
    let aktTik = 0;
    async function nactiAkt(obnovit, pokus) {
      const mine = ++aktTik;
      try { D.akt = await api('pluginy?jen=aktualizace' + (obnovit ? '&refresh=1' : '')); } catch (_) { return; }
      if (D.akt.bezi && (pokus || 0) < 8 && root.isConnected) {
        setTimeout(() => { if (mine === aktTik) nactiAkt(false, (pokus || 0) + 1).then(() => kresliJenSeznam()); }, 6000);
      }
    }
    const novaVerze = (it) => it.druh === 'plugin' ? D.akt.nove[it.plugin.id] : it.druh === 'appka' ? D.akt.aladin.pluginy[it.appka.id] : null;
    const pocetNovych = () => moje().filter((i) => novaVerze(i)).length + Object.keys(D.akt.aladin.motivy).length;

    const kresliJenSeznam = () => { if (pohled.typ === 'seznam' && !zrusene && !aktivniPole()) kresli(); };
    const aktivniPole = () => root.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)
      && document.activeElement.type !== 'checkbox';

    const jeVypnuto = (jmena) => jmena.length > 0 && (D.vyp.servery.includes(jmena[0]) && jmena.every((j) => D.vyp.servery.includes(j)) ||
      (D.vyp.claudeai_vse && jmena.every((j) => j.startsWith('claude.ai '))));
    const pravidlo = (j) => 'mcp__' + String(j).replace(/[^A-Za-z0-9_-]/g, '_');

    function stavZ(list) {
      if (!list.length) return 'unknown';
      if (list.some((s) => s === 'auth')) return 'auth';
      if (list.every((s) => s === 'ok')) return 'ok';
      if (list.some((s) => s === 'fail')) return 'err';
      if (list.some((s) => s === 'ok')) return 'ok';
      return 'unknown';
    }

    /* Tvoje pluginy: služby s účty, ostatní napojení, pluginy Claude Code a pluginy appky. */
    function moje() {
      const out = [];
      const sl = (D.sluzby && D.sluzby.services) || [];
      const zabrane = new Set((D.sluzby && D.sluzby.servers) || []);
      const srv = (D.mcp && D.mcp.servers) || [];
      for (const s of sl) {
        if (!(s.accounts || []).length) continue;
        if (s.id === 'vlastni') {      // každé vlastní napojení zvlášť, jako v Claude
          for (const a of s.accounts) {
            out.push({key: 'svc:vlastni|' + a.name, druh: 'napojeni', nazev: a.label && a.label !== 'hlavní' ? a.label : a.name,
                      popis: a.detail || '', puvod: 'Vlastní napojení' + (a.detail ? ' · ' + a.detail : ''), stav: stavZ([a.state]),
                      stavText: a.status, jmena: [a.name], svc: {...s, accounts: [a]}, vypnuto: jeVypnuto([a.name]), vyvojar: 'Vlastní'});
          }
          continue;
        }
        const jmena = s.accounts.map((a) => a.name);
        out.push({key: 'svc:' + s.id, druh: 'napojeni', nazev: s.label, popis: s.note,
                  puvod: s.id === 'vlastni' ? 'Vlastní napojení' : 'Služba · ' + (s.accounts.length > 1 ? s.accounts.length + ' účty' : 'napojená'),
                  stav: stavZ(s.accounts.map((a) => a.state)), jmena, svc: s,
                  vypnuto: jeVypnuto(jmena), vyvojar: s.id === 'vlastni' ? 'Vlastní' : 'Aladin'});
      }
      for (const s of srv) {
        if (zabrane.has(s.name) && s.scope !== 'local') continue;
        const app = d.soucastAppky ? d.soucastAppky(s) : null;
        if (s.name === 'whatsapp') continue;
        const claudeAi = s.name.startsWith('claude.ai ');
        out.push({key: 'mcp:' + s.name + '|' + (s.where || ''), druh: 'napojeni',
                  nazev: app ? app.nazev : s.name.replace(/^claude\.ai /, ''),
                  popis: app ? app.popis : '',
                  puvod: app ? 'Součást Aladina' : claudeAi ? 'Konektor z účtu claude.ai' :
                    (host(s.target) ? 'Vlastní napojení · ' + host(s.target) : 'Místní napojení'),
                  stav: ({ok: 'ok', auth: 'auth', fail: 'err'})[s.state] || (s.state === 'local' || s.state === 'pc' ? 'unknown' : 'unknown'),
                  stavText: s.status, jmena: [s.name], srv: s, ico: app ? app.ico : claudeAi ? 'i-globe' : undefined,
                  vypnuto: jeVypnuto([s.name]), vyvojar: app ? 'Aladin' : claudeAi ? 'claude.ai' : 'Vlastní',
                  logo: P && P.logoZUrl ? P.logoZUrl(s.target || '') : ''});
      }
      // Vypnuté napojení Claude Code ze seznamu vynechá — plocha ho ukáže dál, ať jde zase zapnout.
      const videna = new Set(out.flatMap((i) => i.jmena || []));
      for (const j of D.vyp.servery) {
        if (videna.has(j)) continue;
        const claudeAi = j.startsWith('claude.ai ');
        out.push({key: 'mcp:' + j + '|', druh: 'napojeni', nazev: j.replace(/^claude\.ai /, ''), popis: '',
                  puvod: claudeAi ? 'Konektor z účtu claude.ai' : 'Napojení', stav: 'unknown', jmena: [j], vypnuto: true,
                  srv: {name: j, state: 'unknown', status: 'vypnuto', target: '', scope: claudeAi ? 'account' : 'user',
                        odebrat: claudeAi ? {lze: false, kde: 'konektor z účtu claude.ai',
                          jak: 'Konektor patří k tvému účtu na claude.ai — odeber ho tam. Tady ho jde jen vypnout.',
                          odkaz: 'https://claude.ai/settings/connectors'} : {lze: false}},
                  vyvojar: claudeAi ? 'claude.ai' : 'Vlastní'});
      }
      const cc = (D.plug && D.plug.cc) || {installed: [], available: []};
      for (const p of cc.installed) {
        const [jmeno, trh] = p.id.split('@');
        const v = cc.available.find((a) => a.id === p.id);
        out.push({key: 'plg:' + p.id, druh: 'plugin', nazev: jmeno, popis: v ? v.description : '',
                  puvod: 'Plugin · ' + (trh === 'nahrane' ? 'Nahraný' : trh || '') + (p.scope === 'project' ? ' · jen projekt' : ''),
                  stav: p.enabled ? 'zap' : 'vyp', plugin: p, vypnuto: !p.enabled, ico: 'i-plus', logo: v && v.logo,
                  vyvojar: trh === 'nahrane' ? 'Nahraný' : trh || ''});
      }
      for (const a of ((D.plug && D.plug.appka && D.plug.appka.plugins) || [])) {
        out.push({key: 'app:' + a.id, druh: 'appka', nazev: a.name, popis: a.description || a.error || '',
                  puvod: 'Plugin Aladina' + (a.version ? ' · ' + a.version : ''), stav: a.enabled ? 'zap' : 'vyp',
                  appka: a, vypnuto: !a.enabled, ico: 'i-aladin', vyvojar: a.author || 'Komunita'});
      }
      return out;
    }

    /* ── drobné stavební prvky ──────────────────────────────────────────── */
    function ikonka(nazev, ico, logo) {
      return P && P.ikonka ? P.ikonka(nazev, ico, logo) : el('span', 'plx-ikona', (nazev[0] || '?').toUpperCase());
    }

    function chip(stav, text) {
      const [cls, t] = STAVY[stav] || STAVY.unknown;
      const c = el('span', 'plx-chip ' + cls);
      c.innerHTML = '<i></i><span></span>';
      c.querySelector('span').textContent = text || t;
      return c;
    }

    function prepinac(zapnuto, popisek, fn) {
      const b = el('button', 'plx-switch' + (zapnuto ? ' on' : ''));
      b.type = 'button';
      b.setAttribute('role', 'switch');
      b.setAttribute('aria-checked', zapnuto ? 'true' : 'false');
      b.setAttribute('aria-label', popisek);
      b.title = popisek;
      b.innerHTML = '<span></span>';
      b.onclick = async (ev) => {
        ev.stopPropagation();
        b.disabled = true;
        try { await fn(!b.classList.contains('on')); } finally { b.disabled = false; }
      };
      return b;
    }

    /* Nabídka „…“ / Přidat: zavře se klikem mimo a Esc. */
    function nabidka(kotva, polozky, cls) {
      document.querySelectorAll('.plx-menu').forEach((m) => m.remove());
      const m = el('div', 'plx-menu ' + (cls || ''));
      m.setAttribute('role', 'menu');
      for (const p of polozky) {
        if (p === '-') { m.appendChild(el('div', 'plx-menu-cara')); continue; }
        const b = el('button', 'plx-menu-pol' + (p.danger ? ' danger' : ''));
        b.type = 'button';
        b.setAttribute('role', 'menuitem');
        b.innerHTML = (p.ico ? svg(p.ico) : '<span class="ico"></span>') + '<span></span>';
        b.querySelector('span:last-child').textContent = p.text;
        b.onclick = (ev) => { ev.stopPropagation(); zavri(); p.run(); };
        m.appendChild(b);
      }
      const zavri = () => {
        m.remove();
        document.removeEventListener('pointerdown', mimo, true);
        document.removeEventListener('keydown', klav, true);
      };
      const mimo = (ev) => { if (!m.contains(ev.target) && ev.target !== kotva && !kotva.contains(ev.target)) zavri(); };
      const klav = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); zavri(); kotva.focus(); } };
      document.addEventListener('pointerdown', mimo, true);
      document.addEventListener('keydown', klav, true);
      kotva.parentNode.appendChild(m);
      m.querySelector('.plx-menu-pol') && m.querySelector('.plx-menu-pol').focus();
      return m;
    }

    /* Okno (dialog) — pro Přidat vlastní napojení, Nahrát plugin, Přidat marketplace. */
    function okno(titul, telo, hotovo) {
      const wrap = el('div', 'plx-okno');
      const box = el('div', 'plx-okno-box');
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      const hl = el('div', 'plx-okno-hlava');
      hl.appendChild(el('h3', '', titul));
      const x = el('button', 'plx-ikona-btn');
      x.type = 'button'; x.setAttribute('aria-label', 'Zavřít'); x.innerHTML = svg('i-close');
      hl.appendChild(x);
      box.append(hl, telo);
      wrap.appendChild(box);
      const zavri = () => { wrap.remove(); document.removeEventListener('keydown', klav, true); if (hotovo) hotovo(); };
      const klav = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); zavri(); } };
      x.onclick = zavri;
      wrap.addEventListener('pointerdown', (ev) => { if (ev.target === wrap) wrap.dataset.mimo = '1'; });
      wrap.addEventListener('click', (ev) => { if (ev.target === wrap && wrap.dataset.mimo) zavri(); });
      document.addEventListener('keydown', klav, true);
      document.body.appendChild(wrap);
      const pole = box.querySelector('input,textarea');
      if (pole) pole.focus();
      return {zavri, box};
    }

    function poleOkna(label, input, napoveda) {
      const r = el('label', 'plx-pole');
      r.appendChild(el('span', 'plx-pole-l', label));
      r.appendChild(input);
      if (napoveda) r.appendChild(el('small', '', napoveda));
      return r;
    }
    const vstup = (ph, typ) => {
      const i = el('input', 'set-input');
      i.placeholder = ph || '';
      i.type = typ || 'text';
      i.autocomplete = 'off';
      i.spellcheck = false;
      return i;
    };

    /* ── Přidat: vlastní napojení (dva kroky jako v Claude) ─────────────── */
    function vlastniNapojeni(predvyplnit) {
      const telo = el('div', 'plx-okno-telo');
      let krok = 1, rezim = 'url', zjisteno = null;
      let o = null;
      const kresliKrok = () => {
        telo.textContent = '';
        const stopa = el('div', 'plx-krok', 'Krok ' + krok + ' z 2');
        telo.appendChild(stopa);
        const chyba = el('div', 'plx-chyba');
        chyba.hidden = true;
        const tl = el('div', 'plx-okno-tlacitka');
        const zrusit = el('button', 'btn ghost', 'Zrušit');
        zrusit.type = 'button';
        zrusit.onclick = () => o.zavri();
        const dal = el('button', 'btn primary', krok === 1 ? 'Pokračovat' : 'Přidat');
        dal.type = 'button';
        const ukaz = (t) => { chyba.textContent = t; chyba.hidden = !t; };
        if (krok === 1) {
          const volba = el('div', 'plx-seg');
          for (const [id, t] of [['url', 'Adresa serveru'], ['prikaz', 'Místní příkaz']]) {
            const b = el('button', 'plx-seg-b' + (rezim === id ? ' on' : ''), t);
            b.type = 'button';
            b.onclick = () => { rezim = id; kresliKrok(); };
            volba.appendChild(b);
          }
          telo.appendChild(el('p', 'plx-popis', 'Napoj Clauda na nástroj, který není v katalogu — třeba vlastní software firmy nebo server, který stavíš.'));
          telo.appendChild(volba);
          const pole = rezim === 'url' ? vstup('https://mcp.example.com/mcp') : vstup('npx -y @firma/mcp-server');
          pole.value = (rezim === 'url' ? krok1.url : krok1.prikaz) || '';
          pole.oninput = () => { krok1[rezim === 'url' ? 'url' : 'prikaz'] = pole.value; };
          pole.onkeydown = (ev) => { if (ev.key === 'Enter') dal.click(); };
          telo.appendChild(poleOkna(rezim === 'url' ? 'Adresa serveru' : 'Příkaz', pole,
            rezim === 'url' ? '' : 'Spustí se na tomhle počítači v tvém uživatelském účtu.'));
          const varovani = el('div', 'plx-varovani');
          varovani.innerHTML = svg('i-error') + '<span></span>';
          varovani.querySelector('span').textContent = rezim === 'url'
            ? 'Aladin tohle napojení neověřila a nemůže zaručit jeho bezpečnost ani zacházení s daty. Používej jen napojení od vývojářů, kterým věříš.'
            : 'Příkaz poběží s tvými právy na tomhle počítači. Spouštěj jen programy, kterým věříš.';
          telo.append(varovani, chyba, tl);
          tl.append(zrusit, dal);
          dal.onclick = async () => {
            ukaz('');
            if (rezim === 'prikaz') {
              if (!(krok1.prikaz || '').trim()) return ukaz('Zadej příkaz, kterým se napojení spustí.');
              krok1.nazev = krok1.nazev || '';
              krok = 2; zjisteno = {auth: 'prikaz'}; return kresliKrok();
            }
            if (!(krok1.url || '').trim()) return ukaz('Zadej adresu serveru.');
            dal.disabled = true; dal.textContent = 'Zjišťuji…';
            try {
              zjisteno = await api('connect', {action: 'zjistit', url: krok1.url});
              krok1.nazev = krok1.nazev || zjisteno.nazev || '';
              krok = 2; kresliKrok();
            } catch (err) { ukaz(err.message || 'Nepovedlo se.'); dal.disabled = false; dal.textContent = 'Pokračovat'; }
          };
        } else {
          const nazev = vstup('Název napojení');
          nazev.value = krok1.nazev || '';
          nazev.oninput = () => { krok1.nazev = nazev.value; };
          telo.appendChild(poleOkna('Název', nazev));
          const metoda = {oauth: 'OAuth — přihlásíš se v prohlížeči po přidání', hlavicka: 'Klíč v hlavičce — server chce přihlášení bez OAuth',
                          zadne: 'Bez přihlášení', prikaz: 'Místní příkaz — bez přihlášení'}[zjisteno.auth] || '';
          const m = el('div', 'plx-zjisteno');
          m.appendChild(el('span', 'plx-pole-l', 'Způsob přihlášení'));
          m.appendChild(el('b', '', metoda));
          if (zjisteno.varovani) m.appendChild(el('small', '', zjisteno.varovani));
          telo.appendChild(m);
          const poz = el('details', 'plx-pokrocile');
          poz.appendChild(el('summary', '', 'Pokročilé nastavení'));
          const cid = vstup('Client ID (nech prázdné pro automatickou registraci)');
          const sec = vstup('Client secret (jen když ho služba vyžaduje)', 'password');
          const hl = vstup('Authorization: Bearer …');
          cid.value = krok1.cid || ''; sec.value = krok1.sec || ''; hl.value = krok1.hl || '';
          cid.oninput = () => { krok1.cid = cid.value; }; sec.oninput = () => { krok1.sec = sec.value; }; hl.oninput = () => { krok1.hl = hl.value; };
          if (zjisteno.auth !== 'prikaz') {
            if (zjisteno.auth === 'oauth' || zjisteno.auth === 'hlavicka') {
              poz.append(poleOkna('OAuth Client ID', cid, 'Server si běžně zaregistruje klienta sám (DCR). Vlastní ID zadej jen když to služba chce.'),
                         poleOkna('OAuth Client secret', sec));
            }
            poz.appendChild(poleOkna('Další hlavička', hl, 'Název: hodnota — třeba klíč k serveru. Uloží se do nastavení Aladina.'));
            if (zjisteno.auth === 'hlavicka') poz.open = true;
            telo.appendChild(poz);
          }
          telo.append(chyba, tl);
          const zpet = el('button', 'btn ghost', 'Zpět');
          zpet.type = 'button';
          zpet.onclick = () => { krok = 1; kresliKrok(); };
          tl.append(zpet, dal);
          dal.onclick = async () => {
            ukaz('');
            if (!(krok1.nazev || '').trim()) return ukaz('Pojmenuj napojení, ať se dá poznat.');
            dal.disabled = true; dal.textContent = 'Přidávám…';
            try {
              const r = zjisteno.auth === 'prikaz'
                ? await api('connect', {action: 'add-prikaz', label: krok1.nazev, prikaz: krok1.prikaz})
                : await api('connect', {action: 'add', service: 'vlastni', label: krok1.nazev, account: krok1.url,
                                        client_id: krok1.cid || '', client_secret: krok1.sec || '', header: krok1.hl || ''});
              if (r.ok === false) throw new Error(r.detail || 'Nepovedlo se.');
              o.zavri();
              toast((r.login && r.login.message) || (krok1.nazev + ' přidané.'));
              nacti(true);          // doběhne na pozadí a detail se překreslí sám
              jdi({typ: 'detail', klic: zjisteno.auth === 'prikaz' ? 'mcp:' + r.name + '|' : 'svc:vlastni',
                   jmeno: r.name, tab: zjisteno.auth === 'prikaz' ? 'prehled' : 'napojeni'});
            } catch (err) { ukaz(err.message || 'Nepovedlo se.'); dal.disabled = false; dal.textContent = 'Přidat'; }
          };
        }
      };
      const krok1 = {url: predvyplnit || '', prikaz: '', nazev: ''};
      o = okno('Přidat vlastní napojení', telo);
      kresliKrok();
    }

    /* Nahrát plugin / přidat marketplace: oboje je `claude plugin marketplace add`
       (složka na disku, GitHub owner/repo nebo adresa). */
    function zdrojOkno(titul, popis, ph, tlacitko, hotovoText) {
      const telo = el('div', 'plx-okno-telo');
      telo.appendChild(el('p', 'plx-popis', popis));
      const pole = vstup(ph);
      telo.appendChild(poleOkna('Zdroj', pole));
      const chyba = el('div', 'plx-chyba'); chyba.hidden = true;
      const tl = el('div', 'plx-okno-tlacitka');
      const zrusit = el('button', 'btn ghost', 'Zrušit'); zrusit.type = 'button';
      const ok = el('button', 'btn primary', tlacitko); ok.type = 'button';
      tl.append(zrusit, ok);
      telo.append(chyba, tl);
      const o = okno(titul, telo);
      zrusit.onclick = () => o.zavri();
      const jed = async () => {
        const z = pole.value.trim();
        if (!z) { chyba.textContent = 'Zadej zdroj.'; chyba.hidden = false; return; }
        ok.disabled = true; ok.textContent = 'Přidávám…'; chyba.hidden = true;
        try {
          const r = await api('pluginy', {akce: 'marketplace-add', zdroj: z});
          o.zavri();
          toast(r.message || hotovoText);
          await nacti(true);
          pohledCelyKatalog();
        } catch (err) {
          chyba.textContent = err.message || 'Nepovedlo se.'; chyba.hidden = false;
          ok.disabled = false; ok.textContent = tlacitko;
        }
      };
      ok.onclick = jed;
      pole.onkeydown = (ev) => { if (ev.key === 'Enter') jed(); };
    }

    function tvorbaSClaude() {
      if (!io.openTab) { toast('Tohle jde otevřít jen v okně appky.'); return; }
      const home = (io.state && io.state.home) || (d.state && d.state.home) || '';
      io.openTab({kind: 'project', path: home, title: 'nový plugin',
        prompt: 'Pomoz mi vytvořit plugin pro Claude Code. Nejdřív se zeptej, co má plugin umět (skilly, příkazy, ' +
          'pomocníci, napojení). Pak ho založ jako složku s .claude-plugin/plugin.json, přidej, co jsem popsal, ' +
          'a na konci mi řekni, jak ho nainstaluju (claude plugin marketplace add <složka>).'});
      if (global.HubSettings && HubSettings.close) HubSettings.close();
    }

    /* ── Nahrát plugin: .zip / .plugin / celá složka ──────────────────────── */
    const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
    const crc32 = (u8) => { let c = 0xFFFFFFFF; for (let i = 0; i < u8.length; i++) c = CRC[(c ^ u8[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };

    /* Složku okno zabalí samo do .zip (bez komprese) — server pak ověřuje jen jeden druh vstupu. */
    async function zabalSlozku(polozky) {
      const enc = new TextEncoder(), kusy = [], stred = [];
      let pozice = 0;
      const dt = new Date();
      const cas = (dt.getHours() << 11) | (dt.getMinutes() << 5) | (dt.getSeconds() >> 1);
      const datum = ((dt.getFullYear() - 1980) << 9) | ((dt.getMonth() + 1) << 5) | dt.getDate();
      for (const {path, file} of polozky) {
        const data = new Uint8Array(await file.arrayBuffer());
        const jm = enc.encode(path), crc = crc32(data);
        const lh = new DataView(new ArrayBuffer(30));
        lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint16(6, 0x0800, true); lh.setUint16(8, 0, true);
        lh.setUint16(10, cas, true); lh.setUint16(12, datum, true); lh.setUint32(14, crc, true);
        lh.setUint32(18, data.length, true); lh.setUint32(22, data.length, true); lh.setUint16(26, jm.length, true); lh.setUint16(28, 0, true);
        kusy.push(lh.buffer, jm, data);
        const ch = new DataView(new ArrayBuffer(46));
        ch.setUint32(0, 0x02014b50, true); ch.setUint16(4, 0x031e, true); ch.setUint16(6, 20, true); ch.setUint16(8, 0x0800, true);
        ch.setUint16(12, cas, true); ch.setUint16(14, datum, true); ch.setUint32(16, crc, true);
        ch.setUint32(20, data.length, true); ch.setUint32(24, data.length, true); ch.setUint16(28, jm.length, true);
        ch.setUint32(38, (0o100644 << 16) >>> 0, true); ch.setUint32(42, pozice, true);
        stred.push(ch.buffer, jm);
        pozice += 30 + jm.length + data.length;
      }
      const velikostStredu = stred.reduce((a, b) => a + (b.byteLength || b.length), 0);
      const end = new DataView(new ArrayBuffer(22));
      end.setUint32(0, 0x06054b50, true); end.setUint16(8, polozky.length, true); end.setUint16(10, polozky.length, true);
      end.setUint32(12, velikostStredu, true); end.setUint32(16, pozice, true);
      return new Blob([...kusy, ...stred, end.buffer], {type: 'application/zip'});
    }

    async function ctiEntry(entry, cesta, out) {
      if (entry.isFile) {
        const file = await new Promise((res, rej) => entry.file(res, rej));
        out.push({path: cesta + entry.name, file});
      } else if (entry.isDirectory) {
        if (entry.name === '.git') return;
        const r = entry.createReader();
        for (;;) {
          const davka = await new Promise((res, rej) => r.readEntries(res, rej));
          if (!davka.length) break;
          for (const e of davka) await ctiEntry(e, cesta + entry.name + '/', out);
        }
      }
    }

    async function ziskejVstup(dt, soubory) {
      // Vrací {blob, nazev} — hotový archiv, nebo složku zabalenou do zipu.
      const polozky = [];
      if (dt && dt.items && dt.items.length && dt.items[0].webkitGetAsEntry) {
        const entries = [...dt.items].map((i) => i.webkitGetAsEntry()).filter(Boolean);
        if (entries.length === 1 && entries[0].isFile) return {blob: await new Promise((res, rej) => entries[0].file(res, rej)), nazev: entries[0].name};
        for (const e of entries) await ctiEntry(e, '', polozky);
      } else {
        const fl = [...(soubory || [])];
        if (fl.length === 1 && !fl[0].webkitRelativePath) return {blob: fl[0], nazev: fl[0].name};
        for (const f of fl) {
          const rel = f.webkitRelativePath || f.name;
          if (!/(^|\/)\.git\//.test(rel)) polozky.push({path: rel, file: f});
        }
      }
      if (!polozky.length) throw new Error('Nic jsem nenašel — přetáhni .zip, .plugin nebo složku s pluginem.');
      const celkem = polozky.reduce((a, p) => a + p.file.size, 0);
      if (celkem > 48 * 1024 * 1024) throw new Error('Složka je větší než 48 MB — plugin by měl být menší.');
      return {blob: await zabalSlozku(polozky), nazev: (polozky[0].path.split('/')[0] || 'plugin') + '.zip'};
    }

    function nahratPlugin() {
      const telo = el('div', 'plx-okno-telo');
      telo.appendChild(el('p', 'plx-popis', 'Přetáhni sem archiv pluginu (.zip nebo .plugin) nebo celou složku s pluginem. ' +
        'Uvnitř musí být .claude-plugin/plugin.json. Nejdřív se ověří a ukáže ti, co plugin obsahuje — nainstaluje se až po potvrzení.'));
      const zona = el('div', 'plx-zona');
      zona.tabIndex = 0;
      zona.innerHTML = svg('i-up') + '<b>Přetáhni plugin sem</b><small>nebo vyber ze souborů</small>';
      const tl = el('div', 'plx-zona-tl');
      const f1 = el('input'); f1.type = 'file'; f1.accept = '.zip,.plugin,application/zip'; f1.hidden = true;
      const f2 = el('input'); f2.type = 'file'; f2.hidden = true; f2.setAttribute('webkitdirectory', ''); f2.multiple = true;
      const b1 = el('button', 'btn ghost', 'Vybrat soubor'); b1.type = 'button'; b1.onclick = () => f1.click();
      const b2 = el('button', 'btn ghost', 'Vybrat složku'); b2.type = 'button'; b2.onclick = () => f2.click();
      tl.append(b1, b2, f1, f2);
      const chyba = el('div', 'plx-chyba'); chyba.hidden = true;
      telo.append(zona, tl, chyba);
      const o = okno('Nahrát plugin', telo);
      const ukazChybu = (t) => { chyba.textContent = t; chyba.hidden = !t; };

      async function odesli(vstup) {
        ukazChybu('');
        zona.classList.add('plx-zona-pracuje');
        zona.querySelector('b').textContent = 'Ověřuji…';
        try {
          const {blob, nazev} = await vstup;
          if (blob.size > 50 * 1024 * 1024) throw new Error('Archiv je větší než 50 MB.');
          const tok = typeof TOKEN !== 'undefined' ? TOKEN : (io.token || '');
          const res = await fetch('/api/pluginy-nahrat?name=' + encodeURIComponent(nazev) + '&t=' + encodeURIComponent(tok), {method: 'POST', body: blob});
          let j = {};
          try { j = await res.json(); } catch (_) { /* není JSON */ }
          if (!res.ok || j.ok === false) throw new Error(j.detail || j.error || 'Soubor se nepodařilo ověřit (HTTP ' + res.status + ').');
          potvrzeni(j);
        } catch (err) {
          ukazChybu(err.message || 'Nepovedlo se.');
          zona.classList.remove('plx-zona-pracuje');
          zona.querySelector('b').textContent = 'Přetáhni plugin sem';
        }
      }

      function potvrzeni(j) {
        telo.textContent = '';
        const ob = j.obsah || {};
        const hlava = el('div', 'plx-nahled-hlava');
        hlava.appendChild(ikonka(j.nazev, undefined));
        const t = el('div');
        t.appendChild(el('b', '', j.nazev));
        t.appendChild(el('small', '', (j.druh === 'marketplace' ? 'Katalog pluginů' : 'Plugin') + (j.verze ? ' · verze ' + j.verze : '')));
        hlava.appendChild(t);
        telo.appendChild(hlava);
        if (j.popis) telo.appendChild(el('p', 'plx-popis', j.popis));
        const radky = [['Postupy (skilly)', (ob.skilly || []).length], ['Příkazy', (ob.prikazy || []).length],
                       ['Pomocníci (agenti)', (ob.agenti || []).length], ['Napojení (MCP)', (ob.mcp || []).length]].filter((x) => x[1]);
        const sez = el('div', 'plx-nahled-seznam');
        if (radky.length) for (const [k, n] of radky) { const r = el('div'); r.append(el('span', '', k), el('b', '', String(n))); sez.appendChild(r); }
        else sez.appendChild(el('div', 'plx-prazdno', j.druh === 'marketplace' ? 'Katalog — pluginy z něj nainstaluješ v seznamu.' : 'Plugin nemá žádné skilly, příkazy ani agenty.'));
        telo.appendChild(sez);
        if (ob.hooks || (ob.mcp || []).length) {
          const v = el('div', 'plx-varovani');
          v.innerHTML = svg('i-error') + '<span></span>';
          v.querySelector('span').textContent = 'Plugin obsahuje ' + [ob.hooks ? 'hooks (spouštějí příkazy při událostech v Claudovi)' : '', (ob.mcp || []).length ? 'napojení MCP (programy nebo servery, kterým Claude posílá data)' : ''].filter(Boolean).join(' a ') +
            '. Instaluj jen plugin od někoho, komu věříš.';
          telo.appendChild(v);
        }
        if (j.existuje) telo.appendChild(el('p', 'plx-popis', 'Plugin s tímhle názvem už je nahraný — nahradí se novější verzí (zapnutí zůstane).'));
        const bt = el('div', 'plx-okno-tlacitka');
        const zrusit = el('button', 'btn ghost', 'Zrušit'); zrusit.type = 'button';
        const ok = el('button', 'btn primary', j.existuje ? 'Aktualizovat' : j.druh === 'marketplace' ? 'Přidat katalog' : 'Nainstalovat'); ok.type = 'button';
        const nechtene = el('div', 'plx-chyba'); nechtene.hidden = true;
        bt.append(zrusit, ok);
        telo.append(nechtene, bt);
        zrusit.onclick = () => { api('pluginy', {akce: 'nahrat-zrusit', token: j.token}).catch(() => {}); o.zavri(); };
        ok.onclick = async () => {
          ok.disabled = true; ok.textContent = 'Instaluji…';
          try {
            const r = await api('pluginy', {akce: 'nahrat-potvrdit', token: j.token});
            o.zavri();
            toast(r.message || 'Hotovo.');
            await nacti(true);
            if (r.id) jdi({typ: 'detail', klic: 'plg:' + r.id});
          } catch (err) { nechtene.textContent = err.message || 'Nepovedlo se.'; nechtene.hidden = false; ok.disabled = false; ok.textContent = 'Zkusit znovu'; }
        };
      }

      f1.onchange = () => { if (f1.files.length) odesli(ziskejVstup(null, f1.files)); };
      f2.onchange = () => { if (f2.files.length) odesli(ziskejVstup(null, f2.files)); };
      zona.onclick = () => f1.click();
      zona.onkeydown = (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); f1.click(); } };
      for (const ud of ['dragenter', 'dragover']) zona.addEventListener(ud, (ev) => { ev.preventDefault(); zona.classList.add('plx-zona-nad'); });
      for (const ud of ['dragleave', 'drop']) zona.addEventListener(ud, () => zona.classList.remove('plx-zona-nad'));
      zona.addEventListener('drop', (ev) => { ev.preventDefault(); odesli(ziskejVstup(ev.dataTransfer, null)); });
    }

    const pridatPolozky = () => [
      {ico: 'i-up', text: 'Nahrát plugin', run: nahratPlugin},
      {ico: 'i-hub', text: 'Přidat vlastní napojení', run: () => vlastniNapojeni()},
      '-',
      {ico: 'i-compose', text: 'Vytvořit plugin s Claudem', run: tvorbaSClaude},
      '-',
      {ico: 'i-globe', text: 'Přidat marketplace', run: () => zdrojOkno('Přidat marketplace',
        'Katalog pluginů: GitHub owner/repo, adresa git nebo složka na disku.', 'owner/repo', 'Přidat', 'Marketplace přidaný.')},
    ];

    /* ── akce nad položkami ─────────────────────────────────────────────── */
    async function pluginAkce(body, ok) {
      try {
        const out = await api('pluginy', body);
        if (out.potvrdit) {
          const ano = await HubDialog.confirm(out.message + '\n\nPříkaz:\n' + out.potvrdit + '\n\nSpustit a nainstalovat?',
            {title: 'Instalace spustí příkaz', ok: 'Spustit a nainstalovat'});
          if (ano) return pluginAkce({...body, sha: out.sha}, ok);
          return false;
        }
        toast(out.message || ok || 'Hotovo.');
        return true;
      } catch (err) { toast(err.message || 'Nepovedlo se.'); return false; }
    }

    async function prepniPolozku(it, zap) {
      try {
        if (it.druh === 'plugin') {
          if (it.plugin.scope !== 'user') { toast('Tenhle plugin je jen pro projekt — zapíná se ve složce projektu.'); return; }
          if (!(await pluginAkce({akce: zap ? 'enable' : 'disable', id: it.plugin.id}))) return;
        } else if (it.druh === 'appka') {
          const r = await api('pluginy', {akce: zap ? 'appka-zapni' : 'appka-vypni', id: it.appka.id});
          if (r.ok === false) throw new Error(r.message || 'Nepovedlo se.');
          toast(zap ? 'Plugin zapnutý.' : 'Plugin vypnutý.');
        } else {
          for (const j of it.jmena) {
            const r = await api('mcp', {action: 'vypni', name: j, on: !zap});
            if (r.ok === false) throw new Error(r.detail || 'Nepovedlo se.');
            D.vyp = r;
          }
          toast(zap ? it.nazev + ' zapnuté.' : it.nazev + ' vypnuté — Claude ho nebude v nových chatech vůbec vidět.');
        }
        await nacti(false);
      } catch (err) { toast(err.message || 'Nepovedlo se.'); }
    }

    async function odeberNapojeni(it, hotovo) {
      const s = it.srv;
      if (!s) { jdi({typ: 'detail', klic: it.key, tab: 'napojeni'}); return; }
      const odeb = s.odebrat || {lze: !!s.removable};
      const jmeno = it.nazev;
      if (odeb.lze) {
        const kde = odeb.kde ? '\n\nZapsané: ' + odeb.kde + '.' : '';
        if (!(await HubDialog.confirm('Odebrat napojení ' + jmeno + '? Smaže se i uložené přihlášení k němu.' + kde +
          '\n\nProjeví se v nově otevřených chatech — v těch, co běží, zůstane do jejich zavření.',
          {title: 'Odebrat napojení', ok: 'Odebrat', danger: true}))) return;
        try {
          const r = await api('mcp', {action: 'remove', name: s.name, scope: s.scope === 'local' ? 'local' : 'user',
                                      path: s.scope === 'local' ? s.where : ''});
          toast(r.detail || jmeno + ' odebráno.');
          if (D.vyp.servery.includes(s.name)) await api('mcp', {action: 'vypni', name: s.name, on: false}).catch(() => {});
          await nacti(true);
          if (hotovo) hotovo();
        } catch (err) { toast('Nepovedlo se: ' + err.message); }
      } else {
        const otevrit = await HubDialog.confirm((odeb.kde ? odeb.kde + '.\n\n' : '') + (odeb.jak || 'Tohle napojení spravuje Aladin sama.'),
          {title: 'Odebrat odsud nejde', ok: odeb.odkaz ? 'Otevřít claude.ai' : 'Rozumím', zrusit: 'Zavřít', danger: false});
        if (otevrit && odeb.odkaz) io.open(odeb.odkaz);
      }
    }

    async function odinstalujPlugin(it, hotovo) {
      if (!(await HubDialog.confirm('Odinstalovat „' + it.nazev + '“?', {title: 'Odinstalovat plugin', ok: 'Odinstalovat'}))) return;
      if (await pluginAkce({akce: 'uninstall', id: it.plugin.id})) { await nacti(true); if (hotovo) hotovo(); }
    }

    async function aktualizujPolozku(it) {
      let ok = false;
      if (it.druh === 'plugin') ok = await pluginAkce({akce: 'update', id: it.plugin.id}, it.nazev + ' je aktualizovaný.');
      else if (it.druh === 'appka') {
        try {
          const r = await api('pluginy', {akce: 'aladin-aktualizuj', druh: 'pluginy', id: it.appka.id});
          toast(r.message || 'Aktualizováno.'); ok = true;
        } catch (err) { toast(err.message || 'Nepovedlo se.'); }
      }
      if (ok) await nacti(true);
      return ok;
    }

    async function aktualizujVse() {
      try {
        const r = await api('pluginy', {akce: 'aktualizovat-vse'});
        toast(r.message || 'Hotovo.');
      } catch (err) { toast(err.message || 'Nepovedlo se.'); }
      await nacti(true);
    }

    function stitekNova(it) {
      const n = novaVerze(it);
      if (!n) return null;
      const b = el('button', 'plx-nova');
      b.type = 'button';
      b.title = 'Aktualizovat' + (n.stara ? ' (teď ' + n.stara + ')' : '');
      b.innerHTML = svg('i-up') + '<span></span>';
      b.querySelector('span').textContent = 'Nová verze ' + n.nova;
      b.onclick = async (ev) => { ev.stopPropagation(); b.disabled = true; try { await aktualizujPolozku(it); } finally { b.disabled = false; } };
      return b;
    }

    function menuPolozky(it) {
      const p = [{ico: 'i-open', text: 'Podrobnosti', run: () => jdi({typ: 'detail', klic: it.key})}];
      if (it.druh === 'plugin' && it.plugin.scope === 'user') {
        p.push({ico: 'i-refresh', text: 'Aktualizovat', run: async () => { if (await pluginAkce({akce: 'update', id: it.plugin.id})) nacti(true); }});
        p.push('-', {ico: 'i-trash', text: 'Odinstalovat', danger: true, run: () => odinstalujPlugin(it)});
      } else if (it.druh === 'appka') {
        p.push('-', {ico: 'i-trash', text: 'Odebrat', danger: true, run: async () => {
          if (!(await HubDialog.confirm('Odebrat plugin „' + it.nazev + '“ z Aladina?', {title: 'Odebrat plugin', ok: 'Odebrat'}))) return;
          const r = await api('pluginy', {akce: 'appka-odeber', id: it.appka.id}).catch((e) => ({ok: false, message: e.message}));
          toast(r.message || (r.ok === false ? 'Nepovedlo se.' : 'Odebráno.'));
          nacti(true);
        }});
      } else if (it.druh === 'napojeni') {
        p.push({ico: 'i-refresh', text: 'Zkontrolovat znovu', run: () => nacti(true)});
        if (!(it.srv && d.soucastAppky && d.soucastAppky(it.srv))) p.push('-', {ico: 'i-trash', text: 'Odebrat', danger: true, run: () => odeberNapojeni(it)});
      }
      return p;
    }

    /* ── seznam (hlavní pohled) ─────────────────────────────────────────── */
    const shodaHledani = (...pole) => !dotaz || pole.join(' ').toLowerCase().includes(dotaz.toLowerCase());

    function radekMoje(it) {
      const r = el('div', 'plx-radek');
      r.tabIndex = 0;
      r.setAttribute('role', 'link');
      r.appendChild(ikonka(it.nazev, it.ico, it.logo));
      const t = el('div', 'plx-radek-text');
      t.appendChild(el('b', '', it.nazev));
      t.appendChild(el('small', '', it.puvod));
      r.appendChild(t);
      const nova = stitekNova(it);
      if (nova) r.appendChild(nova);
      const st = it.vypnuto && it.druh === 'napojeni' ? 'off' : it.stav;
      r.appendChild(chip(st, it.stav === 'unknown' && it.stavText ? it.stavText : null));
      if (!(it.srv && d.soucastAppky && d.soucastAppky(it.srv))) {
        r.appendChild(prepinac(!it.vypnuto, it.vypnuto ? 'Zapnout' : 'Vypnout', (zap) => prepniPolozku(it, zap)));
      } else r.appendChild(el('span', 'plx-switch-misto'));
      const dots = el('button', 'plx-ikona-btn');
      dots.type = 'button'; dots.setAttribute('aria-label', 'Další možnosti'); dots.setAttribute('aria-haspopup', 'menu');
      dots.innerHTML = svg('i-more');
      const kot = el('span', 'plx-kotva');
      kot.appendChild(dots);
      dots.onclick = (ev) => { ev.stopPropagation(); nabidka(dots, menuPolozky(it)); };
      r.appendChild(kot);
      const otevri = () => jdi({typ: 'detail', klic: it.key});
      r.onclick = otevri;
      r.onkeydown = (ev) => { if (ev.key === 'Enter' && ev.target === r) otevri(); };
      return r;
    }

    function karta(x) {
      const k = el('div', 'plx-karta');
      k.appendChild(ikonka(x.nazev, x.ico, x.logo));
      const t = el('div', 'plx-karta-text');
      const h = el('b', '', x.nazev);
      if (x.overeno) { const o = el('span', 'plx-overeno'); o.innerHTML = svg('i-check'); o.title = 'Oficiální'; h.appendChild(o); }
      t.appendChild(h);
      t.appendChild(el('div', 'plx-karta-popis', x.popis || ''));
      t.appendChild(el('small', '', x.puvod));
      k.appendChild(t);
      const b = el('button', 'plx-plus');
      b.type = 'button';
      b.setAttribute('aria-label', x.akceText || 'Přidat ' + x.nazev);
      b.title = x.akceText || 'Přidat';
      b.innerHTML = svg('i-plus');
      b.onclick = async (ev) => { ev.stopPropagation(); b.disabled = true; try { await x.akce(); } finally { b.disabled = false; } };
      k.appendChild(b);
      if (x.detail) { k.classList.add('klik'); k.onclick = x.detail; }
      return k;
    }

    function oblibene() {
      const out = [];
      const sl = (D.sluzby && D.sluzby.services) || [];
      const mam = new Set(moje().map((i) => i.nazev.toLowerCase()));
      for (const s of sl) {
        if ((s.accounts || []).length || s.id === 'vlastni' || s.id === 'whatsapp') continue;
        out.push({druh: 'napojeni', nazev: s.label, popis: s.note, puvod: 'Napojení · Aladin', overeno: true,
                  akce: async () => jdi({typ: 'detail', klic: 'svc:' + s.id, tab: 'napojeni'}), detail: () => jdi({typ: 'detail', klic: 'svc:' + s.id, tab: 'napojeni'})});
      }
      for (const x of (D.katalog || []).slice(0, 12)) {
        if (mam.has((x.title || '').toLowerCase())) continue;
        out.push({druh: 'napojeni', nazev: x.title, popis: x.description, overeno: !!x.official, logo: x.logo,
                  puvod: 'Napojení · ' + (x.official ? 'oficiální' : host(x.url)),
                  akce: () => vlastniNapojeni(x.url)});
      }
      const cc = (D.plug && D.plug.cc) || {available: [], installed: []};
      const mamPl = new Set(cc.installed.map((p) => p.id));
      for (const p of cc.available.filter((p) => !mamPl.has(p.id)).slice(0, 10)) {
        out.push({druh: 'plugin', nazev: p.name, popis: p.description, puvod: 'Plugin · ' + p.marketplace, overeno: false,
                  ico: 'i-plus', logo: p.logo, akceText: 'Nainstalovat',
                  akce: async () => { if (await pluginAkce({akce: 'install', id: p.id})) nacti(true); }});
      }
      const ap = new Set(((D.plug && D.plug.appka && D.plug.appka.plugins) || []).map((a) => a.id));
      for (const p of (D.market || []).filter((p) => !p.installed && !ap.has(p.id)).slice(0, 6)) {
        out.push({druh: 'appka', nazev: p.name || p.id, popis: p.description, puvod: 'Plugin Aladina · Market', ico: 'i-aladin',
                  akceText: 'Nainstalovat',
                  akce: async () => {
                    try {
                      const r = await api('pluginy', {akce: 'market-instaluj', druh: 'pluginy', id: p.id});
                      toast(r.message || 'Nainstalováno — zapneš ho v seznamu.');
                      nacti(true);
                    } catch (err) { toast(err.message || 'Nepovedlo se.'); }
                  }});
      }
      return out;
    }

    function sekceHlavicka(nazev, akceText, fn) {
      const h = el('div', 'plx-sekce-hlava');
      h.appendChild(el('h3', '', nazev));
      if (akceText) {
        const b = el('button', 'plx-odkaz');
        b.type = 'button';
        b.innerHTML = '<span></span>' + svg('i-chevron');
        b.querySelector('span').textContent = akceText;
        b.onclick = fn;
        h.appendChild(b);
      }
      return h;
    }

    function kresliSeznam(telo) {
      const ukaz = (druh) => filtr === 'vse' || filtr === druh;
      // Tvoje pluginy
      const mojeAll = moje().filter((i) => (filtr === 'vse' || (filtr === 'napojeni' && i.druh === 'napojeni') ||
        (filtr === 'pluginy' && i.druh !== 'napojeni')) && shodaHledani(i.nazev, i.popis, i.puvod));
      if (filtr !== 'postupy') {
        mojeAll.sort((x, y) => (novaVerze(y) ? 1 : 0) - (novaVerze(x) ? 1 : 0));   // s novou verzí nahoru
        const sek = el('section', 'plx-sekce');
        const MAX = 6;
        sek.appendChild(sekceHlavicka('Tvoje pluginy', mojeAll.length > MAX ? (vsechny ? 'Méně' : 'Zobrazit vše (' + mojeAll.length + ')') : '',
          () => { vsechny = !vsechny; kresli(); }));
        const sez = el('div', 'plx-seznam');
        if (D.nacita && !mojeAll.length) sez.appendChild(el('div', 'plx-prazdno', 'Načítám…'));
        else if (!mojeAll.length) sez.appendChild(el('div', 'plx-prazdno', dotaz ? 'Nic takového nemáš.' : 'Zatím nic. Vyber si níž, nebo použij Přidat.'));
        for (const it of (vsechny ? mojeAll : mojeAll.slice(0, MAX))) sez.appendChild(radekMoje(it));
        const nn = pocetNovych();
        if (nn) {
          const ba = ikonaBtn('i-up', 'Aktualizovat vše (' + nn + ')', 'plx-btn plx-btn-mala');
          ba.onclick = async () => { ba.disabled = true; try { await aktualizujVse(); } finally { ba.disabled = false; } };
          sek.querySelector('.plx-sekce-hlava').insertBefore(ba, sek.querySelector('.plx-sekce-hlava .plx-odkaz'));
        }
        sek.appendChild(sez);
        telo.appendChild(sek);
      }
      // Oblíbené
      if (filtr !== 'postupy') {
        const obl = oblibene().filter((x) => (filtr === 'vse' || (filtr === 'napojeni' && x.druh === 'napojeni') ||
          (filtr === 'pluginy' && x.druh !== 'napojeni')) && shodaHledani(x.nazev, x.popis));
        const sek = el('section', 'plx-sekce');
        sek.appendChild(sekceHlavicka(dotaz ? 'Z katalogů' : 'Oblíbené', 'Zobrazit vše', () => pohledCelyKatalog()));
        const mr = el('div', 'plx-mrizka');
        if (!obl.length) mr.appendChild(el('div', 'plx-prazdno', D.nacita ? 'Načítám katalogy…' : 'V katalozích nic takového není.'));
        for (const x of obl.slice(0, vsechny || dotaz ? 40 : 10)) mr.appendChild(karta(x));
        sek.appendChild(mr);
        telo.appendChild(sek);
      }
      // Pracovní postupy
      if (ukaz('postupy') || filtr === 'vse') {
        const sk = (D.skilly || []).filter((s) => shodaHledani(s.name, s.description));
        const sek = el('section', 'plx-sekce');
        sek.appendChild(sekceHlavicka('Pracovní postupy', 'Zobrazit vše', () => jdi({typ: 'postupy'})));
        const mr = el('div', 'plx-mrizka');
        if (!sk.length) mr.appendChild(el('div', 'plx-prazdno', D.nacita ? 'Načítám…' : 'Žádné postupy nenalezeny.'));
        for (const s of sk.slice(0, filtr === 'postupy' ? 40 : 6)) {
          mr.appendChild(karta({nazev: '/' + s.name, popis: s.description, puvod: 'Postup · ' + (s.plugin || 'moje příkazy'), ico: 'i-bolt',
                                akceText: 'Podrobnosti', akce: () => jdi({typ: 'postupy'}), detail: () => jdi({typ: 'postupy'})}));
        }
        sek.appendChild(mr);
        telo.appendChild(sek);
      }
      // Komunita
      if (filtr === 'vse') {
        const sek = el('section', 'plx-sekce');
        sek.appendChild(sekceHlavicka('Používají kolegové', 'Otevřít Komunitu', () => jdi({typ: 'komunita'})));
        const k = el('div', 'plx-komunita');
        k.appendChild(el('span', '', 'Co si zapnuli a sdílejí lidé z tvé firmy — napojení, pluginy, postupy i agenti. Jedním klikem si to přidáš taky.'));
        sek.appendChild(k);
        telo.appendChild(sek);
        const trh = el('section', 'plx-sekce');
        trh.appendChild(sekceHlavicka('Pro samotného Aladina', 'Motivy a pluginy appky', () => jdi({typ: 'trh'})));
        const kk = el('div', 'plx-komunita');
        kk.appendChild(el('span', '', 'Aladin Market: motivy vzhledu, pluginy appky a skilly, které Aladin přibaluje.'));
        trh.appendChild(kk);
        telo.appendChild(trh);
      }
    }

    function kresliHlavu(h) {
      const radek = el('div', 'plx-titulek');
      radek.appendChild(el('h2', '', 'Pluginy'));
      const dots = el('button', 'plx-ikona-btn');
      dots.type = 'button'; dots.setAttribute('aria-label', 'Další možnosti'); dots.innerHTML = svg('i-more');
      const kot = el('span', 'plx-kotva'); kot.appendChild(dots);
      dots.onclick = () => nabidka(dots, [
        {ico: 'i-refresh', text: 'Obnovit vše a zkontrolovat nové verze', run: () => nacti(true)},
        {ico: 'i-globe', text: D.vyp.claudeai_vse ? 'Zapnout konektory z claude.ai' : 'Vypnout všechny konektory z claude.ai', run: async () => {
          try {
            const r = await api('mcp', {action: 'claudeai-vse', on: !D.vyp.claudeai_vse});
            D.vyp = r;
            toast(r.claudeai_vse ? 'Konektory z claude.ai jsou vypnuté — v nových chatech nebudou.' : 'Konektory z claude.ai jsou zase zapnuté.');
            nacti(true);
          } catch (err) { toast(err.message || 'Nepovedlo se.'); }
        }},
        {ico: 'i-folder', text: 'Původní zobrazení', run: () => d.staryPohled && d.staryPohled()},
      ], 'vpravo');
      radek.appendChild(kot);
      h.appendChild(radek);
      const lista = el('div', 'plx-lista');
      const hled = el('label', 'plx-hledani');
      hled.innerHTML = svg('i-search');
      const inp = el('input');
      inp.type = 'search'; inp.placeholder = 'Hledat'; inp.autocomplete = 'off'; inp.spellcheck = false;
      inp.setAttribute('aria-label', 'Hledat pluginy');
      inp.value = dotaz;
      let t = null;
      inp.oninput = () => { dotaz = inp.value.trim(); clearTimeout(t); t = setTimeout(() => { kresli(true); }, 150);
        if (dotaz.length >= 2) hledejKatalog(dotaz); };
      hled.appendChild(inp);
      lista.appendChild(hled);
      const seg = el('div', 'plx-seg');
      for (const [id, tx] of [['vse', 'Vše'], ['napojeni', 'Napojení'], ['pluginy', 'Pluginy'], ['postupy', 'Postupy']]) {
        const b = el('button', 'plx-seg-b' + (filtr === id ? ' on' : ''), tx);
        b.type = 'button';
        b.onclick = () => { filtr = id; kresli(); };
        seg.appendChild(b);
      }
      lista.appendChild(seg);
      const add = ikonaBtn('i-plus', 'Přidat', 'plx-btn plx-btn-hlavni');
      const kotA = el('span', 'plx-kotva'); kotA.appendChild(add);
      add.setAttribute('aria-haspopup', 'menu');
      add.onclick = () => nabidka(add, pridatPolozky(), 'vpravo');
      lista.appendChild(kotA);
      h.appendChild(lista);
      return inp;
    }

    let hledTik = 0;
    async function hledejKatalog(q) {
      const mine = ++hledTik;
      try {
        const x = await api('pluginy?jen=napojeni&q=' + encodeURIComponent(q));
        if (mine !== hledTik) return;
        D.katalog = x.items || [];
        kresliJenSeznam();
      } catch (_) { /* bez katalogu to jde taky */ }
    }

    /* ── detail ─────────────────────────────────────────────────────────── */
    function najdi(klic) {
      let it = moje().find((i) => i.key === klic);
      if (it) return it;
      if (klic.startsWith('mcp:') && pohled.jmeno) {     // právě přidané, ještě bez kontroly stavu
        it = moje().find((i) => i.jmena && i.jmena.includes(pohled.jmeno));
        if (it) return it;
        return {key: klic, druh: 'napojeni', nazev: pohled.jmeno, popis: '', puvod: 'Místní napojení', stav: 'unknown',
                jmena: [pohled.jmeno], srv: {name: pohled.jmeno, state: 'unknown', status: 'zjišťuji…', target: '', scope: 'user'}, vyvojar: 'Vlastní'};
      }
      if (klic === 'svc:vlastni') { it = moje().find((i) => i.key.startsWith('svc:vlastni|')); if (it) return it; }
      if (klic.startsWith('svc:')) {
        const s = ((D.sluzby && D.sluzby.services) || []).find((x) => 'svc:' + x.id === klic);
        if (s) return {key: klic, druh: 'napojeni', nazev: s.label, popis: s.note, puvod: 'Služba', stav: 'unknown', jmena: [], svc: s,
                       vyvojar: 'Aladin', nova: true};
      }
      return null;
    }

    const zdrojTarget = (it) => bezDoplnku((it.srv && it.srv.target) || (it.svc && (it.svc.id === 'vlastni' ? '' : '')) || '');

    function fakt(nazev, hodnota, napoveda) {
      const f = el('div', 'plx-fakt');
      f.appendChild(el('small', '', nazev));
      const h = el('div', 'plx-fakt-h');
      if (hodnota instanceof Node) h.appendChild(hodnota); else h.textContent = hodnota;
      if (napoveda) h.title = napoveda;
      f.appendChild(h);
      return f;
    }

    function zaklopDetail(it) {
      const w = el('div', 'plx-detail');
      const zpet = el('button', 'plx-zpet');
      zpet.type = 'button';
      zpet.innerHTML = svg('i-back') + '<span>Pluginy</span>';
      zpet.onclick = () => jdi({typ: 'seznam'});
      w.appendChild(zpet);
      const hl = el('div', 'plx-det-hlava');
      hl.appendChild(ikonka(it.nazev, it.ico, it.logo));
      const t = el('div', 'plx-det-nazev');
      t.appendChild(el('h2', '', it.nazev));
      t.appendChild(el('small', '', it.puvod));
      hl.appendChild(t);
      const pravo = el('div', 'plx-det-pravo');
      const nv = it.nova ? null : stitekNova(it);
      if (nv) pravo.appendChild(nv);
      if (!it.nova && it.druh !== 'napojeni' || (!it.nova && !(it.srv && d.soucastAppky && d.soucastAppky(it.srv)))) {
        pravo.appendChild(prepinac(!it.vypnuto, it.vypnuto ? 'Zapnout' : 'Vypnout', (zap) => prepniPolozku(it, zap)));
      }
      if (!it.nova) {
        const pridano = el('span', 'plx-pridano');
        pridano.innerHTML = svg('i-check') + '<span>Přidáno</span>';
        pravo.appendChild(pridano);
        const dots = el('button', 'plx-ikona-btn');
        dots.type = 'button'; dots.setAttribute('aria-label', 'Další možnosti'); dots.innerHTML = svg('i-more');
        const kot = el('span', 'plx-kotva'); kot.appendChild(dots);
        const pol = menuPolozky(it).filter((p) => p === '-' || p.text !== 'Podrobnosti');
        pol.push(...[]);
        dots.onclick = () => nabidka(dots, [
          ...(it.druh === 'napojeni' && zdrojTarget(it) ? [{ico: 'i-copy', text: 'Kopírovat adresu', run: () => io.copy ? io.copy(zdrojTarget(it)) : navigator.clipboard.writeText(zdrojTarget(it))}] : []),
          ...pol.map((p) => (p !== '-' && p.text === 'Odebrat' ? {...p, run: () => odeberNapojeni(it, () => jdi({typ: 'seznam'}))} :
            p !== '-' && p.text === 'Odinstalovat' ? {...p, run: () => odinstalujPlugin(it, () => jdi({typ: 'seznam'}))} : p)),
        ], 'vpravo');
        pravo.appendChild(kot);
      }
      hl.appendChild(pravo);
      w.appendChild(hl);
      return w;
    }

    function zalozky(w, it, tab) {
      const seznam = [['prehled', 'Přehled'], ['opravneni', 'Oprávnění']];
      if (it.druh !== 'appka') seznam.push(['napojeni', 'Napojení']);
      const t = el('div', 'plx-tabs');
      t.setAttribute('role', 'tablist');
      for (const [id, tx] of seznam) {
        const b = el('button', 'plx-tab' + (tab === id ? ' on' : ''), tx);
        b.type = 'button';
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', tab === id ? 'true' : 'false');
        b.onclick = () => jdi({...pohled, tab: id});
        t.appendChild(b);
      }
      w.appendChild(t);
    }

    function serveryPolozky(it) {
      if (it.druh === 'napojeni') return it.jmena;
      if (it.druh === 'plugin') {
        const jmeno = it.plugin.id.split('@')[0];
        return (((D.mcp && D.mcp.servers) || []).map((s) => s.name)).filter((n) => n.startsWith('plugin:' + jmeno + ':'));
      }
      return [];
    }

    async function detailPrehled(w, it) {
      const sloupce = el('div', 'plx-dvasloupce');
      const lev = el('div', 'plx-lev');
      const prav = el('div', 'plx-prav');
      sloupce.append(lev, prav);
      w.appendChild(sloupce);
      if (it.druh === 'napojeni') {
        lev.appendChild(el('h3', 'plx-h', 'Napojení'));
        const radky = it.svc && it.svc.accounts && it.svc.accounts.length ? it.svc.accounts.map((a) => ({
          nazev: it.svc.id === 'vlastni' || it.svc.accounts.length > 1 ? a.label === 'hlavní' ? it.nazev : a.label : it.nazev,
          jmeno: a.name, stav: a.state === 'fail' ? 'err' : a.state, text: a.status, detail: a.detail,
        })) : it.srv ? [{nazev: it.nazev, jmeno: it.srv.name, stav: ({ok: 'ok', auth: 'auth', fail: 'err'})[it.srv.state] || 'unknown',
                         text: it.srv.status}] : [];
        if (!radky.length) lev.appendChild(el('div', 'plx-prazdno', 'Zatím není nic připojeno. Přihlas se v záložce Napojení.'));
        for (const r of radky) lev.appendChild(radekNapojeni(it, r));
        const a0 = radky[0];
        const target = bezDoplnku((it.srv && it.srv.target) || (D.mcp && ((D.mcp.servers || []).find((s) => a0 && s.name === a0.jmeno) || {}).target) || '');
        const stdio = target && !/^https?:/i.test(target);
        const h = host(target);
        prav.appendChild(fakt('Vývojář', chipFakt(it.vyvojar || 'Vlastní', it.vyvojar === 'Vlastní'
          ? 'Napojení, které sis přidal(a) sám. Aladin ho neověřila.' : it.vyvojar === 'Aladin' ? 'Služba z katalogu Aladina.' : '')));
        prav.appendChild(fakt('Bezpečnost a přístup', h ? 'Může posílat data na ' + h
          : stdio ? 'Běží jako program na tomhle počítači' : it.svc ? 'Mluví jen s přihlášenou službou' : '—'));
        const aut = a0 ? ({ok: 'Přihlášeno', auth: 'Vyžaduje přihlášení', err: 'Nepřipojeno'})[a0.stav] || 'Zjišťuji…' : 'Nepřihlášeno';
        prav.appendChild(fakt('Autorizace', aut));
      } else if (it.druh === 'plugin') {
        lev.appendChild(el('h3', 'plx-h', 'Obsahuje'));
        const box = el('div', 'plx-obsah', 'Načítám obsah…');
        lev.appendChild(box);
        api('pluginy?jen=obsah&id=' + encodeURIComponent(it.plugin.id)).then((o) => {
          box.textContent = '';
          box.className = '';
          const skup = [['Postupy (skilly)', o.skilly, 'i-bolt', (x) => '/' + x.name], ['Příkazy', o.prikazy, 'i-terminal', (x) => '/' + x.name],
                        ['Pomocníci (agenti)', o.agenti, 'i-agent', (x) => x.name], ['Napojení (MCP)', o.mcp, 'i-hub', (x) => x.name]];
          let kusu = 0;
          for (const [nazev, pole, ico, jm] of skup) {
            if (!pole || !pole.length) continue;
            kusu++;
            box.appendChild(el('h4', 'plx-h2', nazev + ' · ' + pole.length));
            const seznam = el('div', 'plx-obsah-seznam');
            for (const x of pole) {
              const r = el('div', 'plx-obsah-radek');
              r.innerHTML = svg(ico) + '<div><b></b><small></small></div>';
              r.querySelector('b').textContent = jm(x);
              r.querySelector('small').textContent = x.popis || x.cil || '';
              seznam.appendChild(r);
            }
            box.appendChild(seznam);
          }
          if (!kusu) box.appendChild(el('div', 'plx-prazdno', o.slozka ? 'Plugin nemá žádné skilly, příkazy ani agenty.' : 'Složka pluginu se nenašla.'));
        }, () => { box.textContent = 'Obsah se nenačetl.'; });
        const p = it.plugin;
        prav.appendChild(fakt('Vývojář', chipFakt(it.vyvojar || 'Neznámý', false)));
        prav.appendChild(fakt('Rozsah', p.scope === 'project' ? 'Jen projekt ' + (p.projectPath || '').split(/[\\/]/).pop() : 'Všechny projekty'));
        prav.appendChild(fakt('Verze', p.version ? p.version.slice(0, 20) : '—'));
        const nv = novaVerze(it);
        if (nv) prav.appendChild(fakt('Nová verze', nv.nova + ' — aktualizuj tlačítkem nahoře'));
        prav.appendChild(fakt('Stav', p.enabled ? 'Zapnutý' : 'Vypnutý'));
      } else {
        const a = it.appka;
        lev.appendChild(el('h3', 'plx-h', 'O pluginu'));
        lev.appendChild(el('p', 'plx-popis', a.description || a.error || 'Plugin rozšiřuje samotného Aladina.'));
        prav.appendChild(fakt('Vývojář', chipFakt(a.author || 'Komunita', false)));
        prav.appendChild(fakt('Bezpečnost a přístup', 'Běží v okně appky se stejnými právy jako Aladin'));
        prav.appendChild(fakt('Stav', a.enabled ? 'Zapnutý' : 'Vypnutý'));
        if (a.version) prav.appendChild(fakt('Verze', a.version));
      }
    }

    const chipFakt = (text, varovat) => {
      const s = el('span', 'plx-stitek' + (varovat ? ' vlastni' : ''), text);
      return s;
    };

    function radekNapojeni(it, r) {
      const box = el('div', 'plx-napojeni');
      const h = el('div', 'plx-napojeni-h');
      h.appendChild(el('b', '', r.nazev));
      h.appendChild(el('span', 'spacer'));
      h.appendChild(chip(r.stav, r.stav === 'unknown' ? null : (r.stav === 'ok' ? 'Připojeno' : undefined)));
      const dots = el('button', 'plx-ikona-btn');
      dots.type = 'button'; dots.setAttribute('aria-label', 'Další možnosti'); dots.innerHTML = svg('i-more');
      const kot = el('span', 'plx-kotva'); kot.appendChild(dots);
      dots.onclick = () => nabidka(dots, [
        {ico: 'i-refresh', text: 'Zkontrolovat znovu', run: () => nacti(true)},
        {ico: 'i-lock', text: 'Přihlášení a účty', run: () => jdi({...pohled, tab: 'napojeni'})},
      ], 'vpravo');
      h.appendChild(kot);
      box.appendChild(h);
      const rozbal = el('button', 'plx-podrobnosti');
      rozbal.type = 'button';
      rozbal.setAttribute('aria-expanded', 'false');
      rozbal.innerHTML = '<span>Zobrazit podrobnosti</span>' + svg('i-chevron');
      const telo = el('div', 'plx-podr-telo');
      telo.hidden = true;
      rozbal.onclick = async () => {
        telo.hidden = !telo.hidden;
        rozbal.setAttribute('aria-expanded', telo.hidden ? 'false' : 'true');
        rozbal.querySelector('span').textContent = telo.hidden ? 'Zobrazit podrobnosti' : 'Skrýt podrobnosti';
        if (!telo.hidden && !telo.dataset.hotovo) {
          telo.dataset.hotovo = '1';
          await podrobnosti(telo, it, r);
        }
      };
      box.append(rozbal, telo);
      return box;
    }

    async function podrobnosti(telo, it, r) {
      const srv = ((D.mcp && D.mcp.servers) || []).find((s) => s.name === r.jmeno) || it.srv || {};
      const radek = (k, v) => {
        const x = el('div', 'plx-podr-radek');
        x.appendChild(el('small', '', k));
        const h = el('div', '');
        if (v instanceof Node) h.appendChild(v); else h.textContent = v;
        x.appendChild(h);
        telo.appendChild(x);
        return h;
      };
      const target = bezDoplnku(srv.target || '');
      if (target) {
        const h = radek('Adresa napojení', target);
        const cp = el('button', 'plx-ikona-btn'); cp.type = 'button'; cp.setAttribute('aria-label', 'Kopírovat'); cp.innerHTML = svg('i-copy');
        cp.onclick = () => { io.copy ? io.copy(target) : navigator.clipboard.writeText(target); toast('Zkopírováno.'); };
        h.appendChild(cp);
      }
      if (srv.where) radek('Kde platí', srv.where);
      const cte = radek('Nástroje jen pro čtení', 'Zjišťuji…');
      const ost = radek('Další nástroje', 'Zjišťuji…');
      try {
        const t = await api('mcp', {action: 'tools', name: r.jmeno});
        const a = t.nastroje.filter((x) => x.cteni).map((x) => x.name);
        const b = t.nastroje.filter((x) => !x.cteni).map((x) => x.name);
        cte.textContent = a.length ? a.join(', ') : t.nastroje.length ? 'žádné' : (t.poznamka || '—');
        ost.textContent = b.length ? b.join(', ') : t.nastroje.length ? 'žádné' : '';
        if (!t.nastroje.length) ost.parentNode.hidden = true;
      } catch (_) { cte.textContent = '—'; ost.parentNode.hidden = true; }
    }

    async function detailOpravneni(w, it) {
      const jmena = serveryPolozky(it);
      const popis = el('p', 'plx-popis', 'Vyber, kdy smí Claude tyhle nástroje použít. „Ptát se“ je výchozí chování Aladina — před použitím se zeptá. ' +
        '„Vždy povolit“ a „Zakázat“ se zapíšou do ~/.claude/settings.json (permissions) a platí pro nové chaty.');
      w.appendChild(popis);
      if (!jmena.length) {
        w.appendChild(el('div', 'plx-prazdno', it.druh === 'napojeni'
          ? 'Tohle napojení ještě není zapsané — přidej ho a přihlas se.'
          : 'Plugin nemá vlastní napojení s nástroji. Jeho postupy a příkazy se řídí obecnými pravidly Aladina.'));
        return;
      }
      let aktivni = jmena[0];
      const hlava = el('div', 'plx-opr-hlava');
      const telo = el('div', 'plx-opr');
      w.append(hlava, telo);
      const select = (hodnota, fn, popisek) => {
        const s = el('select', 'plx-select');
        s.setAttribute('aria-label', popisek);
        for (const [v, t] of Object.entries(POPIS_REZIMU)) s.appendChild(Object.assign(el('option', '', t), {value: v}));
        s.value = hodnota;
        s.dataset.r = hodnota;
        s.onchange = async () => {
          s.disabled = true;
          try { await fn(s.value); s.dataset.r = s.value; } catch (err) { toast(err.message || 'Nepovedlo se.'); s.value = s.dataset.r; }
          s.disabled = false;
        };
        return s;
      };
      const nastavRezim = async (srv, nastroj, rezim) => {
        const r = await api('mcp', {action: 'perm-set', name: srv, tool: nastroj, mode: rezim});
        if (r.ok === false) throw new Error(r.detail || 'Nepovedlo se.');
        D.perm = await api('mcp', {action: 'perm-all'});
        return r;
      };
      const kresliOpr = async () => {
        hlava.textContent = '';
        telo.textContent = '';
        if (jmena.length > 1) {
          const sg = el('div', 'plx-seg');
          for (const j of jmena) {
            const b = el('button', 'plx-seg-b' + (j === aktivni ? ' on' : ''), j.replace(/^plugin:[^:]+:/, ''));
            b.type = 'button';
            b.onclick = () => { aktivni = j; kresliOpr(); };
            sg.appendChild(b);
          }
          hlava.appendChild(sg);
        }
        telo.appendChild(el('div', 'plx-prazdno', 'Zjišťuji nástroje…'));
        let t;
        try { t = await api('mcp', {action: 'tools', name: aktivni}); } catch (err) { telo.textContent = ''; telo.appendChild(el('div', 'plx-chyba', err.message)); return; }
        if (!telo.isConnected) return;
        telo.textContent = '';
        const pov = t.povoleni || {server: 'ask', nastroje: {}};
        const celek = el('div', 'plx-opr-celek');
        celek.appendChild(el('b', '', 'Celé napojení'));
        celek.appendChild(select(pov.server, (v) => nastavRezim(aktivni, '', v), 'Oprávnění celého napojení'));
        telo.appendChild(celek);
        if (!t.nastroje.length) { telo.appendChild(el('div', 'plx-prazdno', t.poznamka || 'Nástroje se nenašly.')); return; }
        const skupiny = [['Nástroje jen pro čtení', t.nastroje.filter((x) => x.cteni)], ['Další nástroje', t.nastroje.filter((x) => !x.cteni)]];
        for (const [nazev, pole] of skupiny) {
          if (!pole.length) continue;
          const sk = el('div', 'plx-opr-skupina');
          sk.appendChild(el('h4', 'plx-h2', nazev + ' · ' + pole.length));
          const seznam = el('div', 'plx-opr-seznam');
          for (const x of pole) {
            const r = el('div', 'plx-opr-radek');
            const tx = el('div', 'plx-opr-text');
            tx.appendChild(el('b', '', x.title || x.name));
            if (x.title) tx.appendChild(el('code', '', x.name));
            tx.appendChild(el('small', '', x.popis));
            r.appendChild(tx);
            r.appendChild(select(pov.nastroje[x.name] || 'ask', (v) => nastavRezim(aktivni, x.name, v), 'Oprávnění nástroje ' + x.name));
            seznam.appendChild(r);
          }
          sk.appendChild(seznam);
          telo.appendChild(sk);
        }
      };
      kresliOpr();
    }

    function detailNapojeni(w, it) {
      if (it.druh === 'napojeni' && it.svc) {
        w.appendChild(el('p', 'plx-popis', 'Účty, přihlášení a odhlášení. Co se tu změní, platí pro nově otevřené chaty.'));
        const h = d.sluzby(() => { /* stav drží plocha */ }, (v) => v.id === it.svc.id);
        h.classList.add('plx-karta-sluzby');
        w.appendChild(h);
        return;
      }
      if (it.druh === 'napojeni') {
        const s = it.srv || {};
        const stav = ({ok: 'Přihlášeno a připojeno', auth: 'Vyžaduje přihlášení', fail: 'Nepřipojeno'})[s.state] || s.status || 'Neznámý stav';
        w.appendChild(fakt('Stav', stav));
        if (s.state === 'auth') {
          w.appendChild(el('p', 'plx-popis', 'Přihlásit se k tomuhle napojení jde v chatu: napiš /mcp, vyber ho a zvol přihlášení. ' +
            'Napojení přidaná tlačítkem Přidat → vlastní napojení se přihlašují rovnou v jejich kartě.'));
        }
        const b = el('div', 'plx-okno-tlacitka plx-vlevo');
        const znovu = el('button', 'btn ghost', 'Zkontrolovat znovu'); znovu.type = 'button';
        znovu.onclick = () => nacti(true).then(() => kresli());
        b.appendChild(znovu);
        const odeb = s.odebrat || {lze: !!s.removable};
        if (!(d.soucastAppky && d.soucastAppky(s))) {
          const o = el('button', 'btn ghost danger', odeb.lze ? 'Odebrat' : 'Jak odebrat?'); o.type = 'button';
          o.onclick = () => odeberNapojeni(it, () => jdi({typ: 'seznam'}));
          b.appendChild(o);
        }
        w.appendChild(b);
        return;
      }
      // plugin: napojení z pluginu
      const jm = serveryPolozky(it);
      if (!jm.length) w.appendChild(el('div', 'plx-prazdno', 'Plugin nepřináší žádné napojení.'));
      for (const j of jm) {
        const s = ((D.mcp && D.mcp.servers) || []).find((x) => x.name === j) || {};
        w.appendChild(radekNapojeni(it, {nazev: j.replace(/^plugin:[^:]+:/, ''), jmeno: j,
          stav: ({ok: 'ok', auth: 'auth', fail: 'err'})[s.state] || 'unknown'}));
      }
    }

    function kresliDetail(telo) {
      const it = najdi(pohled.klic);
      if (!it) {
        telo.appendChild(el('div', 'plx-prazdno', D.nacita ? 'Načítám…' : 'Tahle položka už tu není.'));
        const z = el('button', 'btn ghost', '← Pluginy'); z.type = 'button'; z.onclick = () => jdi({typ: 'seznam'});
        telo.appendChild(z);
        return;
      }
      const w = zaklopDetail(it);
      const tab = pohled.tab || 'prehled';
      if (it.nova && tab !== 'napojeni') { pohled.tab = 'napojeni'; return kresliDetail(telo); }
      zalozky(w, it, it.druh === 'appka' && tab === 'napojeni' ? 'prehled' : tab);
      const obsah = el('div', 'plx-tabtelo');
      w.appendChild(obsah);
      telo.appendChild(w);
      if (tab === 'opravneni') detailOpravneni(obsah, it);
      else if (tab === 'napojeni' && it.druh !== 'appka') detailNapojeni(obsah, it);
      else detailPrehled(obsah, it);
    }

    /* Pohledy s vloženým starým obsahem: postupy, Komunita, trhy, celý katalog. */
    function podpohled(telo, nazev, obsah) {
      const w = el('div', 'plx-detail');
      const zpet = el('button', 'plx-zpet');
      zpet.type = 'button';
      zpet.innerHTML = svg('i-back') + '<span>Pluginy</span>';
      zpet.onclick = () => jdi({typ: 'seznam'});
      w.append(zpet, el('h2', 'plx-podnadpis', nazev), obsah);
      telo.appendChild(w);
    }

    function pohledCelyKatalog() { jdi({typ: 'katalog'}); }

    function kresliKatalog(telo) {
      const w = el('div');
      w.appendChild(el('h3', 'plx-h', 'Pluginy pro Clauda'));
      w.appendChild(P.claudeCode('objevit'));
      w.appendChild(el('h3', 'plx-h plx-odsazeni', 'Napojení'));
      w.appendChild(P.katalogNapojeni(() => { nacti(true).then(() => jdi({typ: 'seznam'})); }));
      w.appendChild(el('h3', 'plx-h plx-odsazeni', 'Katalogy (marketplace)'));
      const k = P.claudeCode('moje');
      w.appendChild(k);
      podpohled(telo, 'Katalogy', w);
    }

    function kresli(zachovatHledani) {
      if (zrusene) return;
      const pole = document.activeElement && root.contains(document.activeElement) && document.activeElement.type === 'search';
      const pozice = pole ? document.activeElement.selectionStart : 0;
      root.textContent = '';
      let inp = null;
      if (pohled.typ === 'seznam') {
        const hlava = el('div', 'plx-hlava');
        inp = kresliHlavu(hlava);
        root.appendChild(hlava);
        const telo = el('div', 'plx-telo');
        kresliSeznam(telo);
        root.appendChild(telo);
        if (zachovatHledani && pole && inp) { inp.focus(); try { inp.setSelectionRange(pozice, pozice); } catch (_) { /* nic */ } }
      } else if (pohled.typ === 'detail') {
        kresliDetail(root);
      } else if (pohled.typ === 'katalog') {
        kresliKatalog(root);
      } else if (pohled.typ === 'postupy') {
        const w = el('div');
        w.appendChild(P.skilly());
        w.appendChild(el('h3', 'plx-h plx-odsazeni', 'Postupy, které Aladin přibaluje'));
        w.appendChild(P.palubaSkilly());
        podpohled(root, 'Pracovní postupy', w);
      } else if (pohled.typ === 'komunita') {
        podpohled(root, 'Používají kolegové', d.komunita ? d.komunita({prejdi: (kam, sluzba) => {
          if (kam === 'pluginy') return jdi({typ: 'katalog'});
          jdi(sluzba ? {typ: 'detail', klic: 'svc:' + sluzba, tab: 'napojeni'} : {typ: 'seznam'});
        }}) : el('div', 'set-note', 'Komunita tu teď není.'));
      } else if (pohled.typ === 'trh') {
        const w = el('div');
        const nm = Object.entries(D.akt.aladin.motivy);
        if (nm.length) {
          const b = el('div', 'plx-banner');
          b.appendChild(el('span', '', 'Novější verze motivů: ' + nm.map(([id, v]) => id + ' ' + v.nova).join(', ')));
          const ba = el('button', 'btn primary', 'Aktualizovat'); ba.type = 'button';
          ba.onclick = async () => {
            ba.disabled = true;
            for (const [id] of nm) { try { await api('pluginy', {akce: 'aladin-aktualizuj', druh: 'motivy', id}); } catch (err) { toast(err.message || 'Nepovedlo se.'); } }
            await nacti(true); jdi({typ: 'trh'});
          };
          b.appendChild(ba);
          w.appendChild(b);
        }
        w.appendChild(d.stare ? d.stare('paluba') : el('div'));
        podpohled(root, 'Aladin Market', w);
      }
    }

    function jdi(p) {
      pohled = p;
      kresli();
      root.scrollIntoView({block: 'start'});
      const c = root.closest('.set-body, .set-main, .set-content') || root.parentNode;
      if (c && c.scrollTo) { try { c.scrollTo(0, 0); } catch (_) { /* nic */ } }
    }

    // Plocha zmizela z okna (Nastavení zavřené) — přestat polleovat a překreslovat.
    new MutationObserver(() => { if (!root.isConnected && root.dataset.bylVlozen) zrusene = true; })
      .observe(document.body, {childList: true, subtree: true});
    const vloz = new MutationObserver(() => { if (root.isConnected) { root.dataset.bylVlozen = '1'; vloz.disconnect(); } });
    vloz.observe(document.body, {childList: true, subtree: true});

    kresli();
    nacti(false);
    root.plxJdi = jdi;
    return root;
  }

  global.HubPluginyPlocha = {panel};
})(window);
