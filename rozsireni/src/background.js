/* Aladin — background script.
 *
 * Opens the panel the way each browser can:
 *   Chrome, Edge           side panel (chrome.sidePanel)
 *   Firefox                sidebar (browser.sidebarAction)
 *   Opera                  sidebar from the manifest; the toolbar button opens
 *                          a small window as a fallback
 *   Safari                 popup (manifest default_popup, nothing to do here)
 *
 * The right-click menu "Zeptat se Aladina" stores what was clicked (selection or
 * page) for the panel and opens it. */
const B = globalThis.browser ?? globalThis.chrome;

const sidePanel = globalThis.chrome && chrome.sidePanel;
const sidebar = globalThis.browser && browser.sidebarAction;

if (sidePanel && sidePanel.setPanelBehavior) {
  sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {});
}

async function otevritOkno(tab) {
  // A small window next to the page, for browsers without a side panel API.
  const url = B.runtime.getURL('panel.html') + '?okno=1' + (tab && tab.windowId ? '&w=' + tab.windowId : '');
  await B.windows.create({url, type: 'popup', width: 440, height: 760});
}

async function otevrit(tab) {
  if (sidePanel && sidePanel.open && tab) {
    try { await sidePanel.open({windowId: tab.windowId}); return; } catch (_) { /* fallback below */ }
  }
  if (sidebar && sidebar.open) {
    try { await sidebar.open(); return; } catch (_) { /* fallback below */ }
  }
  await otevritOkno(tab);
}

// Chrome/Edge open the side panel by themselves (setPanelBehavior). Safari has
// a popup. Firefox toggles the sidebar; Opera (and anything else) gets a window.
if (!(sidePanel && sidePanel.setPanelBehavior) && B.action && B.action.onClicked) {
  B.action.onClicked.addListener((tab) => {
    if (sidebar && sidebar.toggle) { sidebar.toggle(); return; }
    otevritOkno(tab);
  });
}

function menu() {
  if (!B.contextMenus) return;
  B.contextMenus.removeAll(() => {
    B.contextMenus.create({id: 'aladin-vyber', title: 'Zeptat se Aladina na „%s“', contexts: ['selection']});
    B.contextMenus.create({id: 'aladin-stranka', title: 'Zeptat se Aladina na tuhle stránku', contexts: ['page']});
  });
}
B.runtime.onInstalled.addListener(menu);
if (B.runtime.onStartup) B.runtime.onStartup.addListener(menu);

if (B.contextMenus) {
  B.contextMenus.onClicked.addListener((info, tab) => {
    // Opening the panel must happen right inside the click (user gesture).
    const ceka = {cas: Date.now(), vyber: info.selectionText || '', tabId: tab ? tab.id : 0};
    otevrit(tab);
    B.storage.local.set({ceka});
  });
}

// ── Živé sledování ───────────────────────────────────────────────────────────
// Content script (sledovac.js) posílá, co člověk na kartě dělá; tady se to
// doplní o karty a adresy a po dávkách odešle serveru (/gw/prohlizec/aktivita),
// odkud to čte Claude (`prohlizec_aktivita`). Jen když je v panelu zapnuté
// „Aladin vidí živě, co dělám“, nebo „Nahrávat práci“ (pak se události ukládají
// do prostoru přes /gw/prostor/volani → stranka_zaznam); banky, platby
// a anonymní okna se vynechávají.
const CITLIVE = /(^|\.)(airbank|csob|kb|moneta|fio|rb|raiffeisen|unicredit|mbank|creditas|equa|revolut|wise|paypal|gopay|stripe|comgate|thepay|gpwebpay|adyen|paysafe|trustpay|twisto|skippay)\.|ibanking|internetbanking|bankovnictvi|3dsecure|3ds\./i;
const SL = {fronta: [], vidim: {}, timer: 0, zapnuto: false, sleduj: false, nahravam: false, kdyKarta: 0, zaznam: []};
const ZAZNAM_MAX = 3000;      // co se nepovedlo odeslat (offline), čeká na příště

function slOk(tab) {
  if (!tab || tab.incognito || !/^https?:/i.test(tab.url || '')) return false;
  try { return !CITLIVE.test(new URL(tab.url).hostname); } catch (_) { return false; }
}

async function slNastaveni() {
  const d = await B.storage.local.get(['sleduj', 'nahravam', 'ucty', 'aktivni', 'prohlizecId']);
  const base = d.aktivni && d.ucty && d.ucty[d.aktivni] ? d.aktivni : Object.keys(d.ucty || {})[0];
  SL.sleduj = d.sleduj === true && !!base;
  SL.nahravam = d.nahravam === true && !!base;
  SL.zapnuto = SL.sleduj || SL.nahravam;
  return {base, token: base ? d.ucty[base].token : '', id: d.prohlizecId || ''};
}

function slPlanuj() {
  if (SL.timer) return;
  SL.timer = setTimeout(slPosli, 1500);
}

async function slPosli() {
  SL.timer = 0;
  const udalosti = SL.fronta.splice(0, 200);
  const vidim = Object.values(SL.vidim);
  SL.vidim = {};
  const n = await slNastaveni();
  if (!SL.zapnuto || !n.token) return;
  const hlavicky = {'Content-Type': 'application/json', Authorization: 'Bearer ' + n.token};
  if (SL.sleduj && (udalosti.length || vidim.length)) {
    try {
      const res = await fetch(n.base + '/gw/prohlizec/aktivita', {method: 'POST', credentials: 'omit', headers: hlavicky,
        body: JSON.stringify({prohlizec: {id: n.id, name: 'prohlížeč'}, udalosti, vidim})});
      if (res.status === 401) await B.storage.local.set({sleduj: false, nahravam: false});   // odhlášený → vypnout
    } catch (_) { /* offline — příště */ }
  }
  // Nahrávání práce: události (bez textu obrazovky) se ukládají do prostoru na disk.
  if (SL.nahravam) {
    SL.zaznam.push(...udalosti);
    if (SL.zaznam.length > ZAZNAM_MAX) SL.zaznam = SL.zaznam.slice(-ZAZNAM_MAX);
    if (!SL.zaznam.length) return;
    const davka = SL.zaznam.splice(0, 300);
    try {
      const res = await fetch(n.base + '/gw/prostor/volani', {method: 'POST', credentials: 'omit', headers: hlavicky,
        body: JSON.stringify({tool: 'stranka_zaznam', args: {udalosti: davka}})});
      if (res.status === 401) { await B.storage.local.set({sleduj: false, nahravam: false}); return; }
      if (!res.ok) throw new Error(String(res.status));
      if (SL.zaznam.length) slPlanuj();
    } catch (_) {
      SL.zaznam.unshift(...davka);           // offline — zkusí se s další dávkou
    }
  }
}

async function slPridej(typ, co, tab) {
  if (!SL.zapnuto || !slOk(tab)) return;
  SL.fronta.push({t: Date.now(), typ, co, url: (tab.url || '').slice(0, 300), title: (tab.title || '').slice(0, 120), karta: tab.id});
  slPlanuj();
}

B.runtime.onMessage.addListener((m, odesilatel) => {
  if (!m || m.aladin !== 'sledovani' || !odesilatel || !odesilatel.tab) return;
  const tab = odesilatel.tab;
  if (!SL.zapnuto || !slOk(tab)) return;
  for (const e of m.udalosti || []) SL.fronta.push(Object.assign({}, e, {karta: tab.id}));
  if (m.vidim) SL.vidim[tab.id] = Object.assign({}, m.vidim, {karta: tab.id});
  slPlanuj();
});

if (B.tabs) {
  B.tabs.onActivated.addListener(async (i) => {
    await slNastaveni();
    try { const t = await B.tabs.get(i.tabId); slPridej('karta', 'přepnul na kartu „' + (t.title || t.url || '') + '“', t); } catch (_) { /* zavřená */ }
  });
  B.tabs.onUpdated.addListener((id, zmena, t) => {
    if (zmena.status === 'complete' && SL.zapnuto) slPridej('adresa', 'otevřel stránku „' + (t.title || '') + '“ (' + (t.url || '').slice(0, 200) + ')', t);
  });
}
B.storage.onChanged.addListener((z) => { if (z.sleduj || z.nahravam || z.ucty || z.aktivni) slNastaveni(); });
slNastaveni();
