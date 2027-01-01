/* Nastavení — jedna věc na jednom místě.
 *
 * Vlevo jsou stránky podle toho, co člověk hledá (jak to vypadá, jak se
 * chatuje, co Aladin umí, co dělá počítač). Dlouhé a málo potřebné věci mají
 * podstránku (`PODSTRANKY`, cesta „data/zaloha“), do které vede řádek se
 * šipkou. Na stránce jsou karty s řádky: vlevo název a věta, vpravo ovládání.
 *
 * Hledání (`VOLBY`) najde konkrétní volbu a skočí na ni. Kdo sem odkazuje
 * starým jménem sekce (`tab: 'zaloha'`), dostane se správně přes `STARE`.
 */
'use strict';

(function (global) {

  let io = null;
  let state = null;
  let root = null;
  let mobCtenar = false;   // úzké okno: místo záložek seznam sekcí, po výběru jen sekce a šipka zpět
  let active = 'ucet';     // stránka
  let pod = '';            // její podstránka
  let skoc = '';           // název řádku, na který se má po vykreslení skočit (hledání)
  let varovani = {};       // stránka → co na ní chce pozornost (tečka v menu)

  // Jména sekcí z verzí do 2.202 — odkazují na ně tipy, průvodce i starší kód.
  const STARE = {prehled: 'ucet', napojeni: 'rozsireni', pluginy: 'rozsireni', taby: 'vzhled', panel: 'vzhled',
                 projekty: 'pocitac', pamet: 'osobni', synchronizace: 'data', zaloha: 'data/zaloha',
                 naplanovane: 'agenti', stazeni: 'aladin/stazeni', pruvodce: 'aladin/napoveda',
                 aktualizace: 'aladin', logy: 'aladin/logy', ostatni: 'aladin', predplatne: 'ucet'};
  // Záloha je na počítači u počítače (ukládá to, co je v něm), v prostoru u dat serveru.
  function cil(cesta) {
    // Předplatné Claude: v počítači platí pro počítač (AI modely), v prostoru je u účtu.
    if (cesta === 'predplatne' && !naServeru()) return 'agenti';
    const c = String(STARE[cesta] || cesta || '');
    return c === 'data/zaloha' && !naServeru() ? 'pocitac/zaloha' : c;
  }
  function jdiNa(cesta) {
    const [a, b] = cil(cesta).split('/');
    if (!SECTIONS.some(([id]) => id === a)) return false;
    active = a;
    pod = b && PODSTRANKY[a + '/' + b] ? b : '';
    return true;
  }

  // [id, název, ikona, obsah, komu, skupina]. Komu: `server` = jen v prostoru
  // na serveru, `admin` = jeho správce, `tym` = v prostoru, ale ne pro účet
  // z veřejné registrace (do firem a k botovi nepatří).
  // Hlavní dělení je Server × Počítač (`kde`), stejné jako ve Statistikách.
  const SECTIONS = [
    ['ucet',       'Účet',                'i-user',   () => ucet(), '', ''],
    ['vzhled',     'Vzhled',              'i-sun',    () => vzhled(), '', ''],
    ['chat',       'Chat',                'i-compose',   () => chat(), '', ''],
    ['osobni',     'Odpovědi a paměť',    'i-star',   () => osobni(), '', ''],
    ['hlas',       'Hlas',                'i-mic',    () => hlas(), '', ''],
    ['upozorneni', 'Oznámení',            'i-bell',   () => upozorneni(), '', ''],
    ['agenti',     'AI modely',           'i-agent',   () => agenti(), '', ''],
    ['rozsireni',  'Napojení a pluginy',  'i-hub',    () => napojeniStranka(), '', ''],
    ['pocitac',    'Tento počítač',             'i-laptop', () => pocitac(), '', ''],
    ['data',       'Data a synchronizace', 'i-refresh', () => data(), '', ''],
    ['uloziste',   'Úložiště',            'i-disk',   () => HubUloziste.uloziste({...io, zavrit: close}), 'server', ''],
    ['aladin',     'O Aladinovi',         'i-bulb',   () => oAladinovi(), '', ''],
    ['firmy',      'Firmy',               'i-folder', () => firmy(), 'tym', 'Firma a správa'],
    ['whatsapp',   'WhatsApp bot',        'i-phone',  () => whatsapp(), 'tym', 'Firma a správa'],
    ['clenove',    'Členové',             'i-user',   () => ucet('clenove'), 'admin', 'Firma a správa'],
    ['posta',      'E-mail serveru',      'i-mail',   () => ucet('posta'), 'admin', 'Firma a správa'],
    ['weby',       'Weby lidí',           'i-globe',  () => ucet('weby'), 'admin', 'Firma a správa'],
    ['oznameni',   'Zprávy lidem',        'i-bell',   () => HubUloziste.oznameni(io), 'admin', 'Firma a správa'],
  ];
  /* Čeho se stránka týká: v appce na počítači je u serveru účet a data na něm, zbytek
     platí pro počítač. V prostoru platí všechno pro server kromě stránky s počítačem. */
  const kde = (id) => (naServeru() ? (id === 'pocitac' ? 'pc' : 'server')
                                   : (id === 'ucet' || id === 'data' ? 'server' : 'pc'));
  const KDE = {server: ['Server', 'i-hub'], pc: ['Počítač', 'i-laptop']};
  const jmenoStranky = ([id, label]) => (id === 'pocitac' && naServeru() ? 'Tvůj počítač' : label);
  const PODSTRANKY = {
    'vzhled/tabule': () => tabule(),
    'vzhled/menu': () => menuAplikace(),
    'pocitac/programy': () => global.HubVybava.sekce({...io, state}),
    'pocitac/zaloha': () => zaloha(),
    'data/zaloha': () => zaloha(),
    'aladin/stazeni': () => stazeni(),
    'aladin/napoveda': () => pruvodce(),
    'aladin/chyby': () => verxee(),
    'aladin/logy': () => logy(),
  };

  /* Co jde v Nastavení najít: [název řádku, cesta, další slova, komu].
     Název musí sedět s řádkem na stránce — hledání na něj skočí. Komu:
     `pc` jen na počítači, `server` jen v prostoru, `dev` ve vývojářském režimu. */
  const VOLBY = [
    ['Profilovka', 'ucet', 'fotka obrázek avatar', 'server'],
    ['Profilovka', 'pocitac', 'fotka obrázek avatar', 'pc'],
    ['Jméno', 'pocitac', 'přezdívka pozdrav', 'pc'],
    ['Předplatné Claude', 'ucet', 'max pro přepnout účet přihlásit claude.ai limit předplatné serveru moje osobní', 'server'],
    ['Předplatné Claude', 'agenti', 'max pro přepnout účet přihlásit claude.ai limit', 'pc'],
    ['Předplatné v prostoru na serveru', 'ucet', 'claude max pro', 'pc'],
    ['Servery', 'ucet', 'přihlášení heslo brána prostor odhlásit', 'pc'],
    ['Zabezpečení', 'ucet', 'heslo 2fa dvoufázové ověření passkey kód', 'server'],
    ['Přístup', 'ucet', 'pozvat kolega sdílet prostor', 'server'],
    ['Motiv', 'vzhled', 'téma skin barvy kontejnery'],
    ['Režim', 'vzhled', 'tmavý světlý dark light noční'],
    ['Barva zvýraznění', 'vzhled', 'akcent'],
    ['Písmo odpovědí', 'vzhled', 'font patkové'],
    ['Velikost textu', 'vzhled', 'větší menší písmo'],
    ['Šířka konverzace', 'vzhled', 'široká úzká'],
    ['Přiblížení', 'vzhled', 'zoom zvětšit procenta'],
    ['Rozložení okna', 'vzhled', 'přesunout bloky kontejnery sloupce lišta velikost'],
    ['Panel vpravo', 'vzhled', 'průběh rychlé akce stopky sekce'],
    ['Agenti v panelu vlevo', 'vzhled', 'sekce vlákno agent'],
    ['Projekty v panelu vlevo', 'vzhled', 'klienti menu'],
    ['Animace', 'vzhled', 'pohyb skřítci'],
    ['Úsporný režim', 'vzhled', 'pomalý slabý počítač výkon'],
    ['Tabule', 'vzhled/tabule', 'kreslení barvy'],
    ['Věta pod pozdravem', 'chat', 'úvod úvodní obrazovka'],
    ['Rychlé zprávy', 'chat', 'šablony tlačítka úvod'],
    ['Diktování', 'chat', 'mikrofon tlačítko'],
    ['Ukazatel kontextu', 'chat', 'kolik zabírá'],
    ['Stavový řádek', 'chat', 'větev cena čas model'],
    ['Zhustit dlouhý chat', 'chat', 'compact kontext automatické zhuštění'],
    ['Uspat nečinný chat', 'chat', 'paměť ram'],
    ['Režim bez ptaní', 'chat', 'bypass oprávnění povolení', 'dev'],
    ['O mně', 'osobni', 'instrukce pokyny kdo jsem system prompt'],
    ['Oslovení', 'osobni', 'tykat vykat'],
    ['Délka odpovědí', 'osobni', 'stručně podrobně'],
    ['Jazyk odpovědí', 'osobni', 'česky anglicky'],
    ['Ukládat do paměti samo', 'osobni', 'obsidian poznámky vzpomínky'],
    ['Složka s pamětí', 'osobni', 'obsidian vault přesunout git záloha', 'dev'],
    ['Číst nové odpovědi nahlas', 'hlas', 'předčítání elevenlabs hlas'],
    ['Systémová oznámení', 'upozorneni', 'push notifikace'],
    ['Zvuk', 'upozorneni', 'pípnout tón ztlumit'],
    ['Nové chaty', 'agenti', 'gemini claude výchozí agent codex'],
    ['Pomocníci Clauda', 'agenti', 'spolupráce modelů gemini jev codex ollama'],
    ['Napojení ze serveru', 'rozsireni', 'todoist github ecomail mcp', 'pc'],
    ['Spouštět napojení až při použití', 'rozsireni', 'mcp paměť ram', 'pc'],
    ['Google, GitHub a další služby', 'rozsireni', 'mcp účet gmail kalendář disk napojit skilly pluginy market'],
    ['Nechat běžet na pozadí', 'pocitac', 'zavřít okno', 'pc'],
    ['Ikonka v liště', 'pocitac', 'tray', 'pc'],
    ['Widget na ploše', 'pocitac', 'okénko plocha rychlý nový chat', 'pc'],
    ['Aladin na ploše', 'pocitac', 'maskot džin', 'pc'],
    ['Nenechat počítač usnout', 'pocitac', 'spánek víko neuspávat', 'pc'],
    ['Hlídat baterii', 'pocitac', 'baterie nabíječka slabá', 'pc'],
    ['Složky s projekty', 'pocitac', 'cesta přidat', 'pc'],
    ['Programy v počítači', 'pocitac/programy', 'git node claude code instalace chybí', 'pc'],
    ['Claude ze serveru na tomhle počítači', 'pocitac', 'přístup soubory souhlas', 'pc'],
    ['Ukončit Aladina', 'pocitac', 'vypnout zavřít appku', 'pc'],
    ['Synchronizace', 'data', 'nastavení přes server telefon'],
    ['Chaty na serveru', 'data', 'kopírovat zrcadlo telefon', 'pc'],
    ['Záloha a přenos', 'data/zaloha', 'export import zip nový počítač'],
    ['Verze a aktualizace', 'aladin', 'update nová verze'],
    ['Aplikace ke stažení', 'aladin/stazeni', 'windows mac linux android iphone telefon rozšíření chrome'],
    ['Nápověda a tipy', 'aladin/napoveda', 'průvodce prohlídka návod rozbor'],
    ['Vývojářský režim', 'aladin', 'pokročilé terminál git'],
    ['Hlášení chyb', 'aladin/chyby', 'pendulum návrh ticket klíč', 'dev'],
    ['Logy', 'aladin/logy', 'chyby ladění', 'dev'],
  ];

  let navHledat = '';
  const bezDiak = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  /* Hledací pole, do kterého prohlížeč nesmí nic doplňovat. Samotné
     autocomplete="off" Chrome u polí, která považuje za přihlášení, přeskočí;
     jméno, pod kterým nic uložené není, mu nenechá co nabídnout. */
  function bezDoplnovani(input) {
    input.autocomplete = 'off';
    input.name = 'hub-hledat-' + Math.random().toString(36).slice(2, 8);
    input.spellcheck = false;
    input.setAttribute('autocapitalize', 'off');
    input.setAttribute('autocorrect', 'off');
    input.setAttribute('data-1p-ignore', '');
    input.setAttribute('data-lpignore', 'true');
    input.setAttribute('data-form-type', 'other');
  }

  function stazeni() {
    const box = section('Aplikace ke stažení', 'Do počítače, do telefonu a vedle každé stránky v prohlížeči.');
    box.appendChild(global.HubStazeni.panel({state, toast: io.toast}));
    return box;
  }

  function pruvodce() {
    const box = section('Nápověda a tipy');
    const spust = (akce) => { const b = el('button', 'btn ghost', 'Spustit'); b.type = 'button'; b.onclick = akce; return b; };
    box.appendChild(skupina('', [
      radek('Prohlídka Aladina', 'Krátce ukáže, co kde je.', spust(() => { close(); setTimeout(() => global.HubProhlidka && global.HubProhlidka.start(), 150); })),
      radek('Úvodní nastavení', 'Průvodce, kterým jsi začínal.', spust(() => { close(); global.HubOnboarding.open({...io, state, prostor: naServeru()}); })),
    ]));
    // Tipy pro tebe a rozbor používání (tipy.js, hub/tipy.py).
    if (global.HubTipy) box.appendChild(global.HubTipy.sekce({zavrit: close}));
    return box;
  }

  /* ── stavební díly stránek ─────────────────────────────────────────────── */

  /* Karta s řádky; nadpis a věta jsou nad ní. Prázdné (null) řádky se vynechají. */
  function skupina(nadpis, radky, pozn) {
    const sk = el('div', 'ns-sk');
    if (nadpis) sk.appendChild(el('div', 'ns-nadpis', nadpis));
    if (pozn) sk.appendChild(el('div', 'ns-pozn', pozn));
    const karta = el('div', 'ns-karta');
    for (const r of radky) if (r) karta.appendChild(r);
    if (!karta.childElementCount) sk.hidden = true;
    sk.appendChild(karta);
    return sk;
  }
  /* Hotový blok odjinud (nadpis + obsah) jako karta: nadpis se vytáhne nad ni. */
  function blok(uzel, nadpis) {
    const t = uzel.querySelector('.set-title');
    if (t) t.remove();
    uzel.classList.add('ns-blok');
    return skupina(nadpis || (t && t.textContent) || '', [uzel]);
  }
  function vypinac(zapnuto, zmena, popisek) {
    const c = el('input', 'ns-sw');
    c.type = 'checkbox';
    c.setAttribute('role', 'switch');
    if (popisek) c.setAttribute('aria-label', popisek);
    c.checked = !!zapnuto;
    c.onchange = () => zmena(c.checked, c);
    return c;
  }
  /* Řádek s vypínačem — klik kamkoli do řádku přepíná. */
  function prep(nazev, popis, zapnuto, zmena) {
    const r = el('label', 'set-row');
    const l = el('div', 'set-row-text');
    l.appendChild(el('div', 'set-row-name', nazev));
    if (popis) l.appendChild(el('div', 'set-row-desc', popis));
    r.append(l, vypinac(zapnuto, zmena));
    return r;
  }
  /* Řádek vedoucí do podstránky (nebo kamkoli přes `akce`). */
  function odkaz(nazev, popis, kam, hodnota) {
    const r = el('button', 'set-row ns-odkaz');
    r.type = 'button';
    const l = el('span', 'set-row-text');
    l.appendChild(el('span', 'set-row-name', nazev));
    if (popis) l.appendChild(el('span', 'set-row-desc', popis));
    const v = el('span', 'ns-hodnota', hodnota || '');
    r.append(l, v);
    r.insertAdjacentHTML('beforeend', '<svg class="ico ns-sipka"><use href="#i-back"/></svg>');
    r.onclick = typeof kam === 'function' ? kam : () => { jdiNa(kam); render(); nahoru(); };
    r.hodnota = v;
    return r;
  }
  const nahoru = () => { const p = root && root.querySelector('.set-panel'); if (p) p.scrollTop = 0; };
  /* Uloží bez překreslení stránky (vypínač nepřijde o zaměření). */
  async function ulozTise(updates) {
    if (state.config) Object.assign(state.config, updates);
    try {
      await io.api('config', updates);
      await io.refreshState();
      state = await io.api('state');
    } catch (err) {
      io.toast('Nepovedlo se uložit: ' + (err && err.message || 'hub neodpovídá, zkus to za chvíli.'));
      if (root) render();
    }
  }
  const naServeru = () => !!(state && state.config && state.config.gateway_user);

  function section(title, note) {
    const box = el('div', 'set-sec');
    box.appendChild(el('div', 'set-title', title));
    if (note) box.appendChild(el('div', 'set-note', note));
    return box;
  }

  /* Co chce pozornost: tečka u stránky v menu. Každý zdroj se doplní sám,
     pomalý ostatní nebrzdí. Dřív na to byla zvláštní stránka Přehled. */
  function zjistiVarovani() {
    varovani = {};
    const dej = (kde, text) => { if (root) { varovani[kde] = text; tecky(); } };
    io.api('claude-ucet').then(({account: a}) => { if (!a || !a.email) dej(cil('predplatne'), 'Aladin není přihlášený ke Claudovi'); }).catch(() => {});
    if (!naServeru()) {
      io.api('pocitac').then((p) => {
        if (p.server && p.access !== 'off' && p.state !== 'online') dej('pocitac', p.note || 'Spojení se serverem se nedaří');
      }).catch(() => {});
      io.api('update-status').then((st) => {
        if (st.result && st.result.ok === false) dej('aladin', st.result.detail || 'Poslední aktualizace se nepovedla');
      }).catch(() => {});
    }
    const U = global.HubUpozorneni;
    if (U && U.umiSystem() && U.nastaveni().system && U.povoleni() !== 'granted') dej('upozorneni', 'Systémová oznámení nejsou povolená');
    io.api('hlas-eleven').then((n) => {
      if (n.ok === false && n.connected) dej('hlas', n.error || 'ElevenLabs neodpovídá');
    }).catch(() => {});
  }
  function tecky() {
    for (const b of root.querySelectorAll('.set-tab')) {
      const t = varovani[b.dataset.id];
      b.classList.toggle('ns-varuje', !!t);
      if (t) b.title = t; else b.removeAttribute('title');
    }
  }

  async function open(opts) {
    io = opts;
    state = opts.state;
    navHledat = '';
    skoc = '';
    pod = '';
    let posledni = '';
    try { posledni = localStorage.getItem('hub-set-tab') || ''; } catch (_) { /* soukromé okno */ }
    // Otevřeno rovnou na stránku (Stažení z menu…): na úzkém okně hned ta stránka, ne seznam.
    // „Spravovat předplatná“ (predplatne.js) míří na Účet; v počítači je předplatné jinde.
    const tab = opts.oPredplatnem && opts.tab === 'ucet' ? 'predplatne' : opts.tab;
    if (tab && jdiNa(tab)) mobCtenar = true;
    else jdiNa(posledni);
    root = el('div', 'onb set-modal okno-velke');
    root.innerHTML = `
      <div class="onb-box">
        <div class="onb-head">
          <span class="onb-mark"></span>
          <div>
            <div class="onb-title">Nastavení</div>
            <div class="onb-sub"></div>
          </div>
          <span class="spacer"></span>
          <button class="set-x" title="Zavřít (Esc)" aria-label="Zavřít">×</button>
        </div>
        <div class="onb-body set-body">
          <nav class="set-nav"></nav>
          <div class="set-panel"></div>
        </div>
      </div>`;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '17 25 1220 1220');
    svg.setAttribute('width', '34');
    svg.setAttribute('height', '34');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', '#i-aladin');
    svg.appendChild(use);
    root.querySelector('.onb-mark').appendChild(svg);
    root.querySelector('.onb-sub').textContent = 'Verze ' + state.version.version;
    root.querySelector('.set-x').onclick = close;
    document.addEventListener('keydown', naEsc);
    // Zavřít jen klikem, který na pozadí i začal: výběr textu tažením ven
    // z okna končí puštěním tlačítka na pozadí a prohlížeč to hlásí jako klik.
    let downOutside = false;
    root.addEventListener('pointerdown', (ev) => { downOutside = ev.target === root; });
    root.addEventListener('click', (ev) => { if (ev.target === root && downOutside) close(); });
    document.body.appendChild(root);
    render();
    zjistiVarovani();
  }

  const ROLE_CLENA = [['user', 'Člen'], ['spravce', 'Správce'], ['admin', 'Administrátor']];
  const TYPY_CLENA = [['interni', 'Interní'], ['externi', 'Externí']];
  const POPIS_ROLE = {user: 'Pracuje ve svém prostoru.',
    spravce: 'Vidí statistiky všech, nic nespravuje.',
    admin: 'Spravuje členy a předplatná všech a vidí statistiky. Účty na cizí předplatné nepřipojuje.'};
  const POPIS_EXTERNI = 'Externí je oddělený od týmu: nevidí lidi ani firemní poznámky.';
  const vyber_ = (popis, volby) => {
    const sel = el('select', 'set-input');
    sel.setAttribute('aria-label', popis);
    for (const [v, t] of volby) {
      const o = el('option', null, t);
      o.value = v;
      sel.appendChild(o);
    }
    return sel;
  };
  const roleSlovy = (c) => c.majitel ? 'hlavní administrátor' : c.role === 'admin' ? 'administrátor'
    : c.statistiky ? 'správce' : c.verejny ? 'člen · externí' : 'člen · interní';

  /* Sekce, které se teď mají ukazovat.
   *
   * Filtruje se až při kreslení, ne jednou při načtení: režim se přepíná
   * v nastavení samotném a panel se musí překreslit hned, ne po restartu. */
  function visibleSections() {
    const u = (state && state.config && state.config.gateway_user) || null;
    const admin = !!(u && u.role === 'admin') && !state.guest;
    return SECTIONS.filter(([, , , , komu]) => !komu || (komu === 'server' && !!u) || (komu === 'admin' && admin)
                                               || (komu === 'tym' && !!u && !u.verejny));
  }

  // Pro pokročilé (config.dev_mode) — jinak jednoduchý režim bez techniky.
  const advanced = () => !!(state && state.config && state.config.dev_mode);

  function render() {
    const nav = root.querySelector('.set-nav');
    const panel = root.querySelector('.set-panel');
    const shown = visibleSections();
    if (!shown.some(([id]) => id === active)) { active = shown[0][0]; pod = ''; }

    // Hledací pole zůstává (nepřijde o kurzor), překresluje se jen seznam pod ním.
    if (!nav.querySelector('.set-search')) {
      const hledej = el('input', 'set-search');
      hledej.type = 'search';
      hledej.placeholder = 'Hledat v nastavení';
      hledej.setAttribute('aria-label', 'Hledat v nastavení');
      bezDoplnovani(hledej);
      // Chrome bere pole mimo <form> jako jeden formulář s heslem ze stránky Účet
      // a cpe do něj e-mail. Vlastní formulář ho od přihlášení oddělí.
      const hledejForm = el('form', 'set-search-form');
      hledejForm.setAttribute('autocomplete', 'off');
      hledejForm.setAttribute('role', 'search');
      hledejForm.onsubmit = (ev) => {
        ev.preventDefault();
        const prvni = nav.querySelector('.ns-nalez, .set-tab');
        if (navHledat.trim() && prvni) prvni.click();
      };
      hledejForm.appendChild(hledej);
      nav.append(hledejForm, el('div', 'ns-seznam'));
      hledej.oninput = () => {
        // Firefox: Escape closes settings first (root = null), then clears the
        // type=search field and fires `input` on the detached field.
        if (!root) return;
        navHledat = hledej.value;
        menu(shown);
      };
    }
    menu(shown);

    const drzi = panel.dataset.cesta === active + '/' + pod ? panel.scrollTop : 0;
    panel.dataset.cesta = active + '/' + pod;
    panel.textContent = '';
    root.classList.toggle('set-reading', mobCtenar);
    root.classList.toggle('ns-pod', !!pod);
    const stranka = shown.find(([id]) => id === active);
    const zpet = el('button', 'set-back');
    zpet.type = 'button';
    zpet.innerHTML = '<svg class="ico"><use href="#i-back"/></svg><span></span>';
    zpet.querySelector('span').textContent = pod ? jmenoStranky(stranka) : 'Nastavení';
    zpet.onclick = () => {
      if (pod) pod = ''; else mobCtenar = false;
      render();
      nahoru();
    };
    const obal = el('div', 'ns-stranka ns-' + active);
    obal.append(zpet, pod ? PODSTRANKY[active + '/' + pod]() : stranka[3]());
    const nadpis = obal.querySelector('.set-title');
    if (nadpis) nadpis.classList.add('ns-h1');
    // Nahoře, čeho se stránka týká — na telefonu a po hledání není menu vidět.
    const stitek = el('div', 'ns-kde');
    stitek.innerHTML = '<svg class="ico"><use href="#' + KDE[kde(active)][1] + '"/></svg><span></span>';
    stitek.querySelector('span').textContent = active === 'upozorneni' ? 'Tohle zařízení' : KDE[kde(active)][0];
    zpet.after(stitek);
    panel.appendChild(obal);
    panel.scrollTop = drzi;
    if (skoc) doskoc(panel, skoc);
    skoc = '';
  }

  function otevriStranku(cesta, nazev) {
    jdiNa(cesta);
    mobCtenar = true;
    skoc = nazev || '';
    try { localStorage.setItem('hub-set-tab', active); } catch (_) { /* soukromé okno */ }
    render();
    if (!nazev) nahoru();
  }

  /* Seznam stránek, při hledání nálezy: nejdřív konkrétní volby, pak stránky. */
  function menu(shown) {
    const seznam = root.querySelector('.ns-seznam');
    seznam.textContent = '';
    const q = bezDiak(navHledat.trim());
    if (q) {
      const slova = q.split(/\s+/);
      const sedi = (t) => { const b = bezDiak(t); return slova.every((w) => b.includes(w)); };
      const smi = (komu) => (komu !== 'pc' || !naServeru()) && (komu !== 'server' || naServeru()) && (komu !== 'dev' || advanced());
      const jmeno = (cesta) => {
        const s = SECTIONS.find(([id]) => id === cil(cesta).split('/')[0]);
        return s ? KDE[kde(s[0])][0] + ' · ' + jmenoStranky(s) : '';
      };
      const volby = VOLBY.filter(([n, , k, komu]) => smi(komu) && sedi(n + ' ' + k));
      volby.sort((a, b) => sedi(b[0]) - sedi(a[0]));
      for (const [n, cesta] of volby.slice(0, 12)) {
        const b = el('button', 'ns-nalez');
        b.type = 'button';
        b.append(el('span', null, n), el('small', null, jmeno(cesta)));
        b.onclick = () => otevriStranku(cesta, n);
        seznam.appendChild(b);
      }
      const stranky = shown.filter((s) => sedi(jmenoStranky(s)));
      for (const s of stranky) seznam.appendChild(tlacitkoStranky(s));
      if (!volby.length && !stranky.length) seznam.appendChild(el('div', 'ns-nic', 'Nic takového tu není.'));
      return;
    }
    for (const misto of ['server', 'pc']) {
      // Prostor otevřený jen v prohlížeči, bez počítače: skupina Počítač by byla prázdná.
      // Stránka zůstává dostupná hledáním a odkazem.
      if (misto === 'pc' && naServeru() && active !== 'pocitac' && !HubPocitac.jePocitac()) continue;
      const stranky = shown.filter(([id]) => kde(id) === misto);
      if (!stranky.length) continue;
      const nadpis = el('div', 'ns-misto');
      nadpis.innerHTML = '<svg class="ico"><use href="#' + KDE[misto][1] + '"/></svg><span></span>';
      nadpis.querySelector('span').textContent = KDE[misto][0];
      seznam.appendChild(nadpis);
      let skupinaMenu = '';
      for (const s of stranky) {
        if (s[5] !== skupinaMenu) { seznam.appendChild(el('div', 'set-group', s[5])); skupinaMenu = s[5]; }
        seznam.appendChild(tlacitkoStranky(s));
      }
    }
    tecky();
  }
  function tlacitkoStranky(s) {
    const [id, , ico] = s;
    const b = el('button', 'set-tab' + (id === active ? ' on' : ''));
    b.type = 'button';
    b.dataset.id = id;
    if (id === active) b.setAttribute('aria-current', 'page');
    b.innerHTML = '<svg class="ico"><use href="#' + (document.getElementById(ico) ? ico : 'i-gear') + '"/></svg><span></span>';
    b.querySelector('span').textContent = jmenoStranky(s);
    b.onclick = () => otevriStranku(id);
    return b;
  }
  /* Skok na nalezenou volbu; bloky se doplňují až po odpovědi serveru, tak chvíli čeká. */
  function doskoc(panel, nazev) {
    let zbyva = 12;
    const hledam = panel.dataset.cesta;
    const zkus = () => {
      if (!root || panel.dataset.cesta !== hledam) return;
      const n = bezDiak(nazev);
      const cil = [...panel.querySelectorAll('.set-row-name, .ns-nadpis, .prz-f-popis, .pf-text strong')]
        .find((x) => bezDiak(x.textContent).startsWith(n));
      if (!cil) { if (zbyva-- > 0) setTimeout(zkus, 200); return; }
      const r = cil.closest('.set-row, .prz-f, .pf-nastaveni') || cil.closest('.ns-sk') || cil;
      r.scrollIntoView({block: 'center'});
      r.classList.add('ns-tady');
      setTimeout(() => r.classList.remove('ns-tady'), 1800);
    };
    zkus();
  }

  /* WhatsApp firmy (gateway/whatsapp.py, wa_provoz.py): každý si ověří své číslo
     kódem; generál firmy spáruje číslo bota (QR), nastaví volby, skupiny a
     blokace. Rozhoduje brána — tady se jen kreslí a posílá. */
  function telefonUctu(cislo, poUlozeni) {
    const box = el('div');
    const row = el('div', 'set-row');
    const tel = el('input', 'set-input');
    tel.placeholder = 'Telefonní číslo, např. +420 777 123 456';
    tel.value = cislo ? '+' + cislo : '';
    const b = el('button', 'btn primary', 'Uložit');
    b.onclick = async () => {
      const r = await fetch('/gw/whatsapp', {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
        body: JSON.stringify({akce: 'muj-telefon', telefon: tel.value.trim()}),
      });
      const data = await r.json().catch(() => ({}));
      io.toast(r.ok ? 'Číslo je uložené.' : data.error || 'Server teď neodpovídá, zkus to za chvíli.');
      if (r.ok && poUlozeni) await poUlozeni();
    };
    row.append(tel, b);
    box.append(row, el('div', 'set-note',
      'Podle čísla tě bot na WhatsAppu pozná a odpoví ti i z Obsidianu, který smíš vidět, soukromě i ve skupině. ' +
      'Zkontroluj ho: kdo to číslo drží, dostane totéž.'));
    return box;
  }

  function whatsapp() {
    const box = section('WhatsApp',
      'Firma má jedno číslo bota. Na nové číslo nebo skupinu se nejdřív zeptá generála firmy, odpoví se jen ano nebo ne. ' +
      'Ve skupině reaguje na označení i na jméno (Aladine, AI…). Bere práva od toho, kdo se ptá: jeho Obsidian ' +
      'a skupiny, kde je. Co ví jen někdo jiný z chatu, pošle až po jeho „ano“.');
    const body = el('div');
    box.appendChild(body);
    const gw = async (payload) => {
      const r = await fetch('/gw/whatsapp', payload === undefined ? {credentials: 'same-origin'} : {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
      return data;
    };
    const run = async (payload, done) => {
      try {
        const out = await gw(payload);
        if (done) io.toast(done);
        await kresli();
        return out;
      } catch (e) { io.toast(e.message); return null; }
    };
    const input = (placeholder) => {
      const i = el('input', 'set-input');
      i.placeholder = placeholder;
      return i;
    };
    const check = (text, value, onchange) => {
      const row = el('label', 'set-row');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.checked = !!value;
      cb.onchange = () => onchange(cb.checked);
      row.append(cb, el('span', null, text));
      return row;
    };
    let timer = null;
    function moje(d) {
      const sec = el('div');
      sec.appendChild(el('div', 'set-title', 'Moje číslo'));
      const m = d.moje || {};
      sec.appendChild(telefonUctu(m.telefon, kresli));
      return sec;
    }

    function firma(slug, p) {
      const sec = el('div', 'firmy-firma');
      sec.appendChild(el('div', 'set-title', p.firma + ' — číslo bota'));
      const c = p.cislo;
      const st = p.stav || {};
      if (!c) {
        const row = el('div', 'set-row');
        const tel = input('Číslo bota (samostatná SIM / eSIM)');
        const b = el('button', 'btn primary', 'Zapsat číslo');
        b.onclick = () => run({akce: 'cislo', firma: slug, telefon: tel.value.trim()}, 'Číslo je zapsané, počkej na QR kód.');
        row.append(tel, b);
        sec.append(row, el('div', 'set-note',
          'Číslo musí být jen pro bota. Po zapsání se tady objeví QR kód; naskenuj ho ve WhatsAppu v telefonu s tou SIM (Propojená zařízení).'));
        return sec;
      }
      const row = el('div', 'set-row');
      const stavText = !st.bridge ? 'služba bridge neběží'
        : st.pripojeno ? 'připojeno' : st.qr ? 'čeká na naskenování QR' : (st.chyba || 'připojuji…');
      row.append(el('span', null, '+' + c.telefon), el('small', null, stavText));
      const off = el('button', 'btn ghost', 'Odpojit číslo');
      off.onclick = () => { if (confirm('Odpojit číslo? Smaže se spárování, povolené skupiny i blokace.')) run({akce: 'odpojit', firma: slug}, 'Číslo je odpojené.'); };
      row.appendChild(off);
      sec.appendChild(row);
      if (st.chyba && !st.pripojeno) sec.appendChild(el('div', 'set-warn', st.chyba));
      if (st.qr && !st.pripojeno) {
        const img = el('img');
        img.src = st.qr;
        img.alt = 'QR kód pro spárování WhatsAppu';
        img.width = 240;
        img.height = 240;
        img.style.cssText = 'background:#fff;padding:8px;border-radius:8px;display:block;margin:8px 0';
        sec.appendChild(img);
      }
      sec.appendChild(el('div', 'set-title', 'Další správci'));
      for (const [tel, jmeno] of Object.entries(c.spravci || {})) {
        const r = el('div', 'set-row');
        const x = el('button', 'btn ghost', 'Odebrat');
        x.onclick = () => run({akce: 'spravce-odebrat', firma: slug, telefon: tel}, 'Správce je odebraný.');
        r.append(el('span', null, '+' + tel), el('small', null, jmeno), x);
        sec.appendChild(r);
      }
      const novy = el('div', 'set-row');
      const nTel = input('Číslo, např. +420 777 123 456');
      const nJmeno = input('Jméno');
      const add = el('button', 'btn', 'Přidat správce');
      add.onclick = () => run({akce: 'spravce-pridat', firma: slug, telefon: nTel.value.trim(), jmeno: nJmeno.value.trim()}, 'Správce je přidaný.');
      novy.append(nTel, nJmeno, add);
      sec.appendChild(novy);
      sec.appendChild(check('Do cizích skupin nevstupovat — když mě přidá někdo mimo firmu, odejdu', c.odejit_z_cizich !== false,
        (v) => run({akce: 'volby', firma: slug, odejit_z_cizich: v}, 'Uloženo.')));
      sec.appendChild(check('Ve skupinách odpovídat jen členům firmy', c.skupiny_jen_firma,
        (v) => run({akce: 'volby', firma: slug, skupiny_jen_firma: v}, 'Uloženo.')));
      const lim = el('div', 'set-row');
      const h = input('za hodinu');
      h.type = 'number';
      h.value = c.limit_hodina || p.limity.hodina;
      const dn = input('za den');
      dn.type = 'number';
      dn.value = c.limit_den || p.limity.den;
      const lb = el('button', 'btn ghost', 'Uložit limity');
      lb.onclick = () => run({akce: 'volby', firma: slug, limit_hodina: Number(h.value), limit_den: Number(dn.value)}, 'Uloženo.');
      lim.append(el('span', null, 'Limit odpovědí'), h, dn, lb);
      sec.appendChild(lim);

      sec.appendChild(el('div', 'set-title firmy-sub', 'Povolené skupiny'));
      if (!p.skupiny.length) sec.appendChild(el('div', 'set-note', 'Žádná. Skupinu povolí člen firmy tím, že bota přidá, nebo příkazem /povol.'));
      for (const g of p.skupiny) {
        const r = el('div', 'set-row');
        r.append(el('span', null, g.jid), el('small', null, g.povolil ? 'povolil ' + g.povolil : ''));
        const x = el('button', 'btn ghost', 'Vypnout');
        x.onclick = () => run({akce: 'skupina-vypnout', firma: slug, jid: g.jid}, 'Skupina je vypnutá.');
        r.appendChild(x);
        sec.appendChild(r);
      }

      sec.appendChild(el('div', 'set-title firmy-sub', 'Blokace'));
      const bl = p.blokace || {cisla: [], skupiny: []};
      for (const [typ, list] of [['cislo', bl.cisla || []], ['skupina', bl.skupiny || []]]) {
        for (const v of list) {
          const r = el('div', 'set-row');
          r.append(el('span', null, v), el('small', null, typ === 'cislo' ? 'číslo' : 'skupina'));
          const x = el('button', 'btn ghost', 'Odblokovat');
          x.onclick = () => run({akce: 'odblokovat', firma: slug, typ, hodnota: v}, 'Odblokováno.');
          r.appendChild(x);
          sec.appendChild(r);
        }
      }
      const nr = el('div', 'set-row');
      const val = input('Číslo nebo ID skupiny k zablokování');
      const typ = select([['cislo', 'číslo'], ['skupina', 'skupina']], 'cislo');
      const nb = el('button', 'btn ghost', 'Zablokovat');
      nb.onclick = () => val.value.trim()
        ? run({akce: 'zablokovat', firma: slug, typ: typ.value, hodnota: val.value.trim()}, 'Zablokováno.')
        : io.toast('Vyplň číslo nebo skupinu.');
      nr.append(val, typ, nb);
      sec.appendChild(nr);
      return sec;
    }

    const select = (options, value) => {
      const sel = el('select', 'set-input');
      for (const [v, label] of options) {
        const o = el('option', null, label);
        o.value = v;
        o.selected = v === value;
        sel.appendChild(o);
      }
      return sel;
    };

    async function kresli() {
      clearTimeout(timer);
      let d;
      try { d = await gw(); } catch (e) { body.textContent = e.message; return; }
      body.textContent = '';
      body.appendChild(moje(d));
      for (const [slug, p] of Object.entries(d.prehled || {})) body.appendChild(firma(slug, p));
      // Dokud se páruje, QR se obnovuje; stránka se sama překreslí jen když je v dokumentu.
      const ceka = Object.values(d.prehled || {}).some((p) => p.cislo && p.stav && !p.stav.pripojeno);
      if (ceka) timer = setTimeout(() => { if (box.isConnected) kresli(); }, 4000);
    }
    kresli();
    return box;
  }

  /* Firmy (gateway/firmy.py): kde jsem a s jakou rolí, založení firmy a pro
     generály lidé, klienti, podkategorie a kdo kam vidí. Rozhoduje brána —
     tady se jen kreslí a posílá; změny se v prostorech projeví po restartu. */
  function firmy() {
    const box = section('Firmy',
      'Každá firma má vlastní Obsidian, skilly a lidi. Obecné věci firmy vidí každý její člen; ' +
      'klienty a jejich podkategorie (Web, Marketing…) jen ti, komu je generál zpřístupní.');
    box.classList.add('firmy-sec');
    const body = el('div');
    box.appendChild(body);
    const ROLE = {kapitan: 'generál', clen: 'člen', host: 'host'};
    const gw = async (payload) => {
      const r = await fetch('/gw/firmy', payload === undefined ? {credentials: 'same-origin'} : {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
      return data;
    };
    const run = async (payload, done) => {
      try {
        const out = await gw(payload);
        if (done) io.toast(out.message || done);
        await kresli();
        return out;
      } catch (e) { io.toast(e.message); return null; }
    };
    const input = (placeholder, type) => {
      const i = el('input', 'set-input');
      i.placeholder = placeholder;
      if (type) i.type = type;
      return i;
    };
    const select = (options, value) => {
      const sel = el('select', 'set-input');
      for (const [v, label] of options) {
        const o = el('option', null, label);
        o.value = v;
        o.selected = v === value;
        sel.appendChild(o);
      }
      return sel;
    };
    const roleOptions = [['kapitan', 'generál'], ['clen', 'člen'], ['host', 'host (jen čte)']];
    const DRUHY = [['klienti', 'pracuje pro klienty (Klienti › klient › podkategorie)'],
                   ['projekty', 'pracuje pro sebe (rovnou projekty)']];

    async function kresli() {
      let d;
      try { d = await gw(); } catch (e) { body.textContent = e.message; return; }
      body.textContent = '';
      if (d.zmena) {
        const row = el('div', 'set-row firmy-zmena');
        row.appendChild(el('span', 'set-warn', 'Přístupy se změnily — v prostoru se projeví po restartu.'));
        const b = el('button', 'btn primary', 'Restartovat prostor');
        b.onclick = () => (typeof global.restartSpace === 'function'
          ? global.restartSpace('Načítám změněné firmy a přístupy…') : io.reload());
        row.appendChild(b);
        body.appendChild(row);
      }
      // Moje firmy.
      if (!d.firmy.length) body.appendChild(el('div', 'set-note', 'Zatím nejsi v žádné firmě.'));
      for (const f of d.firmy) {
        const row = el('div', 'set-row');
        row.appendChild(el('span', null, f.nazev));
        row.appendChild(el('small', null, ROLE[f.role] + (f.role === 'clen' && f.mazat ? ' · smí mazat' : '')));
        body.appendChild(row);
      }
      if (d.zakladat) {
        // Druh firmy (gateway/firmy.py DRUHY): agentura má klienty a pod nimi
        // podkategorie, firma pro sebe rovnou projekty.
        const row = el('div', 'set-row');
        const name = input('Název nové firmy');
        const druh = select(DRUHY, 'klienti');
        druh.classList.add('firmy-druh');
        const b = el('button', 'btn primary', 'Založit firmu');
        b.onclick = () => name.value.trim()
          ? run({akce: 'zalozit', nazev: name.value.trim(), druh: druh.value}, 'Firma je založená.')
          : io.toast('Vyplň název firmy.');
        row.append(name, druh, b);
        body.appendChild(row);
      }
      for (const [slug, p] of Object.entries(d.prehled || {})) {
        body.appendChild(kapitan(slug, p, d.ucty || []));
      }
    }

    // Správa jedné firmy pro jejího generála.
    function kapitan(slug, p, ucty) {
      const sec = el('div', 'firmy-firma');
      sec.appendChild(el('div', 'set-title', p.nazev + ' — správa'));
      // Název firmy.
      const nr = el('div', 'set-row');
      const nazev = input('Název firmy');
      nazev.value = p.nazev;
      const nb = el('button', 'btn ghost', 'Přejmenovat');
      nb.onclick = () => run({akce: 'nazev', firma: slug, nazev: nazev.value.trim()}, 'Přejmenováno.');
      nr.append(nazev, nb);
      sec.appendChild(nr);
      // Druh firmy jde změnit, jen dokud v ní nejsou klienti / projekty (brána).
      const dr = el('div', 'set-row');
      const druh = select(DRUHY, p.druh || 'klienti');
      druh.classList.add('firmy-druh');
      druh.disabled = Object.keys(p.klienti || {}).length > 0;
      druh.title = druh.disabled ? 'Druh jde změnit, jen dokud je firma bez klientů a projektů.' : '';
      druh.onchange = () => run({akce: 'druh', firma: slug, druh: druh.value}, 'Druh firmy změněn.');
      dr.append(el('span', null, 'Firma'), druh);
      sec.appendChild(dr);
      if (slug === 'firma') {
        const kr = el('label', 'set-row');
        const cb = el('input');
        cb.type = 'checkbox';
        cb.checked = !!p.klienti_zapnute;
        cb.onchange = () => run({akce: 'klienti', firma: slug, zapnout: cb.checked}, 'Uloženo.');
        kr.append(cb, el('span', null, 'Klienti a podkategorie s přístupy (složka Klienti/ je pak vidět jen s přístupem)'));
        sec.appendChild(kr);
      }

      // Lidé a role.
      sec.appendChild(el('div', 'set-title firmy-sub', 'Lidé'));
      const members = new Set(p.lide.map((m) => m.id));
      for (const m of p.lide) {
        const row = el('div', 'set-row');
        row.appendChild(el('span', null, (m.name || m.email) + (m.name ? ' · ' + m.email : '')));
        const sel = select([...roleOptions, ['', 'odebrat z firmy']], m.role);
        sel.onchange = () => run({akce: 'clovek', firma: slug, id: m.id, role: sel.value,
                                  mazat: m.mazat}, sel.value ? 'Role změněna.' : 'Odebráno z firmy.');
        row.appendChild(sel);
        if (m.role === 'clen') {
          const lab = el('label', 'firmy-mazat');
          const cb = el('input');
          cb.type = 'checkbox';
          cb.checked = !!m.mazat;
          cb.onchange = () => run({akce: 'mazani', firma: slug, id: m.id, ano: cb.checked}, 'Uloženo.');
          lab.append(cb, el('span', null, 'smí mazat'));
          row.appendChild(lab);
        }
        sec.appendChild(row);
      }
      const others = ucty.filter((u) => !members.has(u.id));
      if (others.length) {
        const row = el('div', 'set-row');
        const who = select(others.map((u) => [String(u.id), (u.name || u.email) + (u.name ? ' · ' + u.email : '')]));
        const role = select(roleOptions, 'clen');
        const b = el('button', 'btn primary', 'Přidat do firmy');
        b.onclick = () => run({akce: 'clovek', firma: slug, id: Number(who.value), role: role.value},
                              'Přidáno do firmy.');
        row.append(who, role, b);
        sec.appendChild(row);
      }
      // Pozvat někoho, kdo na serveru účet ještě nemá.
      const pr = el('div', 'set-row');
      const email = input('e-mail nového člověka', 'email');
      const jmeno = input('jméno a příjmení');
      const prole = select(roleOptions, 'clen');
      const pb = el('button', 'btn ghost', 'Pozvat');
      const heslo = el('div', 'set-note');
      pb.onclick = async () => {
        if (!email.value.trim()) return io.toast('Vyplň e-mail.');
        const out = await run({akce: 'pozvat', firma: slug, email: email.value.trim(),
                               jmeno: jmeno.value.trim(), role: prole.value});
        if (out && out.heslo) {
          heslo.textContent = `Účet ${out.email} je založený. Heslo (ukáže se jen teď, předej ho): ${out.heslo}` +
            ' — při prvním přihlášení si nastaví ověření v telefonu.';
          sec.appendChild(heslo);
        }
      };
      pr.append(email, jmeno, prole, pb);
      sec.appendChild(pr);

      // Klienti, podkategorie a kdo kam vidí.
      if (p.klienti_zapnute) sec.appendChild(klienti(slug, p));
      // Smazat firmu (dnešní firemní Obsidian ne): odloží se na serveru stranou.
      if (slug !== 'firma') {
        const dr = el('div', 'set-row firmy-smazat');
        const del = el('button', 'btn ghost', 'Smazat firmu');
        del.title = 'Firma zmizí všem jejím lidem; na serveru se odloží stranou a správce ji umí vrátit.';
        del.onclick = () => { if (confirmTwice(del)) run({akce: 'smazat-firmu', firma: slug}, 'Firma je smazaná.'); };
        dr.appendChild(del);
        sec.appendChild(dr);
      }
      return sec;
    }

    function klienti(slug, p) {
      if (p.druh === 'projekty') return projekty(slug, p);
      const wrap = el('div');
      wrap.appendChild(el('div', 'set-title firmy-sub', 'Klienti a kdo kam vidí'));
      wrap.appendChild(el('div', 'set-note',
        'Zaškrtni, kdo vidí klienta (jeho obecné věci) a kdo jednotlivé podkategorie. ' +
        'Podkategorie zpřístupní i klienta. Generálové vidí všechno vždycky.'));
      const lidi = p.lide.filter((m) => m.role !== 'kapitan');
      const pristup = (rel, id) => (p.pristupy[rel] || []).includes(id);
      for (const [klient, podkategorie] of Object.entries(p.klienti)) {
        const kRel = 'Klienti/' + klient;
        const k = el('div', 'firmy-klient');
        const head = el('div', 'set-row');
        head.appendChild(el('strong', null, klient));
        const nova = input('nová podkategorie (Web, Marketing…)');
        const nb = el('button', 'btn ghost', 'Přidat');
        nb.onclick = () => nova.value.trim()
          ? run({akce: 'slozka', firma: slug, klient, podkategorie: nova.value.trim()}, 'Podkategorie je založená.')
          : io.toast('Vyplň název podkategorie.');
        const ren = el('button', 'btn ghost', 'Přejmenovat');
        // Bez dialogů prohlížeče: nový název se píše do pole vedle.
        ren.title = 'Nový název klienta napiš do pole vedle';
        ren.onclick = () => (nova.value.trim()
          ? run({akce: 'prejmenovat', firma: slug, cesta: kRel, nazev: nova.value.trim()}, 'Přejmenováno.')
          : io.toast('Nový název napiš do pole vedle a klikni znovu.'));
        const del = el('button', 'btn ghost', 'Odložit');
        del.title = 'Složka klienta se odloží mimo Obsidian firmy (jde vrátit ze serveru).';
        del.onclick = () => { if (confirmTwice(del)) run({akce: 'smazat', firma: slug, cesta: kRel}, 'Klient je odložený.'); };
        head.append(nova, nb, ren, del);
        k.appendChild(head);
        if (lidi.length) {
          const table = el('table', 'firmy-tabulka');
          const tr = el('tr');
          tr.appendChild(el('th', null, ''));
          tr.appendChild(el('th', null, 'klient'));
          for (const pk of podkategorie) tr.appendChild(el('th', null, pk));
          table.appendChild(tr);
          for (const m of lidi) {
            const row = el('tr');
            row.appendChild(el('td', null, m.name || m.email));
            for (const rel of [kRel, ...podkategorie.map((pk) => kRel + '/' + pk)]) {
              const td = el('td');
              const cb = el('input');
              cb.type = 'checkbox';
              cb.checked = pristup(rel, m.id);
              cb.onchange = () => run({akce: 'pristup', firma: slug, cesta: rel, id: m.id, ano: cb.checked});
              td.appendChild(cb);
              row.appendChild(td);
            }
            table.appendChild(row);
          }
          k.appendChild(table);
        }
        wrap.appendChild(k);
      }
      const add = el('div', 'set-row');
      const name = input('nový klient');
      const b = el('button', 'btn primary', 'Přidat klienta');
      b.onclick = () => name.value.trim()
        ? run({akce: 'slozka', firma: slug, klient: name.value.trim()}, 'Klient je založený.')
        : io.toast('Vyplň název klienta.');
      add.append(name, b);
      wrap.appendChild(add);
      return wrap;
    }

    /* Firma pro sebe: projekty v jedné tabulce (lidé × projekty), u každého
       projektu přejmenovat / odložit. Generálové vidí všechno vždycky. */
    function projekty(slug, p) {
      const wrap = el('div');
      wrap.appendChild(el('div', 'set-title firmy-sub', 'Projekty a kdo kam vidí'));
      wrap.appendChild(el('div', 'set-note',
        'Zaškrtni, kdo vidí který projekt. Generálové vidí všechno vždycky.'));
      const lidi = p.lide.filter((m) => m.role !== 'kapitan');
      const names = Object.keys(p.klienti || {});
      for (const name of names) {
        const rel = 'Projekty/' + name;
        const row = el('div', 'set-row');
        row.appendChild(el('strong', null, name));
        const nove = input('nový název');
        const ren = el('button', 'btn ghost', 'Přejmenovat');
        ren.onclick = () => (nove.value.trim()
          ? run({akce: 'prejmenovat', firma: slug, cesta: rel, nazev: nove.value.trim()}, 'Přejmenováno.')
          : io.toast('Nový název napiš do pole vedle a klikni znovu.'));
        const del = el('button', 'btn ghost', 'Odložit');
        del.title = 'Složka projektu se odloží mimo Obsidian firmy (jde vrátit ze serveru).';
        del.onclick = () => { if (confirmTwice(del)) run({akce: 'smazat', firma: slug, cesta: rel}, 'Projekt je odložený.'); };
        row.append(nove, ren, del);
        wrap.appendChild(row);
      }
      if (names.length && lidi.length) {
        const table = el('table', 'firmy-tabulka');
        const tr = el('tr');
        tr.appendChild(el('th', null, ''));
        for (const name of names) tr.appendChild(el('th', null, name));
        table.appendChild(tr);
        for (const m of lidi) {
          const row = el('tr');
          row.appendChild(el('td', null, m.name || m.email));
          for (const name of names) {
            const rel = 'Projekty/' + name;
            const td = el('td');
            const cb = el('input');
            cb.type = 'checkbox';
            cb.checked = (p.pristupy[rel] || []).includes(m.id);
            cb.onchange = () => run({akce: 'pristup', firma: slug, cesta: rel, id: m.id, ano: cb.checked});
            td.appendChild(cb);
            row.appendChild(td);
          }
          table.appendChild(row);
        }
        wrap.appendChild(table);
      }
      const add = el('div', 'set-row');
      const name = input('nový projekt (Web, Sociální sítě…)');
      const b = el('button', 'btn primary', 'Přidat projekt');
      b.onclick = () => name.value.trim()
        ? run({akce: 'slozka', firma: slug, klient: name.value.trim()}, 'Projekt je založený.')
        : io.toast('Vyplň název projektu.');
      add.append(name, b);
      wrap.appendChild(add);
      return wrap;
    }

    // Mazání bez dialogu prohlížeče: první klik se zeptá, druhý provede.
    function confirmTwice(btn) {
      if (btn.dataset.sure) return true;
      btn.dataset.sure = '1';
      const was = btn.textContent;
      btn.textContent = 'Opravdu?';
      setTimeout(() => { delete btn.dataset.sure; btn.textContent = was; }, 4000);
      return false;
    }

    kresli();
    return box;
  }

  /* Panel vlevo: co v něm je. Co v něm není, otevře se odsud. Terminál
     a tlačítka vedle tabů jsou jen ve vývojářském režimu. Výchozí hodnoty
     drží hub.js (PANEL_VYCHOZI). */
  function panelVlevo() {
    const cfg = (state && state.config) || {};
    const ulozeno = cfg.panel || {};
    const newtab = cfg.newtab || {};
    const vychozi = {projekty: false, obsidian: false, terminal: true};
    const nav = (id) => document.getElementById(id);
    const polozka = (klic, nazev, popis, otevrit) => {
      const je = typeof ulozeno[klic] === 'boolean' ? ulozeno[klic] : vychozi[klic];
      const ovl = el('div', 'set-panel-ovl');
      const b = el('button', 'btn ghost', 'Otevřít');
      b.type = 'button';
      b.hidden = je;
      b.onclick = () => { close(); otevrit(); };
      ovl.append(b, vypinac(je, (on) => { b.hidden = on; ulozTise({panel: {...((state.config || {}).panel || {}), [klic]: on}}); }, nazev));
      return radek(nazev, popis, ovl);
    };
    const vedleTabu = (klic, nazev) => prep(nazev, null,
      klic === 'agent' ? (newtab.agent !== false && newtab.claude !== false) : newtab[klic] !== false,
      // `claude` je jméno klíče z verzí do 1.6 — ukládá se do obou, ať se starý a nový konfig nerozejdou.
      (on) => { const n = (state.config || {}).newtab || {}; ulozTise({newtab: klic === 'agent' ? {...n, agent: on, claude: on} : {...n, [klic]: on}}); });
    // Ve firmě se Projekty jmenují Klienti (hub.js, applyProstor).
    const projekty = ((nav('nav-projekty') || {}).textContent || '').trim() || 'Projekty';
    return [
      prep('Agenti v panelu vlevo', 'Sekce nad Chaty: týmy, úkoly, které na tebe čekají, a u každého agenta jedno nekonečné vlákno. Jejich chaty pak v seznamu a záložkách nejsou, hledání je najde.',
        !!cfg.agenti_sekce, (on) => ulozTise({agenti_sekce: on})),
      polozka('projekty', projekty + ' v panelu vlevo', null, () => nav('nav-projekty').click()),
      state.memory && state.memory.enabled ? polozka('obsidian', 'Obsidian v panelu vlevo', null, () => nav('btn-brain').click()) : null,
      advanced() ? polozka('terminal', 'Terminál v panelu vlevo', null, () => nav('nav-terminal').click()) : null,
      advanced() ? vedleTabu('agent', 'Tlačítko Nový chat vedle tabů') : null,
      advanced() ? vedleTabu('shell', 'Tlačítko Terminál vedle tabů') : null,
    ];
  }

  /* Menu samostatné appky (Soubor, Úpravy, Zobrazení, Okno, Nápověda): lišta nahoře
     je ve výchozím stavu schovaná, všechno z ní jde odsud. Jen v appce na počítači. */
  function menuAplikace() {
    const M = global.HubAppMenu;
    const box = section('Menu aplikace',
      'Soubor, Úpravy, Zobrazení, Okno a Nápověda. Lišta nahoře je schovaná, všechno z ní otevřeš tady.');
    if (!M || !(M.menus || []).length) { box.hidden = true; return box; }
    box.appendChild(skupina('', [prep('Lišta nahoře', 'Menu v řádku úplně nahoře okna. Alt ji ukáže, i když je vypnutá.', M.zapnuto(), (on) => M.nastav(on))]));
    const rows = el('div', 'ns-karta');
    for (const m of M.menus) {
      const ovl = el('div', 'set-panel-ovl');
      for (const p of m.polozky || []) {
        if (p.oddelovac) continue;
        const b = el('button', 'btn ghost', p.label + (p.zkratka ? ' (' + p.zkratka + ')' : ''));
        b.type = 'button';
        b.disabled = p.povoleno === false;
        b.onclick = () => { close(); M.akce(p.id); };
        ovl.appendChild(b);
      }
      rows.appendChild(radek(m.label, '', ovl));
    }
    box.appendChild(rows);
    return box;
  }

  /* ── Chat ──────────────────────────────────────────────────────────────── */
  function chat() {
    const box = section('Chat', 'Co vidíš na úvodu, u pole na psaní a co se s chatem děje samo.');
    if (global.HubPrizpusobit) box.appendChild(global.HubPrizpusobit.sekce(io, 'uvod'));
    const P = global.HubPole;
    const vid = (klic, nazev, popis) => prep(nazev, popis, P.get(klic), (on) => P.set(klic, on));
    box.appendChild(skupina('Tlačítka u pole na psaní', [
      vid('priloha', 'Příloha'),
      vid('mic', 'Diktování', 'Bez zapnutého Hlasu vede mikrofon do jeho nastavení.'),
      vid('historie', 'Historie zadání', 'Seznam toho, co jsi už psal.'),
      vid('rezim', 'Režim', 'Jak moc se má Claude ptát, než něco udělá.'),
      advanced() ? vid('model', 'Model', 'Přepínač modelu a úsilí.') : null,
      advanced() ? vid('slash', 'Příkazy', 'Nabídka příkazů a skillů po napsání /.') : null,
      vid('kontext', 'Ukazatel kontextu', 'Kolik místa už chat zabírá.'),
    ], 'Skryté věci fungují dál. Platí na tomhle zařízení.'));

    // Automatické zhuštění: po dokončení úkolu, když je kontext skoro plný.
    const prah = vyber([['0', 'Vypnuto'], ['70', 'Od 70 %'], ['80', 'Od 80 %'], ['90', 'Od 90 %']],
      P.get('zhustit') ? String(P.get('prah')) : '0', (v) => {
        P.set('zhustit', v !== '0');
        if (v !== '0') P.set('prah', Number(v));
      });
    const cfg = state.config || {};
    const usp = vyber([['', naServeru() ? 'Po 5 minutách (výchozí)' : 'Po 15 minutách (výchozí)'], ['5', 'Po 5 minutách'],
                       ['15', 'Po 15 minutách'], ['30', 'Po 30 minutách'], ['45', 'Po 45 minutách'], ['60', 'Po hodině'], ['0', 'Neuspávat']].filter(([v]) => v !== (naServeru() ? '5' : '15')),
      cfg.uspat_taby_min !== undefined && cfg.uspat_taby_min !== '' ? String(cfg.uspat_taby_min) : '',
      (v) => ulozTise({uspat_taby_min: v === '' ? '' : Number(v)}));
    box.appendChild(skupina('Průběh chatu', [
      radek('Zhustit dlouhý chat', 'Když Claude dokončí úkol a chat je skoro plný, sám ho zkrátí.', prah),
      radek('Uspat nečinný chat', 'Uvolní paměť počítače. Po otevření chat za pár vteřin pokračuje.', usp),
      stavovyRadek(),
      advanced() ? prep('Režim bez ptaní', 'Nabízet Bypass: Claude spouští programy a mění soubory bez ptaní. Zapneš ho vždy s varováním.',
        P.get('bypass'), (on) => P.set('bypass', on)) : null,
    ]));
    return box;
  }

  /* Stavový řádek nad konverzací (stavradek.js); se synchronizací patří profilu
     vzhledu (počítač / telefon), jinak zařízení. */
  function stavovyRadek() {
    if (!global.HubStav) return null;
    const S = global.HubSynchronizace && global.HubSynchronizace.vzhledHlavicka(io, radek, render);
    const P = S && S.P;
    return prep('Stavový řádek', 'Model, větev, odhad ceny a čas nad konverzací.',
      P ? !!P.hodnota('stavradek', false) : HubStav.zapnuto(),
      (on) => (P ? P.nastav('stavradek', on).catch((e) => io.toast(e.message)) : HubStav.nastav(on)));
  }

  /* Řádek nastavení jako na claude.ai: vlevo název (a popis), vpravo ovládání,
     mezi řádky tenká čára. */
  function radek(nazev, popis, ovladani) {
    const r = el('div', 'set-row');
    const l = el('div', 'set-row-text');
    l.appendChild(el('div', 'set-row-name', nazev));
    if (popis) l.appendChild(el('div', 'set-row-desc', popis));
    r.append(l, ovladani);
    if (/^(SELECT|INPUT)$/.test(ovladani.tagName) && !ovladani.getAttribute('aria-label')) ovladani.setAttribute('aria-label', nazev);
    return r;
  }
  function vyber(moznosti, hodnota, zmena) {
    const sel = el('select', 'set-select');
    for (const [v, t] of moznosti) {
      const o = el('option', null, t);
      o.value = v;
      sel.appendChild(o);
    }
    sel.value = hodnota;
    sel.onchange = () => zmena(sel.value);
    return sel;
  }
  /* Volby vzhledu platí jen na tomhle zařízení (localStorage) a hned — CSS je
     čte z atributů na <html> (hub.css, „Vzhled podle claude.ai“). */
  const VZHLED_KLICE = {pismo: 'hub-pismo-odpovedi', velikost: 'hub-velikost-textu', sirka: 'hub-sirka-konverzace', pohyb: 'hub-pohyb'};
  function vzhledNacti() {
    const h = document.documentElement;
    for (const [k, ls] of Object.entries(VZHLED_KLICE)) {
      let v = '';
      try { v = localStorage.getItem(ls) || ''; } catch (_) { /* soukromé okno */ }
      if (v) h.dataset['v' + k] = v; else delete h.dataset['v' + k];
    }
  }
  function vzhledNastav(k, v) {
    try { if (v) localStorage.setItem(VZHLED_KLICE[k], v); else localStorage.removeItem(VZHLED_KLICE[k]); } catch (_) { /* nic */ }
    vzhledNacti();
  }
  global.HubVzhled = {nacti: vzhledNacti};
  vzhledNacti();

  /* Záloha a přenos: vybereš, co chceš, a vznikne jeden zip ve složce Stažené.
     Import vrátí totéž na jiném zařízení; nic nemaže a přepsané soubory schová. */
  function zaloha() {
    const box = section('Záloha a přenos',
      'Všechno do jednoho souboru a na jiném zařízení zase zpátky. Přihlášení k serveru se nepřenáší.');
    const rows = el('div', 'ns-karta');
    const CASTI = [
      ['nastaveni', 'Nastavení', 'Vzhled, panely, odpovědi, rychlé zprávy a CLAUDE.md.'],
      ['skilly', 'Skilly a příkazy', 'Složky skills a commands.'],
      ['napojeni', 'Napojení (MCP)', 'Seznam napojení. Klíče se bez zaškrtnutí níž nepřenášejí.'],
      ['konverzace', 'Konverzace', 'Všechny chaty s Claudem. Může to být stovky MB.'],
    ];
    const zaskrt = {};
    const info = el('div', 'set-row-desc');
    for (const [id, nazev, popis] of CASTI) {
      const cb = vypinac(id !== 'konverzace', () => {}, nazev);
      zaskrt[id] = cb;
      rows.appendChild(radek(nazev, popis + ' ', cb));
    }
    const klice = vypinac(false, () => {});
    rows.appendChild(radek('Včetně klíčů a hlaviček napojení',
      'Záloha pak obsahuje hesla k službám. Ulož ji bezpečně a nikomu ji neposílej.', klice));
    io.api('zaloha', {akce: 'prehled'}).then((d) => {
      const c = (d && d.casti) || {};
      const mb = (n) => (n >= 1048576 ? Math.round(n / 104857.6) / 10 + ' MB' : Math.round(n / 1024) + ' kB');
      const kus = (k, t) => c[k] && c[k].soubory ? `${t}: ${c[k].soubory}${c[k].bajty ? ' (' + mb(c[k].bajty) + ')' : ''}` : '';
      info.textContent = [kus('skilly', 'soubory skillů'), kus('napojeni', 'napojení'), kus('konverzace', 'soubory konverzací')]
        .filter(Boolean).join(' · ');
    }).catch(() => {});
    const skV = skupina('Vytvořit zálohu', []);
    skV.hidden = false;
    skV.replaceChild(rows, skV.querySelector('.ns-karta'));
    box.appendChild(skV);

    const vysl = el('div', 'set-note');
    const btnExp = el('button', 'btn primary', 'Exportovat do zipu');
    btnExp.type = 'button';
    btnExp.onclick = async () => {
      const casti = Object.keys(zaskrt).filter((k) => zaskrt[k].checked);
      if (!casti.length) { vysl.textContent = 'Vyber aspoň jednu část.'; return; }
      const ui = {};
      try {
        for (let i = 0; i < localStorage.length; i++) {
          const k = localStorage.key(i);
          if (k && k.startsWith('hub')) ui[k] = localStorage.getItem(k);
        }
      } catch (_) { /* soukromé okno */ }
      btnExp.disabled = true;
      vysl.textContent = 'Balím…';
      try {
        const r = await io.api('zaloha', {akce: 'export', casti, ui, klice: klice.checked});
        if (r.error) throw new Error(r.error);
        vysl.textContent = `Hotovo: ${r.cesta} (${Math.round(r.velikost / 1048576 * 10) / 10} MB, ${r.soubory} souborů).`;
      } catch (err) { vysl.textContent = 'Nepovedlo se: ' + err.message; }
      btnExp.disabled = false;
    };

    const soubor = el('input');
    soubor.type = 'file';
    soubor.accept = '.zip';
    soubor.hidden = true;
    const cesta = el('input', 'set-input');
    cesta.type = 'text';
    cesta.placeholder = 'Cesta k zipu, např. ~/Downloads/aladin-zaloha-….zip';
    const btnImp = el('button', 'btn ghost', 'Importovat');
    btnImp.type = 'button';
    const btnVyber = el('button', 'btn ghost', 'Vybrat soubor…');
    btnVyber.type = 'button';
    btnVyber.onclick = () => soubor.click();
    const hotovo = (r) => {
      const v = r.vraceno || {};
      const jm = {nastaveni: 'nastavení', skilly: 'skillů', napojeni: 'napojení', konverzace: 'konverzací'};
      vysl.textContent = 'Vráceno: ' + (Object.keys(v).map((k) => `${v[k]} ${jm[k]}`).join(', ') || 'nic') +
        (r.poznamky && r.poznamky.length ? '. ' + r.poznamky.join(' ') : '') + ' Načítám znovu…';
      try {
        for (const [k, val] of Object.entries(r.ui || {})) if (String(k).startsWith('hub')) localStorage.setItem(k, val);
      } catch (_) { /* soukromé okno */ }
      setTimeout(() => location.reload(), 2500);
    };
    const importuj = async (payload) => {
      btnImp.disabled = true;
      vysl.textContent = 'Vracím…';
      try {
        const r = await io.api('zaloha', {akce: 'import', ...payload});
        if (r.error) throw new Error(r.error);
        hotovo(r);
      } catch (err) { vysl.textContent = 'Nepovedlo se: ' + err.message; }
      btnImp.disabled = false;
    };
    btnImp.onclick = () => { if (cesta.value.trim()) importuj({cesta: cesta.value.trim()}); else vysl.textContent = 'Napiš cestu k zipu nebo klepni na „Vybrat soubor“.'; };
    soubor.onchange = () => {
      const f = soubor.files && soubor.files[0];
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => importuj({data: String(rd.result).split(',')[1] || ''});
      rd.readAsDataURL(f);
    };
    btnExp.textContent = 'Uložit zálohu';
    rows.appendChild(radek('Uložit do složky Stažené', null, btnExp));
    rows.lastChild.querySelector('.set-row-text').appendChild(info);
    const ovl = el('div', 'ns-pole');
    ovl.append(cesta, btnImp, btnVyber, soubor);
    box.append(skupina('Obnovit ze zálohy', [ovl],
      'Vrátí jen to, co v souboru je. Chaty, které tu už jsou, se nepřepisují a přepsané soubory se schovají do ~/.claude/backups.'), vysl);
    return box;
  }

  function vzhled() {
    const box = section('Vzhled');
    let rows = el('div', 'ns-karta');
    // Vzhled zvlášť pro počítač a telefon (synchronizace.js): nahoře přepínač
    // profilu a „Stejný vzhled všude“; volby níž čtou a píšou vybraný profil.
    const S = global.HubSynchronizace ? global.HubSynchronizace.vzhledHlavicka(io, radek, render) : null;
    const P = S && S.P;
    if (S) rows.appendChild(S.frag);
    const chyba = (err) => { if (io.notice) io.notice(err.message); };
    const dnes = (k, vychozi) => {
      if (P) return P.hodnota(k, vychozi);
      try { return localStorage.getItem(VZHLED_KLICE[k]) || vychozi; } catch (_) { return vychozi; }
    };
    const nastavV = (k, v) => (P ? P.nastav(k, v).catch(chyba) : vzhledNastav(k, v));

    // Motiv: seznam se doplní, až se načte (přibalené i nainstalované).
    const motivSel = el('select', 'set-select');
    motivSel.appendChild(Object.assign(el('option', null, 'Výchozí Aladin'), {value: ''}));
    rows.appendChild(radek('Motiv', 'Další najdeš v Napojení a pluginy → Aladin Market.', motivSel));
    io.api('pluginy?jen=motivy').then((d) => {
      for (const m of (d && d.motivy) || []) {
        if (m.error) continue;
        motivSel.appendChild(Object.assign(el('option', null, m.name || m.id), {value: m.id}));
      }
      motivSel.value = (P && P.motiv() !== undefined ? P.motiv() : (d && d.aktivni)) || '';
    }).catch(() => {});
    motivSel.onchange = async () => {
      if (P) { P.nastavMotiv(motivSel.value).catch(chyba); return; }
      try {
        const r = await io.api('pluginy', {akce: 'motiv-nastav', id: motivSel.value});
        if (r.ok === false) throw new Error(r.message || 'Motiv se nezapnul.');
        if (io.setMotiv) io.setMotiv(r.motiv || {id: ''}); else location.reload();
      } catch (err) { if (io.notice) io.notice(err.message); }
    };

    // Režim: tři ikony jako na claude.ai (podle systému / světlý / tmavý).
    const cur = (P ? P.rezim() : localStorage.getItem('hub-theme')) || 'system';
    const seg = el('div', 'set-seg');
    for (const [key, ico, label, dark] of [['system', 'i-laptop', 'Podle systému', null], ['light', 'i-sun', 'Světlý', false], ['dark', 'i-moon', 'Tmavý', true]]) {
      const b = el('button', 'set-seg-btn' + (cur === key ? ' on' : ''));
      b.type = 'button';
      b.title = label;
      b.setAttribute('aria-label', label);
      b.innerHTML = '<svg class="ico"><use href="#' + ico + '"/></svg>';
      b.onclick = () => {
        if (P) { P.nastavRezim(key === 'system' ? '' : key).then(render, chyba); return; }
        if (key === 'system') {
          localStorage.removeItem('hub-theme');
          io.api('config', {theme: ''}).catch(() => {});
          io.setTheme(!matchMedia('(prefers-color-scheme: light)').matches, false);
        } else {
          io.setTheme(dark, true);
        }
        render();
      };
      seg.appendChild(b);
    }
    rows.appendChild(radek('Režim', null, seg));
    // Barva zvýraznění místo neutrální bílé/černé (prizpusobit.js) — drží ji hub, platí všude.
    if (global.HubPrizpusobit) rows.appendChild(global.HubPrizpusobit.akcentRadek(radek));

    const barvy = rows;
    rows = el('div', 'ns-karta');
    rows.appendChild(radek('Písmo odpovědí', null,
      vyber([['', 'Výchozí (patkové)'], ['sans', 'Bezpatkové'], ['serif', 'Patkové']], dnes('pismo', ''), (v) => nastavV('pismo', v))));
    rows.appendChild(radek('Velikost textu', null,
      vyber([['s', 'Menší'], ['', 'Střední'], ['l', 'Větší'], ['xl', 'Největší']], dnes('velikost', ''), (v) => nastavV('velikost', v))));
    rows.appendChild(radek('Šířka konverzace', null,
      vyber([['narrow', 'Úzká'], ['', 'Výchozí'], ['wide', 'Široká']], dnes('sirka', ''), (v) => nastavV('sirka', v))));
    // Přiblížení po částech okna: Ctrl + kolečko nad danou částí (zoom.js).
    // Patří obrazovce, ne profilu — u druhého profilu se neukazuje.
    if (window.HubZoom && (!P || P.zive())) {
      const vs = [];
      for (let z = 60; z <= 200; z += 10) vs.push([String(z / 100), z + ' %']);
      const ovl = el('div', 'ns-zoom');
      const kratce = {levy: 'Vlevo', stred: 'Střed', pravy: 'Vpravo'};
      for (const [k, c] of Object.entries(HubZoom.CASTI)) {
        const l = el('label', 'ns-zoom-c');
        const sel = vyber(vs, String(Math.round(HubZoom.hodnota(k) * 10) / 10), (v) => HubZoom.nastav(k, parseFloat(v), false));
        sel.setAttribute('aria-label', 'Přiblížení: ' + c.nazev.toLowerCase());
        l.append(el('small', null, kratce[k] || c.nazev), sel);
        ovl.appendChild(l);
      }
      rows.appendChild(radek('Přiblížení', 'Jde i Ctrl + kolečkem myši nad danou částí okna.', ovl));
    }
    const skB = skupina('Barvy', []);
    skB.hidden = false;
    skB.replaceChild(barvy, skB.querySelector('.ns-karta'));
    const skT = skupina('Text', []);
    skT.hidden = false;
    skT.replaceChild(rows, skT.querySelector('.ns-karta'));
    box.append(skB, skT);

    const PP = global.HubPravyPanel;
    const M = global.HubAppMenu;
    box.appendChild(skupina('Okno', [
      global.HubRozlozeni ? radek('Rozložení okna', 'Přesuň bloky, prohoď sloupce, změň velikosti.', HubRozlozeni.tlacitko(close)) : null,
      PP ? radek('Panel vpravo', PP.shrnuti(), PP.tlacitko()) : null,
      ...panelVlevo(),
      M && (M.menus || []).length ? odkaz('Menu aplikace', 'Soubor, Úpravy, Zobrazení, Okno a Nápověda.', 'vzhled/menu') : null,
      global.HubTabule && global.HubTabule.vzhledEl && !state.guest ? odkaz('Tabule', 'Barvy a styl kreslení.', 'vzhled/tabule') : null,
    ]));

    // Úsporný režim okna (hub.css html.usporny) — bez animací a rozmazání.
    const slaby = !!(window.HubUsporny && window.HubUsporny.slaby());
    box.appendChild(skupina('Pohyb a výkon', [
      radek('Animace', 'Skřítci, plynulé přechody a pulzování.',
        vyber([['', 'Podle systému'], ['off', 'Vypnuté'], ['on', 'Zapnuté']], dnes('pohyb', ''), (v) => nastavV('pohyb', v))),
      radek('Úsporný režim', 'Bez animací a rozmazání, pro slabší počítač.',
        vyber([['', 'Sám' + (slaby ? ' (teď zapnutý)' : ' (teď vypnutý)')], ['on', 'Zapnutý'], ['off', 'Vypnutý']],
          (state.config && state.config.usporny) || '', async (v) => {
            await ulozTise({usporny: v});
            if (window.HubUsporny) window.HubUsporny.nastav();
          })),
    ]));
    return box;
  }

  /* Barvy a styl kreslení tabule (tabule.js) — totéž je na tabuli pod tlačítkem Vzhled. */
  function tabule() {
    const box = section('Tabule', 'Barvy a styl kreslení. Totéž je přímo na tabuli pod tlačítkem Vzhled.');
    box.appendChild(global.HubTabule.vzhledEl());
    return box;
  }

  /* ── Počítač ───────────────────────────────────────────────────────────── */
  function pocitac() {
    if (naServeru()) {
      const b = section('Tvůj počítač', 'Chat na serveru může sahat i na tvůj počítač, když mu to v aplikaci na něm povolíš.');
      if (state.guest) b.appendChild(el('div', 'set-note', 'Jsi v cizím prostoru. Svůj počítač spravuješ ve vlastním.'));
      else b.appendChild(blok(HubPocitac.serverBlock(io)));
      return b;
    }
    const box = section('Tento počítač', 'Jak se Aladin chová na tomhle počítači.');
    const cfg = state.config || {};
    const volba = (klic, nazev, popis) => prep(nazev, popis, cfg[klic], (on) => ulozTise({[klic]: on}));
    const konec = el('button', 'btn ghost', 'Ukončit');
    konec.type = 'button';
    konec.onclick = async () => {
      if (!(await HubDialog.confirm('Ukončit Aladina úplně? Chaty, které běží na pozadí, se zastaví.',
                                    {title: 'Ukončit Aladina', ok: 'Ukončit'}))) return;
      try { await io.api('quit', {}); } catch (_) { /* appka už neodpoví */ }
      io.toast('Aladin se ukončuje…');
    };
    const jmeno = cfg.muj_jmeno || state.user || '?';
    box.appendChild(skupina('Ty v tomhle počítači', [
      global.HubProfilovka ? HubProfilovka.nastaveni(jmeno[0].toUpperCase()) : null, mojeJmeno()]));
    box.appendChild(skupina('Běh aplikace', [
      volba('na_pozadi', 'Nechat běžet na pozadí', 'Po zavření okna chaty pracují dál.'),
      volba('tray', 'Ikonka v liště', 'Je vidět, že Aladin běží. Klik otevře okno.'),
      volba('widget', 'Widget na ploše', 'Nový chat a poslední chaty v okénku na ploše. Ukáže se i po zapnutí počítače, Aladin pak běží na pozadí.'),
      volba('povely', 'Okamžité povely', '„Ztlum“, „otevři Spotify“, „minutka na 10 minut“ na úvodu a ve widgetu udělá Aladin hned a bez limitu.'),
      volba('maskot', 'Aladin na ploše', 'Malý džin ukazuje, na čem Claude pracuje. Zatím jen Linux.'),
      radek('Ukončit Aladina', 'Zavře i to, co běží na pozadí.', konec),
    ]));

    // Hlídač baterie (hub/baterie.py) — jen na počítači, který baterii má.
    const bat = cfg.baterie;
    const meze = [];
    const mez = (klic, pole, nazev, hodnoty) => {
      const s = vyber([...new Set([...hodnoty, bat[pole]])].sort((x, y) => y - x).map((v) => [String(v), v + ' %']),
        String(bat[pole]), (v) => { bat[pole] = Number(v); ulozTise({[klic]: Number(v)}); });
      s.disabled = !bat.hlidat;
      meze.push(s);
      return radek(nazev, null, s);
    };
    box.appendChild(skupina(bat ? 'Spánek a baterie' : 'Spánek', [
      volba('bez_spanku', 'Nenechat počítač usnout', 'Dokud Aladin běží, i na baterii. Se zavřeným víkem, kde to systém dovolí.'),
      bat ? prep('Hlídat baterii', 'Když dochází, uloží práci, zastaví chaty a dá vědět. Teď ' + bat.procent + ' %, ' +
        (bat.vybiji ? 'běží na baterii.' : 'nabíječka je připojená.'), bat.hlidat, (on) => {
        bat.hlidat = on;
        for (const s of meze) s.disabled = !on;
        ulozTise({baterie_hlidat: on});
      }) : null,
      bat ? mez('baterie_varovat', 'varovat', 'Upozornit při', [40, 30, 25, 20]) : null,
      bat ? mez('baterie_zastavit', 'zastavit', 'Uložit a zastavit při', [15, 10, 7, 5]) : null,
    ]));

    box.appendChild(projekty());
    const prog = odkaz('Programy v počítači', 'Git, Claude Code, Node a další, co Aladin potřebuje.', 'pocitac/programy', '…');
    io.api('vybava').then((d) => {
      const chybi = (d.polozky || []).filter((p) => p.povinne && !p.ok).length;
      prog.hodnota.textContent = chybi ? 'Chybí ' + chybi : 'V pořádku';
      prog.hodnota.classList.toggle('ns-spatne', !!chybi);
    }).catch(() => { prog.hodnota.textContent = ''; });
    box.appendChild(skupina('Programy a záloha', [prog,
      odkaz('Záloha a přenos', 'Nastavení, skilly, napojení a chaty do jednoho souboru a zpátky.', 'pocitac/zaloha')]));
    if (cfg.gw_logged_in) box.appendChild(blok(HubPocitac.panel(io)));
    return box;
  }

  /* ── Data a synchronizace ──────────────────────────────────────────────── */
  function data() {
    const box = section('Data a synchronizace', 'Co se ukládá na server a jak to přenést jinam.');
    if (global.HubSynchronizace) box.appendChild(blok(global.HubSynchronizace.sekce(io)));
    if (!naServeru() && (state.config || {}).gw_logged_in) box.appendChild(blok(ucet('zrcadlo')));
    if (naServeru()) box.appendChild(skupina('Záloha', [
      odkaz('Záloha a přenos', 'Nastavení, skilly, napojení a chaty do jednoho souboru a zpátky.', 'data/zaloha'),
    ]));
    return box;
  }

  /* ── O Aladinovi ───────────────────────────────────────────────────────── */
  function oAladinovi() {
    const box = section('O Aladinovi');
    box.appendChild(blok(aktualizace(), 'Verze a aktualizace'));
    const repo = (state.version && state.version.repo) || 'IT-Brno/aladin';
    box.appendChild(skupina('Pomoc a aplikace', [
      odkaz('Nápověda a tipy', 'Prohlídka, úvodní nastavení a co by ti ušetřilo práci.', 'aladin/napoveda'),
      odkaz('Aplikace ke stažení', 'Počítač, telefon a rozšíření do prohlížeče.', 'aladin/stazeni'),
      odkaz('Co je nového', 'Seznam vydaných verzí.', () => io.open('https://github.com/' + repo + '/releases')),
    ]));
    /* Jednoduchý režim je výchozí: aplikace se chová jako chat s Claudem a nic
       technického neukazuje. Zapíná se jen tady (ne v průvodci). */
    box.appendChild(skupina('Pro pokročilé', [
      prep('Vývojářský režim', 'Přidá terminál, výběr modelu, příkazy, GitHub, jiné AI agenty, cesty na disku a logy. Vypnutím se jen schová.',
        advanced(), (on) => save({dev_mode: on})),
      advanced() ? odkaz('Hlášení chyb', 'Tlačítka Chyba a Návrh v horní liště.', 'aladin/chyby') : null,
      advanced() ? odkaz('Logy', 'Co se v aplikaci dělo.', 'aladin/logy') : null,
    ]));
    return box;
  }

  /* Oznámení z chatů (upozorneni.js): kdy a jak dát vědět, že Aladin
     dokončil úkol, ptá se nebo narazil na problém. Ukládá se na zařízení. */
  function upozorneni() {
    const U = global.HubUpozorneni;
    const box = section('Oznámení', 'Kdy a jak ti dám vědět. Platí pro tohle zařízení.');
    if (!U) { box.appendChild(el('div', 'set-note', 'Oznámení teď nejsou k dispozici — obnov stránku.')); return box; }
    const volba = (klic, nazev, popis) => prep(nazev, popis, U.nastaveni()[klic], (on) => U.uloz({[klic]: on}));

    box.appendChild(skupina('Kdy', [
      volba('hotovo', 'Aladin dokončil úkol', 'Když práce trvala déle než pár vteřin.'),
      volba('otazka', 'Aladin se ptá nebo chce povolení', 'Bez tvé odpovědi nepokračuje.'),
      volba('chyba', 'Aladin narazil na problém', 'Chat spadl nebo se zasekl.'),
      volba('jenPryc', 'Jen když se na chat nedívám', 'Na chat, který máš před sebou, se upozorňovat nebude.'),
    ]));

    const povoleni = U.povoleni();
    const popisSys = (p) => (p === 'unsupported' ? 'Tenhle prohlížeč je neumí (na iPhonu jen v appce přidané na plochu).'
      : p === 'denied' ? 'Systém je zakázal. Povol je v nastavení prohlížeče nebo systému a zapni znovu.'
      : p === 'granted' ? 'Přijdou, i když je okno schované.'
      : 'Přijdou, i když je okno schované. Po zapnutí se systém zeptá na povolení.');
    const sys = prep('Systémová oznámení', popisSys(povoleni),
      U.nastaveni().system && povoleni !== 'denied' && povoleni !== 'unsupported', async (on, c) => {
        U.uloz({system: on});
        if (on && await U.pozadatOPovoleni() !== 'granted') { c.checked = false; U.uloz({system: false}); }
        sys.querySelector('.set-row-desc').textContent = popisSys(U.povoleni());
      });
    const kresliStav = () => { sys.querySelector('.set-row-desc').textContent = popisSys(U.povoleni()); };
    box.appendChild(skupina('Jak', [
      volba('aplikace', 'V aplikaci', 'Hláška a záznam ve zvonku nahoře.'),
      sys,
      volba('zvuk', 'Zvuk', 'Krátký tón, jiný pro hotovo, otázku a problém.'),
    ]));

    const tl = el('div', 'ns-tl');
    const zkus = el('button', 'btn ghost', 'Vyzkoušet oznámení');
    zkus.onclick = async () => {
      const n = U.nastaveni();
      if (n.system) {
        const p = await U.pozadatOPovoleni();
        kresliStav();
        if (p === 'granted') U.zkouska();
      }
      if (n.aplikace) io.toast('✓ Takhle vypadá hláška v aplikaci. Systémové oznámení ' +
        (n.system ? 'by mělo přijít taky.' : 'je vypnuté.'));
      if (!n.aplikace && !n.system) io.toast('Oznámení jsou vypnutá — zapni „V aplikaci“ nebo „Systémová oznámení“.');
    };
    tl.appendChild(zkus);
    box.appendChild(tl);
    return box;
  }

  /* Tlačítko Nahlásit chybu / Podat návrh (hub/static/verxee.js). Klíč je
     veřejný (stejně skončí ve stránce), na serveru ho nastavuje správce. */
  function verxee() {
    const wrap = el('div');
    wrap.appendChild(el('div', 'set-title', 'Hlášení chyb'));
    const klic = (state.config && state.config.verxee_debug_klic) || '';
    if (state.config && state.config.gateway_user) {
      wrap.appendChild(el('div', 'set-note', klic
        ? 'Tlačítka Chyba a Návrh v horní liště zakládají tickety v Pendulu, v projektu Aladin.'
        : 'Tlačítko na hlášení chyb a návrhů na tomhle serveru zapíná správce.'));
      return wrap;
    }
    wrap.appendChild(el('div', 'set-note',
      'Tlačítka Chyba a Návrh v horní liště. Každé hlášení založí ticket ' +
      'v Pendulu v projektu Aladin a odpověď uvidíš v tomtéž okně. Vlastní klíč ptk_… ' +
      'najdeš v Pendulu u projektu v Tickety → Nasazení na web; mezi doménami klíče musí ' +
      'být 127.0.0.1 a localhost. Bez klíče se tlačítka neukážou.'));
    const row = el('label', 'mcp-field');
    row.appendChild(el('span', null, 'Klíč'));
    const i = el('input');
    i.type = 'text';
    i.placeholder = 'ptk_…';
    i.autocomplete = 'off';
    i.spellcheck = false;
    i.value = klic;
    row.appendChild(i);
    wrap.appendChild(row);
    const ulozit = el('button', 'btn ghost', 'Uložit klíč');
    ulozit.onclick = async () => {
      const v = i.value.trim();
      if (v && !/^(ptk_(\d{1,9}\.)?|vxd_)[a-f0-9]{24}$/.test(v)) {
        io.toast('Klíč vypadá jako ptk_ a 24 znaků 0–9 a a–f.');
        return;
      }
      await save({verxee_debug_klic: v});
      io.toast(v ? 'Tlačítko na hlášení je zapnuté.' : 'Tlačítko na hlášení je vypnuté.');
    };
    const portal = el('button', 'btn ghost', 'Otevřít tickety');
    portal.onclick = () => io.open('https://pendulum.brnenskaburzoazie.cz/?f=bb-it#/tickety');
    const radek = el('div', 'onb-row');
    radek.append(ulozit, portal);
    wrap.appendChild(radek);
    return wrap;
  }

  /* Složky s projekty: odsud se plní Projekty v panelu vlevo. */
  function projekty() {
    const dirs = (state.config.project_dirs || []).slice();
    const radky = dirs.map((dir) => {
      const del = el('button', 'btn ghost', 'Odebrat');
      del.type = 'button';
      del.setAttribute('aria-label', 'Odebrat složku ' + dir);
      del.onclick = () => save({project_dirs: dirs.filter((d) => d !== dir)});
      const r = radek(dir, null, del);
      r.classList.add('ns-cesta');
      return r;
    });
    const add = el('button', 'btn ghost', 'Přidat…');
    add.type = 'button';
    add.onclick = async () => {
      const picked = await io.pickFolder();
      if (picked) await save({project_dirs: [...new Set([...dirs, picked])]});
    };
    radky.push(radek(dirs.length ? 'Přidat další složku' : 'Přidat složku', null, add));
    return skupina('Složky s projekty', radky, 'Co je v nich, najdeš v Projektech.');
  }

  /* ── Odpovědi a paměť ──────────────────────────────────────────────────── */
  function osobni() {
    const box = section('Odpovědi a paměť', 'Co o tobě Claude ví, jak ti odpovídá a co si pamatuje.');
    if (global.HubPrizpusobit) box.appendChild(global.HubPrizpusobit.sekce(io, 'odpovedi'));
    if (state.config.brain_dir || advanced()) box.appendChild(pamet());
    return box;
  }

  function pamet() {
    const box = el('div');
    if (state.config.brain_dir) box.appendChild(autosave());
    if (!advanced()) return box;
    const misto = el('div', 'ns-karta ns-pamet');
    const sk = skupina('Složka s pamětí', []);
    sk.hidden = false;
    sk.replaceChild(misto, sk.querySelector('.ns-karta'));
    box.appendChild(sk);

    // Záloha paměti do privátního repa je práce s GitHubem (`gh`), proto jen
    // ve vývojářském režimu.
    const git = state.vault_git || {};
    const line = el('div', 'set-row');
    const kdeJe = el('div', 'set-row-text');
    kdeJe.appendChild(el('div', 'set-row-name ns-mono', state.config.brain_dir || 'Vypnutá'));
    const zalohaTxt = el('div', 'set-row-desc');
    kdeJe.appendChild(zalohaTxt);
    line.appendChild(kdeJe);
    if (git.is_repo && git.remote) {
      zalohaTxt.textContent = 'Zálohuje se do ' + git.remote.replace(/^https?:\/\//, '').replace(/\.git$/, '');
    } else {
      zalohaTxt.textContent = 'Bez zálohy.';
      const b = el('button', 'btn ghost', 'Zálohovat do privátního repa');
      b.onclick = async () => {
        b.disabled = true;
        b.textContent = 'Zakládám…';
        try {
          await io.api('vault', {action: 'git', repo: 'claude-brain'});
        } catch (err) {
          io.toast('Nepodařilo se spustit: ' + err.message);
          b.disabled = false;
          return;
        }
        // Běží to na pozadí, tak se ptáme na stav — jinak by tlačítko viselo.
        for (;;) {
          await new Promise(r => setTimeout(r, 900));
          const st = await io.api('job?name=vault').catch(() => null);
          if (!st) break;
          if (st.running) { b.textContent = st.step || 'Zakládám…'; continue; }
          const r = st.result || {};
          io.toast(r.ok ? 'Paměť je v privátním repu.'
                        : ('Nepovedlo se: ' + (r.detail || '')));
          break;
        }
        await io.refreshState();
        state = io.state;
        render();
      };
      line.appendChild(b);
    }
    misto.appendChild(line);

    const vaults = (state.vaults || []).filter(v => v.path !== state.config.brain_dir);
    if (vaults.length) {
      for (const v of vaults) {
        const b = el('button', 'btn ghost', 'Napojit');
        b.onclick = async () => {
          try {
            await io.api('vault', {action: 'use', path: v.path});
            io.toast('Paměť napojena: ' + v.path);
            await io.refreshState();
            state = io.state;
            render();
          } catch (err) { io.toast(err.message); }
        };
        misto.appendChild(radek(v.name, v.path + ' · ' + (v.has_memory ? v.notes + ' poznámek' : 'zatím bez paměti'), b));
      }
    }

    const move = el('button', 'btn ghost', 'Přesunout…');
    move.type = 'button';
    move.onclick = async () => {
      const picked = await io.pickFolder();
      if (!picked) return;
      try {
        await io.api('vault', {action: 'move', path: picked});
        move.disabled = true;
        for (;;) {
          await new Promise(r => setTimeout(r, 900));
          const st = await io.api('job?name=vault').catch(() => null);
          if (!st) break;
          if (st.running) { move.textContent = st.step || 'Přesouvám…'; continue; }
          const r = st.result || {};
          io.toast(r.ok ? ('Paměť přesunuta do ' + r.path)
                        : ('Nepovedlo se: ' + (r.detail || '')));
          break;
        }
        move.disabled = false;
        await io.refreshState();
        state = io.state;
        render();
      } catch (err) {
        io.toast(err.message);
      }
    };
    misto.appendChild(radek('Přesunout paměť do jiné složky', null, move));
    return box;
  }

  /* Automatické ukládání: když session ztichne (20 min) nebo se tab zavře,
     Claude na pozadí sám doplní poznámku k projektu a případný poznatek.
     Stojí to trochu z předplatného, tak to jde vypnout — a je vidět, co zapsal. */
  function autosave() {
    const radky = [prep('Ukládat do paměti samo', 'Když rozhovor skončí nebo 20 minut nikdo nepíše, Claude si zapíše, co stojí za zapamatování.',
      state.memory_autosave !== false, (on) => ulozTise({memory_autosave: on}))];
    const recent = state.autosave_recent || [];
    if (recent.length) {
      const d = el('details', 'ns-vic');
      d.appendChild(el('summary', null, 'Naposledy uloženo'));
      for (const e of recent) {
        const when = new Date(e.at).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit'});
        const what = e.status === 'saved'
          ? (e.files || []).filter((f) => f !== 'MEMORY.md').map((f) => f.replace(/\.md$/, '')).join(', ')
          : 'nepovedlo se: ' + (e.detail || 'neznámá chyba');
        const r = el('div', 'ns-vic-r');
        r.append(el('span', e.status === 'saved' ? null : 'set-warn', what),
                 el('small', null, [when, (e.projects || []).join(', ')].filter(Boolean).join(' · ')));
        d.appendChild(r);
      }
      radky.push(d);
    }
    return skupina('Paměť', radky);
  }

  /* Napojení (MCP) — na co Claude Code na tomhle stroji dosáhne.
   *
   * Kontrola nečte jen registrace: každý server se opravdu osloví, protože
   * „zaregistrovaný" a „odpovídá" jsou dvě různé věci — konektor s vypršeným
   * přihlášením vypadá v souborech úplně stejně jako ten funkční. Trvá to
   * kolem deseti sekund, tak to počítá server na pozadí a sekce se dokreslí.
   */
  let mcpLast = null;      // poslední doběhlý výsledek, ať sekce mezi otevřeními nebliká

  const MCP_STATES = {
    ok:      ['set-ok', '●', 'připojeno'],
    auth:    ['set-warn', '●', 'chce přihlásit'],
    fail:    ['set-bad', '●', 'nepřipojeno'],
    local:   ['set-dim', '○', 'jen v projektu'],
    pc:      ['set-dim', '○', 'jen na počítači'],
    unknown: ['set-dim', '○', 'neznámý stav'],
  };

  /* ── AI agenti ─────────────────────────────────────────────────────────────
     Kdo je na stroji, kým se otevírají projekty, a jak doinstalovat zbytek.
     Verze se zjišťují spuštěním každého CLI, takže to jede na pozadí stejně
     jako MCP a mezitím je vidět, že se pracuje. */
  let agentsLast = null;

  /* Agent pro nový chat (hub.js, newChatHere): zeptat se pokaždé, nebo vždy tenhle. Model řídí automatika. */
  function novyChatAgent() {
    const cfg = (state && state.config) || {};
    const ready = ((state && state.agents) || []).filter((a) => a.path);
    if (ready.length < 2) return null;
    const def = ready.find((a) => a.id === state.default_agent);
    return radek('Nový chat otevřít v', 'Model se vybírá sám podle úkolu.',
      vyber([['', 'Výchozí' + (def ? ' (' + def.label + ')' : '')], ['zeptat', 'Zeptat se pokaždé'], ...ready.map((a) => [a.id, a.label])],
        cfg.novy_chat_agent || '', (v) => ulozTise({novy_chat_agent: v})));
  }

  /* Kterou AI používat: jen Claude, jen Gemini, nebo obojí. Jedna volba místo
     kombinace „agent pro nový chat“ + „Claude si smí volat Gemini“, ve které se
     lidé ztráceli (Jura, 5. 11. 2026). Hodnota se skládá z existujících nastavení:
       Claude  = nové chaty v Claudovi, Gemini mu nepomáhá,
       Gemini  = nové chaty v Gemini (antigravity),
       Obojí   = u nového chatu výběr Claude / Gemini a Claude si Gemini volá na pomoc. */
  function aiVolba() {
    const wrap = el('div', 'set-rows ai-volba');
    const cfg = (state && state.config) || {};
    const agents = (state && state.agents) || [];
    const gem = agents.find((a) => a.id === 'antigravity');
    const gemOk = !!(gem && gem.path);
    const v = cfg.novy_chat_agent || '';
    const ted = v === 'antigravity' ? 'gemini' : v === 'zeptat' ? 'oboji' : 'claude';
    const MOZNOSTI = [
      ['claude', 'Claude', 'Všechny chaty v Claudovi. Gemini se nepoužívá.'],
      ['gemini', 'Gemini', 'Nové chaty v Gemini (Google AI Pro). Claudeův limit se nečerpá.'],
      ['oboji', 'Obojí', 'U nového chatu si vybereš Claude, nebo Gemini. Claude si navíc Gemini sám zavolá na obrázky, přepisy nahrávek a videa.'],
    ];
    const seg = el('div', 'ai-volba-seg');
    const popis = el('div', 'set-row-desc ai-volba-popis');
    for (const [id, nazev, text] of MOZNOSTI) {
      const b = el('button', 'btn ' + (id === ted ? 'primary' : 'ghost'), nazev);
      b.type = 'button';
      if (id !== 'claude' && !gemOk) {
        b.disabled = true;
        b.title = 'Nejdřív níž Gemini nainstaluj a přihlas.';
      }
      if (id === ted) popis.textContent = text;
      b.onclick = async () => {
        if (id === ted) return;
        seg.querySelectorAll('button').forEach((x) => { x.disabled = true; });
        try {
          // Pomocník Gemini pro Clauda: v „Claude“ vypnout, v „Obojí“ zapnout.
          if (gemOk && id !== 'gemini') await io.api('gemini', {zapnout: id === 'oboji'}).catch(() => null);
          await save({novy_chat_agent: id === 'gemini' ? 'antigravity' : id === 'oboji' ? 'zeptat' : 'claude'});
          io.toast(id === 'claude' ? 'Používá se jen Claude.'
                   : id === 'gemini' ? 'Nové chaty se otevřou v Gemini.'
                   : 'U nového chatu si vybereš Claude, nebo Gemini.');
        } catch (err) { io.toast(err.message); render(); }
      };
      seg.appendChild(b);
    }
    const r = radek('Nový chat otevřít v', '', seg);
    r.querySelector('.set-row-text').appendChild(popis);
    if (!gemOk) {
      r.querySelector('.set-row-text').appendChild(el('div', 'set-row-desc set-dim',
        'Gemini a Obojí půjdou vybrat, až níž Gemini nainstaluješ a přihlásíš.'));
    }
    wrap.appendChild(r);
    return wrap;
  }

  /* Spolupráce modelů: koho z ostatních AI smí hlavní model (Claude) zavolat jako pomocníka.
     Který z nich se na úkol hodí, vybírá Claude sám z jejich seznamu (hub/pomocnici.py,
     tools/pomocnici_mcp.py). Pomocníci smějí měnit soubory v projektu; Ollama jen text. */
  function spoluprace() {
    const body = el('div', 'ns-radky');
    let aktualni = [];
    async function uloz() {
      try { draw(await io.api('pomocnici', {agenti: aktualni})); }
      catch (err) { io.toast(err.message); }
    }
    function draw(st) {
      body.textContent = '';
      aktualni = (st.agenti || []).filter((a) => a.enabled).map((a) => a.id);
      const umi = {ollama: 'Lokální model, jen zpracuje text.'};
      const jsou = (st.agenti || []).filter((a) => a.installed);
      for (const a of jsou) {
        body.appendChild(prep(a.nazev, umi[a.id] || 'Smí měnit soubory v projektu.', a.enabled, (on) => {
          aktualni = on ? [...new Set([...aktualni, a.id])] : aktualni.filter((x) => x !== a.id);
          uloz();
        }));
      }
    }
    io.api('pomocnici').then(draw, (err) => { body.textContent = 'nepodařilo se zjistit: ' + err.message; });
    return body;
  }

  function agenti() {
    const box = section('AI modely', 'V čem se otevírají chaty a koho si smí Claude vzít na pomoc.');
    // Přihlášení Clauda v tomhle počítači; v prostoru na serveru je předplatné u účtu.
    if (!naServeru()) box.appendChild(blok(claudeUcet()));
    const pomoc = () => skupina('Pomocníci Clauda', [spoluprace(), gemini(), jev()],
      'Claude si z povolených vybírá sám podle úkolu. Platí v nově otevřeném chatu.');
    if (!advanced()) {
      box.append(skupina('Nové chaty', [aiVolba()]), pomoc());
      return box;
    }
    const summary = el('div', 'set-row ns-souhrn');
    const list = el('div', 'onb-list');
    const ollama = el('div', 'set-note');
    const check = el('button', 'btn ghost', 'Zkontrolovat znovu');
    check.type = 'button';
    const prehled = el('div', 'ns-blok');
    prehled.append(summary, list, ollama);
    box.append(skupina('Nové chaty', [novyChatAgent()]), pomoc(),
               skupina('Agenti v počítači', [prehled], 'Každý chat jede v jednom z nich. Volba u projektu se pamatuje.'));

    function busy(text) {
      summary.textContent = '';
      summary.append(el('span', 'set-dim', text), check);
      check.disabled = true;
    }

    function openIn(kind, title) {
      close();
      io.openTab({kind, path: state.home, title});
    }

    function row(a, def) {
      const r = el('div', 'onb-row');
      const dot = el('span', a.path ? 'set-ok' : 'set-dim', a.path ? '●' : '○');
      dot.style.color = a.path ? a.color : '';
      const col = el('span', 'onb-col');
      const head = el('span', null, a.label + (/^[\w.+-]*\d[\w.+-]*$/.test(a.version || '') ? '  ' + a.version : ''));
      if (a.id === def) head.appendChild(el('b', 'set-dim', '  · výchozí'));
      col.appendChild(head);
      col.appendChild(el('small', null, a.path
        ? (a.note || a.path)
        : 'není nainstalovaný'));
      if (a.path && a.logged === false) {
        col.appendChild(el('small', 'set-warn', 'nepřihlášený — klikni na Přihlásit'));
      }
      r.append(dot, col, el('span', 'spacer'));

      if (!a.path && a.install) {
        const inst = el('button', 'btn ghost', 'Nainstalovat');
        inst.title = a.install + '\n\nPustí se v tabu, ať je vidět, co se děje.';
        inst.onclick = () => openIn('install:' + a.id, 'instalace: ' + a.label);
        r.appendChild(inst);
      }
      if (a.path && (a.auth || {}).cmd) {
        const auth = el('button', 'btn ghost', 'Přihlásit');
        auth.title = (a.auth.note || a.auth.cmd);
        auth.onclick = () => openIn('auth:' + a.id, 'přihlášení: ' + a.label);
        r.appendChild(auth);
      }
      if (a.path && a.id !== def) {
        const use = el('button', 'btn ghost', 'Jako výchozí');
        use.onclick = async () => {
          await save({default_agent: a.id});
          agentsLast = null;
          load(true);
        };
        r.appendChild(use);
      }
      return r;
    }

    function draw(data) {
      check.disabled = false;
      agentsLast = data;
      const all = data.agents || [];
      const ready = all.filter((a) => a.path);
      summary.textContent = '';
      summary.append(el('span', null, 'Nainstalováno ' + ready.length + ' z ' + all.length), check);
      list.textContent = '';
      for (const a of all) list.appendChild(row(a, data.default));
      // Ollama je zvláštní: nainstalovaná nestačí, musí i běžet — bez toho
      // z ní opencode ani aider nedostanou jediný model.
      const o = data.ollama || {};
      if (!o.installed) {
        ollama.textContent = 'Lokální modely: Ollama není nainstalovaná. ' +
          'S ní umí opencode i aider jet u tebe na počítači, bez placení za tokeny.';
      } else if (!o.running) {
        ollama.textContent = 'Lokální modely: Ollama je nainstalovaná, ale neběží ' +
          '(spusť ollama serve). Dokud neběží, opencode ani aider z ní model nedostanou.';
      } else if (!(o.models || []).length) {
        ollama.textContent = 'Lokální modely: Ollama běží, ale žádný model není ' +
          'stažený (třeba ollama pull qwen2.5-coder).';
      } else {
        ollama.textContent = 'Lokální modely z Ollamy: ' + o.models.join(', ') +
          ' — nabídnou se v bublině u opencode, aidera i v tabu Ollamy.';
      }
    }

    async function load(refresh) {
      busy(refresh ? 'zjišťuji, co je na stroji…' : 'načítám…');
      try {
        let data = await io.api('agents' + (refresh ? '?refresh=1' : ''));
        // Detekce běží na pozadí (spouští se každé CLI s --version), tak se
        // na ni počká stejně jako u MCP — po sekundách, ne blokujícím čekáním.
        for (let i = 0; data.running && i < 40; i++) {
          await new Promise((r) => setTimeout(r, 500));
          data = await io.api('agents');
        }
        if (data.running) { busy('pořád zjišťuji…'); return; }
        draw(data);
      } catch (err) {
        busy('nepodařilo se zjistit: ' + err);
      }
    }

    check.onclick = () => load(true);
    if (agentsLast) draw(agentsLast); else load(false);
    return box;
  }

  /* Jev (TypeSafe) — model, ne agent: neotevírá se v tabu, volá ho Claude
     na hromadná rozhodnutí (skill jev). Postup je u něj, ať ho každý najde
     tam, kde se to vyplňuje; text kroků posílá server (hub/jev.py). */
  function jev() {
    const wrap = el('div', 'svc-card');
    const head = el('div', 'onb-row');
    const dot = el('span', 'set-dim', '○');
    const col = el('span', 'onb-col');
    col.appendChild(el('span', null, 'Jev · TypeSafe AI'));
    const sub = el('small', null, 'načítám…');
    col.appendChild(sub);
    head.append(dot, col, el('span', 'spacer'));
    const toggle = el('button', 'btn ghost', 'Nastavit');
    const off = el('button', 'btn ghost', 'Odpojit');
    off.hidden = true;
    head.append(toggle, off);
    const form = el('div', 'svc-form');
    form.hidden = true;
    wrap.append(head, form);

    function input(label, placeholder, help) {
      const row = el('label', 'mcp-field');
      row.appendChild(el('span', null, label));
      const i = el('input');
      i.type = 'text';
      i.placeholder = placeholder;
      i.autocomplete = 'off';
      i.spellcheck = false;
      row.appendChild(i);
      if (help) row.appendChild(el('small', null, help));
      form.appendChild(row);
      return i;
    }

    function draw(s) {
      dot.className = s.configured ? 'set-ok' : 'set-dim';
      dot.textContent = s.configured ? '●' : '○';
      sub.textContent = s.configured
        ? 'Napojeno přes Cloudflare (účet ' + s.account_id.slice(0, 6) + '…, token ' +
          s.token_hint + '). Claude ho volá na hromadné třídění — stačí mu to říct.'
        : 'Levný model na hromadná rozhodnutí (ano/ne, kategorie, skóre). ' +
          'Claude si ho zavolá třeba na třídění stovek e-mailů.';
      toggle.textContent = s.configured ? 'Změnit údaje' : 'Nastavit';
      off.hidden = !s.configured;

      form.textContent = '';
      const steps = el('ol', 'mcp-steps');
      for (const step of s.setup || []) {
        const li = el('li', 'mcp-step');
        const h = el('div', 'mcp-step-head');
        h.appendChild(el('strong', null, step.title));
        if (step.url) {
          h.appendChild(el('span', 'spacer'));
          const go = el('button', 'btn ghost', step.button || 'Otevřít');
          go.onclick = () => io.open(step.url);
          h.appendChild(go);
        }
        li.appendChild(h);
        li.appendChild(el('div', 'set-note', step.text));
        steps.appendChild(li);
      }
      form.appendChild(steps);
      const acc = input('Account ID', '32 znaků, např. 0123456789abcdef…');
      acc.value = s.account_id || '';
      const tok = input('API token', s.configured ? 'nech prázdné = token zůstane' : 'token z Cloudflare',
        'Uloží se jen k tobě do ~/.claude/jev.json, do prohlížeče se už nevrací.');
      tok.type = 'password';
      const status = el('div', 'set-note');
      const go = el('button', 'btn primary', 'Ověřit a napojit');
      go.onclick = async () => {
        go.disabled = true;
        status.className = 'set-note';
        status.textContent = 'Ověřuju — posílám Jevovi zkušební otázku…';
        try {
          const r = await io.api('jev', {action: 'save', account_id: acc.value,
                                         api_token: tok.value});
          io.toast(r.message || 'Napojeno.');
          form.hidden = true;
          draw(r);
        } catch (err) {
          status.className = 'set-warn';
          status.textContent = err.message;
          go.disabled = false;
        }
      };
      tok.onkeydown = (ev) => { if (ev.key === 'Enter') go.click(); };
      form.append(go, status);
    }

    toggle.onclick = () => {
      form.hidden = !form.hidden;
      if (!form.hidden) (form.querySelector('input') || {focus() {}}).focus();
    };
    off.onclick = async () => {
      if (!(await HubDialog.confirm('Odpojit Jev? Údaje se z tohohle počítače smažou.', {title: 'Odpojit Jev', ok: 'Odpojit'}))) return;
      try { draw(await io.api('jev', {action: 'remove'})); }
      catch (err) { io.toast(err.message); }
    };
    io.api('jev').then(draw).catch((err) => { sub.textContent = 'nepodařilo se zjistit: ' + err.message; });
    return wrap;
  }

  /* Gemini (Google AI Pro) přes Antigravity CLI — pomocník, kterého si Claude
     volá na obrázky, nahrávky, videa a hromadnou práci (mcp__gemini__*,
     hub/gemini.py). Má vlastní týdenní limit, takže šetří ten Claudeův.
     Instalace a přihlášení jedou v tabu stejně jako u agentů; napojení pro
     Clauda pak hub udělá sám, při dalším otevření karty. */
  function gemini() {
    const wrap = el('div', 'svc-card');
    const head = el('div', 'onb-row');
    const dot = el('span', 'set-dim', '○');
    const col = el('span', 'onb-col');
    col.appendChild(el('span', null, 'Gemini · Google AI Pro'));
    const sub = el('small', null, 'zjišťuji…');
    col.appendChild(sub);
    head.append(dot, col, el('span', 'spacer'));
    const inst = el('button', 'btn ghost', 'Nainstalovat');
    const login = el('button', 'btn ghost', 'Přihlásit');
    const again = el('button', 'btn ghost', 'Zkontrolovat');
    head.append(inst, login, again);
    const body = el('div', 'svc-form');
    wrap.append(head, body);

    const openIn = (kind, title) => { close(); io.openTab({kind, path: state.home, title}); };
    inst.onclick = () => openIn('install:antigravity', 'instalace: Gemini');
    login.onclick = () => openIn('auth:antigravity', 'přihlášení: Gemini');
    inst.title = 'Pustí se v tabu, ať je vidět, co se děje.';
    login.title = 'Spustí Gemini (agy) — napoprvé se přihlásíš Google účtem. Pak tab zavři.';

    function draw(s) {
      body.textContent = '';
      body.hidden = !s.installed;
      inst.hidden = s.installed;
      login.hidden = !s.installed || s.logged === true;
      login.className = 'btn ' + (s.installed && s.logged === false ? 'primary' : 'ghost');
      const ok = s.installed && s.logged !== false;
      dot.className = !s.installed ? 'set-dim' : (ok ? 'set-ok' : 'set-warn');
      dot.textContent = s.installed ? '●' : '○';
      if (!s.installed) {
        sub.textContent = 'Gemini od Googlu na předplatném Google AI Pro. Claude si ho zavolá ' +
          'na fotorealistické obrázky, přepis nahrávek a videa — a ušetří svůj týdenní limit.';
      } else if (s.logged === false) {
        sub.textContent = 'Nainstalovaný, ale nepřihlášený — přihlas se svým Google účtem ' +
          '(ten, na kterém máš Google AI Pro).';
      } else {
        sub.textContent = (s.logged ? 'Přihlášený. ' : 'Nainstalovaný; přihlášení je v klíčence ' +
          'systému a ověří ho první volání. ') +
          'Claude ho volá na obrázky, přepisy nahrávek a videí a na hromadnou práci.';
      }
      if (!s.installed) return;
      const r = el('label', 'onb-row');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.checked = s.enabled !== false;
      cb.onchange = async () => {
        cb.disabled = true;
        try { draw(await io.api('gemini', {zapnout: cb.checked})); }
        catch (err) { io.toast(err.message); cb.disabled = false; }
      };
      const c = el('div', 'onb-col');
      c.appendChild(el('span', null, 'Claude si smí volat Gemini'));
      c.appendChild(el('small', null, 'Obrázky, přepis nahrávek, popis videí a hromadná práce ' +
        'jdou na limit Googlu, ne Claudeův. Claude to pozná sám, stačí mu říct, co chceš.'));
      r.append(cb, c);
      body.appendChild(r);
      const notes = [];
      if (s.chyba) notes.push(['set-warn', 'Poslední volání: ' + s.chyba]);
      if (s.cizi) {
        notes.push(['set-warn', 'Napojení jménem „gemini" už máš vlastní — Aladin ho nepřepisuje.']);
      } else if (s.enabled !== false && !s.registered) {
        notes.push(['set-dim', s.test ? 'Zkušební hub napojení pro Clauda nemění.'
          : 'Napojení pro Clauda se zapne, až se Gemini poprvé spustí (Přihlásit).']);
      }
      const t = s.tyden || {};
      const pocty = Object.keys(t).sort().map((k) => k + ' ' + t[k] + '×');
      notes.push(['set-dim', (pocty.length ? 'Tento týden přes Aladina: ' + pocty.join(', ') + '. ' : '') +
        'Limit Google AI Pro: Flash ~2 000–5 000 dotazů týdně, silnější Carbon má limit menší. ' +
        'Kolik zbývá, ukáže /usage v tabu s Gemini.']);
      if (advanced() && s.prikaz) notes.push(['set-dim', 'V terminálu: gemini-pomoc "zadání" [soubor…]']);
      for (const [cls, text] of notes) body.appendChild(el('div', 'set-note ' + cls, text));
    }

    async function load() {
      again.disabled = true;
      try { draw(await io.api('gemini')); }
      catch (err) { sub.textContent = 'nepodařilo se zjistit: ' + err.message; }
      again.disabled = false;
    }
    again.onclick = load;
    load();
    return wrap;
  }

  /* Účet na serveru.
   *
   * Hub běží na dvou místech: na počítači u projektů, na serveru v prostoru,
   * který je jen tvůj. Tahle sekce je to, co je spojuje — a vypadá jinak podle
   * toho, kde se zrovna kreslí:
   *
   *  - na počítači: přihlásit se (adresa → ověřit → heslo), přejít do prostoru
   *    na serveru, odhlásit;
   *  - na serveru: kdo jsi, zpátky na počítač, odhlásit.
   *
   * Přechod mezi nimi je přechod celého okna, ne nová záložka: appka si
   * pamatuje, kde jsi byl naposledy, a příště se otevře tam.
   */
  /* Účet claude.ai, pod kterým je Claude Code přihlášený. Na něm visí
     konektory z claude.ai (Gmail, Drive…) — jiný účet = jiné konektory. */
  function claudeUcet() {
    const wrap = el('div', 'acc-claude');
    wrap.appendChild(el('div', 'set-title plg-podnadpis', 'Předplatné Claude'));
    const radek = el('div', 'mcp-acct');
    radek.appendChild(el('span', 'set-dim', 'Zjišťuji účet…'));
    wrap.appendChild(radek);
    io.api('claude-ucet').then(({account: a}) => {
      radek.textContent = '';
      const col = el('span', 'onb-col');
      if (a && a.email) {
        col.appendChild(el('span', null, a.email));
        col.appendChild(el('small', null, 'Předplatné: ' + (a.plan || 'neznámé') +
          (a.org ? ' · ' + a.org : '') + (a.name ? ' · ' + a.name : '')));
        col.appendChild(el('small', null, 'Konektory z claude.ai patří k tomuhle účtu.'));
      } else {
        col.appendChild(el('span', 'set-warn', 'Aladin není přihlášený ke Claudovi'));
        col.appendChild(el('small', null, 'Bez přihlášení Claude nepracuje a konektory z claude.ai nejsou vidět.'));
      }
      radek.appendChild(col);
      radek.appendChild(el('span', 'spacer'));
      const swap = el('button', 'btn ghost', a && a.email ? 'Přepnout účet' : 'Přihlásit');
      swap.title = 'Přihlásí Claude k jinému účtu. Jiný účet = jiné konektory (třeba druhá gmailová schránka).';
      swap.onclick = () => { close(); io.login(); };
      radek.appendChild(swap);
    }, () => { radek.textContent = ''; radek.appendChild(el('span', 'set-warn', 'Účet se nepodařilo zjistit.')); });
    // Další předplatná pro Claude Code na tomhle počítači (predplatne.js).
    if (window.HubPredplatne && HubPredplatne.lokalBlock) wrap.appendChild(HubPredplatne.lokalBlock(io));
    return wrap;
  }

  /* Jméno na tomhle počítači: ukazuje se v patce panelu vlevo místo jména ze systému
     (pascaljura, Svobodici…). Na serveru jméno drží brána (účet), tam se tohle nekreslí. */
  function mojeJmeno() {
    const cfg = (state && state.config) || {};
    const inp = el('input', 'srv-input');
    inp.type = 'text';
    inp.maxLength = 60;
    inp.placeholder = (state && state.user) || 'Tvoje jméno';
    inp.value = cfg.muj_jmeno || '';
    inp.autocomplete = 'name';
    const ok = el('button', 'btn ghost', 'Uložit');
    const uloz = async () => {
      ok.disabled = true;
      try {
        await io.api('config', {muj_jmeno: inp.value});
        if (state && state.config) state.config.muj_jmeno = inp.value.trim();
        await io.refreshState();
        if (typeof global.renderGreeting === 'function') global.renderGreeting();   // pozdrav na úvodu hned
        io.toast(inp.value.trim() ? 'Jméno uloženo.' : 'Jméno ze systému.');
      } catch (err) { io.toast(err.message); }
      ok.disabled = false;
    };
    ok.onclick = uloz;
    inp.onkeydown = (ev) => { if (ev.key === 'Enter') uloz(); };
    const ovl = el('div', 'ns-pole');
    ovl.append(inp, ok);
    return radek('Jméno', 'Jak ti Aladin říká tady v počítači. Prázdné = jméno ze systému.', ovl);
  }

  const POSTA_PREDVOLBY = [
    {k: 'wedos', nazev: 'WEDOS', host: 'wes1-smtp.wedos.net', port: 587},
    {k: 'seznam', nazev: 'Seznam (Email Profi)', host: 'smtp.seznam.cz', port: 465},
    {k: 'gmail', nazev: 'Gmail / Google Workspace', host: 'smtp.gmail.com', port: 587,
     pozn: 'Gmail chce heslo aplikace (myaccount.google.com/apppasswords), ne běžné heslo.'},
    {k: 'm365', nazev: 'Microsoft 365 / Outlook', host: 'smtp.office365.com', port: 587},
    {k: 'jine', nazev: 'Jiný server', host: '', port: 587},
  ];

  /* Účet. `cast` vrátí jen jeden blok pro jinou stránku (Členové, Weby lidí,
     Chaty na serveru…) — pomocné funkce mají společné. */
  function ucet(cast) {
    const naSrv = naServeru();
    if (cast) {
      return ({clenove, posta: postaServeru, weby: webyLidi, zrcadlo: zrcadloBlok, napojeni: napojeniZeServeru})[cast]();
    }
    const box = section('Účet');
    const body = el('div');            // kdo jsem
    const srv = el('div');             // servery / karty prostoru
    box.appendChild(body);
    box.appendChild(srv);
    if (naSrv && !state.guest) {
      const telefon = el('div');
      box.appendChild(telefon);
      fetch('/gw/whatsapp', {credentials: 'same-origin'}).then((r) => r.json()).then((d) => {
        const t = telefonUctu((d.moje || {}).telefon);
        telefon.append(blok(t, 'Telefon pro WhatsApp'));
      }).catch(() => {});
    }
    /* Kolečko, jméno, e-mail a tlačítka; v prostoru pod tím profilovka (v počítači je v Tento počítač). */
    function profil(prof, inicialy) {
      body.appendChild(skupina('', [prof, naSrv && global.HubProfilovka ? HubProfilovka.nastaveni(inicialy) : null]));
    }

    function busy(text) {
      body.textContent = '';
      srv.textContent = '';
      body.appendChild(el('div', 'set-note', text));
    }

    // ---- hub na serveru ----
    function drawServer() {
      const u = state.config.gateway_user || {};
      const zpet = HubServer.localBack();
      body.textContent = '';
      if (state.guest) {
        // Host v cizím prostoru: účet a zabezpečení tady patří vlastníkovi,
        // svoje má host ve vlastním prostoru (gateway/pristup.py).
        body.appendChild(el('div', 'set-note',
          `Jsi v prostoru ${state.guest.owner_name || '?'} jako „${state.guest.label}“. ` +
          'Svůj účet, heslo a přístupy spravuješ ve vlastním prostoru.'));
        const back = el('button', 'btn primary', 'Zpět do svého');
        back.onclick = async () => {
          back.disabled = true;
          await fetch('/gw/pristup', {method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
            body: JSON.stringify({akce: 'odejit'})}).catch(() => {});
          HubServer.prejdi('/');
        };
        body.appendChild(back);
        return;
      }

      // Kdo jsem: iniciály, jméno, e-mail a role — a odhlášení hned vedle.
      const prof = el('div', 'acc-profile');
      const name = u.name || u.email || '';
      const initials = name.split(/[\s.@]+/).filter(Boolean).slice(0, 2)
        .map((w) => w[0].toUpperCase()).join('');
      prof.appendChild(global.HubProfilovka ? HubProfilovka.vloz(el('span', 'acc-avatar'), initials) : el('span', 'acc-avatar', initials || '?'));
      const col = el('span', 'acc-id');
      col.appendChild(el('strong', null, name));
      col.appendChild(el('small', null, [u.name ? u.email : '',
        u.role === 'admin' ? 'administrátor' : u.statistiky ? 'správce' : u.verejny ? 'externí' : ''].filter(Boolean).join(' · ')));
      prof.appendChild(col);
      const acts = el('span', 'acc-acts');
      const out = el('button', 'btn ghost', 'Odhlásit se');
      out.title = zpet
        ? 'Odhlásí appku z tohoto serveru. Příště se zeptá znovu.'
        : 'Odhlásí tenhle prohlížeč. Ostatní zařízení zůstanou přihlášená.';
      out.onclick = async () => {
        out.disabled = true;
        if (!zpet) { location.href = '/logout'; return; }
        // Cookie okna i token appky jsou tentýž token — brána ho zneplatní
        // jednou. Appka na počítači si ho pak ještě zahodí sama.
        try { await fetch('/logout', {credentials: 'same-origin'}); } catch (_) {}
        HubServer.backTo('logout');
      };
      acts.appendChild(out);
      prof.appendChild(acts);
      profil(prof, initials);

      srv.textContent = '';
      srv.append(blok(HubPredplatne.serverBlock(io), 'Předplatné Claude'), blok(zabezpeceni()), blok(pristup()));
    }

    /* Členové serveru (gateway/tym.py, akce clen-pozvat / clen-znovu) — jen
       administrátor. Přidá člověka e-mailem: brána založí účet a pošle mu pozvánku
       s odkazem na nastavení hesla. Když server e-maily posílat neumí, vrátí
       odkaz a správce ho pošle sám. */
    function clenove() {
      const wrap = el('div', 'acc-sec');
      wrap.appendChild(el('div', 'set-title', 'Členové'));
      wrap.appendChild(el('div', 'set-note',
        'Přidej člověka e-mailem — dojde mu pozvánka s odkazem, přes který si nastaví heslo ' +
        'a zapne ověření v telefonu. Pak má na serveru vlastní prostor.'));
      const gw = async (payload) => {
        const r = await fetch('/gw/tym', payload === undefined ? {credentials: 'same-origin'} : {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
          body: JSON.stringify(payload),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
        return data;
      };
      let mohuAdmin = false;            // přihlášený je hlavní administrátor
      const pridat = el('button', 'btn primary', 'Přidat člena');
      const form = el('div', 'clen-form');
      form.hidden = true;
      const email = el('input', 'set-input');
      email.type = 'email';
      email.placeholder = 'e-mail člověka';
      email.autocomplete = 'off';
      const jmeno = el('input', 'set-input');
      jmeno.placeholder = 'jméno a příjmení (nepovinné)';
      jmeno.autocomplete = 'off';
      const poslat = el('button', 'btn primary', 'Poslat pozvánku');
      const zrusit = el('button', 'btn ghost', 'Zrušit');
      const acts = el('div', 'set-row');
      acts.append(poslat, zrusit);
      // Role a typ nového účtu; administrátora dává jen hlavní (doplní nacti()).
      const roleNova = vyber_('Role', ROLE_CLENA);
      const typNovy = vyber_('Typ účtu', TYPY_CLENA);
      const rolePozn = el('div', 'set-note', '');
      const popisRole = () => {
        if (roleNova.value !== 'user') typNovy.value = 'interni';
        typNovy.disabled = roleNova.value !== 'user';
        rolePozn.textContent = typNovy.value === 'externi' ? POPIS_EXTERNI : POPIS_ROLE[roleNova.value];
      };
      roleNova.onchange = typNovy.onchange = popisRole;
      popisRole();
      const volby = el('div', 'set-row clen-volby');
      volby.append(roleNova, typNovy);
      form.append(email, jmeno, volby, rolePozn, acts);
      const vysledek = el('div', 'clen-vysledek');
      const list = el('div', 'clen-list');
      const head = el('div', 'set-row');
      head.appendChild(pridat);
      wrap.append(head, form, vysledek, list);
      pridat.onclick = () => {
        form.hidden = !form.hidden;
        if (!form.hidden) email.focus();
      };
      zrusit.onclick = () => { form.hidden = true; };

      // Výsledek pozvání: odešlo, nebo odkaz k ručnímu poslání.
      function ukaz(out, kdo) {
        vysledek.textContent = '';
        const co = out.obnova ? 'Odkaz na nové heslo' : 'Pozvánka';
        if (out.poslano) {
          vysledek.appendChild(el('div', 'set-note', co + ' odešel' + (out.obnova ? '' : 'a') + ' na ' + out.email + '.'));
          io.toast(co + ' odešel' + (out.obnova ? '' : 'a') + ' — ' + kdo);
          return;
        }
        if (!out.odkaz) {       // účet s vlastním předplatným: cizímu se odkaz neukazuje
          vysledek.appendChild(el('div', 'set-warn', (out.chyba || 'E-mail neodešel.') +
            ' Účet vznikl; pozvánku pošli znovu, až půjde pošta.'));
          return;
        }
        vysledek.appendChild(el('div', 'set-warn',
          (out.chyba || 'E-mail neodešel.') + ' Pošli ' + kdo + ' tenhle odkaz sám (platí 7 dní):'));
        const row = el('div', 'set-row');
        const pole = el('input', 'set-input');
        pole.readOnly = true;
        pole.value = out.odkaz || '';
        const kop = el('button', 'btn ghost', 'Kopírovat pozvánku');
        kop.onclick = async () => {
          try { await navigator.clipboard.writeText(out.text || out.odkaz); io.toast('Zkopírováno.'); }
          catch (_) { pole.select(); io.toast('Zkopíruj odkaz z pole.'); }
        };
        row.append(pole, kop);
        vysledek.appendChild(row);
      }

      poslat.onclick = async () => {
        const e = email.value.trim();
        if (!e || !e.includes('@')) { io.toast('Vyplň e-mail.'); email.focus(); return; }
        poslat.disabled = true;
        try {
          const out = await gw({akce: 'clen-pozvat', email: e, jmeno: jmeno.value.trim(),
                                role: roleNova.value, typ: typNovy.value});
          email.value = '';
          jmeno.value = '';
          roleNova.value = 'user';
          typNovy.value = 'interni';
          popisRole();
          form.hidden = true;
          ukaz(out, out.email);
          nacti();
        } catch (err) {
          io.toast(err.message);
        } finally {
          poslat.disabled = false;
        }
      };
      email.onkeydown = jmeno.onkeydown = (ev) => { if (ev.key === 'Enter') poslat.click(); };

      async function nacti() {
        let d;
        try { d = await gw(); } catch (err) {
          list.textContent = '';
          list.appendChild(el('div', 'set-note', err.message));
          return;
        }
        list.textContent = '';
        if (!d.posta) {
          list.appendChild(el('div', 'set-note',
            'Server zatím e-maily neposílá — nastav schránku v kartě E-mail serveru, jinak po přidání ' +
            'dostaneš odkaz, který člověku pošleš sám.'));
        }
        mohuAdmin = !!d.majitel;
        const vsichni = (d.lide || []).slice();
        const lide = vsichni.filter((c) => !c.archivovany).sort((a, b) =>
          (b.role === 'admin') - (a.role === 'admin') || (a.name || a.email).localeCompare(b.name || b.email, 'cs'));
        if (d.dvafa) list.appendChild(dvafaPravidlo(d.dvafa, lide.filter((c) => !c.blokovany)));
        if (d.spravuje_predplatne) list.appendChild(serverBlok());
        list.appendChild(brzdaBlok(d));
        const adm = roleNova.querySelector('option[value="admin"]');
        adm.hidden = adm.disabled = !d.majitel;
        for (const c of lide) {
          const row = el('div', 'set-row clen-row');
          const kdo = el('div', 'clen-kdo');
          kdo.appendChild(el('div', null, c.name || c.email));
          const stav = c.blokovany ? 'zablokovaný'
            : c.pozvanka ? (c.prihlasen ? 'čeká odkaz na nové heslo' : 'pozvánka čeká na přijetí')
            : (c.prihlasen ? 'aktivní' : 'ještě se nepřihlásil');
          // Povinné 2FA (gateway/dvafa.py): kdo ho má, kdo ne a do kdy.
          const dvafaStav = c.blokovany ? '' : c.overeni ? '2FA ✓'
            : c.overeni_do ? 'bez 2FA — do ' + new Date(c.overeni_do * 1000).toLocaleDateString('cs-CZ')
            : 'bez 2FA';
          kdo.appendChild(el('div', 'set-note',
            [c.name ? c.email : '', roleSlovy(c),
             c.z_registrace && c.pozvanka && !c.prihlasen ? 'čeká na potvrzení e-mailu' : stav].filter(Boolean).join(' · ')));
          if (c.zdroj) {
            kdo.appendChild(el('div', 'set-note', 'Claude: ' + (c.zdroj === 'server'
              ? 'předplatné serveru' : 'osobní' + (c.ma_predplatne ? ' (vlastní předplatné)' : ''))));
          }
          if (dvafaStav) kdo.appendChild(el('div', c.overeni ? 'set-note' : 'set-note clen-bez-2fa', dvafaStav));
          if (c.zamceny) {
            kdo.appendChild(el('div', 'set-warn clen-zamek', 'Přihlášení zamčené po špatných pokusech'));
          }
          row.appendChild(kdo);
          if (!c.blokovany && !c.overeni && !c.prihlasen && c.id !== d.ja && smiUcet(c, d)) {
            const znovu = el('button', 'btn ghost', 'Poslat pozvánku znovu');
            znovu.onclick = async () => {
              znovu.disabled = true;
              try { ukaz(await gw({akce: 'clen-znovu', id: c.id}), c.name || c.email); nacti(); }
              catch (err) { io.toast(err.message); znovu.disabled = false; }
            };
            row.appendChild(znovu);
          }
          list.appendChild(row);
          if (c.id !== d.ja && maCoSpravovat(c, d)) list.appendChild(spravovat(c, row, d));
        }
        // Archive: collapsed, restore with one click.
        const archiv = vsichni.filter((c) => c.archivovany);
        if (archiv.length) {
          const det = el('details', 'clen-archiv');
          if (otevrenyClen && archiv.some((c) => c.id === otevrenyClen)) det.open = true;
          det.appendChild(el('summary', null, 'Archiv · ' + archiv.length));
          for (const c of archiv) {
            const row = el('div', 'set-row clen-row');
            const kdo = el('div', 'clen-kdo');
            kdo.appendChild(el('div', null, c.name || c.email));
            kdo.appendChild(el('div', 'set-note', [c.name ? c.email : '', 'archivovaný — data zůstávají'].filter(Boolean).join(' · ')));
            row.appendChild(kdo);
            const vratit = el('button', 'btn ghost', 'Vrátit z archivu');
            vratit.onclick = async () => {
              vratit.disabled = true;
              try { await gw({akce: 'archivovat', id: c.id, zapnout: false}); io.toast((c.name || c.email) + ' je zpět.'); nacti(); }
              catch (err) { io.toast(err.message); vratit.disabled = false; }
            };
            row.appendChild(vratit);
            det.appendChild(row);
            if (c.id !== d.ja && maCoSpravovat(c, d)) det.appendChild(spravovat(c, row, d));
          }
          list.appendChild(det);
        }
      }

      /* Předplatné serveru (gateway/tym.py, server-*): jeden seznam pro celý
         server, spravuje ho každý administrátor. Token a klíč API se sem jen
         vkládají, zpátky je server nevydá. */
      const SERVER_STAV = {
        chybi: 'Aktivní předplatné je odebrané. Účty na předplatném serveru teď nemají na čem jet — vyber jiné.',
        neplatne: 'Přihlášení aktivního předplatného neplatí. Připoj ho znovu, nebo vyber jiné.',
        zadne: 'Server zatím nemá předplatné ani klíč API. Kdo nemá vlastní, přihlašuje se sám.',
        porucha: 'Uložená předplatná serveru jsou poškozená (server.json) a nejde je přečíst.',
      };
      function serverBlok() {
        const box = el('div', 'clen-dvafa clen-server');
        box.appendChild(el('div', 'set-title', 'Předplatné serveru'));
        box.appendChild(el('div', 'set-note', 'Jedno společné pro všechny, kdo mají v Nastavení → Účet zvolené ' +
          '„Předplatné serveru“; limit mají dohromady. V aplikaci token nikdo nepřečte, v prostorech, ' +
          'které na něm jedou, ale je — stejně jako každé přihlášení Clauda.'));
        const telo = el('div', null, 'Zjišťuji…');
        box.appendChild(telo);
        const volej = async (payload, hotovo) => {
          try {
            const s = await gw(payload);
            kresli(s);
            if (hotovo) io.toast(typeof hotovo === 'function' ? hotovo(s) : hotovo);
            return s;
          } catch (err) { io.toast(err.message); return null; }
        };
        const tlacitko = (text, run, cls) => {
          const b = el('button', cls || 'btn ghost', text);
          b.onclick = run;
          return b;
        };
        const ptej = async (text, title, ok, danger) => (global.HubDialog && global.HubDialog.confirm
          ? global.HubDialog.confirm(text, {title, ok, danger}) : confirm(text));
        let pokusy = 0;
        function polozka(it, s) {
          const api = it.id === 'api';
          const on = s.aktivni === it.id;
          const r = el('div', 'pd-item' + (on ? ' on' : ''));
          const main = el('div', 'pd-main');
          const name = el('div', 'pd-name');
          name.appendChild(el('span', 'pd-label', it.label));
          if (on) name.appendChild(el('span', 'pd-tag', 'používá se'));
          main.appendChild(name);
          const l = (s.limity || {})[it.id];
          if (l && l.ok) {
            const pct = (o) => (o && typeof o.pct === 'number' ? Math.round(o.pct) + ' %' : '—');
            main.appendChild(el('div', 'pd-sub', 'týden ' + pct(l.week) + ' · 5 h ' + pct(l.session)));
          } else if (l) {
            main.appendChild(el('div', 'pd-sub warn', l.chyba || 'Limit se nepodařilo zjistit.'));
          }
          const tl = el('div', 'clen-server-tl');
          if (!on) {
            tl.appendChild(tlacitko('Používat', async () => {
              if (!(await ptej('Všechny účty na předplatném serveru přejdou na „' + it.label +
                  '“. Rozdělaná práce doběhne na původním.', 'Přepnout předplatné serveru?', 'Přepnout'))) return;
              volej({akce: 'server-aktivovat', id_predplatneho: it.id}, 'Server teď jede na „' + it.label + '“.');
            }));
          }
          if (api) {
            tl.appendChild(tlacitko('Odebrat', async () => {
              if (!(await ptej('Klíč se ze serveru smaže.' + (on ? ' Je právě aktivní: účty na předplatném serveru ' +
                  'nebudou mít na čem jet, dokud nevybereš jiné.' : ''), 'Odebrat klíč API serveru?', 'Odebrat', true))) return;
              volej({akce: 'server-klic-smazat'}, 'Klíč API odebraný.');
            }));
          } else {
            tl.appendChild(tlacitko('Přejmenovat', async () => {
              const nazev = global.HubDialog && global.HubDialog.prompt
                ? await global.HubDialog.prompt('Jak se má předplatné jmenovat?', it.label, {title: 'Název předplatného', ok: 'Uložit'})
                : prompt('Název předplatného', it.label);
              if (nazev && nazev.trim()) volej({akce: 'server-prejmenovat', id_predplatneho: it.id, nazev: nazev.trim()});
            }));
            tl.appendChild(tlacitko('Odebrat', async () => {
              if (!(await ptej('Token se ze serveru smaže.' + (on ? ' Je právě aktivní: účty na předplatném serveru ' +
                  'nebudou mít na čem jet, dokud nevybereš jiné.' : ''), 'Odebrat „' + it.label + '“?', 'Odebrat', true))) return;
              volej({akce: 'server-odebrat', id_predplatneho: it.id}, 'Odebráno.');
            }));
          }
          if (tl.children.length) main.appendChild(tl);
          r.appendChild(main);
          return r;
        }
        /* Externí účty po jednom: kdo má i svoje další účty vedené jako externí,
           pustí je na předplatné serveru tady. Hromadně to schválně nejde. */
        const JEDE = {server: 'předplatné serveru', vlastni: 'vlastní předplatné', klic: 'klíč API', nic: 'nic, musí se přihlásit'};
        function externiBlok(s) {
          if (!(s.externi || []).length) return null;
          const b = el('div', 'clen-externi');
          b.append(el('div', 'clen-externi-nadpis', 'Externí účty na předplatném serveru'),
            el('div', 'set-note', 'Zapni ty, které jsou tvoje a používáš je jen ty. Ostatní externí ať jedou ' +
              'na vlastním předplatném nebo na klíči API.'));
          for (const c of s.externi) {
            const kdo = c.name || c.email;
            const l = el('label', 'clen-volba');
            const i = el('input');
            i.type = 'checkbox';
            i.checked = c.povoleno;
            i.onchange = async () => {
              const on = i.checked;
              if (on && !(await ptej(kdo + ' pojede na předplatném serveru a bude čerpat ze společného limitu. ' +
                  'Je to tvůj vlastní účet, který nepoužívá nikdo jiný?', 'Pustit na předplatné serveru?', 'Ano, je můj'))) {
                i.checked = false;
                return;
              }
              i.disabled = true;
              try {
                await gw({akce: 'predplatne-povolit', id: c.id, zapnout: on});
                io.toast(kdo + (on ? ' jede na předplatném serveru.' : ' už na předplatném serveru nejede.'));
                nacti();
              } catch (err) { io.toast(err.message); i.checked = !on; i.disabled = false; }
            };
            const t = el('span', 'clen-externi-kdo');
            t.append(el('span', null, kdo),
              el('span', 'set-note', [c.name ? c.email : '', 'jede na: ' + (JEDE[c.jede] || '—')].filter(Boolean).join(' · ')));
            l.append(i, t);
            b.appendChild(l);
          }
          return b;
        }
        function kresli(s) {
          telo.textContent = '';
          if (SERVER_STAV[s.stav]) {
            telo.appendChild(el('div', s.stav === 'zadne' ? 'set-note' : 'set-warn', SERVER_STAV[s.stav]));
          }
          if (s.chyba) telo.appendChild(el('div', 'set-warn', s.chyba));
          if (s.kredit && s.kredit.dosel) {
            const k = el('div', 'clen-kredit');
            k.append(el('b', null, 'Na klíči API došel kredit.'),
              ' Claude teď neodpovídá: ' + s.kredit.lide.join(', ') + '. ');
            const a = el('a', null, 'Dobít kredit');
            a.href = s.kredit.odkaz;
            a.target = '_blank';
            a.rel = 'noopener';
            k.appendChild(a);
            telo.appendChild(k);
          }
          const items = (s.items || []).concat(s.klic_api ? [{id: 'api', label: 'Klíč API serveru'}] : []);
          if (items.length) {
            const seznam = el('div', 'pd-list');
            for (const it of items) seznam.appendChild(polozka(it, s));
            telo.appendChild(seznam);
          }
          const akce = el('div', 'clen-server-tl');
          akce.appendChild(tlacitko('+ Přidat přihlášením', async () => {
            const r = await HubPredplatne.pridatServeru(io);
            if (r && r.done) volej({akce: 'server-stav'}, 'Předplatné serveru je přidané.');
          }, items.length ? 'btn ghost' : 'btn primary'));
          const token = el('input', 'set-input');
          token.type = 'password';
          token.autocomplete = 'new-password';
          token.placeholder = 'nebo token z claude setup-token';
          token.setAttribute('aria-label', 'Token předplatného serveru');
          const radek = el('div', 'clen-server-token');
          radek.append(token, tlacitko('Připojit', async () => {
            if (!token.value.trim()) { io.toast('Vlož token.'); token.focus(); return; }
            await volej({akce: 'server-pridat', token: token.value.trim()}, 'Předplatné serveru je přidané.');
          }));
          const vsichni = tlacitko('Přepnout všechny na předplatné serveru', async () => {
            const n = s.zmeni;
            if (!(await ptej('Na předplatné serveru se přepne ' + n + (n === 1 ? ' účet' : n < 5 ? ' účty' : ' účtů') +
                '. Vlastní předplatná zůstanou uložená a každý se může přepnout zpátky.',
                'Přepnout všechny?', 'Přepnout'))) return;
            const out = await volej({akce: 'vsichni-na-server'}, (o) => 'Přepnuto účtů: ' + o.prepnuto + '.');
            if (out) nacti();
          });
          // Jen na server, na kterém je na čem jet, a když je koho přepnout.
          vsichni.disabled = !s.zmeni || !['ok', 'api'].includes(s.stav);
          const klic = el('input', 'set-input');
          klic.type = 'password';
          klic.autocomplete = 'new-password';
          klic.placeholder = s.klic_api ? 'nový klíč API (nahradí uložený)' : 'klíč API (sk-ant-api…)';
          klic.setAttribute('aria-label', 'Klíč API serveru');
          const radekKlic = el('div', 'clen-server-token');
          radekKlic.append(klic, tlacitko('Uložit klíč', async () => {
            if (!klic.value.trim()) { io.toast('Vlož klíč.'); klic.focus(); return; }
            await volej({akce: 'server-klic-ulozit', klic: klic.value.trim()}, 'Klíč API je uložený.');
          }));
          const ext = externiBlok(s);
          if (ext) telo.appendChild(ext);
          telo.append(el('div', 'set-note', 'Přihlášením předplatným'), akce, radek,
            el('div', 'set-note', 'Klíčem API — platí se podle spotřeby (console.anthropic.com → API keys)'),
            radekKlic, vsichni);
          if (s.limity_pocita && pokusy++ < 4) {
            setTimeout(() => { if (box.isConnected && !token.value) volej({akce: 'server-stav'}); }, 3000);
          }
        }
        volej({akce: 'server-stav'}).then((s) => { if (!s) telo.textContent = 'Nepodařilo se načíst.'; });
        return box;
      }

      /* Brzda sdíleného předplatného (gateway/brzda.py), pro celý server. */
      function brzdaBlok(d) {
        const zapnuta = !!d.brzda;
        const box = el('div', 'clen-dvafa clen-brzda');
        box.appendChild(el('div', 'set-note', 'Brzda sdíleného předplatného: ' + (zapnuta ? 'zapnutá' : 'vypnutá') +
          '. Ať jeden člověk nevyčerpá společný limit dlouho před obnovením — platí jen pro účty na předplatném serveru.'));
        box.appendChild(el('div', 'set-note', 'Nejvýš smí být vyčerpáno: 4 h a víc před obnovením 5hodinového limitu 50 %, ' +
          '3 h 75 %, 2 h 90 %, 1 h 95 %, 30 min 98 %, 15 min 99 %, 5 min 99,5 %. Týdenní limit má stejný tvar ' +
          'roztažený na 7 dní (50 % do 5,6 dne před obnovením, 90 % 2,8 dne). Rozdělaná práce doběhne, nová zpráva počká.'));
        const rezim = vyber_('Brzda sdíleného předplatného', [['0', 'Vypnutá'], ['1', 'Zapnutá']]);
        rezim.value = zapnuta ? '1' : '0';
        rezim.onchange = async () => {
          rezim.disabled = true;
          if (!(await uloz({zapnout: rezim.value === '1'}))) { rezim.disabled = false; rezim.value = zapnuta ? '1' : '0'; }
        };
        const uloz = async (zmena) => {
          try {
            await gw(Object.assign({akce: 'brzda'}, zmena));
            io.toast('Uloženo.');
            nacti();
            return true;
          } catch (err) { io.toast(err.message); return false; }
        };
        const row = el('div', 'set-row');
        row.appendChild(rezim);
        box.appendChild(row);
        // Pro koho: všichni na předplatném serveru, nebo zaškrtnuté účty.
        box.appendChild(el('div', 'set-note', 'Pro koho'));
        const pro = vyber_('Pro koho brzda platí', [['vsichni', 'Všechny na předplatném serveru'], ['vybrane', 'Jen vybrané účty']]);
        pro.value = d.brzda_pro || 'vsichni';
        const radekPro = el('div', 'set-row');
        radekPro.appendChild(pro);
        box.appendChild(radekPro);
        const vyber = el('div', 'clen-brzda-ucty');
        const zaskrtnute = new Set(d.brzda_ucty || []);
        const seznam = el('div', 'clen-brzda-seznam');
        for (const c of (d.lide || []).filter((x) => !x.archivovany)) {
          const l = el('label', 'clen-brzda-ucet');
          const ch = el('input');
          ch.type = 'checkbox';
          ch.checked = zaskrtnute.has(c.id);
          ch.onchange = () => { if (ch.checked) zaskrtnute.add(c.id); else zaskrtnute.delete(c.id); };
          const kdo = el('span');
          kdo.appendChild(el('span', 'clen-brzda-jmeno', c.name || c.email));
          if (c.name) kdo.appendChild(el('span', 'set-dim', c.email));
          l.append(ch, kdo);
          seznam.appendChild(l);
        }
        const ulozit = el('button', 'btn ghost', 'Uložit výběr');
        ulozit.onclick = async () => {
          if (!zaskrtnute.size) { io.toast('Zaškrtni aspoň jeden účet.'); return; }
          ulozit.disabled = true;
          if (!(await uloz({pro: 'vybrane', ucty: [...zaskrtnute]}))) ulozit.disabled = false;
        };
        vyber.append(seznam, ulozit);
        vyber.hidden = pro.value !== 'vybrane';
        box.appendChild(vyber);
        pro.onchange = () => {
          vyber.hidden = pro.value !== 'vybrane';
          if (pro.value === 'vsichni' && d.brzda_pro === 'vybrane') uloz({pro: 'vsichni'});
        };
        return box;
      }

      /* Povinné dvoufázové ověření pro celý server (gateway/dvafa.py, tym.py
         dvafa-pravidlo): přepínač, odklad a kdo ho ještě nemá. Zapnout ho
         může jen administrátor, který ho sám má (brána to hlídá). */
      function dvafaPravidlo(p, lide) {
        const box = el('div', 'clen-dvafa');
        const maji = lide.filter((c) => c.overeni).length;
        box.appendChild(el('div', 'set-note', 'Dvoufázové ověření: ' +
          (p.povinne ? 'povinné pro všechny' + (p.odklad_dni ? ', odklad ' + p.odklad_dni + ' dní' : ', bez odkladu')
            : 'dobrovolné') + ' · zapnuté má ' + maji + ' z ' + lide.length + '.'));
        const bez = lide.filter((c) => !c.overeni && c.prihlasen);
        if (p.povinne && bez.length) {
          box.appendChild(el('div', 'set-warn', 'Ještě bez ověření: ' + bez.map((c) => c.name || c.email).join(', ') +
            (p.odklad_dni ? ' — po odkladu se přihlásí jen s ním.' : ' — při dalším přihlášení si ho musí nastavit.')));
        }
        const row = el('div', 'set-row');
        const rezim = el('select', 'set-input');
        for (const [v, t] of [['1', 'Povinné pro všechny'], ['0', 'Dobrovolné']]) {
          const o = el('option', null, t);
          o.value = v;
          rezim.appendChild(o);
        }
        rezim.value = p.povinne ? '1' : '0';
        const odklad = el('select', 'set-input');
        for (const n of [0, 3, 7, 14, 30]) {
          const o = el('option', null, n ? 'odklad ' + n + ' dní' : 'bez odkladu');
          o.value = String(n);
          odklad.appendChild(o);
        }
        odklad.value = String([0, 3, 7, 14, 30].includes(p.odklad_dni) ? p.odklad_dni : 0);
        odklad.title = 'Kolik dní smí člověk bez ověření pracovat, než ho musí zapnout. Počítá se od uložení.';
        const ulozit = el('button', 'btn', 'Uložit');
        const sync = () => { odklad.disabled = rezim.value !== '1'; };
        rezim.onchange = sync;
        sync();
        ulozit.onclick = async () => {
          const povinne = rezim.value === '1';
          if (!povinne && !(await potvrdTym('Dvoufázové ověření přestane být povinné: kdo ho nemá, ' +
            'přihlásí se jen heslem. Opravdu?', 'Vypnout povinnost'))) return;
          ulozit.disabled = true;
          try {
            await gw({akce: 'dvafa-pravidlo', povinne, odklad_dni: Number(odklad.value)});
            io.toast(povinne ? 'Uloženo — ověření je povinné.' : 'Uloženo — ověření je dobrovolné.');
            nacti();
          } catch (err) { io.toast(err.message); ulozit.disabled = false; }
        };
        row.append(rezim, odklad, ulozit);
        box.appendChild(row);
        return box;
      }
      const potvrdTym = async (text, ok) => (global.HubDialog && global.HubDialog.confirm
        ? global.HubDialog.confirm(text, {title: 'Dvoufázové ověření', ok, danger: true})
        : confirm(text));

      /* Spravovat účet člena: odemknout přihlášení, vynulovat ověření v telefonu,
         odkaz na nové heslo, zablokovat. Brána: /gw/tym akce odemknout / overeni /
         heslo-odkaz / blokovat (gateway/tym.py). */
      let otevrenyClen = null;
      // Účet hlavního administrátora mění jen on, ostatních administrátorů
      // (přístup do účtu) jen hlavní (brána to hlídá).
      const smiUcet = (c, d) => d.majitel || (!c.majitel && c.role !== 'admin');
      const maCoSpravovat = (c, d) => d.majitel || !c.majitel;
      function spravovat(c, row, d) {
        const panel = el('div', 'clen-sprava');
        // Stays open across nacti() (every action reloads the list).
        panel.hidden = otevrenyClen !== c.id;
        const prepinac = el('button', 'btn ghost' + (panel.hidden ? '' : ' on'), 'Spravovat');
        prepinac.onclick = () => {
          panel.hidden = !panel.hidden;
          otevrenyClen = panel.hidden ? null : c.id;
          prepinac.classList.toggle('on', !panel.hidden);
          prepinac.setAttribute('aria-expanded', String(!panel.hidden));
          // The opened panel may sit below the fold of the settings pane.
          if (!panel.hidden) panel.scrollIntoView({block: 'nearest', behavior: 'smooth'});
        };
        row.appendChild(prepinac);
        const kdo = c.name || c.email;
        const akce = async (btn, payload, hotovo) => {
          btn.disabled = true;
          try {
            const out = await gw(Object.assign({id: c.id}, payload));
            if (hotovo) hotovo(out);
            nacti();
          } catch (err) {
            io.toast(err.message);
            btn.disabled = false;
          }
        };
        const potvrd = async (text, ok) => (global.HubDialog && global.HubDialog.confirm
          ? global.HubDialog.confirm(text, {title: kdo, ok, danger: true})
          : confirm(text));
        const radek = (popis, btn) => {
          const r = el('div', 'clen-sprava-radek');
          r.append(el('div', 'set-note', popis), btn);
          panel.appendChild(r);
        };
        if (!c.majitel && (d.majitel || c.role !== 'admin')) roleATyp(c, kdo, akce, potvrd, radek);
        if (d.spravuje_predplatne) predplatneClena(c, kdo, panel, potvrd);
        if (!d.majitel && c.majitel) return panel;
        if (c.zamceny) {
          const b = el('button', 'btn', 'Odemknout přihlášení');
          b.onclick = () => akce(b, {akce: 'odemknout'}, () => io.toast('Odemčeno — ' + kdo + ' to může zkusit znovu.'));
          radek('Po několika špatných heslech nebo kódech se přihlášení na chvíli zamkne.', b);
        }
        if (!c.blokovany && (c.overeni || !c.pozvanka) && smiUcet(c, d)) {
          const b = el('button', 'btn', 'Poslat odkaz na nové heslo');
          b.onclick = () => akce(b, {akce: 'heslo-odkaz'}, (out) => ukaz(out, kdo));
          radek('Zapomenuté heslo: přijde e-mail s odkazem, staré heslo platí, dokud ho nepoužije.', b);
        }
        if (!smiUcet(c, d)) return panel;
        if (c.overeni) {
          const b = el('button', 'btn', 'Vynulovat ověření v telefonu');
          b.onclick = async () => {
            if (!(await potvrd('Ztracený nebo nový telefon: ověření kódem se smaže a ' + kdo +
              ' bude odhlášen(a) ze všech zařízení. Při dalším přihlášení si ho nastaví znovu.', 'Vynulovat'))) return;
            akce(b, {akce: 'overeni'}, () => io.toast('Ověření vynulováno — ' + kdo + ' si ho nastaví při přihlášení.'));
          };
          radek('Ověření kódem z aplikace v mobilu je zapnuté.', b);
        }
        if (!c.archivovany) {
          const blok = el('button', 'btn ghost', c.blokovany ? 'Znovu aktivovat účet' : 'Deaktivovat účet');
          blok.onclick = async () => {
            if (!c.blokovany && !(await potvrd('Účet se deaktivuje: ' + kdo + ' se nepřihlásí a jeho prostor se zastaví. ' +
              'Data zůstanou a kdykoli ho znovu aktivuješ.', 'Deaktivovat'))) return;
            akce(blok, {akce: 'blokovat', zapnout: !c.blokovany}, () => io.toast(c.blokovany ? 'Znovu aktivní.' : 'Deaktivováno.'));
          };
          radek(c.blokovany ? 'Účet je deaktivovaný, nepřihlásí se.' : 'Dočasně — dovolená, podezřelá aktivita. Jde vrátit.', blok);
          const arch = el('button', 'btn ghost', 'Archivovat');
          arch.onclick = async () => {
            if (!(await potvrd(kdo + ' se deaktivuje a zmizí ze seznamů do Archivu. Data zůstávají, z archivu ho jedním klikem vrátíš.', 'Archivovat'))) return;
            akce(arch, {akce: 'archivovat', zapnout: true}, () => io.toast('Archivováno.'));
          };
          radek('Člověk skončil, ale data chceš zachovat. Zmizí ze Členů i Statistik.', arch);
        }
        const zrus = el('button', 'btn danger', 'Zrušit účet');
        zrus.onclick = async () => {
          const e = (c.email || '').toLowerCase();
          const odp = global.HubDialog && global.HubDialog.prompt
            ? await global.HubDialog.prompt('Účet ' + kdo + ' se smaže natrvalo, jeho prostor se zastaví a odpojí ze všech sdílení. ' +
                'Složka s daty se odloží stranou (_smazany-…), jde obnovit jen ručně na serveru. Pro potvrzení napiš e-mail: ' + c.email,
                '', {title: 'Zrušit účet', ok: 'Zrušit účet', danger: true})
            : prompt('Pro zrušení napiš e-mail: ' + c.email);
          if (odp == null) return;
          if (String(odp).trim().toLowerCase() !== e) { io.toast('E-mail nesouhlasí, účet zůstává.'); return; }
          akce(zrus, {akce: 'zrusit', potvrzeni: String(odp).trim()}, () => io.toast('Účet ' + kdo + ' je zrušený.'));
        };
        radek('Nevratné. Data se odloží stranou, ne smažou; účet i přihlášení zaniknou.', zrus);
        return panel;
      }
      /* Role a typ člena. Roli administrátora dává a bere jen hlavní (brána to hlídá). */
      function roleATyp(c, kdo, akce, potvrd, radek) {
        const dnes = c.role === 'admin' ? 'admin' : c.statistiky ? 'spravce' : 'user';
        const prepni = (sel, puvodni, popis, payload, otazka, ok) => {
          sel.onchange = async () => {
            if (!(await potvrd(otazka(sel.value), ok))) { sel.value = puvodni; return; }
            await akce(sel, payload(sel.value), () => io.toast('Uloženo.'));
            sel.value = puvodni;            // po úspěchu seznam překreslí nacti()
          };
          radek(popis, sel);
        };
        if (!c.verejny) {
          const sel = vyber_('Role', ROLE_CLENA.filter(([v]) => v !== 'admin' || mohuAdmin || dnes === 'admin'));
          sel.value = dnes;
          prepni(sel, dnes, 'Role: ' + POPIS_ROLE[dnes], (v) => ({akce: 'role', role: v}),
            (v) => kdo + ' bude ' + {admin: 'administrátor', spravce: 'správce', user: 'člen'}[v] + '. ' + POPIS_ROLE[v],
            'Změnit roli');
        }
        if (dnes === 'user') {
          const puvodni = c.verejny ? 'externi' : 'interni';
          const sel = vyber_('Typ účtu', TYPY_CLENA);
          sel.value = puvodni;
          prepni(sel, puvodni, c.verejny ? POPIS_EXTERNI : 'Interní: patří do týmu.', (v) => ({akce: 'typ', typ: v}),
            (v) => (v === 'externi' ? kdo + ' bude externí. ' + POPIS_EXTERNI : kdo + ' bude interní a uvidí tým i firemní poznámky.') +
              ' Spuštěný prostor se restartuje.', 'Změnit typ');
        }
      }

      /* Předplatné člena (jen kdo má právo). Token se sem jen vkládá, zpět ho server nevydá. */
      function predplatneClena(c, kdo, panel, potvrd) {
        const box = el('div', 'clen-predplatne');
        panel.appendChild(box);
        let otevreno = false;
        const otevrit = el('button', 'btn', 'Předplatné Claude');
        const hlava = el('div', 'clen-sprava-radek');
        hlava.append(el('div', 'set-note', 'Na čem jede Claude a jeho vlastní předplatná.'), otevrit);
        const telo = el('div');
        box.append(hlava, telo);
        const volej = async (payload) => {
          try { kresli(await gw(Object.assign({id: c.id}, payload))); return true; }
          catch (err) { io.toast(err.message); return false; }
        };
        const radek = (popis, ...tlacitka) => {
          const r = el('div', 'clen-sprava-radek');
          const t = el('div', 'clen-server-tl');
          t.append(...tlacitka);
          r.append(el('div', 'set-note', popis), t);
          telo.appendChild(r);
        };
        const tlacitko = (text, run, cls) => {
          const b = el('button', cls || 'btn ghost', text);
          b.onclick = run;
          return b;
        };
        function kresli(s) {
          telo.textContent = '';
          if (s.chyba) telo.appendChild(el('div', 'set-warn', s.chyba));
          if (c.verejny) {
            radek(s.server_povolen ? 'Externí účet smí na předplatné serveru.'
              : 'Externí účet na předplatném serveru sám nejede.',
              tlacitko(s.server_povolen ? 'Zakázat předplatné serveru' : 'Povolit předplatné serveru', async () => {
                if (!s.server_povolen && !(await potvrd(kdo + ' pojede na předplatném serveru a jeho token bude ' +
                    'v prostoru účtu. Povolit?', 'Povolit'))) return;
                volej({akce: 'predplatne-povolit', zapnout: !s.server_povolen});
              }));
          }
          // Jeden seznam, na čem účet jede: server a jeho osobní (jen názvy).
          const volby = s.predplatna.map((it) => ({id: it.id, label: it.label, osobni: true,
            active: s.zdroj === 'vlastni' && it.active}));
          if (!volby.length && s.vlastni_jine) {
            volby.push({id: 'vlastni', label: s.vlastni_jine === 'klic' ? 'Vlastní klíč API' : 'Vlastní přihlášení v prostoru',
              active: s.zdroj === 'vlastni'});
          }
          const maServer = s.server_povolen && (s.server_dostupny || s.zdroj === 'server');
          if (maServer) volby.unshift({id: 'server', label: 'Předplatné serveru', active: s.zdroj === 'server'});
          if (volby.length) telo.appendChild(el('div', 'set-note', 'Claude jede na:'));
          else telo.appendChild(el('div', 'set-note', 'Žádné předplatné, ze kterého vybrat.'));
          for (const v of volby) {
            const r = el('div', 'clen-sprava-radek');
            const l = el('label', 'clen-volba');
            const i = el('input');
            i.type = 'radio';
            i.name = 'zdroj-' + c.id;
            i.checked = v.active;
            i.onchange = async () => {
              const payload = v.osobni ? {akce: 'predplatne-aktivovat', id_predplatneho: v.id}
                : {akce: 'predplatne-zdroj', zdroj: v.id};
              if (await volej(payload)) io.toast('Přepnuto.');
              else kresli(s);
            };
            l.append(i, el('span', null, v.label));
            r.appendChild(l);
            if (v.osobni) {
              r.appendChild(tlacitko('Odebrat', async () => {
                let dalsi = '';
                const jine = v.active ? volby.filter((x) => x.id !== v.id && x.id !== 'vlastni' &&
                  (x.id !== 'server' || s.server_dostupny)) : [];
                if (jine.length > 1) {
                  dalsi = await global.HubPredplatne.vyberDalsi(v.label, jine);
                  if (!dalsi) return;
                } else {
                  dalsi = jine.length ? jine[0].id : '';
                  if (!(await potvrd('Token účtu ' + kdo + ' se ze serveru smaže.' +
                      (jine.length ? ' Claude pak pojede na „' + jine[0].label + '“.' : ''), 'Odebrat'))) return;
                }
                volej({akce: 'predplatne-odebrat', id_predplatneho: v.id, dalsi});
              }));
            }
            telo.appendChild(r);
          }
          if (s.vlastni_klic) {
            radek('Vlastní klíč API', tlacitko('Odpojit klíč', async () => {
              if (!(await potvrd('Klíč API účtu ' + kdo + ' se ze serveru smaže.', 'Odpojit'))) return;
              volej({akce: 'apiklic-odebrat'});
            }));
          }
          const nazev = el('input', 'set-input');
          nazev.placeholder = 'název (nepovinné)';
          const token = el('input', 'set-input');
          token.type = 'password';
          token.autocomplete = 'new-password';
          token.placeholder = 'token z claude setup-token';
          token.setAttribute('aria-label', 'Token předplatného');
          const f = el('div', 'clen-form');
          f.append(nazev, token, tlacitko('Připojit', async () => {
            if (!token.value.trim()) { io.toast('Vlož token.'); token.focus(); return; }
            if (await volej({akce: 'predplatne-pridat', token: token.value.trim(), nazev: nazev.value.trim()})) {
              io.toast('Předplatné připojené.');
            }
          }, 'btn primary'));
          telo.appendChild(f);
        }
        otevrit.onclick = () => {
          otevreno = !otevreno;
          if (otevreno) volej({akce: 'predplatne-stav'});
          else telo.textContent = '';
        };
      }
      nacti();
      return wrap;
    }

    /* E-mail serveru (gateway/tym.py posta_akce, gateway/posta.py): schránka,
       ze které brána posílá pozvánky. Jen správce. Heslo se stránce nikdy
       nevrací — prázdné pole při úpravě nechá uložené. Předvolby vyplní
       server a port u nejčastějších poskytovatelů. */
    function postaServeru() {
      const wrap = el('div', 'acc-sec');
      wrap.appendChild(el('div', 'set-title', 'E-mail serveru'));
      wrap.appendChild(el('div', 'set-note',
        'Schránka, ze které Aladin posílá pozvánky novým členům. Odpovědi na pozvánku chodí tomu, kdo zval.'));
      const gw = async (payload) => {
        const r = await fetch('/gw/tym', payload === undefined ? {credentials: 'same-origin'} : {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
          body: JSON.stringify(payload),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
        return data;
      };
      const stav = el('div', 'posta-stav');
      const form = el('div', 'clen-form posta-form');
      form.hidden = true;
      const pole = (ph, typ) => {
        const i = el('input', 'set-input');
        i.placeholder = ph;
        if (typ) i.type = typ;
        i.autocomplete = typ === 'password' ? 'new-password' : 'off';
        i.spellcheck = false;
        return i;
      };
      const radek = (popis, prvek, napoveda) => {
        const r = el('label', 'posta-pole');
        r.appendChild(el('span', 'posta-popis', popis));
        r.appendChild(prvek);
        if (napoveda) r.appendChild(el('span', 'set-note', napoveda));
        return r;
      };
      const predvolba = el('select', 'set-input');
      for (const p of POSTA_PREDVOLBY) {
        const o = el('option', null, p.nazev);
        o.value = p.k;
        predvolba.appendChild(o);
      }
      const od = pole('aladin@firma.cz', 'email');
      const jmeno = pole('Aladin');
      const host = pole('smtp.firma.cz');
      const port = pole('587');
      port.inputMode = 'numeric';
      const user = pole('většinou stejné jako adresa');
      const heslo = pole('heslo ke schránce', 'password');
      const predPozn = el('div', 'set-note');
      const ulozit = el('button', 'btn primary', 'Uložit');
      const zrusit = el('button', 'btn ghost', 'Zrušit');
      const acts = el('div', 'set-row');
      acts.append(ulozit, zrusit);
      form.append(radek('Poskytovatel', predvolba), predPozn, radek('Adresa odesílatele', od),
        radek('Jméno odesílatele', jmeno), radek('SMTP server', host), radek('Port', port, '587 (STARTTLS) nebo 465 (SSL)'),
        radek('Přihlašovací jméno', user), radek('Heslo', heslo), acts);
      const tlacitka = el('div', 'posta-tlacitka');
      const upravit = el('button', 'btn', 'Nastavit schránku');
      const zkouska = el('button', 'btn ghost', 'Poslat zkušební e-mail');
      const odebrat = el('button', 'btn ghost', 'Odebrat');
      tlacitka.append(upravit, zkouska, odebrat);
      wrap.append(stav, tlacitka, form);

      let ted = null, mujEmail = '';
      const vyberPredvolbu = (k) => {
        const p = POSTA_PREDVOLBY.find((x) => x.k === k) || POSTA_PREDVOLBY[POSTA_PREDVOLBY.length - 1];
        if (p.host) { host.value = p.host; port.value = String(p.port); }
        predPozn.textContent = p.pozn || '';
        predPozn.hidden = !p.pozn;
      };
      predvolba.onchange = () => vyberPredvolbu(predvolba.value);
      // Login se většinou rovná adrese — doplní se, dokud ho člověk nezměnil sám.
      let userRucne = false;
      user.oninput = () => { userRucne = true; };
      od.oninput = () => { if (!userRucne) user.value = od.value.trim(); };

      function kresli() {
        stav.textContent = '';
        if (ted) {
          stav.appendChild(el('div', null, 'Pozvánky chodí z ' + ted.od + (ted.jmeno ? ' (' + ted.jmeno + ')' : '')));
          stav.appendChild(el('div', 'set-note', ted.host + ':' + ted.port + (ted.user ? ' · přihlášení ' + ted.user : '')));
        } else {
          stav.appendChild(el('div', 'set-warn', 'Zatím nenastaveno'));
          stav.appendChild(el('div', 'set-note', 'Bez schránky dostane administrátor po přidání člena odkaz, který pošle sám.'));
        }
        upravit.textContent = ted ? 'Změnit' : 'Nastavit schránku';
        zkouska.hidden = odebrat.hidden = !ted;
      }
      function otevri() {
        const t = ted || {};
        od.value = t.od || '';
        jmeno.value = t.jmeno || 'Aladin';
        user.value = t.user || '';
        userRucne = !!t.user && t.user !== t.od;
        heslo.value = '';
        heslo.placeholder = t.heslo ? 'nechat uložené heslo' : 'heslo ke schránce';
        const znama = POSTA_PREDVOLBY.find((p) => p.host && p.host === t.host);
        predvolba.value = znama ? znama.k : (t.host ? 'jine' : 'wedos');
        if (t.host) { host.value = t.host; port.value = String(t.port || 587); predPozn.hidden = true; }
        else vyberPredvolbu(predvolba.value);
        form.hidden = false;
        od.focus();
      }
      upravit.onclick = () => (form.hidden ? otevri() : (form.hidden = true));
      zrusit.onclick = () => { form.hidden = true; heslo.value = ''; };
      ulozit.onclick = async () => {
        if (!od.value.includes('@')) { io.toast('Vyplň adresu odesílatele.'); od.focus(); return; }
        if (!host.value.trim()) { io.toast('Vyplň SMTP server.'); host.focus(); return; }
        ulozit.disabled = true;
        try {
          const out = await gw({akce: 'posta-ulozit', od: od.value.trim(), jmeno: jmeno.value.trim(),
            host: host.value.trim(), port: port.value.trim(), user: user.value.trim(), heslo: heslo.value});
          heslo.value = '';
          ted = out.posta;
          form.hidden = true;
          kresli();
          io.toast('Uloženo — pošli si zkušební e-mail.');
        } catch (err) {
          io.toast(err.message);
        } finally {
          ulozit.disabled = false;
        }
      };
      zkouska.onclick = async () => {
        zkouska.disabled = true;
        const puvodni = zkouska.textContent;
        zkouska.textContent = 'Posílám…';
        try {
          const out = await gw({akce: 'posta-test', komu: mujEmail});
          io.toast('Zkušební e-mail odešel na ' + out.komu + '.');
        } catch (err) {
          io.toast(err.message);
        } finally {
          zkouska.disabled = false;
          zkouska.textContent = puvodni;
        }
      };
      odebrat.onclick = async () => {
        const ok = global.HubDialog && global.HubDialog.confirm
          ? await global.HubDialog.confirm('Pozvánky pak nepůjdou e-mailem, administrátor dostane jen odkaz.',
            {title: 'Odebrat schránku?', ok: 'Odebrat', danger: true})
          : confirm('Odebrat schránku? Pozvánky pak nepůjdou e-mailem, jen odkazem.');
        if (!ok) return;
        try { await gw({akce: 'posta-smazat'}); ted = null; kresli(); }
        catch (err) { io.toast(err.message); }
      };
      gw().then((d) => {
        ted = d.posta_nastaveni || null;
        mujEmail = d.ja_email || '';
        if (mujEmail) zkouska.title = 'Pošle zkušební e-mail na ' + mujEmail;
        kresli();
      }).catch((err) => { stav.textContent = err.message; tlacitka.hidden = true; });
      kresli();
      return wrap;
    }

    /* Web (FTP) pro lidi na bráně (gateway/tym.py, akce web / web-pryc) — jen
       správce. Claude v prostoru toho člověka pak ví, že může zveřejňovat na
       jeho adresu (hub/web.py). Heslo se stránce nikdy nevrací, jen „nastaveno";
       prázdné pole hesla při úpravě nechá původní. */
    function webyLidi() {
      const wrap = el('div', 'acc-sec');
      wrap.appendChild(el('div', 'set-title', 'Weby lidí (FTP)'));
      wrap.appendChild(el('div', 'set-note',
        'Přiděl člověku FTP a adresu webu. Claude v jeho prostoru pak ví, že tam může ' +
        'zveřejnit appku nebo stránku, a pošle mu odkaz. Projeví se do minuty.'));
      const list = el('div');
      wrap.appendChild(list);
      const gw = async (payload) => {
        const r = await fetch('/gw/tym', payload === undefined ? {credentials: 'same-origin'} : {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
          body: JSON.stringify(payload),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
        return data;
      };
      const input = (ph, value, type) => {
        const i = el('input', 'set-input');
        i.placeholder = ph;
        i.value = value || '';
        if (type) i.type = type;
        i.autocomplete = 'off';
        return i;
      };
      function formular(clovek, done) {
        const w = clovek.web || {};
        const f = el('div', 'web-form');
        const url = input('https://alba-rosa.cz/jmeno/', w.url);
        const host = input('FTP server (např. 237642.w42.wedos.net)', w.host);
        const user = input('FTP uživatel', w.user);
        const heslo = input(w.heslo ? 'Heslo (prázdné = nechat původní)' : 'Heslo', '', 'password');
        const slozka = input('Složka na FTP (většinou /)', w.remote_dir || '/');
        const port = input('Port', String(w.port || 21));
        port.inputMode = 'numeric';
        for (const [label, field] of [['Adresa webu', url], ['FTP server', host], ['Uživatel', user],
                                      ['Heslo', heslo], ['Složka', slozka], ['Port', port]]) {
          const row = el('label', 'web-pole');
          row.appendChild(el('span', null, label));
          row.appendChild(field);
          f.appendChild(row);
        }
        const acts = el('div', 'set-row');
        const ulozit = el('button', 'btn primary', 'Uložit');
        ulozit.onclick = async () => {
          if (!url.value.trim() || !host.value.trim() || !user.value.trim()) return io.toast('Vyplň adresu, server a uživatele.');
          if (!w.heslo && !heslo.value) return io.toast('Vyplň heslo.');
          ulozit.disabled = true;
          try {
            await gw({akce: 'web', id: clovek.id, url: url.value.trim(), host: host.value.trim(),
                      uzivatel: user.value.trim(), heslo: heslo.value, slozka: slozka.value.trim() || '/',
                      port: port.value.trim() || 21});
            io.toast('Web uložený — Claude u ' + (clovek.name || clovek.email) + ' o něm ví.');
            done();
          } catch (err) {
            io.toast(err.message);
            ulozit.disabled = false;
          }
        };
        const zrusit = el('button', 'btn ghost', 'Zrušit');
        zrusit.onclick = done;
        acts.append(ulozit, zrusit);
        f.appendChild(acts);
        return f;
      }
      async function nacti() {
        list.textContent = '';
        list.appendChild(el('div', 'set-note', 'Načítám…'));
        let d;
        try { d = await gw(); } catch (err) {
          list.textContent = '';
          list.appendChild(el('div', 'set-note', err.message));
          return;
        }
        list.textContent = '';
        const lide = (d.lide || []).filter((c) => !c.blokovany);
        for (const c of lide) {
          const row = el('div', 'set-row web-clovek');
          const kdo = el('div', 'web-kdo');
          kdo.appendChild(el('div', null, c.name || c.email));
          kdo.appendChild(el('div', 'set-note', c.web ? c.web.url + ' · FTP ' + c.web.user : 'bez webu'));
          row.appendChild(kdo);
          const upravit = el('button', 'btn ghost', c.web ? 'Upravit' : 'Přidělit web');
          const slot = el('div');
          upravit.onclick = () => {
            if (slot.firstChild) { slot.textContent = ''; return; }
            slot.appendChild(formular(c, nacti));
          };
          row.appendChild(upravit);
          if (c.web) {
            const pryc = el('button', 'btn ghost', 'Odebrat');
            pryc.onclick = async () => {
              if (!confirm('Odebrat web člověku ' + (c.name || c.email) + '? Claude v jeho prostoru přestane zveřejňovat.')) return;
              try { await gw({akce: 'web-pryc', id: c.id}); io.toast('Web odebraný.'); nacti(); }
              catch (err) { io.toast(err.message); }
            };
            row.appendChild(pryc);
          }
          list.appendChild(row);
          list.appendChild(slot);
        }
      }
      nacti();
      return wrap;
    }

    /* Přístup do mého prostoru (gateway/pristup.py): komu a s jakou rolí,
       změna role, odebrání a záznam, kdo kdy přišel a co otevřel. Vlastník je
       vždycky ten, kdo je přihlášený — brána nic jiného nepustí. */
    function pristup() {
      const wrap = el('div', 'acc-sec');
      wrap.appendChild(el('div', 'set-title', 'Přístup'));
      wrap.appendChild(el('div', 'set-note',
        'Pusť do svého prostoru někoho dalšího — vyber ho, nebo napiš e-mail jeho účtu (třeba aby ti ' +
        'nastavil předplatné). Přístup můžeš kdykoli odebrat, platí to hned. Do tvého prostoru se ' +
        'přepne dole v poli zprávy (kde chat běží).'));
      const list = el('div');
      const log = el('div');
      const gw = async (payload) => {
        const r = await fetch('/gw/pristup', payload === undefined ? {credentials: 'same-origin'} : {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
          body: JSON.stringify(payload),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
        return data;
      };
      const AKCE = {pridat: 'dostal(a) přístup', role: 'změna role', odebrat: 'přístup odebrán',
                    vstup: 'vstoupil(a)', odchod: 'odešel/odešla', tab: 'otevřel(a) tab',
                    zamitnuto: 'zamítnuto', vyjimka: 'výjimka — bez přístupu',
                    'vyjimka-zrusit': 'výjimka zrušena', 'vsem-pridat': 'přístup pro všechny zapnut',
                    'vsem-role': 'přístup pro všechny — změna role', 'vsem-odebrat': 'přístup pro všechny zrušen'};
      let roles = [];
      let vyjimka = null;     // „Bez přístupu (výjimka)“ — nabízí se, jen když je zapnuto „Všichni“
      const roleSelect = (value, withBlock) => {
        const sel = el('select', 'set-input');
        for (const r of (withBlock && vyjimka ? [...roles, vyjimka] : roles)) {
          const o = el('option', null, r.label);
          o.value = r.id;
          if (r.id === value) o.selected = true;
          sel.appendChild(o);
        }
        return sel;
      };
      const run = async (payload, okText) => {
        try { await gw(payload); if (okText) io.toast(okText); } catch (e) { io.toast(e.message); }
        draw();
      };
      async function draw() {
        let d;
        try { d = await gw(); } catch (e) { list.textContent = e.message; return; }
        roles = d.role || [];
        vyjimka = d.vyjimka || null;
        const vsem = d.vsem || null;
        list.textContent = '';
        // Externí účet (z registrace) tým serveru nezná — „Všichni na serveru“ mu
        // nenabízíme; jen když je zapnuté, ať ho jde zrušit.
        if (!d.externi || vsem) list.appendChild(vsemBlok(vsem));
        if (!d.moje.length && !vsem) list.appendChild(el('div', 'set-note', 'Zatím sem nikdo jiný nesmí.'));
        if (d.moje.length && vsem) {
          list.appendChild(el('div', 'set-note',
            'Lidé níž mají vlastní roli — ta platí místo role pro všechny (i když je nižší).'));
        }
        for (const g of d.moje) {
          const row = el('div', 'set-row pristup-radek');
          row.appendChild(el('span', null, (g.name || g.email) + (g.name ? ' · ' + g.email : '') +
                                           (g.online ? ' · právě tady' : '')));
          const sel = roleSelect(g.role, vsem || g.vyjimka);
          sel.onchange = () => run({akce: 'role', host: g.id, role: sel.value},
                                   sel.value === (vyjimka && vyjimka.id) ? 'Tenhle člověk do prostoru nesmí.' : 'Role změněna.');
          row.appendChild(sel);
          const del = el('button', 'btn ghost', g.vyjimka ? 'Zrušit výjimku' : 'Odebrat');
          del.onclick = async () => {
            try {
              const r = await gw({akce: 'odebrat', host: g.id});
              io.toast(r.zbyva ? `Vlastní role odebrána — pořád smí přes „Všichni na serveru“ (${r.zbyva}). ` +
                                 'Úplně ho vyřadíš rolí „' + ((vyjimka && vyjimka.label) || 'Bez přístupu') + '“.'
                               : g.vyjimka ? 'Výjimka zrušena.' : 'Přístup odebrán.');
            } catch (e) { io.toast(e.message); }
            draw();
          };
          row.appendChild(del);
          list.appendChild(row);
        }
        // Komu přístup dát: výběr z lidí na bráně, nebo napsaný e-mail (externí lidi
        // z registrace v seznamu nejsou — ani oni nevidí tým), pak typ přístupu.
        const uz = new Set(d.moje.map((g) => g.id));
        const volni = (d.lide || []).filter((c) => !uz.has(c.id));
        const add = el('div', 'set-row pristup-pridat');
        let kdo = null;
        if (volni.length) {
          kdo = el('select', 'set-input');
          const prazdna = el('option', null, 'Vyber člověka…');
          prazdna.value = '';
          kdo.appendChild(prazdna);
          for (const c of volni) {
            const o = el('option', null, (c.name || c.email) + (c.name ? ' · ' + c.email : '') +
                                         (c.externi ? ' · externí' : ''));
            o.value = c.email;
            kdo.appendChild(o);
          }
        }
        const mail = el('input', 'set-input');
        mail.type = 'email';
        mail.autocomplete = 'off';
        mail.placeholder = volni.length ? 'nebo e-mail' : 'E-mail jeho účtu v Aladinovi';
        mail.title = 'Účet na tomhle serveru (i externí z registrace). Kdo ho nemá, ať se nejdřív zaregistruje.';
        if (kdo) kdo.onchange = () => { if (kdo.value) mail.value = ''; };
        mail.oninput = () => { if (kdo && mail.value) kdo.value = ''; };
        const sel = roleSelect('predplatne', !!vsem);
        sel.title = 'Typ přístupu';
        const btn = el('button', 'btn primary', 'Přidat');
        btn.onclick = () => {
          const email = (mail.value || '').trim() || (kdo && kdo.value) || '';
          if (!email) return io.toast(kdo ? 'Vyber člověka, nebo napiš jeho e-mail.' : 'Napiš e-mail jeho účtu.');
          run({akce: 'pridat', email, role: sel.value}, 'Přístup přidán.');
        };
        mail.onkeydown = (ev) => { if (ev.key === 'Enter') btn.click(); };
        if (kdo) add.appendChild(kdo);
        add.append(mail, sel, btn);
        list.appendChild(add);
        log.textContent = '';
        if (d.zaznam && d.zaznam.length) {
          log.appendChild(el('div', 'set-title', 'Záznam'));
          for (const e of d.zaznam.slice(0, 30)) {
            const what = [AKCE[e.akce] || e.akce, e.role ? '(' + e.role + ')' : '',
                          e.nazev ? '„' + e.nazev + '“' : '', e.cesta || e.zprava || ''].filter(Boolean).join(' ');
            log.appendChild(el('div', 'set-note', `${e.cas} · ${e.host_jmeno} · ${what}` +
                                                  (e.pres === 'vsem' ? ' · přes „Všichni na serveru“' : '')));
          }
        }
      }
      /* „Všichni na serveru“: jedna role pro každý aktivní účet brány (i nový).
         Kdo má výš vlastní roli nebo výjimku, toho se netýká. */
      function vsemBlok(vsem) {
        const box = el('div', 'set-row pristup-vsem');
        const txt = el('span', null, vsem
          ? 'Všichni na serveru: ' + vsem.label + (vsem.online && vsem.online.length ? ' · právě tady: ' + vsem.online.join(', ') : '')
          : 'Všichni na serveru: ne');
        txt.title = 'Každý účet na téhle bráně (i ten, který přibude). Zablokované účty ne.';
        box.appendChild(txt);
        const sel = roleSelect(vsem ? vsem.role : 'pomocnik');
        box.appendChild(sel);
        const zapnout = async (role) => {
          const r = roles.find((x) => x.id === role);
          if (role === 'plny' && !(await HubDialog.confirm(
            'Plný přístup pro všechny na serveru: kdokoli s účtem tu bude pracovat jako ty — tvůj Claude, ' +
            'napojení, nastavení. Opravdu?', {title: 'Plný přístup pro všechny', ok: 'Pustit všechny'}))) { draw(); return; }
          run({akce: 'vsem', role}, 'Všichni na serveru: ' + (r ? r.label : role) + '.');
        };
        if (vsem) {
          sel.onchange = () => zapnout(sel.value);
          const off = el('button', 'btn ghost', 'Zrušit pro všechny');
          off.onclick = () => run({akce: 'vsem-zrusit'}, 'Přístup pro všechny zrušen.');
          box.appendChild(off);
        } else {
          const on = el('button', 'btn ghost', 'Pustit všechny');
          on.onclick = () => zapnout(sel.value);
          box.appendChild(on);
        }
        return box;
      }
      wrap.append(list, log);
      draw();
      return wrap;
    }

    /* Zabezpečení na serveru: dvoufázové ověření a heslo. Mluví přímo s bránou
       (/gw/…), ne s hubem v prostoru — ten o heslech nic neví. */
    function zabezpeceni() {
      const wrap = el('div', 'acc-sec');
      wrap.appendChild(el('div', 'set-title', 'Zabezpečení'));
      const gw = async (path, payload) => {
        const r = await fetch(path, payload === undefined ? {credentials: 'same-origin'} : {
          method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
          body: JSON.stringify(payload),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
        return data;
      };

      const tfa = el('div', 'set-note', 'Dvoufázové ověření: zjišťuji…');
      wrap.appendChild(tfa);
      // Tlačítka vedle sebe; formuláře se rozbalí až po kliknutí.
      const actions = el('div', 'set-row');
      const passBtn = el('button', 'btn ghost', 'Změnit heslo');
      actions.appendChild(passBtn);
      wrap.appendChild(actions);
      const codesBox = el('div');
      wrap.appendChild(codesBox);
      gw('/gw/account').then((d) => {
        const t = d.twofa || {};
        tfa.textContent = '';
        tfa.appendChild(el('span', t.enabled ? 'set-ok' : 'set-warn',
          t.enabled ? '✓ Dvoufázové ověření zapnuté' : '! Dvoufázové ověření není zapnuté'));
        if (!t.enabled) {
          // Povinné 2FA (gateway/dvafa.py): zapnout jde rovnou tady (dvafa.js).
          const s = d.dvafa || {};
          if (s.musi_nastavit) tfa.appendChild(document.createTextNode(
            s.zbyva_s ? ' · na serveru povinné, nastav si ho do ' + new Date(s.odklad_do * 1000).toLocaleDateString('cs-CZ')
              : ' · na serveru povinné'));
          if (!global.HubDvafa) return;
          const zap = el('button', 'btn primary', 'Zapnout dvoufázové ověření');
          zap.onclick = () => global.HubDvafa.nastavit();
          actions.prepend(zap);
          document.addEventListener('hub:dvafa', () => {
            zap.remove();
            tfa.textContent = '';
            tfa.appendChild(el('span', 'set-ok', '✓ Dvoufázové ověření zapnuté'));
          }, {once: true});
          return;
        }
        tfa.appendChild(document.createTextNode(' · záložních kódů zbývá ' + t.recovery_left));
        const again = el('button', 'btn ghost', 'Nové záložní kódy');
        again.onclick = newCodes;
        actions.prepend(again);
        passkeys();
      }, (e) => { tfa.textContent = 'Stav ověření se nenačetl: ' + e.message; });

      /* Passkey jako druhý krok přihlášení (gateway/webauthn.py): místo
         opisování kódu otisk prstu, obličej, PIN nebo bezpečnostní klíč.
         Kód z aplikace zůstává jako záloha a pro appku na počítači. */
      const pkBox = el('div', 'acc-pk');
      wrap.insertBefore(pkBox, actions.nextSibling);
      const b64d = (t) => Uint8Array.from(atob(t.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((t.length + 3) % 4)), (c) => c.charCodeAt(0));
      const b64e = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
      const kdy = (ts) => ts ? new Date(ts * 1000).toLocaleDateString('cs-CZ') : 'zatím ne';
      function kresliPk(list) {
        pkBox.textContent = '';
        pkBox.appendChild(el('div', 'set-note', list.length
          ? 'Passkey — přihlášení otiskem prstu, obličejem nebo bezpečnostním klíčem místo kódu:'
          : 'Passkey: přihlašuj se otiskem prstu, obličejem nebo bezpečnostním klíčem místo opisování kódu.'));
        for (const k of list) {
          const r = el('div', 'set-row acc-pk-radek');
          r.appendChild(el('span', 'acc-pk-jmeno', '🔑 ' + (k.name || 'Passkey')));
          r.appendChild(el('span', 'set-note', 'přidán ' + kdy(k.created) + ' · naposledy ' + kdy(k.used)));
          const del = el('button', 'btn ghost', 'Odebrat');
          del.onclick = async () => {
            if (!(await HubDialog.confirm('Odebrat passkey „' + (k.name || 'Passkey') + '“? Přihlásíš se pak kódem z aplikace.', {title: 'Odebrat passkey', ok: 'Odebrat'}))) return;
            try { kresliPk((await gw('/gw/passkey', {action: 'delete', id: k.id})).passkeys); }
            catch (e) { io.toast(e.message); }
          };
          r.appendChild(del);
          pkBox.appendChild(r);
        }
        const add = el('button', 'btn ghost', '+ Přidat passkey');
        add.onclick = pridatPk;
        if (!window.PublicKeyCredential) {
          add.disabled = true;
          add.title = 'Tenhle prohlížeč passkey neumí.';
        }
        pkBox.appendChild(add);
      }
      async function passkeys() {
        try { kresliPk((await gw('/gw/passkey')).passkeys || []); }
        catch (_) { /* starší brána bez passkeyů — nic neukazovat */ }
      }
      async function pridatPk() {
        const vychozi = /iPhone|iPad/.test(navigator.userAgent) ? 'iPhone' : /Android/.test(navigator.userAgent) ? 'Android'
          : /Mac/.test(navigator.platform) ? 'Mac' : /Win/.test(navigator.platform) ? 'Windows' : 'Počítač';
        const name = await HubDialog.prompt('Jak se má passkey jmenovat? (třeba „Můj telefon“)', vychozi, {title: 'Název passkeye', ok: 'Přidat'});
        if (name === null) return;
        try {
          const o = await gw('/gw/passkey', {action: 'options'});
          const c = await navigator.credentials.create({publicKey: {
            challenge: b64d(o.challenge), rp: o.rp,
            user: {id: b64d(o.user.id), name: o.user.name, displayName: o.user.displayName},
            pubKeyCredParams: o.algs.map((alg) => ({type: 'public-key', alg})),
            excludeCredentials: o.exclude.map((id) => ({type: 'public-key', id: b64d(id)})),
            authenticatorSelection: {residentKey: 'required', userVerification: 'required'},
            attestation: 'none', timeout: 120000}});
          const d = await gw('/gw/passkey', {action: 'register', name: name.trim(),
            clientData: b64e(c.response.clientDataJSON), attestation: b64e(c.response.attestationObject)});
          kresliPk(d.passkeys);
          io.toast('Passkey přidán — příště se přihlásíš bez opisování kódu.');
        } catch (e) {
          io.toast(e && e.name === 'NotAllowedError' ? 'Přidání passkeye bylo zrušené.'
            : e && e.name === 'InvalidStateError' ? 'Tenhle passkey už je přidaný.' : (e.message || 'Passkey se nepřidal.'));
        }
      }

      function newCodes() {
        codesBox.textContent = '';
        const row = el('div', 'set-row');
        const code = el('input', 'srv-input acc-code');
        code.placeholder = 'kód z aplikace';
        code.inputMode = 'numeric';
        code.autocomplete = 'one-time-code';
        const go = el('button', 'btn primary', 'Vygenerovat');
        row.appendChild(code);
        row.appendChild(go);
        codesBox.appendChild(row);
        codesBox.appendChild(el('div', 'set-note', 'Staré záložní kódy tím přestanou platit.'));
        const run = async () => {
          go.disabled = true;
          try {
            const d = await gw('/gw/2fa/recovery', {code: code.value});
            codesBox.textContent = '';
            codesBox.appendChild(el('div', 'set-note',
              'Nové záložní kódy — každý platí jednou. Ulož si je, znovu se neukážou.'));
            const list = el('div', 'srv-codes');
            for (const c of d.recovery) list.appendChild(el('code', '', c));
            codesBox.appendChild(list);
          } catch (e) {
            io.toast(e.message);
            go.disabled = false;
          }
        };
        go.onclick = run;
        code.onkeydown = (ev) => { if (ev.key === 'Enter') run(); };
        code.focus();
      }

      const form = el('div', 'acc-pass');
      form.hidden = true;
      passBtn.onclick = () => {
        form.hidden = !form.hidden;
        if (!form.hidden) form.querySelector('input').focus();
      };
      const field = (placeholder, auto) => {
        const input = el('input', 'srv-input');
        input.type = 'password';
        input.placeholder = placeholder;
        input.autocomplete = auto;
        form.appendChild(input);
        return input;
      };
      const cur = field('současné heslo', 'current-password');
      const nw = field('nové heslo (aspoň 10 znaků)', 'new-password');
      const nw2 = field('nové heslo znovu', 'new-password');
      const row = el('div', 'set-row');
      const save = el('button', 'btn primary', 'Změnit heslo');
      row.appendChild(save);
      form.appendChild(row);
      form.appendChild(el('div', 'set-note',
        'Po změně se odhlásí ostatní zařízení i appka na počítači; tenhle ' +
        'prohlížeč zůstane přihlášený.'));
      wrap.appendChild(form);
      save.onclick = async () => {
        if (!cur.value) return io.toast('Vyplň současné heslo.');
        if (nw.value.length < 10) return io.toast('Nové heslo musí mít aspoň 10 znaků.');
        if (nw.value !== nw2.value) return io.toast('Nová hesla se neshodují.');
        save.disabled = true;
        try {
          await gw('/gw/password', {current: cur.value, new: nw.value});
          cur.value = nw.value = nw2.value = '';
          form.hidden = true;
          io.toast('Heslo změněno. Ostatní zařízení jsou odhlášená.');
        } catch (e) {
          io.toast(e.message);
        }
        save.disabled = false;
      };
      return wrap;
    }

    // ---- hub na počítači, nepřihlášený ----
    function drawLogin(data) {
      body.textContent = '';
      srv.textContent = '';
      if (data.note) srv.appendChild(el('div', 'set-warn', '! ' + data.note));
      if ((data.servers || []).length > 1) srv.appendChild(blok(serveryBlok(data)));
      const prihl = el('div');
      srv.appendChild(skupina('Přihlášení k serveru', [prihl],
        'Na serveru máš vlastní prostor, který běží pořád a dostaneš se na něj i z telefonu.'));
      prihl.className = 'ns-blok';
      prihl.appendChild(HubServer.panel(io, {
        server: data.server || state.config.gw_server,
        onReady: (res) => {
          state.config.gw_server = res.server;
          state.config.gw_logged_in = true;
          io.toast('Přihlášeno.');
          draw(res);
        },
      }));
    }

    // ---- hub na počítači, přihlášený ----
    // Stejné rozvržení jako účet v prostoru na serveru: kdo jsem a tlačítka
    // nahoře, pod tím karty po tématech. Dřív to byl jeden dlouhý sloupec
    // nadpisů a odstavců, ve kterém se nedalo vyznat (Jura, 5. 11. 2026).
    function drawIn(data) {
      const u = data.user || {};
      body.textContent = '';
      srv.textContent = '';

      const prof = el('div', 'acc-profile');
      const name = u.name || u.email || '';
      const initials = name.split(/[\s.@]+/).filter(Boolean).slice(0, 2)
        .map((w) => w[0].toUpperCase()).join('');
      prof.appendChild(global.HubProfilovka ? HubProfilovka.vloz(el('span', 'acc-avatar'), initials) : el('span', 'acc-avatar', initials || '?'));
      const col = el('span', 'acc-id');
      col.appendChild(el('strong', null, name));
      col.appendChild(el('small', null, [u.name ? u.email : '', u.role === 'admin' ? 'administrátor' : u.statistiky ? 'správce' : '',
        data.offline ? 'server teď neodpovídá' : ''].filter(Boolean).join(' · ')));
      prof.appendChild(col);
      const acts = el('span', 'acc-acts');
      const out = el('button', 'btn ghost', 'Odhlásit se');
      out.title = 'Zahodí přihlášení tohohle počítače k aktivnímu serveru. Ostatní zařízení zůstanou přihlášená.';
      out.onclick = async () => {
        out.disabled = true;
        try {
          const res = await io.api('account', {action: 'logout'});
          state.config.gw_logged_in = false;
          state.config.server_mode = false;
          draw(res);
          io.toast('Odhlášeno.');
        } catch (e) {
          io.toast('Nepovedlo se: ' + e.message);
          out.disabled = false;
        }
      };
      acts.appendChild(out);
      prof.appendChild(acts);
      profil(prof, initials);
      if (data.offline && data.note) {
        srv.appendChild(el('div', 'set-warn', '! ' + data.note + ' Zůstáváš přihlášený, jen se teď k serveru nedá.'));
      }
      const servery = blok(serveryBlok(data));
      srv.append(servery, blok(HubPredplatne.panel(io), 'Předplatné v prostoru na serveru'));
    }

    /* Počítač počítá, kopie chatů je na serveru (hub/zrcadlo.py): vypínač
       a stav. Claude běží tady, na telefonu chat vidíš a převezmeš ho. */
    function zrcadloBlok() {
      const box = el('div', 'acc-sec');
      box.appendChild(el('div', 'set-title', 'Chaty na serveru'));
      const cb = vypinac((state.config || {}).zrcadlo !== false, () => {});
      const row = prep('Kopírovat chaty na server', 'Uvidíš je i na telefonu a můžeš v nich pokračovat. Kopírují se jen chaty, ne soubory.', true, () => {});
      row.replaceChild(cb, row.lastChild);
      box.appendChild(row);
      const stav = el('div', 'set-note', 'zjišťuji…');
      box.appendChild(stav);
      const kresli = (z) => {
        if (!z.nastaveno) { stav.textContent = 'Vypnuto — chaty zůstávají jen na tomhle počítači.'; return; }
        if (z.chyba) { stav.textContent = 'Kopírování teď vázne: ' + z.chyba; return; }
        const pred = z.posledni ? Math.max(0, Math.round(Date.now() / 1000 - z.posledni)) : null;
        stav.textContent = (pred == null ? 'Připravuji první kopii…'
          : 'Naposledy před ' + (pred < 90 ? pred + ' s' : Math.round(pred / 60) + ' min')) +
          ' · na serveru ' + (z.pocet || 0) + ' chatů z tohoto počítače' +
          ((z.server || []).length ? ' · ' + z.server.length + ' teď běží na serveru' : '');
      };
      io.api('zrcadlo').then(kresli, (err) => { stav.textContent = err.message; });
      cb.onchange = async () => {
        try { kresli(await io.api('zrcadlo-nastav', {zapnout: cb.checked})); } catch (err) { io.toast(err.message); }
      };
      return box;
    }

    /* Napojení z prostoru na serveru i v Claudovi na počítači (hub/mcp_pc.py):
       Todoist, GitHub, Ecomail…, sdílená napojení a Aladin (firemní Obsidian,
       soubory v prostoru). Klíče drží server, počítač má jen most. */
    function napojeniZeServeru() {
      const box = el('div', 'acc-sec');
      box.appendChild(el('div', 'set-title', 'Napojení ze serveru'));
      const cb = vypinac((state.config || {}).server_napojeni !== false, () => {});
      const row = prep('Používat napojení ze serveru i tady', 'Todoist, GitHub, sdílená napojení, firemní Obsidian… Přihlášení a klíče zůstávají na serveru.', true, () => {});
      row.replaceChild(cb, row.lastChild);
      box.appendChild(row);
      const list = el('div', 'set-note', 'zjišťuji…');
      box.appendChild(list);
      const obnovit = el('button', 'btn ghost', 'Načíst znovu');
      obnovit.type = 'button';
      box.appendChild(obnovit);
      const kresli = (d) => {
        list.textContent = '';
        if (!d.nastaveno) { list.textContent = 'Vypnuto.'; return; }
        if (d.chyba) list.appendChild(el('div', null, 'Něco nejde: ' + d.chyba));
        if (!(d.napojeni || []).length) {
          if (!d.chyba) list.appendChild(el('div', null, d.kdy ? 'Na serveru žádná napojení nemáš.' : 'Načítám…'));
          return;
        }
        for (const n of d.napojeni) {
          list.appendChild(el('div', null, '• ' + (n.nazev || n.jmeno) +
            (n.most ? ' (' + n.most + ')' : '') + ' — ' + n.stav));
        }
        list.appendChild(el('div', null, 'Nová napojení uvidí Claude v nově otevřených chatech.'));
      };
      io.api('mcp-pc').then(kresli, (err) => { list.textContent = err.message; });
      // Srovnání mostů běží na pozadí (hub/mcp_pc.py) — počkat, až doběhne.
      const doběhlo = async (st) => {
        for (let i = 0; i < 80 && st && st.bezi; i++) {
          await new Promise((r) => setTimeout(r, 1500));
          st = await io.api('mcp-pc');
        }
        return st;
      };
      cb.onchange = async () => {
        list.textContent = 'chvilku…';
        try { kresli(await doběhlo(await io.api('mcp-pc-nastav', {zapnout: cb.checked}))); } catch (err) { io.toast(err.message); }
      };
      obnovit.onclick = async () => {
        obnovit.disabled = true;
        list.textContent = 'načítám ze serveru…';
        try { kresli(await doběhlo(await io.api('mcp-pc-obnovit', {}))); } catch (err) { io.toast(err.message); }
        obnovit.disabled = false;
      };
      return box;
    }

    /* Všechny servery, kde má appka účet: přihlášení a přidání dalšího (hub/account.py:
       servers, forget). Kde chat poběží a který server se použije, se vybírá jen dole
       u pole na psaní (hub.js, mistoMenu). */
    function serveryBlok(data) {
      const list = data.servers || [];
      const box = el('div', 'acc-sec');
      box.appendChild(el('div', 'set-title', 'Servery'));
      box.appendChild(el('div', 'set-note', 'Na kterém serveru chat poběží, vybereš dole u pole na psaní.'));
      const prihlas = async (server) => { const res = await window.prihlasitZnovu(server); if (res) draw(res); };
      for (const s of list) {
        const row = el('div', 'set-row');
        const label = s.host + (s.email ? ' · ' + s.email : '');
        // Zeleně jen platné přihlášení: aktivní server podle ověření na serveru (status),
        // ostatní podle uloženého klíče. Jinak červeně a hned tlačítko na přihlášení.
        const ok = s.active ? !!data.logged_in : !!s.logged_in;
        row.appendChild(el('span', s.active && ok ? 'set-ok' : (!ok ? 'set-bad' : null),
                           (s.active ? '● ' : '○ ') + label + (ok ? '' : ' · nepřihlášeno')));
        row.appendChild(el('span', 'spacer'));
        if (!ok && window.prihlasitZnovu) {
          const lg = el('button', 'btn primary', 'Přihlásit se');
          lg.onclick = () => prihlas(s.server);
          row.appendChild(lg);
        }
        if (!s.active) {
          const fg = el('button', 'btn ghost', 'Zapomenout');
          fg.title = 'Smaže uložené přihlášení k tomuhle serveru z tohoto počítače.';
          fg.onclick = async () => {
            fg.disabled = true;
            try {
              const res = await io.api('account', {action: 'forget', server: s.server});
              if (res.error) { io.toast(res.error); fg.disabled = false; return; }
              data.servers = res.servers;
              state.config.gw_servers = res.servers;
              row.remove();
            } catch (e) { io.toast(e.message); fg.disabled = false; }
          };
          row.append(fg);
        }
        box.appendChild(row);
      }
      const add = el('button', 'btn ghost', 'Přidat další server');
      add.onclick = () => prihlas('');
      box.appendChild(add);
      return box;
    }

    function draw(data) {
      if (data && data.logged_in) return drawIn(data);
      drawLogin(data || {});
    }

    function load() {
      busy('zjišťuji stav…');
      io.api('account', {action: 'status'}).then(draw,
        (err) => drawLogin({note: err.message}));
    }

    if (naSrv) drawServer(); else load();
    return box;
  }

  // Brána: sdílená napojení a sdílení účtů ze služeb (gateway/mcp_sdilene.py).
  async function gwShared(payload) {
    const r = await fetch('/gw/mcp-sdilene', payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
    return data;
  }

  /* Výběr lidí zaškrtávátky — kdo účet nebo napojení uvidí. */
  function peopleChecks(people, chosen) {
    const box = el('div', 'svc-people');
    const me = ((state.config && state.config.gateway_user) || {}).email || '';
    const others = people.filter((p) => p.email !== me);
    if (!others.length) box.appendChild(el('span', 'set-dim', 'Na serveru zatím nikdo další není.'));
    for (const p of others) {
      const row = el('label', 'svc-person');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.value = p.email;
      cb.checked = chosen.has(p.email);
      row.append(cb, el('span', null, p.name || p.email));
      box.appendChild(row);
    }
    box.value = () => [...box.querySelectorAll('input:checked')].map((c) => c.value);
    return box;
  }

  /* Podkategorie firem jako příjemce sdílení: [{id, nazev}] → zaškrtávátka. */
  function groupChecks(groups, chosen) {
    const box = el('div', 'svc-people');
    for (const g of groups) {
      const row = el('label', 'svc-person');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.value = g.id;
      cb.checked = chosen.has(g.id);
      row.append(cb, el('span', null, g.nazev));
      box.appendChild(row);
    }
    box.value = () => [...box.querySelectorAll('input:checked')].map((c) => c.value);
    return box;
  }

  /* Ikonka služby, ať ji člověk pozná na první pohled (hub/static/sluzby/,
     oficiální ikony z webů služeb — nic se nenačítá zvenku). */
  const SVC_ICONS = ['freelo', 'canva', 'ecomail', 'clockify', 'google', 'wordpress',
                     'facebook', 'reklamy', 'github'];
  const SVC_ICON_FILE = {facebook: 'facebook-instagram', reklamy: 'meta'};
  function svcIcon(id) {
    const key = String(id || '').toLowerCase();
    if (!SVC_ICONS.includes(key)) return null;
    const img = el('img', 'svc-ico');
    img.src = '/sluzby/' + (SVC_ICON_FILE[key] || key) + '.png';
    img.alt = '';
    return img;
  }

  /* Služby — karta na službu, pod ní účty (hub/connect.py). Pro člověka, který
     chce „napojit Freelo", ne registrovat MCP server: popisek účtu, Přihlásit,
     a na serveru vložit adresu, kam přihlášení přesměrovalo. Víc účtů u jedné
     služby je normální (firma, osobní). `filtr` vybere, které karty se
     ukážou (WhatsApp patří do Aladin Marketu, ostatní do Claude Code). */
  function sluzby(onData, filtr) {
    const wrap = el('div', 'svc-list');
    wrap.appendChild(el('div', 'set-dim', 'Načítám služby…'));
    let data = null;
    // Na serveru: kdo co s kým sdílí (brána). Účet jde nasdílet dalším lidem
    // a nasdílené od ostatních se ukážou v kartě služby.
    const onServer = !!(state.config && state.config.gateway_user);
    let shared = null;
    const sharedItems = (svcId) => ((shared && shared.napojeni) || [])
      .filter((n) => n.kind === 'ucet' && n.service === svcId);
    let timer = null;
    const wait = (ms) => new Promise((res) => setTimeout(res, ms));

    async function load(refresh) {
      clearTimeout(timer);
      try {
        [data, shared] = await Promise.all([
          io.api('connect' + (refresh ? '?refresh=1' : '')),
          onServer ? gwShared().catch(() => null) : null,
        ]);
      } catch (err) {
        wrap.textContent = '';
        wrap.appendChild(el('div', 'set-warn', 'Služby se nenačetly: ' + err.message));
        return;
      }
      if (!wrap.isConnected && wrap.parentNode === null && data) { /* ještě nevložené */ }
      // Rozdělané přihlášení se nepřekresluje — člověk by přišel o vložený text.
      // …ani rozdělaný výběr lidí u sdílení.
      if (!wrap.querySelector('.svc-login, .svc-share')) draw();
      if (onData) onData(data);
      if (data.checking) timer = setTimeout(() => load(false), 2500);
    }

    function draw() {
      wrap.textContent = '';
      for (const svc of (data.services || []).filter(filtr || (() => true))) wrap.appendChild(card(svc));
    }

    function field(parent, label, placeholder, help) {
      const row = el('label', 'mcp-field');
      row.appendChild(el('span', null, label));
      const input = el('input');
      input.type = 'text';
      input.placeholder = placeholder || label;
      input.autocomplete = 'off';
      row.appendChild(input);
      if (help) row.appendChild(el('small', null, help));
      parent.appendChild(row);
      return input;
    }

    function card(svc) {
      const box = el('div', 'svc-card');
      box.dataset.service = svc.id;
      const head = el('div', 'svc-head');
      const ico = svcIcon(svc.id);
      if (ico) head.appendChild(ico);
      head.appendChild(el('strong', null, svc.label));
      head.appendChild(el('span', 'svc-note', svc.note));
      box.appendChild(head);

      const list = el('div', 'svc-accounts');
      const fromOthers = sharedItems(svc.id).filter((n) => !n.is_owner);
      if (!(svc.accounts || []).length && !fromOthers.length) {
        list.appendChild(el('div', 'svc-empty',
          svc.kind === 'custom' ? 'Zatím žádné vlastní napojení.' : 'Zatím žádný účet.'));
      }
      for (const acc of svc.accounts || []) list.appendChild(accountRow(svc, acc));
      for (const n of fromOthers) list.appendChild(sharedRow(n));
      box.appendChild(list);
      if (svc.warn) box.appendChild(el('div', 'mcp-warn', svc.warn));

      if (svc.missing) {
        box.appendChild(el('div', 'set-warn svc-missing', svc.missing));
        if (svc.setup) {
          const toggle = el('button', 'btn ghost svc-add', 'Nastavit Google');
          const form = googleClient(svc);
          form.hidden = true;
          toggle.onclick = () => { form.hidden = !form.hidden; };
          box.appendChild(toggle);
          box.appendChild(form);
        }
        return box;
      }
      const addText = svc.kind === 'custom' ? '+ Přidat napojení' : '+ Přidat účet';
      const add = el('button', 'btn ghost svc-add', addText);
      const form = el('div', 'svc-form');
      form.hidden = true;
      add.onclick = () => {
        form.hidden = !form.hidden;
        add.textContent = form.hidden ? addText : 'Zavřít';
        if (!form.hidden) {
          addForm(svc, form);
          const first = form.querySelector('input');
          if (first) first.focus();
        }
      };
      box.appendChild(add);
      box.appendChild(form);
      return box;
    }

    function accountRow(svc, acc) {
      const [cls, dot] = MCP_STATES[acc.state] || MCP_STATES.unknown;
      const wrapRow = el('div', 'svc-acc-wrap');
      const row = el('div', 'svc-acc');
      // Logo u každého účtu: vlastní napojení má logo svého webu, ostatní logo služby.
      const sIco = svcIcon(svc.id);
      if (svc.kind === 'custom' && window.HubPluginy) {
        row.appendChild(HubPluginy.ikonka(acc.label, 'i-hub', HubPluginy.logoZUrl(acc.detail || '')));
      } else if (sIco) {
        const box = el('span', 'plg-ikona s-logem');
        sIco.className = 'plg-logo';
        box.appendChild(sIco);
        row.appendChild(box);
      }
      row.appendChild(el('span', 'mcp-dot ' + cls, dot));
      const col = el('span', 'onb-col');
      col.appendChild(el('span', null, acc.label));
      col.appendChild(el('small', null, [acc.status, acc.detail].filter(Boolean).join(' · ')));
      const mine = sharedItems(svc.id).find((n) => n.is_owner && n.account === acc.name);
      const members = (mine && mine.members) || [];
      const skupiny = (mine && mine.skupiny) || [];
      if (members.length || skupiny.length) {
        col.appendChild(el('small', 'svc-sharing',
          'vidí i: ' + [...members.map((m) => m.name || m.email), ...skupiny.map((g) => g.nazev)].join(', ')));
      }
      row.appendChild(col);
      row.appendChild(el('span', 'spacer'));
      const slot = el('div', 'svc-slot');
      if (onServer && shared) {
        const share = el('button', 'btn ghost', members.length || skupiny.length ? 'Sdíleno' : 'Sdílet');
        share.title = 'Vyber, kdo další může tenhle účet používat';
        share.onclick = () => {
          if (slot.querySelector('.svc-share')) { slot.textContent = ''; return; }
          slot.textContent = '';
          slot.appendChild(shareForm(svc, acc, members, slot, skupiny));
        };
        row.appendChild(share);
      }
      // API klíč se znovu nepřihlašuje — špatný klíč = odebrat a přidat nový.
      if (acc.state !== 'ok' && acc.state !== 'unknown' && svc.kind !== 'apikey' && svc.kind !== 'token') {
        const again = el('button', 'btn ghost', 'Přihlásit');
        again.onclick = async () => {
          again.disabled = true;
          try {
            const r = svc.kind === 'whatsapp'
              ? await io.api('connect', {action: 'add', service: svc.id, account: svc.owner || ''})
              : (svc.kind === 'google' || svc.kind === 'github')
              ? await io.api('connect', {action: 'add', service: svc.id})
              : await io.api('connect', {action: 'login', name: acc.name});
            startLogin(svc, r, slot);
          } catch (err) {
            io.toast('Nepovedlo se: ' + err.message);
            again.disabled = false;
          }
        };
        row.appendChild(again);
      }
      // Google s víc účty: kterému Claude dává přednost (bez zvolení první podle abecedy).
      if (svc.kind === 'google' && acc.state === 'ok' && (svc.accounts || []).length > 1) {
        if (acc.vychozi) {
          row.appendChild(el('span', 'set-ok svc-vychozi', '★ Výchozí'));
        } else {
          const def = el('button', 'btn ghost', 'Nastavit jako výchozí');
          def.title = 'Claude použije tenhle účet, když neřekneš jiný';
          def.onclick = async () => {
            def.disabled = true;
            try {
              const r = await io.api('connect', {action: 'google-vychozi', email: acc.name});
              io.toast(r.detail || 'Uloženo.');
              load(true);
            } catch (err) { io.toast('Nepovedlo se: ' + err.message); def.disabled = false; }
          };
          row.appendChild(def);
        }
      }
      const del = el('button', 'btn ghost mcp-odebrat', 'Odebrat');
      del.title = 'Odebrat účet i s přihlášením';
      del.onclick = async () => {
        const question = (svc.kind === 'custom' ? `Odebrat napojení ${acc.label}? Smaže se i uložené přihlášení.`
          : svc.kind === 'whatsapp' ? `Odpojit WhatsApp ${acc.label}? Claude ti přestane psát a zařízení zmizí z Propojených zařízení v telefonu.`
          : svc.kind === 'github' ? `Odebrat GitHub ${acc.label}? Odhlásí se i gh, takže tady přestane fungovat i git push na GitHub.`
          : `Odebrat účet ${acc.label} (${svc.label})? Smaže se i uložené přihlášení nebo klíč.`) +
          (mine ? '\n\nKolegové, se kterými ho sdílíš, ho přestanou mít taky.' : '') +
          '\n\nProjeví se v nově otevřených chatech — v těch, co běží, zůstane do jejich zavření.';
        if (!(await HubDialog.confirm(question, {title: 'Odebrat napojení', ok: 'Odebrat', danger: true}))) return;
        try {
          const r = await io.api('connect', {action: 'remove', service: svc.id, name: acc.name});
          if (mine) {
            await gwShared({akce: 'sdilet-ucet', service: svc.id, account: acc.name, emaily: []})
              .catch(() => {});
          }
          io.toast(r.detail || 'Odebráno.');
          load(true);
        } catch (err) { io.toast('Nepovedlo se: ' + err.message); }
      };
      row.appendChild(del);
      wrapRow.appendChild(row);
      wrapRow.appendChild(slot);
      return wrapRow;
    }

    /* Kdo další účet uvidí. Klíče ani přihlášení se nikam nekopírují — brána
       je čte z tvého prostoru, ostatní dostanou jen most (sdilene-…). */
    function shareForm(svc, acc, members, slot, skupiny = []) {
      const f = el('div', 'svc-form svc-share');
      f.appendChild(el('div', 'set-note', 'Kdo další může účet ' + acc.label +
        ' používat? Budou pracovat pod tvým přihlášením' +
        (svc.id === 'google' ? ' — uvidí tvůj Gmail, Disk i Kalendář.' : '.') +
        ' Přihlašovací údaje neuvidí nikdo z nich.'));
      const picker = peopleChecks((shared && shared.people) || [],
                                  new Set(members.map((m) => m.email)));
      // Podkategorie firem (gateway/firmy.py): účet dostane každý, kdo do
      // podkategorie vidí — i ten, kdo k ní přibude později.
      const moznosti = (shared && shared.skupiny) || [];
      const groups = groupChecks(moznosti, new Set(skupiny.map((g) => g.id)));
      const save = el('button', 'btn primary', 'Uložit');
      const cancel = el('button', 'btn ghost', 'Zrušit');
      const btns = el('div', 'svc-acc');
      btns.append(save, cancel);
      f.append(picker);
      if (moznosti.length) {
        f.append(el('div', 'set-note', 'Nebo podkategoriím firem — účet pak dostane každý, kdo do nich vidí:'), groups);
      }
      // GitHub se sdílí jen do vybraných repozitářů (github-repa.js, hub/github_repa.py).
      const repaBox = svc.id === 'github' && window.HubGithubRepa
        ? HubGithubRepa.sdileni(acc, sharedItems(svc.id).find((n) => n.is_owner && n.account === acc.name)) : null;
      if (repaBox) f.append(repaBox);
      f.append(btns);
      cancel.onclick = () => { slot.textContent = ''; };
      save.onclick = async () => {
        save.disabled = true;
        const emaily = picker.value();
        const vybrane = groups.value();
        try {
          await gwShared({akce: 'sdilet-ucet', service: svc.id, account: acc.name,
                          label: acc.label, emaily, skupiny: vybrane,
                          ...(repaBox ? {repa: repaBox.value()} : {})});
          io.toast(emaily.length || vybrane.length ? 'Účet ' + acc.label + ' teď vidí i vybraní lidé.'
                                                   : 'Účet ' + acc.label + ' už s nikým nesdílíš.');
          load(false);
        } catch (err) {
          io.toast('Nepovedlo se: ' + err.message);
          save.disabled = false;
        }
      };
      return f;
    }

    // Účet, který mi nasdílel někdo jiný — jen ke čtení, spravuje ho vlastník.
    function sharedRow(n) {
      const row = el('div', 'svc-acc-wrap');
      const r = el('div', 'svc-acc');
      r.appendChild(el('span', 'mcp-dot set-ok', '●'));
      const col = el('span', 'onb-col');
      col.appendChild(el('span', null, n.label || n.account));
      col.appendChild(el('small', null, 'nasdílel ' + (n.owner_name || n.owner) +
        ' · v Claude jako ' + n.mcp_name));
      // GitHub nasdílený jen do vybraných repozitářů (hub/github_repa.py).
      if (n.repa && Object.keys(n.repa).length) {
        col.appendChild(el('small', 'svc-sharing', 'jen: ' + Object.entries(n.repa)
          .map(([k, v]) => k + (v === 'zapis' ? '' : ' (čtení)')).join(', ')));
      }
      r.appendChild(col);
      row.appendChild(r);
      return row;
    }

    /* GitHub: hlavní cesta je přihlášení kódem (gh auth login --web), token
       z GitHubu jen jako záloha schovaná pod odkazem. */
    function githubForm(svc, form) {
      form.textContent = '';
      form.appendChild(el('div', 'set-note',
        'Přihlásíš se na GitHubu a Claude pak umí všechno: repozitáře, issues, ' +
        'pull requesty, Actions, tajné údaje, spolupracovníky, nastavení i push.'));
      const slot = el('div', 'svc-slot');
      const go = el('button', 'btn primary', 'Přihlásit přes GitHub');
      go.onclick = async () => {
        go.disabled = true;
        go.textContent = 'Připravuju přihlášení…';
        try {
          const r = await io.api('connect', {action: 'add', service: svc.id});
          go.hidden = true;
          adv.hidden = true;
          startLogin(svc, r, slot);
        } catch (err) {
          io.toast('Nepovedlo se: ' + err.message);
          go.disabled = false;
          go.textContent = 'Přihlásit přes GitHub';
        }
      };
      form.appendChild(go);
      const adv = el('details', 'svc-adv');
      adv.appendChild(el('summary', null, 'Raději vložím vlastní token'));
      const steps = el('ol', 'mcp-steps');
      for (const step of svc.setup || []) {
        const li = el('li', 'mcp-step');
        const head = el('div', 'mcp-step-head');
        head.appendChild(el('strong', null, step.title));
        if (step.url) {
          head.appendChild(el('span', 'spacer'));
          const open = el('button', 'btn ghost', step.button || 'Otevřít');
          open.onclick = () => io.open(step.url);
          head.appendChild(open);
        }
        li.appendChild(head);
        li.appendChild(el('div', 'set-note', step.text));
        steps.appendChild(li);
      }
      adv.appendChild(steps);
      const token = field(adv, svc.field.label, '', svc.field.help);
      token.type = 'password';
      token.autocomplete = 'new-password';
      const useToken = el('button', 'btn primary', 'Napojit tokenem');
      useToken.onclick = async () => {
        const value = token.value.trim();
        if (!value) { io.toast('Vlož token.'); token.focus(); return; }
        useToken.disabled = true;
        useToken.textContent = 'Ověřuju token…';
        try {
          const r = await io.api('connect', {action: 'add', service: svc.id, account: value});
          token.value = '';
          startLogin(svc, r, slot);
        } catch (err) {
          io.toast('Nepovedlo se: ' + err.message);
        }
        useToken.disabled = false;
        useToken.textContent = 'Napojit tokenem';
      };
      token.onkeydown = (ev) => { if (ev.key === 'Enter') useToken.click(); };
      adv.appendChild(useToken);
      form.appendChild(adv);
      form.appendChild(slot);
    }

    /* Kód na github.com/login/device — nic se nevkládá zpátky, gh se GitHubu
       samo ptá, jestli už je potvrzeno. */
    function deviceLogin(svc, login, slot) {
      slot.textContent = '';
      const p = el('div', 'svc-login');
      p.appendChild(el('div', 'svc-step', '1. Zkopíruj tenhle kód:'));
      const codeRow = el('div', 'svc-paste');
      const code = el('input', 'svc-code');
      code.type = 'text';
      code.readOnly = true;
      code.value = login.code;
      code.onclick = () => code.select();
      const copy = el('button', 'btn ghost', 'Kopírovat');
      const copyCode = async () => {
        try { await navigator.clipboard.writeText(login.code); io.toast('Kód zkopírovaný.'); }
        catch (_) { code.select(); }
      };
      copy.onclick = copyCode;
      codeRow.append(code, copy);
      p.appendChild(codeRow);
      p.appendChild(el('div', 'svc-step',
        '2. Otevři GitHub, vlož kód a dej Authorize. Hotovo se tady ukáže samo.'));
      const openBtn = el('button', 'btn primary', 'Zkopírovat kód a otevřít GitHub');
      openBtn.onclick = () => { copyCode(); io.open(login.url); };
      p.appendChild(openBtn);
      const status = el('div', 'set-note svc-status', 'Čekám na potvrzení na GitHubu…');
      p.appendChild(status);
      const cancel = el('button', 'linkbtn', 'Zrušit');
      p.appendChild(cancel);
      slot.appendChild(p);
      let stopped = false;
      cancel.onclick = () => {
        stopped = true;
        io.api('connect', {action: 'cancel', id: login.id}).catch(() => {});
        slot.textContent = '';
        load(false);
      };
      (async () => {
        while (!stopped) {
          await wait(2000);
          if (stopped || !p.isConnected) break;
          let st;
          try {
            st = await io.api('connect', {action: 'status', id: login.id});
          } catch (_) { continue; }
          if (stopped || !st.done) continue;
          stopped = true;
          if (st.ok) {
            io.toast(st.message || 'GitHub napojený.');
            slot.textContent = '';
            load(true);
          } else {
            status.className = 'set-warn svc-status';
            status.textContent = st.message || 'Přihlášení se nepovedlo.';
          }
        }
      })();
    }

    /* WhatsApp: hub nainstaluje knihovnu, pustí spojení a ukazuje QR, dokud ho
       telefon s Claudovým číslem nenaskenuje (QR se každých ~20 s mění). */
    function whatsappLogin(svc, login, slot) {
      slot.textContent = '';
      const p = el('div', 'svc-login');
      p.appendChild(el('div', 'svc-step',
        'Na telefonu s Claudovým číslem: WhatsApp → ⋮ / Nastavení → Propojená zařízení → ' +
        'Propojit zařízení, a naskenuj kód:'));
      const qrBox = el('div', 'svc-qr');
      p.appendChild(qrBox);
      const status = el('div', 'set-note svc-status', login.phase || 'Připravuju…');
      p.appendChild(status);
      const cancel = el('button', 'linkbtn', 'Zrušit');
      p.appendChild(cancel);
      slot.appendChild(p);
      let stopped = false;
      let shown = '';
      const show = (svg) => {
        if (svg === shown) return;
        shown = svg;
        qrBox.innerHTML = svg || '';          // SVG z hub/qr.py, žádný cizí vstup
        qrBox.hidden = !svg;
      };
      show(login.qr || '');
      cancel.onclick = () => {
        stopped = true;
        io.api('connect', {action: 'cancel', id: login.id}).catch(() => {});
        slot.textContent = '';
        load(false);
      };
      (async () => {
        while (!stopped) {
          await wait(1500);
          if (stopped || !p.isConnected) break;
          let st;
          try {
            st = await io.api('connect', {action: 'status', id: login.id});
          } catch (_) { continue; }
          if (stopped) break;
          if (!st.done) {
            show(st.qr || '');
            if (st.phase) status.textContent = st.phase;
            continue;
          }
          stopped = true;
          if (st.ok) {
            io.toast(st.message || 'WhatsApp propojený.');
            slot.textContent = '';
            load(true);
          } else {
            show('');
            status.className = 'set-warn svc-status';
            status.textContent = st.message || 'Propojení se nepovedlo.';
          }
        }
      })();
    }

    function addForm(svc, form) {
      if (svc.kind === 'github') { githubForm(svc, form); return; }
      form.textContent = '';
      const inputs = {};
      if (svc.kind === 'custom') {
        inputs.label = field(form, 'Název', 'třeba Notion',
          'Podle něj napojení poznáš ty i Claude (jeho nástroje budou mcp__název__…).');
      } else if (svc.kind === 'whatsapp') {
        form.appendChild(el('div', 'set-note',
          'Na telefonu s Claudovým číslem pak naskenuješ QR (WhatsApp → Propojená zařízení). ' +
          'Claude ti potom píše jako normální kontakt a odpovědi bere jen z tvého čísla.'));
      } else if (svc.kind !== 'google') {
        inputs.label = field(form, 'Popisek účtu', 'třeba firma nebo osobní',
          'Podle něj účty poznáš ty i Claude.');
      }
      // Návod krok za krokem (token Mety) — tlačítko otevře přesně tu stránku.
      if ((svc.kind === 'token' || svc.kind === 'apikey') && (svc.setup || []).length) {
        const steps = el('ol', 'mcp-steps');
        for (const step of svc.setup) {
          const li = el('li', 'mcp-step');
          const head = el('div', 'mcp-step-head');
          head.appendChild(el('strong', null, step.title));
          if (step.url) {
            head.appendChild(el('span', 'spacer'));
            const go = el('button', 'btn ghost', step.button || 'Otevřít');
            go.onclick = () => io.open(step.url);
            head.appendChild(go);
          }
          li.appendChild(head);
          li.appendChild(el('div', 'set-note', step.text));
          steps.appendChild(li);
        }
        form.appendChild(steps);
      }
      if (svc.field) {
        inputs.account = field(form, svc.field.label,
          svc.kind === 'custom' ? 'https://…' : '', svc.field.help);
        if (svc.field.secret) inputs.account.type = 'password';
      }
      // Nepovinné jako v oficiální appce: jen pro servery, které si klienta
      // OAuth neumí zaregistrovat samy.
      const optional = {};
      if (svc.kind === 'custom') {
        const adv = el('details', 'svc-adv');
        adv.appendChild(el('summary', null, 'Pokročilá nastavení'));
        optional.client_id = field(adv, 'OAuth Client ID (nepovinné)', '');
        optional.client_secret = field(adv, 'OAuth Client Secret (nepovinné)', '');
        optional.client_secret.type = 'password';
        // Správce hesel jinak vyplní heslo do Secretu a e-mail do Client ID před ním.
        optional.client_secret.autocomplete = 'new-password';
        optional.client_id.autocomplete = 'off';
        optional.client_id.setAttribute('data-lpignore', 'true');
        optional.client_secret.setAttribute('data-lpignore', 'true');
        adv.appendChild(el('small', 'set-note',
          'Vyplň, jen když služba vydává vlastní přihlašovací klienty. ' +
          'Jako adresu pro přesměrování (redirect URI) jim zadej ' + (svc.redirect || '') + '.'));
        form.appendChild(adv);
      }
      const goText = svc.kind === 'google' ? 'Přihlásit Google účet'
        : svc.kind === 'custom' ? 'Přidat'
        : svc.kind === 'whatsapp' ? 'Pokračovat k QR kódu'
        : (svc.kind === 'apikey' || svc.kind === 'token') ? 'Napojit' : 'Přihlásit';
      const go = el('button', 'btn primary', goText);
      form.appendChild(go);
      const slot = el('div', 'svc-slot');
      form.appendChild(slot);
      for (const input of [...Object.values(inputs), ...Object.values(optional)]) {
        input.onkeydown = (ev) => { if (ev.key === 'Enter') go.click(); };
      }
      go.onclick = async () => {
        const payload = {action: 'add', service: svc.id};
        for (const [key, input] of Object.entries(inputs)) {
          payload[key] = input.value.trim();
          if (!payload[key]) {
            io.toast(key === 'label' ? (svc.kind === 'custom' ? 'Pojmenuj napojení.'
                                                               : 'Pojmenuj účet, ať se dají poznat.')
                                     : 'Vyplň ' + svc.field.label + '.');
            input.focus();
            return;
          }
        }
        for (const [key, input] of Object.entries(optional)) {
          if (input.value.trim()) payload[key] = input.value.trim();
        }
        go.disabled = true;
        go.textContent = svc.kind === 'custom' ? 'Připojuju se k serveru…' : 'Připravuju přihlášení…';
        try {
          const r = await io.api('connect', payload);
          go.hidden = true;
          for (const input of [...Object.values(inputs), ...Object.values(optional)]) input.disabled = true;
          startLogin(svc, r, slot);
        } catch (err) {
          io.toast('Nepovedlo se: ' + err.message);
          go.disabled = false;
          go.textContent = goText;
        }
      };
    }

    /* Přihlášení: tlačítko na stránku služby a pole na adresu, kam to potom
       přesměrovalo. Na počítači to většinou doběhne samo (hlídá se stav). */
    function startLogin(svc, r, slot) {
      const login = r.login || {};
      if (login.done) {
        io.toast(login.message || 'Přihlášeno.');
        load(true);
        return;
      }
      if (login.code) { deviceLogin(svc, login, slot); return; }
      if (svc.kind === 'whatsapp') { whatsappLogin(svc, login, slot); return; }
      slot.textContent = '';
      const p = el('div', 'svc-login');
      p.appendChild(el('div', 'svc-step', '1. Otevři přihlášení a potvrď přístup.'));
      const who = svc.kind === 'custom' && r.name ? r.name : svc.label;
      const openBtn = el('button', 'btn primary', 'Otevřít přihlášení — ' + who);
      openBtn.onclick = () => io.open(login.url);
      p.appendChild(openBtn);
      p.appendChild(el('div', 'svc-step', data && data.on_server
        ? '2. Stránka, kam tě to pak pošle, se nenačte — to je v pořádku. Zkopíruj celou adresu z adresního řádku a vlož ji sem:'
        : '2. Hotovo se ukáže samo. Kdyby ne, vlož sem adresu z adresního řádku stránky, kam tě to poslalo:'));
      const row = el('div', 'svc-paste');
      const input = el('input');
      input.type = 'text';
      input.placeholder = 'http://localhost…';
      input.autocomplete = 'off';
      const done = el('button', 'btn primary', 'Dokončit');
      row.appendChild(input);
      row.appendChild(done);
      p.appendChild(row);
      const status = el('div', 'set-note svc-status');
      p.appendChild(status);
      const cancel = el('button', 'linkbtn', 'Zrušit');
      p.appendChild(cancel);
      slot.appendChild(p);

      let stopped = false;
      const finish = (res) => {
        stopped = true;
        io.toast(res.message || 'Napojeno.');
        slot.textContent = '';
        load(true);
      };
      done.onclick = async () => {
        const value = input.value.trim();
        if (!value) { input.focus(); return; }
        done.disabled = true;
        status.className = 'set-note svc-status';
        status.textContent = 'Ověřuju…';
        try {
          const res = await io.api('connect', {action: 'finish', id: login.id, url: value});
          if (res.done && res.ok) { finish(res); return; }
          status.className = 'set-warn svc-status';
          status.textContent = res.message || 'Přihlášení se nepovedlo.';
          if (res.done) stopped = true;
          else done.disabled = false;
        } catch (err) {
          status.className = 'set-warn svc-status';
          status.textContent = err.message;
          done.disabled = false;
        }
      };
      input.onkeydown = (ev) => { if (ev.key === 'Enter') done.click(); };
      cancel.onclick = () => {
        stopped = true;
        io.api('connect', {action: 'cancel', id: login.id}).catch(() => {});
        slot.textContent = '';
        load(false);
      };
      (async () => {
        while (!stopped) {
          await wait(1500);
          if (stopped || !p.isConnected) break;
          let st;
          try {
            st = await io.api('connect', {action: 'status', id: login.id});
          } catch (_) { continue; }
          if (stopped) break;
          if (st.done && st.ok) { finish(st); break; }
          if (st.done) {
            stopped = true;
            status.className = 'set-warn svc-status';
            status.textContent = st.message || 'Přihlášení se nepovedlo.';
            done.disabled = true;
          }
        }
      })();
    }

    // Klient OAuth pro Google na počítači (na serveru ho drží správce brány).
    function googleClient(svc) {
      const f = el('div', 'svc-form');
      const steps = el('ol', 'mcp-steps');
      for (const step of svc.setup || []) {
        const li = el('li', 'mcp-step');
        const head = el('div', 'mcp-step-head');
        head.appendChild(el('strong', null, step.title));
        if (step.url) {
          head.appendChild(el('span', 'spacer'));
          const go = el('button', 'btn ghost', step.button || 'Otevřít');
          go.onclick = () => io.open(step.url);
          head.appendChild(go);
        }
        li.appendChild(head);
        li.appendChild(el('div', 'set-note', step.text));
        steps.appendChild(li);
      }
      f.appendChild(steps);
      const id = field(f, 'Client ID', '….apps.googleusercontent.com');
      const secret = field(f, 'Client secret');
      secret.type = 'password';
      const save = el('button', 'btn primary', 'Uložit klienta');
      save.onclick = async () => {
        save.disabled = true;
        try {
          const r = await io.api('connect', {action: 'google-client',
                                             client_id: id.value, client_secret: secret.value});
          io.toast(r.detail || 'Uloženo.');
          load(false);
        } catch (err) {
          io.toast('Nepovedlo se: ' + err.message);
          save.disabled = false;
        }
      };
      f.appendChild(save);
      return f;
    }

    load(false);
    return wrap;
  }

  /* Napojení a pluginy: dva obchody vedle sebe.
       Claude Code Marketplace — co rozšiřuje Clauda: pluginy (katalog),
         MCP (služby a napojení) a skilly (moje příkazy, z pluginů, z Obsidianu).
       Aladin Market — co rozšiřuje samotnou appku: pluginy appky, motivy,
         napojení, která Aladin přináší (WhatsApp, prohlížeč…), a přibalené skilly.
     Záložka s Moje | Objevit má u sebe přepínač; volba se pamatuje. */
  const TRHY = {
    cc: {
      nazev: 'Claude Code Marketplace', pod: 'Pluginy, MCP a skilly pro chaty', ico: 'i-terminal',
      tabs: [['pluginy', 'Pluginy', 'i-plus', true], ['mcp', 'MCP', 'i-hub', true], ['skilly', 'Skilly', 'i-book', false]],
    },
    paluba: {
      nazev: 'Aladin Market', pod: 'Pluginy, motivy, MCP a skilly pro Aladina', ico: 'i-paluba',
      tabs: [['pluginy', 'Pluginy', 'i-plus', true], ['motivy', 'Motivy', 'i-sun', true],
             ['mcp', 'MCP', 'i-hub', false], ['skilly', 'Skilly', 'i-bolt', false]],
    },
    // Co používají a sdílí kolegové z firmy (komunita.js, hub/komunita.py). Záložky = filtr druhu.
    komunita: {
      nazev: 'Komunita', pod: 'Co používají tvoji kolegové', ico: 'i-user',
      tabs: [['vse', 'Vše', 'i-user', false], ['plugin', 'Pluginy', 'i-plus', false],
             ['skill', 'Skilly', 'i-book', false], ['napojeni', 'Napojení', 'i-hub', false],
             ['agent', 'Agenti', 'i-user', false]],
    },
  };
  const ROZ_STARE ={skilly: ['cc', 'skilly'], konektory: ['cc', 'mcp'], pluginy: ['cc', 'pluginy'], appka: ['paluba', 'pluginy']};

  function napojeniStranka() {
    const box = rozsireni();
    const naPc = !naServeru();
    const obal = el('div', 'ns-napojeni');
    obal.appendChild(box);
    if (naPc) {
      // Napojení až při použití (hub/mcp_lina.py) — jen v appce na počítači.
      obal.appendChild(skupina('Možnosti napojení', [
        prep('Spouštět napojení až při použití', 'Šetří stovky MB paměti na chat. Platí v nově otevřených chatech.',
          !(state.config && state.config.mcp_lina === false), (on) => ulozTise({mcp_lina: on})),
      ]));
      if ((state.config || {}).gw_logged_in) obal.appendChild(blok(ucet('napojeni')));
    }
    return obal;
  }

  function rozsireni() {
    const box = section('Napojení a pluginy',
      'Claude Code Marketplace rozšiřuje Aladina v chatech — pluginy, napojení na služby a skilly. ' +
      'Aladin Market rozšiřuje samotnou appku — pluginy, motivy vzhledu a to, co Aladin přináší sama.');
    const uloz = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* soukromé okno */ } };
    const cti = (k) => { try { return localStorage.getItem(k) || ''; } catch (_) { return ''; } };
    // Záložky z doby před dvěma obchody (hub-roz-tab) se převezmou jednou.
    const stara = ROZ_STARE[cti('hub-roz-tab')];
    if (stara && !cti('hub-roz-trh')) {
      uloz('hub-roz-trh', stara[0]);
      uloz('hub-roz-tab-' + stara[0], stara[1]);
      try { localStorage.removeItem('hub-roz-tab'); } catch (_) { /* nic */ }
    }
    let trh = TRHY[cti('hub-roz-trh')] ? cti('hub-roz-trh') : 'cc';
    const kdeV = (t) => {
      const k = cti('hub-roz-tab-' + t);
      return TRHY[t].tabs.some(([id]) => id === k) ? k : TRHY[t].tabs[0][0];
    };
    let kde = kdeV(trh);
    let cim = cti('hub-roz-cim') === 'objevit' ? 'objevit' : 'moje';
    const P = window.HubPluginy;

    const volba = el('div', 'trh-volba');
    const tabs = el('div', 'plg-tabs roz-tabs');
    const prepinac = el('div', 'plg-tabs roz-moje');       // Moje | Objevit
    const telo = el('div', 'roz-telo');
    const ikona = (ico) => (document.getElementById(ico) ? ico : 'i-hub');

    for (const [id, t] of Object.entries(TRHY)) {
      const b = el('button', 'trh-karta');
      b.type = 'button';
      b.dataset.k = id;
      b.innerHTML = '<span class="trh-ico"><svg class="ico"><use href="#' + ikona(t.ico) + '"/></svg></span>' +
                    '<span class="trh-text"><b></b><small></small></span>';
      b.querySelector('b').textContent = t.nazev;
      b.querySelector('small').textContent = t.pod;
      b.onclick = () => {
        if (trh === id) return;
        trh = id;
        kde = kdeV(id);
        uloz('hub-roz-trh', id);
        zalozky();
        kresli();
      };
      volba.appendChild(b);
    }

    const opts = () => ({
      setMotiv: io.setMotiv, open: io.open,
      vychozi: (() => {
        const d = (state.palette && state.palette.dark) || {};
        return [d.BG, d.BG_CARD, d.AMBER, d.CLOUD, d.FG_BRIGHT].filter(Boolean);
      })(),
      // Po instalaci pluginu z katalogu Aladina: zpátky do Moje, kde se zapíná.
      poInstalaci: () => { const t = prepinac.querySelector('.plg-tab[data-k="moje"]'); if (t) t.click(); },
    });

    /* Z Komunity jinam: po „Přidat i mně“ u služby rovnou formulář jejího účtu. */
    function prejdi(kam, sluzba) {
      trh = 'cc';
      kde = kam === 'pluginy' ? 'pluginy' : 'mcp';
      cim = kam === 'pluginy' ? 'objevit' : 'moje';
      uloz('hub-roz-trh', trh);
      uloz('hub-roz-tab-cc', kde);
      uloz('hub-roz-cim', cim);
      zalozky();
      kresli();
      if (!sluzba) return;
      let pokus = 0;
      const najdi = () => {
        const add = telo.querySelector('.svc-card[data-service="' + CSS.escape(sluzba) + '"] .svc-add');
        if (add) {
          add.scrollIntoView({block: 'center'});
          const form = add.nextElementSibling;
          if (!form || form.hidden) add.click();
        } else if (++pokus < 40 && telo.isConnected) setTimeout(najdi, 250);
      };
      najdi();
    }

    function obsah(objevit) {
      if (trh === 'komunita') {
        return global.HubKomunita ? HubKomunita.panel({...io, prejdi}, kde === 'vse' ? '' : kde)
          : el('div', 'set-note', 'Tahle část potřebuje obnovit okno (Ctrl+R).');
      }
      if (trh === 'cc' && kde === 'mcp') return napojeni(objevit);
      if (trh === 'paluba' && kde === 'mcp') return palubaMcp();
      if (!P) return el('div', 'set-note', 'Načítám…');
      if (trh === 'cc') return kde === 'pluginy' ? P.claudeCode(objevit ? 'objevit' : 'moje') : P.skilly();
      if (!P.motivy) return el('div', 'set-note', 'Tahle část potřebuje obnovit okno (Ctrl+R).');
      if (kde === 'pluginy') return objevit ? P.market('pluginy', opts()) : P.appka();
      if (kde === 'motivy') return objevit ? P.market('motivy', opts()) : P.motivy(opts());
      return P.palubaSkilly();
    }

    function zalozky() {
      tabs.textContent = '';
      for (const [id, text, ico] of TRHY[trh].tabs) {
        const b = el('button', 'plg-tab');
        b.innerHTML = '<svg class="ico"><use href="#' + ico + '"/></svg><span></span>';
        b.querySelector('span').textContent = text;
        b.dataset.k = id;
        b.onclick = () => { kde = id; uloz('hub-roz-tab-' + trh, id); kresli(); };
        tabs.appendChild(b);
      }
    }

    function kresli() {
      for (const b of volba.children) {
        b.classList.toggle('on', b.dataset.k === trh);
        b.setAttribute('aria-pressed', b.dataset.k === trh ? 'true' : 'false');
      }
      for (const b of tabs.children) b.classList.toggle('on', b.dataset.k === kde);
      const maObjevit = !!(TRHY[trh].tabs.find(([id]) => id === kde) || [])[3];
      prepinac.hidden = !maObjevit;
      for (const b of prepinac.children) b.classList.toggle('on', b.dataset.k === cim);
      telo.textContent = '';
      telo.appendChild(obsah(maObjevit && cim === 'objevit'));
    }

    for (const [id, text] of [['moje', 'Moje'], ['objevit', 'Objevit']]) {
      const b = el('button', 'plg-tab', text);
      b.dataset.k = id;
      b.onclick = () => { cim = id; uloz('hub-roz-cim', id); kresli(); };
      prepinac.appendChild(b);
    }
    const hlava = el('div', 'roz-hlava');
    hlava.append(tabs, prepinac);
    // Nová plocha Pluginy (pluginy-plocha.js) — původní zobrazení zůstává k dispozici (hub-roz-stary).
    if (global.HubPluginyPlocha && cti('hub-roz-stary') !== '1') {
      box.textContent = '';
      box.appendChild(HubPluginyPlocha.panel({
        io, state, P, sluzby, soucastAppky,
        komunita: (extra) => HubKomunita.panel({...io, ...extra}, ''),
        stare: (t) => {                 // Aladin Market: motivy, pluginy appky, MCP appky
          const w = el('div');
          w.appendChild(P.market('pluginy', opts()));
          w.appendChild(el('div', 'set-title plg-podnadpis', 'Moje pluginy appky'));
          w.appendChild(P.appka());
          w.appendChild(el('div', 'set-title plg-podnadpis', 'Motivy'));
          w.appendChild(P.motivy(opts()));
          w.appendChild(el('div', 'set-title plg-podnadpis', 'Napojení, která přináší Aladin'));
          w.appendChild(palubaMcp());
          return w;
        },
        staryPohled: () => { uloz('hub-roz-stary', '1'); box.replaceWith(rozsireni()); },
      }));
      return box;
    }
    const novy = el('button', 'btn ghost', 'Nový vzhled');
    novy.type = 'button';
    novy.onclick = () => { uloz('hub-roz-stary', ''); box.replaceWith(rozsireni()); };
    hlava.appendChild(novy);
    box.append(volba, hlava, telo);
    zalozky();
    kresli();
    return box;
  }

  /* Aladin Market → MCP: napojení, která přináší Aladin sama. WhatsApp
     (karta služby z hub/connect.py) a „Součást appky" — prohlížeč, spojení
     s počítačem a sdílená napojení od kolegů. Ty spravuje hub, odebrat nejdou. */
  function palubaMcp() {
    const box = el('div');
    box.appendChild(el('div', 'set-note',
      'Napojení, která přináší Aladin: WhatsApp, přes který ti Claude píše a ptá se tě, ' +
      'a nástroje appky — prohlížeč, spojení s počítačem a napojení sdílená od kolegů.'));
    box.appendChild(el('div', 'set-title plg-podnadpis', 'WhatsApp'));
    box.appendChild(sluzby(null, (svc) => svc.id === 'whatsapp'));
    box.appendChild(el('div', 'set-title plg-podnadpis', 'Součást appky'));
    const summary = el('div', 'set-row');
    const list = el('div', 'onb-list mcp-appka');
    box.append(summary, list);
    const naServeru = !!(state.config && state.config.gateway_user);
    const PEVNE = [
      {nazev: 'Prohlížeč pro Clauda', ico: 'i-globe', popis: 'vestavěný prohlížeč, který vidíš v appce',
       chybi: 'Aladin ho napojí sama, jakmile je v appce zapnutý vestavěný prohlížeč.'},
      {nazev: 'Spojení s počítačem', ico: 'i-laptop', popis: 'Claude ze serveru sahá na tvůj počítač',
       chybi: naServeru ? 'Napojí se samo, když je tvůj prostor na serveru spojený s počítačem.'
                        : 'Funguje v prostoru na serveru — Claude odtamtud sahá na tenhle počítač. Tady ho nepotřebuješ.'},
    ];

    function radek(info, x) {
      const [cls, dot] = x ? (MCP_STATES[x.state] || MCP_STATES.unknown) : MCP_STATES.unknown;
      const row = el('div', 'onb-row mcp-row' + (x ? '' : ' plg-zasedle'));
      row.appendChild(window.HubPluginy ? HubPluginy.ikonka(info.nazev, info.ico) : el('span'));
      row.appendChild(Object.assign(el('span', 'mcp-dot ' + cls), {textContent: x ? dot : '–'}));
      const col = el('span', 'onb-col');
      col.appendChild(el('span', null, info.nazev));
      col.appendChild(el('small', null, x
        ? info.popis + (x.state !== 'ok' && x.status ? ' · ' + x.status : '')
        : 'není zapnuté · ' + info.chybi));
      row.appendChild(col);
      return row;
    }

    function draw(data) {
      list.textContent = '';
      summary.textContent = '';
      if (data.ok === false && data.detail) summary.appendChild(el('span', 'set-warn', data.detail));
      const appky = (data.servers || []).map((x) => [soucastAppky(x), x]).filter(([info]) => info);
      for (const pevne of PEVNE) {
        if (!appky.some(([info]) => info.nazev === pevne.nazev)) list.appendChild(radek(pevne, null));
      }
      for (const [info, x] of appky) list.appendChild(radek(info, x));
    }

    async function load() {
      summary.textContent = '';
      summary.appendChild(el('span', 'set-dim', 'Načítám…'));
      try {
        let data = await io.api('mcp');
        // Hub se zrovna ptá serverů — počkat, ale ne donekonečna a ne po odchodu ze záložky.
        for (let i = 0; data.running && i < 100; i++) {
          summary.textContent = '';
          summary.appendChild(el('span', 'set-dim', 'Zjišťuji, která napojení odpovídají…'));
          await new Promise((r) => setTimeout(r, 1200));
          if (!box.isConnected) return;
          data = await io.api('mcp');
        }
        if (!data.running) mcpLast = data;
        draw(data);
      } catch (err) {
        summary.textContent = '';
        summary.appendChild(el('span', 'set-warn', 'Nepovedlo se: ' + err.message));
      }
    }

    if (mcpLast) draw(mcpLast);
    else for (const pevne of PEVNE) list.appendChild(radek(pevne, null));
    load();
    return box;
  }

  /* Napojení, která jsou součástí appky (hub je zakládá a spravuje sám). */
  function soucastAppky(s) {
    const t = s.target || '';
    if (s.name === 'playwright' && /playwright_bridge/.test(t)) {
      return {nazev: 'Prohlížeč pro Clauda', ico: 'i-globe', popis: 'vestavěný prohlížeč, který vidíš v appce'};
    }
    if (s.name === 'pocitac' || /pocitac_mcp/.test(t)) {
      return {nazev: 'Spojení s počítačem', ico: 'i-laptop', popis: 'Claude ze serveru sahá na tvůj počítač'};
    }
    if (s.name === 'gemini' && /gemini_mcp/.test(t)) {
      return {nazev: 'Gemini pro Clauda', ico: 'i-star', popis: 'obrázky, nahrávky a videa přes Google AI Pro (AI agenti → Gemini)'};
    }
    if (/^sdilene-/.test(s.name) || /sdilene_mcp/.test(t)) {
      return {nazev: 'Sdílené: ' + s.name.replace(/^sdilene-/, ''), ico: 'i-user', popis: 'napojení, které s tebou sdílí kolega'};
    }
    return null;
  }

  function napojeni(objevit) {
    const box = el('div');
    // Objevit: katalog (konektory claude.ai + registr MCP serverů).
    if (objevit) {
      box.appendChild(el('div', 'set-note',
        'Najdi službu a přidej ji jedním klikem. Přihlásíš se pak v záložce Moje.'));
      if (window.HubPluginy) box.appendChild(HubPluginy.katalogNapojeni(() => {
        try { localStorage.setItem('hub-roz-cim', 'moje'); } catch (_) { /* nic */ }
        const t = document.querySelector('.roz-moje .plg-tab[data-k="moje"]');
        if (t) t.click();
      }));
      return box;
    }
    box.appendChild(el('div', 'set-note',
      'Služby a nástroje, se kterými Claude umí pracovat — e-mail, kalendář, úkoly, design… ' +
      'Další najdeš v záložce Objevit.'));
    box.appendChild(el('div', 'set-title plg-podnadpis', 'Služby'));
    let sluzbyServery = null;            // MCP servery, které už mají karty služeb
    // WhatsApp patří do Aladin Marketu → MCP (palubaMcp).
    box.appendChild(sluzby((d) => {
      const nove = (d.servers || []).join('|');
      if (sluzbyServery && [...sluzbyServery].join('|') === nove) return;   // bez blikání při kontrole
      sluzbyServery = new Set(d.servers || []);
      if (mcpLast) draw(mcpLast);
    }, (svc) => svc.id !== 'whatsapp'));
    box.appendChild(el('div', 'set-title plg-podnadpis', 'Ostatní napojení'));
    const summary = el('div', 'set-row');
    const list = el('div', 'onb-list');
    const btns = el('div', 'onb-btns');
    const check = el('button', 'actionbtn', 'Zkontrolovat znovu');
    btns.appendChild(check);
    const tech = el('div');
    tech.append(summary, list, btns);
    box.appendChild(tech);

    function busy(text) {
      summary.textContent = '';
      summary.appendChild(el('span', 'set-dim', text));
      check.disabled = true;
    }

    function draw(data) {
      check.disabled = false;
      mcpLast = data;
      const servers = data.servers || [];
      const c = data.counts || {};

      if (!data.ok && data.detail) {
        summary.textContent = '';
        summary.appendChild(el('span', 'set-warn', data.detail));
      }
      list.textContent = '';
      if (!servers.length) list.appendChild(el('div', 'empty', '(žádné napojení)'));
      if (data.disk && data.disk.nizko) {
        list.appendChild(el('div', 'set-note set-warn',
          'Na disku zbývá jen ' + data.disk.volno_mb + ' MB. Napojení spouštěná přes npx se bez místa nerozbalí a nepřipojí — uvolni místo nebo napiš správci.'));
      }
      // Funkční nahoře, pak co chce přihlásit, pak zbytek; uvnitř podle abecedy.
      const PORADI = {ok: 0, auth: 1, local: 2, pc: 2};
      // Napojení jen pro jednu složku (scope local) je jiné než stejnojmenné v kartě služby.
      const mimoSluzby = sluzbyServery ? servers.filter((x) => x.scope === 'local' || !sluzbyServery.has(x.name)) : servers;
      // Součást appky a WhatsApp ukazuje Aladin Market → MCP (palubaMcp).
      const ostatni = mimoSluzby.filter((x) => !soucastAppky(x) && x.name !== 'whatsapp');
      // Počty jen za to, co je tady vidět (služby mají stav ve svých kartách).
      summary.textContent = '';
      if (data.ok !== false && ostatni.length) {
        const ok = ostatni.filter((x) => x.state === 'ok').length;
        summary.appendChild(el('span', 'set-ok', ok + ' z ' + ostatni.length + ' připojeno'));
      }
      if (!ostatni.length && servers.length) list.appendChild(el('div', 'set-note', 'Žádná další napojení — všechna jsou mezi službami výš.'));
      const serazene = ostatni.slice().sort((a, b) =>
        ((PORADI[a.state] ?? 3) - (PORADI[b.state] ?? 3)) ||
        a.name.replace(/^claude\.ai /, '').localeCompare(b.name.replace(/^claude\.ai /, ''), 'cs'));
      const tik = ++drawTik;
      serazene.forEach((s, i) => setTimeout(() => {
        if (tik !== drawTik) return;       // mezitím přišel novější výsledek
        const [cls, dot, fallback] = MCP_STATES[s.state] || MCP_STATES.unknown;
        const row = el('div', 'onb-row mcp-row plg-vstup');
        const jmeno = s.name.replace(/^claude\.ai /, '');
        row.appendChild(window.HubPluginy ? HubPluginy.ikonka(jmeno, s.name.startsWith('claude.ai ') ? 'i-globe' : 'i-hub', HubPluginy.logoZUrl(s.target || '')) : el('span'));
        row.appendChild(Object.assign(el('span', 'mcp-dot ' + cls), {textContent: dot}));
        const col = el('span', 'onb-col');
        col.appendChild(el('span', null, jmeno + (s.name.startsWith('claude.ai ') ? '  · z účtu claude.ai' : '')));
        const where = [s.status || fallback];
        if (s.where) where.push(s.where);
        col.appendChild(el('small', null, where.join(' · ')));
        if (s.target) col.appendChild(el('small', 'mcp-target', s.target));
        row.appendChild(col);
        row.appendChild(el('span', 'spacer'));
        // Odebrat (hub/napojeni_odebrat.py): odhlásí, odregistruje a dočistí přihlášení.
        // Co odsud odebrat nejde, řekne odkud je a jak na něj.
        const odeb = s.odebrat || {lze: !!s.removable};
        if (odeb.lze) {
          const del = el('button', 'btn ghost mcp-odebrat', 'Odebrat');
          del.title = 'Odebrat napojení i s přihlášením';
          del.onclick = async (ev) => {
            ev.stopPropagation();
            const kde = odeb.kde ? '\n\nZapsané: ' + odeb.kde + '.' : '';
            if (!(await HubDialog.confirm('Odebrat napojení ' + jmeno + '? Smaže se i uložené přihlášení k němu.' + kde +
                '\n\nProjeví se v nově otevřených chatech — v těch, co běží, zůstane do jejich zavření.',
                {title: 'Odebrat napojení', ok: 'Odebrat', danger: true}))) return;
            del.disabled = true;
            try {
              const r = await io.api('mcp', {action: 'remove', name: s.name,
                                             scope: s.scope === 'local' ? 'local' : 'user', path: s.scope === 'local' ? s.where : ''});
              io.toast(r.detail || (jmeno + ' odebráno.'));
              load(true);
            } catch (err) { io.toast('Nepovedlo se: ' + err.message); del.disabled = false; }
          };
          row.appendChild(del);
        } else if (odeb.jak) {
          const jak = el('button', 'btn ghost mcp-odebrat', 'Jak odebrat?');
          jak.title = odeb.kde || '';
          jak.onclick = async (ev) => {
            ev.stopPropagation();
            const otevrit = await HubDialog.confirm((odeb.kde ? odeb.kde + '.\n\n' : '') + odeb.jak,
              {title: 'Odebrat odsud nejde', ok: odeb.odkaz ? 'Otevřít claude.ai' : 'Rozumím', zrusit: 'Zavřít', danger: false});
            if (otevrit && odeb.odkaz) (io.open ? io.open(odeb.odkaz) : window.open(odeb.odkaz, '_blank', 'noopener'));
          };
          row.appendChild(jak);
        }
        list.appendChild(row);
      }, i * 45));
    }

    let drawTik = 0;
    async function load(refresh) {
      busy(refresh ? 'Ptám se serverů…' : 'Načítám…');
      let data;
      try {
        data = await io.api('mcp' + (refresh ? '?refresh=1' : ''));
        } catch (err) {
        summary.textContent = '';
        summary.appendChild(el('span', 'set-warn', 'Nepovedlo se: ' + err.message));
        check.disabled = false;
        return;
      }
      while (data.running) {
        busy('Zjišťuji, která napojení odpovídají… (každé se ptá zvlášť, chvíli to trvá)');
          await new Promise(r => setTimeout(r, 1200));
        try {
          data = await io.api('mcp');
        } catch (err) {
          summary.textContent = '';
          summary.appendChild(el('span', 'set-warn', 'Nepovedlo se: ' + err.message));
          check.disabled = false;
          return;
        }
      }
      draw(data);
    }

    check.onclick = () => load(true);
    if (mcpLast) draw(mcpLast);          // ať je hned vidět minulý výsledek
    load(false);                         // a na pozadí se dotáhne aktuální
    return box;
  }

  /* Hub na serveru (brána): zdroj patří serveru a novou verzi si server
     připraví sám (gateway/update.sh). Instalovat do domova prostoru nemá
     smysl — nabízí se jen přepnutí prostoru na připravenou verzi. */
  function aktualizaceServer() {
    const box = section('Aktualizace aplikace',
      'Novou verzi si server připraví sám, na pozadí — tvému prostoru se nic ' +
      'nevymění pod rukama. Když je hotová, aplikace nabídne Aktualizovat: ' +
      'přepne se a otevřené rozhovory se vrátí.');
    const row = el('div', 'set-row');
    row.appendChild(el('span', 'set-ver', 'Tvoje verze: ' + state.version.version));
    box.appendChild(row);
    // Připravenou novější verzi jde zapnout i odsud (hub.js, hubServerUpdate).
    fetch('/gw/verze', {credentials: 'same-origin'})
      .then((r) => (r.ok ? r.json() : null))
      .then((v) => {
        const nova = v && v.nejnovejsi;
        if (!nova || nova === state.version.version || !window.hubServerUpdate) return;
        const btns = el('div', 'onb-btns');
        const go = el('button', 'actionbtn', 'Přepnout na verzi ' + nova);
        go.onclick = () => window.hubServerUpdate();
        btns.appendChild(go);
        row.after(btns);
      }).catch(() => { /* starší brána */ });
    const status = el('div', 'set-status');
    status.textContent = 'Zjišťuju, jak dopadla poslední aktualizace serveru…';
    box.appendChild(status);
    io.api('update-check').then((v) => {
      const s = (v && v.server) || {};
      if (!s.checked_at) {
        status.textContent = 'Aktualizace serveru zatím neproběhla.';
        return;
      }
      const when = new Date(s.checked_at * 1000).toLocaleString('cs-CZ');
      status.className = 'set-status ' + (s.ok === false ? 'warn' : 'ok');
      status.textContent = `Naposledy ${when}: ${s.detail || ''}`;
    }).catch(() => { status.textContent = ''; });
    return box;
  }

  /* Hlas: diktování, předčítání a hovor s Claudem — jen přes ElevenLabs
     (hub/eleven.py, hlas.js). Kdo ho napojený nemá, 🔊 nevidí a mikrofon vede sem. */
  function hlas() {
    const box = section('Hlas', 'Diktuj místo psaní, nech si odpovědi číst nahlas a mluv s Claudem jako s hlasovým agentem.');
    const cteniWrap = el('div', 'hlas-ready');
    const UKAZKA = 'Ahoj, tady je Aladin. Tímhle hlasem ti budu číst odpovědi.';
    const ELEVEN_SVG = '<svg class="hlas-ico" viewBox="0 0 24 24"><rect x="7" y="4" width="3.2" height="16" rx=".6"/>' +
                       '<rect x="13.8" y="4" width="3.2" height="16" rx=".6"/></svg>';
    let elevenForm = false;           // rozbalený formulář na klíč

    function tile(ico, title, sub, on) {
      const t = el('button', 'onb-tile hlas-tile' + (on ? ' on' : ''));
      t.innerHTML = '<svg class="hlas-ico"><use href="#' + ico + '"/></svg>';
      const col = el('span');
      col.append(el('span', 'onb-tile-t', title), el('span', 'onb-tile-s', sub));
      t.appendChild(col);
      return t;
    }

    function playBtn(opts) {
      const play = el('span', 'hlas-play');
      play.title = 'Přehrát ukázku';
      play.setAttribute('role', 'button');
      // Během přípravy se točí kolečko, během čtení je tam stop.
      play.innerHTML = '<svg class="hlas-i-play"><use href="#i-play"/></svg>' +
                       '<svg class="hlas-i-stop"><use href="#i-stop"/></svg>' +
                       '<span class="hlas-spin"></span>';
      play.onclick = (ev) => {
        ev.stopPropagation();
        if (window.HubHlas) HubHlas.speak(UKAZKA, play, io.toast, opts);
      };
      return play;
    }

    async function elevenVyber(body, s) {
      try {
        const r = await io.api('hlas-eleven', Object.assign({action: 'vyber'}, body));
        if (r.ok === false) throw new Error(r.error || 'Nepovedlo se uložit.');
        s.eleven = r;
        s.cteni = !!r.active;
      } catch (err) { io.toast(err.message); }
      drawCteni(s);
      if (window.HubHlas) HubHlas.refresh();
    }

    function drawCteni(s) {
      cteniWrap.textContent = '';
      const ev = s.eleven || {};
      const tiles = el('div', 'onb-tiles');
      cteniWrap.appendChild(tiles);
      const el11 = tile('i-speak', 'ElevenLabs',
                        ev.connected ? (ev.voice_name || 'vyber hlas') : 'napojit vlastním klíčem',
                        !!ev.connected);
      el11.classList.add('hlas-voice');
      el11.querySelector('.hlas-ico').outerHTML = ELEVEN_SVG;
      el11.onclick = () => { if (!ev.connected) { elevenForm = !elevenForm; drawCteni(s); } };
      if (ev.connected && ev.voice_id) el11.appendChild(playBtn({voice_id: ev.voice_id, model_id: ev.model_id}));
      tiles.appendChild(el11);

      const umi = el('div', 'set-note hlas-umi');
      umi.textContent = ev.connected
        ? 'Zapnuté je diktování, předčítání odpovědí i hovor (vlnka vedle mikrofonu).'
        : 'Bez ElevenLabs diktování, hovor ani předčítání nefungují. Napoj ho vlastním API klíčem ' +
          '(platí se kredity tvého účtu ElevenLabs).';
      cteniWrap.appendChild(umi);

      if (!ev.connected && elevenForm) cteniWrap.appendChild(elevenPripojit(s));
      if (ev.connected) {
        const cist = prep('Číst nové odpovědi nahlas', 'Vypnuté: přečtou se, jen když klepneš na reproduktor u zprávy nebo zprávu nadiktuješ. ' +
          'Tón si řekni přímo Claudovi („mluv pomaleji“). Platí na tomhle zařízení.',
          window.HubHlas && HubHlas.auto.get(), (on) => { if (window.HubHlas) HubHlas.auto.set(on); });
        cist.querySelector('input').disabled = !s.cteni;
        cteniWrap.append(skupina('', [cist]), skupina('Hlas a model', [elevenPanel(s)]));
        // Jak si Claude hlas na přání přeladil (hlas.js, značka [[hlas: …]]).
        const lad = window.HubHlas && HubHlas.ladeni ? HubHlas.ladeni.get() : {};
        const jm = {speed: 'rychlost', stability: 'stabilita', style: 'výraz'};
        const kusy = Object.keys(jm).filter((k) => typeof lad[k] === 'number').map((k) => jm[k] + ' ' + lad[k]);
        if (kusy.length) {
          const r = el('div', 'set-note');
          r.append(el('span', null, 'Hlas je přeladěný: ' + kusy.join(' · ') + ' '));
          const b = el('button', 'btn ghost', 'Vrátit výchozí');
          b.type = 'button';
          b.onclick = () => { HubHlas.ladeni.reset(); r.remove(); };
          r.appendChild(b);
          cteniWrap.appendChild(r);
        }
      }
    }

    // Formulář na API klíč (jako u Jevu): klíč se ověří, uloží jen k tobě
    // a do prohlížeče se už nevrací.
    function elevenPripojit(s) {
      const form = el('div', 'eleven-form');
      const steps = el('div', 'set-note');
      steps.textContent = 'V ElevenLabs otevři Developers → API Keys → Create Key ' +
        '(stačí práva Text to Speech, Speech to Text a Voices: Read) a klíč vlož sem.';
      const open = el('button', 'btn ghost', 'Otevřít API klíče');
      open.onclick = () => io.open('https://elevenlabs.io/app/developers/api-keys');
      const row = el('label', 'mcp-field');
      row.appendChild(el('span', null, 'API klíč'));
      const key = el('input');
      key.type = 'password';
      key.placeholder = 'sk_…';
      key.autocomplete = 'off';
      key.spellcheck = false;
      row.appendChild(key);
      row.appendChild(el('small', null, 'Uloží se jen k tobě do ~/.claude/elevenlabs.json. ' +
        'Nahrávky z mikrofonu a text odpovědí se pak posílají na ElevenLabs a čerpají kredity účtu.'));
      const status = el('div', 'set-note');
      const btns = el('div', 'onb-btns');
      const go = el('button', 'btn primary', 'Ověřit a napojit');
      async function napoj(body) {
        go.disabled = true;
        status.className = 'set-note';
        status.textContent = 'Ověřuju klíč a načítám hlasy…';
        try {
          const r = await io.api('hlas-eleven', Object.assign({action: 'save'}, body));
          if (r.ok === false) throw new Error(r.error || 'Napojení se nepovedlo.');
          s.eleven = r;
          s.cteni = !!r.active;
          s.ready = true;
          elevenForm = false;
          elevenSeznam = r;
          io.toast('ElevenLabs napojený — mikrofon a hovor s Claudem jsou zapnuté.');
          drawCteni(s);
          if (window.HubHlas) HubHlas.refresh();
        } catch (err) {
          status.className = 'set-warn';
          status.textContent = err.message;
          go.disabled = false;
        }
      }
      go.onclick = () => napoj({api_key: key.value});
      key.onkeydown = (e) => { if (e.key === 'Enter') go.click(); };
      btns.append(go, open);
      form.append(steps, row, btns, status);
      setTimeout(() => key.focus(), 0);
      return form;
    }

    // Napojeno: výběr hlasu a modelu. Hlasy a modely se tahají z účtu.
    let elevenSeznam = null;
    function elevenPanel(s) {
      const ev = s.eleven || {};
      const panel = el('div', 'eleven-panel');
      const hlava = el('div', 'eleven-row');
      hlava.appendChild(el('span', 'eleven-lbl', 'Model'));
      const model = el('select', 'set-input eleven-model');
      hlava.appendChild(model);
      const seznam = el('div', 'eleven-voices');
      seznam.appendChild(el('div', 'set-note', 'Načítám hlasy z účtu…'));
      const pata = el('div', 'eleven-foot');
      pata.appendChild(el('span', 'set-note', 'Klíč ' + (ev.key_hint || '') +
        ' · další hlasy přidáš v knihovně ElevenLabs (Add to My Voices).'));
      const lib = el('button', 'btn ghost', 'Knihovna hlasů');
      lib.onclick = () => io.open('https://elevenlabs.io/app/voice-library?language=cs');
      const reload = el('button', 'btn ghost', 'Načíst znovu');
      reload.onclick = () => { elevenSeznam = null; nactiSeznam(true); };
      const off = el('button', 'btn ghost', 'Odpojit');
      off.onclick = async () => {
        if (!(await HubDialog.confirm('Odpojit ElevenLabs? Klíč se z tohohle počítače smaže ' +
            'a mikrofon, hovor i předčítání zmizí.', {title: 'Odpojit ElevenLabs', ok: 'Odpojit'}))) return;
        try {
          const r = await io.api('hlas-eleven', {action: 'remove'});
          s.eleven = r;
          s.cteni = false;
          s.ready = false;
          elevenSeznam = null;
        } catch (err) { io.toast(err.message); }
        drawCteni(s);
        if (window.HubHlas) HubHlas.refresh();
      };
      pata.append(lib, reload, off);
      panel.append(hlava, seznam, pata);

      function kresli(n) {
        model.textContent = '';
        for (const m of n.models || []) {
          // Flash začne mluvit nejdřív (~0,4 s), Multilingual v2 až za ~1,5 s.
          const o = el('option', null, m.name + (/flash/.test(m.id) ? ' · okamžitý start' : '') +
                                       (m.half ? ' · poloviční cena' : ''));
          o.value = m.id;
          o.selected = m.id === ev.model_id;
          model.appendChild(o);
        }
        model.onchange = () => elevenVyber({model_id: model.value}, s);
        seznam.textContent = '';
        // Nejdřív vybraný, vlastní a české; cizí hlasy až na požádání.
        const blizke = (v) => v.id === ev.voice_id || v.own || v.cs;
        const hlasy = (n.voices || []).slice().sort((a, b) => (b.id === ev.voice_id) - (a.id === ev.voice_id));
        const dalsi = hlasy.filter((v) => !blizke(v));
        const vse = dalsi.length === hlasy.length || seznam.dataset.vse === '1';
        for (const v of vse ? hlasy : hlasy.filter(blizke)) {
          const r = el('div', 'eleven-voice' + (v.id === ev.voice_id ? ' on' : '') + (v.ok ? '' : ' off'));
          r.setAttribute('role', 'button');
          r.tabIndex = 0;
          const txt = el('span', 'eleven-vt');
          const nm = el('strong', null, v.name);
          txt.appendChild(nm);
          if (v.cs) txt.appendChild(el('span', 'eleven-tag', 'česky'));
          if (v.own) txt.appendChild(el('span', 'eleven-tag', 'tvůj'));
          const bits = [v.desc, v.gender === 'male' ? 'muž' : v.gender === 'female' ? 'žena' : '',
                        v.accent].filter(Boolean);
          if (!v.ok) bits.unshift('ještě se dotrénovává');
          if (bits.length) txt.appendChild(el('small', null, bits.join(' · ')));
          r.appendChild(txt);
          seznam.appendChild(r);
          if (!v.ok) { r.title = 'ElevenLabs tenhle hlas ještě dotrénovává — zatím nejde použít.'; continue; }
          r.appendChild(playBtn({voice_id: v.id, model_id: model.value || ev.model_id}));
          const vyber = () => { if (v.id !== ev.voice_id) elevenVyber({voice_id: v.id, active: true}, s); };
          r.onclick = vyber;
          r.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); vyber(); } };
        }
        if (!vse && dalsi.length) {
          const b = el('button', 'btn ghost', 'Ukázat dalších ' + dalsi.length + ' hlasů');
          b.type = 'button';
          b.onclick = () => { seznam.dataset.vse = '1'; kresli(n); };
          seznam.appendChild(b);
        }
        if (!(n.voices || []).length) seznam.appendChild(el('div', 'set-note', 'Na účtu nejsou žádné hlasy.'));
      }
      async function nactiSeznam(fresh) {
        if (elevenSeznam && elevenSeznam.voices) return kresli(elevenSeznam);
        try {
          const n = await io.api('hlas-eleven' + (fresh ? '?fresh=1' : ''));
          if (n.ok === false) throw new Error(n.error);
          elevenSeznam = n;
          kresli(n);
        } catch (err) {
          seznam.textContent = '';
          seznam.appendChild(el('div', 'set-warn', err.message));
        }
      }
      nactiSeznam(false);
      return panel;
    }

    async function nacti() {
      let s;
      try { s = await io.api('hlas'); } catch (_) { s = {ready: false, eleven: {}}; }
      drawCteni(s);
      if (window.HubHlas) HubHlas.refresh();
    }
    box.appendChild(cteniWrap);
    nacti();
    return box;
  }

  function aktualizace() {
    if (state.config && state.config.gateway_user) return aktualizaceServer();
    const box = section('Verze a aktualizace');
    const infoRow = radek('Aladin ' + state.version.version, 'Otevřené chaty se po aktualizaci vrátí.', el('span'));
    const info = infoRow.querySelector('.set-row-name');
    infoRow.lastChild.className = 'ns-tl';
    box.appendChild(infoRow);

    box.appendChild(prep('Aktualizovat automaticky při spuštění', null,
      !(state.config && state.config.auto_update === false), (on) => ulozTise({auto_update: on})));

    const status = el('div', 'set-status');
    box.appendChild(status);

    const btns = infoRow.lastChild;
    const check = el('button', 'btn ghost', 'Zkontrolovat');
    const doIt = el('button', 'btn primary', 'Aktualizovat');
    doIt.hidden = true;

    check.onclick = async () => {
      check.disabled = true;
      status.className = 'set-status busy';
      status.textContent = 'Kontroluju…';
      try {
        const v = await io.api('update-check');
        if (!v.latest) {
          status.className = 'set-status warn';
          status.textContent = v.why || 'Nepodařilo se zjistit.';
        } else if (v.update_available) {
          status.className = 'set-status warn';
          status.textContent = `Je k dispozici nová verze ${v.latest} (máš ${v.version}).`;
          doIt.hidden = false;
        } else {
          status.className = 'set-status ok';
          status.textContent = `Máš nejnovější verzi (${v.version}).`;
        }
      } catch (err) {
        status.className = 'set-status warn';
        status.textContent = 'Kontrola selhala: ' + err.message;
      } finally {
        check.disabled = false;
      }
    };

    // Aktualizace běží na serveru na pozadí a stav se odečítá — dřív to byl
    // jeden dlouhý požadavek a stránka na něm zůstala viset s „Stahuju…".
    async function watchUpdate() {
      for (;;) {
        await new Promise(r => setTimeout(r, 1200));
        let st;
        try {
          st = await io.api('update-status');
        } catch (err) {
          status.className = 'set-status warn';
          status.textContent = 'Ztratil jsem spojení se serverem: ' + err.message;
          return;
        }
        if (st.running) {
          status.textContent = 'Aktualizuju… ' + (st.step || '');
          continue;
        }
        const r = st.result || {};
        if (!r.ok) {
          status.className = 'set-status warn';
          status.textContent = r.detail || 'Aktualizace se nepovedla.';
        } else if (r.changed) {
          status.className = 'set-status ok';
          doIt.hidden = true;
          info.textContent = 'Aladin ' + r.now;
          /* Nová verze se projeví až po startu, tak si hub sáhne na restart
             sám. Otevřené taby se před tím uloží a nové okno je zase otevře —
             u Clauda se pokračuje v téže konverzaci (`--resume`). */
          status.textContent = `✓ Nainstalována verze ${r.now}. Restartuju…`;
          try {
            const res = await io.api('restart');
            status.textContent = res && res.tabs
              ? `✓ Verze ${r.now}. Restartuju a vracím ${res.tabs} ` +
                (res.tabs === 1 ? 'rozhovor…' : res.tabs < 5 ? 'rozhovory…' : 'rozhovorů…')
              : `✓ Verze ${r.now}. Restartuju…`;
          } catch (err) {
            status.className = 'set-status warn';
            status.textContent = `✓ Nainstalována verze ${r.now}, ale restart se ` +
              'nepovedl: ' + err.message + ' Zavři a znovu otevři aplikaci.';
          }
        } else {
          status.className = 'set-status ok';
          status.textContent = '✓ ' + (r.detail || 'Nic nového.');
          doIt.hidden = true;
        }
        doIt.disabled = false;
        check.disabled = false;
        await io.refreshState();
        state = io.state;
        return;
      }
    }

    doIt.onclick = async () => {
      doIt.disabled = true;
      check.disabled = true;
      status.className = 'set-status busy';
      status.textContent = 'Aktualizuju…';
      try {
        await io.api('update');
      } catch (err) {
        status.className = 'set-status warn';
        status.textContent = 'Nepodařilo se spustit: ' + err.message;
        doIt.disabled = false;
        check.disabled = false;
        return;
      }
      watchUpdate();
    };

    // Když se stránka načte během běžící aktualizace, navážeme na ni. Jinak
    // se hned zeptáme na novou verzi — kdo sem přišel přes „Nová verze",
    // má ji vidět a jen kliknout. Tlačítko Aktualizovat na úvodu ji rovnou
    // i spustí (startUpdate).
    const start = !!io.startUpdate;
    io.startUpdate = false;
    io.api('update-status').then(async (st) => {
      if (st.running) {
        status.className = 'set-status busy';
        status.textContent = 'Aktualizuju…';
        doIt.disabled = true;
        check.disabled = true;
        watchUpdate();
        return;
      }
      await check.onclick();
      if (start && !doIt.hidden) doIt.onclick();
    }).catch(() => {});

    btns.append(check, doIt);
    return box;
  }

  function logy() {
    const box = section('Logy',
      'Co se v aplikaci dělo — starty, otevřené taby, běhy na pozadí a chyby. ' +
      'Leží to v ~/.claude/hub.log a nikam se to samo neposílá.');
    const view = el('pre', 'log-view', 'Načítám…');
    box.appendChild(view);

    const btns = el('div', 'onb-btns');
    const refresh = el('button', 'btn ghost', 'Načíst znovu');
    const copy = el('button', 'btn ghost', 'Zkopírovat hlášení');
    const save = el('button', 'btn ghost', 'Uložit hlášení do souboru');
    const clear = el('button', 'btn ghost', 'Vymazat log');

    const load = async () => {
      view.textContent = 'Načítám…';
      try {
        const r = await io.api('log?lines=400');
        const lines = r.lines || [];
        view.textContent = '';
        if (!lines.length) { view.textContent = '(log je prázdný)'; return; }
        for (const line of lines) {
          const row = el('span', 'log-line');
          if (/\bERROR\b/.test(line)) row.classList.add('err');
          else if (/\bWARN\b/.test(line)) row.classList.add('warn');
          row.textContent = line;
          view.appendChild(row);
        }
        view.scrollTop = view.scrollHeight;   // konec je to zajímavé
      } catch (err) {
        view.textContent = 'Nepovedlo se: ' + err.message;
      }
    };

    refresh.onclick = load;
    copy.onclick = async () => {
      try {
        const r = await io.api('report');
        // Přes io.copy: na serveru by /api/clipboard psal do schránky serveru.
        await io.copy(r.text);
        io.toast('Hlášení je ve schránce — stačí vložit.');
      } catch (err) { io.toast('Nepovedlo se: ' + err.message); }
    };
    save.onclick = async () => {
      try {
        const r = await io.api('report');
        // Uloží se stejnou cestou jako přiložené obrázky, takže se pak dá
        // rovnou přetáhnout nebo poslat.
        const data = btoa(unescape(encodeURIComponent(r.text)));
        const out = await io.api('upload', {name: 'hlaseni-hub.txt', data});
        io.toast('Uloženo: ' + out.path);
      } catch (err) { io.toast('Nepovedlo se: ' + err.message); }
    };
    clear.onclick = async () => {
      if (!(await HubDialog.confirm('Vymazat log?', {title: 'Vymazat log', ok: 'Vymazat'}))) return;
      try { await io.api('log-clear', {}); await load(); }
      catch (err) { io.toast(err.message); }
    };

    for (const b of [refresh, copy, save, clear]) btns.appendChild(b);
    box.appendChild(btns);
    load();
    return box;
  }

  async function save(updates) {
    try {
      await io.api('config', updates);
      // Hub si obnoví svůj stav (kvůli liště tlačítek pod nastavením)…
      await io.refreshState();
      // …ale `io.state` je zmrazená kopie: nastavení se otevírá přes
      // `{...hubIO(), state: STATE}` a spread getter `state` vyhodnotí na
      // hodnotu. Čerstvá data si tedy musíme vzít sami, jinak se panel
      // překreslí ze starých — a přepnutí, které mění, co je vidět, vypadá
      // jako by nefungovalo.
      state = await io.api('state');
      render();
      io.toast('Uloženo ✓');
    } catch (err) {
      // Česky a s tím, co dál — holé „Failed to fetch“ člověku nic neřekne.
      io.toast('Nepovedlo se uložit: ' + (err && err.message && !/fetch|network/i.test(err.message)
        ? err.message : 'hub neodpovídá, zkus to za chvíli.'));
    }
  }

  /* Esc zavře Nastavení — jen když nad nimi není jiný dialog (ten má fokus mimo okno). */
  function naEsc(ev) {
    if (ev.key !== 'Escape' || ev.defaultPrevented || !root) return;
    const f = document.activeElement;
    if (f && f !== document.body && !root.contains(f)) return;
    close();
  }

  function close() {
    document.removeEventListener('keydown', naEsc);
    if (root) root.remove();
    root = null;
    mobCtenar = false;
    io.reload();
  }

  /* Seznam služeb k připojení (Google, GitHub, Clockify…) i mimo Nastavení —
     průvodce ho ukazuje v kroku Propojení (onboarding.js). Nastavení i průvodce
     naráz otevřené nebývají, takže sdílené io/state nevadí. */
  function sluzbyPanel(opts) {
    if (!root) { io = opts; state = opts.state; }
    return sluzby(null, (svc) => svc.id !== 'whatsapp');
  }

  global.HubSettings = {open, close, sluzbyPanel};

})(window);
