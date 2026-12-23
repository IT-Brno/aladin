/* Nahrávání obrazovky (hub/nahravani.py): tlačítko v horní liště. Při nahrávání
   svítí červeně s časem, po zastavení ukáže, kam se video uložilo. */
'use strict';

(function (global) {
  let io = null, btn = null, od = 0, hodiny = null, hlidac = null;
  const cas = (s) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');

  function kresli(d) {
    const bezi = !!(d && d.bezi);
    btn.hidden = !(d && d.lze);
    od = bezi ? d.od : 0;
    btn.classList.toggle('nahrava', bezi);
    btn.title = bezi ? 'Zastavit nahrávání obrazovky' : 'Nahrát obrazovku (uloží se jen do počítače)';
    btn.setAttribute('aria-label', btn.title);
    clearInterval(hodiny);
    clearInterval(hlidac);
    const popis = btn.querySelector('.nahr-cas');
    popis.textContent = '';
    if (!bezi) return;
    const tik = () => { popis.textContent = cas(Math.max(0, Date.now() / 1000 - od)); };
    tik();
    hodiny = setInterval(tik, 1000);
    hlidac = setInterval(dotaz, 5000);      // zastavit ho mohl i Claude z chatu
  }

  async function dotaz() {
    try { kresli(await io.api('nahravani')); } catch (_) { /* starší hub nebo cizí prostor */ }
  }

  async function prepni() {
    btn.disabled = true;
    const bezelo = btn.classList.contains('nahrava');
    try {
      const d = await io.api('nahravani', {akce: bezelo ? 'stop' : 'start'});
      if (!d || d.error) throw new Error((d && d.error) || 'Nepovedlo se.');
      kresli(d);
      io.toast(bezelo ? 'Video uložené: ' + d.soubor
        : 'Nahrávám obrazovku' + (d.zvuk ? ' i mikrofon' : ' (bez zvuku)') + '. Zastavíš stejným tlačítkem.');
    } catch (e) {
      io.toast(e.message);
      await dotaz();
    } finally {
      btn.disabled = false;
    }
  }

  function start(x) {
    io = x;
    btn = document.getElementById('btn-nahravat');
    if (!btn) return;
    btn.onclick = prepni;
    dotaz().then(() => { if (global.HubRozlozeni) global.HubRozlozeni.aplikuj(); });
    window.addEventListener('focus', dotaz);
  }

  global.HubNahravani = {start};
})(window);
