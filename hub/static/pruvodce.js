/* Ukázky v úvodním průvodci a v prohlídce (hub/static/pruvodce/).
 *
 * Ke každému kroku je obrázek (webp) a u některých navíc krátké video (mp4).
 * Obrázek je vidět hned a zůstává pod videem: když video nejde pustit (starý
 * WebKit, úspora dat, „omezit pohyb“), člověk nepřijde o nic podstatného.
 * Video se stahuje celé a hraje z paměti — Safari jinak chce po serveru
 * rozsahy bajtů, které hub ani brána neumí. */
(function (global) {
  'use strict';

  // video: je i mp4; jeden: jeden soubor pro světlý i tmavý vzhled.
  const UKAZKY = {
    'on-01': {alt: 'Aladin se instaluje do počítače.'},
    'on-02': {alt: 'Džin Aladin a kolem něj ikony toho, s čím pomáhá.'},
    'on-03': {alt: 'Vlevo jednoduchý Aladin s chatem, vpravo Aladin s projekty a terminálem.'},
    'on-04': {video: true, alt: 'Aladin sám doinstaluje, co v počítači chybí.'},
    'on-05': {video: true, jeden: true, alt: 'Kliknutím na dlaždici se vzhled Aladina hned změní.'},
    'on-06': {video: true, alt: 'Po zaškrtnutí složky se její projekty objeví na stránce Projekty.'},
    'on-07': {alt: 'Poznámky z jednoho chatu se uloží do složky a pomohou v dalším chatu.'},
    'on-08': {alt: 'Složka s poznámkami se zálohuje do soukromého úložiště, cloudu nebo jiné složky.'},
    'on-09': {video: true, alt: 'Začít jde zdarma, nebo se připojí vlastní předplatné Claude přes Authorize a kód.'},
    'on-10': {video: true, alt: 'Zadání adresy serveru, ověření, přihlášení v prohlížeči a otevření prostoru.'},
    'to-01': {alt: 'Mapa obrazovky Aladina s místy, která prohlídka ukáže.'},
    'to-02': {video: true, alt: 'Napsání zprávy, přidání souboru a odeslání Enterem.'},
    'to-03': {video: true, alt: 'Klik na Nový chat založí další téma vedle toho rozepsaného.'},
    'to-04': {video: true, alt: 'Chat pracuje i po zavření okna a dá se najít hledáním.'},
    'to-05': {video: true, alt: 'Cesta z ozubeného kolečka do Napojení a k prohlídce.'},
    'to-06': {alt: 'Přehled práce s Claudem a zbývající týdenní limit.'},
    'to-07': {alt: 'Aladin otevřený na monitoru, v prohlížeči a v telefonu.'},
    'to-08': {alt: 'Tři rady: piš konkrétně, Claude se ptá předem, chybu mu napiš.'},
  };

  const VIDEA = new Map();           // adresa souboru → Promise<blob: adresa>

  function tmavy() {
    // applyTheme (hub.js) píše --kontrast: bílá v tmavém režimu, černá ve světlém.
    const k = document.documentElement.style.getPropertyValue('--kontrast').trim();
    if (k) return k === '#ffffff';
    return !matchMedia('(prefers-color-scheme: light)').matches;
  }

  function video(url) {
    if (!VIDEA.has(url)) {
      const p = fetch(url, {credentials: 'same-origin'})
        .then((r) => (r.ok ? r.blob() : Promise.reject(new Error('HTTP ' + r.status))))
        .then((b) => URL.createObjectURL(new Blob([b], {type: 'video/mp4'})));
      p.catch(() => VIDEA.delete(url));
      VIDEA.set(url, p);
    }
    return VIDEA.get(url);
  }

  /* Klíč ukázky pro daný vzhled — podle něj se pozná, že se nemusí kreslit znovu. */
  function klic(id) {
    const u = UKAZKY[id];
    if (!u) return '';
    return 'ala-' + id + (u.jeden ? '' : tmavy() ? '-dark' : '-light');
  }

  function ukazka(id) {
    const u = UKAZKY[id];
    if (!u) return null;
    const zaklad = '/pruvodce/' + klic(id);
    const box = document.createElement('div');
    box.className = 'pruvodce-media';
    box.dataset.klic = klic(id);
    const img = document.createElement('img');
    img.width = 1280;
    img.height = 720;
    img.alt = u.alt;
    img.draggable = false;
    img.onerror = () => { box.hidden = true; };
    img.src = zaklad + '.webp';
    box.appendChild(img);
    if (u.video && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      video(zaklad + '.mp4').then((src) => {
        if (!box.isConnected) return;
        const v = document.createElement('video');
        v.muted = true;
        v.loop = true;
        v.autoplay = true;
        v.playsInline = true;
        v.setAttribute('muted', '');
        v.setAttribute('playsinline', '');
        v.setAttribute('aria-hidden', 'true');
        v.onplaying = () => v.classList.add('bezi');
        v.onerror = () => v.remove();
        v.src = src;
        box.appendChild(v);
        const p = v.play();
        if (p) p.catch(() => v.remove());
      }, () => { /* zůstane obrázek */ });
    }
    return box;
  }

  global.HubPruvodce = {ukazka, klic, UKAZKY};
})(window);
