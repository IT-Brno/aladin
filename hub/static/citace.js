/* Odpověď na konkrétní zprávu — jako ve WhatsAppu.
 *
 * Tlačítko „Odpovědět“ u zprávy (cteni.js) dá citaci nad pole na psaní (`pruh`).
 * S odeslanou zprávou jde Claudovi blok za jejím textem:
 *
 *     Tohle prosím udělej znovu
 *
 *     [Odpověď na zprávu — Aladin]
 *     Autor: Aladin
 *     > Hotovo, přidal jsem…
 *
 * Čtení blok zase schová a v bublině ukáže citaci (hub/cteni.py, `rozeber`). Tvar
 * bloku je na dvou místech: tady a v hub/citace.py. */
(function (global) {
  'use strict';

  const HLAVA = '[Odpověď na zprávu — Aladin]';
  const BLOK = /\n*\[Odpověď na zprávu — Aladin\]\nAutor: ([^\n]*)\n((?:>[^\n]*(?:\n|$))+)/;
  const MAX_ZNAKU = 600, MAX_RADKU = 12;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // Citace má Claudovi zprávu připomenout, ne ji celou opakovat — tu v konverzaci má.
  function zkrat(text) {
    let t = String(text || '').replace(/\r/g, '').replace(/\n{2,}/g, '\n').trim();
    const radky = t.split('\n');
    let kus = radky.slice(0, MAX_RADKU).join('\n');
    if (kus.length > MAX_ZNAKU) kus = kus.slice(0, MAX_ZNAKU).trimEnd();
    return kus.length < t.length ? kus + ' …' : kus;
  }

  /* {autor, text} → blok za text zprávy. */
  function blok(c) {
    if (!c || !c.text) return '';
    return '\n\n' + HLAVA + '\nAutor: ' + String(c.autor || 'Aladin').replace(/\s+/g, ' ').trim() + '\n' +
      zkrat(c.text).split('\n').map((r) => '> ' + r).join('\n') + '\n';
  }

  /* Zpráva → {text bez bloku, citace nebo null}. */
  function rozeber(text) {
    const t = String(text || '');
    const m = t.includes(HLAVA) ? BLOK.exec(t) : null;
    if (!m) return {text: t, citace: null};
    return {text: (t.slice(0, m.index) + t.slice(m.index + m[0].length)).trim(),
            citace: {autor: m[1].trim(), text: m[2].trim().split('\n').map((r) => r.replace(/^> ?/, '')).join('\n')}};
  }

  /* Jak odpověď s citací napsat do Claude Code. Text s novými řádky se jinak posílá
     jako vložený a Claude Code ho obalí <pasted_content> — i vlastní slova člověka by
     pak bral jako cizí. Vlastní text se proto napíše (Alt+Enter = nový řádek) a vloží
     se jen bloky za ním. null = zpráva citaci nemá nebo ji takhle poslat nejde. */
  function napis(body) {
    const i = body.indexOf('\n\n' + HLAVA);
    if (i <= 0 || body.startsWith('?')) return null;
    return body.slice(0, i).replace(/\n/g, '\x1b\r') + '\x1b[200~' + body.slice(i) + '\x1b[201~';
  }

  // V náhledu je holý text, ne značky Markdownu.
  const holy = (t) => String(t || '').replace(/```[^\n]*\n?/g, '').replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*([^*\n]+)\*\*/g, '$1').replace(/`([^`\n]+)`/g, '$1')
    .replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1').replace(/^\s*[-*]\s+/gm, '• ').trim();

  function karta(tag, cls, c) {
    const box = el(tag, 'citace ' + cls);
    const telo = el('span', 'citace-telo');
    telo.append(el('span', 'citace-kdo', c.autor || 'Aladin'), el('span', 'citace-text', holy(c.text)));
    box.appendChild(telo);
    return box;
  }

  /* Citace v bublině; klepnutí skočí na původní zprávu. */
  function bublina(c, skoc) {
    const b = karta('button', 'v-bubline', c);
    b.type = 'button';
    b.title = 'Ukázat původní zprávu';
    b.onclick = (ev) => { ev.stopPropagation(); if (skoc) skoc(c); };
    return b;
  }

  /* Pruh nad polem na psaní. `pred` = prvek, před který patří. */
  function pruh(pred, {zmena = null} = {}) {
    let c = null;
    const box = el('div', 'citace-pruh');
    box.hidden = true;
    pred.parentNode.insertBefore(box, pred);
    const api = {
      get: () => c,
      nastav(nova) {
        c = nova && nova.text ? {autor: nova.autor || 'Aladin', text: zkrat(nova.text)} : null;
        box.textContent = '';
        box.hidden = !c;
        if (c) {
          const k = karta('div', 'nad-polem', c);
          const x = el('button', 'citace-zavrit', '×');
          x.type = 'button';
          x.title = 'Neodpovídat na tuhle zprávu';
          x.setAttribute('aria-label', x.title);
          x.onclick = () => api.nastav(null);
          k.appendChild(x);
          box.appendChild(k);
        }
        if (zmena) zmena(c);
      },
    };
    return api;
  }

  global.HubCitace = {blok, rozeber, napis, bublina, pruh, zkrat};
})(typeof window !== 'undefined' ? window : globalThis);
