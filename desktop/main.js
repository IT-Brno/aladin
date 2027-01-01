/* Aladin — okno jako samostatná aplikace.
 *
 * Hub je lokální webová appka. Dosud ji držel v okně Chromu (--app), takže
 * v liště svítilo „Chrome", menu bylo chromí a Nové okno otevřelo prázdný
 * Chrome. Tahle appka (Electron, stejné jádro i stejné UI) dělá to, co VS Code:
 * vlastní jméno, vlastní menu a Cmd/Ctrl+N otevře další okno hubu.
 *
 * Hub sám se nemění: spustí se nainstalovaný (~/.claude/claude-hub.py) s
 * přepínačem --vlastni-okno, který jen vypíše adresu a žije, dokud je otevřená
 * aspoň jedna stránka. Okna sdílejí tytéž taby (server to umí), každé má jiný
 * aktivní.
 *
 * Starší hub přepínač nezná: pak běží s --no-browser a ukončí ho tahle appka.
 *
 * Hub od 2.78 appku instaluje sám (hub/appka.py) a okno otevírá v ní:
 * spustí ji s --hub-url=<adresa> a appka se jen připojí, nic nespouští.
 *
 * Proměnné pro zkoušky: HUB_LAUNCHER (cesta ke claude-hub.py), HUB_PYTHON,
 * HUB_ARGS (např. --test), HUB_DESKTOP_TEST.
 */
'use strict';

const { app, BrowserWindow, Menu, shell, session, dialog, nativeTheme, ipcMain, screen, WebContentsView } = require('electron');
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const TEST = !!process.env.HUB_DESKTOP_TEST;
const IS_WIN = process.platform === 'win32';
const IS_MAC = process.platform === 'darwin';
const RELEASES = 'https://github.com/IT-Brno/aladin/releases/latest';
const HUB_URL = /^http:\/\/127\.0\.0\.1:\d+(\/|$)/;

/* Widget na ploše (hub/widget.py): okno bez rámečku na stránce /widget. Hlavní
   okna se od něj musí odlišit — klik na ikonku Aladina nesmí „ukázat“ widget. */
const hlavniOkna = () => BrowserWindow.getAllWindows().filter((w) => !w.isDestroyed() && !w.__widget);
const oknoWidgetu = () => BrowserWindow.getAllWindows().find((w) => !w.isDestroyed() && w.__widget) || null;
const naWidget = (url) => { const u = new URL(url); u.pathname = '/widget'; return u.href; };
const zWidgetu = (url) => { const u = new URL(url); if (u.pathname === '/widget') u.pathname = '/'; return u.href; };

const claudeDir = () => process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');

/* Ikona okna: z nainstalovaného hubu (~/.claude/hub/static) — mění se spolu
   s hubem, takže nová ikona nečeká na novou verzi appky. Zabalená appka
   assets/ z repa nemá (v1.1.1 tak ukazovala loďku zapečenou při sestavení);
   ve vývoji se vezme z repa, nakonec ta přibalená k appce. */
function ikonaAppky() {
  const kandidati = [path.join(claudeDir(), 'hub', 'static', 'icon-512.png'),
                     path.join(__dirname, '..', 'assets', 'claude-code.png'),
                     path.join(process.resourcesPath || '', 'icon.png')];
  return kandidati.find((p) => { try { return fs.statSync(p).isFile(); } catch (_) { return false; } }) || '';
}
const readJson = (p) => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (_) { return null; } };
// Adresa hubu z příkazové řádky (hub/appka.py → --hub-url=…): hub už běží
// a okno má jít rovnou k němu.
const adresaZArgv = (argv) => {
  const a = (argv || []).find((x) => String(x).startsWith('--hub-url='));
  const u = a ? String(a).slice('--hub-url='.length) : '';
  return HUB_URL.test(u) ? u : '';
};

let hubProc = null;        // hub, který jsme spustili my
let hubSam = true;         // ukončí se hub sám (--vlastni-okno), nebo ho zavřeme my
let hubUrl = '';           // poslední známá adresa
let starting = null;       // běžící start (ať se nespustí dvakrát)
const externalOpened = []; // jen pro zkoušky
const hlasky = [];         // jen pro zkoušky: dialogy se nezobrazují, jen zapíšou

function dialogOkno(opts) {
  const { volbaVZkousce, ...o } = opts;      // volbaVZkousce = co zvolit ve zkoušce
  if (TEST) { hlasky.push(o.message); return volbaVZkousce ?? o.cancelId ?? 0; }
  const win = BrowserWindow.getFocusedWindow();
  return win ? dialog.showMessageBoxSync(win, o) : dialog.showMessageBoxSync(o);
}

/* ── hub ───────────────────────────────────────────────────────────────── */

function dotaz(url, ms = 2000) {
  return new Promise((resolve) => {
    try {
      const req = http.get(url, { timeout: ms }, (res) => { res.resume(); resolve(true); });
      req.on('timeout', () => { req.destroy(); resolve(false); });
      req.on('error', () => resolve(false));
    } catch (_) { resolve(false); }
  });
}

function pidZije(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

/* Už běžící hub (spuštěný z jiného okna, nebo z minula) — jen se k němu
 * připojíme: druhá instance nad týmiž chaty by si přepisovala konverzace. */
async function bezici(trpelive = false) {
  const d = readJson(path.join(claudeDir(), 'hub-bezi.json'));
  if (!d || !d.url || !HUB_URL.test(d.url) || !pidZije(Number(d.pid))) return '';
  // Hub, který zrovna startuje (Windows, antivir), neodpoví do 2 s — proces ale
  // žije. Dřív se pak spustil druhý hub a otevřela se dvě okna (Adam, 6. 11. 2026).
  const konec = Date.now() + (trpelive ? 20000 : 0);
  do {
    if (await dotaz(d.url)) return d.url;
    if (!pidZije(Number(d.pid))) return '';
    if (Date.now() < konec) await new Promise((r) => setTimeout(r, 500));
  } while (Date.now() < konec);
  return '';
}

/* Adresa od hubu (--hub-url): hub běží, jen může chvíli neodpovídat. */
async function pockejNa(url, ms = 20000) {
  const konec = Date.now() + ms;
  do {
    if (await dotaz(url)) return true;
    if (Date.now() < konec) await new Promise((r) => setTimeout(r, 500));
  } while (Date.now() < konec);
  return false;
}

/* Starší hub (před 2.57.23) značku hub-bezi.json nepíše. Běží-li z téže
 * instalace, nesmí se spustit druhý — přepisovaly by si konverzace. Pozná se
 * z procesů (Mac, Linux); na Windows starší hub bez značky nebývá. */
function hubBezZnacky(launcher) {
  if (IS_WIN) return false;
  const r = spawnSync('ps', ['-axo', 'command='], { encoding: 'utf8' });
  return String(r.stdout || '').split('\n').some((l) =>
    l.includes(launcher) && !/--(test|doctor|setup)\b/.test(l));
}

function najdiPython() {
  const dir = claudeDir();
  const bundled = IS_WIN ? path.join(dir, 'runtime', 'python', 'python.exe')
    : path.join(dir, 'runtime', 'python', 'bin', 'python3');
  const kandidati = [
    process.env.HUB_PYTHON && { cmd: process.env.HUB_PYTHON, args: [] },
    { cmd: bundled, args: [] },
    ...(IS_WIN ? [{ cmd: 'python', args: [] }, { cmd: 'py', args: ['-3'] }]
      : [{ cmd: 'python3', args: [] }, { cmd: 'python', args: [] }]),
  ].filter(Boolean);
  for (const k of kandidati) {
    if (path.isAbsolute(k.cmd) && !fs.existsSync(k.cmd)) continue;
    const r = spawnSync(k.cmd, [...k.args, '--version'], { windowsHide: true, timeout: 8000 });
    if (r.status === 0) return k;
  }
  return null;
}

function nenainstalovano(text) {
  const volba = dialogOkno({
    type: 'info', title: 'Aladin',
    message: 'Aladin ještě není nainstalovaný.',
    detail: text, buttons: ['Stáhnout instalaci', 'Zavřít'], defaultId: 0, cancelId: 1,
  });
  if (volba === 0) shell.openExternal(RELEASES);
}

function spustHub() {
  const launcher = process.env.HUB_LAUNCHER || path.join(claudeDir(), 'claude-hub.py');
  if (!fs.existsSync(launcher)) {
    nenainstalovano(`Nenašel jsem ${launcher}. Nainstaluj hub (stránka vydání) a spusť tuhle appku znovu.`);
    return Promise.reject(new Error('hub není nainstalovaný'));
  }
  if (hubBezZnacky(launcher)) {
    // „Spustit i tak" pro případ, že proces jen zůstal viset bez okna.
    const volba = dialogOkno({
      type: 'warning', title: 'Aladin',
      message: 'Hub už běží v jiném okně.',
      detail: 'Je to starší verze, ke které se tahle appka neumí připojit. Zavři okno hubu '
        + '(v Chromu) a spusť appku znovu — dvě instance nad stejnými chaty by si přepisovaly konverzace.',
      buttons: ['Zavřít', 'Spustit i tak'], defaultId: 0, cancelId: 0,
    });
    if (volba !== 1) return Promise.reject(new Error('hub běží bez značky'));
  }
  const py = najdiPython();
  if (!py) {
    nenainstalovano('Na tomhle počítači chybí Python 3, na kterém hub běží. Instalace ho přinese s sebou.');
    return Promise.reject(new Error('chybí Python'));
  }
  // Výstup jde do souboru, ne do roury: hub tak přežije zavření téhle appky
  // (končí sám, když se mu zavřou stránky) a nikdy nenarazí na zavřenou rouru.
  // Na Windows ne odpojený: dítě tam konec rodiče přežije i tak a v odpojeném
  // procesu (bez konzole) ConPTY terminál nevytvoří (pywinpty panikaří).
  fs.mkdirSync(app.getPath('userData'), { recursive: true });
  const logFile = path.join(app.getPath('userData'), 'hub-vystup.log');
  const fd = fs.openSync(logFile, 'w');
  // --vlastni-okno umí hub od verze, která ho přinesla; starší dostane
  // --no-browser (adresu vypíše stejně, jen se neukončí sám — zavřeme ho my).
  let umi = false;
  try { umi = fs.readFileSync(launcher, 'utf8').includes('--vlastni-okno'); } catch (_) { /* ne */ }
  hubSam = umi;
  const args = [...py.args, launcher, umi ? '--vlastni-okno' : '--no-browser',
    ...(process.env.HUB_ARGS || '').split(/\s+/).filter(Boolean)];
  // Windows: pythonw.exe, ne python.exe. Konzolový proces se zděděným výstupem do
  // souboru dostane okno konzole a Windows Terminal (výchozí terminál na Windows 11)
  // ho neumí skrýt — vedle appky pak viselo okno terminálu, a kdo ho zavřel,
  // zavřel i hub. Hub si konzoli bez okna založí sám (claude-hub.py).
  let cmd = py.cmd;
  if (IS_WIN && umi && /python\.exe$/i.test(cmd)) {
    const w = cmd.replace(/python\.exe$/i, 'pythonw.exe');
    if (fs.existsSync(w)) cmd = w;
  }
  const proc = spawn(cmd, args, {
    cwd: os.homedir(), detached: !IS_WIN, windowsHide: true,
    stdio: ['ignore', fd, fd], env: process.env,
  });
  proc.unref();
  hubProc = proc;
  proc.on('exit', () => {
    if (hubProc === proc) hubProc = null;
    // Po aktualizaci hub předá okna nové instanci a sám skončí — to je v pořádku.
    if (BrowserWindow.getAllWindows().length === 0) app.quit();
  });
  return new Promise((resolve, reject) => {
    const start = Date.now();
    const timer = setInterval(() => {
      let text = '';
      try { text = fs.readFileSync(logFile, 'utf8'); } catch (_) { /* ještě nic */ }
      const m = text.match(/^http:\/\/127\.0\.0\.1:\d+\/\S*/m);
      if (m) { clearInterval(timer); resolve(m[0]); return; }
      if (hubProc !== proc) {
        clearInterval(timer);
        reject(new Error('Hub skončil dřív, než naběhl.\n\n' + text.slice(-800)));
      } else if (Date.now() - start > 90000) {
        clearInterval(timer);
        reject(new Error('Hub do 90 s nenaběhl.\n\n' + text.slice(-800)));
      }
    }, 150);
  });
}

/* Adresa běžícího hubu; když žádný neběží, spustí ho. */
function zajistiHub() {
  if (starting) return starting;
  starting = (async () => {
    // Adresa, na které okna právě jsou: po aktualizaci hub přejde na nový port
    // a okna se přepnou sama (okno-jdi) — nové okno musí jít tam, ne na starý.
    const okna = BrowserWindow.getAllWindows().map((w) => w.webContents.getURL())
      .filter((u) => HUB_URL.test(u)).map(zWidgetu);
    for (const u of [...okna, hubUrl].filter(Boolean)) {
      if (await dotaz(u)) return (hubUrl = u);
    }
    const url = await bezici(true);
    if (url) return (hubUrl = url);
    return (hubUrl = await spustHub());
  })().finally(() => { starting = null; });
  return starting;
}

/* ── okna ──────────────────────────────────────────────────────────────── */

function duveryhodne(url) {
  if (HUB_URL.test(url)) return true;
  // Prostor na serveru (brána): okno z hubu přejde na adresu serveru z nastavení.
  // Od 2.118 jich může být víc (Nastavení → Účet → Servery): okno smí na každý
  // uložený, ne jen na aktivní — jinak se druhý server (nebo sdílený chat na
  // něm) otevřel v prohlížeči místo v appce.
  const cfg = readJson(path.join(claudeDir(), 'hub-config.json')) || {};
  const servery = [cfg.gw_server, ...(Array.isArray(cfg.gw_servers) ? cfg.gw_servers.map((s) => s && s.server) : [])];
  let origin = '';
  try { origin = new URL(url).origin; } catch (_) { return false; }
  return servery.some((s) => {
    try { return !!s && new URL(s).origin === origin; } catch (_) { return false; }
  });
}

function ven(url) {
  if (!/^(https?|mailto):/i.test(url)) return;
  if (TEST) { externalOpened.push(url); return; }
  shell.openExternal(url);
}

function boundsFile() { return path.join(app.getPath('userData'), 'okno.json'); }

function noveOkno(url) {
  const saved = readJson(boundsFile()) || {};
  const okna = hlavniOkna();
  const focus = okna.find((w) => w.isFocused()) || okna[okna.length - 1];
  const opts = { width: saved.width || 1400, height: saved.height || 900 };
  if (focus) {                       // další okno kousek vedle (jako VS Code)
    const b = focus.getBounds();
    Object.assign(opts, { x: b.x + 28, y: b.y + 28, width: b.width, height: b.height });
  } else if (Number.isInteger(saved.x) && Number.isInteger(saved.y)) {
    Object.assign(opts, { x: saved.x, y: saved.y });
  }
  const icon = ikonaAppky();
  const win = new BrowserWindow({
    ...opts, minWidth: 720, minHeight: 480, title: 'Aladin',
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#0d0f12' : '#ffffff',
    ...(icon ? { icon } : {}),
    // Menu kreslí hub v liště (window.hubApp) — nativní lišta je schovaná a Alt
    // ji ukáže. Starší hub, který menu nekreslí, ji dostane zpátky (níž).
    autoHideMenuBar: !IS_MAC,
    // Okno na pozadí nebo zakryté nesmí brzdit časovače: dotaz od Clauda
    // (karta, svítící tab, upozornění) by jinak naskočil až po návratu.
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false,
      backgroundThrottling: false,
      preload: path.join(__dirname, 'preload.cjs') },
  });
  // Nová stránka (i Znovu načíst, přechod na novou instanci hubu) menu kreslí
  // znovu. Nulovat se musí při potvrzení navigace, ne až po načtení — to už
  // stránka menu dávno nahlásila a lišta by se po 4 s vrátila (dvě menu).
  win.webContents.on('did-navigate', () => { win.__menuVListe = false; });
  win.webContents.on('did-finish-load', () => {
    setTimeout(() => {
      if (!win.isDestroyed() && !win.__menuVListe && !IS_MAC) {
        win.setAutoHideMenuBar(false);
        win.setMenuBarVisibility(true);
      }
    }, 4000);
  });
  win.webContents.setWindowOpenHandler(({ url: u }) => { ven(u); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, u) => { if (!duveryhodne(u)) { e.preventDefault(); ven(u); } });
  win.webContents.on('render-process-gone', () => { try { win.reload(); } catch (_) { /* okno už není */ } });
  // Server neodpověděl: chybová stránka má být vidět hned, ne až po KRYT_MS.
  win.webContents.on('did-fail-load', (_e, kod, _p, _u, hlavni) => { if (hlavni && kod !== -3) sundejKryt(win); });
  // Přihlašovací stránka serveru nebo starší hub se sám neozve (`appka:hotovo`).
  win.webContents.on('did-finish-load', () => {
    if (!win.__kryt) return;
    win.webContents.executeJavaScript('!!(window.HubServer && HubServer.poNacteni)')
      .then((ozveSe) => { if (!ozveSe) sundejKryt(win); }, () => sundejKryt(win));
  });
  // Hub se před zavřením ptá (beforeunload), když by se utnula rozdělaná práce.
  // Chrome na to ukáže dialog, Electron zavření bez ptaní zablokuje — okno by
  // nešlo zavřít a Cmd+Q by nic neudělalo. Zeptáme se tedy sami.
  win.webContents.on('will-prevent-unload', (e) => {
    // Platí pro zavření okna i pro Znovu načíst — proto obecně „odejít".
    const volba = dialogOkno({
      type: 'question', title: 'Aladin', buttons: ['Odejít', 'Zůstat'], defaultId: 1, cancelId: 1,
      message: 'Claude ještě pracuje. Opravdu odejít?',
      detail: 'Rozdělaná práce v tabech se přeruší.',
      volbaVZkousce: 0,
    });
    if (volba === 0) e.preventDefault();      // = beforeunload nebrat v úvahu, odejít
  });
  let t = null;
  const uloz = () => {
    clearTimeout(t);
    t = setTimeout(() => {
      if (win.isDestroyed() || win.isMaximized() || win.isFullScreen()) return;
      try { fs.writeFileSync(boundsFile(), JSON.stringify({ ...win.getBounds(), max: false })); } catch (_) { /* nevadí */ }
    }, 400);
  };
  win.on('resize', uloz);
  win.on('move', uloz);
  // Přes celou obrazovku (maximalizované) je výchozí — Jura, 6. 11. 2026. Kdo okno
  // zmenší, tomu se to pamatuje (max: false) a příště se otevře v jeho velikosti.
  win.on('maximize', () => {
    try { fs.writeFileSync(boundsFile(), JSON.stringify({ ...(readJson(boundsFile()) || {}), max: true })); } catch (_) { /* nevadí */ }
  });
  if (!focus && saved.max !== false) win.maximize();
  win.loadURL(url);
  return win;
}

/* Widget: malé okno na ploše, bez rámečku a bez položky v liště. Pod ostatními okny
   ho nedrží žádný systém stejně, takže je to obyčejné okno na všech plochách; kdo ho
   chce mít pořád na očích, připne ho špendlíkem nad ostatní. */
function widgetFile() { return path.join(app.getPath('userData'), 'widget.json'); }

async function otevriWidget(primo = '') {
  let url;
  try { url = primo && (await pockejNa(primo)) ? (hubUrl = primo) : await zajistiHub(); } catch (_) {
    if (BrowserWindow.getAllWindows().length === 0) app.quit();
    return null;
  }
  const uz = oknoWidgetu();
  if (uz) {
    if (klic(uz.webContents.getURL()) !== klic(url)) uz.loadURL(naWidget(url));
    uz.showInactive();
    return uz;
  }
  const saved = readJson(widgetFile()) || {};
  const plocha = screen.getPrimaryDisplay().workArea;
  const b = { width: saved.width || 360, height: saved.height || Math.min(560, plocha.height - 48) };
  b.x = Number.isInteger(saved.x) ? saved.x : plocha.x + plocha.width - b.width - 24;
  b.y = Number.isInteger(saved.y) ? saved.y : plocha.y + 24;
  // Odpojený monitor: okno se nesmí otevřít mimo obrazovku.
  const a = screen.getDisplayMatching(b).workArea;
  b.x = Math.max(a.x, Math.min(b.x, a.x + a.width - b.width));
  b.y = Math.max(a.y, Math.min(b.y, a.y + a.height - b.height));
  const icon = ikonaAppky();
  const win = new BrowserWindow({
    ...b, minWidth: 280, minHeight: 220, title: 'Aladin – widget', show: false,
    frame: false, skipTaskbar: true, maximizable: false, minimizable: false, fullscreenable: false,
    // Rohy zaoblí Windows i Mac samy, na Linuxu je kreslí stránka.
    transparent: process.platform === 'linux', hasShadow: true,
    ...(process.platform === 'linux' ? {} : { backgroundColor: nativeTheme.shouldUseDarkColors ? '#161b22' : '#f6f8fa' }),
    alwaysOnTop: !!saved.pripnuto,
    ...(icon ? { icon } : {}),
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false,
      preload: path.join(__dirname, 'preload.cjs') },
  });
  win.__widget = true;
  if (!IS_MAC) win.removeMenu();
  try { win.setVisibleOnAllWorkspaces(true, { skipTransformProcessType: true }); } catch (_) { /* Windows nezná */ }
  win.webContents.setWindowOpenHandler(({ url: u }) => { ven(u); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, u) => { if (!HUB_URL.test(u)) { e.preventDefault(); ven(u); } });
  win.webContents.on('render-process-gone', () => { try { win.reload(); } catch (_) { /* okno už není */ } });
  let t = null;
  const uloz = () => {
    clearTimeout(t);
    t = setTimeout(() => {
      if (win.isDestroyed()) return;
      try { fs.writeFileSync(widgetFile(), JSON.stringify({ ...win.getBounds(), pripnuto: win.isAlwaysOnTop() })); } catch (_) { /* nevadí */ }
    }, 400);
  };
  win.on('resize', uloz);
  win.on('move', uloz);
  win.on('always-on-top-changed', uloz);
  // Po přihlášení nebo zapnutí se jen ukáže, psaní v jiném okně nepřeruší.
  win.once('ready-to-show', () => win.showInactive());
  win.loadURL(naWidget(url));
  return win;
}

async function otevriOkno(primo = '') {
  try {
    if (primo && (await pockejNa(primo))) return noveOkno((hubUrl = primo));
    return noveOkno(await zajistiHub());
  } catch (e) {
    if (!/není nainstalovaný|chybí Python|bez značky/.test(String(e.message))) {
      if (TEST) hlasky.push(String(e.message || e));
      else dialog.showErrorBox('Aladina se nepodařilo spustit', String(e.message || e));
    }
    if (TEST) {             // zkouška se k rychle skončené appce nestihne připojit
      try { fs.writeFileSync(path.join(app.getPath('userData'), 'hlasky.json'), JSON.stringify(hlasky)); } catch (_) { /* nic */ }
    }
    if (BrowserWindow.getAllWindows().length === 0) app.quit();
    return null;
  }
}

/* Hlídač: hub okna neodpovídá (restart po aktualizaci, nová instance naběhla
 * pomaleji, než stihl starý hub okna přepnout) → když už běží nová
 * (hub-bezi.json), okno se na ni přepne samo. */
const port = (u) => (String(u).match(/^http:\/\/127\.0\.0\.1:(\d+)/) || [])[1];
// Port i token: od 2.119 je port stálý (hub-port) a od 2.120 i token, takže po
// restartu bývá adresa stejná a okno se připojí samo. Přepnout je potřeba,
// jen když se liší port nebo token — samotný port nestačí.
const klic = (u) => {
  const m = String(u).match(/^http:\/\/127\.0\.0\.1:(\d+)\/?(?:widget)?\?(?:[^#]*&)?t=([^&#]+)/);
  return m ? m[1] + '|' + m[2] : String(port(u) || '');
};
function hlidej() {
  let bezi = false;
  setInterval(async () => {
    if (bezi) return;
    bezi = true;
    try {
      for (const win of BrowserWindow.getAllWindows()) {
        const u = win.webContents.getURL();
        if (!HUB_URL.test(u) || win.webContents.isLoading() || (await dotaz(u, 1500))) continue;
        const nova = await bezici();
        if (nova && klic(nova) !== klic(u) && !win.isDestroyed()) {
          hubUrl = nova;
          // Přechod na novou instanci není odchod (jako okno-jdi v hubu).
          await win.webContents.executeJavaScript('window.HUB_LEAVING = true').catch(() => {});
          win.loadURL(win.__widget ? naWidget(nova) : nova);
        }
      }
    } finally { bezi = false; }
  }, 2000);
}

/* ── menu ──────────────────────────────────────────────────────────────── */

function sestavMenu() {
  const edit = { label: 'Úpravy', submenu: [
    { role: 'undo', label: 'Zpět' }, { role: 'redo', label: 'Znovu' }, { type: 'separator' },
    { role: 'cut', label: 'Vyjmout' }, { role: 'copy', label: 'Kopírovat' },
    { role: 'paste', label: 'Vložit' }, { role: 'selectAll', label: 'Vybrat vše' },
  ] };
  const template = [
    ...(IS_MAC ? [{ label: app.name, submenu: [
      { role: 'about', label: 'O aplikaci Aladin' }, { type: 'separator' },
      { role: 'services' }, { type: 'separator' },
      { role: 'hide' }, { role: 'hideOthers' }, { role: 'unhide' }, { type: 'separator' },
      { role: 'quit', label: 'Ukončit Aladina' },
    ] }] : []),
    { label: 'Soubor', submenu: [
      // Na Windows a Linuxu patří Ctrl+N a Ctrl+W terminálu (historie, mazání
      // slova) — proto jako VS Code: Ctrl+Shift+N / Ctrl+Shift+W.
      { label: 'Nové okno', accelerator: IS_MAC ? 'Cmd+N' : 'Ctrl+Shift+N', click: () => { otevriOkno(); } },
      { role: 'close', label: 'Zavřít okno', accelerator: IS_MAC ? 'Cmd+W' : 'Ctrl+Shift+W' },
      ...(IS_MAC ? [] : [{ type: 'separator' }, { role: 'quit', label: 'Ukončit' }]),
    ] },
    edit,
    { label: 'Zobrazení', submenu: [
      { role: 'reload', label: 'Znovu načíst' }, { role: 'forceReload', label: 'Načíst znovu bez mezipaměti' },
      { role: 'toggleDevTools', label: 'Nástroje pro vývojáře' }, { type: 'separator' },
      // Přiblížení jde po částech okna (zoom.js): klávesy dostane stránka, ne okno.
      { label: 'Skutečná velikost', accelerator: 'CommandOrControl+0', registerAccelerator: false, click: (_i, win) => { if (win) win.webContents.executeJavaScript('window.HubZoom && HubZoom.menu(0)').catch(() => {}); } },
      { label: 'Přiblížit', accelerator: 'CommandOrControl+Plus', registerAccelerator: false, click: (_i, win) => { if (win) win.webContents.executeJavaScript('window.HubZoom && HubZoom.menu(1)').catch(() => {}); } },
      { label: 'Oddálit', accelerator: 'CommandOrControl+-', registerAccelerator: false, click: (_i, win) => { if (win) win.webContents.executeJavaScript('window.HubZoom && HubZoom.menu(-1)').catch(() => {}); } },
      { type: 'separator' },
      { role: 'togglefullscreen', label: 'Celá obrazovka' },
    ] },
    // Na Macu systémové menu Okno; jinde vlastní položky, ať jde nakreslit v liště hubu.
    IS_MAC ? { label: 'Okno', role: 'windowMenu' } : { label: 'Okno', submenu: [
      { role: 'minimize', label: 'Minimalizovat' },
      { label: 'Maximalizovat', click: (_i, win) => { if (win) { if (win.isMaximized()) win.unmaximize(); else win.maximize(); } } },
    ] },
    { label: 'Nápověda', submenu: [
      { label: 'Aladin na GitHubu', click: () => ven('https://github.com/IT-Brno/aladin') },
    ] },
  ];
  // Každá položka dostane id — podle něj ji spouští menu nakreslené v hubu.
  let n = 0;
  const ocisluj = (items) => items.forEach((i) => { if (!i.id) i.id = `m${++n}`; if (Array.isArray(i.submenu)) ocisluj(i.submenu); });
  ocisluj(template);
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

/* Menu pro stránku. Nativní menu Electronu kreslí na Linuxu a Windows
 * Chromium a jeho rozbalené položky jsou velké jako pro prst — zvenku se to
 * nastavit nedá. Hub proto menu nakreslí sám v liště (hub.js, appMenu), stejně
 * malé jako ostatní tlačítka, a nativní lišta se schová (Alt ji ukáže, zkratky
 * fungují dál). Na Macu je menu nahoře v systému, tam se nic nekreslí. */
function zkratka(item) {
  let a = item.accelerator || (typeof item.getDefaultRoleAccelerator === 'function' && item.getDefaultRoleAccelerator()) || '';
  a = String(a || '').replace(/CommandOrControl|CmdOrCtrl|Control/g, 'Ctrl').replace(/\bPlus\b/, '+');
  return a;
}
function menuProStranku() {
  const m = Menu.getApplicationMenu();
  if (IS_MAC || !m) return [];
  return m.items.filter((t) => t.submenu && t.visible !== false).map((t) => ({
    label: t.label.replace(/&/g, ''),
    polozky: t.submenu.items.filter((i) => i.visible !== false).map((i) => (i.type === 'separator'
      ? { oddelovac: true }
      : { id: i.id, label: i.label, zkratka: zkratka(i), povoleno: i.enabled !== false })),
  }));
}
/* Cizí prostor v panelu uvnitř okna (lišta prostorů zůstává vlevo): každý má vlastní
   stránku s vlastním přihlášením (partition), která po schování běží dál, takže se
   podruhé ukáže hned. Okno hubu se kvůli němu nepřepíná. */
const PANEL_BEZ_LISTY = '.pr-anchor{display:none!important}html.ma-prostory{--sidebar-w:310px!important}' +
  '.ma-prostory .sidebar{padding-left:0!important}';

function panely(win) {
  if (win.__panely) return win.__panely;
  const p = win.__panely = { pohledy: new Map(), videt: '', odsazeni: { x: 0, y: 0 } };
  const rozmery = () => {
    const pohled = p.pohledy.get(p.videt);
    if (!pohled || win.isDestroyed()) return;
    const [sirka, vyska] = win.getContentSize();
    const { x, y } = p.odsazeni;
    pohled.setBounds({ x, y, width: Math.max(0, sirka - x), height: Math.max(0, vyska - y) });
  };
  p.ukaz = (klic, odsazeni) => {
    if (odsazeni) p.odsazeni = { x: Math.max(0, Math.round(odsazeni.x) || 0), y: Math.max(0, Math.round(odsazeni.y) || 0) };
    p.videt = p.pohledy.has(klic) ? klic : '';
    for (const [k, pohled] of p.pohledy) pohled.setVisible(k === p.videt);
    rozmery();
    return !!p.videt;
  };
  p.zahod = () => {
    for (const pohled of p.pohledy.values()) {
      if (!win.isDestroyed()) win.contentView.removeChildView(pohled);
      pohled.webContents.close();
    }
    p.pohledy.clear();
    p.videt = '';
  };
  win.on('resize', rozmery);
  // Nová stránka okna (Znovu načíst, přechod na server) o panelech neví.
  win.webContents.on('did-navigate', () => p.zahod());
  return p;
}

async function prihlaseniDoPanelu(win, url, partition) {
  const cil = new URL(url).origin;
  let odkud = '';
  try { odkud = new URL(win.webContents.getURL()).origin; } catch (_) { return; }
  if (odkud !== cil) return;                      // z počítače se hlásí adresou na jedno použití
  const kam = session.fromPartition(partition).cookies;
  for (const c of await session.defaultSession.cookies.get({ url: cil })) {
    if (c.name === 'gw_prostor') continue;
    await kam.set({ url: cil, name: c.name, value: c.value, path: c.path, secure: c.secure,
      httpOnly: c.httpOnly, sameSite: c.sameSite }).catch(() => {});
  }
}

function otevriPanel(win, klic, url, odsazeni) {
  const p = panely(win);
  if (p.ukaz(klic, odsazeni)) return true;
  if (!url || !duveryhodne(url)) return false;
  const partition = `panel-${klic.replace(/[^a-z0-9.-]+/gi, '-')}`;
  povoleni(session.fromPartition(partition));
  const pohled = new WebContentsView({ webPreferences: { partition, contextIsolation: true,
    nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false } });
  pohled.setBackgroundColor(nativeTheme.shouldUseDarkColors ? '#0d0f12' : '#ffffff');
  const wc = pohled.webContents;
  wc.setWindowOpenHandler(({ url: u }) => { ven(u); return { action: 'deny' }; });
  wc.on('will-navigate', (e, u) => { if (!duveryhodne(u)) { e.preventDefault(); ven(u); } });
  wc.on('dom-ready', () => { wc.insertCSS(PANEL_BEZ_LISTY).catch(() => {}); });
  wc.on('will-prevent-unload', (e) => e.preventDefault());
  p.pohledy.set(klic, pohled);
  win.contentView.addChildView(pohled);
  // Okno už je na serveru přihlášené: panel si přihlášení vezme s sebou (bez toho,
  // v čím prostoru okno zrovna je) a nemusí se hlásit znovu.
  prihlaseniDoPanelu(win, url, partition).finally(() => { if (!wc.isDestroyed()) wc.loadURL(url); });
  return p.ukaz(klic);
}

/* Přechod na jinou adresu (počítač ↔ server, jiný prostor) bez probliknutí: okno
   dostane přes celou plochu obrázek toho, co v něm zrovna je, a ten zmizí, až se
   nová stránka vykreslí celá (řekne si `appka:hotovo`). Kdyby se neozvala, za
   KRYT_MS zmizí sám, ať pod ním nezůstane třeba chybová stránka. */
const KRYT_MS = 8000;

function sundejKryt(win, hned) {
  const k = win.__kryt;
  if (!k) return;
  win.__kryt = null;
  clearTimeout(k.cas);
  if (!win.isDestroyed()) win.removeListener('resize', k.rozmer);
  const pryc = () => {
    if (!win.isDestroyed()) win.contentView.removeChildView(k.pohled);
    if (!k.pohled.webContents.isDestroyed()) k.pohled.webContents.close();
  };
  if (hned || win.isDestroyed()) { pryc(); return; }
  k.pohled.webContents.executeJavaScript("document.body.style.opacity = '0'").catch(() => {});
  setTimeout(pryc, 200);
}

async function nasadKryt(win) {
  sundejKryt(win, true);
  const html = ['<!doctype html><meta charset=utf-8><style>html,body{margin:0;overflow:hidden;cursor:progress}' +
    'body{transition:opacity .18s}img{position:absolute;display:block}</style>'];
  const vrstva = async (wc, x, y, width, height) => {
    const s = await wc.capturePage();
    if (s.isEmpty()) return false;
    // JPEG: PNG celého okna se skládá přes půl vteřiny.
    html.push(`<img src="data:image/jpeg;base64,${s.toJPEG(94).toString('base64')}" style="left:${x}px;top:${y}px;width:${width}px;height:${height}px">`);
    return true;
  };
  const [sirka, vyska] = win.getContentSize();
  if (!await vrstva(win.webContents, 0, 0, sirka, vyska) || win.isDestroyed()) return false;
  // Panel s cizím prostorem má vlastní obsah, ve snímku okna není.
  const panel = win.__panely && win.__panely.videt && win.__panely.pohledy.get(win.__panely.videt);
  if (panel) {
    const b = panel.getBounds();
    await vrstva(panel.webContents, b.x, b.y, b.width, b.height).catch(() => {});
    if (win.isDestroyed()) return false;
  }
  const pohled = new WebContentsView({ webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true } });
  pohled.setBackgroundColor('#00000000');               // dokud obrázek není, je vidět okno pod ním
  const soubor = path.join(app.getPath('temp'), `aladin-prechod-${process.pid}-${win.id}.html`);
  try {
    fs.writeFileSync(soubor, html.join(''), { mode: 0o600 });     // na adresu data: je obrázek okna moc dlouhý
    await pohled.webContents.loadFile(soubor);
  } catch (_) {
    pohled.webContents.close();
    return false;
  } finally {
    fs.rm(soubor, { force: true }, () => {});
  }
  if (win.isDestroyed()) { pohled.webContents.close(); return false; }
  const rozmer = () => { const [width, height] = win.getContentSize(); pohled.setBounds({ x: 0, y: 0, width, height }); };
  rozmer();
  win.on('resize', rozmer);
  win.contentView.addChildView(pohled);
  win.__kryt = { pohled, rozmer, cas: setTimeout(() => sundejKryt(win), KRYT_MS) };
  await new Promise((r) => setTimeout(r, 60));          // obrázek se vykreslí, teprve pak smí stránka odejít
  return true;
}

function mostMenu() {
  const zDuveryhodne = (e) => duveryhodne((e.senderFrame && e.senderFrame.url) || e.sender.getURL());
  ipcMain.handle('appka:menu', (e) => (zDuveryhodne(e) ? menuProStranku() : []));
  ipcMain.on('appka:akce', (e, id) => {
    if (!zDuveryhodne(e)) return;
    const win = BrowserWindow.fromWebContents(e.sender);
    const item = Menu.getApplicationMenu() && Menu.getApplicationMenu().getMenuItemById(String(id));
    if (win && item && item.enabled !== false) item.click(undefined, win, e.sender);
  });
  ipcMain.on('appka:ukaz', (e) => {
    if (!zDuveryhodne(e)) return;
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  });
  // Cizí prostor v panelu: bez adresy jen ukáže už načtený (false = žádný není).
  ipcMain.handle('appka:panel', (e, klic, url, odsazeni) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!zDuveryhodne(e) || !win || win.__widget) return false;
    return otevriPanel(win, String(klic), url ? String(url) : '', odsazeni);
  });
  ipcMain.on('appka:panel-schovat', (e) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (zDuveryhodne(e) && win && win.__panely) win.__panely.ukaz('');
  });
  ipcMain.handle('appka:prechod', (e) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!zDuveryhodne(e) || !win || win.__widget || win.webContents !== e.sender) return false;
    return nasadKryt(win).catch(() => false);
  });
  ipcMain.on('appka:hotovo', (e) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (win && win.webContents === e.sender) sundejKryt(win);
  });
  ipcMain.handle('appka:widget-pripnout', (e, ano) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!zDuveryhodne(e) || !win || !win.__widget) return false;
    if (typeof ano === 'boolean') win.setAlwaysOnTop(ano, 'floating');
    return win.isAlwaysOnTop();
  });
  ipcMain.on('appka:menu-v-liste', (e, ano) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!win || IS_MAC) return;
    win.__menuVListe = !!ano;
    // Jen když se něco mění: na Linuxu by nastavení téhož lištu na okamžik ukázalo.
    if (win.isMenuBarAutoHide() !== !!ano) win.setAutoHideMenuBar(!!ano);
    if (win.isMenuBarVisible() === !!ano) win.setMenuBarVisibility(!ano);
  });
}

/* ── start ─────────────────────────────────────────────────────────────── */

function povoleni(ses = session.defaultSession) {
  const dovolene = new Set(['media', 'clipboard-read', 'clipboard-sanitized-write',
    'notifications', 'fullscreen']);
  const ok = (permission, url) => dovolene.has(permission) && !!url && duveryhodne(url);
  ses.setPermissionRequestHandler((wc, permission, cb, d) => cb(ok(permission, d.requestingUrl)));
  ses.setPermissionCheckHandler((wc, permission, origin) => ok(permission, origin));
  // „Přesný snímek“ tlačítka Nahlásit chybu (Verxee Debug) volá getDisplayMedia.
  // Bez obsluhy ho Electron odmítne (NotSupportedError) a snímek tiše nevznikne.
  // Chrome se ptá, co sdílet — tady dostane jen obsah vlastního okna (rámec,
  // který se ptá), jen na klik a jen stránka hubu nebo prostoru; zvuk nikdy.
  ses.setDisplayMediaRequestHandler((req, cb) => {
    const frame = req.frame;
    const url = (frame && frame.url) || req.securityOrigin;
    if (!frame || !req.userGesture || !req.videoRequested || !duveryhodne(url)) return cb({});
    cb({ video: frame });
  });
}

// Na novějších Linuxech (Ubuntu 24.04+, AppArmor) neumí Chromium sandbox
// spustit — jmenné prostory má systém zakázané a pomocník chrome-sandbox
// nemá setuid (AppImage ani rozbalená složka z hubu/appka.py ho mít nemůže).
// Appka by spadla hned na startu. Okno ukazuje jen lokální hub, cizí stránky
// jdou ven do prohlížeče (will-navigate níž).
function bezSandboxu() {
  if (process.platform !== 'linux') return false;
  if (process.env.APPIMAGE) return true;
  const cti = (p) => { try { return fs.readFileSync(p, 'utf8').trim(); } catch (_) { return ''; } };
  const bezJmennychProstoru = cti('/proc/sys/kernel/apparmor_restrict_unprivileged_userns') === '1'
    || cti('/proc/sys/kernel/unprivileged_userns_clone') === '0';
  let setuid = false;
  try {
    const st = fs.statSync(path.join(path.dirname(process.execPath), 'chrome-sandbox'));
    setuid = st.uid === 0 && (st.mode & 0o4000) !== 0;
  } catch (_) { /* není */ }
  return bezJmennychProstoru && !setuid;
}
if (bezSandboxu()) app.commandLine.appendSwitch('no-sandbox');

// Složka s nastavením zůstává pod původním názvem, ať se přejmenováním
// neztratí poloha okna ani udělená oprávnění.
// Přepínač --user-data-dir (zkoušky, vlastní profil) má přednost.
if (!app.commandLine.hasSwitch('user-data-dir')) {
  app.setPath('userData', path.join(app.getPath('appData'), 'Claude Code Hub'));
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  /* Druhé spuštění (zástupce, ikonka v liště, hub po restartu) ukáže okno, které
     už je otevřené — dřív pokaždé přibylo další a okna Aladina se množila
     (Adam Uher, 6. 11. 2026). Nové okno je v menu Soubor → Nové okno. Když okno
     ukazuje hub, který už neodpovídá (restart), přejde na adresu z příkazu. */
  app.on('second-instance', async (_e, argv) => {
    const url = adresaZArgv(argv);
    if (argv.includes('--widget')) { otevriWidget(url); return; }
    const okna = hlavniOkna();
    const ukaz = (win) => { if (win.isMinimized()) win.restore(); win.show(); win.focus(); };
    if (!okna.length || argv.includes('--nove-okno')) { otevriOkno(url); return; }
    if (!url) { ukaz(okna.find((w) => w.isFocused()) || okna[okna.length - 1]); return; }
    // Okno už ukazuje tenhle hub (port i token jsou od 2.120 stálé) → jen ukázat.
    const tenhle = okna.find((w) => klic(w.webContents.getURL()) === klic(url));
    if (tenhle) { ukaz(tenhle); return; }
    // Okno na hubu, který už neodpovídá (restart) → přejde na nový.
    for (const w of okna) {
      const u = w.webContents.getURL();
      if (HUB_URL.test(u) && !(await dotaz(u, 1500)) && !w.isDestroyed()) {
        hubUrl = url;
        await w.webContents.executeJavaScript('window.HUB_LEAVING = true').catch(() => {});
        w.loadURL(url);
        ukaz(w);
        return;
      }
    }
    // Okna jsou jinde (prostor na serveru, jiný běžící hub) → nové okno jako dřív.
    otevriOkno(url);
  });
  app.setAppUserModelId('com.github.itbrno.claude-code-hub.desktop');

  app.whenReady().then(async () => {
    app.setName('Aladin');
    if (IS_MAC && app.dock) {
      const png = ikonaAppky();
      if (png) app.dock.setIcon(png);
    }
    povoleni();
    sestavMenu();
    mostMenu();
    hlidej();
    if (TEST) {
      global.hubDesktop = {
        oken: () => BrowserWindow.getAllWindows().length,
        noveOkno: () => otevriOkno().then(() => BrowserWindow.getAllWindows().length),
        url: () => hubUrl,
        widget: () => { const w = oknoWidgetu(); return w ? { url: w.webContents.getURL(), ...w.getBounds(), nahore: w.isAlwaysOnTop() } : null; },
        ven: () => externalOpened.slice(),
        hubPid: () => (hubProc ? hubProc.pid : 0),
        hubSam: () => hubSam,
        hlasky: () => hlasky.slice(),
      };
    }
    if (process.argv.includes('--widget')) await otevriWidget(adresaZArgv(process.argv));
    else await otevriOkno(adresaZArgv(process.argv));
  });

  app.on('activate', () => { if (hlavniOkna().length === 0) otevriOkno(); });
  // Zavřené poslední okno = appka končí (jako dosud okno hubu). Hub se sám
  // ukončí, jakmile se mu 10 s nepřipojí žádná stránka.
  app.on('window-all-closed', () => app.quit());
  // Starší hub (--no-browser) by běžel dál bez okna — ten zavřeme my.
  app.on('will-quit', () => {
    if (!hubSam && hubProc) { try { process.kill(hubProc.pid); } catch (_) { /* už není */ } }
    if (TEST) {
      try { fs.writeFileSync(path.join(app.getPath('userData'), 'hlasky.json'), JSON.stringify(hlasky)); } catch (_) { /* nic */ }
    }
  });
}
