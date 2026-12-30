/* PDF přímo v okně a stažení souboru, ze kterého se dá vrátit.
 *
 * Appka na ploše iPhonu nemá tlačítko zpět: klik na stažení v ní přes celou
 * obrazovku otevřel systémový náhled souboru a k Aladinovi se nešlo vrátit
 * jinak než appku zabít. Proto:
 *   HubNahledSouboru.otevri(url, nazev, opts) – PDF v okně appky (pdf.js),
 *       s listováním, zvětšením a tlačítkem Zpět; funguje všude stejně,
 *       i na Androidu, kde prohlížeč PDF ve stránce neumí,
 *   HubNahledSouboru.stahni(url, nazev, hlaska) – true, když stažení převzal
 *       (iPhone a iPad z plochy: nabídka systému Uložit do Souborů, Otevřít v…);
 *       jinde vrátí false a stahuje se jako dřív.
 * Knihovna pdf.js (vendor/pdf.js, 1,8 MB) se načte až s prvním PDF. */
'use strict';

(function (global) {
  const MAX_SIRKA = 900;
  const TYPY = {pdf: 'application/pdf', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif',
                webp: 'image/webp', txt: 'text/plain', csv: 'text/csv', html: 'text/html', mp3: 'audio/mpeg',
                mp4: 'video/mp4', zip: 'application/zip', ics: 'text/calendar', vcf: 'text/vcard',
                docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation'};

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function tl(cls, titul, obsah, run) {
    const b = el('button', 'pdfn-btn' + (cls ? ' ' + cls : ''));
    b.type = 'button';
    b.title = titul;
    b.setAttribute('aria-label', titul);
    b.innerHTML = obsah;
    b.onclick = run;
    return b;
  }

  const umi = (cesta) => /\.pdf$/i.test(cesta || '');
  const pripona = (nazev) => (/\.([a-z0-9]+)$/i.exec(nazev || '') || ['', ''])[1].toLowerCase();

  async function nacti(url) {
    const r = await fetch(url, {credentials: 'same-origin'});
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.error || 'Soubor teď nejde načíst.');
    }
    return r;
  }

  /* ── stažení ───────────────────────────────────────────────────────────── */
  function zPlochyIos() {
    const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
                (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
    return ios && navigator.standalone === true && !!navigator.canShare && !!navigator.share;
  }

  async function sdilej(url, nazev, hlaska) {
    try {
      const blob = await (await nacti(url)).blob();
      const soubor = new File([blob], nazev, {type: TYPY[pripona(nazev)] || 'application/octet-stream'});
      if (!navigator.canShare({files: [soubor]})) throw new Error('Tenhle druh souboru telefon z appky uložit neumí — otevři Aladina v Safari.');
      try { await navigator.share({files: [soubor]}); } catch (e) {
        if (e.name === 'AbortError') return;                   // člověk nabídku zavřel
        if (e.name !== 'NotAllowedError' || !global.HubDialog) throw e;
        // Velký soubor se načítal déle, než jak dlouho platí klepnutí: chce to nové.
        if (await global.HubDialog.confirm(nazev, {title: 'Soubor je připravený', ok: 'Uložit nebo otevřít'})) {
          await navigator.share({files: [soubor]}).catch(() => {});
        }
      }
    } catch (e) {
      if (hlaska) hlaska(e.message || 'Soubor teď nejde uložit.');
    }
  }

  function stahni(url, nazev, hlaska) {
    if (!zPlochyIos()) return false;
    sdilej(url, nazev, hlaska);
    return true;
  }

  /* ── PDF ───────────────────────────────────────────────────────────────── */
  let knihovna = null;
  function pdfjs() {
    if (!knihovna) {
      const adresa = (n) => {
        const s = document.querySelector('script[data-lazy="' + n + '"]');
        return s ? s.src : '/vendor/' + n + '.js';
      };
      knihovna = import(adresa('pdf')).then((lib) => {
        lib.GlobalWorkerOptions.workerSrc = adresa('pdf-worker');
        return lib;
      }).catch((e) => { knihovna = null; throw e; });
    }
    return knihovna;
  }

  let otevreny = null;

  /* `opts.stahni()` = co udělá tlačítko Stáhnout. */
  async function otevri(url, nazev, opts) {
    opts = opts || {};
    if (otevreny) otevreny();
    const predtim = document.activeElement;
    const box = el('div', 'pdfn');
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-label', nazev);
    box.tabIndex = -1;
    const plocha = el('div', 'pdfn-plocha');
    const stav = el('div', 'pdfn-stav', 'Otevírám…');
    const pocet = el('span', 'pdfn-pocet');
    let doc = null, uloha = null, hlidac = null, zoom = 1, verze = 0, zavreno = false;
    const strany = [];                 // {box, n, platno, sirka, vyska}

    function zavri() {
      if (zavreno) return;
      zavreno = true;
      otevreny = null;
      if (hlidac) hlidac.disconnect();
      document.removeEventListener('keydown', klavesa, true);
      window.removeEventListener('resize', rozmer);
      box.remove();
      if (uloha) uloha.destroy().catch(() => {});
      if (predtim && predtim.focus && document.contains(predtim)) predtim.focus({preventScroll: true});
    }
    function klavesa(ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey || document.querySelector('.hd-wrap')) return;   // dialog je nahoře
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); zavri(); }
      else if (ev.key === '+' || ev.key === '=') zvetsi(1.25);
      else if (ev.key === '-') zvetsi(0.8);
    }
    const zpet = tl('pdfn-zpet', 'Zpět do Aladina (Esc)', '<svg class="ico"><use href="#i-back"/></svg><span>Zpět</span>', zavri);
    const bar = el('div', 'pdfn-bar');
    bar.append(zpet, el('span', 'pdfn-nazev', nazev), pocet,
               tl('', 'Zmenšit (−)', '<svg class="ico"><use href="#i-minus"/></svg>', () => zvetsi(0.8)),
               tl('', 'Zvětšit (+)', '<svg class="ico"><use href="#i-plus"/></svg>', () => zvetsi(1.25)));
    if (opts.stahni) bar.append(tl('', 'Stáhnout', '<svg class="ico"><use href="#i-download"/></svg>', opts.stahni));
    plocha.appendChild(stav);
    box.append(bar, plocha);
    document.body.appendChild(box);
    otevreny = zavri;
    document.addEventListener('keydown', klavesa, true);
    box.focus();

    const sirkaStrany = () => Math.max(120, Math.round(Math.min(plocha.clientWidth - 24, MAX_SIRKA) * zoom));
    function velikost(s) {
      const w = sirkaStrany();
      s.box.style.width = w + 'px';
      s.box.style.height = Math.round(w * s.vyska / s.sirka) + 'px';
    }
    function smaz(s) { s.kresleno = 0; s.box.textContent = ''; }

    // Kreslí se jen strany na dohled (a kousek kolem): telefon by dlouhý dokument v paměti neudržel.
    async function kresli(s) {
      if (s.kresleno === verze || zavreno) return;
      const moje = s.kresleno = verze;
      const plati = () => !zavreno && s.kresleno === moje && moje === verze;
      try {
        const strana = await doc.getPage(s.n);
        if (!plati()) return;
        const zaklad = strana.getViewport({scale: 1});
        s.sirka = zaklad.width; s.vyska = zaklad.height;
        velikost(s);
        const meritko = sirkaStrany() / zaklad.width;
        const vp = strana.getViewport({scale: meritko});
        // Safari kreslí nanejvýš 16 Mpx na jedno plátno.
        const dpr = Math.min(global.devicePixelRatio || 1, 2.5, Math.sqrt(16e6 / (vp.width * vp.height)));
        const platno = el('canvas');
        platno.width = Math.floor(vp.width * dpr);
        platno.height = Math.floor(vp.height * dpr);
        await strana.render({canvasContext: platno.getContext('2d'), viewport: vp,
                             transform: dpr === 1 ? null : [dpr, 0, 0, dpr, 0, 0]}).promise;
        if (!plati()) return;
        s.box.textContent = '';
        s.box.appendChild(platno);
        for (const a of await strana.getAnnotations()) {
          if (a.subtype !== 'Link' || !/^(https?|mailto|tel):/i.test(a.url || '') || !plati()) continue;
          const [x1, y1, x2, y2] = vp.convertToViewportRectangle(a.rect);
          const odkaz = el('a', 'pdfn-odkaz');
          odkaz.href = a.url; odkaz.target = '_blank'; odkaz.rel = 'noopener noreferrer'; odkaz.title = a.url;
          odkaz.style.cssText = `left:${Math.min(x1, x2)}px;top:${Math.min(y1, y2)}px;` +
            `width:${Math.abs(x2 - x1)}px;height:${Math.abs(y2 - y1)}px`;
          s.box.appendChild(odkaz);
        }
      } catch (e) {
        if (plati()) { s.box.textContent = ''; s.box.appendChild(el('div', 'pdfn-stav', 'Stranu ' + s.n + ' se nepodařilo vykreslit.')); }
      }
    }
    function prekresli() {
      const celkem = plocha.scrollHeight - plocha.clientHeight;
      const kde = celkem > 0 ? plocha.scrollTop / celkem : 0;
      verze++;
      for (const s of strany) velikost(s);
      plocha.scrollTop = kde * (plocha.scrollHeight - plocha.clientHeight);
      for (const s of strany) if (s.videt) kresli(s);
    }
    function zvetsi(k) {
      if (!doc) return;
      const nove = Math.max(0.5, Math.min(4, zoom * k));
      if (nove === zoom) return;
      zoom = nove;
      prekresli();
    }
    let casovac = null, posledniSirka = 0;
    function rozmer() {
      clearTimeout(casovac);
      casovac = setTimeout(() => {
        if (zavreno || !doc || plocha.clientWidth === posledniSirka) return;
        posledniSirka = plocha.clientWidth;
        prekresli();
      }, 150);
    }
    function ukazPocet() {
      const stred = plocha.scrollTop + plocha.clientHeight / 2;
      let n = 1;
      for (const s of strany) { if (s.box.offsetTop <= stred) n = s.n; else break; }
      pocet.textContent = n + ' / ' + strany.length;
    }

    try {
      const [lib, data] = await Promise.all([pdfjs(), nacti(url).then((r) => r.arrayBuffer())]);
      if (zavreno) return;
      uloha = lib.getDocument({data, isEvalSupported: false});
      doc = await uloha.promise;
      const prvni = (await doc.getPage(1)).getViewport({scale: 1});
      if (zavreno) return;
      stav.remove();
      verze = 1;
      posledniSirka = plocha.clientWidth;
      hlidac = new IntersectionObserver((zmeny) => {
        for (const z of zmeny) {
          const s = strany[z.target.dataset.n - 1];
          s.videt = z.isIntersecting;
          if (s.videt) kresli(s); else smaz(s);
        }
      }, {root: plocha, rootMargin: '800px 0px'});
      for (let n = 1; n <= doc.numPages; n++) {
        const s = {n, box: el('div', 'pdfn-strana'), sirka: prvni.width, vyska: prvni.height, kresleno: 0, videt: false};
        s.box.dataset.n = n;
        velikost(s);
        strany.push(s);
        plocha.appendChild(s.box);
        hlidac.observe(s.box);
      }
      ukazPocet();
      plocha.addEventListener('scroll', ukazPocet, {passive: true});
      window.addEventListener('resize', rozmer);
    } catch (e) {
      if (zavreno) return;
      console.warn('pdf:', e);
      stav.textContent = e.name === 'PasswordException' ? 'PDF je zamčené heslem. Stáhni ho a otevři v jiné aplikaci.'
        : e.name === 'InvalidPDFException' ? 'Tenhle soubor není platné PDF.'
          : (e.message || 'PDF teď nejde otevřít.');
      if (!stav.isConnected) plocha.appendChild(stav);
    }
  }

  global.HubNahledSouboru = {umi, otevri, stahni};
})(window);
