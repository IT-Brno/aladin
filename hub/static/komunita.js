/* Komunita — „Tohle používají tvoji kolegové“ (hub/komunita.py ↔ gateway/komunita.py).
 *
 * Nastavení → Napojení a pluginy → Komunita. Dvě záložky:
 *   Kolegové — pluginy, skilly, napojení a agenti, které používají nebo
 *              výslovně sdílí lidé z mé firmy na serveru; „Přidat i mně“.
 *   Moje     — co mám já; u každého „Sdílet s kolegy“ (nebo proč nejde).
 *
 * Ven jde vždycky jen instalační recept (id z katalogu, id pluginu, adresa
 * bez přihlášení, agent bez paměti) — skládá ho a hlídá server, stránka
 * posílá jen klíč položky. Každý kolega se přihlásí sám.
 */
'use strict';

(function (global) {
  let io = null;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  const DRUHY = [['', 'Vše'], ['plugin', 'Pluginy'], ['skill', 'Skilly'], ['napojeni', 'Napojení'],
                 ['agent', 'Agenti'], ['appka', 'Pluginy Aladina']];
  const IKONY = {plugin: 'i-plus', skill: 'i-book', napojeni: 'i-hub', agent: 'i-user', appka: 'i-paluba'};

  /* „používá 1 kolega / 3 kolegové / 5 kolegů“ */
  function kolegu(n) {
    if (n === 1) return 'používá 1 kolega';
    if (n >= 2 && n <= 4) return 'používají ' + n + ' kolegové';
    return 'používá ' + n + ' kolegů';
  }

  /* Služby z Napojení mají vlastní ikonky (hub/static/sluzby/, jako v settings.js). */
  const SLUZBY_IKONY = {freelo: 'freelo', canva: 'canva', ecomail: 'ecomail', clockify: 'clockify', google: 'google',
                        facebook: 'facebook-instagram', reklamy: 'meta', github: 'github'};

  function ikona(p) {
    const r = p.recept || {};
    if (r.typ === 'sluzba' && SLUZBY_IKONY[r.id]) {
      const box = el('span', 'plg-ikona s-logem');
      const img = el('img', 'plg-logo');
      img.alt = '';
      img.src = '/sluzby/' + SLUZBY_IKONY[r.id] + '.png';
      box.appendChild(img);
      return box;
    }
    const ico =document.getElementById(IKONY[p.druh] || '') ? IKONY[p.druh] : 'i-hub';
    const logo = p.recept && p.recept.typ === 'url' && global.HubPluginy ? HubPluginy.logoZUrl(p.recept.url) : '';
    return global.HubPluginy ? HubPluginy.ikonka(p.nazev, ico, logo) : el('span', 'plg-ikona');
  }

  function radek(p, meta) {
    const r = el('div', 'plg-radek kom-radek');
    r.dataset.klic = p.klic || '';
    r.appendChild(ikona(p));
    const info = el('div', 'plg-info');
    const hlava = el('div', 'kom-hlava');
    hlava.appendChild(el('b', '', p.nazev));
    hlava.appendChild(el('span', 'kom-druh', p.druh_nazev || p.druh));
    info.appendChild(hlava);
    if (meta) info.appendChild(el('span', 'plg-meta', meta));
    if (p.popis) { const d = el('div', 'plg-popis', p.popis); d.title = p.popis; info.appendChild(d); }
    r.appendChild(info);
    const btns = el('div', 'plg-btns');
    r.appendChild(btns);
    const slot = el('div', 'kom-slot');
    return {r, btns, info, slot};
  }

  function tlacitko(text, fn, cls) {
    const b = el('button', 'btn ' + (cls || 'ghost'), text);
    b.type = 'button';
    b.onclick = async () => {
      b.disabled = true;
      try { await fn(b); } finally { if (b.isConnected) b.disabled = false; }
    };
    return b;
  }

  /* Přihlášení k vlastnímu napojení po „Přidat i mně“ (connect.py — stejně
     jako v kartě služby v Napojení, jen kratší). */
  function prihlaseni(slot, out, hotovo) {
    const login = out.login || {};
    slot.textContent = '';
    const p = el('div', 'svc-login');
    p.appendChild(el('div', 'svc-step', '1. Otevři přihlášení a potvrď přístup svým účtem.'));
    const otevrit = el('button', 'btn primary', 'Otevřít přihlášení');
    otevrit.type = 'button';
    otevrit.onclick = () => (io.open ? io.open(login.url) : window.open(login.url, '_blank', 'noopener'));
    p.appendChild(otevrit);
    p.appendChild(el('div', 'svc-step', out.na_serveru
      ? '2. Stránka, kam tě to pak pošle, se nenačte — to je v pořádku. Zkopíruj celou adresu z adresního řádku a vlož ji sem:'
      : '2. Hotovo se ukáže samo. Kdyby ne, vlož sem adresu stránky, kam tě to poslalo:'));
    const row = el('div', 'svc-paste');
    const input = el('input');
    input.type = 'text';
    input.placeholder = 'http://localhost…';
    input.autocomplete = 'off';
    const dokoncit = el('button', 'btn primary', 'Dokončit');
    dokoncit.type = 'button';
    row.append(input, dokoncit);
    p.appendChild(row);
    const stav = el('div', 'set-note svc-status');
    p.appendChild(stav);
    slot.appendChild(p);
    let konec = false;
    const hotovoOk = (res) => {
      konec = true;
      io.toast((res.message || 'Napojeno.') + ' Funguje v nově otevřených chatech.');
      slot.textContent = '';
      hotovo();
    };
    dokoncit.onclick = async () => {
      if (!input.value.trim()) { input.focus(); return; }
      dokoncit.disabled = true;
      try {
        const res = await io.api('connect', {action: 'finish', id: login.id, url: input.value.trim()});
        if (res.done && res.ok) return hotovoOk(res);
        stav.className = 'set-warn svc-status';
        stav.textContent = res.message || 'Přihlášení se nepovedlo.';
        if (res.done) konec = true; else dokoncit.disabled = false;
      } catch (err) {
        stav.className = 'set-warn svc-status';
        stav.textContent = err.message;
        dokoncit.disabled = false;
      }
    };
    (async () => {
      for (let i = 0; i < 450 && !konec && slot.isConnected; i++) {
        await new Promise((res) => setTimeout(res, 2000));
        if (konec || !slot.isConnected) return;
        try {
          const res = await io.api('connect', {action: 'status', id: login.id});
          if (res.done && res.ok) return hotovoOk(res);
          if (res.done) { konec = true; stav.className = 'set-warn svc-status'; stav.textContent = res.message || ''; }
        } catch (_) { /* zkusí se znovu */ }
      }
    })();
  }

  /* panel({api, toast, open, prejdi}) — prejdi(kam, sluzba) otevře jinou část Nastavení. */
  function panel(opts, druh) {
    io = opts;
    const box = el('div', 'kom');
    const uvod = el('div', 'set-note',
      'Co používají a sdílí lidé z tvé firmy — přidáš si to jedním klikem. Posílá se jen návod k instalaci ' +
      '(id z katalogu, adresa serveru bez přihlášení, agent bez paměti), nikdy hesla, klíče, přihlášení ani cesty. ' +
      'Každý se přihlásí svým účtem.');
    const tabs = el('div', 'plg-tabs kom-tabs');
    const stav = el('div', 'set-note', 'Načítám, co používají kolegové…');
    const telo = el('div', 'kom-telo');
    box.append(uvod, tabs, stav, telo);
    let data = null;
    let kde = 'kolegove';
    try { if (localStorage.getItem('hub-kom-kde') === 'moje') kde = 'moje'; } catch (_) { /* nic */ }
    let hledat = '';

    for (const [id, text] of [['kolegove', 'Kolegové'], ['moje', 'Moje — sdílet s kolegy']]) {
      const b = el('button', 'plg-tab', text);
      b.type = 'button';
      b.dataset.k = id;
      b.onclick = () => {
        kde = id;
        try { localStorage.setItem('hub-kom-kde', id); } catch (_) { /* nic */ }
        kresli();
      };
      tabs.appendChild(b);
    }
    for (const b of tabs.children) b.classList.toggle('on', b.dataset.k === kde);

    async function nacti() {
      try {
        data = await io.api('komunita');
        stav.hidden = true;
      } catch (err) {
        stav.hidden = false;
        stav.className = 'set-warn';
        stav.textContent = 'Komunita se nenačetla: ' + err.message;
        return;
      }
      kresli();
    }

    const sedi = (p) => (!druh || p.druh === druh) &&
      (!hledat || (p.nazev + ' ' + (p.popis || '')).toLowerCase().includes(hledat));

    function hledani() {
      const i = el('input', 'set-input plg-hledat');
      i.type = 'search';
      i.placeholder = 'Hledat…';
      i.value = hledat;
      i.oninput = () => {
        hledat = i.value.trim().toLowerCase();
        const pos = i.selectionStart;
        kresli();
        const n = box.querySelector('.plg-hledat');
        if (n) { n.focus(); n.setSelectionRange(pos, pos); }
      };
      return i;
    }

    function kresli() {
      for (const b of tabs.children) b.classList.toggle('on', b.dataset.k === kde);
      telo.textContent = '';
      if (!data) return;
      if (!data.dostupne) {
        const w = el('div', 'set-note kom-nedostupne');
        w.appendChild(el('b', '', 'Komunita tu teď není. '));
        w.appendChild(document.createTextNode(data.duvod || ''));
        telo.appendChild(w);
      }
      telo.appendChild(hledani());
      if (kde === 'moje') return kresliMoje();
      kresliKolegy();
    }

    function kresliKolegy() {
      if (!data.dostupne) return;
      const polozky = (data.polozky || []).filter(sedi);
      if (!polozky.length) {
        telo.appendChild(el('div', 'set-note', (data.firmy || []).length
          ? 'Zatím tu nic není — kolegové se objeví, až si Aladina otevřou, nebo až ti něco nasdílí. ' +
            'Začni ty: v záložce Moje dej „Sdílet s kolegy“.'
          : 'Nejsi v žádné firmě na tomhle serveru, takže tu nejsou ani kolegové. Do firmy tě přidá její generál.'));
      }
      for (const p of polozky) {
        const meta = [];
        if (p.sdileli && p.sdileli.length) meta.push('sdílí ' + p.sdileli.join(', '));
        if (p.pouziva) meta.push(kolegu(p.pouziva));
        const {r, btns, info, slot} = radek(p, meta.join(' · '));
        if (p.poznamka) info.appendChild(el('div', 'plg-popis kom-poznamka', '„' + p.poznamka + '“'));
        if (p.mam) {
          btns.appendChild(el('span', 'set-ok kom-mam', '✓ Máš taky'));
        } else {
          btns.appendChild(tlacitko('Přidat i mně', () => pridat(p, slot), 'primary'));
        }
        const wrap = el('div', 'kom-wrap');
        wrap.append(r, slot);
        telo.appendChild(wrap);
      }
    }

    // Plugins and connectors can run code or send data out — ask first, inline.
    function potvrdit(p, slot) {
      const druh = p.recept && p.recept.druh;
      if (druh !== 'plugin' && druh !== 'napojeni' && druh !== 'appka') return pridat(p, slot, true);
      slot.textContent = '';
      const n = el('div', 'set-note kom-info');
      n.appendChild(document.createTextNode(druh === 'napojeni'
        ? 'Napojení může posílat data mimo počítač. Přidej ho, jen když víš, odkud je.'
        : 'Plugin může spouštět vlastní kód (hooky, příkazy, MCP). Přidej ho, jen když kolegovi věříš. '));
      const ano = tlacitko('Ano, přidat', () => pridat(p, slot, true), 'primary');
      const ne = tlacitko('Zrušit', () => { slot.textContent = ''; });
      n.append(' ', ano, ' ', ne);
      slot.appendChild(n);
    }

    async function pridat(p, slot, potvrzeno) {
      if (!potvrzeno) return potvrdit(p, slot);
      let out;
      try {
        out = await io.api('komunita', {akce: 'pridat', recept: p.recept});
      } catch (err) {
        io.toast('Nepovedlo se: ' + err.message);
        return;
      }
      if (out.login && out.login.url) {
        io.toast(out.message || 'Přihlas se svým účtem.');
        prihlaseni(slot, out, nacti);
        return;
      }
      if (out.odkaz) {
        slot.textContent = '';
        const n = el('div', 'set-note kom-info');
        n.appendChild(document.createTextNode((out.message || '') + ' '));
        const a = el('a', '', 'Otevřít claude.ai');
        a.href = out.odkaz;
        a.target = '_blank';
        a.rel = 'noopener';
        n.appendChild(a);
        slot.appendChild(n);
        return;
      }
      if (out.message) io.toast(out.message);
      if (out.otevrit && io.prejdi) { io.prejdi(out.otevrit, out.sluzba || ''); return; }
      if (out.ok) nacti();
    }

    function kresliMoje() {
      // Co jde sdílet, nahoře; uvnitř pořadí ze serveru.
      const moje = (data.moje || []).filter(sedi).sort((a, b) => (b.sdilet ? 1 : 0) - (a.sdilet ? 1 : 0));
      if (data.dostupne && data.muzu_sdilet === false) {
        telo.appendChild(el('div', 'set-note', 'Ve firmách jsi jen host — sdílet můžou členové a generál.'));
      }
      if (data.dostupne) {
        const r = el('label', 'set-row kom-ukazovat');
        const cb = el('input');
        cb.type = 'checkbox';
        cb.checked = data.ukazovat !== false;
        cb.onchange = async () => {
          try {
            const out = await io.api('komunita', {akce: 'nastaveni', ukazovat: cb.checked});
            data.ukazovat = out.ukazovat;
            io.toast(cb.checked ? 'Kolegové uvidí, co z katalogů používáš.' : 'Kolegové už neuvidí, co používáš.');
          } catch (err) { io.toast(err.message); cb.checked = !cb.checked; }
        };
        r.append(cb, el('span', null, 'Počítat mě do „používá N kolegů“ — jen položky z katalogů, bez účtů a klíčů'));
        telo.appendChild(r);
      }
      if (!moje.length) telo.appendChild(el('div', 'set-note', 'Nic tu není.'));
      for (const p of moje) {
        const {r, btns, info, slot} = radek(p, p.sdileno ? 'sdílíš s kolegy' : (p.sdilet ? '' : 'nejde sdílet'));
        if (!p.sdilet) {
          info.appendChild(el('div', 'plg-popis kom-proc', p.proc_ne));
        } else if (data.dostupne && data.muzu_sdilet !== false) {
          if (p.sdileno) {
            btns.appendChild(tlacitko('Přestat sdílet', async () => {
              try {
                const out = await io.api('komunita', {akce: 'zrusit', klic: p.klic});
                io.toast(out.message || 'Už nesdílíš.');
                nacti();
              } catch (err) { io.toast('Nepovedlo se: ' + err.message); }
            }));
          } else {
            btns.appendChild(tlacitko('Sdílet s kolegy', () => sdiletForm(p, slot), 'primary'));
          }
        }
        const wrap = el('div', 'kom-wrap');
        wrap.append(r, slot);
        telo.appendChild(wrap);
      }
    }

    function sdiletForm(p, slot) {
      if (slot.firstChild) { slot.textContent = ''; return; }
      const f = el('div', 'svc-form kom-sdilet');
      f.appendChild(el('div', 'set-note', p.druh === 'agent'
        ? 'Kolegové dostanou agenta tak, jak je v exportu: jméno, pokyny, styl a úvodní zprávy. Bez paměti, podkladů, ' +
          'složky a plánů. Plný přístup (bez ptaní) se nepřenáší.'
        : 'Kolegové dostanou jen návod, jak si ' + p.nazev + ' přidat. Přihlásí se každý svým účtem — tvoje přihlášení ani klíče se neposílají.'));
      const pozn = el('input', 'set-input');
      pozn.placeholder = 'Poznámka pro kolegy (nepovinná) — k čemu se to hodí';
      pozn.maxLength = 200;
      const btns = el('div', 'svc-acc');
      const ok = tlacitko('Sdílet s kolegy', async () => {
        try {
          const out = await io.api('komunita', {akce: 'sdilet', klic: p.klic, poznamka: pozn.value.trim()});
          io.toast(out.message || 'Sdíleno.');
          slot.textContent = '';
          nacti();
        } catch (err) { io.toast(err.message); }
      }, 'primary');
      const zrusit = tlacitko('Zrušit', () => { slot.textContent = ''; });
      btns.append(ok, zrusit);
      f.append(pozn, btns);
      slot.appendChild(f);
      pozn.focus();
    }

    nacti();
    return box;
  }

  global.HubKomunita = {panel, DRUHY};
})(window);
