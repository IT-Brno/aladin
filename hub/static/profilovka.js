/* Profilovka (hub/profilovka.py, /api/profilovka).
 *
 * Kolečko vlevo dole a v Nastavení → Účet. V základu je v něm obrázek uživatele
 * ze systému, jinak iniciály. `vloz(prvek, inicialy)` kolečko naplní a drží ho
 * aktuální; `nastaveni()` je řádek do Nastavení → Účet s výměnou a ořezem.
 */
'use strict';

(function (global) {
  const VEL = 512;              // velikost uloženého čtverce
  const NAHLED = 280;           // plocha ořezu v okně
  let stav = {verze: '', zdroj: ''};
  let io = null;                // {api, toast, token}

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const adresa = () => '/api/profilovka-obr?v=' + stav.verze + '&t=' + encodeURIComponent(io ? io.token : '');

  function kresli(n) {
    if (n.dataset.pfVerze === stav.verze && n.firstChild) return;
    n.dataset.pfVerze = stav.verze;
    n.textContent = n.dataset.profilovka;
    n.classList.toggle('s-fotkou', !!stav.verze);
    if (!stav.verze) return;
    const img = el('img');
    img.alt = '';
    img.draggable = false;
    img.onload = () => { if (n.dataset.pfVerze === stav.verze) n.replaceChildren(img); };
    img.onerror = () => n.classList.remove('s-fotkou');
    img.src = adresa();
  }
  function vloz(n, inicialy) {
    n.dataset.profilovka = inicialy || '?';
    delete n.dataset.pfVerze;
    kresli(n);
    return n;
  }
  function prevezmi(d) {
    if (!d || d.error || d.verze === undefined) return;
    stav = d;
    document.querySelectorAll('[data-profilovka]').forEach(kresli);
    document.dispatchEvent(new CustomEvent('hub-profilovka'));
  }
  async function nacti() {
    try { prevezmi(await io.api('profilovka')); } catch (_) { /* starší hub — zůstanou iniciály */ }
  }
  async function akce(telo) {
    const d = await io.api('profilovka', telo);
    if (d && d.error) throw new Error(d.error);
    prevezmi(d);
    return d;
  }

  /* Obrázek (File, Blob nebo adresa) → <img> připravené ke kreslení. */
  function nactiObr(zdroj) {
    return new Promise((ano, ne) => {
      const url = typeof zdroj === 'string' ? zdroj : URL.createObjectURL(zdroj);
      const img = new Image();
      const uklid = () => { if (typeof zdroj !== 'string') setTimeout(() => URL.revokeObjectURL(url), 1000); };
      img.onload = () => { uklid(); ano(img); };
      img.onerror = () => { uklid(); ne(new Error('Tenhle obrázek prohlížeč neumí otevřít. Zkus PNG nebo JPG.')); };
      img.src = url;
    });
  }
  /* Výřez → base64. S průhledností PNG, jinak JPEG (fotka je tak desetkrát menší). */
  function vyrez(img, x, y, strana) {
    const c = el('canvas');
    c.width = c.height = VEL;
    const g = c.getContext('2d');
    g.imageSmoothingQuality = 'high';
    g.drawImage(img, x, y, strana, strana, 0, 0, VEL, VEL);
    const px = g.getImageData(0, 0, VEL, VEL).data;
    let pruhledne = false;
    for (let i = 3; i < px.length; i += 4) if (px[i] < 250) { pruhledne = true; break; }
    const png = pruhledne ? c.toDataURL('image/png') : '';
    if (png && png.length < 900000) return png;
    if (pruhledne) {                    // moc velké PNG: podklad místo průhlednosti
      g.globalCompositeOperation = 'destination-over';
      g.fillStyle = '#ffffff';
      g.fillRect(0, 0, VEL, VEL);
    }
    return c.toDataURL('image/jpeg', .9);
  }

  /* Okno s ořezem: tah posouvá, kolečko / posuvník přibližuje. Vrací base64, nebo null. */
  function orez(img) {
    return new Promise((hotovo) => {
      const wrap = el('div', 'onb pf-modal');
      wrap.setAttribute('role', 'dialog');
      wrap.setAttribute('aria-modal', 'true');
      wrap.setAttribute('aria-label', 'Oříznout profilovku');
      const box = el('div', 'onb-box pf-box');
      box.append(el('div', 'onb-title', 'Oříznout profilovku'), el('div', 'onb-sub', 'Tažením obrázek posuneš, posuvníkem přiblížíš.'));
      const plocha = el('div', 'pf-plocha');
      const c = el('canvas');
      const hust = Math.min(2, global.devicePixelRatio || 1);
      c.width = c.height = NAHLED * hust;
      plocha.append(c, el('div', 'pf-kruh'));
      const zoom = el('input', 'pf-zoom');
      zoom.type = 'range'; zoom.min = '1'; zoom.max = '5'; zoom.step = '0.01'; zoom.value = '1';
      zoom.setAttribute('aria-label', 'Přiblížení');
      const foot = el('div', 'pf-tl');
      const ne = el('button', 'btn ghost', 'Zrušit');
      const ano = el('button', 'btn primary', 'Použít');
      ne.type = ano.type = 'button';
      foot.append(ne, ano);
      box.append(plocha, zoom, foot);
      wrap.appendChild(box);
      document.body.appendChild(wrap);

      const mensi = Math.min(img.naturalWidth, img.naturalHeight);
      let sx = img.naturalWidth / 2, sy = img.naturalHeight / 2, z = 1;
      const strana = () => mensi / z;
      const kresliOrez = () => {
        const s = strana();
        sx = Math.max(s / 2, Math.min(img.naturalWidth - s / 2, sx));
        sy = Math.max(s / 2, Math.min(img.naturalHeight - s / 2, sy));
        const g = c.getContext('2d');
        g.clearRect(0, 0, c.width, c.height);
        g.imageSmoothingQuality = 'high';
        g.drawImage(img, sx - s / 2, sy - s / 2, s, s, 0, 0, c.width, c.height);
      };
      const priblizeni = (v) => { z = Math.max(1, Math.min(5, v)); zoom.value = String(z); kresliOrez(); };
      zoom.oninput = () => priblizeni(parseFloat(zoom.value));
      plocha.addEventListener('wheel', (ev) => { ev.preventDefault(); priblizeni(z * (ev.deltaY < 0 ? 1.08 : 1 / 1.08)); }, {passive: false});
      let tah = null;
      plocha.addEventListener('pointerdown', (ev) => { tah = [ev.clientX, ev.clientY]; plocha.setPointerCapture(ev.pointerId); });
      plocha.addEventListener('pointermove', (ev) => {
        if (!tah) return;
        const k = strana() / NAHLED;
        sx -= (ev.clientX - tah[0]) * k; sy -= (ev.clientY - tah[1]) * k;
        tah = [ev.clientX, ev.clientY];
        kresliOrez();
      });
      const pust = () => { tah = null; };
      plocha.addEventListener('pointerup', pust);
      plocha.addEventListener('pointercancel', pust);

      const zavri = (v) => { document.removeEventListener('keydown', klav, true); wrap.remove(); hotovo(v); };
      const klav = (ev) => {
        if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); zavri(null); }
        if (ev.key === 'Enter' && document.activeElement !== ne) { ev.preventDefault(); ev.stopPropagation(); ano.click(); }
      };
      document.addEventListener('keydown', klav, true);
      ne.onclick = () => zavri(null);
      ano.onclick = () => { const s = strana(); zavri(vyrez(img, sx - s / 2, sy - s / 2, s)); };
      wrap.addEventListener('click', (ev) => { if (ev.target === wrap) zavri(null); });
      kresliOrez();
      ano.focus();
    });
  }

  /* Řádek do Nastavení → Účet. */
  function nastaveni(inicialy) {
    const box = el('div', 'pf-nastaveni');
    const kolo = vloz(el('span', 'acc-avatar pf-velka'), inicialy);
    const text = el('div', 'pf-text');
    const popis = el('small');
    text.append(el('strong', null, 'Profilovka'), popis);
    const tl = el('div', 'pf-tl');
    const vstup = el('input');
    vstup.type = 'file';
    vstup.accept = 'image/*';
    vstup.hidden = true;
    box.append(kolo, text, tl, vstup);

    const bezi = async (b, fn, uspech) => {
      b.disabled = true;
      try { await fn(); if (uspech) io.toast(uspech); } catch (e) { io.toast(e.message || 'Nepovedlo se.'); }
      b.disabled = false;
    };
    const tlacitko = (label, cls, fn, uspech, title) => {
      const b = el('button', 'btn ' + cls, label);
      b.type = 'button';
      if (title) b.title = title;
      b.onclick = () => bezi(b, fn, uspech);
      tl.appendChild(b);
      return b;
    };
    const obnov = () => {
      const vlastni = stav.zdroj === 'vlastni';
      popis.textContent = vlastni ? 'Vlastní obrázek.'
        : stav.zdroj === 'system' ? 'Bere se z tvého účtu v počítači.'
        : stav.prostor ? 'Zatím tu žádná není. Vyber ji tady, nebo ji sem pošli z Aladina v počítači.'
        : 'V systému žádnou nemáš, tak se ukazují iniciály.';
      tl.textContent = '';
      const zmen = el('button', 'btn primary', stav.verze ? 'Změnit…' : 'Vybrat…');
      zmen.type = 'button';
      zmen.onclick = () => vstup.click();
      tl.appendChild(zmen);
      if (vlastni) {
        tlacitko(stav.system ? 'Vrátit tu ze systému' : 'Odebrat', 'ghost', () => akce({akce: 'smaz'}));
        if (stav.umi_system) {
          tlacitko('Použít i v systému', 'ghost', () => akce({akce: 'system'}), 'Profilovka je nastavená i v systému.',
            'Nastaví ji i na přihlašovací obrazovce a na ploše.');
        }
      }
      if (stav.server && stav.verze) {
        tlacitko('Použít i na serveru', 'ghost', async () => {
          const img = await nactiObr(adresa());
          const s = Math.min(img.naturalWidth, img.naturalHeight);
          await akce({akce: 'server', obr: vyrez(img, (img.naturalWidth - s) / 2, (img.naturalHeight - s) / 2, s)});
        }, 'Profilovka je i na serveru. Ukáže se tam do minuty.', 'Pošle tenhle obrázek do tvého prostoru na serveru.');
      }
    };
    vstup.onchange = async () => {
      const f = vstup.files[0];
      vstup.value = '';
      if (!f) return;
      try {
        const obr = await orez(await nactiObr(f));
        if (obr) await akce({akce: 'nastav', obr});
      } catch (e) { io.toast(e.message || 'Nepovedlo se.'); }
    };
    const posluchac = () => { if (box.isConnected) obnov(); else document.removeEventListener('hub-profilovka', posluchac); };
    obnov();
    setTimeout(() => document.addEventListener('hub-profilovka', posluchac), 0);
    return box;
  }

  global.HubProfilovka = {
    install(x) { io = x; nacti(); },
    vloz, nastaveni, nacti, orez, nactiObr,
  };
})(window);
