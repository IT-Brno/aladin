/* The optional "Agents" section in the left panel and one endless thread per agent
 * (hub/vlakno.py, setting `agenti_sekce`). The thread is a view of the Agents page
 * (postavy.js); messages continue the newest chat of the agent, or start a new one
 * when that chat is too long or too old. Agent chats stay out of the normal chat
 * list and tabs, search still finds them. */
(function (global) {
  'use strict';

  const MAX_TOKENS = 150000, MAX_AGE_S = 3 * 86400;
  let IO = null;               // hub.js vlaknoIO()
  let SECTION = null;
  let STATUS = {};             // agent id -> {pracuje, zmena}
  let OPEN = null;             // the mounted thread: {a, box, list, ta, stav, key}
  const DATA = {};             // agent id -> last thread from the server
  const WAIT = {};             // agent id -> sent messages not yet in a transcript
  const TAB = {};              // agent id -> tab the thread writes into
  const LIMIT = {};
  let queue = Promise.resolve();

  const P = () => global.HubPostavy;
  const on = () => !!(IO && IO.zapnuto());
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
  const seenKey = (aid) => 'hub-vlakno-videno-' + aid;
  const seen = (aid) => Number(localStorage.getItem(seenKey(aid)) || 0);
  const see = (aid, ts) => { try { localStorage.setItem(seenKey(aid), String(ts)); } catch (_) { /* private mode */ } };
  const live = (t) => !!(t && !t.exited && IO.taby().includes(t));

  /* ── hiding agent chats ─────────────────────────────────────────────── */
  const agentOfTab = (t) => {
    if (!t || !P()) return null;
    return (t.postava && P().agent(t.postava)) || P().proChat(t.chat) || P().proChat(t.resume);
  };
  const hiddenTab = (t) => on() && t !== IO.aktivni() && !!agentOfTab(t);
  /* The chat list without agent chats; a search goes through everything. */
  const chats = (list, searching) => (!on() || searching || !P() ? list : list.filter((c) => !P().proChat(c.id)));
  function tabs() {
    if (!IO) return;
    for (const t of IO.taby()) if (t.el) t.el.classList.toggle('tab-agentni', hiddenTab(t));
  }

  /* ── left panel ─────────────────────────────────────────────────────── */
  function state(a) {
    const own = P().stavAgenta(a);
    const s = STATUS[a.id] || {};
    if (own.druh === 'ceka') return 'ceka';
    if (s.pracuje || own.druh === 'pracuje') return 'pracuje';
    const open = OPEN && OPEN.a.id === a.id && OPEN.box.isConnected && P().videt();
    if (s.zmena && (open || !localStorage.getItem(seenKey(a.id)))) see(a.id, s.zmena);
    return s.zmena > seen(a.id) ? 'nove' : '';
  }
  const folded = (tid) => !!localStorage.getItem('hub-tym-' + tid);
  function panel() {
    const head = document.getElementById('list-head');
    const before = head && head.closest('.section-head');
    if (!before) return;
    const agents = on() && P() ? P().seznam() : [];
    if (!SECTION) {
      SECTION = el('div', 'ag-sekce');
      const h = btn('Agenti', 'section ag-hlava keep-drawer', () => IO.ukazAgenty());
      h.title = 'Všichni agenti';
      SECTION.append(h, el('div', 'ag-seznam'));
      before.before(SECTION);
    }
    // Themes sort the panel by CSS `order`: stay right above the chats, under „Nový chat“.
    SECTION.style.order = getComputedStyle(before).order;
    SECTION.hidden = !on();
    if (!on()) return;
    const T = global.HubTymy && global.HubTymy.zapnuto() ? global.HubTymy : null;
    const view = P().videt() ? P().pohled() : {};
    const opened = OPEN && OPEN.box.isConnected && P().videt() ? OPEN.a.id : '';
    const groups = T ? T.skupiny() : {volni: agents, tymy: [], sdilene: []};
    const rows = agents.map((a) => [a, state(a), T ? T.cekaNa(a.id) : 0]);
    const key = JSON.stringify([opened, view.co, view.id, rows.map(([a, s, n]) => [a.id, a.nazev, a.barva, a.tvar, s, n]),
      groups.tymy.map((t) => [t.id, t.nazev, t.agenti.map((a) => a.id), folded(t.id)]), groups.sdilene]);
    if (SECTION.dataset.key === key) return;
    SECTION.dataset.key = key;
    const row = (a) => {
      const [, s, n] = rows.find((x) => x[0] === a) || [a, '', 0];
      const b = btn('', 'ag-radek' + (a.id === opened ? ' on' : ''), () => IO.ukazAgenty({co: 'vlakno', id: a.id}));
      b.append(P().avatar(a, 'mini'), el('span', 'ag-jmeno', a.nazev));
      if (n) b.appendChild(T.odznak(n));
      else if (s) b.appendChild(el('i', 'ag-tecka ' + s));
      b.title = n || s === 'ceka' ? 'Čeká na tebe' : {pracuje: 'Pracuje', nove: 'Něco nového'}[s] || a.popis || a.nazev;
      return b;
    };
    const list = [];
    if (T && agents.length) {
      const all = btn('', 'ag-radek' + (view.co === 'ukoly' ? ' on' : ''), () => T.ukolyAgenta(''));
      all.appendChild(el('span', 'ag-jmeno', 'Všechny úkoly'));
      if (T.cekaCelkem()) all.appendChild(T.odznak(T.cekaCelkem()));
      list.push(all);
    }
    list.push(...groups.volni.map(row));
    for (const t of groups.tymy) {
      const head = el('div', 'ag-tym' + (view.co === 'tym' && view.id === t.id ? ' on' : ''));
      const fold = btn('', 'ag-sbal', () => { try { localStorage.setItem('hub-tym-' + t.id, folded(t.id) ? '' : '1'); } catch (_) { /* private mode */ } panel(); });
      fold.innerHTML = '<svg class="ico"><use href="#i-chevron"/></svg>';
      fold.title = folded(t.id) ? 'Rozbalit' : 'Sbalit';
      fold.setAttribute('aria-expanded', String(!folded(t.id)));
      const name = btn(t.nazev, 'ag-jmeno', () => IO.ukazAgenty({co: 'tym', id: t.id}));
      name.title = 'Otevřít tým';
      head.append(fold, name);
      const n = t.agenti.reduce((x, a) => x + T.cekaNa(a.id), 0);
      if (folded(t.id) && n) head.appendChild(T.odznak(n));
      list.push(head, ...(folded(t.id) ? [] : t.agenti.map(row)));
    }
    for (const t of groups.sdilene) {
      const b = btn('', 'ag-radek' + (view.co === 'sdileny' && view.id === t.id ? ' on' : ''), () => IO.ukazAgenty({co: 'sdileny', id: t.id}));
      b.innerHTML = '<svg class="ico ag-lide"><use href="#i-users"/></svg>';
      b.appendChild(el('span', 'ag-jmeno', t.nazev));
      b.title = 'Tým založil(a) ' + t.majitel;
      list.push(b);
    }
    if (!list.length) list.push(btn('+ Nový agent', 'ag-radek ag-novy', () => IO.ukazAgenty({co: 'editor'})));
    SECTION.lastChild.replaceChildren(...list);
  }
  let ptaSe = false;
  async function poll() {
    if (!on() || document.hidden || ptaSe) return;
    ptaSe = true;                       // a slow answer must not pile up the next questions
    try {
      const r = await IO.api('agenti', {akce: 'vlakno-stav'});
      STATUS = r.agenti || {};
      if (global.HubTymy) global.HubTymy.stav(r.ukoly);
      for (const [chat, aid] of Object.entries(r.chaty || {})) P().znamyChat(chat, aid);
    } catch (_) { return; } finally { ptaSe = false; }
    tabs();
    panel();
  }

  /* ── thread ─────────────────────────────────────────────────────────── */
  /* The chat the next message continues ('' = start a new one). */
  function target(aid) {
    // What the agent writes in its team stays in the team (hub/tymy.py).
    const chat = ((DATA[aid] || {}).chaty || []).find((c) => !c.tym && !IO.cizi(c.cwd));
    return chat && chat.tokeny < MAX_TOKENS && Date.now() / 1000 - chat.ts < MAX_AGE_S ? chat.id : '';
  }
  // The server takes paths of attached pictures out of the text and sends them as m.images.
  function sedi(m, sent) {
    let text = sent;
    for (const path of m.images || []) text = text.split(path).join(' ');
    const flat = (s) => s.replace(/['"]/g, '').replace(/\s+/g, ' ').trim();
    return flat(m.text).includes(flat(text));
  }
  async function load(aid, write) {
    const r = await IO.api('agenti', {akce: 'vlakno', id: aid, limit: LIMIT[aid] || 100, zapsat: !!write});
    DATA[aid] = r;
    // A sent message showed up in a transcript: drop the temporary bubble.
    WAIT[aid] = (WAIT[aid] || []).filter((w) => !r.zpravy.some((m) =>
      m.kdo === 'ja' && m.ts >= w.ts - 30 && sedi(m, w.text)));
  }
  const day = (ts) => {
    const d = new Date(ts * 1000).toDateString();
    return d === new Date().toDateString() ? 'Dnes' : d === new Date(Date.now() - 864e5).toDateString() ? 'Včera'
      : new Date(ts * 1000).toLocaleDateString('cs-CZ', {weekday: 'long', day: 'numeric', month: 'numeric'});
  };
  const time = (ts) => new Date(ts * 1000).toLocaleTimeString('cs-CZ', {hour: 'numeric', minute: '2-digit'});
  function body(text) {
    const d = el('div', 'cteni-say vl-text');
    try { d.innerHTML = global.HubVault.render(text, {resolve: () => '', image: () => '', breaks: true}).html; }
    catch (_) { d.textContent = text; }
    return d;
  }
  function openChat(id) {
    const tab = IO.taby().find((t) => !t.exited && (t.chat === id || t.resume === id));
    if (tab) return IO.aktivuj(tab);
    const chat = IO.chaty().find((c) => c.id === id);
    if (chat) IO.otevritChat(chat);
    else IO.toast('Ten chat se ještě načítá, zkus to za chvíli.');
  }
  function draw(down) {
    const v = OPEN;
    if (!v || !v.box.isConnected) return;
    const aid = v.a.id;
    const data = DATA[aid];
    const tab = live(TAB[aid]) ? TAB[aid] : null;
    const wait = WAIT[aid] || [];
    const working = !!((data && data.chaty.some((c) => c.pracuje)) || (tab && tab.pracuje));
    const stav = tab && tab.ceka ? 'ceka' : working || wait.length ? 'pracuje' : '';
    const key = JSON.stringify([data && data.zpravy.map((m) => [m.rid, m.text.length]), wait.length, stav,
      LIMIT[aid], day(Date.now() / 1000)]);
    v.open.hidden = !(tab || (data && data.chaty.length));
    if (v.key === key) return;
    const list = v.list;
    const atEnd = down || !v.key || list.scrollHeight - list.scrollTop - list.clientHeight < 80;
    const fromEnd = list.scrollHeight - list.scrollTop;
    v.key = key;
    if (!data) return list.replaceChildren(el('div', 'vl-prazdno', 'Načítám vlákno…'));
    const out = [];
    if (data.starsi) out.push(btn('Ukázat starší', 'btn ghost vl-starsi', () => {
      LIMIT[aid] = (LIMIT[aid] || 100) + 100;
      load(aid).then(() => draw()).catch((e) => IO.toast(e.message));
    }));
    let lastDay = '';
    for (const m of data.zpravy.concat(wait)) {
      if (day(m.ts) !== lastDay) out.push(el('div', 'vl-den', lastDay = day(m.ts)));
      const row = el('div', 'vl-z ' + m.kdo);
      if (m.vnejsi) {
        // A run of the user's own runner: no chat to open, the result is here.
        if (m.nic) continue;
        row.className = 'vl-z agent';
        row.append(body(m.text), el('div', 'vl-kdy', time(m.ts) + ' · práce na pozadí'));
      } else if (m.kdo === 'beh') {
        const b = btn('', 'vl-beh', () => openChat(m.chat));
        b.title = 'Otevřít chat tohohle běhu';
        b.innerHTML = '<svg class="ico"><use href="#i-refresh"/></svg>';
        b.appendChild(el('span', null, time(m.ts) + ' · sám na pozadí: ' + m.text));
        row.appendChild(b);
      } else {
        row.append(m.kdo === 'ja' ? el('div', 'vl-ja', m.text) : body(m.text),
          el('div', 'vl-kdy', time(m.ts) + (m.tym ? ' · v týmu ' + m.tym : '')));
      }
      if (m.body && global.HubTymy) {
        row.insertBefore(btn('Body k rozhodnutí: ' + m.body, 'btn ghost', () => global.HubTymy.ukolyAgenta(aid)), row.lastChild);
      }
      out.push(row);
    }
    if (!out.length) out.push(el('div', 'vl-prazdno', 'Zatím prázdné. Napiš mu dole, všechno pak zůstane tady.'));
    if (stav) out.push(el('div', 'vl-stav ' + stav, stav === 'ceka' ? 'Potřebuje tvoje rozhodnutí, otevři Chat.' : 'Pracuje…'));
    list.replaceChildren(...out);
    list.scrollTop = atEnd ? list.scrollHeight : list.scrollHeight - fromEnd;
  }

  async function deliver(a, text) {
    const aid = a.id;
    if (!DATA[aid]) await load(aid);
    const chat = target(aid);
    let tab = live(TAB[aid]) ? TAB[aid] : null;
    // The tab we already write into stays, unless its chat grew too long or old.
    const known = (id) => DATA[aid].chaty.some((c) => c.id === id);
    if (tab && tab.chat !== chat && known(tab.chat)) tab = null;
    if (!tab && chat) tab = IO.taby().find((t) => !t.exited && (t.chat === chat || t.resume === chat));
    if (tab) {
      TAB[aid] = tab;
      for (let i = 0; !tab.id && i < 50; i++) await new Promise((r) => setTimeout(r, 100));
      if (!tab.id) throw new Error('Chat se ještě otevírá, zkus to znovu.');
      IO.probudit(tab);
      const r = await IO.api('fronta', {tab: tab.id, id: 'vl' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8), text});
      if (r && r.ok === false) throw new Error((r.stopka && r.stopka.text) || r.error || 'Neodesláno.');
    } else {
      TAB[aid] = IO.otevriTab(a, chat, text);
    }
  }
  function send(a, text) {
    text = String(text || '').trim();
    if (!text) return;
    const msg = {kdo: 'ja', text, ts: Math.round(Date.now() / 1000), rid: 'ceka-' + Date.now()};
    (WAIT[a.id] = WAIT[a.id] || []).push(msg);
    draw(true);
    queue = queue.then(() => deliver(a, text)).catch((e) => {
      WAIT[a.id] = WAIT[a.id].filter((w) => w !== msg);
      IO.toast('Neodesláno: ' + e.message);
      if (OPEN && OPEN.a.id === a.id && !OPEN.ta.value) OPEN.ta.value = text;
    }).then(() => draw(true));
  }

  /* Mounted by postavy.js; repeated calls keep the typed draft and the scroll. */
  function show(host, a, back) {
    if (OPEN && OPEN.a.id === a.id && OPEN.box.parentNode === host) {
      OPEN.a = a;
      draw();
      return;
    }
    const box = el('div', 'vl-box');
    box.style.setProperty('--ps', a.barva);
    const head = el('div', 'vl-hlava');
    const zpet = btn('‹', 'btn ghost vl-zpet', back.list);
    zpet.title = 'Všichni agenti';
    const open = btn('Chat', 'btn ghost', () => {
      const aid = OPEN.a.id;
      if (live(TAB[aid])) return IO.aktivuj(TAB[aid]);
      openChat((DATA[aid].chaty[0] || {}).id);
    });
    open.hidden = true;
    open.title = 'Otevřít poslední chat';
    head.append(zpet, P().avatar(a, 'mini'), el('h1', null, a.nazev), open, btn('Detail', 'btn ghost', back.detail));
    const list = el('div', 'vl-zpravy');
    list.onclick = (ev) => {
      const link = ev.target.closest('a');
      if (!link) return;
      ev.preventDefault();
      const url = link.dataset.href || link.getAttribute('href') || '';
      if (/^(https?:|mailto:)/i.test(url)) IO.openLink(url);
    };
    const pole = el('div', 'ps-pole');
    const ta = el('textarea', 'ps-pole-text');
    ta.rows = 2;
    ta.placeholder = 'Napiš agentovi „' + a.nazev + '“…';
    const go = btn('Poslat', 'btn primary', () => {
      if (!ta.value.trim()) return ta.focus();
      send(OPEN.a, ta.value);
      ta.value = '';
    });
    ta.onkeydown = (ev) => {
      if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); go.click(); }
    };
    pole.append(ta, go);
    box.append(head, list, pole);
    host.replaceChildren(box);
    OPEN = {a, box, list, ta, open, key: ''};
    draw();
    load(a.id, true).then(() => { draw(true); poll(); }).catch((e) => IO.toast(e.message));
    if (!document.body.classList.contains('is-touch')) ta.focus();
  }

  function init(io) {
    IO = io;
    let cte = false;
    setInterval(() => {
      if (!on() || document.hidden || cte || !OPEN || !OPEN.box.isConnected || !P().videt()) return;
      const aid = OPEN.a.id;
      cte = true;
      load(aid).then(() => draw()).catch(() => { /* next round */ }).finally(() => { cte = false; });
    }, 3000);
    setInterval(poll, 10000);
    refresh();
  }
  let wasOn = false;
  function refresh() {
    // The section's heading leads to the Agents page, a second menu item would only repeat it.
    const nav = document.getElementById('nav-agenti');
    if (nav) nav.hidden = on();
    tabs();
    panel();
    if (on() && !wasOn) poll();
    wasOn = on();
  }

  global.HubVlakno = {init, refresh, show, send, chats, hiddenTab, tabs, panel, zapnuto: on};
})(window);
