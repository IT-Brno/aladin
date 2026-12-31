/* Teams of agents and the board of decisions, parts of the Agents page (postavy.js,
 * hub/tymy.py). A team has a row of its agents with what they hand over to each other
 * and one shared conversation; on a server the founder can let colleagues in
 * (gateway/tymy.py). „Úkoly“ collect what waits for the person from all agents:
 * they pick solutions and everything goes out at once.
 *
 * postavy.js calls prepinac / zalozky / prehled / stranka, the left panel
 * (agent-vlakno.js) asks for skupiny / cekaNa. */
(function (global) {
  'use strict';

  let IO = null;               // hub.js tymyIO()
  let STAV = {};               // agent id -> {pracuje, ceka, naposled, dalsi}
  let LIDE = {moje: [], semnou: [], lide: []};    // who is in which team (gateway)
  let UKOLY = null;            // last board from the server
  let FILTR = '';              // board: only this agent
  let SLOUPEC = 'ty';          // board on a phone: one column at a time
  const VYBER = new Map();     // point key -> picked decision
  let ROZHOVOR = null;         // the mounted conversation
  let DETAIL = null;           // the opened point: {body, i, poslat}
  let PREHLED = null, DESKA = null;    // mounted nodes that refresh by themselves

  const P = () => global.HubPostavy;
  const D = () => P().data();
  // The plugin which drew teams before is still on: two of them would only get in each other's way.
  const zapnuto = () => !!(IO && IO.zapnuto() && !D().tymy_plugin);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const btn = (text, cls, run) => {
    const b = el('button', cls, text);
    b.type = 'button';
    b.onclick = run;
    return b;
  };
  const ikona = (id) => '<svg class="ico"><use href="#' + id + '"/></svg>';
  const fold = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const chyba = (e) => IO.toast(e && e.message ? e.message : String(e));
  const pocet = (n, a, b, c) => n + ' ' + (n === 1 ? a : n > 1 && n < 5 ? b : c);
  const hod = (ts) => new Date(ts * 1000).toLocaleTimeString('cs-CZ', {hour: 'numeric', minute: '2-digit'});
  function den(ts) {
    const d = new Date(ts * 1000).toDateString();
    return d === new Date().toDateString() ? 'dnes' : d === new Date(Date.now() - 864e5).toDateString() ? 'včera'
      : d === new Date(Date.now() + 864e5).toDateString() ? 'zítra'
        : new Date(ts * 1000).toLocaleDateString('cs-CZ', {day: 'numeric', month: 'numeric'});
  }
  const kdy = (ts) => den(ts) + ' ' + hod(ts);
  const agent = (id) => P().agent(id);
  const tymy = () => D().tymy || [];
  const tym = (id) => tymy().find((t) => t.id === id) || null;
  const clenove = (t) => t.agenti.map(agent).filter(Boolean);
  const lideTymu = (tid) => LIDE.moje.find((x) => x.tym === tid) || null;
  const cekaNa = (id) => (STAV[id] || {}).ceka || 0;
  const cekaCelkem = () => Object.keys(STAV).reduce((n, id) => n + (agent(id) ? cekaNa(id) : 0), 0);
  const odznak = (n) => el('span', 'tm-odznak', n > 99 ? '99+' : String(n));

  async function akce(telo) {
    const r = await IO.api('agenti', telo);
    await P().obnov();
    return r;
  }

  /* ── state of one agent ─────────────────────────────────────────────── */
  function stavAgenta(a) {
    const s = STAV[a.id] || {};
    const own = P().stavAgenta(a);
    if (s.ceka) return {druh: 'ceka', text: 'Čeká na tebe', n: s.ceka};
    if (own.druh === 'ceka') return {druh: 'ceka', text: 'Čeká na tebe', n: 1};
    if (s.pracuje || own.druh === 'pracuje') return {druh: 'pracuje', text: 'Pracuje'};
    if (s.naposled && den(s.naposled) === 'dnes') {
      return s.spadl ? {druh: 'spadl', text: 'Běh spadl ' + hod(s.naposled)} : {druh: 'hotovo', text: 'Hotovo ' + hod(s.naposled)};
    }
    const dalsi = Math.min(...[P().dalsi(a.id), s.dalsi].filter((x) => x > Date.now() / 1000));
    if (Number.isFinite(dalsi)) return {druh: '', text: 'Začne ' + kdy(dalsi)};
    return {druh: '', text: s.naposled ? 'Naposled ' + den(s.naposled) : 'Připravený'};
  }
  /* The same in one line of an agent's card, when its own chats and plans say nothing. */
  function stavKarty(id) {
    const s = STAV[id] || {};
    if (s.ceka) return {druh: 'cekabod', text: 'Čeká na tebe: ' + pocet(s.ceka, 'bod', 'body', 'bodů')};
    if (s.pracuje) return {druh: 'pracuje', text: 'Pracuje na pozadí'};
    if (s.dalsi > Date.now() / 1000) return {druh: 'plan', text: 'Další práce ' + kdy(s.dalsi)};
    if (s.spadl) return {druh: 'spadl', text: 'Běh spadl ' + kdy(s.naposled)};
    return s.naposled ? {druh: 'klid', text: 'Naposled ' + kdy(s.naposled)} : null;
  }
  function figurka(a, t, velka) {
    const z = stavAgenta(a);
    const b = btn('', 'tm-fig ' + z.druh + (velka ? ' velka' : ''), (ev) => menuFigurky(ev.currentTarget, a, t));
    const tvar = el('span', 'tm-tvar');
    tvar.appendChild(P().avatar(a));
    if (z.druh === 'ceka') tvar.appendChild(odznak(z.n));
    if (z.druh === 'hotovo') { const f = el('span', 'tm-fajfka'); f.innerHTML = ikona('i-check'); tvar.appendChild(f); }
    if (z.druh === 'spadl') tvar.appendChild(el('span', 'tm-fajfka spadl', '!'));
    const text = el('span', 'tm-fig-text');
    text.append(el('b', null, a.nazev), el('span', null, z.text));
    b.append(tvar, text);
    b.draggable = true;
    b.ondragstart = (ev) => { ev.dataTransfer.setData('text/aladin-agent', a.id); ev.dataTransfer.effectAllowed = 'move'; document.body.classList.add('tm-tahne'); };
    b.ondragend = () => document.body.classList.remove('tm-tahne');
    return b;
  }
  /* Dropping an agent on a team moves it there; on a colleague, right before them. */
  function prijima(box, tid) {
    const nese = (ev) => [...ev.dataTransfer.types].includes('text/aladin-agent');
    box.ondragover = (ev) => { if (nese(ev)) { ev.preventDefault(); box.classList.add('tm-nad'); } };
    box.ondragleave = (ev) => { if (!box.contains(ev.relatedTarget)) box.classList.remove('tm-nad'); };
    box.ondrop = async (ev) => {
      const id = ev.dataTransfer.getData('text/aladin-agent');
      box.classList.remove('tm-nad');
      if (!id || !agent(id)) return;
      ev.preventDefault();
      const nad = ev.target.closest('[data-agent]');
      try {
        if (tid && nad && nad.dataset.agent !== id) {
          const poradi = tym(tid).agenti.filter((x) => x !== id);
          poradi.splice(poradi.indexOf(nad.dataset.agent), 0, id);
          await akce({akce: 'tym-uloz', tym: {id: tid, agenti: poradi}});
        } else await akce({akce: 'tym-presun', id, tym: tid});
      } catch (e) { chyba(e); }
    };
  }
  function menuFigurky(kde, a, t) {
    const r = kde.getBoundingClientRect();
    IO.showMenu(r.left, r.bottom + 4, [
      {icon: 'i-compose', label: 'Napsat agentovi', run: () => IO.ukaz({co: 'vlakno', id: a.id})},
      {icon: 'i-agent', label: 'Otevřít agenta', run: () => IO.ukaz({co: 'detail', id: a.id})},
      ...presunout(a, t),
    ], {title: a.nazev});
  }
  /* Menu items „move to a team“, also used by the card of an agent. */
  function presunout(a, t) {
    if (!zapnuto()) return [];
    const ted = t || tymy().find((x) => x.agenti.includes(a.id));
    const jinam = (tid) => akce({akce: 'tym-presun', id: a.id, tym: tid}).catch(chyba);
    return [{heading: 'Přesunout do týmu'},
      ...tymy().filter((x) => x !== ted).map((x) => ({label: x.nazev, run: () => jinam(x.id)})),
      ...(ted ? [{label: 'Bez týmu', run: () => jinam('')}] : []),
      {icon: 'i-plus', label: 'Nový tým', run: () => novyTym(a.id)}];
  }

  /* ── teams ──────────────────────────────────────────────────────────── */
  async function novyTym(aid) {
    const nazev = await global.HubDialog.prompt('Agenti v týmu mají společný rozhovor a můžou si předávat práci.', '',
      {title: 'Jak se bude tým jmenovat?', ok: 'Založit'});
    if (!nazev || !nazev.trim()) return;
    try {
      const r = await akce({akce: 'tym-uloz', tym: {nazev, agenti: aid ? [aid] : []}});
      if (!aid) IO.ukaz({co: 'tym', id: r.tym.id});
    } catch (e) { chyba(e); }
  }
  function menuTymu(kde, t) {
    const r = kde.getBoundingClientRect();
    const plany = t.agenti.flatMap((id) => D().ulohy.filter((u) => u.postava === id));
    IO.showMenu(r.left, r.bottom + 4, [
      {icon: 'i-plus', label: 'Přidat agenta', run: () => setTimeout(() => pridatAgenta(kde, t), 0)},
      ...(IO.server() ? [{icon: 'i-users', label: 'Lidé v týmu', run: () => lidi(t)}] : []),
      ...(plany.length ? [{icon: 'i-play', label: 'Spustit práci celého týmu', run: () => spustitTym(t, plany)}] : []),
      {icon: 'i-note', label: 'Přejmenovat', run: async () => {
        const nazev = await global.HubDialog.prompt('', t.nazev, {title: 'Nové jméno týmu', ok: 'Uložit'});
        if (nazev && nazev.trim()) akce({akce: 'tym-uloz', tym: {id: t.id, nazev}}).catch(chyba);
      }},
      {icon: 'i-trash', label: 'Rozpustit tým', color: 'var(--red)', run: async () => {
        if (!await global.HubDialog.confirm('Agenti zůstanou, jen už nebudou spolu v týmu. Společný rozhovor zmizí' +
          (lideTymu(t.id) ? ' i ostatním lidem.' : '.'), {title: 'Rozpustit tým „' + t.nazev + '“?', ok: 'Rozpustit', danger: true})) return;
        try { await akce({akce: 'tym-smaz', tym: t.id}); IO.ukaz({co: 'seznam'}); } catch (e) { chyba(e); }
      }},
    ], {title: t.nazev});
  }
  function pridatAgenta(kde, t) {
    const r = kde.getBoundingClientRect();
    const dalsi = D().agenti.filter((a) => !t.agenti.includes(a.id));
    IO.showMenu(r.left, r.bottom + 4, dalsi.length ? dalsi.map((a) => {
      const odkud = tymy().find((x) => x.agenti.includes(a.id));
      return {label: a.nazev + (odkud ? ' (teď ' + odkud.nazev + ')' : ''), run: () => akce({akce: 'tym-presun', id: a.id, tym: t.id}).catch(chyba)};
    }) : [{heading: 'Všichni agenti už tu jsou'}], {title: 'Přidat agenta'});
  }
  async function spustitTym(t, plany) {
    try {
      for (const u of plany) await IO.api('agenti', {akce: 'plan-spust', id: u.id});
      IO.toast('Tým se pustil do práce, výsledky přijdou do rozhovoru.');
      await P().obnov();
    } catch (e) { chyba(e); }
  }
  async function popisVazby(od, komu) {
    const v = (D().vazby || []).find((x) => x.od === od.id && x.komu === komu.id);
    const co = await global.HubDialog.prompt('Pár slov, třeba „chyby z chatů“. Prázdné popisek smaže.', v ? v.co : '',
      {title: 'Co předává ' + od.nazev + ' dál?', ok: 'Uložit'});
    if (co != null) akce({akce: 'tym-vazba', od: od.id, komu: komu.id, co}).catch(chyba);
  }

  /* ── head of the page ───────────────────────────────────────────────── */
  function prepinac(ted) {
    const s = el('div', 'set-seg tm-prepinac');
    for (const [id, text, pohled] of [['agenti', 'Agenti', {co: 'seznam'}], ['ukoly', 'Úkoly', {co: 'ukoly'}]]) {
      const b = btn(text, 'set-seg-btn' + (ted === id ? ' on' : ''), () => IO.ukaz(pohled));
      if (id === 'ukoly' && cekaCelkem()) b.appendChild(odznak(cekaCelkem()));
      s.appendChild(b);
    }
    return s;
  }
  function zalozky(ted) {
    const s = el('div', 'tm-zalozky');
    s.setAttribute('role', 'tablist');
    const pridej = (nazev, n, on, pohled, titul) => {
      const b = btn(nazev, 'tm-zalozka' + (on ? ' on' : ''), () => IO.ukaz(pohled));
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(on));
      if (titul) b.title = titul;
      if (n) b.appendChild(odznak(n));
      s.appendChild(b);
      if (on) setTimeout(() => { s.scrollLeft = b.offsetLeft - s.clientWidth / 2 + b.offsetWidth / 2; }, 0);
    };
    pridej('Všichni', cekaCelkem(), !ted, {co: 'seznam'});
    for (const t of tymy()) pridej(t.nazev, t.agenti.reduce((n, id) => n + cekaNa(id), 0), ted === t.id, {co: 'tym', id: t.id});
    for (const t of LIDE.semnou) pridej(t.nazev, 0, ted === t.id, {co: 'sdileny', id: t.id}, 'Tým založil(a) ' + t.majitel);
    return s;
  }

  /* ── overview of all teams ──────────────────────────────────────────── */
  function spojka(a, b) {
    const x = stavAgenta(a).druh, y = stavAgenta(b).druh;
    return y === 'pracuje' ? 'tecky' : x === 'hotovo' || x === 'ceka' ? 'hotovo' : '';
  }
  function kartaTymu(t) {
    const lidi_ = clenove(t);
    const k = el('section', 'tm-karta' + (lidi_.length > 3 ? ' siroka' : ''));
    const h = el('div', 'tm-karta-hlava');
    const jmeno = btn(t.nazev, 'tm-jmeno', () => IO.ukaz({co: 'tym', id: t.id}));
    jmeno.title = 'Otevřít tým';
    h.appendChild(jmeno);
    const prac = lidi_.filter((a) => stavAgenta(a).druh === 'pracuje').length;
    if (prac) h.appendChild(el('span', 'tm-pracuje', 'Pracuje: ' + prac));
    const lide = lideTymu(t.id);
    if (lide && lide.clenove.length) h.appendChild(el('span', 'tm-dim', pocet(lide.clenove.length + 1, 'člověk', 'lidi', 'lidí')));
    const vic = btn('⋯', 'pp-more tm-vic', () => menuTymu(vic, t));
    vic.title = 'Možnosti týmu';
    h.appendChild(vic);
    const rada = el('div', 'tm-rada');
    lidi_.forEach((a, i) => {
      if (i) rada.appendChild(el('i', 'tm-spojka ' + spojka(lidi_[i - 1], a)));
      const f = figurka(a, t);
      f.dataset.agent = a.id;
      rada.appendChild(f);
    });
    if (!lidi_.length) rada.appendChild(btn('+ Přidat agenta', 'btn ghost', (ev) => pridatAgenta(ev.currentTarget, t)));
    k.append(h, rada);
    prijima(k, t.id);
    return k;
  }
  function prehled() {
    const box = el('div', 'tm-prehled');
    PREHLED = {box, tid: '', klic: ''};
    kresliPrehled();
    return box;
  }
  function kresliPrehled() {
    const v = PREHLED;
    if (!v || (v.klic && !v.box.isConnected)) return;
    const klic = JSON.stringify([D().tymy, D().vazby, D().agenti.map((a) => [a.id, a.nazev, a.barva, a.tvar, stavAgenta(a)]), LIDE.moje]);
    if (v.klic === klic) return;
    v.klic = klic;
    if (v.tid) return void v.box.replaceChildren(radaTymu(tym(v.tid)));
    const out = tymy().map(kartaTymu);
    const bez = D().agenti.filter((a) => !tymy().some((t) => t.agenti.includes(a.id)));
    if (tymy().length && bez.length) {
      const k = el('section', 'tm-karta tm-bez' + (bez.length > 3 ? ' siroka' : ''));
      const h = el('div', 'tm-karta-hlava');
      h.appendChild(el('span', 'tm-jmeno', 'Bez týmu'));
      const rada = el('div', 'tm-rada volna');
      for (const a of bez) rada.appendChild(figurka(a, null));
      k.append(h, rada);
      prijima(k, '');
      out.push(k);
    }
    const novy = btn('+ Nový tým', 'tm-karta tm-novy', () => novyTym());
    if (!tymy().length) novy.appendChild(el('span', null, 'Dej agenty dohromady: píšeš jim naráz, předávají si práci a na serveru přidáš i kolegy.'));
    out.push(novy);
    v.box.replaceChildren(...out);
  }

  /* ── one team: big row with arrows ──────────────────────────────────── */
  function radaTymu(t) {
    const k = el('section', 'tm-karta tm-velka');
    const lidi_ = clenove(t);
    const rada = el('div', 'tm-rada');
    lidi_.forEach((a, i) => {
      if (i) {
        const od = lidi_[i - 1];
        const v = (D().vazby || []).find((x) => x.od === od.id && x.komu === a.id);
        const s = btn('', 'tm-sipka ' + spojka(od, a), () => popisVazby(od, a));
        s.title = 'Co předává ' + od.nazev + ' dál';
        s.append(el('i'), el('span', null, v ? v.co : ''));
        if (!v) s.classList.add('bez');
        rada.appendChild(s);
      }
      const f = figurka(a, t, true);
      f.dataset.agent = a.id;
      rada.appendChild(f);
    });
    if (!lidi_.length) rada.append(el('span', 'tm-dim', 'V týmu zatím nikdo není.'), btn('+ Přidat agenta', 'btn ghost', (ev) => pridatAgenta(ev.currentTarget, t)));
    k.appendChild(rada);
    prijima(k, t.id);
    return k;
  }
  /* The view of a team; `cizi` = I am a guest in somebody else's team. */
  function strankaTymu(box, id, cizi, pomoc) {
    const t = cizi ? LIDE.semnou.find((x) => x.id === id) : tym(id);
    if (!t) return false;
    box.append(pomoc.hlava('agenti'), zalozky(id));
    const telo = el('div', 'tm-telo' + (cizi ? ' jen' : ''));
    if (!cizi) {
      const vlevo = el('div', 'tm-vlevo');
      const horni = el('div');
      PREHLED = {box: horni, tid: id, klic: ''};
      kresliPrehled();
      const h = el('div', 'tm-nadpis');
      const vic = btn('⋯', 'pp-more tm-vic', () => menuTymu(vic, tym(id)));
      vic.title = 'Možnosti týmu';
      h.append(el('h2', null, t.nazev), vic);
      const karty = el('div', 'pp-grid ps-grid');
      for (const a of clenove(t)) karty.appendChild(pomoc.karta(a));
      vlevo.append(h, horni, karty);
      telo.appendChild(vlevo);
    }
    telo.appendChild(rozhovor(cizi ? {sdileny: id, nazev: t.nazev, majitel: t.majitel} : {tym: id, nazev: t.nazev}));
    box.appendChild(telo);
    return true;
  }

  /* ── conversation ───────────────────────────────────────────────────── */
  function rozhovor(o) {
    const klic = o.sdileny || o.tym;
    if (ROZHOVOR && ROZHOVOR.klic === klic) { zachovej(ROZHOVOR); Object.assign(ROZHOVOR, o); kresliRozhovor(); return ROZHOVOR.box; }
    const box = el('section', 'tm-rozhovor');
    const hlava = el('div', 'tm-r-hlava');
    const list = el('div', 'tm-zpravy');
    list.setAttribute('aria-live', 'polite');
    list.onclick = (ev) => {
      const link = ev.target.closest('a');
      if (!link) return;
      ev.preventDefault();
      const url = link.dataset.href || link.getAttribute('href') || '';
      if (/^(https?:|mailto:)/i.test(url)) IO.openLink(url);
    };
    const pata = el('div', 'tm-r-pata');
    const napoveda = el('div', 'tm-napoveda');
    napoveda.hidden = true;
    const plus = btn('', 'tm-plus', () => priloz());
    plus.innerHTML = ikona('i-plus');
    plus.title = 'Přiložit soubor';
    plus.setAttribute('aria-label', plus.title);
    const ta = el('textarea', 'tm-pole');
    ta.rows = 1;
    ta.setAttribute('aria-label', 'Zpráva týmu');
    const go = btn('Poslat', 'btn primary', () => odesli());
    pata.append(napoveda, plus, ta, go);
    box.append(hlava, list, pata);
    ROZHOVOR = {klic, box, hlava, list, pata, ta, plus, go, napoveda, komu: '', data: null, ceka: [], podpis: '', ...o};
    ta.oninput = () => { roztahni(); napovez(); };
    ta.onblur = () => setTimeout(() => { napoveda.hidden = true; }, 150);
    ta.onkeydown = klavesa;
    kresliRozhovor();
    nactiRozhovor(true);
    if (!document.body.classList.contains('is-touch')) setTimeout(() => ta.focus({preventScroll: true}), 0);
    return box;
  }
  /* The page is drawn again around the conversation: moving its box in the document
     would lose the place in the messages and the cursor in the field. */
  function zachovej(v) {
    const {list, ta} = v;
    const odKonce = list.isConnected ? list.scrollHeight - list.scrollTop : 0;
    const psal = document.activeElement === ta, vyber_ = [ta.selectionStart, ta.selectionEnd];
    setTimeout(() => {
      if (!list.isConnected) return;
      list.scrollTop = list.scrollHeight - odKonce;
      if (psal) { ta.focus({preventScroll: true}); ta.setSelectionRange(...vyber_); }
    }, 0);
  }
  const roztahni = () => { const t = ROZHOVOR.ta; t.style.height = 'auto'; t.style.height = Math.min(180, t.scrollHeight + 2) + 'px'; };
  function osoby(v) {
    const d = v.data || {};
    const ja = v.sdileny ? d.ja : '';
    return (d.lide || []).filter((p) => p.klic !== ja).map((p) => ({...p, clovek: true}));
  }
  const agentiRozhovoru = (v) => (v.data ? v.data.agenti : v.tym && tym(v.tym) ? clenove(tym(v.tym)) : []);

  async function nactiRozhovor(dolu) {
    const v = ROZHOVOR;
    if (!v) return;
    try {
      const d = v.sdileny ? await IO.gw('/gw/tymy/cteni?id=' + encodeURIComponent(v.sdileny)) : await IO.api('agenti', {akce: 'tym-cteni', tym: v.tym});
      if (ROZHOVOR !== v) return;
      v.data = d;
      v.chyba = '';
      const mam = new Set(d.zpravy.map((z) => z.id));
      v.ceka = v.ceka.filter((z) => !mam.has(z.id));
    } catch (e) { v.chyba = e.message; }
    kresliRozhovor(dolu);
  }
  function kolecko(jmeno, mini) {
    const s = el('span', 'tm-clovek' + (mini ? ' mini' : ''), String(jmeno || '?').trim().slice(0, 1).toUpperCase());
    s.style.setProperty('--ps', ['#7c3aed', '#0d9488', '#db2777', '#2563eb', '#ea580c', '#16a34a'][[...String(jmeno)].reduce((n, z) => n + z.codePointAt(0), 0) % 6]);
    return s;
  }
  function kresliHlavu(v) {
    const agenti = agentiRozhovoru(v), lide = osoby(v);
    const rada = el('div', 'tm-cipy-rada'), cipy = el('div', 'tm-cipy');
    rada.appendChild(cipy);
    const cely = btn('Celý tým', 'tm-cip cely' + (v.komu ? '' : ' on'), () => { v.komu = ''; kresliRozhovor(); v.ta.focus(); });
    cipy.appendChild(cely);
    for (const a of agenti) {
      const c = btn('', 'tm-cip' + (v.komu === a.id ? ' on' : ''), () => { v.komu = v.komu === a.id ? '' : a.id; kresliRozhovor(); v.ta.focus(); });
      c.title = 'Napsat jen agentovi ' + a.nazev;
      c.setAttribute('aria-label', c.title);
      c.appendChild(P().avatar(a, 'mini'));
      cipy.appendChild(c);
    }
    for (const p of lide) {
      const c = btn('', 'tm-cip', () => vlozZminku(p.jmeno, true));
      c.title = 'Oslovit: ' + p.jmeno;
      c.setAttribute('aria-label', c.title);
      c.appendChild(kolecko(p.jmeno));
      cipy.appendChild(c);
    }
    if (v.tym) {
      const p = btn('+ Přidat', 'tm-cip pridat', () => {
        const r = p.getBoundingClientRect();
        IO.showMenu(r.left, r.bottom + 4, [
          {icon: 'i-agent', label: 'Agenta', run: () => setTimeout(() => pridatAgenta(p, tym(v.tym)), 0)},
          {icon: 'i-users', label: 'Člověka', run: () => lidi(tym(v.tym))}], {title: 'Přidat do týmu'});
      });
      rada.appendChild(p);
    }
    const komu = agenti.find((a) => a.id === v.komu);
    const pod = el('div', 'tm-r-nazev');
    const kolik = pocet(agenti.length, 'agent', 'agenti', 'agentů') + (lide.length ? ', ' + pocet(lide.length + 1, 'člověk', 'lidi', 'lidí') : '');
    pod.append(el('b', null, komu ? komu.nazev : (lide.length ? 'Skupina ' : 'Tým ') + v.nazev),
      el('span', null, komu ? 'odpoví jen on' : kolik));
    pod.lastChild.title = komu ? '' : 'Odpoví, koho se zpráva týká. Napsáním @jméno oslovíš jen někoho.';
    if (v.sdileny) {
      const odejit = btn('Odejít', 'linkbtn tm-odejit', async () => {
        if (!await global.HubDialog.confirm('Rozhovor už neuvidíš, dokud tě ' + v.majitel + ' znovu nepřidá.', {title: 'Odejít z týmu?', ok: 'Odejít'})) return;
        try { await IO.gw('/gw/tymy', {akce: 'odejit', id: v.sdileny}); await nactiLidi(); IO.ukaz({co: 'seznam'}); } catch (e) { chyba(e); }
      });
      pod.appendChild(odejit);
    }
    v.hlava.replaceChildren(rada, pod);
    v.ta.placeholder = komu ? 'Napiš jen agentovi ' + komu.nazev + '…' : lide.length ? 'Napiš skupině, @ = jen někomu…' : 'Napiš celému týmu…';
    const ctu = !!(v.data && v.sdileny && !v.data.psat);
    for (const x of [v.ta, v.go, v.plus]) x.disabled = ctu;
    v.plus.hidden = !!v.sdileny;
    if (ctu) v.ta.placeholder = 'Tady jen čteš.';
  }
  function telo(text) {
    const d = el('div', 'cteni-say vl-text');
    try { d.innerHTML = global.HubVault.render(text, {resolve: () => '', image: () => '', breaks: true}).html; }
    catch (_) { d.textContent = text; }
    return d;
  }
  /* „přečetli, netýká se jich“ and who still answers, under a message. */
  function stavyZpravy(v, z) {
    const out = [], podle = {};
    for (const [id, s] of Object.entries(z.stavy || {})) (podle[s] = podle[s] || []).push(id);
    const radek = (ids, text, cls) => {
      const r = el('div', 'tm-stavy ' + (cls || ''));
      for (const id of ids) { const a = agentiRozhovoru(v).find((x) => x.id === id); if (a) r.appendChild(P().avatar(a, 'drobny')); }
      r.appendChild(el('span', null, text));
      out.push(r);
      return r;
    };
    if (z.vybira) radek([], 'Vybírám, koho se to týká…', 'zije');
    if (podle.netyka) radek(podle.netyka, podle.netyka.length > 1 ? 'přečetli, netýká se jich' : 'přečetl, netýká se ho');
    if (podle.pracuje) radek(podle.pracuje, podle.pracuje.length > 1 ? 'pracují na odpovědi' : 'pracuje na odpovědi', 'zije');
    if (podle.ceka) radek(podle.ceka, podle.ceka.length > 1 ? 'naváží, až bude hotovo' : 'naváže, až bude hotovo');
    for (const id of podle.chyba || []) {
      const r = radek([id], (z.chyby || {})[id] || 'Neodpověděl.', 'zle');
      if (z.kdo === 'clovek' && v.tym) r.appendChild(btn('Zkusit znovu', 'linkbtn', () => posli(v, z.text, [id])));
    }
    return out;
  }
  function kresliRozhovor(dolu) {
    const v = ROZHOVOR;
    if (!v) return;
    const d = v.data;
    const podpis = JSON.stringify([d && [d.zpravy.map((z) => [z.id, z.stavy, z.vybira, z.text.length, z.body]), d.lide, d.agenti, d.psat, d.nazev], v.ceka.length, v.komu, v.chyba, v.nazev, den(Date.now() / 1000)]);
    if (podpis === v.podpis) return;
    const list = v.list;
    const naKonci = dolu || !v.podpis || list.scrollHeight - list.scrollTop - list.clientHeight < 90;
    const odKonce = list.scrollHeight - list.scrollTop;
    v.podpis = podpis;
    kresliHlavu(v);
    if (!d) return void list.replaceChildren(el('div', 'vl-prazdno', v.chyba || 'Načítám rozhovor…'));
    const ja = v.sdileny ? d.ja : '';
    const out = [];
    for (const z of d.zpravy.concat(v.ceka)) {
      const moje = z.kdo === 'clovek' && (z.klic || '') === ja;
      const r = el('div', 'tm-z ' + (moje ? 'ja' : 'oni'));
      if (moje) {
        r.append(el('div', 'tm-kdy', kdy(z.ts)), el('div', 'vl-ja', z.text), ...stavyZpravy(v, z));
      } else {
        const a = agentiRozhovoru(v).find((x) => x.id === z.aid);
        const jmeno = z.jmeno || (z.kdo === 'clovek' ? (d.lide.find((p) => p.klic === (z.klic || '')) || {}).jmeno || d.majitel || 'Zakladatel' : 'Agent');
        const h = el('div', 'tm-kdo');
        h.append(el('b', null, jmeno), el('span', null, kdy(z.ts) + (z.kdo === 'beh' ? ' · práce na pozadí' : '')));
        const t = el('div', 'tm-obsah');
        t.appendChild(h);
        if (z.text) t.appendChild(z.kdo === 'clovek' ? el('div', 'tm-psane', z.text) : telo(z.text));
        const ceka = (z.body || []).filter((b) => !b.hotovo);
        if (ceka.length && (!v.sdileny || d.psat)) {
          t.appendChild(btn('Projít body k rozhodnutí: ' + ceka.length, 'btn ghost', () => detail(ceka.map((b) => ({...b, aid: z.aid, ts: z.ts})), 0, {rozhovor: v})));
        } else if ((z.body || []).length) t.appendChild(el('div', 'tm-dim', ceka.length ? 'Čeká na rozhodnutí: ' + ceka.length : 'Rozhodnuto'));
        t.append(...stavyZpravy(v, z));
        r.append(a ? P().avatar(a, 'mini') : kolecko(jmeno), t);
      }
      out.push(r);
    }
    if (!out.length) out.push(el('div', 'vl-prazdno', 'Zatím prázdné. Napiš, co potřebuješ, odpoví ten, koho se to týká.'));
    if (v.chyba) out.push(el('div', 'vl-stav ceka', v.chyba));
    list.replaceChildren(...out);
    list.scrollTop = naKonci ? list.scrollHeight : list.scrollHeight - odKonce;
  }
  async function posli(v, text, komu) {
    const z = {id: 'ceka-' + Date.now(), ts: Date.now() / 1000, kdo: 'clovek', klic: v.sdileny && v.data ? v.data.ja : '', text, stavy: {}, body: []};
    v.ceka.push(z);
    kresliRozhovor(true);
    try {
      const r = v.sdileny ? await IO.gw('/gw/tymy/poslat', {id: v.sdileny, text, komu})
        : await IO.api('agenti', {akce: 'tym-poslat', tym: v.tym, text, komu});
      z.id = r.id;
    } catch (e) {
      v.ceka = v.ceka.filter((x) => x !== z);
      IO.toast('Neodesláno: ' + e.message);
      if (!v.ta.value) { v.ta.value = text; if (ROZHOVOR === v) roztahni(); }
    }
    nactiRozhovor(true);
  }
  function odesli() {
    const v = ROZHOVOR, text = v.ta.value.trim();
    if (!text) return v.ta.focus();
    v.ta.value = '';
    v.napoveda.hidden = true;
    roztahni();
    posli(v, text, v.komu ? [v.komu] : null);
  }
  function priloz() {
    const v = ROZHOVOR;
    const f = el('input');
    f.type = 'file';
    f.multiple = true;
    f.onchange = async () => {
      const cesty = await IO.upload(f.files);
      if (!cesty.length) return;
      v.ta.value = (v.ta.value.trim() ? v.ta.value.trim() + '\n' : '') + cesty.join('\n') + '\n';
      roztahni();
      v.ta.focus();
    };
    f.click();
  }
  /* @mention: agents and people of this team. */
  const rozepsana = (t) => (t.value.slice(0, t.selectionStart).match(/(?:^|\s)@([^@\n]{0,40})$/) || [])[1];
  function napovez() {
    const v = ROZHOVOR, q = rozepsana(v.ta);
    const jmena = q == null ? [] : [...agentiRozhovoru(v).map((a) => ({jmeno: a.nazev, a})), ...osoby(v), {jmeno: 'všichni', vsichni: true}]
      .filter((x) => fold(x.jmeno).startsWith(fold(q))).slice(0, 7);
    v.napoveda.hidden = !jmena.length;
    v.napoveda.replaceChildren(...jmena.map((x, i) => {
      const b = btn('', i ? '' : 'on', () => vlozZminku(x.jmeno));
      b.onmousedown = (ev) => ev.preventDefault();
      b.append(x.a ? P().avatar(x.a, 'mini') : kolecko(x.jmeno, true), el('span', null, x.vsichni ? 'všichni agenti' : x.jmeno));
      return b;
    }));
  }
  function vlozZminku(jmeno, nakonec) {
    const t = ROZHOVOR.ta, q = nakonec ? null : rozepsana(t);
    const kam = q == null ? t.value.length : t.selectionStart;
    const pred = q == null ? t.value + (t.value && !/\s$/.test(t.value) ? ' ' : '') : t.value.slice(0, kam - q.length - 1);
    const nove = pred + '@' + jmeno + ' ';
    t.value = nove + t.value.slice(kam);
    ROZHOVOR.napoveda.hidden = true;
    t.focus();
    t.setSelectionRange(nove.length, nove.length);
    roztahni();
  }
  function klavesa(ev) {
    const n = ROZHOVOR.napoveda;
    if (!n.hidden && ['ArrowDown', 'ArrowUp', 'Enter', 'Tab', 'Escape'].includes(ev.key)) {
      ev.preventDefault();
      const vse = [...n.children], i = vse.findIndex((b) => b.classList.contains('on'));
      if (ev.key === 'Escape') n.hidden = true;
      else if (ev.key === 'Enter' || ev.key === 'Tab') vse[Math.max(0, i)].click();
      else {
        vse[i].classList.remove('on');
        vse[(i + (ev.key === 'ArrowDown' ? 1 : -1) + vse.length) % vse.length].classList.add('on');
      }
      return;
    }
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); odesli(); }
  }

  /* ── people in a team (dialog of shared chats, sdileni-okno.js) ─────── */
  async function nactiLidi() {
    if (!IO.server()) return;
    try { LIDE = {moje: [], semnou: [], lide: [], ...await IO.gw('/gw/tymy')}; } catch (_) { return; }
    if (global.HubVlakno) global.HubVlakno.refresh();
  }
  async function lidi(t) {
    if (!IO.server()) {
      return IO.toast('Lidi jde přidat do týmu, který máš ve svém prostoru na serveru. Tady na počítači ho máš jen ty.');
    }
    await nactiLidi();
    const mam = lideTymu(t.id);
    let historie = !!(mam && mam.historie), behy = !!(mam && mam.behy);
    global.HubSdiletChat.otevri({
      chat: t.id, titulek: t.nazev, rel: mam && {id: mam.id, clenove: mam.clenove, omezeni: mam.omezeni}, lide: LIDE.lide, umi: ['omezeni'],
      tym: {
        nadpis: 'Lidé v týmu',
        volby: [
          ['Noví vidí i starší zprávy', 'Jinak vidí rozhovor až od chvíle, kdy je přidáš', historie, (on) => { historie = on; }],
          ['Vidí i výsledky práce na pozadí', 'Co agenti udělali sami podle plánu', behy, (on) => { behy = on; }],
        ],
      },
      post: (o) => IO.gw('/gw/tymy', {akce: 'lide', tym: t.id, emaily: o.akce === 'zrusit' ? [] : o.emaily, psat: o.psat || [],
        ...(o.omezeni === undefined ? {} : {omezeni: o.omezeni}), historie, behy}),
      moznosti: IO.moznosti, kopiruj: IO.copyText, toast: IO.toast, icon: IO.icon, zmena: () => {},
      obnov: async () => { await nactiLidi(); kresliPrehled(); if (ROZHOVOR) nactiRozhovor(); },
    });
  }

  /* ── board (Úkoly) ──────────────────────────────────────────────────── */
  const SLOUPCE = [['ty', 'Čeká na tebe'], ['dela', 'Dělá agent'], ['jini', 'Čeká na někoho jiného'], ['hotovo', 'Hotovo dnes']];
  const PRAZDNE = {ty: 'Nic na tebe nečeká.', dela: 'Teď nikdo nepracuje.', jini: 'Na nikoho se nečeká.', hotovo: 'Dnes zatím nic.'};
  const agentiBodu = (u) => [u.aid, ...(u.take || []).map((x) => x[0])].map(agent).filter(Boolean);
  /* One question at a time: a slow answer must not pile up the next ones behind it.
     Whoever asked meanwhile (a decision just sent) gets a fresh answer right after. */
  let ukolyBezi = false, ukolyZnovu = false;
  async function nactiUkoly() {
    if (ukolyBezi) { ukolyZnovu = true; return; }
    ukolyBezi = true;
    try { await dotazUkoly(); } finally { ukolyBezi = false; }
    if (ukolyZnovu) { ukolyZnovu = false; nactiUkoly(); }
  }
  async function dotazUkoly() {
    try { UKOLY = await IO.api('agenti', {akce: 'ukoly'}); } catch (e) {
      if (!UKOLY && DESKA) DESKA.box.replaceChildren(el('div', 'pp-empty', 'Úkoly se nepodařilo načíst, zkouším to znovu…'));
      return;
    }
    STAV = UKOLY.stav || STAV;
    const jsou = new Set(UKOLY.ty.map((u) => u.klic));
    if (!DETAIL) for (const k of VYBER.keys()) if (!jsou.has(k)) VYBER.delete(k);
    kresliDesku();
    odznaky();
    if (global.HubVlakno) global.HubVlakno.panel();
  }
  function strankaUkoly(box, pomoc) {
    box.appendChild(pomoc.hlava('ukoly'));
    DESKA = {box: el('div', 'tm-ukoly'), klic: ''};
    box.appendChild(DESKA.box);
    kresliDesku();
    nactiUkoly();
  }
  function kresliDesku() {
    const v = DESKA;
    if (!v || (v.klic && !v.box.isConnected)) return;
    if (!UKOLY) return void v.box.replaceChildren(el('div', 'pp-empty', 'Načítám úkoly…'));
    const klic = JSON.stringify([UKOLY, FILTR, SLOUPEC, [...VYBER], D().agenti.map((a) => [a.id, a.nazev, a.barva])]);
    if (v.klic === klic) return;
    v.klic = klic;
    const sTim = new Set(SLOUPCE.flatMap(([s]) => UKOLY[s].flatMap((u) => agentiBodu(u).map((a) => a.id))));
    if (FILTR && !sTim.has(FILTR)) FILTR = '';
    const filtry = el('div', 'tm-filtry');
    filtry.appendChild(btn('Všichni', 'tm-filtr' + (FILTR ? '' : ' on'), () => { FILTR = ''; kresliDesku(); }));
    for (const a of D().agenti.filter((x) => sTim.has(x.id))) {
      const b = btn('', 'tm-filtr' + (FILTR === a.id ? ' on' : ''), () => { FILTR = FILTR === a.id ? '' : a.id; kresliDesku(); });
      b.append(P().avatar(a, 'drobny'), el('span', null, a.nazev));
      filtry.appendChild(b);
    }
    const videt = (s) => UKOLY[s].filter((u) => !FILTR || agentiBodu(u).some((a) => a.id === FILTR));
    const prepni = el('div', 'tm-zalozky tm-jen-mobil'), deska = el('div', 'tm-deska');
    for (const [s, nazev] of SLOUPCE) {
      const list = videt(s);
      const z = btn(nazev, 'tm-zalozka' + (SLOUPEC === s ? ' on' : ''), () => { SLOUPEC = s; kresliDesku(); });
      if (list.length) z.appendChild(s === 'ty' ? odznak(list.length) : el('span', 'tm-dim', String(list.length)));
      prepni.appendChild(z);
      const col = el('section', 'tm-sloupec' + (SLOUPEC === s ? ' on' : ''));
      const h = el('div', 'tm-sloupec-hlava');
      h.append(el('b', null, nazev), s === 'ty' && list.length ? odznak(list.length) : el('span', 'tm-dim', String(list.length)));
      col.appendChild(h);
      for (const u of list) col.appendChild(kartaUkolu(s, u, videt('ty')));
      if (!list.length) col.appendChild(el('div', 'tm-dim tm-nic', PRAZDNE[s]));
      deska.appendChild(col);
    }
    const out = [filtry, prepni, deska];
    if (VYBER.size) out.push(lista(null));
    v.box.replaceChildren(...out);
  }
  function kartaUkolu(s, u, vse) {
    const jde = s === 'ty' || u.chat;
    const k = el(jde ? 'button' : 'div', 'tm-ukol' + (VYBER.has(u.klic) ? ' vybrano' : ''));
    if (jde) k.type = 'button';
    if (u.zle) k.classList.add('zle');
    k.appendChild(el('b', null, u.vzkaz || (u.odpoved ? u.nazev + ': ' + (u.proc.split('\n')[0] || 'odpověď ke schválení') : u.nazev)));
    const r = el('span', 'tm-ukol-pod');
    if (u.termin) r.appendChild(el('span', 'tm-termin', 'Termín ' + u.termin));
    if (s === 'jini') r.appendChild(el('span', null, u.na + (u.od ? ', od ' + u.od : '')));
    for (const a of agentiBodu(u)) { const x = el('span', 'tm-ukol-kdo'); x.append(P().avatar(a, 'drobny'), el('span', null, a.nazev)); r.appendChild(x); }
    if (u.ts && s !== 'ty' && s !== 'jini') r.appendChild(el('span', null, hod(u.ts)));
    k.appendChild(r);
    if (u.pozn) k.appendChild(el('span', 'tm-ukol-pozn', u.pozn));
    if (VYBER.has(u.klic)) k.appendChild(el('span', 'tm-ukol-volba', popisVolby(VYBER.get(u.klic))));
    if (s === 'ty' && u.klic) {
      const body = vse.filter((x) => x.klic);
      k.onclick = () => detail(body, body.indexOf(u), null);
    } else if (jde) k.onclick = () => (u.vzkaz ? IO.ukaz({co: 'vlakno', id: u.aid}) : IO.otevritChat(u.chat));
    return k;
  }
  const popisVolby = (r) => (r.predat ? 'Předá se: ' + ((agent(r.predat) || {}).nazev || '') : r.sam ? 'Už je to vyřízené'
    : r.odeslat ? 'Odešle se odpověď' : r.volba || r.pozn || '');
  function lista(kam) {
    const l = el('div', 'tm-lista');
    const n = kam ? kam.body.filter((b) => VYBER.has(b.klic)).length : VYBER.size;
    l.append(el('span', null, 'Rozhodnuto: ' + n), btn('Zrušit', 'linkbtn', () => {
      for (const k of kam ? kam.body.map((b) => b.klic) : [...VYBER.keys()]) VYBER.delete(k);
      if (kam) kresliDetail(); kresliDesku();
    }));
    const b = btn('Poslat agentům (' + n + ')', 'btn primary', () => { b.disabled = true; posliRozhodnuti(kam).finally(() => { b.disabled = false; }); });
    l.appendChild(b);
    return l;
  }
  async function posliRozhodnuti(kam) {
    const klice = kam ? kam.body.map((b) => b.klic).filter((k) => VYBER.has(k)) : [...VYBER.keys()];
    const rozhodnuti = klice.map((klic) => ({klic, ...VYBER.get(klic)}));
    const v = kam && kam.rozhovor;
    try {
      if (v && v.sdileny) await IO.gw('/gw/tymy/rozhodnout', {id: v.sdileny, rozhodnuti});
      // Handing a point over leads out of the team, so it goes the way of the board.
      else if (v && !rozhodnuti.some((r) => r.predat)) await IO.api('agenti', {akce: 'tym-rozhodnout', tym: v.tym, rozhodnuti});
      else await IO.api('agenti', {akce: 'ukoly-poslat', rozhodnuti});
      for (const k of klice) VYBER.delete(k);
      zavriDetail();
      IO.toast(klice.length === 1 ? 'Rozhodnutí je u agenta.' : 'Rozhodnutí jsou u agentů.');
    } catch (e) { return chyba(e); }
    if (v) nactiRozhovor(true);
    if (!v || !v.sdileny) nactiUkoly();
  }

  /* One point to decide, in a panel from the right; after a choice comes the next one. */
  function detail(body, i, kam) {
    zavriDetail();
    const wrap = el('div', 'tm-detail-wrap');
    wrap.onclick = (ev) => { if (ev.target === wrap) zavriDetail(); };
    const box = el('aside', 'tm-detail');
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    wrap.appendChild(box);
    DETAIL = {wrap, box, body, i, rozhovor: kam && kam.rozhovor, predtim: document.activeElement, komu: ''};
    document.body.appendChild(wrap);
    document.addEventListener('keydown', escDetail, true);
    kresliDetail();
  }
  function escDetail(ev) {
    if (ev.key !== 'Escape' || document.querySelector('.hd-wrap')) return;
    ev.preventDefault();
    ev.stopPropagation();
    zavriDetail();
  }
  function zavriDetail() {
    if (!DETAIL) return;
    document.removeEventListener('keydown', escDetail, true);
    DETAIL.wrap.remove();
    if (DETAIL.predtim && DETAIL.predtim.isConnected) DETAIL.predtim.focus({preventScroll: true});
    DETAIL = null;
    kresliDesku();
  }
  function vyber(b, r) {
    VYBER.set(b.klic, r);
    DETAIL.komu = '';
    const dalsi = DETAIL.body.findIndex((x, i) => i > DETAIL.i && !VYBER.has(x.klic));
    const jiny = dalsi >= 0 ? dalsi : DETAIL.body.findIndex((x) => !VYBER.has(x.klic));
    if (jiny >= 0) DETAIL.i = jiny;
    kresliDetail();
    kresliDesku();
  }
  function kresliDetail() {
    const v = DETAIL, b = v.body[v.i], ted = VYBER.get(b.klic) || {};
    const cizi = !!(v.rozhovor && v.rozhovor.sdileny);
    const out = [];
    const h = el('div'), vpravo = el('div'), horni = el('div', 'tm-d-hlava');
    horni.append(h, vpravo);
    for (const a of cizi ? agentiRozhovoru(v.rozhovor).filter((x) => x.id === b.aid) : agentiBodu(b)) {
      const x = el('span', 'tm-ukol-kdo');
      x.append(P().avatar(a, 'drobny'), el('span', null, a.nazev));
      h.appendChild(x);
    }
    if (b.termin) h.appendChild(el('span', 'tm-termin', 'Termín ' + b.termin));
    if (v.body.length > 1) {
      const krok = (o) => { v.i = (v.i + o + v.body.length) % v.body.length; v.komu = ''; kresliDetail(); };
      const zpet = btn('‹', 'btn ghost', () => krok(-1)), dal = btn('›', 'btn ghost', () => krok(1));
      zpet.title = 'Předchozí bod';
      dal.title = 'Další bod';
      vpravo.append(zpet, el('span', 'tm-dim', (v.i + 1) + ' z ' + v.body.length), dal);
    }
    const zavrit = btn('Zavřít', 'btn ghost', zavriDetail);
    vpravo.appendChild(zavrit);
    out.push(horni, el('h2', null, b.nazev));
    if (b.kde || b.id) out.push(el('div', 'tm-dim', [b.kde, b.id].filter(Boolean).join(', ')));
    const fakta = el('ul');
    for (const r of [...b.proc.split('\n'), b.pozor && 'Pozor: ' + b.pozor]) if (r) fakta.appendChild(el('li', null, r));
    if (fakta.children.length) out.push(fakta);
    if (b.zprava) out.push(el('blockquote', null, b.zprava));
    if (b.odpoved) {
      out.push(el('h3', null, 'Odpověď'));
      const t = el('textarea', 'set-input tm-odpoved');
      t.value = ted.text || b.text;
      t.rows = Math.min(14, Math.max(5, t.value.split('\n').length + 2));
      t.setAttribute('aria-label', 'Text odpovědi');
      out.push(t, btn('Odeslat odpověď', 'btn ' + (ted.odeslat ? 'ghost' : 'primary') + ' tm-vlevo-tl', () => vyber(b, {odeslat: true, text: t.value.trim() || b.text})));
    }
    out.push(el('h3', null, b.odpoved ? 'Nebo jinak' : 'Jak to vyřešit?'));
    const volba = (text, on, r, stitek) => {
      const x = btn('', 'tm-volba' + (on ? ' on' : ''), () => vyber(b, r));
      x.appendChild(el('span', null, text));
      if (stitek) x.appendChild(el('small', null, stitek));
      out.push(x);
    };
    b.moznosti.forEach((m, i) => volba(m, ted.volba === m, {volba: m}, i || b.odpoved ? '' : 'doporučuji'));
    volba('Už je to vyřízené', !!ted.sam, {sam: true});
    const pole = (placeholder, popis, hodnota, tlacitko, run) => {
      const f = el('form', 'tm-vlastni');
      const i = el('input', 'set-input');
      i.placeholder = placeholder;
      i.setAttribute('aria-label', popis);
      i.value = hodnota;
      const g = el('button', 'btn ghost', tlacitko);
      f.append(i, g);
      f.onsubmit = (ev) => { ev.preventDefault(); run(i.value.trim(), i); };
      out.push(f);
      return i;
    };
    pole('Nebo napiš vlastní řešení…', 'Vlastní řešení', !ted.volba && !ted.predat && ted.pozn || '', 'Použít', (t, i) => (t ? vyber(b, {pozn: t}) : i.focus()));
    if (!cizi) {
      out.push(el('h3', null, 'Předat jinému agentovi'));
      const cipy = el('div', 'tm-filtry');
      const komu = v.komu || ted.predat || '';
      for (const a of D().agenti.filter((x) => !agentiBodu(b).includes(x))) {
        const c = btn('', 'tm-filtr' + (komu === a.id ? ' on' : ''), () => { v.komu = a.id; v.pozn = v.box.querySelector('.tm-predat input'); v.pozn = v.pozn ? v.pozn.value : ''; kresliDetail(); });
        c.append(P().avatar(a, 'drobny'), el('span', null, a.nazev));
        cipy.appendChild(c);
      }
      out.push(cipy);
      if (komu) {
        const i = pole('Co má zjistit nebo udělat (nemusíš)', 'Poznámka k předání', v.pozn || (ted.predat ? ted.pozn : '') || '', 'Předat', (t) => vyber(b, {predat: komu, pozn: t}));
        i.parentNode.classList.add('tm-predat');
      }
      const dole = el('div', 'tm-d-dole');
      dole.appendChild(btn('Otevřít vlákno agenta', 'btn ghost', () => { zavriDetail(); IO.ukaz({co: 'vlakno', id: b.aid}); }));
      out.push(dole);
    }
    if (v.body.some((x) => VYBER.has(x.klic))) out.push(lista({body: v.body, rozhovor: v.rozhovor}));
    v.box.replaceChildren(...out);
    v.box.scrollTop = 0;
    v.box.setAttribute('aria-label', b.nazev);
    if (!v.box.contains(document.activeElement)) zavrit.focus({preventScroll: true});
  }

  /* A point written in an ordinary chat of an agent (cteni.js): readable, not raw code. */
  function kartaZTextu(druh, text) {
    const [hlava, ...zbytek] = String(text).split(/^---[ \t]*$/m);
    const pole = hlava.split('\n').map((r) => r.match(/^\s*([^:]{2,12}?)\s*:\s*(.+)$/)).filter(Boolean).map((m) => [fold(m[1]), m[2]]);
    const co = (pole.find(([k]) => k === 'co' || k === 'komu') || [])[1];
    if (!co) return null;
    const k = el('div', 'tm-bod');
    k.append(el('small', null, {otazka: 'K rozhodnutí', odpoved: 'Odpověď ke schválení', ceka: 'Čeká se na někoho jiného'}[fold(druh)] || 'Bod'), el('b', null, co));
    for (const [kl, h] of pole) {
      if (['co', 'komu', 'id'].includes(kl)) continue;
      k.appendChild(el('span', null, ({navrh: 'Doporučuji: ', termin: 'Termín ', moznost: 'Nebo: ', na: 'Na koho: ', od: 'Od ', pozor: 'Pozor: '}[kl] || '') + h));
    }
    if (zbytek.length) k.appendChild(el('blockquote', null, zbytek.join('---').trim()));
    return k;
  }

  /* ── life ───────────────────────────────────────────────────────────── */
  /* Called by postavy.js; false = nothing to draw, show the list. */
  function stranka(box, pohled, pomoc) {
    if (!zapnuto()) return false;
    if (pohled.co === 'ukoly') { strankaUkoly(box, pomoc); return true; }
    if (pohled.co === 'tym' || pohled.co === 'sdileny') return strankaTymu(box, pohled.id, pohled.co === 'sdileny', pomoc);
    return false;
  }
  function stav(ukoly) {                 // from the 10 s poll of the left panel
    if (!ukoly) return;
    STAV = ukoly;
    if (P().videt()) { kresliPrehled(); odznaky(); }
  }
  /* Badges in the head without drawing the page again. */
  function odznaky() {
    const s = document.querySelector('.agenti-page .tm-prepinac');
    if (!s) return;
    s.replaceWith(prepinac(s.querySelector('.on') && s.querySelector('.on').textContent.startsWith('Úkoly') ? 'ukoly' : 'agenti'));
    const z = document.querySelector('.agenti-page > .pp-in > .tm-zalozky');
    if (z) z.replaceWith(zalozky(P().pohled().co === 'seznam' ? '' : P().pohled().id));
  }
  function init(io) {
    IO = io;
    nactiLidi();
    let cte = false;
    setInterval(() => {
      if (document.hidden || !zapnuto() || !P().videt() || cte) return;
      if (ROZHOVOR && ROZHOVOR.box.isConnected) { cte = true; nactiRozhovor().finally(() => { cte = false; }); }
    }, 2500);
    setInterval(() => {
      if (document.hidden || !zapnuto() || !P().videt()) return;
      if (DESKA && DESKA.box.isConnected && !DETAIL && !ukolyBezi) nactiUkoly();
    }, 8000);
    setInterval(() => { if (!document.hidden) nactiLidi(); }, 60000);
  }

  /* Agents for the left panel: first the ones without a team, then the teams. */
  function skupiny() {
    const vTymu = new Set(tymy().flatMap((t) => t.agenti));
    return {volni: D().agenti.filter((a) => !vTymu.has(a.id)), tymy: tymy().map((t) => ({id: t.id, nazev: t.nazev, agenti: clenove(t)})), sdilene: LIDE.semnou};
  }

  global.HubTymy = {init, zapnuto, stranka, prepinac, zalozky, prehled, presunout, stav, stavKarty, skupiny, cekaNa, cekaCelkem,
    // From the bell: I may have been added a moment ago, so ask who I share a team with first.
    otevri: (kam) => nactiLidi().then(() => IO.ukaz(kam)), semnou: () => LIDE.semnou, kartaZTextu, odznak,
    ukolyAgenta: (aid) => { FILTR = aid || ''; IO.ukaz({co: 'ukoly'}); }};
})(window);
