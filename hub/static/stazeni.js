/* Stažení: aplikace do počítače, rozšíření do prohlížeče a telefon.
 *
 * Jedna sekce pro všechny (Nastavení → O Aladinovi → Aplikace ke stažení, menu vpravo nahoře, krok
 * v úvodním průvodci). Soubory jsou na GitHubu u poslední verze (stejné
 * odkazy jako na webu Aladina), rozšíření v obchodech prohlížečů. Systém
 * a prohlížeč, na kterém se člověk dívá, se zvýrazní a jdou první. */
(function (global) {
  'use strict';

  const DL = 'https://github.com/IT-Brno/aladin/releases/latest/download/';
  const VSE = 'https://github.com/IT-Brno/aladin/releases';
  const CHROME = 'https://chromewebstore.google.com/detail/aladin/clfbkdbnjbmggmgbfmfpelahpghinakg';

  const POCITAC = [
    {id: 'windows', nazev: 'Windows 10 a 11', soubor: 'Aladin-windows-x64.exe', typ: '.exe',
     pozn: 'Prohlížeč soubor zablokoval? V přehledu stažených klikni na šipku vedle něj → Stáhnout i přesto (Zachovat). ' +
           'Modré okno „Systém Windows ochránil váš počítač“ → Další informace → Přesto spustit.'},
    {id: 'macArm', nazev: 'Mac s čipem M1–M4', soubor: 'Aladin-mac-arm64.dmg', typ: '.dmg',
     pozn: 'Přetáhni do Aplikací. Napoprvé: Nastavení systému → Soukromí a zabezpečení → Přesto otevřít.'},
    {id: 'macIntel', nazev: 'Mac s procesorem Intel', soubor: 'Aladin-mac-x64.dmg', typ: '.dmg',
     pozn: 'Jaký máš Mac: menu Apple → O tomto Macu → řádek Čip („Apple M…“) nebo Procesor („Intel“).'},
    {id: 'linux', nazev: 'Linux (x86_64)', soubor: 'Aladin-linux-x64.AppImage', typ: 'AppImage',
     pozn: 'Vlastnosti → Povolit spouštění jako program, pak dvojklik.'},
  ];
  const ROZSIRENI = [
    {id: 'chrome', nazev: 'Chrome', pozn: 'I Brave, Vivaldi a další prohlížeče na Chromiu.', url: CHROME},
    {id: 'edge', nazev: 'Edge', url: 'https://microsoftedge.microsoft.com/addons/detail/djdeignclmekmibhfdbbhkmfaofdoedf'},
    {id: 'firefox', nazev: 'Firefox', url: 'https://addons.mozilla.org/firefox/addon/aladin-asistent/'},
    {id: 'opera', nazev: 'Opera', pozn: 'Přes doplněk „Install Chrome Extensions“, pak z obchodu Chrome.',
     url: 'https://addons.opera.com/extensions/details/install-chrome-extensions/'},
  ];

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function system() {
    const ua = navigator.userAgent || '';
    const plat = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
    if (/Android/i.test(ua)) return 'android';
    if (/iPhone|iPad|iPod/i.test(ua)) return 'iphone';
    if (/Win/i.test(plat) || /Windows/i.test(ua)) return 'windows';
    if (/Mac/i.test(plat) || /Macintosh/i.test(ua)) return 'macArm';
    if (/Linux/i.test(plat) || /Linux|X11/i.test(ua)) return 'linux';
    return '';
  }

  function prohlizec() {
    const ua = navigator.userAgent || '';
    if (/Edg\//.test(ua)) return 'edge';
    if (/OPR\/|Opera/.test(ua)) return 'opera';
    if (/Firefox\//.test(ua)) return 'firefox';
    if (/Chrome\//.test(ua)) return 'chrome';       // i Brave, Vivaldi
    return '';
  }

  /* Adresa serveru, ke které se appka a rozšíření přihlásí: v prostoru je to
     tahle stránka, na počítači přihlášení v nastavení. */
  function server(state) {
    const c = (state && state.config) || {};
    if (c.gateway_user) return location.host;
    return String(c.gw_server || '').replace(/^https?:\/\//, '').replace(/\/+$/, '');
  }

  function radek(nazev, pozn, odkaz, popisek, ja) {
    const r = el('div', 'stz-row' + (ja ? ' is-me' : ''));
    const t = el('div', 'stz-text');
    t.appendChild(el('b', null, nazev));
    if (ja) t.appendChild(el('span', 'stz-me', 'tvůj'));
    if (pozn) t.appendChild(el('small', null, pozn));
    r.appendChild(t);
    if (odkaz) {
      const a = el('a', 'btn' + (ja ? ' primary' : ' ghost'), popisek);
      a.href = odkaz;
      a.target = '_blank';
      a.rel = 'noopener';
      r.appendChild(a);
    }
    return r;
  }

  function prvniJa(list, ja) {
    return list.slice().sort((a, b) => (b.id === ja) - (a.id === ja));
  }

  /* Obsah sekce. `opts.state` (adresa serveru), `opts.toast`, `opts.kompaktni`
     (v průvodci bez dlouhých poznámek). */
  function panel(opts) {
    opts = opts || {};
    const box = el('div', 'stz');
    const srv = server(opts.state);
    const sys = system();
    const br = prohlizec();
    const kratce = !!opts.kompaktni;

    const prihlas = srv ? `Přihlásíš se ke svému serveru ${srv} stejným e-mailem a heslem.` : '';
    const telefon = el('div', 'stz');
    // Na telefonu jde telefon první — appku do počítače tam nikdo nestahuje.
    if (sys === 'android' || sys === 'iphone') box.appendChild(telefon);

    box.appendChild(el('div', 'stz-h', 'Aplikace do počítače'));
    box.appendChild(el('div', 'set-note', 'Aladin v okně, s přístupem k souborům na počítači. ' +
      'Aktualizace se instalují samy. ' + prihlas));
    for (const p of prvniJa(POCITAC, sys)) {
      if (kratce && sys && p.id !== sys && !(sys === 'macArm' && p.id === 'macIntel')) continue;
      box.appendChild(radek(p.nazev, kratce ? '' : p.pozn, DL + p.soubor, 'Stáhnout ' + p.typ, p.id === sys));
    }
    if (kratce && sys && !['android', 'iphone'].includes(sys)) {
      const a = el('a', 'stz-vse', 'Jiný systém');
      a.href = VSE;
      a.target = '_blank';
      a.rel = 'noopener';
      box.appendChild(a);
    } else if (!kratce) {
      const p = el('div', 'set-dim');
      p.append('Všechny soubory a starší verze: ');
      const a = el('a', null, 'github.com/IT-Brno/aladin/releases');
      a.href = VSE;
      a.target = '_blank';
      a.rel = 'noopener';
      p.appendChild(a);
      box.appendChild(p);
    }

    box.appendChild(el('div', 'stz-h', 'Rozšíření do prohlížeče'));
    box.appendChild(el('div', 'set-note', 'Aladin vedle každé stránky: boční panel s chatem, který vidí ' +
      'stránku, na které jsi. Zkratka Alt+Shift+A. ' + (srv ? `Po instalaci napiš adresu ${srv}.` : '')));
    for (const r of prvniJa(ROZSIRENI, br)) {
      if (kratce && br && r.id !== br) continue;
      box.appendChild(radek(r.nazev, r.pozn || '', r.url, 'Přidat do prohlížeče', r.id === br));
    }

    if (!telefon.parentNode) box.appendChild(telefon);
    telefon.appendChild(el('div', 'stz-h', 'Telefon'));
    telefon.appendChild(radek('Android', kratce ? '' : 'Otevři v telefonu a povol instalaci z tohoto zdroje. ' +
      'Nebo v Chromu: menu ⋮ → Přidat na plochu.', DL + 'Aladin-android.apk', 'Stáhnout .apk', sys === 'android'));
    telefon.appendChild(radek('iPhone a iPad', 'V Safari otevři ' + (srv || 'adresu serveru') +
      ', klepni na Sdílet (čtvereček se šipkou) → Přidat na plochu.', '', '', sys === 'iphone'));
    const inst = global.HubInstall && global.HubInstall.kind && global.HubInstall.kind();
    if (inst) {
      const b = el('button', 'btn primary', 'Nainstalovat na plochu tady');
      b.type = 'button';
      b.onclick = () => global.HubInstall.run(opts.toast || (() => {}));
      telefon.appendChild(b);
    }
    return box;
  }

  global.HubStazeni = {panel, system, prohlizec};
})(window);
