/* Okamžité povely (hub/povely.py) — společné pro úvod a widget.
 *
 *  - `zkus(api, text)`  povel udělá hub a vrátí {akce, zprava}; null = obyčejná zpráva Claudovi
 *  - `cinkni()`         krátký zvuk připomínky (dva tóny, bez souboru)
 *  - `oznam(m)`         systémové oznámení na Windows (na Linuxu a Macu ho ukáže hub)
 */
'use strict';

(function (global) {
  // Mohl by to být povel? Jen krátká jedna věta; příkazy, zmínky a zbytek jdou rovnou Claudovi.
  const muze = (text) => !!text && text.length <= 200 && !/\n/.test(text.trim()) && !/^\s*[/!@#]/.test(text);

  async function zkus(api, text) {
    if (!muze(text)) return null;
    try {
      const r = await Promise.race([api('povel', {text}), new Promise((ok) => setTimeout(() => ok(null), 25000))]);
      return r && r.akce ? r : null;
    } catch (_) { return null; }           // hub povely neumí nebo jsou vypnuté → normální zpráva
  }

  let zvuk = null;
  function cinkni() {
    try {
      zvuk = zvuk || new (global.AudioContext || global.webkitAudioContext)();
      const t = zvuk.currentTime + .02;
      for (const [i, f] of [660, 880, 660, 880].entries()) {
        const o = zvuk.createOscillator(), g = zvuk.createGain(), od = t + i * .22 + (i > 1 ? .25 : 0);
        o.frequency.value = f;
        g.gain.setValueAtTime(0, od);
        g.gain.linearRampToValueAtTime(.16, od + .015);
        g.gain.exponentialRampToValueAtTime(.001, od + .4);
        o.connect(g).connect(zvuk.destination);
        o.start(od);
        o.stop(od + .42);
      }
    } catch (_) { /* bez zvuku */ }
  }

  function oznam(m) {
    if (!/Win/.test(navigator.platform || '') || !('Notification' in global) || Notification.permission !== 'granted') return;
    try {
      const n = new Notification(m.titulek, {body: m.text, icon: '/icon-192.png', tag: 'pripominka-' + m.id, requireInteraction: true});
      n.onclick = () => { n.close(); if (global.hubApp && hubApp.ukaz) hubApp.ukaz(); };
    } catch (_) { /* systém oznámení nemá */ }
  }

  global.HubPovely = {zkus, cinkni, oznam};
})(window);
