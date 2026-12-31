/* Agenti (hub/postavy.py): vlastní pomocníci nad Claudem.
 *
 * Stránka „Agenti“ v panelu vlevo (místo Naplánovaných): mřížka agentů, detail
 * (co dělal, kdy pracuje sám, co smí sám, paměť a podklady) a editor. Agent se dá přivolat i do běžného chatu zmínkou @Jméno (nápověda
 * v poli, hub.js a composer.js volají `najdiZminku` a `pripojNapovedu`).
 * Rozhoduje a spouští hub; tady se jen kreslí a posílá. */
(function (global) {
  'use strict';

  const DNY = ['po', 'út', 'st', 'čt', 'pá', 'so', 'ne'];
  const TYPY = [['denne', 'Každý den'], ['pracovni', 'Pracovní dny (po–pá)'], ['tydne', 'Vybrané dny v týdnu'],
                ['hodinove', 'Každou hodinu'], ['mesicne', 'Jednou za měsíc']];
  const BARVY = ['#2563eb', '#7c3aed', '#db2777', '#dc2626', '#ea580c', '#ca8a04', '#16a34a', '#0d9488', '#0891b2', '#475569'];
  const STYLY = [['', 'Bez zvláštního stylu'], ['strucny', 'Stručně, jen podstatné'], ['pratelsky', 'Přátelsky, tyká'],
                 ['formalni', 'Formálně, vyká'], ['ucitel', 'Jako trpělivý učitel'], ['kriticky', 'Kriticky, hledá slabiny']];
  const MODELY = [['', 'Výchozí model'], ['opus', 'Opus'], ['sonnet', 'Sonnet'], ['haiku', 'Haiku']];
  const EFFORTY = [['', 'Výchozí'], ['low', 'Nízké'], ['medium', 'Střední'], ['high', 'Vysoké'], ['xhigh', 'Velmi vysoké'], ['max', 'Maximální']];
  // Co smí sám (hub/postavy.py, SAMOSTATNOST): tři věty místo technických režimů.
  const SAMOSTATNOST = [
    ['pta', 'Nejdřív se zeptá', 'Čte a hledá sám. Než něco změní, odešle nebo smaže, počká na tvoje ano.'],
    ['bezne', 'Běžnou práci dělá sám', 'Píše, hledá a upravuje sám. Zeptá se, než něco odešle lidem, zveřejní, objedná nebo smaže.'],
    ['sam', 'Pracuje samostatně', 'Na postup se neptá a smí i odesílat a zveřejňovat, když to patří k jeho úkolu.'],
  ];
  const PEVNE = 'Platby, hesla a mazání cizích dat nechá vždycky na tobě.';
  const REZIMY = [['', 'Podle volby „Co smí sám“'], ['default', 'Ptát se na vše'], ['acceptEdits', 'Úpravy souborů bez ptaní'],
                  ['auto', 'Sám, nebezpečné akce blokuje (auto)'], ['bypassPermissions', 'Bez ptaní (bypass)']];

  let IO = null;            // hub.js postavyIO()
  let DATA = {agenti: [], ulohy: [], chaty: {}, sablony: [], napojeni: [], pocitace: [], domov: ''};
  let PAGE = null;
  let POHLED = {co: 'seznam', id: ''};
  let nacteno = false;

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
  const chyba = (e) => IO.toast(e && e.message ? e.message : String(e));
  const fold = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const agent = (id) => DATA.agenti.find((a) => a.id === id) || null;
  const planyAgenta = (id) => DATA.ulohy.filter((u) => u.postava === id);
  const chatyAgenta = (id) => {
    const ids = new Set(Object.keys(DATA.chaty).filter((k) => DATA.chaty[k] === id));
    return (IO.chaty() || []).filter((c) => ids.has(c.id));
  };
  function pocet(n, a, b, c) { return n === 1 ? '1 ' + a : n >= 2 && n <= 4 ? n + ' ' + b : n + ' ' + c; }
  function kdyText(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    const dnes = new Date();
    const zitra = new Date(Date.now() + 86400000);
    const cas = d.toLocaleTimeString('cs-CZ', {hour: 'numeric', minute: '2-digit'});
    if (d.toDateString() === dnes.toDateString()) return 'dnes ' + cas;
    if (d.toDateString() === zitra.toDateString()) return 'zítra ' + cas;
    return d.toLocaleDateString('cs-CZ', {weekday: 'short', day: 'numeric', month: 'numeric'}) + ' ' + cas;
  }
  /* Tvářička agenta: jeden ze šesti tvarů v jeho barvě a dvě oči. */
  const TVARY = [
    ['<circle cx="20" cy="20" r="17"/>', 19],
    ['<rect x="4" y="4" width="32" height="32" rx="11"/>', 19],
    ['<path d="M5 35.5V19a15 15 0 0 1 30 0v16.5l-5-4-5 4-5-4-5 4-5-4z"/>', 18],
    ['<circle cx="20" cy="11" r="8"/><circle cx="29" cy="17.5" r="8"/><circle cx="25.5" cy="28" r="8"/><circle cx="14.5" cy="28" r="8"/><circle cx="11" cy="17.5" r="8"/><circle cx="20" cy="20" r="9"/>', 19],
    ['<path d="M20 7.5 34 32H6z" stroke-width="7" stroke-linejoin="round" stroke="currentColor"/>', 24],
    ['<path d="M20 2.5c6 9 15.5 13.5 15.5 21.5a15.5 13.5 0 0 1-31 0C4.5 16 14 11.5 20 2.5z"/>', 23],
  ];
  function tvarAgenta(a) {
    if (a && Number.isInteger(a.tvar) && TVARY[a.tvar]) return a.tvar;
    return [...String((a && a.nazev) || '')].reduce((n, z) => n + z.codePointAt(0), 0) % TVARY.length;
  }
  function tvar(a) {
    const [telo, y] = TVARY[tvarAgenta(a)];
    return '<svg class="ps-tvar" viewBox="0 0 40 40" fill="currentColor" aria-hidden="true">' + telo +
      '<g class="ps-oci" fill="#fff"><ellipse cx="14.5" cy="' + y + '" rx="2.3" ry="3.5"/><ellipse cx="25.5" cy="' + y + '" rx="2.3" ry="3.5"/></g></svg>';
  }
  function avatar(a, cls) {
    const s = el('span', 'ps-avatar' + (cls ? ' ' + cls : ''));
    s.style.setProperty('--ps', (a && a.barva) || '#2563eb');
    s.innerHTML = tvar(a);
    return s;
  }

  /* Co agent dělá právě teď: {druh, text}. Jedna věta, stejná na kartě i v detailu. */
  const CEKA = /^\s*[*_„"]*ČEKÁ NA TEBE:?[*_]*\s*/;
  function ceka(c) { return c.posledni_kdo !== 'ty' && CEKA.test(c.posledni || ''); }
  function stavChatu(c) {
    const z = IO.stav ? IO.stav(c) : {};
    if (z.ceka) return {druh: 'ceka', text: 'Čeká na tebe'};
    if (z.pracuje) return {druh: 'pracuje', text: 'Pracuje'};
    return ceka(c) ? {druh: 'ceka', text: 'Čeká na tebe'} : null;
  }
  function stavAgenta(a) {
    const stavy = chatyAgenta(a.id).map((c) => [stavChatu(c), c]).filter(([z]) => z);
    const nej = stavy.find(([z]) => z.druh === 'ceka') || stavy[0];
    if (nej) return {druh: nej[0].druh, text: nej[0].text + ': ' + (nej[1].title || 'chat'), chat: nej[1]};
    const plany = planyAgenta(a.id);
    const dalsi = plany.filter((u) => u.zapnuto !== false && u.dalsi).sort((x, y) => x.dalsi - y.dalsi)[0];
    if (dalsi) return {druh: 'plan', text: 'Další práce ' + kdyText(dalsi.dalsi)};
    if (plany.length) return {druh: 'stoji', text: 'Pozastavený'};
    // Práce mimo plány Aladina (vlastní spouštěč) a body k rozhodnutí zná stránka týmů.
    return (global.HubTymy && global.HubTymy.zapnuto() && global.HubTymy.stavKarty(a.id)) || {druh: 'klid', text: 'Připravený, napiš mu'};
  }
  function stavRadek(a) {
    const r = el('span', 'ps-stav');
    r.dataset.agent = a.id;
    kresliStav(r, a);
    return r;
  }
  function kresliStav(r, a) {
    const z = stavAgenta(a);
    r.className = 'ps-stav ' + z.druh;
    r.replaceChildren(el('i'), el('span', null, z.text));
    r.title = z.text;
    const obal = r.closest('.ps-card, .ps-hero');
    if (obal) obal.classList.toggle('pracuje', z.druh === 'pracuje');
  }
  /* Stav se na otevřené stránce mění sám; překreslí se jen řádky stavu, ne rozepsaná pole. */
  setInterval(() => {
    if (!videt() || !IO) return;
    for (const r of PAGE.querySelectorAll('.ps-stav[data-agent]')) {
      const a = agent(r.dataset.agent);
      if (a) kresliStav(r, a);
    }
  }, 3000);

  async function nacti() {
    try {
      DATA = await IO.api('agenti');
      if (IO.sekce) IO.sekce(DATA.sekce);
      nacteno = true;
    } catch (e) {
      chyba(e);
    }
    return DATA;
  }
  async function akce(telo) {
    const r = await IO.api('agenti', telo);
    await nacti();
    // Seznam chatů ukazuje ikony agentů — smazaný nebo upravený agent se tam projeví hned.
    if (IO.poZmene) IO.poZmene();
    return r;
  }

  /* ── stránka ──────────────────────────────────────────────────────────── */

  function stranka() {
    if (PAGE) return PAGE;
    PAGE = el('div', 'projekty-page agenti-page');
    PAGE.id = 'agenti-page';
    PAGE.hidden = true;
    PAGE.appendChild(el('div', 'pp-in ps-in'));
    document.getElementById('panes').appendChild(PAGE);
    return PAGE;
  }
  function vnitrek() { return stranka().firstChild; }

  async function ukaz(io, pohled) {
    IO = io;
    stranka().hidden = false;
    POHLED = pohled || {co: 'seznam', id: ''};
    if (!nacteno) vnitrek().replaceChildren(el('div', 'pp-empty', 'Načítám agenty…'));
    kresli();
    await nacti();
    kresli();
  }
  function skryj() { if (PAGE) PAGE.hidden = true; }
  function videt() { return !!(PAGE && !PAGE.hidden); }
  function jdi(co, id) {
    POHLED = {co, id: id || ''};
    kresli();
    if (PAGE) PAGE.scrollTop = 0;
  }

  function kresli() {
    if (!PAGE || PAGE.hidden) return;
    const a = POHLED.id ? agent(POHLED.id) : null;
    const tymy = global.HubTymy && global.HubTymy.zapnuto() ? global.HubTymy : null;
    PAGE.classList.toggle('tymy', !!tymy && ['tym', 'sdileny', 'ukoly'].includes(POHLED.co));
    const vlakno = POHLED.co === 'vlakno' && !!a && !!global.HubVlakno && global.HubVlakno.zapnuto();
    PAGE.classList.toggle('vlakno', vlakno);
    if (vlakno) return global.HubVlakno.show(vnitrek(), a, {list: () => jdi('seznam'), detail: () => jdi('detail', a.id)});
    if (POHLED.co === 'detail' && a) return kresliDetail(a);
    if (POHLED.co === 'editor') return kresliEditor(a || POHLED.navrh || null);
    if (tymy) {
      const box = el('div');
      if (tymy.stranka(box, POHLED, {hlava, karta})) return vnitrek().replaceChildren(...box.childNodes);
    }
    return kresliSeznam();
  }

  /* ── seznam ───────────────────────────────────────────────────────────── */

  let hledat = '';
  /* Nadpis stránky; s týmy (tymy.js) i přepínač Agenti | Úkoly. */
  function hlava(co) {
    const hlava = el('div', 'pp-head');
    hlava.appendChild(el('h1', null, 'Agenti'));
    if (global.HubTymy && global.HubTymy.zapnuto()) hlava.appendChild(global.HubTymy.prepinac(co));
    hlava.appendChild(el('span', 'spacer'));
    const imp = tl('Importovat', 'ghost', () => importovat());
    imp.title = 'Přidat agenta ze souboru .aladin-agent.json, který ti někdo poslal';
    hlava.append(imp, tl('+ Nový agent', 'primary', () => jdi('editor')));
    return hlava;
  }
  /* Týmy a úkoly dřív kreslil plugin; dvojmo by se pletly, tak se jen nabídne výměna. */
  function pluginTymu() {
    const r = el('div', 'ps-ceka');
    const t = el('div', 'ps-ceka-text');
    t.append(el('b', null, 'Týmy a úkoly už umí Aladin sám'),
      el('span', null, 'Týmy i s šipkami se převezmou z pluginu Agenti a ten se vypne. Co agenti dělají na pozadí, uvidíš dál.'));
    const b = tl('Přepnout', 'primary', async () => {
      b.disabled = true;
      try { await IO.api('agenti', {akce: 'tymy-prevzit'}); location.reload(); } catch (e) { chyba(e); b.disabled = false; }
    });
    r.append(t, b);
    return r;
  }
  function kresliSeznam() {
    const box = vnitrek();
    box.replaceChildren(hlava('agenti'));
    if (DATA.tymy_plugin && !(IO.firma && IO.firma())) box.appendChild(pluginTymu());
    if (global.HubTymy && global.HubTymy.zapnuto()) box.append(global.HubTymy.zalozky(''), global.HubTymy.prehled());
    box.appendChild(el('p', 'ps-lead',
      'Pomocník se jménem a jedním úkolem. Napíšeš mu, když něco potřebuješ, nebo pracuje sám v čas, který určíš. ' +
      'Do kteréhokoli chatu ho přivoláš napsáním @jméno.'));

    if (DATA.agenti.length > 3) {
      const s = el('div', 'searchwrap pp-search');
      s.innerHTML = '<svg class="ico search-ico"><use href="#i-search"/></svg>';
      const q = el('input');
      q.type = 'search';
      q.placeholder = 'Hledat agenta…';
      q.value = hledat;
      q.oninput = () => { hledat = q.value; mrizka(grid); };
      s.appendChild(q);
      box.appendChild(s);
    }
    const grid = el('div', 'pp-grid ps-grid');
    box.appendChild(grid);
    mrizka(grid);

    // Šablony: rychlý začátek, i když už nějaké agenty má.
    box.appendChild(el('h2', 'ps-h2', DATA.agenti.length ? 'Hotoví pomocníci' : 'Vyber hotového pomocníka, nebo si udělej vlastního'));
    const sab = el('div', 'ps-sablony');
    for (const s of DATA.sablony || []) {
      const b = el('button', 'ps-sablona');
      b.type = 'button';
      b.appendChild(avatar(s, 'mini'));
      const t = el('span', 'ps-sab-text');
      t.append(el('b', null, s.nazev), el('span', null, s.popis));
      b.appendChild(t);
      b.onclick = async () => {
        b.disabled = true;
        try {
          const r = await akce({akce: 'sablona', klic: s.sablona});
          IO.toast('Agent „' + r.agent.nazev + '“ je připravený. Uprav si ho, jak potřebuješ.');
          jdi('detail', r.agent.id);
        } catch (e) { chyba(e); }
        b.disabled = false;
      };
      sab.appendChild(b);
    }
    box.appendChild(sab);
  }

  function mrizka(grid) {
    grid.replaceChildren();
    const needle = fold(hledat.trim());
    const list = DATA.agenti
      .filter((a) => !needle || fold(a.nazev + ' ' + a.popis + ' ' + a.pokyny).includes(needle))
      .sort((x, y) => (y.naposledy || y.upraveno || 0) - (x.naposledy || x.upraveno || 0));
    if (!list.length) {
      grid.appendChild(el('div', 'pp-empty', needle ? 'Nic nenalezeno.'
        : 'Zatím žádný agent.'));
      return;
    }
    for (const a of list) grid.appendChild(karta(a));
  }

  function karta(a) {
    const card = el('div', 'pp-card ps-card');
    card.tabIndex = 0;
    card.style.setProperty('--ps', a.barva);
    const top = el('div', 'pp-top');
    top.appendChild(avatar(a));
    top.appendChild(el('span', 'pp-name', a.nazev));
    const more = el('button', 'pp-more', '⋯');
    more.title = 'Možnosti';
    more.onclick = (ev) => { ev.stopPropagation(); menuAgenta(ev.currentTarget, a); };
    top.appendChild(more);
    card.appendChild(top);
    card.appendChild(el('div', 'pp-desc', a.popis || prvniRadek(a.pokyny) || 'Bez popisu'));
    card.appendChild(stavRadek(a));
    const foot = el('div', 'ps-karta-tl');
    const napsat = tl('Napsat', 'primary ps-napsat', (ev) => { ev.stopPropagation(); napis(a); });
    const firma = IO.firma ? IO.firma() : '';
    napsat.title = firma ? 'Nový chat s agentem ve firmě ' + firma : 'Nový chat s agentem';
    foot.appendChild(napsat);
    const prvni = planyAgenta(a.id)[0];
    if (prvni) foot.appendChild(spustit(prvni));
    card.appendChild(foot);
    kresliStav(card.querySelector('.ps-stav'), a);
    card.onclick = (ev) => { if (!ev.target.closest('button')) jdi('detail', a.id); };
    card.onkeydown = (ev) => { if (ev.key === 'Enter' && ev.target === card) jdi('detail', a.id); };
    card.oncontextmenu = (ev) => { ev.preventDefault(); menuAgenta(ev, a); };
    return card;
  }
  function prvniRadek(t) { return String(t || '').split('\n').find((r) => r.trim()) || ''; }

  function spustit(u, cls) {
    const b = tl('Spustit teď', cls || 'ghost', async (ev) => {
      ev.stopPropagation();
      b.disabled = true;
      try {
        const r = await akce({akce: 'plan-spust', id: u.id});
        IO.toast(r.pocitac ? 'Úkol odešel na počítač ' + r.pocitac + '.' : 'Pustil se do toho: ' + u.nazev + '.');
      } catch (e) { chyba(e); }
      b.disabled = false;
    });
    b.title = u.nazev;
    return b;
  }
  /* Všechny plány agenta najednou. */
  function pauza(a) {
    const plany = planyAgenta(a.id);
    const bezi = plany.some((u) => u.zapnuto !== false);
    // „Pustit dál“ jen po pauze; plány vypnuté po jednom se zapínají přepínačem u plánu.
    const jde = bezi || plany.some((u) => u.pozastaveno);
    return {jde, bezi, text: bezi ? 'Pozastavit' : 'Pustit dál', run: async () => {
      try {
        await akce({akce: 'pozastav', id: a.id, zapnuto: !bezi});
        IO.toast(bezi ? a.nazev + ' teď sám nic nedělá. Napsat mu můžeš dál.' : a.nazev + ' zase pracuje podle plánu.');
      } catch (e) { chyba(e); }
      kresli();
    }};
  }

  function menuAgenta(kde, a) {
    let x, y;
    if (kde && kde.getBoundingClientRect) { const r = kde.getBoundingClientRect(); x = r.left; y = r.bottom; }
    else { x = kde.clientX; y = kde.clientY; }
    IO.showMenu(x, y, [
      {icon: 'i-compose', label: 'Nový chat s agentem', run: () => novyChat(a)},
      ...(pauza(a).jde ? [{icon: pauza(a).bezi ? 'i-stop' : 'i-play', label: pauza(a).text, run: pauza(a).run}] : []),
      {icon: 'i-gear', label: 'Upravit', run: () => jdi('editor', a.id)},
      {icon: 'i-copy', label: 'Duplikovat', run: () => duplikovat(a)},
      {icon: 'i-download', label: 'Exportovat (sdílet souborem)', run: () => exportovat(a)},
      ...(global.HubTymy ? global.HubTymy.presunout(a) : []),
      {icon: 'i-trash', label: 'Smazat', color: 'var(--red)', run: () => smazat(a)},
    ], {title: a.nazev});
  }

  async function duplikovat(a) {
    try {
      const r = await akce({akce: 'duplikuj', id: a.id});
      IO.toast('Kopie „' + r.agent.nazev + '“ je hotová.');
      jdi('detail', r.agent.id);
    } catch (e) { chyba(e); }
  }
  async function smazat(a) {
    const plany = planyAgenta(a.id).length;
    const ok = await IO.confirm({title: 'Smazat agenta?',
      html: '<b>' + IO.escapeHtml(a.nazev) + '</b> zmizí i s pamětí a podklady' +
            (plany ? ' a s ' + pocet(plany, 'plánem', 'plány', 'plány') : '') +
            '. Chaty s ním zůstanou v seznamu chatů jako běžné.', yes: 'Smazat', no: 'Zrušit'});
    if (!ok) return;
    try {
      await akce({akce: 'smaz', id: a.id});
      IO.toast('Agent „' + a.nazev + '“ je smazaný.');
      jdi('seznam');
    } catch (e) { chyba(e); }
  }
  async function exportovat(a) {
    try {
      const r = await IO.api('agenti', {akce: 'export', id: a.id});
      const dal = ' Pošli ten soubor komukoli s Aladinem, přidá si ho tlačítkem Importovat. Složka, paměť ani hesla v něm nejsou.';
      if (r.cesta) {
        // Na počítači soubor uložil hub rovnou do Stažených (druhá kopie z prohlížeče by mátla).
        IO.toast('Agent je uložený v ' + String(r.cesta).replace(DATA.domov, '~') + '.' + dal);
        return;
      }
      // Prostor na serveru: stáhne ho prohlížeč (funguje i v telefonu).
      const jmeno = (String(r.soubor.nazev || 'agent').replace(/[^\p{L}\p{N}._-]+/gu, '-').replace(/^-+|-+$/g, '') || 'agent') + '.aladin-agent.json';
      const odkaz = el('a');
      odkaz.href = URL.createObjectURL(new Blob([JSON.stringify(r.soubor, null, 1)], {type: 'application/json'}));
      odkaz.download = jmeno;
      document.body.appendChild(odkaz);
      odkaz.click();
      setTimeout(() => { URL.revokeObjectURL(odkaz.href); odkaz.remove(); }, 2000);
      IO.toast('Agent se stahuje jako ' + jmeno + '.' + dal);
    } catch (e) { chyba(e); }
  }
  function importovat() {
    const vstup = el('input');
    vstup.type = 'file';
    vstup.accept = '.json,application/json';
    vstup.onchange = () => {
      const f = vstup.files && vstup.files[0];
      if (!f) return;
      const r = new FileReader();
      r.onload = async () => {
        let data;
        try { data = JSON.parse(String(r.result || '')); } catch (_) { return IO.toast('Soubor není platný JSON.'); }
        try {
          const out = await akce({akce: 'import', data});
          IO.toast('Agent „' + out.agent.nazev + '“ je přidaný. Jeho plány jsou zatím vypnuté.');
          jdi('detail', out.agent.id);
        } catch (e) { chyba(e); }
      };
      r.readAsText(f);
    };
    vstup.click();
  }

  /* ── detail ───────────────────────────────────────────────────────────── */

  function kresliDetail(a) {
    const box = vnitrek();
    box.replaceChildren();
    box.appendChild(tl('‹ Všichni agenti', 'linkbtn ps-zpet', () => jdi('seznam')));
    const hero = el('div', 'ps-hero');
    hero.style.setProperty('--ps', a.barva);
    hero.appendChild(avatar(a, 'velky'));
    const txt = el('div', 'ps-hero-text');
    txt.appendChild(el('h1', null, a.nazev));
    if (a.popis) txt.appendChild(el('p', null, a.popis));
    txt.appendChild(stavRadek(a));
    hero.appendChild(txt);
    const akceBox = el('div', 'ps-hero-akce');
    if (planyAgenta(a.id).length) akceBox.append(tl(pauza(a).text, 'ghost', pauza(a).run));
    akceBox.append(tl('Upravit', 'ghost', () => jdi('editor', a.id)));
    const more = tl('⋯', 'ghost ps-more');
    more.title = 'Další možnosti';
    more.onclick = (ev) => menuAgenta(ev.currentTarget, a);
    akceBox.appendChild(more);
    hero.appendChild(akceBox);
    box.appendChild(hero);
    kresliStav(hero.querySelector('.ps-stav'), a);
    const nyni = stavAgenta(a);
    if (nyni.druh === 'ceka') box.appendChild(cekaKarta(nyni.chat));

    // Napsat agentovi: nový chat rovnou s první zprávou.
    const pole = el('div', 'ps-pole');
    const ta = el('textarea', 'ps-pole-text');
    ta.rows = 2;
    ta.placeholder = 'Napiš agentovi „' + a.nazev + '“…';
    const posli = tl('Napsat', 'primary', () => { napis(a, ta.value.trim()); });
    ta.onkeydown = (ev) => {
      if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); posli.click(); }
    };
    pole.append(ta, posli);
    box.appendChild(pole);
    const firma = IO.firma ? IO.firma() : '';
    if (firma) {
      // Ve firemním prostoru jde chat do firmy — osobní paměť a podklady agenta tam nejsou.
      box.appendChild(el('div', 'ps-pozn ps-firma', 'Chat se otevře ve firmě ' + firma +
        '. Agent tam pracuje se svými pokyny, ale bez své paměti a podkladů.'));
    }
    if (a.startery && a.startery.length) {
      const st = el('div', 'ps-startery');
      for (const s of a.startery) {
        const b = el('button', 'ps-starter', s);
        b.type = 'button';
        b.onclick = () => (/[:…]$/.test(s) ? (ta.value = s + ' ', ta.focus()) : napis(a, s));
        st.appendChild(b);
      }
      box.appendChild(st);
    }

    const sloupce = el('div', 'ps-sloupce');
    const vlevo = el('div', 'ps-sloupec');
    const vpravo = el('div', 'ps-sloupec');
    sloupce.append(vlevo, vpravo);
    box.appendChild(sloupce);
    vlevo.appendChild(sekceChaty(a));
    vlevo.appendChild(sekcePlany(a));
    vpravo.appendChild(sekceSmi(a));
    vpravo.appendChild(sekcePokyny(a));
    vpravo.appendChild(sekcePodklady(a));
    if (a.pamet !== false) vpravo.appendChild(sekcePamet(a));
  }

  function sekce(nazev, poznamka) {
    const s = el('section', 'ps-sekce');
    const h = el('div', 'ps-sekce-hlava');
    h.appendChild(el('h2', 'ps-h2', nazev));
    s.appendChild(h);
    if (poznamka) s.appendChild(el('div', 'ps-pozn', poznamka));
    return s;
  }

  /* Agent něco potřebuje potvrdit: co přesně a tlačítko rovnou do toho chatu. */
  function cekaKarta(c) {
    const k = el('div', 'ps-ceka');
    const t = el('div', 'ps-ceka-text');
    t.append(el('b', null, 'Čeká na tebe'), el('span', null, (ceka(c) ? c.posledni.replace(CEKA, '') : '') || c.title || 'Chat'));
    k.append(t, tl('Otevřít', 'primary', () => { skryj(); IO.otevritChat(c); }));
    return k;
  }

  function sekceSmi(a) {
    const s = sekce('Co smí sám');
    s.firstChild.appendChild(tl('Změnit', 'ghost ps-mini', () => jdi('editor', a.id)));
    const v = SAMOSTATNOST.find(([k]) => k === a.samostatnost);
    const r = REZIMY.find(([k]) => k && k === a.rezim);
    const box = el('div', 'ps-smi');
    // Technický režim přebíjí volbu (postavy.rezim), tak se ukazuje to, co opravdu platí.
    box.append(el('b', null, r ? r[1] : v ? v[1] : 'Podle nastavení Aladina'),
               el('span', null, r ? 'Technický režim nastavený v úpravách, přebíjí „Co smí sám“.'
                 : v ? v[2] + ' ' + PEVNE : 'Vyber jednu ze tří možností v úpravách, ať je jasné, kdy se má ptát.'));
    s.appendChild(box);
    const co = [];
    if (a.slozka) co.push('Složka: ' + a.slozka.replace(DATA.domov, '~'));
    if (Array.isArray(a.napojeni)) co.push(a.napojeni.length ? 'Napojení: ' + a.napojeni.join(', ') : 'Bez napojení');
    if (a.model) co.push('Model: ' + ((MODELY.find(([k]) => k === a.model) || [])[1] || a.model));
    for (const x of co) s.appendChild(el('div', 'ps-meta', x));
    return s;
  }

  function sekcePlany(a) {
    const s = sekce('Kdy pracuje sám', 'V nastavený čas dostane úkol a výsledek najdeš nahoře. ' +
      'Aladin musí běžet; co se nestihne, doběhne po startu (nejvýš 12 hodin zpátky).');
    const plus = tl('+ Přidat', 'ghost ps-mini', () => formularPlanu(s, a, null));
    s.firstChild.appendChild(plus);
    const plany = planyAgenta(a.id);
    if (!plany.length) s.appendChild(el('div', 'ps-prazdno', 'Jen když mu napíšeš.'));
    for (const u of plany) {
      const row = el('div', 'ps-plan' + (u.zapnuto === false ? ' vyp' : ''));
      const sw = el('input');
      sw.type = 'checkbox';
      sw.className = 'ps-switch';
      sw.checked = u.zapnuto !== false;
      sw.title = sw.checked ? 'Zapnuto — vypnout' : 'Vypnuto — zapnout';
      sw.onchange = async () => {
        try { await akce({akce: 'plan-prepni', id: u.id, zapnuto: sw.checked}); } catch (e) { chyba(e); }
        kresli();
      };
      const t = el('div', 'ps-plan-text');
      t.appendChild(el('b', null, u.nazev));
      const info = [u.popis];
      if (u.zapnuto === false) info.push('vypnuto');
      if (u.zapnuto !== false && u.dalsi) info.push('další ' + kdyText(u.dalsi));
      if (u.posledni) info.push('naposledy ' + kdyText(u.posledni));
      if (u.pocitac) info.push('na ' + u.pocitac);
      t.appendChild(el('span', null, info.join(' · ')));
      const zad = el('span', 'ps-plan-zadani', u.zadani.length > 160 ? u.zadani.slice(0, 160) + '…' : u.zadani);
      t.appendChild(zad);
      const b = el('div', 'ps-plan-tl');
      const hned = spustit(u, 'ghost ps-mini');
      b.append(hned, tl('Upravit', 'ghost ps-mini', () => formularPlanu(s, a, u)),
               tl('Smazat', 'ghost ps-mini ps-smaz', async () => {
                 if (!await IO.confirm({title: 'Smazat plán?', html: 'Plán <b>' + IO.escapeHtml(u.nazev) + '</b> přestane běžet.', yes: 'Smazat', no: 'Zrušit'})) return;
                 try { await akce({akce: 'plan-smaz', id: u.id}); } catch (e) { chyba(e); }
                 kresli();
               }));
      row.append(sw, t, b);
      s.appendChild(row);
    }
    return s;
  }

  /* Pole plánu (název, zadání, kdy, bez člověka) do `box` — formulář plánu v detailu
     i plán z návrhu v editoru. Vrací {nazev, zadani, hodnota()}. */
  function planPole(box, u, a) {
    const pole = (popis, input, pozn) => {
      const l = el(/^(DIV|LABEL)$/.test(input.tagName) ? 'div' : 'label', 'ps-f');
      if (popis) l.appendChild(el('span', 'ps-f-popis', popis));
      l.appendChild(input);
      if (pozn) l.appendChild(el('small', 'ps-f-pozn', pozn));
      box.appendChild(l);
      return input;
    };
    const nazev = pole('Název', el('input', 'set-input'));
    nazev.value = u.nazev || '';
    nazev.placeholder = 'Ranní přehled';
    const zadani = pole('Co má agent udělat', el('textarea', 'set-input'), '');
    zadani.rows = 3;
    zadani.required = true;
    zadani.value = u.zadani || '';
    const radek = el('div', 'ps-f-radek');
    box.appendChild(radek);
    const typ = el('select', 'set-input');
    for (const [k, t] of TYPY) { const o = el('option', null, t); o.value = k; typ.appendChild(o); }
    typ.value = (u.kdy && u.kdy.typ) || 'denne';
    const cas = el('input', 'set-input ps-cas');
    cas.type = 'time';
    cas.value = (u.kdy && u.kdy.cas) || '08:00';
    const lt = el('label', 'ps-f'); lt.append(el('span', 'ps-f-popis', 'Jak často'), typ);
    const lc = el('label', 'ps-f'); const lcPopis = el('span', 'ps-f-popis', 'Čas'); lc.append(lcPopis, cas);
    radek.append(lt, lc);
    const dnyBox = el('div', 'ps-dny');
    const dnyCb = DNY.map((d, i) => {
      const l = el('label', 'ps-den');
      const c = el('input');
      c.type = 'checkbox';
      c.checked = ((u.kdy && u.kdy.dny) || []).includes(i);
      l.append(c, el('span', null, d));
      dnyBox.appendChild(l);
      return c;
    });
    const ld = pole('Dny', dnyBox);
    const den = pole('Den v měsíci', el('input', 'set-input ps-cas'));
    den.type = 'number'; den.min = 1; den.max = 28;
    den.value = (u.kdy && u.kdy.den) || 1;
    const bez = el('label', 'ps-den ps-check');
    const bezCb = el('input');
    bezCb.type = 'checkbox';
    bezCb.checked = !!u.bez_cloveka;
    bez.append(bezCb, el('span', null, 'Běží bez člověka — na nic se neptá'));
    pole('', bez, 'Zapne režim auto (když agent nemá jiný): pracuje sám a nebezpečné akce blokuje.');
    // Kdo má určené, co smí sám, tuhle volbu nepotřebuje.
    bez.closest('.ps-f').hidden = !a || !!a.samostatnost;
    const ukazPole = () => {
      const t = typ.value;
      ld.closest('.ps-f').hidden = !(t === 'tydne' || t === 'hodinove');
      den.closest('.ps-f').hidden = t !== 'mesicne';
      lcPopis.textContent = t === 'hodinove' ? 'V kolik minut' : 'Čas';
    };
    typ.addEventListener('change', ukazPole);
    ukazPole();
    return {
      nazev, zadani, pole,
      hodnota: () => ({
        nazev: nazev.value, zadani: zadani.value, bez_cloveka: bezCb.checked,
        kdy: {typ: typ.value, cas: cas.value, den: Number(den.value) || 1,
              dny: dnyCb.map((c, i) => (c.checked ? i : -1)).filter((i) => i >= 0)},
      }),
    };
  }

  function formularPlanu(s, a, u) {
    const stary = s.querySelector('.ps-form');
    if (stary) stary.remove();
    u = u || {kdy: {typ: 'pracovni', cas: '08:00'}, nazev: '', zadani: '', zapnuto: true};
    const f = el('form', 'ps-form');
    f.setAttribute('autocomplete', 'off');
    const pp = planPole(f, u, a);
    let pocitac = null;
    if ((DATA.pocitace || []).length) {
      pocitac = pp.pole('Kde poběží', el('select', 'set-input'),
        'Na jiném počítači se plán otevře, až bude online. Pokyny agenta jdou s ním, paměť a podklady zůstávají tady.');
      const mozn = [['', 'Tady']].concat(DATA.pocitace.map((c) => [c.name, c.name + (c.online ? '' : ' (offline)')]));
      for (const [k, t] of mozn) { const o = el('option', null, t); o.value = k; pocitac.appendChild(o); }
      pocitac.value = u.pocitac || '';
    }
    const t = el('div', 'ps-f-tl');
    const ok = tl(u.id ? 'Uložit plán' : 'Naplánovat', 'primary');
    ok.type = 'submit';
    t.append(ok, tl('Zrušit', 'ghost', () => f.remove()));
    f.appendChild(t);
    f.onsubmit = async (ev) => {
      ev.preventDefault();
      ok.disabled = true;
      try {
        await akce({akce: 'plan-uloz', uloha: {
          ...pp.hodnota(), id: u.id || '', postava: a.id, pocitac: pocitac ? pocitac.value : (u.pocitac || ''),
          // Vlastní hodnoty starší úlohy se zachovají; nové plány berou všechno od agenta.
          slozka: u.slozka || '', model: u.model || '', effort: u.effort || '', rezim: u.rezim || '',
          zapnuto: u.zapnuto !== false}});
        IO.toast(u.id ? 'Plán je uložený.' : 'Naplánováno.');
        kresli();
      } catch (e) {
        chyba(e);
        ok.disabled = false;
      }
    };
    s.insertBefore(f, s.children[2] || null);
    (u.id ? pp.zadani : pp.nazev).focus();
  }

  function sekceChaty(a) {
    // Seznam chatů (hub.js CHATS) nese čas poslední změny v `updated`.
    const kdyChat = (c) => c.updated || c.mtime || 0;
    const chaty = chatyAgenta(a.id).sort((x, y) => kdyChat(y) - kdyChat(x));
    const s = sekce('Co dělal', 'Každý úkol je jeden chat. Klepni na něj a pokračuj, kde skončil.');
    s.firstChild.appendChild(tl('+ Nový chat', 'ghost ps-mini', () => novyChat(a)));
    if (!chaty.length) s.appendChild(el('div', 'ps-prazdno', 'Zatím nic. Napiš mu nahoře.'));
    const radek = (c) => {
      const b = el('button', 'ps-chat');
      b.type = 'button';
      const z = stavChatu(c);
      const t = el('span', 'ps-chat-text');
      t.append(el('b', null, (c.title || 'Chat').replace(/^🕒\s*/, '')),
               el('span', null, String(c.posledni || '').replace(CEKA, '') || 'Bez zprávy'));
      b.appendChild(t);
      if (z) { const p = el('span', 'ps-stav pilulka ' + z.druh); p.append(el('i'), el('span', null, z.text)); b.appendChild(p); }
      b.appendChild(el('span', 'ps-chat-kdy', kdyText(kdyChat(c))));
      b.onclick = () => { skryj(); IO.otevritChat(c); };
      return b;
    };
    for (const c of chaty.slice(0, 6)) s.appendChild(radek(c));
    if (chaty.length > 6) {
      const vic = tl('Ukázat starší (' + (chaty.length - 6) + ')', 'ghost ps-mini', () => vic.replaceWith(...chaty.slice(6, 60).map(radek)));
      s.appendChild(vic);
    }
    return s;
  }

  function sekcePokyny(a) {
    const s = sekce('Co má na starosti');
    s.firstChild.appendChild(tl('Upravit', 'ghost ps-mini', () => jdi('editor', a.id)));
    const p = el('div', 'ps-pokyny', a.pokyny || 'Bez pokynů. Chová se jako běžný Aladin.');
    s.appendChild(p);
    const styl = STYLY.find(([k]) => k === (a.styl || ''));
    if (a.styl && styl) s.appendChild(el('div', 'ps-meta', 'Styl: ' + styl[1]));
    if ((a.verze || []).length) {
      const det = el('details', 'ps-verze');
      det.appendChild(el('summary', null, 'Předchozí verze pokynů (' + a.verze.length + ')'));
      a.verze.slice().reverse().forEach((v, i) => {
        const idx = a.verze.length - 1 - i;
        const r = el('div', 'ps-verze-radek');
        r.append(el('span', 'ps-verze-kdy', new Date(v.t * 1000).toLocaleString('cs-CZ')),
                 el('span', 'ps-verze-text', prvniRadek(v.pokyny).slice(0, 90)),
                 tl('Vrátit', 'ghost ps-mini', async () => {
                   try { await akce({akce: 'verze', id: a.id, index: idx}); IO.toast('Pokyny jsou vrácené.'); kresli(); } catch (e) { chyba(e); }
                 }));
        det.appendChild(r);
      });
      s.appendChild(det);
    }
    return s;
  }

  function sekcePodklady(a) {
    const s = sekce('Podklady', 'Soubory, ze kterých agent čerpá — ceník, manuál, vzory textů. Přečte si je, když se ho na ně zeptáš.');
    const plus = tl('+ Přidat', 'ghost ps-mini', () => {
      const vstup = el('input');
      vstup.type = 'file';
      vstup.multiple = true;
      vstup.onchange = async () => {
        for (const f of vstup.files || []) {
          if (f.size > 20 * 1024 * 1024) { IO.toast(f.name + ' je větší než 20 MB.'); continue; }
          const data = await new Promise((ok) => {
            const r = new FileReader();
            r.onload = () => ok(String(r.result || '').split(',')[1] || '');
            r.onerror = () => ok('');
            r.readAsDataURL(f);
          });
          try { await akce({akce: 'podklad-pridat', id: a.id, nazev: f.name, data}); } catch (e) { chyba(e); }
        }
        kresli();
      };
      vstup.click();
    });
    s.firstChild.appendChild(plus);
    if (!(a.podklady || []).length) s.appendChild(el('div', 'ps-prazdno', 'Žádné podklady.'));
    for (const n of a.podklady || []) {
      const r = el('div', 'ps-podklad');
      r.append(el('span', null, n), tl('×', 'ghost ps-mini ps-smaz', async () => {
        try { await akce({akce: 'podklad-smaz', id: a.id, nazev: n}); } catch (e) { chyba(e); }
        kresli();
      }));
      s.appendChild(r);
    }
    return s;
  }

  function sekcePamet(a) {
    const s = sekce('Paměť agenta', 'Co si agent zapamatoval z chatů s tebou. Platí jen pro něj, ne pro ostatní chaty. Můžeš ji upravit nebo smazat.');
    const ta = el('textarea', 'set-input ps-pamet');
    ta.rows = 5;
    ta.placeholder = 'Zatím prázdná — agent si sem zapíše, co se o tobě a tvé práci dozví.';
    ta.disabled = true;
    IO.api('agenti', {akce: 'pamet', id: a.id}).then((r) => { ta.value = r.text || ''; ta.disabled = false; }, chyba);
    const ulozit = tl('Uložit paměť', 'ghost ps-mini', async () => {
      try { await IO.api('agenti', {akce: 'pamet-uloz', id: a.id, text: ta.value}); IO.toast('Paměť agenta je uložená.'); } catch (e) { chyba(e); }
    });
    s.append(ta, ulozit);
    return s;
  }

  /* ── editor ───────────────────────────────────────────────────────────── */

  function kresliEditor(a) {
    const novy = !(a && a.id);
    a = Object.assign({nazev: '', popis: '', ikona: '🤖', barva: BARVY[0], pokyny: '', styl: '', startery: [],
                       model: '', effort: '', rezim: '', slozka: '', napojeni: null, pamet: true,
                       samostatnost: novy ? 'bezne' : ''}, novy ? {tvar: 0} : {}, a || {});
    if (!a.samostatnost && novy) a.samostatnost = 'bezne';
    const box = vnitrek();
    box.replaceChildren();
    box.appendChild(tl('‹ ' + (novy ? 'Všichni agenti' : a.nazev), 'linkbtn ps-zpet', () => jdi(novy ? 'seznam' : 'detail', a.id)));
    box.appendChild(el('h1', 'ps-editor-h1', novy ? 'Nový agent' : 'Upravit agenta'));
    const f = el('form', 'ps-tvorba');
    f.setAttribute('autocomplete', 'off');
    box.appendChild(f);
    const krok = (nadpis) => {
      const k = el('section', 'ps-krok');
      k.appendChild(el('h2', null, nadpis));
      f.appendChild(k);
      return k;
    };
    const poleDo = (kam, popis, input, pozn) => {
      const l = el(/^(DIV|LABEL)$/.test(input.tagName) ? 'div' : 'label', 'ps-f');
      if (popis) l.appendChild(el('span', 'ps-f-popis', popis));
      l.appendChild(input);
      if (pozn) l.appendChild(el('small', 'ps-f-pozn', pozn));
      kam.appendChild(l);
      return input;
    };

    // Kdo to je
    const kdo = el('section', 'ps-krok ps-kdo');
    f.appendChild(kdo);
    const oblicej = el('div', 'ps-oblicej');
    const kdoPole = el('div', 'ps-kdo-pole');
    kdo.append(oblicej, kdoPole);
    const nazev = poleDo(kdoPole, 'Jméno', el('input', 'set-input'));
    nazev.value = a.nazev;
    nazev.required = true;
    nazev.maxLength = 60;
    nazev.placeholder = 'Třeba Účetní nebo Ranní přehled';
    let barva = a.barva;
    let podoba = tvarAgenta(a);
    const vzhled = el('div', 'ps-vzhled');
    const tvary = el('div', 'ps-tvary');
    TVARY.forEach((_, i) => {
      const b = el('button', 'ps-tvar-tl');
      b.type = 'button';
      b.setAttribute('aria-label', 'Podoba ' + (i + 1));
      b.onclick = () => { podoba = i; zmena(); };
      tvary.appendChild(b);
    });
    const barvy = el('div', 'ps-barvy');
    for (const c of BARVY) {
      const b = el('button', 'ps-barva');
      b.type = 'button';
      b.style.background = c;
      b.dataset.barva = c;
      b.setAttribute('aria-label', 'Barva ' + c);
      b.onclick = () => { barva = c; zmena(); };
      barvy.appendChild(b);
    }
    vzhled.append(tvary, barvy);
    kdoPole.appendChild(vzhled);

    // Co má dělat
    const kCo = krok('Co má dělat');
    const pokyny = poleDo(kCo, '', el('textarea', 'set-input ps-pokyny-vstup'));
    pokyny.setAttribute('aria-label', 'Co má dělat');
    pokyny.rows = novy ? 5 : 9;
    pokyny.value = a.pokyny;
    pokyny.placeholder = 'Napiš to vlastními slovy, jako novému kolegovi. Třeba: „Každé pondělí ráno projdi objednávky za minulý týden, ' +
      'napiš tržby, co se nejvíc prodávalo a co dochází.“';
    if (novy) {
      const radek = el('div', 'ps-f-tl');
      const go = tl('Doplnit za mě', 'ghost');
      const stav = el('span', 'ps-pozn', 'Z pár slov udělá jméno, podrobný úkol i čas. Všechno pak můžeš změnit.');
      radek.append(go, stav);
      kCo.appendChild(radek);
      go.onclick = async () => {
        if (!pokyny.value.trim()) { stav.textContent = 'Nejdřív napiš pár slov o tom, co má dělat.'; pokyny.focus(); return; }
        go.disabled = true;
        stav.textContent = 'Připravuju návrh, obvykle do půl minuty.';
        try {
          const r = await IO.api('agenti', {akce: 'navrh', popis: pokyny.value});
          if (!f.isConnected) return;           // mezitím odešel jinam
          const h = hodnoty();
          POHLED = {co: 'editor', id: '', navrh: {...r.navrh, nazev: h.nazev.trim() || r.navrh.nazev, barva: h.barva,
                                                  tvar: h.tvar, samostatnost: h.samostatnost}};
          kresli();
          IO.toast('Návrh je hotový, zkontroluj ho a vytvoř agenta.');
        } catch (e) {
          chyba(e);
          stav.textContent = '';
          go.disabled = false;
        }
      };
    }

    const volba = (kam, skupina, hodnota, nadpis, text, vybrana) => {
      const l = el('label', 'ps-volba');
      const r = el('input');
      r.type = 'radio';
      r.name = skupina;
      r.value = hodnota;
      r.checked = vybrana;
      const t = el('span');
      t.append(el('b', null, nadpis), el('small', null, text));
      l.append(r, t);
      kam.appendChild(l);
      return r;
    };

    // Kdy pracuje (u hotového agenta se plány mění v jeho detailu)
    let planSam = null;
    let planPp = null;
    if (novy) {
      const kKdy = krok('Kdy pracuje');
      const kdyBox = el('div', 'ps-volby dve');
      kKdy.appendChild(kdyBox);
      volba(kdyBox, 'kdy', 'napsat', 'Když mu napíšu', 'Čeká, až ho budeš potřebovat.', !a.plan);
      planSam = volba(kdyBox, 'kdy', 'sam', 'Sám v určený čas', 'Pustí se do práce i bez tebe a výsledek ti nechá.', !!a.plan);
      const planBox = el('div', 'ps-plan-pole');
      kKdy.appendChild(planBox);
      planPp = planPole(planBox, a.plan || {kdy: {typ: 'pracovni', cas: '08:00'}}, a);
      // Úkol už je napsaný nahoře; zvlášť se ukáže jen ten, který přišel s návrhem.
      planPp.zadani.closest('.ps-f').hidden = !(a.plan && a.plan.zadani);
      planPp.nazev.closest('.ps-f').hidden = true;      // jméno plánu = jméno agenta, přejmenuje se v detailu
      planPp.zadani.required = false;
      const planSync = () => { planBox.hidden = !planSam.checked; };
      kdyBox.addEventListener('change', planSync);
      planSync();
    }

    // Co smí sám
    const kSmi = krok('Co smí sám');
    const smiBox = el('div', 'ps-volby');
    kSmi.appendChild(smiBox);
    const smi = SAMOSTATNOST.map(([k, n, t]) => volba(smiBox, 'smi', k, n, t, a.samostatnost === k));
    const zamek = el('div', 'ps-pevne');
    zamek.innerHTML = '<svg class="ico"><use href="#i-lock"/></svg>';
    zamek.appendChild(el('span', null, PEVNE));
    kSmi.appendChild(zamek);

    const pokr = el('details', 'ps-pokrocile');
    pokr.appendChild(el('summary', null, 'Další nastavení'));
    f.appendChild(pokr);
    const pp = (popis, input, pozn) => {
      const l = el(/^(DIV|LABEL)$/.test(input.tagName) ? 'div' : 'label', 'ps-f');
      l.appendChild(el('span', 'ps-f-popis', popis));
      l.appendChild(input);
      if (pozn) l.appendChild(el('small', 'ps-f-pozn', pozn));
      pokr.appendChild(l);
      return input;
    };
    const vyber = (popis, moznosti, hodnota, pozn) => {
      const sel = pp(popis, el('select', 'set-input'), pozn);
      const m = moznosti.slice();
      if (hodnota && !m.some(([k]) => k === hodnota)) m.push([hodnota, hodnota]);
      for (const [k, t] of m) { const o = el('option', null, t); o.value = k; sel.appendChild(o); }
      sel.value = hodnota || '';
      return sel;
    };
    const popis = pp('Popis na kartě', el('input', 'set-input'), 'Jedna věta. Když ji necháš prázdnou, ukáže se začátek úkolu.');
    popis.value = a.popis;
    popis.maxLength = 300;
    const styl = vyber('Jak píše', STYLY, a.styl);
    const stBox = el('div', 'ps-startery-edit');
    const stVstupy = [];
    for (let i = 0; i < 6; i++) {
      const v = el('input', 'set-input');
      v.value = (a.startery || [])[i] || '';
      v.placeholder = i === 0 ? 'Třeba „Přelož tohle do angličtiny:“' : '';
      v.maxLength = 200;
      stVstupy.push(v);
      stBox.appendChild(v);
    }
    pp('Rychlé zprávy', stBox, 'Tlačítka u agenta. Končí-li dvojtečkou, jen se vloží do pole a dopíšeš zbytek.');
    const model = vyber('Model', MODELY, a.model);
    const effort = vyber('Důkladnost', EFFORTY, a.effort);
    const rezim = vyber('Technický režim oprávnění', REZIMY, a.rezim, 'Přebije volbu „Co smí sám“. Bypass jen po potvrzeném varování v nastavení Aladina.');
    const projekty = (IO.projekty() || []).filter((p) => p && p.path && !p.archived);
    const slozka = vyber('Složka', [['', 'Domovská složka (nebo složka, ze které chat otevřeš)']]
      .concat(projekty.map((p) => [p.path, p.label || p.name || p.path])), a.slozka,
      'Kde agent pracuje: tady čte a mění soubory.');
    const napBox = el('div', 'ps-napojeni');
    const vsechna = el('label', 'ps-den ps-check');
    const vsechnaCb = el('input');
    vsechnaCb.type = 'checkbox';
    vsechnaCb.checked = !Array.isArray(a.napojeni);
    vsechna.append(vsechnaCb, el('span', null, 'Všechna napojení'));
    napBox.appendChild(vsechna);
    const napSeznam = el('div', 'ps-nap-seznam');
    const napCb = {};
    for (const n of DATA.napojeni || []) {
      const l = el('label', 'ps-den');
      const c = el('input');
      c.type = 'checkbox';
      c.checked = Array.isArray(a.napojeni) ? a.napojeni.includes(n) : true;
      napCb[n] = c;
      l.append(c, el('span', null, n));
      napSeznam.appendChild(l);
    }
    napBox.appendChild(napSeznam);
    // GitHub jen do vybraných repozitářů (github-repa.js) — pro každý účet GitHubu.
    if (window.HubGithubRepa) {
      for (const n of (DATA.napojeni || []).filter((x) => /^github-/.test(x))) {
        const g = el('div', 'ps-gh-repa');
        g.appendChild(el('small', null, 'GitHub ' + n.replace(/^github-/, '') + ':'));
        g.appendChild(HubGithubRepa.agentPole(a.id || '', n));
        napBox.appendChild(g);
      }
    }
    const napSync = () => { napSeznam.hidden = vsechnaCb.checked; };
    vsechnaCb.onchange = napSync;
    napSync();
    pp('Napojení (MCP)', napBox, DATA.napojeni && DATA.napojeni.length
      ? 'Agent uvidí jen zaškrtnutá. Méně napojení = rychlejší a bezpečnější agent.'
      : 'Zatím žádná napojení — přidáš je v Nastavení → Napojení.');
    const pamet = el('label', 'ps-den ps-check');
    const pametCb = el('input');
    pametCb.type = 'checkbox';
    pametCb.checked = a.pamet !== false;
    pamet.append(pametCb, el('span', null, 'Vlastní paměť agenta'));
    pp('Paměť', pamet, 'Agent si zapisuje, co se dozví, a příště to ví. Hesla tam nikdy nepíše.');

    const tlac = el('div', 'ps-f-tl');
    const ok = tl(novy ? 'Vytvořit agenta' : 'Uložit', 'primary');
    ok.type = 'submit';
    const zkus = tl(novy ? 'Vytvořit a vyzkoušet' : 'Uložit a vyzkoušet', 'ghost');
    tlac.append(ok, zkus, tl('Zrušit', 'ghost', () => jdi(novy ? 'seznam' : 'detail', a.id)));
    f.appendChild(tlac);

    const hodnoty = () => ({
      id: a.id || '', nazev: nazev.value, popis: popis.value, ikona: a.ikona || '🤖', barva, tvar: podoba,
      samostatnost: (smi.find((r) => r.checked) || {}).value || '',
      pokyny: pokyny.value, styl: styl.value, startery: stVstupy.map((v) => v.value).filter((v) => v.trim()),
      model: model.value, effort: effort.value, rezim: rezim.value, slozka: slozka.value,
      napojeni: vsechnaCb.checked ? null : Object.keys(napCb).filter((n) => napCb[n].checked),
      pamet: pametCb.checked,
    });
    function zmena() {
      oblicej.replaceChildren(avatar({barva, tvar: podoba}, 'obri'));
      [...tvary.children].forEach((b, i) => {
        b.style.setProperty('--ps', barva);
        b.innerHTML = tvar({tvar: i});
        b.classList.toggle('on', i === podoba);
        b.setAttribute('aria-pressed', i === podoba);
      });
      for (const b of barvy.children) {
        b.classList.toggle('on', b.dataset.barva === barva);
        b.setAttribute('aria-pressed', b.dataset.barva === barva);
      }
    }
    zmena();

    async function uloz(vyzkouset) {
      ok.disabled = zkus.disabled = true;
      try {
        const r = await akce({akce: 'uloz', agent: hodnoty()});
        if (planSam && planSam.checked) {
          try {
            await akce({akce: 'plan-uloz', uloha: {...a.plan, ...planPp.hodnota(), nazev: planPp.nazev.value || r.agent.nazev,
                                                      zadani: planPp.zadani.value.trim() || 'Udělej teď svůj pravidelný úkol podle pokynů a napiš výsledek.',
                                                      postava: r.agent.id, zapnuto: true}});
          } catch (e) { chyba(e); }
        }
        IO.toast(novy ? 'Agent „' + r.agent.nazev + '“ je vytvořený.' : 'Uloženo.');
        if (vyzkouset) { novyChat(r.agent); return; }
        jdi('detail', r.agent.id);
      } catch (e) {
        chyba(e);
        ok.disabled = zkus.disabled = false;
      }
    }
    f.onsubmit = (ev) => { ev.preventDefault(); uloz(false); };
    zkus.onclick = () => { if (f.reportValidity()) uloz(true); };
    if (novy) nazev.focus();
  }

  /* ── chaty s agentem a zmínky ────────────────────────────────────────── */

  /* „Napsat“ agentovi: se zapnutou sekcí Agenti do jeho vlákna, jinak nový chat. */
  function napis(a, text) {
    const V = global.HubVlakno;
    if (!V || !V.zapnuto()) return novyChat(a, text);
    jdi('vlakno', a.id);
    V.send(a, text || '');
  }
  function novyChat(a, text) {
    skryj();
    IO.novyChat(a, text || '');
  }

  /* „@Jméno zbytek“ → {agent, zbytek} podle uložených agentů (delší jména dřív). */
  function najdiZminku(text) {
    const t = String(text || '');
    if (!t.startsWith('@') || !DATA.agenti.length) return null;
    const nizky = t.toLocaleLowerCase('cs');
    const list = DATA.agenti.slice().sort((x, y) => y.nazev.length - x.nazev.length);
    for (const a of list) {
      const j = '@' + a.nazev.toLocaleLowerCase('cs');
      if (nizky.startsWith(j) && (t.length === j.length || /\s|[,:]/.test(t[j.length]))) {
        return {agent: a, zbytek: t.slice(j.length).replace(/^[,:]?\s*/, '')};
      }
    }
    return null;
  }

  async function zminka(a, text, opts) {
    const r = await IO.api('agenti', {akce: 'zminka', id: a.id, text, prenosny: !!(opts && opts.prenosny)});
    return r.text;
  }

  /* Nápověda při psaní „@“ na začátku pole: seznam agentů, výběr doplní jméno. */
  function pripojNapovedu(input, opts) {
    if (!input || input.dataset.agNapoveda) return;
    input.dataset.agNapoveda = '1';
    let menu = null;
    let vybrany = 0;
    let moznosti = [];
    const zavri = () => { if (menu) { menu.remove(); menu = null; } };
    const vloz = (a) => {
      const zbytek = input.value.replace(/^@[^\s]*\s?/, '');
      input.value = '@' + a.nazev + ' ' + zbytek;
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
      input.dispatchEvent(new Event('input', {bubbles: true}));
      zavri();
      if (opts && opts.naVyber) opts.naVyber(a);
    };
    const kresliMenu = () => {
      if (!menu) {
        menu = el('div', 'ps-napoveda');
        document.body.appendChild(menu);
      }
      menu.replaceChildren(el('div', 'ps-napoveda-hlava', 'Přivolat agenta'));
      moznosti.forEach((a, i) => {
        const b = el('button', 'ps-napoveda-polozka' + (i === vybrany ? ' on' : ''));
        b.type = 'button';
        b.appendChild(avatar(a, 'mini'));
        const t = el('span', 'ps-sab-text');
        t.append(el('b', null, a.nazev), el('span', null, a.popis || ''));
        b.appendChild(t);
        b.onmousedown = (ev) => { ev.preventDefault(); vloz(a); };
        menu.appendChild(b);
      });
      const r = input.getBoundingClientRect();
      menu.style.left = Math.max(8, r.left) + 'px';
      menu.style.width = Math.min(360, Math.max(260, r.width)) + 'px';
      const vyska = menu.offsetHeight;
      menu.style.top = (r.top - vyska - 6 > 8 ? r.top - vyska - 6 : r.bottom + 6) + 'px';
    };
    input.addEventListener('input', () => {
      const m = /^@([^\s@]*)$/.exec(input.value.slice(0, input.selectionStart || 0));
      // „@/…“ a „@~/…“ je cesta na disk (soubory v kontextu, kontext.js), ne agent.
      if (!m || !DATA.agenti.length || /^[\/~]/.test(m[1])) return zavri();
      const q = fold(m[1]);
      moznosti = DATA.agenti.filter((a) => fold(a.nazev).startsWith(q) || fold(a.nazev).includes(q)).slice(0, 8);
      if (!moznosti.length) return zavri();
      vybrany = Math.min(vybrany, moznosti.length - 1);
      kresliMenu();
    });
    input.addEventListener('keydown', (ev) => {
      if (!menu) return;
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        vybrany = (vybrany + (ev.key === 'ArrowDown' ? 1 : -1) + moznosti.length) % moznosti.length;
        kresliMenu();
      } else if (ev.key === 'Enter' || ev.key === 'Tab') {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        vloz(moznosti[vybrany]);
      } else if (ev.key === 'Escape') {
        ev.stopImmediatePropagation();
        zavri();
      }
    }, true);
    input.addEventListener('blur', () => setTimeout(zavri, 120));
  }

  global.HubPostavy = {
    ukaz, skryj, videt, nacti, najdiZminku, zminka, pripojNapovedu, avatar, tvar,
    seznam: () => DATA.agenti,
    agent, stavAgenta, data: () => DATA, pohled: () => POHLED,
    /* Kdy agent podle plánu začne příště (0 = plán nemá). */
    dalsi: (id) => Math.min(...planyAgenta(id).filter((u) => u.zapnuto !== false && u.dalsi).map((u) => u.dalsi), Infinity),
    /* Agent chatu (seznam chatů v hub.js ukáže jeho ikonu místo běžné). */
    proChat: (chat) => (chat && DATA.chaty[chat] ? agent(DATA.chaty[chat]) : null),
    /* Nový chat agenta známý dřív, než se seznam znovu načte ze serveru. */
    znamyChat: (chat, id) => { if (chat && id) DATA.chaty[chat] = id; },
    init: (io) => { IO = io; return nacti(); },
    obnov: async () => { await nacti(); kresli(); },
  };
})(window);
