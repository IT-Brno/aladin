/* Povinné dvoufázové ověření na serveru (gateway/dvafa.py).
 *
 * Kdo ho ještě nemá a správce dal odklad, vidí nahoře pruh s odpočtem
 * („Dvoufázové ověření je povinné — zbývá 5 dní“) a tlačítko Nastavit. Okno
 * ukáže QR kód a klíč, po prvním kódu z aplikace ověření zapne (brána
 * /gw/2fa/setup) a ukáže záložní kódy. Pruh se zavřít nedá; zmizí, až je
 * ověření zapnuté. Po odkladu brána tohle přihlášení sama zneplatní.
 *
 * Jen na serveru: appka na počítači /gw/account nemá (404 → nic se neukáže).
 * Stará brána bez pravidla nevrací `dvafa` → taky nic.
 *
 *   HubDvafa.nastavit()   // otevře nastavení (i z Nastavení → Účet)
 */
'use strict';

(function (global) {
  const STYL = `
.dvafa-pruh { flex: none; position: relative; z-index: 5;
  padding: 7px 12px; display: flex; gap: 10px;
  align-items: center; justify-content: center; flex-wrap: wrap;
  background: color-mix(in srgb, var(--amber, #e0843c) 18%, var(--bg, #0d1117));
  border-bottom: 1px solid color-mix(in srgb, var(--amber, #e0843c) 55%, var(--border, #30363d));
  color: var(--fg-bright, #e6edf3); font-size: 13px; line-height: 1.4; }
.dvafa-pruh b { color: var(--amber, #e0843c); }
.dvafa-pruh .btn { padding: 4px 12px; font-size: 12.5px; }
.dvafa-pruh.navrchu { padding-top: calc(env(safe-area-inset-top, 0px) + 7px); }
.dvafa-box { width: min(460px, 100%); }
.dvafa-qr { background: #fff; border-radius: 10px; padding: 10px; display: flex; justify-content: center; margin: 10px 0; }
.dvafa-qr svg { width: 200px; height: 200px; display: block; }
.dvafa-odkaz { display: block; text-align: center; text-decoration: none; margin: 10px 0; }
.dvafa-kop { padding: 3px 10px; font-size: 12px; }
.dvafa-klic { font-family: ui-monospace, SFMono-Regular, monospace; color: var(--fg-bright, #e6edf3);
  overflow-wrap: anywhere; user-select: all; }
.dvafa-kod { width: 100%; margin-top: 10px; padding: 9px 12px; border-radius: 8px; border: 1px solid var(--border, #30363d);
  background: var(--bg, #0d1117); color: var(--fg-bright, #e6edf3); font: inherit; font-size: 16px; letter-spacing: .08em; }
.dvafa-kod:focus { outline: none; border-color: var(--accent, #e0356b); }
.dvafa-chyba { color: var(--red, #f85149); font-size: 13px; min-height: 1.3em; margin-top: 6px; }
.dvafa-kody { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin: 10px 0; }
.dvafa-kody code { text-align: center; padding: 6px; border: 1px solid var(--border, #30363d); border-radius: 7px;
  font-size: 14px; color: var(--fg-bright, #e6edf3); user-select: all; }
`;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  async function gw(path, payload) {
    const r = await fetch(path, payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
    return data;
  }

  function zbyva(s) {
    const den = 86400;
    if (s >= den) {
      const d = Math.ceil(s / den);
      return d + (d === 1 ? ' den' : d < 5 ? ' dny' : ' dní');
    }
    const h = Math.max(1, Math.ceil(s / 3600));
    return h + (h === 1 ? ' hodinu' : h < 5 ? ' hodiny' : ' hodin');
  }

  let pruh = null;
  let styl = false;
  function pridejStyl() {
    if (styl) return;
    styl = true;
    const s = document.createElement('style');
    s.id = 'dvafa-styl';
    s.textContent = STYL;
    document.head.appendChild(s);
  }

  function schovejPruh() {
    if (pruh) pruh.remove();
    pruh = null;
  }

  function ukazPruh(stav) {
    pridejStyl();
    schovejPruh();
    pruh = el('div', 'dvafa-pruh');
    pruh.setAttribute('role', 'status');
    const text = el('span');
    const datum = new Date(stav.odklad_do * 1000).toLocaleDateString('cs-CZ', {day: 'numeric', month: 'numeric'});
    text.append('Dvoufázové ověření je na serveru povinné — nastav si ho do ',
      el('b', null, datum), ' (zbývá ' + zbyva(stav.zbyva_s) + '). Pak se bez něj nepřihlásíš.');
    const btn = el('button', 'btn primary', 'Nastavit teď');
    btn.onclick = nastavit;
    pruh.append(text, btn);
    // V toku stránky (body je flex sloupec), hned pod horní lištou — obsah se
    // jen posune, nic nepřekryje. Bez lišty navrchu i s místem pro výřez iPhonu.
    const lista = document.querySelector('body > .topbar');
    if (lista) lista.after(pruh);
    else { pruh.classList.add('navrchu'); document.body.prepend(pruh); }
  }

  /* Okno s QR kódem → kód z aplikace → záložní kódy. */
  async function nastavit() {
    pridejStyl();
    let d;
    try { d = await gw('/gw/2fa/setup', {akce: 'start'}); } catch (e) {
      if (global.HubDialog) global.HubDialog.confirm(e.message, {title: 'Dvoufázové ověření', ok: 'OK'});
      return;
    }
    const wrap = el('div', 'hd-wrap');
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    const box = el('div', 'hd-box dvafa-box');
    box.appendChild(el('div', 'hd-title', 'Zapnout dvoufázové ověření'));
    const telo = el('div', 'hd-text');
    telo.appendChild(el('p', null, '1. Do mobilu si nainstaluj aplikaci na ověřovací kódy — třeba Google Authenticator ' +
      'nebo Microsoft Authenticator (na iPhonu stačí Hesla → Kódy).'));
    // Na telefonu není čím QR z vlastního displeje naskenovat: účet přidá odkaz otpauth://.
    const telefon = matchMedia('(pointer: coarse)').matches;
    telo.appendChild(el('p', null, telefon ? '2. Přidej v ní účet:' : '2. V aplikaci přidej účet a naskenuj QR kód:'));
    const qr = el('div', 'dvafa-qr');
    qr.innerHTML = d.qr;                                  // SVG od brány (hub/qr.py), bez textu od uživatele
    if (telefon) {
      const odkaz = el('a', 'btn primary dvafa-odkaz', 'Přidat do ověřovací aplikace');
      odkaz.href = d.uri;
      telo.appendChild(odkaz);
    } else telo.appendChild(qr);
    const klic = el('p', null, telefon ? 'Neotevřelo se nic? Zadej ručně klíč ' : 'Nejde skenovat? Zadej ručně klíč ');
    const kopKlic = el('button', 'btn ghost dvafa-kop', 'Zkopírovat klíč');
    kopKlic.type = 'button';
    kopKlic.onclick = () => navigator.clipboard.writeText(d.secret)
      .then(() => { kopKlic.textContent = 'Zkopírováno'; }, () => { kopKlic.textContent = 'Kopírování nejde, opiš ho'; });
    klic.append(el('span', 'dvafa-klic', d.klic), ' ', kopKlic);
    telo.appendChild(klic);
    telo.appendChild(el('p', null, '3. Opiš šesticiferný kód, který aplikace ukáže:'));
    box.appendChild(telo);
    const kod = el('input', 'dvafa-kod');
    kod.inputMode = 'numeric';
    kod.autocomplete = 'one-time-code';
    kod.placeholder = '123 456';
    kod.maxLength = 8;
    const chyba = el('div', 'dvafa-chyba');
    box.append(kod, chyba);
    const btns = el('div', 'hd-btns');
    const zrus = el('button', 'btn ghost', 'Zrušit');
    const ok = el('button', 'btn primary', 'Zapnout');
    btns.append(zrus, ok);
    box.appendChild(btns);
    wrap.appendChild(box);
    document.body.appendChild(wrap);
    const zavri = () => { wrap.remove(); };
    zrus.onclick = zavri;
    wrap.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') zavri(); });
    const potvrdit = async () => {
      ok.disabled = true;
      chyba.textContent = '';
      try {
        const r = await gw('/gw/2fa/setup', {akce: 'potvrdit', code: kod.value});
        schovejPruh();
        ukazKody(box, r.recovery || [], zavri);
        document.dispatchEvent(new CustomEvent('hub:dvafa', {detail: {zapnuto: true}}));
      } catch (e) {
        chyba.textContent = e.message;
        ok.disabled = false;
        kod.select();
      }
    };
    ok.onclick = potvrdit;
    kod.onkeydown = (ev) => { if (ev.key === 'Enter') potvrdit(); };
    requestAnimationFrame(() => kod.focus());
  }

  function ukazKody(box, kody, zavri) {
    box.textContent = '';
    box.appendChild(el('div', 'hd-title', 'Hotovo — ověření je zapnuté'));
    const telo = el('div', 'hd-text');
    telo.appendChild(el('p', null, 'Záložní kódy pro ztracený telefon. Každý platí jednou. ' +
      'Ulož si je (správce hesel, vytisknout) — znovu se neukážou.'));
    box.appendChild(telo);
    const seznam = el('div', 'dvafa-kody');
    for (const k of kody) seznam.appendChild(el('code', null, k));
    box.appendChild(seznam);
    const btns = el('div', 'hd-btns');
    const kop = el('button', 'btn ghost', 'Kopírovat');
    kop.onclick = async () => {
      try { await navigator.clipboard.writeText(kody.join('\n')); kop.textContent = 'Zkopírováno'; }
      catch (_) { /* kódy jdou označit ručně */ }
    };
    const hotovo = el('button', 'btn primary', 'Uloženo');
    hotovo.onclick = zavri;
    btns.append(kop, hotovo);
    box.appendChild(btns);
    hotovo.focus();
  }

  async function zkontroluj() {
    // Only on the server: the desktop app has no /gw/account (404 in console).
    if (typeof onServer === 'function' && !onServer()) return;
    let d;
    try { d = await gw('/gw/account'); } catch (_) { return; }   // počítač / stará brána
    const s = d && d.dvafa;
    if (s && s.musi_nastavit && s.zbyva_s > 0) ukazPruh(s);
    else schovejPruh();
  }

  global.HubDvafa = {nastavit, zkontroluj};
  // State (gateway_user) loads after the page, so the first check waits a bit.
  setTimeout(zkontroluj, 4000);
  // Odpočet se po hodině přepočítá (a po odkladu brána okno odhlásí sama).
  setInterval(zkontroluj, 60 * 60 * 1000);
})(window);
