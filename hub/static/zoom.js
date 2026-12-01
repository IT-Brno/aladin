/* Přibližování po částech okna (HubZoom).

   Ctrl + kolečko myši (nebo Ctrl + a Ctrl − , Ctrl 0 = výchozí) přiblíží jen tu
   část, nad kterou je kurzor: panel s chaty vlevo, střed (konverzace, taby)
   nebo panel vpravo. Každá část si velikost pamatuje zvlášť, i po restartu
   (localStorage tohohle zařízení). Obrázky (lupa) a okna přes celou obrazovku
   se nemění — tam Ctrl + kolečko dělá svoje. */
(function (global) {
  'use strict';

  const CASTI = {
    levy:  {sel: '.layout > .sidebar',   nazev: 'Panel vlevo'},
    stred: {sel: '.layout > .main',      nazev: 'Střed'},
    pravy: {sel: '.layout > .actionbar', nazev: 'Panel vpravo'},
  };
  const KLIC = (k) => 'hub-zoom-' + k;
  const MIN = 0.6, MAX = 2.0, KROK = 0.1;

  const cti = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const pis = (k, v) => { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, String(v)); } catch (_) { /* soukromé okno */ } };

  const stav = {};
  let posledni = 'stred';       // kam ukazoval kurzor naposled (pro klávesy)
  let toastEl = null, toastT = 0;

  function uzel(k) { return document.querySelector(CASTI[k].sel); }
  function omez(v) { return Math.round(Math.max(MIN, Math.min(MAX, v)) * 100) / 100; }

  function pouzij(k) {
    const n = uzel(k);
    if (!n) return;
    if (stav[k] === 1) n.style.removeProperty('zoom'); else n.style.zoom = String(stav[k]);
  }
  function nastav(k, v, ukaz) {
    if (!CASTI[k]) return;
    stav[k] = omez(v);
    pis(KLIC(k), stav[k] === 1 ? null : stav[k]);
    pouzij(k);
    window.dispatchEvent(new Event('resize'));     // terminál a další se přepočítají
    if (ukaz) ukazToast(CASTI[k].nazev + ' ' + Math.round(stav[k] * 100) + ' %');
  }
  function ukazToast(text) {
    if (!toastEl) {
      toastEl = document.createElement('div');
      toastEl.style.cssText = 'position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:99999;' +
        'padding:6px 14px;border-radius:999px;background:rgba(30,30,30,.92);color:#fff;font:600 13px system-ui,sans-serif;' +
        'pointer-events:none;transition:opacity .25s;opacity:0';
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = text;
    toastEl.style.opacity = '1';
    clearTimeout(toastT);
    toastT = setTimeout(() => { toastEl.style.opacity = '0'; }, 1100);
  }

  function castPod(cil) {
    if (!cil || !cil.closest) return null;
    for (const k of Object.keys(CASTI)) {
      const n = uzel(k);
      if (n && n.contains(cil)) return k;
    }
    return null;
  }
  // Lupa, dialogy a okna přes celou obrazovku mají svůj Ctrl + kolečko.
  function vlastni(cil) {
    return !!(cil && cil.closest && cil.closest('.lupa, .lupa-overlay, .onb, .set-modal, [data-bez-zoomu]'));
  }
  function krok(k, smer) { nastav(k, (stav[k] || 1) + smer * KROK, true); }

  function nacti() {
    for (const k of Object.keys(CASTI)) {
      const v = parseFloat(cti(KLIC(k)));
      stav[k] = isFinite(v) && v >= MIN && v <= MAX ? v : 1;
      pouzij(k);
    }
  }

  document.addEventListener('pointermove', (e) => {
    const k = castPod(e.target);
    if (k) posledni = k;
  }, {passive: true, capture: true});

  document.addEventListener('wheel', (e) => {
    if (!e.ctrlKey) return;
    if (vlastni(e.target)) return;
    const k = castPod(e.target);
    e.preventDefault();                // jinak by přiblížil celé okno
    if (!k) return;
    posledni = k;
    krok(k, e.deltaY < 0 ? 1 : -1);
  }, {passive: false, capture: true});

  document.addEventListener('keydown', (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    if (vlastni(e.target)) return;
    const klavesa = e.key;
    let smer = 0, reset = false;
    if (klavesa === '+' || klavesa === '=') smer = 1;
    else if (klavesa === '-' || klavesa === '_') smer = -1;
    else if (klavesa === '0') reset = true;
    else return;
    e.preventDefault();
    if (reset) nastav(posledni, 1, true); else krok(posledni, smer);
  }, true);

  global.HubZoom = {
    CASTI, nastav, krok, nacti,
    hodnota: (k) => stav[k] || 1,
    obnov: () => { for (const k of Object.keys(CASTI)) nastav(k, 1, false); },
    // pro menu aplikace: část pod kurzorem naposled
    menu: (smer) => { if (smer === 0) nastav(posledni, 1, true); else krok(posledni, smer); },
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', nacti); else nacti();
})(window);
