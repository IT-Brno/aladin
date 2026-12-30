/* Statistiky používání — z toho, co si Claude Code sám ukládá na disk.
 *
 * Všechny grafy tu měří jedno a totéž: velikost. Žádná série se nerozlišuje
 * barvou, takže tu není co plést a nepotřebují legendu — nadpis říká, co je
 * na svislé ose, a hodnotu ukáže popisek po najetí. Barva je jantarová
 * aplikace ve dvou krocích (`--chart`), jeden pro světlý a jeden pro tmavý
 * podklad: stejný odstín na obojím by na jednom z nich neměl dost kontrastu.
 */
'use strict';

(function (global) {

  let io = null;
  let root = null;
  let data = null;

  const DNY = ['po', 'út', 'st', 'čt', 'pá', 'so', 'ne'];

  /* Jednoduchý režim (výchozí) × Pro pokročilé (hub.js → window.HUB_ADVANCED).
     V jednoduchém se ukazuje jen to, čemu rozumí každý — zprávy, rozhovory,
     dny s prací. Tokeny, cache, GitHub a cesty na disku jsou pro pokročilé. */
  const pokrocile = () => !!global.HUB_ADVANCED;

  // Tvar slova podle počtu: 1 rozhovor, 2–4 rozhovory, 5+ rozhovorů.
  function tvar(n, jedna, dve, pet) {
    return n === 1 ? jedna : n >= 2 && n <= 4 ? dve : pet;
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  /* Velká čísla se nekreslí jako graf — jedno číslo je samo o sobě sdělení. */
  function tile(value, label, note) {
    const box = el('div', 'st-tile');
    box.appendChild(el('div', 'st-value', value));
    box.appendChild(el('div', 'st-label', label));
    if (note) box.appendChild(el('div', 'st-note', note));
    return box;
  }

  function cislo(n) {
    if (n >= 1e9) return (n / 1e9).toFixed(1).replace('.', ',') + ' mld';
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace('.', ',') + ' M';
    if (n >= 1e3) return Math.round(n / 1e3) + ' tis.';
    return String(n);
  }

  /* „Pěkná" stupnice: nejbližší vyšší krok 1/2/5 × 10^n, ať jsou čáry na
     kulatých číslech (0, 50, 100, 150…) a ne na 37,4. */
  function stupnice(max, cilKroku) {
    const hrub = max / Math.max(1, cilKroku);
    const mag = Math.pow(10, Math.floor(Math.log10(hrub)));
    const f = hrub / mag;
    const krok = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * mag;
    const top = Math.ceil(max / krok) * krok;
    const ticks = [];
    for (let v = 0; v <= top + krok / 2; v += krok) ticks.push(v);
    return {top, ticks};
  }

  /* Sloupcový graf: osa Y s kulatými hodnotami a vodorovnou mřížkou, popisky
     dní po osě X a vlastní bublina po najetí (hodnota + den). */
  function bars(items, opts) {
    opts = opts || {};
    const max = Math.max(1, ...items.map(i => i.value));
    const {top, ticks} = stupnice(max, 4);
    const wrap = el('div', 'st-chart');
    const yaxis = el('div', 'st-yaxis');
    for (const v of ticks) {
      const t = el('span', 'st-ytick', cislo(v));
      t.style.bottom = (v / top * 100) + '%';
      yaxis.appendChild(t);
    }
    const plot = el('div', 'st-plot');
    for (const v of ticks) {
      const g = el('div', 'st-grid' + (v === 0 ? ' zero' : ''));
      g.style.bottom = (v / top * 100) + '%';
      plot.appendChild(g);
    }
    // Popisky osy X: kde je zadaný `tick`, ten; u dnů jinak každý n-tý.
    const krok = Math.ceil(items.length / 8);
    const maDatum = (i) => /^\d{4}-\d{2}-\d{2}$/.test(i.full || '');
    const tip = el('div', 'st-tip');
    tip.hidden = true;
    items.forEach((item, idx) => {
      const col = el('div', 'st-col');
      const bar = el('div', 'st-bar');
      bar.style.height = Math.max(item.value ? 2 : 0, item.value / top * 100) + '%';
      if (opts.dim && opts.dim(item)) bar.classList.add('dim');
      col.appendChild(bar);
      let tick = item.tick;
      if (maDatum(item) && items.length > 14) {
        tick = (idx % krok === 0 && items.length - 1 - idx >= krok / 2) || idx === items.length - 1
          ? item.full.slice(8) + '. ' + Number(item.full.slice(5, 7)) + '.' : '';
      }
      if (tick) col.appendChild(el('span', 'st-tick', tick));
      const text = `${item.full || item.label}: ${cislo(item.value)}${opts.unit || ''}`;
      col.onmouseenter = () => {
        tip.textContent = text;
        tip.hidden = false;
        const pw = plot.clientWidth, cx = col.offsetLeft + col.offsetWidth / 2;
        tip.style.left = Math.min(pw - tip.offsetWidth / 2, Math.max(tip.offsetWidth / 2, cx)) + 'px';
        tip.style.bottom = (bar.offsetHeight + 18) + 'px';
      };
      col.onmouseleave = () => { tip.hidden = true; };
      plot.appendChild(col);
    });
    plot.appendChild(tip);
    wrap.append(yaxis, plot);
    return wrap;
  }

  function section(title, note) {
    const box = el('div', 'st-sec');
    box.appendChild(el('div', 'set-title', title));
    if (note) box.appendChild(el('div', 'set-note', note));
    return box;
  }

  /* Hlavní dělení Server × Počítač, stejné jako v Nastavení (settings.js, KDE). */
  function misto(co) {
    const box = el('div', 'st-misto');
    box.innerHTML = '<svg class="ico"><use href="#' + (co === 'pc' ? 'i-laptop' : 'i-hub') + '"/></svg><h2></h2>';
    box.querySelector('h2').textContent = co === 'pc' ? 'Počítač' : 'Server';
    return box;
  }
  const naServeru = () => !!(io && io.state && io.state.config && io.state.config.gateway_user);

  /* Druhé místo, než na kterém okno běží: jen souhrn za 7 dní (gateway/spotreba.py). */
  function souhrn(co, text, d) {
    const box = el('div', 'st-souhrn');
    box.append(misto(co), el('div', 'set-note', text));
    const t = el('div', 'st-tiles');
    t.appendChild(tile(cislo(d.tokenu || 0), 'napsaných tokenů', 'za 7 dní'));
    if (pokrocile()) t.appendChild(tile(dolary(d.tyden), 'odhad ceny', 'za 7 dní, na předplatném se neplatí'));
    box.appendChild(t);
    return box;
  }

  async function open(opts) {
    io = opts;
    root = el('div', 'onb okno-velke');
    root.innerHTML = `
      <div class="onb-box st-box">
        <div class="onb-head">
          <span class="onb-mark"></span>
          <div>
            <div class="onb-title">Statistiky</div>
            <div class="onb-sub"></div>
          </div>
        </div>
        <div class="onb-body"></div>
        <div class="onb-foot">
          <button class="btn ghost st-refresh">Přepočítat</button>
          <span class="st-export-obal">
            <button class="btn ghost st-export" aria-haspopup="true">Exportovat</button>
            <span class="st-export-menu" hidden></span>
          </span>
          <span class="spacer"></span>
          <button class="btn primary st-close">Zavřít</button>
        </div>
      </div>`;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '34');
    svg.setAttribute('height', '34');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', '#i-hub');
    svg.appendChild(use);
    root.querySelector('.onb-mark').appendChild(svg);
    root.querySelector('.st-close').onclick = close;
    document.addEventListener('keydown', naEsc);
    root.querySelector('.st-refresh').onclick = () => load(true);
    root.querySelector('.st-export').onclick = (ev) => { ev.stopPropagation(); exportMenu(); };
    // Zavřít jen klikem, který na pozadí i začal: výběr textu tažením ven
    // z okna končí puštěním tlačítka na pozadí a prohlížeč to hlásí jako klik.
    let downOutside = false;
    root.addEventListener('pointerdown', (ev) => { downOutside = ev.target === root; });
    root.addEventListener('click', (ev) => { if (ev.target === root && downOutside) close(); });
    document.body.appendChild(root);
    load(false);
  }

  async function load(refresh) {
    const body = root.querySelector('.onb-body');
    body.textContent = '';
    const status = el('div', 'set-status busy', 'Počítám…');
    body.appendChild(status);
    for (;;) {
      let res;
      try {
        res = await io.api('stats' + (refresh ? '?refresh=1' : ''));
      } catch (err) {
        console.warn('stats:', err);
        status.className = 'set-status warn';
        status.textContent = pokrocile() ? 'Nepovedlo se: ' + err.message
          : 'Statistiky se teď nepodařilo spočítat, zkus to za chvíli znovu.';
        return;
      }
      refresh = false;
      if (res.running) {
        status.textContent = res.step || 'Počítám…';
        await new Promise(r => setTimeout(r, 1000));
        continue;
      }
      data = res;
      render();
      return;
    }
  }

  function render() {
    const body = root.querySelector('.onb-body');
    body.textContent = '';

    // Nejdřív Server, pak Počítač — jako v Nastavení. Co o druhém místě není známo, se neukáže.
    if (!naServeru() && data.na_serveru) {
      body.appendChild(souhrn('server', 'Chaty, které běžely na ' + (data.na_serveru.host || 'serveru') + '.', data.na_serveru));
    }
    body.appendChild(misto(naServeru() ? 'server' : 'pc'));
    const planSec = section('Limit předplatného', 'Totéž, co ukáže příkaz /usage v chatu.');
    const planBox = el('div', 'pl-telo');
    planSec.appendChild(planBox);
    body.appendChild(planSec);
    plan(io, planBox, false);
    const t = data.tokens || {};
    const pro = pokrocile();
    root.querySelector('.onb-sub').textContent = pro
      ? 'Z historie chatů, zvlášť za server a za počítač'
      : 'Jak často s Claudem pracuješ';

    // ── velká čísla ──────────────────────────────────────────────────────
    const tiles = el('div', 'st-tiles');
    if (pro) {
      tiles.appendChild(tile(cislo(t.out || 0), 'napsaných tokenů',
        `z toho ${cislo(t.think || 0)} přemýšlení`));
      tiles.appendChild(tile(cislo(data.prompts || 0), 'odeslaných zpráv',
        `${cislo(t.answers || 0)} odpovědí`));
      tiles.appendChild(tile(String(data.sessions || 0), 'sezení',
        `${data.active_days || 0} dnů s prací`));
      tiles.appendChild(tile(cislo(t.cache_r || 0), 'přečteno z cache',
        `zapsáno ${cislo(t.cache_w || 0)}`));
      if (data.cost) tiles.appendChild(tile(dolary(data.cost), 'odhad ceny', 'podle ceníku API, na předplatném se neplatí'));
    } else {
      const zprav = data.prompts || 0;
      const odpovedi = t.answers || 0;
      const rozhovoru = data.sessions || 0;
      const dni = data.active_days || 0;
      tiles.appendChild(tile(cislo(zprav),
        tvar(zprav, 'odeslaná zpráva', 'odeslané zprávy', 'odeslaných zpráv'),
        odpovedi ? `${cislo(odpovedi)} ${tvar(odpovedi, 'odpověď', 'odpovědi', 'odpovědí')} od Clauda` : ''));
      tiles.appendChild(tile(String(rozhovoru),
        tvar(rozhovoru, 'rozhovor', 'rozhovory', 'rozhovorů')));
      tiles.appendChild(tile(String(dni), tvar(dni, 'den s prací', 'dny s prací', 'dní s prací')));
    }
    body.appendChild(tiles);
    // Tipy pro tebe — tři nejdůležitější a rozbor používání (tipy.js).
    if (global.HubTipy) body.appendChild(global.HubTipy.sekce({kompaktni: true, zeStatistik: true}));

    // ── denní doba ───────────────────────────────────────────────────────
    const hours = (data.hours || []).map((v, h) => ({
      value: v, label: h + ':00', full: `${h}:00–${h}:59`,
      tick: h % 6 === 0 ? String(h) : '',
    }));
    const peak = hours.reduce((a, b) => (b.value > a.value ? b : a), hours[0] || {});
    const s1 = section('Kdy píšeš', peak && peak.value
      ? `Nejvíc mezi ${peak.full} — ${peak.value} ${tvar(peak.value, 'zpráva', 'zprávy', 'zpráv')}.` : '');
    s1.appendChild(bars(hours, {unit: ' zpráv'}));
    body.appendChild(s1);

    // ── dny v týdnu ──────────────────────────────────────────────────────
    const wd = (data.weekdays || []).map((v, i) => ({
      value: v, label: DNY[i], full: DNY[i], tick: DNY[i],
    }));
    const s2 = section('Dny v týdnu');
    s2.appendChild(bars(wd, {unit: ' zpráv', dim: (i) => i.label === 'so' || i.label === 'ne'}));
    body.appendChild(s2);

    // ── poslední dny ─────────────────────────────────────────────────────
    const days = (data.days || []).slice(-60);
    if (days.length) {
      const items = days.map((d, i) => ({
        value: d.prompts, label: d.day, full: d.day,
        tick: i === 0 || i === days.length - 1 ? d.day.slice(5) : '',
      }));
      const s3 = section('Posledních ' + days.length + ' dnů',
        'Počet odeslaných zpráv za den.');
      s3.appendChild(bars(items, {unit: ' zpráv'}));
      body.appendChild(s3);

      // Dnes a včera vedle sebe, pod nimi tokeny po dnech.
      const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
      const dnes = new Date(), vcera = new Date(Date.now() - 864e5);
      const najdi = (k) => days.find((d) => d.day === k) || {prompts: 0, out: 0};
      const a = najdi(iso(dnes)), b = najdi(iso(vcera));
      const sd = section('Denní přehled', 'Dnes a včera, pak napsané tokeny za každý den.');
      const tiles = el('div', 'st-tiles');
      tiles.appendChild(tile(String(a.prompts), 'zpráv dnes', cislo(a.out) + ' tokenů'));
      tiles.appendChild(tile(String(b.prompts), 'zpráv včera', cislo(b.out) + ' tokenů'));
      sd.appendChild(tiles);
      sd.appendChild(bars(days.map((d) => ({value: d.out || 0, label: d.day, full: d.day})),
        {unit: ' tokenů'}));
      body.appendChild(sd);
    }

    // ── projekty ─────────────────────────────────────────────────────────
    // Pokročilí vidí tokeny, ostatní počet zpráv — to je, co člověk napsal.
    const kolik = (p) => (pro ? p.out : p.prompts) || 0;
    const projects = (data.projects || []).slice();
    if (!pro) projects.sort((a, b) => kolik(b) - kolik(a));
    if (projects.length) {
      const s4 = section(pro ? 'Kde to padá' : 'Na čem pracuješ',
        pro ? 'Napsané tokeny podle projektu.' : 'Počet zpráv podle projektu.');
      const list = el('div', 'st-rows');
      const max = Math.max(1, ...projects.map(kolik));
      for (const p of projects) {
        const row = el('div', 'st-row');
        row.appendChild(el('span', 'st-row-name', p.name));
        const track = el('span', 'st-track');
        const fill = el('span', 'st-fill');
        fill.style.width = Math.max(1, kolik(p) / max * 100) + '%';
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el('span', 'st-row-val', cislo(kolik(p))));
        row.title = pro
          ? `${p.path || p.name}\n${cislo(p.out)} tokenů · ${p.prompts} zpráv · ${dolary(p.cost)}`
          : `${p.name}\n${p.prompts || 0} ${tvar(p.prompts || 0, 'zpráva', 'zprávy', 'zpráv')}`;
        list.appendChild(row);
      }
      s4.appendChild(list);
      body.appendChild(s4);
    }

    // Zbytek (GitHub, odkud se počítá) je jen pro pokročilé.
    if (!pro) { konec(body); return; }

    // ── GitHub ───────────────────────────────────────────────────────────
    const gh = data.github || {};
    const s5 = section('GitHub', gh.ok ? '@' + gh.login : '');
    if (!gh.ok) {
      const warn = el('div', 'set-status warn', gh.detail || 'Nedostupné.');
      s5.appendChild(warn);
    } else {
      const g = el('div', 'st-tiles');
      g.appendChild(tile(String(gh.commits_year), 'commitů za rok',
        `ve ${gh.repos_touched} repozitářích`));
      g.appendChild(tile(String(gh.contributions), 'příspěvků celkem',
        `${gh.private_repos} privátních repozitářů`));
      s5.appendChild(g);
      const ghDays = (gh.days || []).slice(-60).map((d, i, arr) => ({
        value: d.count, label: d.day, full: d.day,
        tick: i === 0 || i === arr.length - 1 ? d.day.slice(5) : '',
      }));
      if (ghDays.length) s5.appendChild(bars(ghDays, {unit: ' příspěvků'}));
    }
    body.appendChild(s5);

    konec(body);
  }

  /* Tail of the window, shared by the simple and the advanced mode: the team
     section (or, for a server admin, the Moje / Ostatní tabs) and the footer. */
  function konec(body) {
    const tymBox = el('div', 'st-tym');
    body.appendChild(tymBox);
    const pcBox = el('div');
    body.appendChild(pcBox);
    if (naServeru() && !io.state.guest) zPocitace(pcBox);
    // Server admin: everyone on one page under the own stats (prehledSpravce).
    kresliTym(tymBox);

    const foot = el('div', 'set-note',
      'Počítáno z ~/.claude — tokeny z přepisů sezení, zprávy z historie. ' +
      (data.rescanned ? `Nově přečteno ${data.rescanned} souborů.` : 'Z mezipaměti.'));
    body.appendChild(foot);
  }

  /* V prostoru: co z tvé spotřeby běželo na počítači. Bez počítače se nic neukáže. */
  async function zPocitace(box) {
    const ja = String(io.state.config.gateway_user.email || '').toLowerCase();
    let d = null;
    try {
      d = await gwSpotreba();
      for (let i = 0; d.pocita && i < 120 && root; i++) {
        await new Promise((r) => setTimeout(r, 2000));
        d = await gwSpotreba();
      }
    } catch (_) { return; }                      // bez brány zbytek statistik platí
    const r = ((d && d.lide) || []).find((x) => String(x.email || '').toLowerCase() === ja);
    const pc = r && r.pocitac;
    if (!root || !pc) return;
    const zar = (pc.zarizeni || []).map((z) => z.name || z.nazev || z.jmeno).filter(Boolean);
    const tokenu = (pc.tokenu || 0) + (pc.jinde_tokenu || 0);
    if (!tokenu && !zar.length) return;
    box.appendChild(souhrn('pc', 'Chaty, které běžely v tvém počítači' + (zar.length ? ' (' + zar.join(', ') + ')' : '') + '.',
      {tokenu, tyden: (pc.tyden || 0) + (pc.jinde_tyden || 0)}));
  }

  /* ── tým: spotřeba po lidech a týdenní limity ────────────────────────────
     Jen na serveru (brána). Administrátor a správce vidí všechny (server
     i počítače na stejném předplatném); administrátor každému nastaví týdenní limit — v USD, procentech
     předplatného, tokenech nebo kombinaci — a jestli má po překročení stopku.
     Ostatní vidí jen sebe, a jen když nějaký limit mají. */
  async function gwSpotreba(payload) {
    const r = await fetch('/gw/spotreba', payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'Server teď neodpovídá, zkus to za chvíli.');
    return d;
  }


  /* ── limit předplatného: totéž co /usage v Claude Code ───────────────────
     Procenta skutečného limitu (5 hodin a týden) od Anthropic, ne odhad z
     přepisů. Každý vidí svůj; na serveru je to limit jeho vlastního
     předplatného (v prostoru jede jen on), správce navíc vidí všechny v Týmu. */
  function zbyva(iso) {
    const t = Date.parse(iso || '');
    if (!t) return '';
    const min = Math.max(0, Math.round((t - Date.now()) / 60000));
    if (min < 60) return 'obnoví se za ' + min + ' min';
    const h = Math.floor(min / 60);
    if (h < 24) return 'obnoví se za ' + h + ' h ' + (min % 60) + ' min';
    const d = new Date(t);
    return 'obnoví se ' + DNY[(d.getDay() + 6) % 7] + ' ' + d.getDate() + '. ' + (d.getMonth() + 1) + '. v ' +
      d.getHours() + ':' + String(d.getMinutes()).padStart(2, '0');
  }

  function planRadek(nazev, okno, tenky) {
    const row = el('div', 'pl-row' + (tenky ? ' tenky' : ''));
    const stav = okno.pct >= 95 ? 'nad' : okno.pct >= 80 ? 'blizko' : '';
    if (stav) row.classList.add(stav);
    const hlava = el('div', 'pl-hlava');
    hlava.appendChild(el('span', 'pl-nazev', nazev));
    hlava.appendChild(el('span', 'pl-pct', Math.round(okno.pct) + ' %'));
    row.appendChild(hlava);
    const track = el('span', 'st-track');
    const fill = el('span', 'st-fill');
    fill.style.width = Math.max(1, Math.min(100, okno.pct)) + '%';
    track.appendChild(fill);
    row.appendChild(track);
    const kdy = zbyva(okno.resets);
    if (kdy) row.appendChild(el('div', 'pl-kdy', kdy));
    return row;
  }

  function kresliPlanData(box, d) {
    box.textContent = '';
    if (!d || !d.ok) {
      box.appendChild(el('div', 'set-note', (d && d.chyba) || 'Limit se teď nepodařilo zjistit.'));
      return;
    }
    if (d.session) box.appendChild(planRadek('Aktuální sezení (5 hodin)', d.session));
    if (d.week) box.appendChild(planRadek('Týden — všechny modely', d.week));
    if (d.week_sonnet) box.appendChild(planRadek('Týden — Sonnet', d.week_sonnet, true));
    if (d.week_opus) box.appendChild(planRadek('Týden — Opus', d.week_opus, true));
    if (d.extra && d.extra.limit) {
      const k = Math.pow(10, d.extra.dec || 2);
      const cena = (v) => (Number(v || 0) / k).toLocaleString('cs-CZ', {maximumFractionDigits: 2}) + ' ' + (d.extra.mena || '');
      box.appendChild(planRadek('Navíc (měsíc) — ' + cena(d.extra.used) + ' z ' + cena(d.extra.limit),
        {pct: Number(d.extra.pct || 0), resets: null}, true));
    }
  }

  async function plan(opts, box, refresh) {
    box.textContent = '';
    box.appendChild(el('div', 'set-note', 'Zjišťuju limit…'));
    let d;
    try {
      d = await opts.api('plan-usage' + (refresh ? '?refresh=1' : ''));
    } catch (_) { d = {ok: false, chyba: 'Limit se teď nepodařilo zjistit.'}; }
    kresliPlanData(box, d);
    // Na předplatném serveru je limit společný.
    const st = opts.state || {};
    if (d.ok && !st.guest && st.config && st.config.gateway_user && global.HubPredplatne) {
      global.HubPredplatne.spolecnyText()
        .then((t) => { if (t && box.isConnected) box.appendChild(el('div', 'set-note', t)); }, () => {});
    }
    return d;
  }

  /* Úvodní obrazovka: panel, který vidí každý. Bez přihlášení Clauda se nekreslí nic. */
  async function planNaUvodu(opts, box) {
    const d = await opts.api('plan-usage').catch(() => null);
    if (!d || (!d.ok && d.druh === 'bez-prihlaseni')) { box.hidden = true; return; }
    box.textContent = '';
    box.appendChild(el('div', 'set-title', 'Limit předplatného'));
    const telo = el('div', 'pl-telo');
    box.appendChild(telo);
    kresliPlanData(telo, d);
    box.hidden = false;
  }

  const STAV_TEXT = {nad: 'nad limitem', blizko: 'blízko limitu'};
  const tokeny = (n) => {
    n = Number(n) || 0;
    if (n >= 1e6) return (Math.round(n / 1e5) / 10).toLocaleString('cs-CZ') + ' mil.';
    return Math.round(n).toLocaleString('cs-CZ');
  };
  const kdyText = (ts) => {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    return DNY[(d.getDay() + 6) % 7] + ' ' + d.getDate() + '. ' + (d.getMonth() + 1) + '. ' +
      d.getHours() + ':' + String(d.getMinutes()).padStart(2, '0');
  };
  // Odkud jsou procenta u člověka (gateway/spotreba.py, `procenta.zdroj`).
  function pctZdroj(p) {
    if (!p) return '';
    if (p.zdroj === 'tym') return 'Klíč API procenta předplatného nemá — počítá se podíl na spotřebě celého týmu.';
    if (p.zdroj === 'sdileny') {
      return 'Přihlášení sdílí ' + p.lidi + ' účty (je na ' + Math.round(p.ucet_pct) +
        ' % týdne) — každému připadá díl podle jeho podílu na ceně.';
    }
    if (p.pct == null) return 'Anthropic teď procenta neřekl — limit v procentech se do té doby nehlídá.';
    return 'Skutečná procenta týdenního limitu předplatného od Anthropic (včetně počítače na stejném předplatném).';
  }
  // Limit člověka jako text (řádek Týmu, export): „150 $ · 50 % · 2 mil. tokenů · stopka“.
  function limitText(r) {
    const l = r.limity || {usd: r.limit || 0};
    const casti = [];
    if (l.usd) casti.push(Number.isInteger(Number(l.usd)) ? Number(l.usd).toLocaleString('cs-CZ') + ' $' : dolary(l.usd));
    if (l.pct) casti.push(l.pct + ' %');
    if (l.tokeny) casti.push(tokeny(l.tokeny) + ' tok.');
    if (casti.length && l.stopka) casti.push('stopka');
    return casti.join(' · ');
  }
  // Z čeho je týdenní spotřeba: server, počítač na stejném předplatném, jinde.
  /* Only people on an API key pay per use — for the rest (subscription) a
     dollar estimate means nothing, so cards and rows show tokens instead. */
  const jeApi = (r) => r.rezim === 'api';
  function rozpad(r) {
    const pc = r.pocitac || {};
    if (!jeApi(r)) {
      const t = (n) => cislo(n || 0) + ' tokenů';
      const radky = ['Na serveru ' + t((r.server || {}).tokenu != null ? r.server.tokenu : r.tokenu)];
      const stroje = (pc.zarizeni || []).filter((z) => z.stejne).map((z) => z.nazev);
      if (pc.tokenu || stroje.length) radky.push('na počítači ' + t(pc.tokenu) + (stroje.length ? ' (' + stroje.join(', ') + ')' : ''));
      if (pc.jinde_tokenu) radky.push('na počítači s jiným předplatným ' + t(pc.jinde_tokenu) + ' — do limitu se nepočítá');
      return radky.join(' · ');
    }
    const radky = ['Na serveru ' + dolary((r.server || {}).tyden != null ? r.server.tyden : r.tyden)];
    const stroje = (pc.zarizeni || []).filter((z) => z.stejne).map((z) => z.nazev);
    if (pc.tyden || stroje.length) radky.push('na počítači ' + dolary(pc.tyden) + (stroje.length ? ' (' + stroje.join(', ') + ')' : ''));
    if (pc.jinde_tyden) {
      radky.push('na počítači s jiným předplatným ' + dolary(pc.jinde_tyden) + ' — do limitu se nepočítá');
    }
    return radky.join(' · ');
  }

  async function kresliTym(box, skupina) {
    // Na počítači brána není — dotaz by jen skončil chybou 404 v konzoli.
    const st = io && io.state;
    if (!(st && st.config && st.config.gateway_user)) return;
    /* Sekce Tým dřív při chybě nebo dlouhém počítání potichu zmizela. Teď je
       hned vidět, že se počítá, a když to nevyjde, řekne proč a nabídne
       „Zkusit znovu“ (po restartu brány se spotřeba počítá znovu, pár minut). */
    const hlaska = (text, znovu) => {
      if (!root) return;
      box.textContent = '';
      const s = section('Tým — spotřeba za 7 dní');
      s.appendChild(el('div', 'set-note', text));
      if (znovu) {
        const b = el('button', 'btn ghost', 'Zkusit znovu');
        b.onclick = () => kresliTym(box, skupina);
        s.appendChild(b);
      }
      box.appendChild(s);
    };
    hlaska('Počítám spotřebu všech lidí na serveru… Po restartu brány to může trvat i pár minut.');
    let d;
    try {
      d = await gwSpotreba();
      // Brána krátce počítá na pozadí — chvíli počkat, než čísla přijdou.
      for (let i = 0; d.pocita && i < 120 && root; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        d = await gwSpotreba();
      }
    } catch (err) {
      hlaska('Spotřebu týmu se teď nepodařilo načíst: ' + ((err && err.message) || 'server neodpovídá') + '.', true);
      return;
    }
    if (root && d && d.pocita) { hlaska('Spotřeba se ještě počítá — zkus to za chvíli.', true); return; }
    if (root && (!d || !d.lide)) { hlaska('Server vrátil neúplná data, zkus to znovu.', true); return; }
    if (!root) return;
    tymData = d;
    box.textContent = '';
    const admin = !!d.admin;
    const vsichni = admin || !!d.vsichni;       // správce: všechno jen ke čtení
    const lide = vsichni ? d.lide : d.lide.filter((r) => limitText(r));
    if (!lide.length) { box.textContent = ''; return; }
    const s = section(admin ? 'Tým — spotřeba za 7 dní' : 'Tvůj týdenní limit',
      admin ? 'Odhad podle ceníku API (server i počítače na stejném předplatném); na předplatném se neplatí. ' +
              'Limit upozorní, se stopkou zastaví nové zprávy Claudovi. ' +
              (d.stari != null && d.stari > 90 ? 'Stav před ' + Math.round(d.stari / 60) + ' min.' : '')
            : 'Administrátor ti nastavil týdenní limit, ať společný limit nevyčerpá jeden člověk.');
    const max = Math.max(0.01, ...lide.map((r) => Math.max(r.tyden, r.limit || 0)));
    const list = el('div', 'st-tym-rows');
    const prekresli = () => kresliTym(box, skupina);
    /* Správce: účty (interní / externí z registrace, přihlášení) a přístupy do
       prostorů — v kartě člověka po kliknutí na jméno se dají rovnou upravit. */
    let ucty = {}, ucData = null, pr = null;
    if (admin) {
      try {
        const [ru, rp] = await Promise.all([fetch('/gw/ucty', {credentials: 'same-origin'}),
                                            fetch('/gw/pristup', {credentials: 'same-origin'})]);
        ucData = ru.ok ? await ru.json() : null;
        pr = rp.ok ? await rp.json() : null;
        for (const x of (ucData && ucData.lide) || []) ucty[x.email.toLowerCase()] = x;
      } catch (_) { /* karta člověka pak ukáže jen spotřebu a limity */ }
      if (!root) return;
    }
    const ucet = (r) => ucty[(r.email || '').toLowerCase()] || null;
    if (vsichni) { prehledSpravce(box, d, lide, ucet, ucData, pr, prekresli); return; }
    const skupiny = admin
      ? [['Interní', lide.filter((r) => !(ucet(r) || {}).verejny)],
         ['Externí — z veřejné registrace', lide.filter((r) => (ucet(r) || {}).verejny)]]
      : [['', lide]];
    for (const [nazevSkupiny, clenove] of skupiny) {
    if (nazevSkupiny && clenove.length) {
      list.appendChild(el('div', 'st-tym-skupina', nazevSkupiny + ' · ' + clenove.length));
    }
    for (const r of clenove) {
      const u = ucet(r);
      const row = el('div', 'st-tym-row' + (r.stav ? ' ' + r.stav : '') + (r.stopka ? ' stopka' : '') +
                            (u && u.disabled ? ' blokovany' : ''));
      const name = el(admin ? 'button' : 'span', 'st-row-name' + (admin ? ' st-osoba-jmeno' : ''), r.name || r.email);
      name.title = r.email + (admin ? ' — klikni pro kartu: účet, přístupy, blokování' : '');
      if (admin) name.type = 'button';
      row.appendChild(name);
      const track = el('span', 'st-track');
      const fill = el('span', 'st-fill');
      fill.style.width = Math.max(1, r.tyden / max * 100) + '%';
      track.appendChild(fill);
      // Díl z počítače jako světlejší konec téhož pruhu.
      const pcDil = (r.pocitac || {}).tyden || 0;
      if (pcDil > 0 && r.tyden > 0) {
        const pc = el('span', 'st-fill-pc');
        pc.style.width = Math.max(0.5, pcDil / max * 100) + '%';
        pc.style.left = Math.max(0, (r.tyden - pcDil) / max * 100) + '%';
        track.appendChild(pc);
      }
      if (r.limit) {
        const znacka = el('span', 'st-limit-znacka');
        znacka.style.left = Math.min(100, r.limit / max * 100) + '%';
        track.appendChild(znacka);
      }
      row.appendChild(track);
      const val = el('span', 'st-row-val', dolary(r.tyden));
      row.appendChild(val);
      row.title = rozpad(r) + '\nDnes ' + dolary(r.dnes) + ' · ' + cislo(r.tokenu) + ' tokenů výstupu · ' +
        Math.round(r.podil * 100) + ' % týmu';
      const p = r.procenta || {};
      const pct = el('span', 'st-tym-pct', p.pct != null ? Math.round(p.pct) + ' %' + (p.zdroj === 'tym' ? '*' : '') : '');
      pct.title = p.pct != null ? 'Týden: ' + pctZdroj(p) : '';
      row.appendChild(pct);
      let stavText = STAV_TEXT[r.stav] || '';
      if (r.stopka) stavText = 'stopka';
      else if (r.vyjimka) stavText = 'výjimka';
      const stav = el('span', 'st-tym-stav', stavText);
      if (r.stopka) stav.title = 'Nové zprávy Claudovi neodejdou' + (r.stopka.do ? ' — uvolní se ' + kdyText(r.stopka.do) : '') + '.';
      else if (r.vyjimka) stav.title = 'Povoleno do konce týdne (' + kdyText(r.vyjimka.do) + ')';
      row.appendChild(stav);
      // Kolikrát už přes strop přešel (jen když nějaký má).
      const kolikrat = el('span', 'st-tym-preslo', limitText(r) ? 'přes limit ' + (r.preslo || 0) + '×' : '');
      if (r.preslo_kdy) kolikrat.title = 'Naposledy ' + r.preslo_kdy;
      row.appendChild(kolikrat);
      list.appendChild(row);
      if (admin) {
        const btn = el('button', 'st-tym-limit' + (limitText(r) ? '' : ' prazdny'), limitText(r) || 'nastavit limit');
        btn.type = 'button';
        btn.title = 'Týdenní limit: USD, procenta předplatného, tokeny a stopka';
        row.appendChild(btn);
        // Stopka: řádek pod člověkem — do kdy platí a jedním klikem pustit dál.
        if (r.stopka) {
          const sub = el('div', 'st-tym-sub', 'Stopka — nové zprávy Claudovi neodejdou' +
            (r.stopka.do ? ', sama se uvolní ' + kdyText(r.stopka.do) : '') + '.');
          const pust = el('button', 'st-tym-povolit', 'Povolit do konce týdne');
          pust.type = 'button';
          pust.title = 'Stopka se do neděle nezapne; limit dál ukazuje, kolik čerpá.';
          pust.onclick = async () => {
            pust.disabled = true;
            try { await gwSpotreba({id: r.id, akce: 'povolit'}); prekresli(); } catch (err) { pust.disabled = false; pust.title = err.message; }
          };
          sub.appendChild(pust);
          list.appendChild(sub);
        }
        const pop = limitPanel(r, prekresli);
        pop.hidden = true;
        list.appendChild(pop);
        btn.onclick = () => {
          const otevreny = !pop.hidden;
          for (const o of list.querySelectorAll('.st-tym-pop')) o.hidden = true;
          pop.hidden = otevreny;
          if (!pop.hidden) { const f = pop.querySelector('input'); if (f) f.focus(); }
        };
        const karta = osobaPanel(r, u, pr, ucData, lide, prekresli);
        karta.hidden = true;
        if (otevrenaOsoba === r.id) karta.hidden = false;
        list.appendChild(karta);
        name.onclick = () => {
          const otevreny = !karta.hidden;
          for (const o of list.querySelectorAll('.st-tym-pop')) o.hidden = true;
          karta.hidden = otevreny;
          otevrenaOsoba = karta.hidden ? null : r.id;
        };
      } else {
        row.appendChild(el('span', 'st-tym-limit-txt', 'limit ' + limitText(r)));
        if (r.stopka) list.appendChild(el('div', 'set-note st-tym-stopka-txt', r.stopka.text));
      }
    }
    }
    s.appendChild(list);
    box.appendChild(s);

    // Správce: kolik je účtů a nových (detail každého je v jeho kartě).
    if (admin && ucData && ucData.lide) {
      const novych = ucData.lide.filter((x) => x.created > ucData.ted - 7 * 86400).length;
      s.appendChild(el('div', 'set-note', `${ucData.lide.length} účtů, z toho ${ucData.lide.filter((x) => x.verejny).length} ` +
        `externích z registrace, nových za 7 dní: ${novych}. Kliknutím na jméno otevřeš kartu člověka.`));
    }

    // Správce: kdo je jak blízko skutečnému limitu předplatného.
    const sPlan = lide.filter((r) => r.plan && r.plan.ok);
    if (admin && sPlan.length) {
      const p = section('Tým — limit předplatného', 'Skutečná procenta limitu od Anthropic u těch, kdo mají v prostoru předplatné ' +
        '(připojené z appky, nebo přihlášené přímo v prostoru). Zahrnují i počítač na stejném předplatném.');
      const rows = el('div', 'st-tym-rows');
      for (const r of sPlan) {
        const row = el('div', 'st-tym-row');
        row.appendChild(el('span', 'st-row-name', r.name || r.email));
        for (const [nazev, okno] of [['5 h', r.plan.session], ['týden', r.plan.week]]) {
          if (!okno) continue;
          const track = el('span', 'st-track');
          const fill = el('span', 'st-fill');
          fill.style.width = Math.max(1, Math.min(100, okno.pct)) + '%';
          if (okno.pct >= 95) fill.style.background = 'var(--red)';
          else if (okno.pct >= 80) fill.style.background = 'var(--accent)';
          track.appendChild(fill);
          row.appendChild(track);
          const v = el('span', 'st-row-val', nazev + ' ' + Math.round(okno.pct) + ' %');
          v.title = zbyva(okno.resets) + (r.plan.stare ? ' (poslední známý stav)' : '');
          row.appendChild(v);
        }
        rows.appendChild(row);
      }
      p.appendChild(rows);
      box.appendChild(p);
    }
  }

  /* ── Ostatní: karta pro každého člověka (jen správce) ─────────────────
     Všechno, co brána o člověku ví: spotřeba po dnech, limit předplatného
     (5 h a týden), z čeho se počítá, sezení, projekty, modely, zařízení,
     účet a přihlášení. Pod tím limit a přístupy k úpravě rovnou v kartě. */
  const REZIM = {predplatne: 'vlastní předplatné', ucet: 'přihlášení v prostoru', api: 'klíč API', zadne: 'Claude nepřipojený'};
  const model = (m) => {
    const c = String(m || '').replace(/^claude-/, '').replace(/-\d{8}$/, '').split('-');
    if (!c[0]) return '?';
    return c[0][0].toUpperCase() + c[0].slice(1) + (c.length > 1 ? ' ' + c.slice(1).join('.') : '');
  };
  const kdyCas = (t) => t ? new Date(t * 1000).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric',
    hour: '2-digit', minute: '2-digit'}) : 'nikdy';
  function poslednich7(r) {
    const mapa = {};
    const api = jeApi(r);
    for (const x of r.dny || []) mapa[x.den] = api ? (x.cost || 0) : (x.out || 0);
    const out = [];
    for (let i = 6; i >= 0; i--) {
      const d = new Date(Date.now() - i * 864e5);
      const k = d.toISOString().slice(0, 10);
      out.push({value: mapa[k] || 0, label: k, full: k, tick: DNY[(d.getDay() + 6) % 7]});
    }
    return out;
  }

  /* ── Správce: celý tým na jedné stránce ─────────────────────────────────
     Pod vlastními statistikami jeden seznam všech lidí (bez záložek): interní
     fialově, externí z veřejné registrace šedě. Klik na člověka rozbalí jeho
     kartu se vším (kartaCloveka). Pod seznamem celkový přehled týmu — kolik,
     kdy, na čem a jakými modely, jako dřív v Týmu. */
  const rozbaleno = new Set();
  function prehledSpravce(box, d, lide, ucet, ucData, pr, prekresli) {
    box.textContent = '';
    const externi = (r) => !!r.externi;
    const hodnota = (r) => r.tokenu || 0;
    const serazeni = lide.slice().sort((a, b) => hodnota(b) - hodnota(a) ||
      String(a.name || a.email).localeCompare(String(b.name || b.email), 'cs'));
    const int = serazeni.filter((r) => !externi(r));
    const ext = serazeni.filter(externi);
    const soucet = (list, f) => list.reduce((a, r) => a + (f(r) || 0), 0);

    const s = section('Tým — kdo jak moc za 7 dní',
      'Klikni na člověka a rozbalí se jeho detail. Pruh jsou napsané tokeny; cena v dolarech jen u lidí na klíči API ' +
      '(na předplatném se neplatí). ' + (d.stari != null && d.stari > 90 ? 'Stav před ' + Math.round(d.stari / 60) + ' min.' : ''));
    const legenda = el('div', 'st-legenda');
    legenda.append(el('span', 'st-leg interni', 'Interní · ' + int.length),
                   el('span', 'st-leg externi', 'Externí · ' + ext.length));
    s.appendChild(legenda);

    let hledat = null;
    if (serazeni.length > 8) {
      hledat = el('input', 'set-input st-lide-hledat');
      hledat.type = 'search';
      hledat.placeholder = 'Hledat člověka…';
      s.appendChild(hledat);
    }
    const max = Math.max(1, ...serazeni.map(hodnota));
    const list = el('div', 'st-tym-rows st-tym-vsichni');
    const radky = [];
    for (const r of serazeni) {
      const u = ucet(r);
      const druh = externi(r) ? 'externi' : 'interni';
      const wrap = el('div', 'st-osoba-wrap ' + druh);
      const row = el('button', 'st-tym-row st-tym-klik ' + druh + (r.stopka ? ' stopka' : '') +
                               (r.stav ? ' ' + r.stav : '') + (u && u.disabled ? ' blokovany' : ''));
      row.type = 'button';
      row.setAttribute('aria-expanded', 'false');
      row.appendChild(el('span', 'st-rozbal', '›'));
      const jm = el('span', 'st-row-name', r.name || (u && u.name) || r.email);
      row.appendChild(jm);
      const track = el('span', 'st-track');
      const fill = el('span', 'st-fill');
      fill.style.width = (hodnota(r) ? Math.max(1, hodnota(r) / max * 100) : 0) + '%';
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el('span', 'st-row-val', cislo(hodnota(r)) + ' tok.' + (jeApi(r) ? ' · ' + dolary(r.tyden || 0) : '')));
      let stavText = STAV_TEXT[r.stav] || '';
      if (r.stopka) stavText = 'stopka';
      else if (u && u.disabled) stavText = 'zablokovaný';
      else if (!hodnota(r)) stavText = 'bez práce';
      row.appendChild(el('span', 'st-tym-stav', stavText));
      row.title = r.email + '\n' + rozpad(r) + '\nDnes ' + cislo(r.tokenu_dnes || 0) + ' tokenů';
      wrap.appendChild(row);
      let karta = null;
      const prepni = (otevrit) => {
        if (otevrit && !karta) {
          karta = kartaCloveka(r, u, pr, ucData, lide, prekresli, !d.admin);
          karta.classList.add('st-osoba-detail');
          wrap.appendChild(karta);
        }
        if (karta) karta.hidden = !otevrit;
        row.classList.toggle('otevreny', otevrit);
        row.setAttribute('aria-expanded', String(otevrit));
        if (otevrit) rozbaleno.add(r.id); else rozbaleno.delete(r.id);
      };
      row.onclick = () => prepni(!(karta && !karta.hidden));
      if (rozbaleno.has(r.id)) prepni(true);
      radky.push([wrap, ((r.name || '') + ' ' + r.email + ' ' + ((u && u.name) || '')).toLowerCase()]);
      list.appendChild(wrap);
    }
    if (!serazeni.length) list.appendChild(el('div', 'set-note', 'Na serveru zatím nikdo není.'));
    s.appendChild(list);
    if (hledat) {
      hledat.oninput = () => {
        const q = hledat.value.trim().toLowerCase();
        for (const [w, t] of radky) w.hidden = !!q && !t.includes(q);
      };
    }
    box.appendChild(s);

    // ── celkový přehled ──────────────────────────────────────────────────
    const c = section('Celkový přehled týmu', 'Všichni dohromady za posledních 7 dní.');
    const tiles = el('div', 'st-tiles st-souhrn');
    const aktivni = serazeni.filter((r) => hodnota(r) > 0).length;
    tiles.appendChild(tile(String(serazeni.length), tvar(serazeni.length, 'člověk', 'lidé', 'lidí'),
      aktivni + ' ' + tvar(aktivni, 'pracoval', 'pracovali', 'pracovalo') + ' za 7 dní'));
    tiles.appendChild(tile(cislo(soucet(serazeni, hodnota)), 'tokenů za 7 dní',
      'dnes ' + cislo(soucet(serazeni, (r) => r.tokenu_dnes))));
    const sezeni = soucet(serazeni, (r) => (r.aktivita || {}).sezeni);
    const zprav = soucet(serazeni, (r) => (r.aktivita || {}).prompty);
    tiles.appendChild(tile(cislo(zprav), tvar(zprav, 'zpráva', 'zprávy', 'zpráv'),
      sezeni + ' ' + tvar(sezeni, 'sezení', 'sezení', 'sezení')));
    const api = serazeni.filter(jeApi);
    if (api.length) {
      tiles.appendChild(tile(dolary(soucet(api, (r) => r.tyden)), 'přes API za 7 dní',
        api.length + ' ' + tvar(api.length, 'člověk', 'lidé', 'lidí') + ' na klíči · dnes ' + dolary(soucet(api, (r) => r.dnes))));
    }
    const nad = serazeni.filter((r) => r.stav === 'nad' || r.stopka).length;
    if (d.admin) {
      tiles.appendChild(tile(String(nad), 'nad limitem', serazeni.filter((r) => r.stav === 'blizko').length + ' blízko'));
    }
    if (ucData && ucData.lide) {
      const novych = ucData.lide.filter((x) => x.created > ucData.ted - 7 * 86400).length;
      tiles.appendChild(tile(String(novych), 'nových účtů', 'za 7 dní · celkem ' + ucData.lide.length +
        ' (externích ' + ucData.lide.filter((x) => x.verejny).length + ')'));
    }
    c.appendChild(tiles);

    // Interní × externí: podíl na tokenech.
    const ti = soucet(int, hodnota), te = soucet(ext, hodnota);
    if (ti + te > 0) {
      const podil = el('div', 'st-podil');
      const pi = el('span', 'st-podil-int');
      pi.style.width = (ti / (ti + te) * 100) + '%';
      const pe = el('span', 'st-podil-ext');
      pe.style.width = (te / (ti + te) * 100) + '%';
      podil.append(pi, pe);
      c.appendChild(el('div', 'st-clovek-nadpis', 'Interní × externí'));
      c.appendChild(podil);
      c.appendChild(el('div', 'set-note', 'Interní ' + cislo(ti) + ' tokenů (' + Math.round(ti / (ti + te) * 100) + ' %) · externí ' +
        cislo(te) + ' tokenů (' + Math.round(te / (ti + te) * 100) + ' %)'));
    }

    // Po dnech: tokeny všech.
    const dny = [];
    for (let i = 6; i >= 0; i--) {
      const dd = new Date(Date.now() - i * 864e5);
      dny.push({k: dd.toISOString().slice(0, 10), tick: DNY[(dd.getDay() + 6) % 7]});
    }
    const poDnech = dny.map(({k, tick}) => ({label: k, full: k, tick,
      value: soucet(serazeni, (r) => ((r.dny || []).find((x) => x.den === k) || {}).out)}));
    c.appendChild(el('div', 'st-clovek-nadpis', 'Tokeny po dnech'));
    c.appendChild(bars(poDnech, {unit: ' tokenů'}));

    // Kdy tým píše (hodiny) a dny v týdnu.
    const hod = new Array(24).fill(0);
    const dt = new Array(7).fill(0);
    for (const r of serazeni) {
      const a = r.aktivita || {};
      (a.hodiny || []).forEach((v, h) => { hod[h] += v || 0; });
      (a.dny_tydne || []).forEach((v, i) => { dt[i] += v || 0; });
    }
    if (hod.some(Boolean)) {
      const vrchol = hod.reduce((m, v, h) => (v > hod[m] ? h : m), 0);
      c.appendChild(el('div', 'st-clovek-nadpis', 'Kdy tým píše — nejvíc ' + vrchol + ':00–' + vrchol + ':59'));
      c.appendChild(bars(hod.map((v, h) => ({value: v, label: h + ':00', full: h + ':00–' + h + ':59',
        tick: h % 6 === 0 ? String(h) : ''})), {unit: ' zpráv'}));
      c.appendChild(el('div', 'st-clovek-nadpis', 'Dny v týdnu'));
      c.appendChild(bars(dt.map((v, i) => ({value: v, label: DNY[i], full: DNY[i], tick: DNY[i]})),
        {unit: ' zpráv', dim: (i) => i.label === 'so' || i.label === 'ne'}));
    }

    // Na čem a čím: projekty a modely celého týmu.
    const projekty = {}, modely = {};
    for (const r of serazeni) {
      const a = r.aktivita || {};
      for (const x of a.projekty || []) projekty[x.nazev] = (projekty[x.nazev] || 0) + (x.sezeni || 0);
      for (const x of a.modely || []) modely[model(x.nazev)] = (modely[model(x.nazev)] || 0) + (x.odpovedi || 0);
    }
    const radkyGraf = (nadpis, mapa, jednotky) => {
      const pol = Object.entries(mapa).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 10);
      if (!pol.length) return;
      c.appendChild(el('div', 'st-clovek-nadpis', nadpis));
      const rows = el('div', 'st-rows');
      const m = Math.max(1, ...pol.map(([, v]) => v));
      for (const [n, v] of pol) {
        const row = el('div', 'st-row');
        row.appendChild(el('span', 'st-row-name', n));
        const track = el('span', 'st-track');
        const fill = el('span', 'st-fill');
        fill.style.width = Math.max(1, v / m * 100) + '%';
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el('span', 'st-row-val', cislo(v) + ' ' + jednotky(v)));
        rows.appendChild(row);
      }
      c.appendChild(rows);
    };
    radkyGraf('Na čem tým pracuje', projekty, (v) => tvar(v, 'sezení', 'sezení', 'sezení'));
    radkyGraf('Modely', modely, (v) => tvar(v, 'odpověď', 'odpovědi', 'odpovědí'));
    box.appendChild(c);

    // Kdo je jak blízko skutečnému limitu předplatného.
    const sPlan = serazeni.filter((r) => r.plan && r.plan.ok);
    if (sPlan.length) {
      const p = section('Tým — limit předplatného', 'Skutečná procenta limitu od Anthropic u těch, kdo mají v prostoru předplatné ' +
        '(připojené z appky, nebo přihlášené přímo v prostoru). Zahrnují i počítač na stejném předplatném.');
      const rows = el('div', 'st-tym-rows');
      for (const r of sPlan) {
        const row = el('div', 'st-tym-row ' + (externi(r) ? 'externi' : 'interni'));
        row.appendChild(el('span', 'st-row-name', r.name || r.email));
        for (const [nazev, okno] of [['5 h', r.plan.session], ['týden', r.plan.week]]) {
          if (!okno) continue;
          const track = el('span', 'st-track');
          const fill = el('span', 'st-fill');
          fill.style.width = Math.max(1, Math.min(100, okno.pct)) + '%';
          if (okno.pct >= 95) fill.style.background = 'var(--red)';
          track.appendChild(fill);
          row.appendChild(track);
          const v = el('span', 'st-row-val', nazev + ' ' + Math.round(okno.pct) + ' %');
          v.title = zbyva(okno.resets) + (r.plan.stare ? ' (poslední známý stav)' : '');
          row.appendChild(v);
        }
        rows.appendChild(row);
      }
      p.appendChild(rows);
      box.appendChild(p);
    }
  }

  function kartaCloveka(r, u, pr, ucData, lide, prekresli, jenCteni) {
    const k = el('div', 'st-clovek' + (r.stopka || r.stav === 'nad' ? ' nad' : r.stav === 'blizko' ? ' blizko' : '') +
                        (u && u.disabled ? ' blokovany' : ''));
    // Hlavička: kdo, štítky.
    const hlava = el('div', 'st-clovek-hlava');
    const jm = r.name || (u && u.name) || r.email;
    const ini = jm.split(/[\s.@]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
    hlava.appendChild(el('span', 'acc-avatar st-clovek-avatar', ini || '?'));
    const id = el('div', 'st-clovek-id');
    id.appendChild(el('strong', null, jm));
    if (jm !== r.email) id.appendChild(el('small', null, r.email));
    hlava.appendChild(id);
    const stitky = el('div', 'st-clovek-stitky');
    const stitek = (t, c, title) => { const x = el('span', 'st-stitek' + (c ? ' ' + c : ''), t); if (title) x.title = title; stitky.appendChild(x); };
    if (u) stitek(u.verejny ? 'externí' : u.role === 'admin' ? 'administrátor' : u.statistiky ? 'správce' : 'interní');
    else if (r.externi) stitek('externí');
    if (u && u.disabled) stitek('zablokovaný', 'cervena');
    if (r.stopka) stitek('stopka', 'cervena', 'Nové zprávy Claudovi neodejdou' + (r.stopka.do ? ' — uvolní se ' + kdyText(r.stopka.do) : '') + '.');
    else if (r.stav === 'nad') stitek('nad limitem', 'cervena');
    else if (r.stav === 'blizko') stitek('blízko limitu', 'zluta');
    if (r.vyjimka) stitek('výjimka', '', 'Povoleno do ' + kdyText(r.vyjimka.do));
    hlava.appendChild(stitky);
    k.appendChild(hlava);

    // Čísla.
    const cisla = el('div', 'st-clovek-cisla');
    const cislo_ = (v, popis, title) => {
      const b = el('div', 'st-clovek-cislo');
      b.append(el('b', null, v), el('span', null, popis));
      if (title) b.title = title;
      cisla.appendChild(b);
    };
    if (jeApi(r)) {
      cislo_(dolary(r.tyden || 0), '7 dní', rozpad(r));
      cislo_(dolary(r.dnes || 0), 'dnes');
      cislo_(cislo(r.tokenu || 0), 'tokenů', 'Napsané tokeny (výstup Clauda) za 7 dní');
      cislo_(Math.round((r.podil || 0) * 100) + ' %', 'podíl týmu');
    } else {
      const ak = r.aktivita || {};
      cislo_(cislo(r.tokenu || 0), 'tokenů za 7 dní', rozpad(r));
      cislo_(cislo(r.tokenu_dnes || 0), 'tokenů dnes');
      cislo_(String(ak.sezeni || 0), tvar(ak.sezeni || 0, 'sezení', 'sezení', 'sezení'));
      cislo_(cislo(ak.odpovedi || 0), 'odpovědí');
    }
    k.appendChild(cisla);

    // Limit předplatného.
    const p = r.plan;
    const predpl = el('div', 'st-clovek-blok');
    predpl.appendChild(el('div', 'st-clovek-nadpis', 'Předplatné · ' +
      (r.zdroj === 'server' && r.rezim === 'predplatne' ? 'serveru' : REZIM[r.rezim] || r.rezim || '—')));
    if (p && p.ok) {
      if (p.session) predpl.appendChild(planRadek('5 hodin', p.session, true));
      if (p.week) predpl.appendChild(planRadek('Týden', p.week, true));
      if (p.week_opus) predpl.appendChild(planRadek('Týden — Opus', p.week_opus, true));
      if (p.stare) predpl.appendChild(el('div', 'set-note', 'Poslední známý stav.'));
    } else {
      const pc = r.procenta || {};
      predpl.appendChild(el('div', 'set-note', (pc.pct != null ? 'Týden ' + Math.round(pc.pct) + ' %. ' : '') + pctZdroj(pc)));
    }
    if (!jenCteni) k.appendChild(predpl);       // předplatné a limity jen administrátor

    // Spotřeba po dnech.
    const graf = el('div', 'st-clovek-blok');
    graf.appendChild(el('div', 'st-clovek-nadpis', 'Posledních 7 dní'));
    graf.appendChild(bars(poslednich7(r), {unit: jeApi(r) ? ' $' : ' tokenů'}));
    graf.appendChild(el('div', 'set-note', rozpad(r)));
    k.appendChild(graf);

    // Co dělal.
    const a = r.aktivita || {};
    const info = el('div', 'st-clovek-blok st-clovek-info');
    const radek = (popis, obsah) => {
      const row = el('div', 'st-osoba-radek');
      row.appendChild(el('span', 'st-osoba-popis', popis));
      const v = el('span', 'st-osoba-hodnota');
      for (const o of [].concat(obsah)) if (o) v.appendChild(typeof o === 'string' ? document.createTextNode(o) : o);
      row.appendChild(v);
      info.appendChild(row);
    };
    if (r.aktivita) {
      radek('Na serveru', !a.sezeni ? 'za 7 dní bez práce s Claudem'
        : `${a.sezeni} sezení · ${cislo(a.odpovedi || 0)} odpovědí Clauda` +
          (a.posledni ? ' · naposledy ' + kdyCas(Date.parse(a.posledni) / 1000) : ''));
      if ((a.projekty || []).length) {
        radek('Projekty', a.projekty.map((x) => {
          const c = el('span', 'st-osoba-chip', x.nazev + ' · ' + (jeApi(r) ? dolary(x.cena)
            : x.sezeni + ' ' + tvar(x.sezeni, 'sezení', 'sezení', 'sezení')));
          c.title = x.sezeni + ' ' + tvar(x.sezeni, 'sezení', 'sezení', 'sezení');
          return c;
        }));
      }
      if ((a.modely || []).length) {
        radek('Modely', a.modely.map((x) => el('span', 'st-osoba-chip ztlumeny', model(x.nazev) + ' · ' + cislo(x.odpovedi))));
      }
    }
    const zar = ((r.pocitac || {}).zarizeni || []);
    if (zar.length) {
      radek('Počítače', zar.map((z) => {
        const c = el('span', 'st-osoba-chip' + (z.stejne ? '' : ' ztlumeny'), z.nazev + ' · ' + kdyCas(z.cas));
        c.title = z.stejne ? 'Na stejném předplatném — počítá se do limitu' : 'Jiné předplatné — do limitu se nepočítá';
        return c;
      }));
    }
    if (!jenCteni) radek('Limit', (limitText(r) || 'bez limitu') + (r.preslo ? ' · přes limit ' + r.preslo + '×' + (r.preslo_kdy ? ' (naposledy ' + r.preslo_kdy + ')' : '') : ''));
    if (u) radek('Účet', `od ${kdyCas(u.created)} · přihlášen(a) ${kdyCas(u.naposledy)} · ${u.zarizeni || 0} ${tvar(u.zarizeni || 0, 'zařízení', 'zařízení', 'zařízení')}`);
    k.appendChild(info);

    // Kdy a na co Aladina používá: hodiny, dny v týdnu, témata chatů, nástroje.
    if (a.prompty) {
      const kdy = el('div', 'st-clovek-blok');
      const hod = a.hodiny || [];
      const vrchol = hod.reduce((m, v, h) => (v > hod[m] ? h : m), 0);
      kdy.appendChild(el('div', 'st-clovek-nadpis', 'Kdy píše — ' + cislo(a.prompty) + ' ' +
        tvar(a.prompty, 'zpráva', 'zprávy', 'zpráv') + ' za 7 dní, nejvíc ' + vrchol + ':00–' + vrchol + ':59'));
      kdy.appendChild(bars(hod.map((v, h) => ({value: v, label: h + ':00', full: h + ':00–' + h + ':59',
        tick: h % 6 === 0 ? String(h) : ''})), {unit: ' zpráv'}));
      const dt = a.dny_tydne || [];
      const nejDen = dt.reduce((m, v, i) => (v > dt[m] ? i : m), 0);
      kdy.appendChild(el('div', 'set-note', 'Dny: ' + DNY.map((d, i) => d + ' ' + (dt[i] || 0)).join(' · ') +
        ' — nejvíc ' + DNY[nejDen]));
      k.appendChild(kdy);
    }
    if ((a.temata || []).length || (a.nastroje || []).length) {
      const tema = el('div', 'st-clovek-blok st-clovek-info');
      tema.appendChild(el('div', 'st-clovek-nadpis', 'Na co Aladina používá'));
      for (const t of a.temata || []) {
        const row = el('div', 'st-tema');
        row.appendChild(el('span', 'st-tema-titul', t.titul));
        row.appendChild(el('span', 'st-tema-meta', [t.projekt, t.zprav ? t.zprav + ' ' + tvar(t.zprav, 'zpráva', 'zprávy', 'zpráv') : '',
          t.kdy ? kdyCas(Date.parse(t.kdy) / 1000) : ''].filter(Boolean).join(' · ')));
        tema.appendChild(row);
      }
      if ((a.nastroje || []).length) {
        const ch = el('div', 'st-tema-nastroje');
        ch.appendChild(el('span', 'st-osoba-popis', 'Co Claude dělal'));
        for (const n of a.nastroje) {
          const c = el('span', 'st-osoba-chip ztlumeny', n.nazev.replace(/^mcp__/, '').replace(/__/g, ' › ') + ' · ' + cislo(n.pocet));
          ch.appendChild(c);
        }
        tema.appendChild(ch);
      }
      k.appendChild(tema);
    }

    if (jenCteni) return k;

    // Úpravy: limit, povolit.
    const tl = el('div', 'st-clovek-tlacitka');
    const panely = [];
    const prepni = (btn, pop, co) => {
      btn.onclick = () => {
        const bylo = !pop.hidden;
        for (const [b, pp] of panely) { pp.hidden = true; b.classList.remove('on'); }
        pop.hidden = bylo;
        btn.classList.toggle('on', !bylo);
        otevrenaOsoba = bylo ? null : r.id + ':' + co;
        if (!bylo) { pop.scrollIntoView({block: 'nearest', behavior: 'smooth'}); const f = pop.querySelector('input'); if (f) f.focus(); }
      };
      pop.hidden = otevrenaOsoba !== r.id + ':' + co;
      btn.classList.toggle('on', !pop.hidden);
      panely.push([btn, pop]);
    };
    const bLimit = el('button', 'btn ghost', limitText(r) ? 'Upravit limit' : 'Nastavit limit');
    bLimit.type = 'button';
    const pLimit = limitPanel(r, prekresli);
    prepni(bLimit, pLimit, 'limit');
    // Access to other people's spaces is changed by each user themselves.
    tl.append(bLimit);
    if (r.stopka && !r.vyjimka) {
      const pust = el('button', 'btn ghost', 'Povolit do konce týdne');
      pust.type = 'button';
      pust.title = 'Stopka se do neděle nezapne; limit dál ukazuje, kolik čerpá.';
      pust.onclick = async () => {
        pust.disabled = true;
        try { await gwSpotreba({id: r.id, akce: 'povolit'}); prekresli(); } catch (err) { pust.disabled = false; pust.title = err.message; }
      };
      tl.appendChild(pust);
    }
    k.append(tl, pLimit);
    return k;
  }

  /* Karta člověka (jen správce): účet, spotřeba, přístupy do prostorů — kdo
     smí k němu, kam smí on, a do tvého prostoru — s úpravou rovnou tady, a
     blokování. Přístupy jdou přes /gw/pristup (brána je hlídá a zapisuje). */
  let otevrenaOsoba = null;
  async function pristupGw(payload) {
    const r = await fetch('/gw/pristup', {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'}, body: JSON.stringify(payload)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'Nepovedlo se, zkus to znovu.');
    return d;
  }
  function osobaPanel(r, u, pr, ucData, lide, hotovo, bezSouhrnu) {
    const pop = el('div', 'st-tym-pop st-osoba');
    const kdy = (t) => t ? new Date(t * 1000).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric', year: '2-digit',
                                                                       hour: '2-digit', minute: '2-digit'}) : 'nikdy';
    const ja = ((ucData && ucData.ja) || '').toLowerCase();
    const jaId = (lide.find((x) => (x.email || '').toLowerCase() === ja) || {}).id;
    const jsemTo = (r.email || '').toLowerCase() === ja;
    const jmeno = (o) => (o && (o.name || o.email)) || '?';
    const chyba = el('div', 'set-status warn');
    chyba.hidden = true;
    const zkus = async (fn, el_) => {
      if (el_) el_.disabled = true;
      try { await fn(); hotovo(); } catch (err) { chyba.textContent = err.message; chyba.hidden = false; if (el_) el_.disabled = false; }
    };
    const radek = (popis, obsah) => {
      const row = el('div', 'st-osoba-radek');
      row.appendChild(el('span', 'st-osoba-popis', popis));
      const v = el('span', 'st-osoba-hodnota');
      for (const o of [].concat(obsah)) if (o) v.appendChild(typeof o === 'string' ? document.createTextNode(o) : o);
      row.appendChild(v);
      pop.appendChild(row);
      return v;
    };
    const druh = u ? (u.verejny ? 'externí' : u.role === 'admin' ? 'interní · administrátor' : u.statistiky ? 'interní · správce' : 'interní')
                   : '';
    if (!bezSouhrnu) radek('Účet', [r.email, druh ? ' · ' + druh : '', u && u.disabled ? ' · zablokovaný' : '']);
    if (u && !bezSouhrnu) radek('Přihlášení', `od ${kdy(u.created)} · naposledy ${kdy(u.naposledy)} · ${u.zarizeni || 0} zařízení`);
    if (!bezSouhrnu) radek('Spotřeba', `7 dní ${dolary(r.tyden)} · dnes ${dolary(r.dnes)} · ${cislo(r.tokenu || 0)} tokenů · ` +
                      `${Math.round((r.podil || 0) * 100)} % týmu` + (limitText(r) ? ' · limit ' + limitText(r) : ''));
    if (pr) {
      const roles = pr.role || [];
      const roleSel = (value, prazdne) => {
        const sel = el('select', 'set-input');
        const opts = (prazdne ? [{id: '', label: prazdne}] : []).concat(roles);
        if (value && !opts.some((o) => o.id === value)) opts.push({id: value, label: (pr.vyjimka && pr.vyjimka.label) || value});
        for (const o of opts) {
          const op = el('option', null, o.label);
          op.value = o.id;
          if (o.id === (value || '')) op.selected = true;
          sel.appendChild(op);
        }
        return sel;
      };
      const vse = pr.vse || [];
      const vsem = pr.vse_vsem || [];
      // Do tvého prostoru
      if (!jsemTo) {
        const moje = (pr.moje || []).find((g) => g.id === r.id);
        const sel = roleSel(moje ? moje.role : '', 'Bez přístupu');
        sel.onchange = () => zkus(() => sel.value
          ? pristupGw({akce: 'pridat', email: r.email, role: sel.value})
          : pristupGw({akce: 'odebrat', host: r.id}), sel);
        radek('Do tvého prostoru', sel);
      }
      // Kam smí on
      const kam = vse.filter((x) => x.host.id === r.id && x.vlastnik.id !== jaId);
      const kamV = radek('Smí k', kam.length ? [] : 'nikomu dalšímu');
      for (const x of kam) {
        const chip = el('span', 'st-osoba-chip', jmeno(x.vlastnik) + ' — ' + x.label);
        const pryc = el('button', 'st-osoba-x', '×');
        pryc.type = 'button';
        pryc.title = 'Odebrat přístup';
        pryc.onclick = () => zkus(() => pristupGw({akce: 'odebrat', host: r.id, vlastnik: x.vlastnik.id}), pryc);
        chip.appendChild(pryc);
        kamV.appendChild(chip);
      }
      if (u && !u.verejny) {
        for (const v of vsem.filter((v) => v.vlastnik.id !== r.id)) {
          kamV.appendChild(el('span', 'st-osoba-chip ztlumeny', jmeno(v.vlastnik) + ' — ' + v.label + ' (všichni na serveru)'));
        }
      }
      // Kdo smí k němu
      const k = vse.filter((x) => x.vlastnik.id === r.id);
      const kV = radek('K němu smí', k.length || vsem.some((v) => v.vlastnik.id === r.id) ? [] : 'nikdo');
      for (const x of k) {
        const chip = el('span', 'st-osoba-chip', jmeno(x.host) + ' — ' + x.label);
        const pryc = el('button', 'st-osoba-x', '×');
        pryc.type = 'button';
        pryc.title = 'Odebrat přístup';
        pryc.onclick = () => zkus(() => pristupGw({akce: 'odebrat', host: x.host.id, vlastnik: r.id}), pryc);
        chip.appendChild(pryc);
        kV.appendChild(chip);
      }
      for (const v of vsem.filter((v) => v.vlastnik.id === r.id)) {
        const chip = el('span', 'st-osoba-chip', 'všichni na serveru — ' + v.label);
        const pryc = el('button', 'st-osoba-x', '×');
        pryc.type = 'button';
        pryc.title = 'Zrušit přístup pro všechny';
        pryc.onclick = () => zkus(() => pristupGw({akce: 'vsem-zrusit', vlastnik: r.id}), pryc);
        chip.appendChild(pryc);
        kV.appendChild(chip);
      }
      // Pustit někoho k němu
      if (!jsemTo) {
        const kdo = el('select', 'set-input');
        const prazdna = el('option', null, 'Pustit k němu…');
        prazdna.value = '';
        kdo.appendChild(prazdna);
        const uz = new Set(k.map((x) => x.host.id));
        for (const c of lide) {
          if (c.id === r.id || uz.has(c.id)) continue;
          const uc = (ucData && ucData.lide || []).find((x) => x.email.toLowerCase() === (c.email || '').toLowerCase());
          if (uc && uc.disabled) continue;
          const op = el('option', null, (c.name || c.email) + (uc && uc.verejny ? ' · externí' : ''));
          op.value = c.email;
          kdo.appendChild(op);
        }
        const sel = roleSel('predplatne');
        const btn = el('button', 'btn ghost', 'Pustit');
        btn.type = 'button';
        btn.onclick = () => {
          if (!kdo.value) { chyba.textContent = 'Vyber, koho k němu pustit.'; chyba.hidden = false; return; }
          zkus(() => pristupGw({akce: 'pridat', email: kdo.value, role: sel.value, vlastnik: r.id}), btn);
        };
        radek('Pustit k němu', [kdo, sel, btn]);
      }
    }
    // Blokování
    if (u && !jsemTo) {
      const b = el('button', 'btn ghost' + (u.disabled ? '' : ' st-osoba-blok'), u.disabled ? 'Odblokovat' : 'Zablokovat');
      b.type = 'button';
      b.onclick = async () => {
        if (!u.disabled && !confirm(`Zablokovat ${u.name || u.email}? Hned ho to odhlásí.`)) return;
        zkus(async () => {
          const rr = await fetch('/gw/ucty', {method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
            body: JSON.stringify({email: u.email, akce: u.disabled ? 'povolit' : 'blokovat'})});
          const dd = await rr.json().catch(() => ({}));
          if (!rr.ok) throw new Error(dd.error || 'Nepovedlo se.');
        }, b);
      };
      const t = el('div', 'st-tym-tlacitka');
      t.appendChild(b);
      pop.appendChild(t);
    }
    pop.appendChild(chyba);
    return pop;
  }

  /* Rozbalovací panel s limity jednoho člověka (jen správce): tři pole,
     stopka a výjimka. Prázdné pole = ten druh limitu nemá. */
  function limitPanel(r, hotovo) {
    const l = r.limity || {usd: r.limit || 0, pct: 0, tokeny: 0, stopka: false};
    const pop = el('div', 'st-tym-pop');
    const pole = (popis, klic, krok, napoveda) => {
      const lab = el('label', 'st-tym-pole');
      lab.appendChild(el('span', '', popis));
      const inp = el('input', 'set-input');
      inp.type = 'number'; inp.min = '0'; inp.step = krok; inp.inputMode = 'decimal';
      inp.value = l[klic] || '';
      inp.placeholder = 'bez limitu';
      inp.name = klic;
      lab.title = napoveda;
      lab.appendChild(inp);
      pop.appendChild(lab);
      return inp;
    };
    const usd = pole('USD za týden', 'usd', '10', 'Odhad podle ceníku API ze serveru i z počítače na stejném předplatném.');
    const pct = pole('% předplatného', 'pct', '5', pctZdroj(r.procenta) || 'Kolik procent týdenního limitu předplatného smí vyčerpat.');
    const tok = pole('tokenů za týden', 'tokeny', '100000', 'Napsané tokeny (výstup Clauda) za posledních 7 dní.');
    const stop = el('label', 'st-tym-stopka');
    const chk = el('input');
    chk.type = 'checkbox';
    chk.checked = !!l.stopka;
    stop.append(chk, el('span', '', 'Stopka — po překročení nepustit nové zprávy Claudovi (rozdělaná práce doběhne)'));
    pop.appendChild(stop);
    if (r.procenta && r.procenta.zdroj === 'tym') {
      pop.appendChild(el('div', 'set-note', 'Jede na klíči API, takže procenta předplatného nemá — limit v procentech ' +
        'se u něj počítá z podílu na spotřebě celého týmu (teď ' + Math.round(r.procenta.pct || 0) + ' %).'));
    }
    const chyba = el('div', 'set-status warn');
    chyba.hidden = true;
    const tlac = el('div', 'st-tym-tlacitka');
    const ulozit = el('button', 'btn primary', 'Uložit');
    ulozit.type = 'button';
    ulozit.onclick = async () => {
      ulozit.disabled = true;
      try {
        await gwSpotreba({id: r.id, usd: usd.value, pct: pct.value, tokeny: tok.value, stopka: chk.checked});
        hotovo();
      } catch (err) {
        chyba.textContent = err.message;
        chyba.hidden = false;
        ulozit.disabled = false;
      }
    };
    tlac.appendChild(ulozit);
    if (r.vyjimka) {
      const zrus = el('button', 'btn ghost', 'Zrušit výjimku');
      zrus.type = 'button';
      zrus.title = 'Povoleno do ' + kdyText(r.vyjimka.do) + (r.vyjimka.kdo ? ' (' + r.vyjimka.kdo + ')' : '');
      zrus.onclick = async () => {
        try { await gwSpotreba({id: r.id, akce: 'zrusit-vyjimku'}); hotovo(); } catch (err) { chyba.textContent = err.message; chyba.hidden = false; }
      };
      tlac.appendChild(zrus);
    } else if (r.stav === 'nad' || r.stopka) {
      const pust = el('button', 'btn ghost', 'Povolit do konce týdne');
      pust.type = 'button';
      pust.onclick = async () => {
        try { await gwSpotreba({id: r.id, akce: 'povolit'}); hotovo(); } catch (err) { chyba.textContent = err.message; chyba.hidden = false; }
      };
      tlac.appendChild(pust);
    }
    pop.append(tlac, chyba);
    pop.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.tagName === 'INPUT') ulozit.click(); });
    const info = el('div', 'set-note st-tym-rozpad', rozpad(r) + (r.stopka && r.stopka.do ? ' · stopka se sama uvolní ' + kdyText(r.stopka.do) : ''));
    pop.appendChild(info);
    return pop;
  }

  /* ── export ────────────────────────────────────────────────────────────
     CSV pro Excel (středník, čárka v desetinných číslech, BOM, ať Excel
     pozná UTF-8 a diakritiku) a celé statistiky jako JSON. Tým jen správce
     na serveru — z téhož, co ukazuje sekce Tým. */
  let tymData = null;
  function csv(radky) {
    const bunka = (v) => {
      if (typeof v === 'number') return String(Math.round(v * 10000) / 10000).replace('.', ',');
      const t = String(v == null ? '' : v);
      return /[;"\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
    };
    return '\ufeff' + radky.map((r) => r.map(bunka).join(';')).join('\r\n') + '\r\n';
  }
  function stahniSoubor(jmeno, obsah, typ) {
    const url = URL.createObjectURL(new Blob([obsah], {type: typ}));
    const a = document.createElement('a');
    a.href = url;
    a.download = jmeno;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  function exportMenu() {
    const menu = root.querySelector('.st-export-menu');
    if (!menu.hidden) { menu.hidden = true; return; }
    if (!data) { io.toast('Statistiky se ještě počítají.'); return; }
    const den = new Date().toISOString().slice(0, 10);
    const volby = [
      ['Po dnech (CSV)', () => stahniSoubor(`aladin-statistiky-dny-${den}.csv`, csv([
        ['Datum', 'Zprávy', 'Napsané tokeny'],
        ...(data.days || []).map((d) => [d.day, d.prompts, d.out]),
      ]), 'text/csv;charset=utf-8')],
      ['Po projektech (CSV)', () => stahniSoubor(`aladin-statistiky-projekty-${den}.csv`, csv([
        ['Projekt', 'Cesta', 'Zprávy', 'Odpovědi', 'Tokeny vstup', 'Tokeny výstup',
         'Cache zápis', 'Cache čtení', 'Odhad ceny USD'],
        ...(data.projects || []).map((p) => [p.name, p.path, p.prompts, p.answers, p.in, p.out,
                                            p.cache_w, p.cache_r, p.cost]),
      ]), 'text/csv;charset=utf-8')],
      ['Modely (CSV)', () => stahniSoubor(`aladin-statistiky-modely-${den}.csv`, csv([
        ['Model', 'Odhad ceny USD'],
        ...Object.entries(data.cost_by_model || {}).map(([m, c]) => [m, c]),
      ]), 'text/csv;charset=utf-8')],
    ];
    if (tymData && tymData.vsichni && (tymData.lide || []).length) {
      volby.push(['Tým za 7 dní (CSV)', () => stahniSoubor(`aladin-tym-${den}.csv`, csv([
        ['Jméno', 'E-mail', 'Týden USD', 'Z toho na počítači USD', 'Dnes USD', 'Tokeny výstupu', 'Podíl týmu %',
         'Týden % předplatného', 'Limit', 'Stav', 'Přes limit (krát)'],
        ...tymData.lide.map((r) => [r.name || '', r.email, r.tyden, (r.pocitac || {}).tyden || 0, r.dnes, r.tokenu,
                                    Math.round((r.podil || 0) * 1000) / 10,
                                    r.procenta && r.procenta.pct != null ? r.procenta.pct : '', limitText(r),
                                    r.stopka ? 'stopka' : r.vyjimka ? 'výjimka do konce týdne' : STAV_TEXT[r.stav] || '',
                                    r.preslo || 0]),
      ]), 'text/csv;charset=utf-8')]);
    }
    volby.push(['Všechno (JSON)', () => stahniSoubor(`aladin-statistiky-${den}.json`,
      JSON.stringify({vygenerovano: new Date().toISOString(), statistiky: data,
                      tym: tymData && tymData.vsichni ? tymData.lide : undefined}, null, 2),
      'application/json')]);
    menu.textContent = '';
    for (const [nazev, run] of volby) {
      const b = el('button', 'st-export-volba', nazev);
      b.type = 'button';
      b.onclick = () => { menu.hidden = true; run(); };
      menu.appendChild(b);
    }
    menu.hidden = false;
    const zavri = (ev) => {
      if (menu.contains(ev.target)) return;
      menu.hidden = true;
      document.removeEventListener('click', zavri, true);
    };
    document.addEventListener('click', zavri, true);
  }

  /* Esc zavře Statistiky — jen když nad nimi není jiný dialog (ten má fokus mimo okno). */
  function naEsc(ev) {
    if (ev.key !== 'Escape' || ev.defaultPrevented || !root) return;
    const f = document.activeElement;
    if (f && f !== document.body && !root.contains(f)) return;
    const menu = root.querySelector('.st-export-menu');
    if (menu && !menu.hidden) { menu.hidden = true; return; }
    close();
  }

  function close() {
    document.removeEventListener('keydown', naEsc);
    if (root) root.remove();
    root = null;
  }

  /* ── statistiky jednoho projektu ─────────────────────────────────────────
     Tokeny, odhad ceny, modely, dny a nejdražší sezení. Cena je podle ceníku
     API (hub/pricing.py) — na předplatném se po tokenech neplatí, je to míra,
     co projekt „váží". */
  const dolary = (c) => {
    c = Number(c) || 0;
    if (c >= 100) return Math.round(c).toLocaleString('cs-CZ') + ' $';
    if (c >= 1) return c.toFixed(1).replace('.', ',') + ' $';
    return c.toFixed(2).replace('.', ',') + ' $';
  };
  const datum = (iso) => (iso ? new Date(iso).toLocaleDateString('cs-CZ') : '–');
  const kratce = (iso) => (iso ? new Date(iso).toLocaleDateString('cs-CZ', {day: 'numeric', month: 'numeric'}) : '–');
  const jmenoModelu = (m) => String(m || '?').replace(/^claude-/, '').replace(/-(\d{8})$/, '')
    .replace(/-(\d+)-(\d+)$/, ' $1.$2').replace(/-(\d+)$/, ' $1').replace(/^\w/, (c) => c.toUpperCase());

  async function openProject(opts, project) {
    const wrap = el('div', 'onb st-projekt');
    wrap.innerHTML = `
      <div class="onb-box st-box">
        <div class="onb-head">
          <div><div class="onb-title"></div><div class="onb-sub">Využití tokenů a odhad ceny</div></div>
          <span class="spacer"></span>
          <button class="set-x" title="Zavřít">×</button>
        </div>
        <div class="onb-body"></div>
      </div>`;
    wrap.querySelector('.onb-title').textContent = project.label || project.name;
    const zavri = () => wrap.remove();
    wrap.querySelector('.set-x').onclick = zavri;
    let downOutside = false;
    wrap.addEventListener('pointerdown', (ev) => { downOutside = ev.target === wrap; });
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap && downOutside) zavri(); });
    document.body.appendChild(wrap);
    const body = wrap.querySelector('.onb-body');
    body.appendChild(el('div', 'set-status busy', 'Počítám…'));
    let d;
    try {
      d = await opts.api('project-stats?path=' + encodeURIComponent(project.path));
    } catch (err) {
      body.textContent = '';
      body.appendChild(el('div', 'set-status warn', 'Nepovedlo se: ' + err.message));
      return;
    }
    body.textContent = '';
    const t = d.tokens || {};
    if (!t.answers) {
      body.appendChild(el('div', 'set-note', 'U tohohle projektu zatím nejsou žádná sezení s Claudem.'));
      return;
    }
    const tiles = el('div', 'st-tiles');
    tiles.appendChild(tile(dolary(d.cost), 'odhad ceny', 'podle ceníku API'));
    tiles.appendChild(tile(cislo(t.out || 0), 'napsaných tokenů', `z toho ${cislo(t.think || 0)} přemýšlení`));
    tiles.appendChild(tile(cislo(d.prompts || 0), tvar(d.prompts || 0, 'zpráva', 'zprávy', 'zpráv'), `${cislo(t.answers)} odpovědí`));
    tiles.appendChild(tile(String(d.sessions_count || 0), tvar(d.sessions_count || 0, 'sezení', 'sezení', 'sezení'),
      `${d.active_days || 0} dnů s prací`));
    body.appendChild(tiles);

    const s1 = section('Tokeny', 'Z čeho se cena skládá.');
    const rows = [
      ['Vstup (nový)', t.in, 'tokeny, které model četl poprvé'],
      ['Výstup', t.out, 'co Claude napsal a promyslel'],
      ['Zápis do cache', t.cache_w, 'kontext uložený pro další zprávy'],
      ['Čtení z cache', t.cache_r, 'kontext znovu použitý (levné)'],
    ];
    const max = Math.max(1, ...rows.map((r) => r[1] || 0));
    const list = el('div', 'st-rows');
    for (const [name, val, note] of rows) {
      const row = el('div', 'st-row');
      row.appendChild(el('span', 'st-row-name', name));
      const track = el('span', 'st-track');
      const fill = el('span', 'st-fill');
      fill.style.width = Math.max(1, (val || 0) / max * 100) + '%';
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el('span', 'st-row-val', cislo(val || 0)));
      row.title = note;
      list.appendChild(row);
    }
    s1.appendChild(list);
    body.appendChild(s1);

    if ((d.models || []).length) {
      const s2 = section('Modely', 'Odhad ceny podle toho, čím Claude odpovídal.');
      const l2 = el('div', 'st-rows');
      const mc = Math.max(0.01, ...d.models.map((m) => m.cost));
      for (const m of d.models) {
        const row = el('div', 'st-row');
        row.appendChild(el('span', 'st-row-name', jmenoModelu(m.model)));
        const track = el('span', 'st-track');
        const fill = el('span', 'st-fill');
        fill.style.width = Math.max(1, m.cost / mc * 100) + '%';
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el('span', 'st-row-val', dolary(m.cost)));
        row.title = `${m.model}\n${cislo(m.out)} tokenů výstupu · ${m.answers} odpovědí`;
        l2.appendChild(row);
      }
      s2.appendChild(l2);
      body.appendChild(s2);
    }

    const dny = (d.days || []);
    if (dny.length) {
      const s3 = section('Cena po dnech', `Posledních ${dny.length} dnů s prací.`);
      s3.appendChild(bars(dny.map((x, i, a) => ({
        value: x.cost, label: x.day, full: x.day, tick: i === 0 || i === a.length - 1 ? x.day.slice(5) : '',
      })), {unit: ' $'}));
      body.appendChild(s3);
    }

    if ((d.sessions || []).length) {
      const s4 = section('Nejdražší sezení', 'Jedno sezení = jeden rozhovor s Claudem.');
      const l4 = el('div', 'st-rows');
      for (const s of d.sessions.slice(0, 6)) {
        const row = el('div', 'st-row');
        const nm = el('span', 'st-row-name', kratce(s.first) + (s.last && s.last.slice(0, 10) !== (s.first || '').slice(0, 10) ? ' – ' + kratce(s.last) : ''));
        nm.style.minWidth = '110px';
        row.appendChild(nm);
        row.appendChild(el('span', 'st-track'));
        row.appendChild(el('span', 'st-row-val', dolary(s.cost)));
        row.title = `${cislo(s.out)} tokenů · ${s.answers} odpovědí\n${s.id}`;
        l4.appendChild(row);
      }
      s4.appendChild(l4);
      body.appendChild(s4);
    }
    body.appendChild(el('div', 'set-note',
      `${datum(d.first)} – ${datum(d.last)}. ${d.note || ''}`));
  }

  global.HubStats = {open, close, openProject, dolary, cislo, plan, planNaUvodu};

})(window);
