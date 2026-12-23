/* Přizpůsobení — osobní nastavení (hub/prizpusobeni.py, /api/prizpusobeni).
 *
 * - Nastavení → Odpovědi a paměť (`sekce`): O mně, tykání, délka a jazyk odpovědí, další
 *   přání (jde Claudovi do každého chatu), věta a rychlé zprávy na úvodu,
 *   export / import do souboru.
 * - Nastavení → Vzhled (`akcentRadek`): barva zvýraznění okna.
 * - Úvodní obrazovka (`uvod`, `veta`): rychlé zprávy pod polem a vlastní věta
 *   pod pozdravem (hub.js vetaUvodu).
 *
 * Nastavení drží hub (hub-config), ne prohlížeč — v prostoru na serveru má
 * každý své a appka i prohlížeč ukazují totéž. Barva zvýraznění se navíc
 * pamatuje v localStorage, aby okno při načtení neblesklo výchozí barvou.
 */
'use strict';

(function (global) {
  const LS_AKCENT = 'hub-akcent';
  let NAST = null;           // poslední známé nastavení ze serveru
  let LIMITY = {text: 2000, veta: 120, rychle: 8, nazev: 40, rychla: 2000};
  let POKYN = '';
  const posluchaci = [];

  const BARVY = [
    ['', 'Výchozí (neutrální)'],
    ['#e0356b', 'Růžová'],
    ['#e0843c', 'Jantarová'],
    ['#eab308', 'Žlutá'],
    ['#3fb950', 'Zelená'],
    ['#14b8a6', 'Tyrkysová'],
    ['#4c97f0', 'Modrá'],
    ['#ef4444', 'Červená'],
  ];

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  const volej = (cesta, telo) => global.api(cesta, telo);

  /* ── Barva zvýraznění ──────────────────────────────────────────────── */

  function textNa(hex) {
    const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
    const lin = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    const L = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    // Kontrast s černou vs. s bílou — vybere se ten větší.
    return (L + 0.05) / 0.05 >= 1.05 / (L + 0.05) ? '#000000' : '#ffffff';
  }

  function aplikujAkcent(hex) {
    const h = document.documentElement;
    if (hex && /^#[0-9a-f]{6}$/i.test(hex)) {
      h.style.setProperty('--muj-akcent', hex);
      h.style.setProperty('--muj-akcent-na', textNa(hex));
      h.dataset.akcent = '1';
      try { localStorage.setItem(LS_AKCENT, hex); } catch (_) { /* soukromé okno */ }
    } else {
      h.style.removeProperty('--muj-akcent');
      h.style.removeProperty('--muj-akcent-na');
      delete h.dataset.akcent;
      try { localStorage.removeItem(LS_AKCENT); } catch (_) { /* nic */ }
    }
  }
  // Hned při načtení z paměti prohlížeče, pak to opraví odpověď serveru.
  try { aplikujAkcent(localStorage.getItem(LS_AKCENT) || ''); } catch (_) { /* nic */ }

  /* ── Stav ze serveru ───────────────────────────────────────────────── */

  function prevezmi(d) {
    if (!d || !d.nastaveni) return;
    NAST = d.nastaveni;
    POKYN = d.pokyn || '';
    if (d.limity) LIMITY = d.limity;
    aplikujAkcent(NAST.akcent);
    uvod();
    // Věta pod pozdravem (hub.js) — překreslit hned, ne až s další denní dobou.
    if (typeof global.renderGreeting === 'function' && document.getElementById('welcome-greet')) {
      try { global.renderGreeting(); } catch (_) { /* úvod ještě není připravený */ }
    }
    for (const f of posluchaci) { try { f(NAST); } catch (_) { /* nic */ } }
  }

  async function nacti() {
    try { prevezmi(await volej('prizpusobeni')); } catch (_) { /* hub ještě neběží — zkusí se při dalším otevření */ }
    return NAST;
  }

  async function uloz(zmena, nahradit) {
    const d = await volej('prizpusobeni', {nastaveni: zmena, nahradit: !!nahradit});
    if (d.error) throw new Error(d.error);
    prevezmi(d);
    return d;
  }

  /* ── Úvodní obrazovka ──────────────────────────────────────────────── */

  // Věta pod pozdravem: vlastní, nebo "" (hub.js pak vybere náhodnou).
  function veta() { return (NAST && NAST.veta) || ''; }

  /* Rychlé zprávy pod polem na úvodu. Klik pošle zprávu do nového chatu;
     zpráva končící dvojtečkou nebo „…“ se jen vloží do pole k dopsání
     (stejně jako úvodní zprávy vlastních agentů, postavy.js). Když pole na
     úvodu není vidět (motiv bez něj), pošle se vždycky. */
  function uvod() {
    const prompt = document.getElementById('welcome-prompt');
    if (!prompt) return;
    let box = document.getElementById('welcome-rychle');
    const rychle = (NAST && NAST.rychle) || [];
    if (!rychle.length) { if (box) box.remove(); return; }
    if (!box) {
      box = el('div', 'welcome-rychle');
      box.id = 'welcome-rychle';
      prompt.after(box);
    }
    box.textContent = '';
    for (const r of rychle) {
      const b = el('button', 'welcome-rychla', r.nazev || r.text);
      b.type = 'button';
      b.title = r.text;
      b.onclick = () => posliRychlou(r.text);
      box.appendChild(b);
    }
  }

  function posliRychlou(text) {
    const input = document.getElementById('welcome-prompt-input');
    const send = document.getElementById('welcome-prompt-send');
    if (!input || !send) return;
    const poleVidet = !!document.getElementById('welcome-prompt').offsetParent;
    input.value = /[:…]\s*$/.test(text) ? text.replace(/\s*$/, ' ') : text;
    input.dispatchEvent(new Event('input', {bubbles: true}));
    if (poleVidet && /[:…]\s*$/.test(text)) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
      return;
    }
    send.click();
  }

  /* ── Nastavení → Vzhled: barva zvýraznění ──────────────────────────── */

  function akcentRadek(radek) {
    const ovl = el('div', 'prz-barvy');
    const kresli = () => {
      ovl.textContent = '';
      const ted = (NAST && NAST.akcent) || '';
      for (const [hex, nazev] of BARVY) {
        const b = el('button', 'prz-barva' + (hex === ted ? ' on' : '') + (hex ? '' : ' vychozi'));
        b.type = 'button';
        b.title = nazev;
        b.setAttribute('aria-label', nazev);
        b.setAttribute('aria-pressed', hex === ted ? 'true' : 'false');
        if (hex) b.style.setProperty('--prz-b', hex);
        b.onclick = () => zmen(hex);
        ovl.appendChild(b);
      }
      // Vlastní barva: kolečko s duhou, po výběru v něm je vybraná barva.
      const vlastni = el('label', 'prz-barva prz-vlastni' + (ted && !BARVY.some(([h]) => h === ted) ? ' on' : ''));
      vlastni.title = 'Vlastní barva';
      const inp = el('input');
      inp.type = 'color';
      inp.value = ted || '#e0356b';
      inp.setAttribute('aria-label', 'Vlastní barva');
      inp.onchange = () => zmen(inp.value.toLowerCase());
      vlastni.appendChild(inp);
      if (ted && !BARVY.some(([h]) => h === ted)) vlastni.style.setProperty('--prz-b', ted);
      ovl.appendChild(vlastni);
    };
    const zmen = async (hex) => {
      aplikujAkcent(hex);       // hned, server dorovná
      try { await uloz({akcent: hex}); } catch (err) { if (global.toast) global.toast(err.message); }
      kresli();
    };
    kresli();
    if (!NAST) nacti().then(kresli);
    return radek('Barva zvýraznění',
      'Rámečky, vybrané položky, tlačítka a tečky. Výchozí je neutrální (bílá v tmavém, černá ve světlém režimu). Firemní prostor zůstává fialový.',
      ovl);
  }

  /* ── Nastavení → Odpovědi a paměť ────────────────────────────────────────────── */

  /* `cast`: 'odpovedi' (O mně a jak mi odpovídat), nebo 'uvod' (věta a rychlé
     zprávy na úvodu) — každá je v Nastavení na jiné stránce. Ukládají se spolu. */
  function sekce(io, cast) {
    const box = el('div', 'prz');
    const telo = el('div', 'prz-telo');
    telo.appendChild(el('div', 'set-dim', 'Načítám…'));
    box.appendChild(telo);
    volej('prizpusobeni').then((d) => { prevezmi(d); formular(io, telo, cast); })
      .catch((err) => { telo.textContent = 'Nastavení se nenačetlo: ' + err.message; });
    return box;
  }

  function pole(rodic, popis, vstup, pozn, napoveda) {
    const l = el('label', 'prz-f');
    const h = el('span', 'prz-f-popis', popis);
    if (napoveda) {
      // „i“ jen u polí, do kterých se píše — s příkladem.
      const i = el('span', 'prz-i', 'i');
      i.title = napoveda;
      i.setAttribute('aria-label', napoveda);
      h.appendChild(i);
    }
    l.append(h, vstup);
    if (pozn) l.appendChild(el('small', 'prz-f-pozn', pozn));
    rodic.appendChild(l);
    return vstup;
  }

  function vyber(moznosti, hodnota) {
    const s = el('select', 'set-select');
    for (const [v, t] of moznosti) s.appendChild(Object.assign(el('option', null, t), {value: v}));
    s.value = hodnota || '';
    return s;
  }

  function pocitadlo(ta, max) {
    const c = el('span', 'prz-pocet');
    const f = () => { c.textContent = ta.value.length + ' / ' + max; c.classList.toggle('plno', ta.value.length >= max); };
    ta.addEventListener('input', f);
    f();
    return c;
  }

  function formular(io, telo, cast) {
    const n = NAST;
    telo.textContent = '';
    const toast = (t) => (io && (io.toast || io.notice) ? (io.toast || io.notice)(t) : null);
    const stav = el('div', 'prz-stav');
    stav.setAttribute('role', 'status');

    /* O mně a jak mi odpovídat */
    const sk1 = el('div', 'prz-skupina');
    const zap = el('label', 'set-row prz-zap');
    const zapCb = el('input', 'ns-sw');
    zapCb.type = 'checkbox';
    zapCb.setAttribute('role', 'switch');
    zapCb.checked = n.pokyny_zapnute !== false;
    const zapT = el('div', 'set-row-text');
    zapT.append(el('div', 'set-row-name', 'Posílat Claudovi v každém chatu'),
      el('div', 'set-row-desc', 'Platí pro nové a znovu otevřené chaty. Pokyny vlastního agenta mají přednost.'));
    zap.append(zapT, zapCb);

    const oMne = el('textarea', 'set-input prz-text');
    oMne.rows = 4;
    oMne.maxLength = LIMITY.text;
    oMne.value = n.o_mne || '';
    oMne.placeholder = 'Kdo jsi, co děláš a na čem nejčastěji pracuješ.';
    pole(sk1, 'O mně', oMne, null,
      'Např.: Jsem Jura, dělám weby a e-shopy v PHP a na Shopify. Klienti jsou hlavně malé české firmy. Pracuju na Linuxu.')
      .after(pocitadlo(oMne, LIMITY.text));

    const radek3 = el('div', 'prz-radek');
    const osl = vyber([['', 'Nechat na Claudovi'], ['ty', 'Tykat'], ['vy', 'Vykat']], n.osloveni);
    const delka = vyber([['', 'Výchozí'], ['strucne', 'Stručně'], ['podrobne', 'Podrobně']], n.delka);
    const jazyk = vyber([['', 'Podle mé zprávy'], ['cs', 'Česky'], ['sk', 'Slovensky'], ['en', 'Anglicky'], ['de', 'Německy']], n.jazyk);
    pole(radek3, 'Oslovení', osl);
    pole(radek3, 'Délka odpovědí', delka);
    pole(radek3, 'Jazyk odpovědí', jazyk);
    sk1.appendChild(radek3);

    const jak = el('textarea', 'set-input prz-text');
    jak.rows = 3;
    jak.maxLength = LIMITY.text;
    jak.value = n.jak_odpovidat || '';
    jak.placeholder = 'Cokoli dalšího, na čem ti záleží.';
    pole(sk1, 'Další přání', jak, null,
      'Např.: Piš lidsky, bez odborných zkratek. Kód komentuj anglicky. Než něco smažeš, zeptej se.')
      .after(pocitadlo(jak, LIMITY.text));

    const nahled = el('details', 'prz-nahled');
    const nahledSum = el('summary', null, 'Co přesně Claude dostane');
    const nahledText = el('pre', 'prz-nahled-text');
    nahled.append(nahledSum, nahledText);
    const kresliNahled = () => {
      nahledText.textContent = POKYN || (zapCb.checked ? 'Zatím nic — vyplň aspoň jedno pole výš.' : 'Nic — posílání je vypnuté.');
    };
    kresliNahled();
    sk1.appendChild(nahled);
    sk1.appendChild(zap);
    if (cast !== 'uvod') telo.append(el('div', 'ns-nadpis', 'Jak ti má Claude odpovídat'), sk1);

    /* Úvodní obrazovka */
    const sk2 = el('div', 'prz-skupina');
    const vetaIn = el('input', 'set-input prz-text');
    vetaIn.type = 'text';
    vetaIn.maxLength = LIMITY.veta;
    vetaIn.value = n.veta || '';
    vetaIn.placeholder = 'Prázdné = pokaždé jiná („Co dnes navaříme?“)';
    pole(sk2, 'Věta pod pozdravem', vetaIn, null, 'Např.: Na čem dnes zapracujeme, šéfe?');

    const seznam = el('div', 'prz-rychle');
    const radkyRychlych = [];
    const pridatBtn = el('button', 'btn ghost prz-pridat', '+ Přidat rychlou zprávu');
    pridatBtn.type = 'button';
    const syncPridat = () => { pridatBtn.disabled = radkyRychlych.length >= LIMITY.rychle; };
    const pridejRadek = (r) => {
      const row = el('div', 'prz-rychla');
      const naz = el('input', 'set-input prz-rychla-nazev');
      naz.type = 'text';
      naz.maxLength = LIMITY.nazev;
      naz.placeholder = 'Popisek (nepovinný)';
      naz.value = r.nazev && r.nazev !== r.text ? r.nazev : '';
      naz.setAttribute('aria-label', 'Popisek rychlé zprávy');
      const txt = el('input', 'set-input prz-rychla-text');
      txt.type = 'text';
      txt.maxLength = LIMITY.rychla;
      txt.placeholder = 'Zpráva, třeba „Shrň mi dnešní e-maily“';
      txt.value = r.text || '';
      txt.setAttribute('aria-label', 'Text rychlé zprávy');
      const pryc = el('button', 'btn ghost prz-pryc', '×');
      pryc.type = 'button';
      pryc.title = 'Odebrat';
      pryc.setAttribute('aria-label', 'Odebrat rychlou zprávu');
      const zaznam = {row, naz, txt};
      pryc.onclick = () => {
        row.remove();
        radkyRychlych.splice(radkyRychlych.indexOf(zaznam), 1);
        syncPridat();
        oznacZmenu();
      };
      naz.addEventListener('input', oznacZmenu);
      txt.addEventListener('input', oznacZmenu);
      row.append(naz, txt, pryc);
      seznam.appendChild(row);
      radkyRychlych.push(zaznam);
      syncPridat();
      return zaznam;
    };
    pridatBtn.onclick = () => { pridejRadek({}).txt.focus(); oznacZmenu(); };
    for (const r of n.rychle || []) pridejRadek(r);
    const rychleF = el('div', 'prz-f');
    const rh = el('span', 'prz-f-popis', 'Rychlé zprávy');
    const ri = el('span', 'prz-i', 'i');
    ri.title = 'Např. „Co mám dnes v kalendáři?“ nebo „Přelož do angličtiny:“ — ta s dvojtečkou se jen vloží do pole, ať ji dopíšeš.';
    rh.appendChild(ri);
    rychleF.append(rh, seznam, pridatBtn, el('small', 'prz-f-pozn',
      'Tlačítka pod polem na úvodu. Klepnutím se zpráva pošle do nového chatu; končí-li dvojtečkou nebo „…“, jen se vloží do pole k dopsání. Nejvýš ' + LIMITY.rychle + '.'));
    sk2.appendChild(rychleF);
    if (cast !== 'odpovedi') telo.append(el('div', 'ns-nadpis', 'Úvodní obrazovka'), sk2);
    telo.appendChild(stav);

    /* Ukládá se samo jako zbytek Nastavení: výběr hned, psaní chvíli po
       posledním znaku a při opuštění pole. Formulář se po uložení nepřekresluje,
       ať se neztratí kurzor; prázdné rychlé zprávy server jen nepamatuje. */
    let casovac = 0;
    let bezi = Promise.resolve();
    function oznacZmenu() {
      stav.textContent = 'Ukládám…';
      stav.className = 'prz-stav';
      clearTimeout(casovac);
      casovac = setTimeout(ulozHned, 700);
    }
    function ulozHned() {
      clearTimeout(casovac);
      const data = {
        o_mne: oMne.value, jak_odpovidat: jak.value, osloveni: osl.value, delka: delka.value,
        jazyk: jazyk.value, pokyny_zapnute: zapCb.checked, veta: vetaIn.value,
        rychle: radkyRychlych.map((z) => ({nazev: z.naz.value, text: z.txt.value})),
      };
      bezi = bezi.then(async () => {
        try {
          await uloz(data);
          stav.textContent = 'Uloženo ✓';
          stav.className = 'prz-stav ok';
          kresliNahled();
        } catch (err) {
          stav.textContent = 'Neuloženo: ' + err.message;
          stav.className = 'prz-stav chyba';
        }
      });
    }
    for (const x of [oMne, jak, vetaIn]) {
      x.addEventListener('input', oznacZmenu);
      x.addEventListener('change', ulozHned);
    }
    for (const x of [osl, delka, jazyk, zapCb]) x.addEventListener('change', () => { oznacZmenu(); ulozHned(); });

    /* Vymazání jen toho, co je na téhle stránce. Přenos jinam dělá Záloha
       (Data a synchronizace) a synchronizace — vlastní export tu byl potřetí. */
    if (cast === 'odpovedi') {
      const reset = el('button', 'btn ghost prz-reset', 'Vymazat odpovědi');
      reset.type = 'button';
      reset.onclick = async () => {
        const ok = !global.HubDialog || await global.HubDialog.confirm('Vymaže, co jsi o sobě napsal, i volby odpovědí. Paměť zůstane.',
          {title: 'Vymazat odpovědi', ok: 'Vymazat'});
        if (!ok) return;
        try {
          await uloz({o_mne: '', jak_odpovidat: '', osloveni: '', delka: '', jazyk: '', pokyny_zapnute: true});
          formular(io, telo, cast);
          toast('Vymazáno.');
        } catch (err) { toast(err.message); }
      };
      sk1.appendChild(reset);
    }
  }

  global.HubPrizpusobit = {sekce, akcentRadek, uvod, veta, nacti, aplikujAkcent,
                           naZmenu: (f) => posluchaci.push(f), get nastaveni() { return NAST; }};

  // Po načtení stránky: barva, věta a rychlé zprávy na úvodu.
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(nacti, 0));
  else setTimeout(nacti, 0);
})(window);
