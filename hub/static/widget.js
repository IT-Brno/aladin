/* Widget na ploše (hub/widget.py): nový chat a poslední chaty. Řádky, druhy chatů a sloučení
   se serverem jsou z chat-radek.js, stejné jako v hlavním okně. Klik otevře chat tam. */
'use strict';

const $ = (id) => document.getElementById(id);
const TOKEN = new URLSearchParams(location.search).get('t') || '';
const NEJVIC = 60;                 // řádků v seznamu, zbytek je v Aladinovi
let STATE = null;
let ZRCADLO = null;
let RELACE = {moje: []};
const onServer = () => false;      // widget je jen na počítači
const prostorCesty = (cesta) => {
  const base = ((STATE && STATE.home) || '') + '/firmy/';
  return STATE && STATE.home && String(cesta || '').startsWith(base) ? String(cesta).slice(base.length).split('/')[0] : '';
};

async function api(name, body) {
  const [cesta, dotaz] = name.split('?');
  const r = await fetch(`/api/${cesta}?t=${encodeURIComponent(TOKEN)}${dotaz ? '&' + dotaz : ''}`,
    body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok || d.error) throw new Error(d.error || 'Aladin neodpověděl.');
  return d;
}

let hlaskaCas = 0;
function hlaska(text, chyba) {
  clearTimeout(hlaskaCas);
  $('hlaska').textContent = text || '';
  $('hlaska').hidden = !text;
  $('hlaska').classList.toggle('chyba', !!chyba);
  if (text) hlaskaCas = setTimeout(() => hlaska(''), chyba ? 9000 : 4000);
}

/* ── vzhled ────────────────────────────────────────────────────────────── */
const BARVY = {PINK: '--pink', BG_SIDEBAR: '--bg-sidebar', BG_CARD: '--bg-card', FG: '--fg', FG_BRIGHT: '--fg-bright', DIM: '--dim',
  GREEN: '--green', RED: '--red', CARD_HOVER: '--card-hover', BORDER: '--border', CLOUD: '--cloud', FIRMA: '--firma'};
const systemTmavy = matchMedia('(prefers-color-scheme: dark)');
function obarvi() {
  if (!STATE) return;
  const theme = (STATE.config || {}).theme;
  const tmavy = theme ? theme === 'dark' : systemTmavy.matches;
  const motiv = STATE.motiv && STATE.motiv.barvy && STATE.motiv.barvy[tmavy ? 'dark' : 'light'];
  const p = {...((STATE.palette || {})[tmavy ? 'dark' : 'light'] || {}), ...(motiv || {})};
  const st = document.documentElement.style;
  for (const [klic, jmeno] of Object.entries(BARVY)) if (p[klic]) st.setProperty(jmeno, p[klic]);
  st.setProperty('--prohlizec', tmavy ? '#f2c230' : '#c99700');
  st.setProperty('--kontrast', tmavy ? '#ffffff' : '#000000');
  st.setProperty('--kontrast-na', tmavy ? '#000000' : '#ffffff');
  st.colorScheme = tmavy ? 'dark' : 'light';
  document.documentElement.dataset.theme = tmavy ? 'dark' : 'light';
}
async function nactiVzhled() {
  try { STATE = await api('state'); obarvi(); zamkni(); } catch (_) { /* zkusí se po připojení */ }
}
systemTmavy.addEventListener('change', obarvi);

/* Bez přihlášení k serveru jen tlačítko do okna s přihlášením (hub/account.py, zamceno). */
const zamceno = () => !!(STATE && STATE.config && STATE.config.zamceno);
function zamkni() {
  $('prihlas').hidden = !zamceno();
  $('pole').hidden = $('chaty').hidden = zamceno();
}
$('prihlasit').onclick = () => ukaz('');

/* ── seznam ────────────────────────────────────────────────────────────── */
let mistni = [];
let otisk = '';
let nakresleno = '';
let nacitam = null;
function nactiChaty() {
  if (zamceno()) return Promise.resolve();
  nacitam = nacitam || (async () => {
    const nic = () => null;
    const [chaty, zrc, rel, bezi] = await Promise.all([api('chats' + (otisk ? '?h=' + otisk : '')), api('zrcadlo').catch(nic),
      STATE && STATE.config && STATE.config.gw_logged_in ? api('relace').catch(nic) : null, api('maskot-stav').catch(nic)]);
    otisk = chaty.h || '';
    if (!chaty.same) mistni = chaty.chats || [];
    if (zrc) ZRCADLO = zrc;
    if (rel) RELACE = {moje: rel.moje || []};
    kresli(slucZrcadlo(mistni.map((c) => ({...c}))), new Map(((bezi && bezi.taby) || []).map((t) => [t.id, t])));
  })().catch(() => {
    if (!nakresleno) prazdno('Aladin zatím neodpovídá.');
  }).finally(() => { nacitam = null; });
  return nacitam;
}
function prazdno(text) {
  const p = document.createElement('p');
  p.className = 'prazdno';
  p.textContent = text;
  $('chaty').replaceChildren(p);
}
function kresli(vse, taby) {
  const chaty = vse.filter((c) => !c.archiv || c.tab).sort((a, b) => b.updated - a.updated).slice(0, NEJVIC).map((c) => {
    const t = c.tab && taby.get(c.tab);
    return {id: c.id, druh: druhChatu(c), titulek: c.title || 'Nový chat', cas: c.updated, nahled: chatNahled(c),
            stav: t && t.pracuje ? 'Aladin píše…' : '', bezHvezdy: true};
  });
  // Překresluje se jen při změně, ať řádek nezmizí pod myší. Den je v podpisu kvůli „Včera“.
  const podpis = JSON.stringify([new Date().toDateString(), chaty]);
  if (podpis === nakresleno) return;
  nakresleno = podpis;
  if (!chaty.length) { prazdno('Zatím žádné chaty. Napiš první zprávu nahoře.'); return; }
  const kde = $('chaty').scrollTop;
  $('chaty').replaceChildren(...chaty.map((c) => {
    const r = chatRadek(c);
    r.title = c.titulek;
    r.onclick = () => ukaz(c.id);
    return r;
  }));
  $('chaty').scrollTop = kde;
}
async function ukaz(chat) {
  try {
    const r = await api('widget-ukaz', {chat: chat || ''});
    if (!r.ok) hlaska('Okno Aladina se nepodařilo otevřít.', true);
  } catch (e) { hlaska(e.message, true); }
}

/* ── nový chat ─────────────────────────────────────────────────────────── */
/* Vlastní krátké spojení: kdo chat otevře, dostává jeho terminál — widget ho nechce. */
function novyChat(prompt) {
  return new Promise((ok, chyba) => {
    const ws = new WebSocket(`ws://${location.host}/ws?t=${encodeURIComponent(TOKEN)}`);
    const konec = (fn, v) => { clearTimeout(cas); ws.onclose = null; ws.close(); fn(v); };
    const cas = setTimeout(() => konec(chyba, new Error('Aladin neodpověděl. Zkus to znovu.')), 30000);
    ws.onopen = () => {
      ws.send(JSON.stringify({t: 'hello', widget: true}));
      ws.send(JSON.stringify({t: 'open', ref: 1, kind: 'project', path: (STATE && STATE.home) || '', title: prompt.slice(0, 40),
        agent: (STATE && STATE.default_agent) || 'claude', prompt, cols: 120, rows: 32}));
    };
    ws.onmessage = (ev) => {
      const m = typeof ev.data === 'string' ? JSON.parse(ev.data) : {};
      if (m.t === 'opened') konec(ok, m);
      else if (m.t === 'error') konec(chyba, new Error(m.d || 'Chat se nepodařilo otevřít.'));
    };
    ws.onclose = () => konec(chyba, new Error('Aladin neodpověděl. Zkus to znovu.'));
  });
}
let posilam = false;
function velikost() {
  const t = $('text');
  t.style.height = '30px';
  t.style.height = Math.min(140, t.scrollHeight) + 'px';
  $('odeslat').disabled = posilam || !t.value.trim();
}
$('text').oninput = velikost;
$('text').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('pole').requestSubmit(); }
};
$('pole').onsubmit = async (e) => {
  e.preventDefault();
  const prompt = $('text').value.trim();
  if (!prompt || posilam) return;
  posilam = true;
  velikost();
  try {
    const r = await HubPovely.zkus(api, prompt);       // „ztlum“, „minutka na 10 minut“ — hned, bez chatu
    if (r) {
      $('text').value = '';
      hlaska(r.zprava);
      posilam = false;
      return velikost();
    }
    hlaska('Zakládám chat…');
    await novyChat(prompt);
    $('text').value = '';
    hlaska('Aladin na tom pracuje. Chat najdeš v seznamu.');
    for (const za of [1500, 5000]) setTimeout(nactiChaty, za);
  } catch (err) { hlaska(err.message, true); }
  posilam = false;
  velikost();
};

/* ── hlavička ──────────────────────────────────────────────────────────── */
$('otevrit').onclick = () => ukaz('');
$('zavrit').onclick = () => api('config', {widget: false}).catch((e) => hlaska(e.message, true));
if (window.hubApp && hubApp.widgetPripnout) {
  const stav = (on) => { $('pripnout').classList.toggle('on', on); $('pripnout').setAttribute('aria-pressed', on); };
  $('pripnout').hidden = false;
  $('pripnout').onclick = async () => stav(await hubApp.widgetPripnout(!$('pripnout').classList.contains('on')));
  hubApp.widgetPripnout().then(stav);
}

/* ── spojení ───────────────────────────────────────────────────────────── */
/* Drží hub naživu i bez hlavního okna a říká, kdy je co nového. */
let brzy = 0;
function pripoj() {
  const ws = new WebSocket(`ws://${location.host}/ws?t=${encodeURIComponent(TOKEN)}`);
  ws.onopen = () => { ws.send(JSON.stringify({t: 'hello', widget: true})); nactiVzhled().then(nactiChaty); };
  ws.onmessage = (ev) => {
    if (typeof ev.data !== 'string') return;
    const m = JSON.parse(ev.data);
    if (m.t === 'widget-zavri') window.close();
    else if (m.t === 'widget-vzhled') nactiVzhled();
    else if (m.t === 'prihlaseni') nactiVzhled().then(nactiChaty);
    else if (m.t === 'pripominka') hlaska(m.titulek + ': ' + m.text);
    else if (m.t === 'okno-jdi' && /^http:\/\/127\.0\.0\.1:\d+\//.test(m.url || '')) {
      const u = new URL(m.url);
      u.pathname = '/widget';
      location.replace(u.href);
    } else if (['tab-opened', 'tab-closed', 'tab-renamed', 'prepis', 'exit'].includes(m.t)) {
      clearTimeout(brzy);
      brzy = setTimeout(nactiChaty, 700);
    }
  };
  ws.onclose = () => setTimeout(pripoj, 1500);
}
pripoj();
setInterval(nactiChaty, 15000);
