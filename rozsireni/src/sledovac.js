/* Aladin — živé sledování stránky (content script).
 *
 * Běží na každé stránce, ale nedělá nic, dokud člověk v panelu nezapne „Aladin
 * vidí živě, co dělám“ (storage.local.sleduj) nebo „Nahrávat práci“
 * (storage.local.nahravam). Pak posílá background skriptu
 * krátké věty o tom, co člověk dělá (klik, psaní, posun, označený text,
 * odeslání formuláře) a co má právě na obrazovce (viditelný text). Ten je po
 * dávkách předá serveru, ze kterého je čte Claude (`prohlizec_aktivita`).
 *
 * Nikdy se nesleduje: banky a platební brány, anonymní okna, pole na heslo,
 * čísla karet, jednorázové kódy a pole, jejichž název vypadá citlivě — u nich
 * se pošle jen to, že je člověk vyplňuje. */
(() => {
  const B = globalThis.browser ?? globalThis.chrome;
  if (!B || !B.runtime || window.top !== window) return;
  if (B.extension && B.extension.inIncognitoContext) return;
  const CITLIVE = /(^|\.)(airbank|csob|kb|moneta|fio|rb|raiffeisen|unicredit|mbank|creditas|equa|revolut|wise|paypal|gopay|stripe|comgate|thepay|gpwebpay|adyen|paysafe|trustpay|twisto|skippay)\.|ibanking|internetbanking|bankovnictvi|3dsecure|3ds\./i;
  if (!/^https?:$/.test(location.protocol) || CITLIVE.test(location.hostname)) return;
  const CITLIVE_POLE = /pass|heslo|pwd|pin\b|cvv|cvc|card|karta|iban|account|ucet|otp|code|kod|secret|token|rodne|ssn/i;

  let zapnuto = false;
  let fronta = [];
  let odeslat = 0;
  let vidimZmena = true;

  const kratce = (t, n) => String(t || '').replace(/\s+/g, ' ').trim().slice(0, n);

  function popis(e) {
    if (!e || !e.tagName) return '';
    const t = kratce(e.innerText || e.value || e.getAttribute('aria-label') || e.title || e.placeholder || e.alt || e.name || '', 80);
    const roleAttr = e.getAttribute && e.getAttribute('role');
    const druh = e.tagName === 'A' ? 'odkaz' : e.tagName === 'BUTTON' || roleAttr === 'button' || (e.tagName === 'INPUT' && /^(submit|button)$/.test(e.type)) ? 'tlačítko'
      : e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' || e.isContentEditable ? 'pole' : e.tagName === 'SELECT' ? 'výběr'
      : e.tagName === 'IMG' ? 'obrázek' : 'prvek';
    return druh + (t ? ' „' + t + '“' : '');
  }

  function nazevPole(e) {
    let t = e.getAttribute('aria-label') || e.placeholder || '';
    if (!t && e.id) { const l = document.querySelector('label[for="' + CSS.escape(e.id) + '"]'); if (l) t = l.innerText; }
    if (!t && e.closest) { const l = e.closest('label'); if (l) t = l.innerText; }
    return kratce(t || e.name || e.id || 'pole', 60);
  }

  function citlivePole(e) {
    const ac = String(e.autocomplete || '');
    return e.type === 'password' || /^(cc-|one-time-code|new-password|current-password)/.test(ac)
      || CITLIVE_POLE.test((e.name || '') + ' ' + (e.id || '') + ' ' + (e.getAttribute('aria-label') || ''));
  }

  function pridej(typ, co) {
    if (!zapnuto || !co) return;
    fronta.push({t: Date.now(), typ, co: kratce(co, 400), url: location.href.slice(0, 300), title: kratce(document.title, 120)});
    if (fronta.length > 100) fronta = fronta.slice(-100);
    planuj();
  }

  function planuj(rychle) {
    if (odeslat) return;
    odeslat = setTimeout(posli, rychle ? 200 : 1200);
  }

  function viditelnyText() {
    const vh = innerHeight, vw = innerWidth;
    const w = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        const p = n.parentElement;
        if (!p || !n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
        if (/^(SCRIPT|STYLE|NOSCRIPT|TEXTAREA|SVG|OPTION)$/i.test(p.tagName) || p.closest('[aria-hidden="true"],input[type=password]')) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }});
    const casti = [];
    let delka = 0, navstiveno = 0;
    const videno = new Set();
    for (let n = w.nextNode(); n && navstiveno < 6000 && delka < 2500; n = w.nextNode(), navstiveno++) {
      const p = n.parentElement;
      const r = p.getBoundingClientRect();
      if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw || r.width < 1 || r.height < 1) continue;
      const st = getComputedStyle(p);
      if (st.visibility === 'hidden' || st.display === 'none') continue;
      const t = kratce(n.nodeValue, 300);
      if (t.length < 2 || videno.has(t)) continue;
      videno.add(t);
      casti.push(t);
      delka += t.length + 1;
    }
    return casti.join('\n').slice(0, 2500);
  }

  function posun() {
    const max = Math.max(1, document.documentElement.scrollHeight - innerHeight);
    return Math.round(Math.min(100, scrollY / max * 100)) + ' % stránky';
  }

  function posli() {
    odeslat = 0;
    if (!zapnuto) { fronta = []; return; }
    const udalosti = fronta;
    fronta = [];
    let vidim = null;
    if (vidimZmena && document.visibilityState === 'visible') {
      vidimZmena = false;
      vidim = {url: location.href.slice(0, 300), title: kratce(document.title, 120), text: viditelnyText(), posun: posun(), aktivni: document.hasFocus()};
    }
    if (!udalosti.length && !vidim) return;
    try { B.runtime.sendMessage({aladin: 'sledovani', udalosti, vidim}); } catch (_) { /* rozšíření se právě aktualizuje */ }
  }

  const odlozit = (fn, ms) => { let t = 0; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  addEventListener('click', (ev) => {
    const e = ev.target && ev.target.closest ? ev.target.closest('a, button, input, select, textarea, summary, label, [role=button], [role=link], [role=tab], [role=menuitem], [onclick]') || ev.target : null;
    if (!e || (e.tagName === 'INPUT' && e.type === 'password')) return;
    pridej('klik', 'klik na ' + popis(e));
    vidimZmena = true;
    planuj(true);
  }, true);

  // Každé pole má vlastní odložení — jinak by psaní do dalšího pole zahodilo předchozí.
  const casovace = new WeakMap();
  const psani = (e) => {
    if (!e || !e.tagName) return;
    clearTimeout(casovace.get(e));
    casovace.set(e, setTimeout(() => zapisPole(e), 1500));
  };
  const zapisPole = (e) => {
    const nazev = nazevPole(e);
    if (citlivePole(e)) { pridej('psani', 'vyplňuje pole „' + nazev + '“ (citlivé, obsah se neposílá)'); return; }
    const hodnota = e.isContentEditable ? e.innerText : e.value;
    pridej('psani', 'pole „' + nazev + '“: ' + kratce(hodnota, 200));
  };
  addEventListener('input', (ev) => psani(ev.target), true);
  addEventListener('change', (ev) => {
    const e = ev.target;
    if (e && e.tagName === 'SELECT') pridej('psani', 'výběr „' + nazevPole(e) + '“: ' + kratce(e.options[e.selectedIndex] && e.options[e.selectedIndex].text, 120));
  }, true);
  addEventListener('submit', (ev) => pridej('odeslani', 'odeslal formulář' + (ev.target && ev.target.getAttribute ? ' „' + kratce(ev.target.getAttribute('aria-label') || ev.target.id || ev.target.getAttribute('name') || ev.target.action, 80) + '“' : '')), true);

  const posunKonec = odlozit(() => { pridej('posun', 'posunul stránku na ' + posun()); vidimZmena = true; planuj(true); }, 700);
  addEventListener('scroll', () => { if (zapnuto) posunKonec(); }, {passive: true, capture: true});

  const vyber = odlozit(() => {
    const s = String(getSelection() || '').replace(/\s+/g, ' ').trim();
    const a = document.activeElement;
    if (s.length >= 3 && !(a && a.tagName === 'INPUT' && a.type === 'password')) pridej('vyber', 'označil text: „' + s.slice(0, 300) + '“');
  }, 900);
  document.addEventListener('selectionchange', () => { if (zapnuto) vyber(); });

  // Stránka se mění sama (načtený obsah, SPA) — popis „co vidí“ se obnoví nejvýš jednou za 8 s.
  let mo = null, moCas = 0;
  function sleduj(zap) {
    zapnuto = zap;
    if (zap) {
      vidimZmena = true;
      planuj(true);
      if (!mo && document.body) {
        mo = new MutationObserver(() => { const t = Date.now(); if (t - moCas > 8000) { moCas = t; vidimZmena = true; planuj(); } });
        mo.observe(document.body, {childList: true, subtree: true, characterData: true});
      }
    } else if (mo) { mo.disconnect(); mo = null; }
  }
  document.addEventListener('visibilitychange', () => { if (zapnuto && document.visibilityState === 'visible') { vidimZmena = true; planuj(true); } });
  addEventListener('focus', () => { if (zapnuto) { vidimZmena = true; planuj(true); } });

  // Zapnuté je to, když běží živé sledování nebo nahrávání práce (storage.local.nahravam).
  const stav = {sleduj: false, nahravam: false};
  const prepocitej = () => { const z = stav.sleduj || stav.nahravam; if (z !== zapnuto) sleduj(z); };
  Promise.resolve(B.storage.local.get(['sleduj', 'nahravam'])).then((d) => {
    stav.sleduj = !!d && d.sleduj === true; stav.nahravam = !!d && d.nahravam === true; prepocitej();
  }).catch(() => {});
  B.storage.onChanged.addListener((z) => {
    if (z.sleduj) stav.sleduj = z.sleduj.newValue === true;
    if (z.nahravam) stav.nahravam = z.nahravam.newValue === true;
    if (z.sleduj || z.nahravam) prepocitej();
  });
})();
