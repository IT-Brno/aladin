/* Prohlídka Aladina: pár kroků, které ukážou, co kde je.
 *
 * Spouští se po úvodním průvodci v prostoru (onboarding.js uloží objednávku
 * do localStorage a stránka se načte znovu), z menu vpravo nahoře nebo
 * z Nastavení → Průvodce a prohlídka. Každý krok míří na prvek stránky
 * (první viditelný z několika selektorů — na telefonu je rozložení jiné);
 * když žádný vidět není, ukáže se bublina uprostřed. Nic se tu nemění,
 * jen ukazuje. */
(function (global) {
  'use strict';

  const OBJEDNAVKA = 'hub-prohlidka';

  const KROKY = [
    {m: 'to-01', t: 'Vítej v Aladinovi', x: 'Za minutku ti ukážu, co kde je. Kdykoli můžeš skončit a prohlídku si pustit znovu z menu vpravo nahoře.'},
    {m: 'to-02', s: ['#welcome-prompt-input', '.composer textarea', 'textarea'],
     t: 'Sem píšeš', x: 'Napiš Claudovi, co potřebuješ — normálně česky, jako kolegovi. Soubor nebo obrázek přidáš přetažením nebo sponkou. Enter odešle.'},
    {m: 'to-03', s: ['#btn-drawer-new', '#btn-new-top'],
     t: 'Nový chat', x: 'Každé téma do vlastního chatu. Claude si v něm pamatuje, o čem jste se bavili.'},
    {m: 'to-04', s: ['#chats-view', '.section-head', '#btn-drawer'],
     t: 'Tvoje chaty', x: 'Tady najdeš rozepsané chaty. Chat běží dál, i když zavřeš okno — výsledek tu na tebe počká. Hledat jde nahoře v panelu.'},
    {m: 'to-05', s: ['#btn-settings', '#btn-drawer-nastaveni'],
     t: 'Nastavení', x: 'Vzhled, napojení služeb (Google, kalendář…), oznámení a hlas. Když Claude má pracovat s tvými e-maily nebo dokumenty, připoj je v Napojení. Najdeš tu i tuhle prohlídku znovu.'},
    {m: 'to-06', s: ['#btn-stats'],
     t: 'Statistiky', x: 'Kolik jsi toho s Claudem udělal — a kolik ti zbývá z týdenního limitu.'},
    {m: 'to-07', s: ['#btn-stazeni', '#btn-menu', '#btn-drawer-menu'],
     t: 'Stažení', x: 'Aplikace do počítače (Windows, Mac, Linux), rozšíření do prohlížeče, které vidí stránku, na které jsi, a Aladin v telefonu.'},
    {m: 'to-08', t: 'Pár rad na cestu', x: 'Piš konkrétně, co chceš a pro koho. Než Claude udělá něco důležitého, zeptá se tě. A když se ti něco nelíbí, prostě mu to napiš — opraví to.', konec: 'Jdu na to'},
  ];

  let root = null, krok = 0, kroky = [];

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function viditelny(n) {
    if (!n) return false;
    const r = n.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) return false;
    const st = getComputedStyle(n);
    return st.visibility !== 'hidden' && st.display !== 'none' && st.opacity !== '0';
  }

  function cil(k) {
    for (const s of k.s || []) {
      for (const n of document.querySelectorAll(s)) {
        if (viditelny(n) && !n.closest('.prl')) return n;
      }
    }
    return null;
  }

  function start() {
    stop();
    try { localStorage.removeItem(OBJEDNAVKA); } catch (_) { /* nic */ }
    // Kroky, jejichž prvek není (a nemají text bez cíle), se vynechají.
    kroky = KROKY.filter((k) => !k.s || cil(k));
    krok = 0;
    root = el('div', 'prl');
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-label', 'Prohlídka Aladina');
    root.appendChild(el('div', 'prl-spot'));
    const bub = el('div', 'prl-bub');
    bub.append(el('div', 'prl-media'), el('div', 'prl-n'), el('div', 'prl-t'), el('div', 'prl-x'));
    const foot = el('div', 'prl-foot');
    const konec = el('button', 'btn ghost prl-konec', 'Ukončit');
    const zpet = el('button', 'btn ghost prl-zpet', 'Zpět');
    const dal = el('button', 'btn primary prl-dal', 'Dál');
    for (const b of [konec, zpet, dal]) b.type = 'button';
    konec.onclick = stop;
    zpet.onclick = () => { if (krok > 0) { krok--; ukaz(); } };
    dal.onclick = () => { if (krok < kroky.length - 1) { krok++; ukaz(); } else stop(); };
    foot.append(konec, el('span', 'spacer'), zpet, dal);
    bub.appendChild(foot);
    root.appendChild(bub);
    document.body.appendChild(root);
    addEventListener('resize', ukaz);
    addEventListener('keydown', klavesy, true);
    ukaz();
    dal.focus();
  }

  function klavesy(ev) {
    if (!root) return;
    if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); stop(); }
    else if (ev.key === 'ArrowRight') root.querySelector('.prl-dal').click();
    else if (ev.key === 'ArrowLeft') root.querySelector('.prl-zpet').click();
  }

  function ukaz() {
    if (!root) return;
    const k = kroky[krok];
    root.querySelector('.prl-n').textContent = `${krok + 1} / ${kroky.length}`;
    root.querySelector('.prl-t').textContent = k.t;
    root.querySelector('.prl-x').textContent = k.x;
    root.querySelector('.prl-zpet').style.visibility = krok === 0 ? 'hidden' : '';
    root.querySelector('.prl-dal').textContent = krok === kroky.length - 1 ? (k.konec || 'Hotovo') : 'Dál';
    const spot = root.querySelector('.prl-spot');
    const bub = root.querySelector('.prl-bub');
    ukazka(k);
    const n = cil(k);
    bub.style.left = bub.style.top = '';
    bub.classList.remove('mala', 'bez');
    if (!n) {
      spot.hidden = true;
      root.classList.add('stred');
      return;
    }
    root.classList.remove('stred');
    spot.hidden = false;
    const r = n.getBoundingClientRect();
    const pad = 6;
    Object.assign(spot.style, {left: (r.left - pad) + 'px', top: (r.top - pad) + 'px',
                               width: (r.width + 2 * pad) + 'px', height: (r.height + 2 * pad) + 'px'});
    // Bublina nesmí zakrýt, na co ukazuje: pod prvek, nad něj, vpravo, vlevo.
    // Když se nikam nevejde, zmenší se ukázka, a až nakonec se schová.
    for (const velikost of ['', 'mala', 'bez']) {
      bub.classList.remove('mala', 'bez');
      if (velikost) bub.classList.add(velikost);
      const misto = vejde(r, bub.offsetWidth, bub.offsetHeight, pad + 10);
      if (misto) {
        bub.style.left = misto[0] + 'px';
        bub.style.top = misto[1] + 'px';
        return;
      }
    }
    // Prvek přes celé okno: bublina dole uprostřed, ukázka malá.
    bub.classList.remove('bez');
    bub.classList.add('mala');
    bub.style.left = Math.max(12, (innerWidth - bub.offsetWidth) / 2) + 'px';
    bub.style.top = Math.max(12, innerHeight - bub.offsetHeight - 12) + 'px';
  }

  function vejde(r, bw, bh, mezera) {
    const vod = (x) => Math.min(Math.max(12, x), innerWidth - bw - 12);
    const svis = (y) => Math.min(Math.max(12, y), innerHeight - bh - 12);
    const stredX = vod(r.left + r.width / 2 - bw / 2);
    const stredY = svis(r.top + r.height / 2 - bh / 2);
    if (r.bottom + mezera + bh <= innerHeight - 12) return [stredX, r.bottom + mezera];
    if (r.top - mezera - bh >= 12) return [stredX, r.top - mezera - bh];
    if (r.right + mezera + bw <= innerWidth - 12) return [r.right + mezera, stredY];
    if (r.left - mezera - bw >= 12) return [r.left - mezera - bw, stredY];
    return null;
  }

  function ukazka(k) {
    const misto = root.querySelector('.prl-media');
    const P = global.HubPruvodce;
    if (!P) return;
    const stara = misto.firstChild;
    if (stara && stara.dataset.klic === P.klic(k.m)) return;
    misto.textContent = '';
    const nova = P.ukazka(k.m);
    if (nova) misto.appendChild(nova);
  }

  function stop() {
    if (root) root.remove();
    root = null;
    removeEventListener('resize', ukaz);
    removeEventListener('keydown', klavesy, true);
  }

  /* Po načtení stránky: prohlídka objednaná průvodcem (chvíli počká, než se
     dokreslí panel s chaty). */
  function poNacteni() {
    let chce = false;
    try { chce = localStorage.getItem(OBJEDNAVKA) === 'start'; } catch (_) { /* nic */ }
    if (chce) setTimeout(start, 900);
  }

  global.HubProhlidka = {start, stop, poNacteni};
})(window);
