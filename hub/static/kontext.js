/* Soubory v kontextu chatu (server: hub/kontext_soubory.py).

   Jako „přidat soubory do kontextu“ v Claude Code: člověk chatu ukáže soubory
   a složky, které už leží na disku, a Claude dostane jen jejich cesty — obsah
   si přečte sám, až ho bude potřebovat. Nic se nenahrává (nahrávání velkých
   souborů přes okno padalo) a nic z toho nejde do paměti ani do Obsidianu.

   - composer.js: „+“ → „Přidat ke kontextu…“ otevře výběr (otevri), nad polem
     je pruh s čipy toho, co v kontextu je (pripoj), a při odeslání se ke zprávě
     přidá krátký blok cest k tomu, co běžící Claude ještě nezná (blok).
   - cteni.js: blok v bublině nekreslí, místo něj čipy (cipyBubliny).
   API hubu (`api`, `icon`, `toast`) jsou globální funkce z hub.js. */
(function (global) {
  'use strict';

  const STAV = new WeakMap();      // tab → {polozky, blok, projekt, chat, at}
  const PRUHY = new WeakMap();     // tab → {row, opts}

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  const ic = (n) => (typeof global.icon === 'function' ? global.icon(n) : '');
  const volej = (path, body) => global.api(path, body);
  const hlaska = (t) => { if (typeof global.toast === 'function') global.toast(t); };
  const jmeno = (p) => String(p || '').replace(/\/+$/, '').split('/').pop() || p;

  function css() {
    if (document.getElementById('kx-css')) return;
    const s = document.createElement('style');
    s.id = 'kx-css';
    s.textContent = `
.kx-pruh { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 2px 0 7px; }
.kx-pruh[hidden] { display: none; }
.kx-stitek { font-size: 11px; color: var(--dim); margin-right: 2px; }
.kx-cip { display: inline-flex; align-items: center; gap: 5px; max-width: 230px; padding: 3px 3px 3px 7px;
  border-radius: 8px; background: var(--bg-card); border: 1px solid var(--border); font-size: 11.5px; color: var(--fg-bright); }
.kx-cip .ico { width: 13px; height: 13px; flex: none; fill: currentColor; opacity: .75; }
.kx-cip.novy { border-color: var(--accent); }
.kx-cip.chybi { opacity: .55; text-decoration: line-through; }
.kx-cip-n { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kx-cip-p { font-size: 10px; color: var(--dim); border: 1px solid var(--border); border-radius: 5px; padding: 0 4px; }
.kx-cip-x, .kx-pridej { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px;
  padding: 0; border: none; border-radius: 6px; background: none; color: var(--dim); cursor: pointer; flex: none; }
.kx-cip-x:hover, .kx-pridej:hover { background: var(--card-hover); color: var(--fg-bright); }
.kx-cip-x .ico, .kx-pridej .ico { width: 12px; height: 12px; fill: currentColor; }
.kx-bublina { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
.kx-bublina .kx-cip { padding-right: 7px; }
.kx-modal { position: fixed; inset: 0; z-index: 9000; display: flex; align-items: center; justify-content: center;
  background: rgba(0,0,0,.45); }
.kx-okno { width: min(640px, calc(100vw - 24px)); max-height: calc(100vh - 40px); display: flex; flex-direction: column;
  background: var(--bg-sidebar); color: var(--fg); border: 1px solid var(--border); border-radius: 12px;
  box-shadow: 0 12px 40px rgba(0,0,0,.4); overflow: hidden; font-size: 13px; }
.kx-hlava { display: flex; align-items: center; gap: 8px; padding: 12px 14px 4px; }
.kx-hlava b { font-size: 15px; color: var(--fg-bright); flex: 1; }
.kx-pozn { margin: 0; padding: 0 14px 8px; color: var(--dim); font-size: 12px; line-height: 1.45; }
.kx-koreny { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 14px 8px; }
.kx-koreny button, .kx-tl { padding: 4px 9px; border-radius: 7px; border: 1px solid var(--border); background: var(--bg-card);
  color: var(--fg); cursor: pointer; font: inherit; font-size: 12px; }
.kx-koreny button:hover, .kx-tl:hover { border-color: var(--accent); color: var(--fg-bright); }
.kx-cesta { display: flex; align-items: center; gap: 6px; padding: 0 14px 8px; }
.kx-kde { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; direction: rtl; text-align: left;
  color: var(--fg-bright); font-family: ui-monospace, monospace; font-size: 12px; }
.kx-hledat { margin: 0 14px 8px; padding: 7px 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg);
  color: var(--fg-bright); font: inherit; outline: none; }
.kx-hledat:focus { border-color: var(--accent); }
.kx-seznam { flex: 1; min-height: 160px; overflow: auto; margin: 0 14px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg); }
.kx-radek { display: flex; align-items: center; gap: 8px; padding: 6px 9px; cursor: pointer; border-bottom: 1px solid var(--border); }
.kx-radek:last-child { border-bottom: none; }
.kx-radek:hover { background: var(--card-hover); }
.kx-radek.on { background: color-mix(in srgb, var(--accent) 14%, transparent); }
.kx-radek input { margin: 0; flex: none; }
.kx-radek .ico { width: 15px; height: 15px; flex: none; fill: currentColor; opacity: .7; }
.kx-radek-n { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--fg-bright); }
.kx-radek-d { color: var(--dim); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 45%; }
.kx-prazdno { padding: 18px; color: var(--dim); text-align: center; }
.kx-vybrano { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 14px 0; }
.kx-vybrano:empty { display: none; }
.kx-paticka { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; padding: 10px 14px; }
.kx-paticka label { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; }
.kx-paticka .kx-mezera { flex: 1; }
.kx-okno .kx-pridat { padding: 7px 14px; border-radius: 8px; border: none; background: var(--kontrast, #fff); color: var(--kontrast-na, #000);
  font: inherit; font-weight: 600; cursor: pointer; min-width: 80px; }
.kx-okno .kx-pridat:disabled { opacity: .4; cursor: default; }
.kx-ted { border-top: 1px solid var(--border); padding: 9px 14px 12px; max-height: 32vh; overflow: auto; }
.kx-ted-h { font-size: 12px; color: var(--dim); margin-bottom: 6px; }
.kx-ted-r { display: flex; align-items: center; gap: 8px; padding: 4px 0; }
.kx-ted-r .ico { width: 14px; height: 14px; fill: currentColor; opacity: .7; flex: none; }
.kx-ted-r .kx-radek-n { font-size: 12.5px; }
@media (max-width: 520px) {
  .kx-modal { align-items: stretch; }
  .kx-okno { width: 100vw; max-height: none; height: 100%; border-radius: 0; }
}`;
    document.head.appendChild(s);
  }

  /* ── stav chatu ────────────────────────────────────────────────────────── */

  /* Úvodní obrazovka: chat ještě není, vybrané se drží tady a přenese se do
     nového chatu (hub.js openTab → zpráva `open` → Hub.open → core.cmd_agent). */
  const UVOD = {uvod: true, id: 'uvod'};
  let CEKA = [];

  function stavUvodu() {
    return {polozky: CEKA.slice(), blok: '', projekt: '', chat: '', at: Date.now()};
  }

  async function nacti(tab, pokus) {
    if (tab === UVOD) { uloz(tab, stavUvodu()); return stavUvodu(); }
    if (tab && !tab.id && !tab.exited && (pokus || 0) < 40) {
      // Bublina vzniká dřív, než server tabu přidělí id (zpráva `opened`) —
      // pokračování nebo kopie s kontextem ho pak ukáže hned, ne až po kliknutí do pole.
      setTimeout(() => nacti(tab, (pokus || 0) + 1), 500);
      return null;
    }
    if (!tab || !tab.id) return null;
    try {
      const r = await volej('kontext-soubory?tab=' + encodeURIComponent(tab.id));
      uloz(tab, r);
      return r;
    } catch (_) {
      return null;             // tab bez chatu, server se restartuje — pruh prostě nic neukáže
    }
  }

  function uloz(tab, r) {
    if (!r || !Array.isArray(r.polozky)) return;
    STAV.set(tab, {polozky: r.polozky, blok: r.blok || '', projekt: r.projekt || '', chat: r.chat || '', at: Date.now()});
    kresliPruh(tab);
  }

  async function akce(tab, telo) {
    if (tab === UVOD) {
      if (telo.akce === 'pridat') {
        for (const c of telo.cesty || []) {
          if (CEKA.some((p) => p.cesta === c) || CEKA.length >= 40) continue;
          CEKA.push({cesta: c, nazev: jmeno(c), slozka: !!(telo.slozky || {})[c], rozsah: 'chat', novy: false, chybi: false});
        }
      } else if (telo.akce === 'odebrat') {
        CEKA = CEKA.filter((p) => p.cesta !== telo.cesta);
      }
      const r = stavUvodu();
      uloz(tab, r);
      return Object.assign(r, {chyby: []});
    }
    const r = await volej('kontext-soubory', Object.assign({tab: tab.id}, telo));
    uloz(tab, r);
    if (r.chyby && r.chyby.length) hlaska(r.chyby.join(' '));
    return r;
  }

  /* Blok k odesílané zprávě: cesty, které běžící Claude ještě nezná (přidané až
     po jeho spuštění). Ostatní dostal při spuštění v pokynech. */
  function blok(tab) {
    const st = STAV.get(tab);
    if (!st || !st.blok) return {text: '', cesty: []};
    return {text: st.blok, cesty: st.polozky.filter((p) => p.novy && !p.chybi).map((p) => p.cesta)};
  }

  function ohlaseno(tab, cesty) {
    if (!tab || !tab.id || !cesty || !cesty.length) return;
    const st = STAV.get(tab);
    // Hned i tady: druhá zpráva odeslaná dřív, než server odpoví, už blok nenese.
    if (st) {
      for (const p of st.polozky) if (cesty.includes(p.cesta)) p.novy = false;
      st.blok = '';
      kresliPruh(tab);
    }
    akce(tab, {akce: 'ohlaseno', cesty}).catch(() => {});
  }

  /* ── pruh nad polem v bublině ─────────────────────────────────────────── */

  function cip(p, {x, pin} = {}) {
    const c = el('span', 'kx-cip' + (p.novy ? ' novy' : '') + (p.chybi ? ' chybi' : ''));
    c.title = p.cesta + (p.chybi ? '\nSoubor už na disku není.' : '') +
      (p.rozsah === 'projekt' ? '\nVe všech chatech tohohle projektu.' : '') +
      (p.novy ? '\nClaude ho zatím nezná — cesta půjde s další zprávou.' : '');
    c.insertAdjacentHTML('beforeend', ic(p.slozka ? 'i-folder' : 'i-soubor'));
    c.appendChild(el('span', 'kx-cip-n', p.nazev || jmeno(p.cesta)));
    if (pin && p.rozsah === 'projekt') c.appendChild(el('span', 'kx-cip-p', 'projekt'));
    if (x) {
      const b = el('button', 'kx-cip-x');
      b.type = 'button';
      b.title = 'Odebrat z kontextu';
      b.innerHTML = ic('i-close');
      b.onclick = (ev) => { ev.preventDefault(); ev.stopPropagation(); x(); };
      c.appendChild(b);
    }
    return c;
  }

  function pripoj(tab, opts) {
    css();
    const row = el('div', 'kx-pruh');
    row.hidden = true;
    opts.box.insertBefore(row, opts.pred || opts.box.firstChild);
    PRUHY.set(tab, {row, opts});
    nacti(tab);
    // Po návratu do pole: stav se mohl změnit jinde (druhé okno, probuzení tabu).
    let posledni = 0;
    opts.input.addEventListener('focus', () => {
      if (Date.now() - posledni < 8000) return;
      posledni = Date.now();
      nacti(tab);
    });
  }

  function kresliPruh(tab) {
    if (tab === UVOD) pripojUvod();
    const p = PRUHY.get(tab);
    const st = STAV.get(tab);
    if (!p) return;
    const polozky = (st && st.polozky) || [];
    const bylo = !p.row.hidden;
    p.row.textContent = '';
    p.row.hidden = !polozky.length;
    if (polozky.length) {
      const s = el('span', 'kx-stitek', 'V kontextu:');
      s.title = 'Claude má jen cesty a soubory si čte sám, když je potřebuje.';
      p.row.appendChild(s);
      for (const it of polozky) {
        p.row.appendChild(cip(it, {pin: true, x: () => odeber(tab, it)}));
      }
      const plus = el('button', 'kx-pridej');
      plus.type = 'button';
      plus.title = 'Přidat další soubory nebo složky';
      plus.innerHTML = ic('i-plus');
      plus.onclick = (ev) => { ev.preventDefault(); otevri(tab); };
      p.row.appendChild(plus);
    }
    if (bylo !== !p.row.hidden || polozky.length) { try { p.opts.prekresli(); } catch (_) { /* bublina už není */ } }
  }

  async function odeber(tab, it) {
    try {
      await akce(tab, {akce: 'odebrat', cesta: it.cesta, rozsah: it.rozsah});
    } catch (e) {
      hlaska('Odebrat se nepovedlo: ' + (e && e.message ? e.message : e));
    }
  }

  /* ── výběr souborů a složek ───────────────────────────────────────────── */

  let OKNO = null;

  function zavri() {
    if (!OKNO) return;
    OKNO.el.remove();
    document.removeEventListener('keydown', OKNO.klavesa, true);
    const t = OKNO.tab;
    OKNO = null;
    const p = PRUHY.get(t);
    if (p && p.opts.input) p.opts.input.focus({preventScroll: true});
  }

  function otevri(tab) {
    if (!tab || !tab.id) { hlaska('Kontext jde přidat jen do chatu s Claudem.'); return; }
    if (tab === UVOD) pripojUvod();
    css();
    zavri();
    const m = el('div', 'kx-modal');
    m.innerHTML = `
      <div class="kx-okno" role="dialog" aria-label="Přidat ke kontextu">
        <div class="kx-hlava"><b>Přidat ke kontextu</b><button class="kx-pridej kx-zavrit" title="Zavřít (Esc)">${ic('i-close')}</button></div>
        <p class="kx-pozn">Claude dostane jen cestu a soubor si přečte sám, až ho bude potřebovat — nic se nenahrává,
          takže nevadí ani velké soubory. Do paměti ani do Obsidianu se nic neukládá.</p>
        <div class="kx-koreny"></div>
        <div class="kx-cesta">
          <button class="kx-tl kx-nahoru" title="O složku výš">↑</button>
          <span class="kx-kde"></span>
          <button class="kx-tl kx-celou" title="Do kontextu celou tuhle složku">Vybrat tuhle složku</button>
        </div>
        <input class="kx-hledat" type="search" spellcheck="false" autocomplete="off"
               placeholder="Hledat v téhle složce i hlouběji… (nebo vlož celou cestu)">
        <div class="kx-seznam"></div>
        <div class="kx-vybrano"></div>
        <div class="kx-paticka">
          <label><input type="radio" name="kx-rozsah" value="chat" checked> Jen tenhle chat</label>
          <label class="kx-projekt"><input type="radio" name="kx-rozsah" value="projekt"> <span></span></label>
          <span class="kx-mezera"></span>
          <button class="kx-pridat" disabled>Přidat</button>
        </div>
        <div class="kx-ted"></div>
      </div>`;
    document.body.appendChild(m);
    const q = (s) => m.querySelector(s);
    const ok = {el: m, tab, kde: '', vybrane: new Map(), poradi: 0};
    OKNO = ok;
    ok.klavesa = (ev) => {
      if (OKNO !== ok) return;
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); zavri(); }
    };
    document.addEventListener('keydown', ok.klavesa, true);
    m.addEventListener('mousedown', (ev) => { if (ev.target === m) zavri(); });
    q('.kx-zavrit').onclick = zavri;

    const seznam = q('.kx-seznam');
    const hledat = q('.kx-hledat');
    const pridat = q('.kx-pridat');

    const st = STAV.get(tab);
    // Projekt = složka chatu (ne domov — to by byl výchozí kontext pro každý chat).
    const projekt = (st && st.projekt) || '';
    const lblP = q('.kx-projekt');
    if (projekt && tab !== UVOD) {
      lblP.querySelector('span').textContent = 'Všechny chaty v projektu ' + jmeno(projekt);
      lblP.title = 'Výchozí kontext pro každý chat ve složce ' + projekt;
    } else {
      lblP.hidden = true;
    }

    function kresliVybrane() {
      const box = q('.kx-vybrano');
      box.textContent = '';
      for (const [cesta, slozka] of ok.vybrane) {
        box.appendChild(cip({cesta, nazev: jmeno(cesta), slozka}, {x: () => { ok.vybrane.delete(cesta); kresliVybrane(); kresliRadky(); }}));
      }
      pridat.disabled = !ok.vybrane.size;
      pridat.textContent = ok.vybrane.size ? 'Přidat (' + ok.vybrane.size + ')' : 'Přidat';
    }

    function prepni(p) {
      if (ok.vybrane.has(p.cesta)) ok.vybrane.delete(p.cesta);
      else ok.vybrane.set(p.cesta, !!p.slozka);
      kresliVybrane();
      kresliRadky();
    }

    let radky = [];
    function kresliRadky(prazdne) {
      seznam.textContent = '';
      if (!radky.length) { seznam.appendChild(el('div', 'kx-prazdno', prazdne || 'Nic tu není.')); return; }
      for (const p of radky) {
        const r = el('div', 'kx-radek' + (ok.vybrane.has(p.cesta) ? ' on' : ''));
        const box = el('input');
        box.type = 'checkbox';
        box.checked = ok.vybrane.has(p.cesta);
        box.title = p.slozka ? 'Vybrat celou složku' : 'Vybrat soubor';
        box.onclick = (ev) => { ev.stopPropagation(); prepni(p); };
        r.appendChild(box);
        r.insertAdjacentHTML('beforeend', ic(p.slozka ? 'i-folder' : 'i-soubor'));
        r.appendChild(el('span', 'kx-radek-n', p.rel ? p.rel.replace(/\/$/, '') : p.nazev));
        r.appendChild(el('span', 'kx-radek-d', p.slozka ? 'otevřít ›' : (p.velikost || '')));
        r.title = p.cesta;
        // Klik na složku do ní vleze, na soubor ho vybere.
        r.onclick = () => { if (p.slozka) jdi(p.cesta); else prepni(p); };
        seznam.appendChild(r);
      }
    }

    async function jdi(cesta) {
      const moje = ++ok.poradi;
      hledat.value = '';
      let r;
      try {
        r = await volej('kontext-soubory', {akce: 'vypis', cesta: cesta || ''});
      } catch (e) {
        if (moje === ok.poradi) { radky = []; kresliRadky('Složku se nepodařilo načíst: ' + e.message); }
        return;
      }
      if (moje !== ok.poradi || OKNO !== ok) return;
      ok.kde = r.path;
      ok.rodic = r.parent;
      // Dlouhá cesta se zkracuje zleva (rtl); značky LRM drží lomítka na svém místě.
      q('.kx-kde').textContent = '\u200E' + r.path + '\u200E';
      q('.kx-kde').title = r.path;
      q('.kx-nahoru').disabled = !r.parent;
      const kor = q('.kx-koreny');
      kor.textContent = '';
      for (const k of r.roots || []) {
        const b = el('button', null, k.nazev);
        b.title = k.cesta;
        b.onclick = () => jdi(k.cesta);
        kor.appendChild(b);
      }
      radky = r.polozky || [];
      kresliRadky(r.cut ? '' : 'Složka je prázdná.');
    }

    let hT = null;
    async function hledej() {
      const text = hledat.value.trim();
      if (!text) { jdi(ok.kde); return; }
      if (/^[\/~]/.test(text)) return;          // celá cesta — Enter na ni skočí
      const moje = ++ok.poradi;
      let r;
      try {
        r = await volej('kontext-soubory', {akce: 'hledat', cesta: ok.kde, q: text});
      } catch (e) {
        return;
      }
      if (moje !== ok.poradi || OKNO !== ok) return;
      radky = r.polozky || [];
      kresliRadky('Nic nenalezeno.');
    }
    hledat.addEventListener('input', () => { clearTimeout(hT); hT = setTimeout(hledej, 160); });
    hledat.addEventListener('keydown', async (ev) => {
      if (ev.key !== 'Enter') return;
      ev.preventDefault();
      const text = hledat.value.trim();
      if (/^[\/~]/.test(text)) {
        // Vložená celá cesta: složka se otevře, soubor se rovnou vybere.
        try {
          const r = await volej('kontext-soubory', {akce: 'vypis', cesta: text});
          const cil = text.replace(/\/+$/, '');
          if (r.path === cil || (text.startsWith('~') && r.path.endsWith(cil.slice(1)))) { jdi(r.path); return; }
          const nadrazena = cil.slice(0, cil.lastIndexOf('/')) || '/';
          const r2 = await volej('kontext-soubory', {akce: 'vypis', cesta: nadrazena});
          const s = (r2.polozky || []).find((p) => p.cesta === cil || p.cesta.endsWith('/' + jmeno(cil)));
          if (s && r2.path === nadrazena) { ok.vybrane.set(s.cesta, !!s.slozka); kresliVybrane(); jdi(r2.path); return; }
          hlaska('Tahle cesta tu není nebo do kontextu nesmí.');
        } catch (e) { hlaska(e.message); }
      } else if (radky.length === 1) {
        prepni(radky[0]);
      }
    });
    q('.kx-nahoru').onclick = () => { if (ok.rodic) jdi(ok.rodic); };
    q('.kx-celou').onclick = () => { if (ok.kde) { ok.vybrane.set(ok.kde, true); kresliVybrane(); } };

    pridat.onclick = async () => {
      if (!ok.vybrane.size) return;
      pridat.disabled = true;
      const rozsah = (m.querySelector('input[name=kx-rozsah]:checked') || {}).value || 'chat';
      try {
        const r = await akce(tab, {akce: 'pridat', cesty: [...ok.vybrane.keys()], rozsah,
                                   slozky: Object.fromEntries(ok.vybrane)});
        const n = ok.vybrane.size - ((r.chyby || []).length);
        ok.vybrane.clear();
        kresliVybrane();
        kresliRadky();
        kresliTed();
        if (n > 0) hlaska(n === 1 ? 'Přidáno do kontextu.' : 'Přidáno do kontextu: ' + n + '.');
        if (!(r.chyby || []).length) zavri();
      } catch (e) {
        hlaska('Přidat se nepovedlo: ' + (e && e.message ? e.message : e));
        pridat.disabled = false;
      }
    };

    function kresliTed() {
      const box = q('.kx-ted');
      if (!box) return;
      const s = STAV.get(tab);
      const pol = (s && s.polozky) || [];
      box.textContent = '';
      box.hidden = !pol.length;
      if (!pol.length) return;
      box.appendChild(el('div', 'kx-ted-h', 'V kontextu teď (' + pol.length + ')'));
      for (const p of pol) {
        const r = el('div', 'kx-ted-r');
        r.insertAdjacentHTML('beforeend', ic(p.slozka ? 'i-folder' : 'i-soubor'));
        const n = el('span', 'kx-radek-n', p.cesta + (p.chybi ? ' (už není)' : ''));
        n.title = p.cesta;
        r.appendChild(n);
        if (projekt) {
          const pr = el('button', 'kx-tl', p.rozsah === 'projekt' ? 'celý projekt' : 'jen chat');
          pr.title = p.rozsah === 'projekt' ? 'Teď ve všech chatech projektu — klik: jen pro tenhle chat'
                                            : 'Teď jen v tomhle chatu — klik: pro všechny chaty projektu';
          pr.onclick = async () => {
            try {
              await akce(tab, {akce: 'presun', cesta: p.cesta, rozsah: p.rozsah === 'projekt' ? 'chat' : 'projekt'});
              kresliTed();
            } catch (e) { hlaska(e.message); }
          };
          r.appendChild(pr);
        }
        const x = el('button', 'kx-cip-x');
        x.title = 'Odebrat z kontextu';
        x.innerHTML = ic('i-close');
        x.onclick = async () => { await odeber(tab, p); kresliTed(); };
        r.appendChild(x);
        box.appendChild(r);
      }
    }

    kresliVybrane();
    nacti(tab).then(() => { if (OKNO === ok) kresliTed(); });
    jdi(projekt || (tab !== UVOD && tab.path) || '');
    setTimeout(() => hledat.focus(), 30);
  }

  /* Čipy do bubliny ve čtení: Claude dostal jen cesty. */
  function cipyBubliny(cesty) {
    css();
    const box = el('div', 'kx-bublina');
    for (const c of cesty || []) {
      const slozka = /\/$/.test(c);
      const k = cip({cesta: c, nazev: jmeno(c), slozka});
      k.title = c + '\nV kontextu — Claude dostal jen cestu.';
      box.appendChild(k);
    }
    return box;
  }

  // Zpráva bez bloku cest (historie zadání v composer.js). Tvar bloku: hub/kontext_soubory.py, blok().
  const BLOK_RE = /\n*\[Soubory v kontextu — Aladin\]\n(?:- [^\n]*\n)+Obsah ti nikdo[^\n]*/;
  const bezBloku = (text) => String(text || '').replace(BLOK_RE, '');

  /* ── úvodní obrazovka (hub.js welcomeBar) ─────────────────────────────── */

  function pripojUvod() {
    css();
    if (PRUHY.get(UVOD) && document.body.contains(PRUHY.get(UVOD).row)) return;
    const atts = document.getElementById('welcome-prompt-atts');
    if (!atts || !atts.parentNode) return;
    const row = el('div', 'kx-pruh');
    row.hidden = true;
    row.title = 'Přenese se do nového chatu, který odsud založíš.';
    atts.parentNode.insertBefore(row, atts);
    const input = document.getElementById('welcome-prompt-input');
    PRUHY.set(UVOD, {row, opts: {input, prekresli: () => {}}});
  }

  /* Cesty vybrané na úvodu pro zprávu `open` nového chatu — jednou, pak se vyprázdní. */
  function vezmiUvod() {
    const out = CEKA.map((p) => p.cesta);
    if (out.length) {
      CEKA = [];
      uloz(UVOD, stavUvodu());
    }
    return out;
  }

  /* ── našeptávač `@/cesta` a `@~/cesta` (composer.js) ──────────────────── */

  async function naseptej(q) {
    const r = await volej('kontext-soubory', {akce: 'naseptat', q});
    return (r && Array.isArray(r.polozky)) ? r.polozky : [];
  }

  async function pridejCesty(tab, cesty) {
    try {
      const r = await akce(tab, {akce: 'pridat', cesty, rozsah: 'chat'});
      if (!(r.chyby || []).length) hlaska('Přidáno do kontextu: ' + cesty.map(jmeno).join(', '));
      return r;
    } catch (e) {
      hlaska('Přidat do kontextu se nepovedlo: ' + (e && e.message ? e.message : e));
      return null;
    }
  }

  global.HubKontext = {pripoj, otevri, blok, ohlaseno, nacti, cipyBubliny, bezBloku, naseptej, pridejCesty,
                       otevriUvod: () => otevri(UVOD), vezmiUvod, stav: (tab) => STAV.get(tab) || null};
})(window);
