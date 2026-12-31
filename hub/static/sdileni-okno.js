/* Okno „Sdílet chat“: kdo chat vidí, odkaz pro kohokoli (heslo, platnost) a k čemu
   se ostatní dostanou, když píšou (gateway/relace.py, hub/sdileni.py).

   HubSdiletChat.otevri(io) — io: {chat, titulek, slozka, rel, lide, skupiny, umi, zaklad,
   post(telo), moznosti(), hoste(), kopiruj(text), toast, icon(id), obnov(), zmena()}.
   Tým agentů (tymy.js) má stejné okno bez odkazu: io.tym = {nadpis, volby: [[název, popis, zapnuto, změna]]}.
   Všechno se ukládá hned; dokud chat není nikomu sdílený, drží se výběr jen tady. */
(function (global) {
  'use strict';
  const PAMET = 'hub-sdileni-omezeni';
  const PRAZDNE = () => ({mcp: [], skilly: [], obsidian: [], soubory: 'nic', prikazy: false});
  const PLATNOST = [['0', 'bez konce'], ['86400', '1 den'], ['604800', '7 dní'], ['2592000', '30 dní']];

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const bezHacku = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const inicialy = (j) => String(j || '?').split(/[\s.@_-]+/).filter(Boolean).slice(0, 2).map((x) => x[0]).join('').toUpperCase();
  const jePrazdne = (o) => !!o && !o.mcp.length && !o.skilly.length && !o.obsidian.length && o.soubory === 'nic' && !o.prikazy;

  function nactiPamet() {
    try {
      const o = JSON.parse(localStorage.getItem(PAMET) || 'null');
      if (o && o.vse) return null;
      if (o && Array.isArray(o.mcp)) return {...PRAZDNE(), ...o};
    } catch (_) { /* soukromé okno */ }
    return PRAZDNE();
  }

  function otevri(io) {
    const predtim = document.activeElement;
    let rel = io.rel || null;
    const umi = new Set(io.umi || []);
    const lide = new Map((io.lide || []).map((p) => [p.email, p]));
    // Kdo má přístup: klíč „e:<e-mail>“ nebo „g:<podkategorie>“ → cte | pise.
    const pristup = new Map();
    for (const c of (rel && rel.clenove) || []) {
      if (!lide.has(c.email)) lide.set(c.email, c);
      pristup.set('e:' + c.email, c.pise ? 'pise' : 'cte');
    }
    for (const g of (rel && rel.skupiny) || []) pristup.set('g:' + g.id, g.pise ? 'pise' : 'cte');
    const skupiny = new Map([...(io.skupiny || []), ...((rel && rel.skupiny) || [])].map((g) => [g.id, g]));
    let odkaz = (rel && rel.odkaz) || null;
    let omezeni = rel ? (rel.omezeni === undefined ? null : rel.omezeni) : io.tym ? PRAZDNE() : nactiPamet();
    if (omezeni) omezeni = {...PRAZDNE(), ...omezeni};
    let rezim = omezeni === null ? 'vse' : jePrazdne(omezeni) ? 'nic' : 'vyber';
    let posledniVyber = omezeni && !jePrazdne(omezeni) ? omezeni : null;
    let moznosti = null;
    let hoste = (rel && rel.hoste) || [];

    /* ── kostra ── */
    const wrap = el('div', 'so-wrap');
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', io.tym ? io.tym.nadpis : 'Sdílet chat');
    const box = el('div', 'so-box');
    wrap.appendChild(box);
    const hlava = el('div', 'so-hlava');
    const h = el('div');
    h.append(el('h2', '', io.tym ? io.tym.nadpis : 'Sdílet chat'), el('p', '', io.titulek || 'Chat'));
    const ikona = (id, popis, cls) => {
      const b = el('button', cls || 'so-ikona');
      b.type = 'button';
      b.innerHTML = io.icon(id);
      b.title = popis;
      b.setAttribute('aria-label', popis);
      return b;
    };
    const zavriBtn = ikona('i-close', 'Zavřít');
    hlava.append(h, zavriBtn);
    const telo = el('div', 'so-telo');
    const pata = el('div', 'so-pata');
    const stav = el('span', 'so-stav');
    stav.setAttribute('role', 'status');
    const prestat = el('button', 'so-tl tiche pozor', 'Přestat sdílet');
    const hotovo = el('button', 'so-tl hlavni', 'Hotovo');
    prestat.type = hotovo.type = 'button';
    pata.append(stav, prestat, hotovo);
    box.append(hlava, telo, pata);
    const sekce = (nadpis) => {
      const s = el('section', 'so-sk');
      s.appendChild(el('h3', '', nadpis));
      telo.appendChild(s);
      return s;
    };
    const vyberPole = (moznostiPole, hodnota, popis, zmena) => {
      const s = el('select');
      s.setAttribute('aria-label', popis);
      for (const [v, t] of moznostiPole) s.add(new Option(t, v, false, String(v) === String(hodnota)));
      s.onchange = () => zmena(s.value);
      return s;
    };
    const prepinac = (zap, popis, zmena) => {
      const i = el('input', 'so-sw');
      i.type = 'checkbox';
      i.checked = zap;
      i.setAttribute('role', 'switch');
      i.setAttribute('aria-label', popis);
      i.onchange = () => zmena(i.checked, i);
      return i;
    };
    const popisek = (nazev, pod, podCls) => {
      const t = el('div', 'so-text', nazev);
      if (pod) t.appendChild(el('small', podCls || '', pod));
      return t;
    };

    /* ── ukládání: jedno po druhém, poslední stav vyhrává ── */
    let fronta = Promise.resolve(), cas = 0;
    const rekni = (t, chyba) => { stav.textContent = t; stav.classList.toggle('chyba', !!chyba); };
    const omezeniVen = () => (omezeni === null ? null : {...omezeni, slozka: io.slozka || '',
      zamcene: ((moznosti && moznosti.obsidian) || []).map((v) => v.cesta).filter((c) => !omezeni.obsidian.includes(c))});
    function posli(teloFn) {
      fronta = fronta.then(async () => {
        const t = teloFn();
        if (!t) return null;
        rekni('Ukládám…');
        try {
          const r = await io.post({chat: io.chat, titulek: io.titulek, ...(umi.has('omezeni') ? {omezeni: omezeniVen()} : {}), ...t});
          rekni('Uloženo');
          io.zmena();
          return r;
        } catch (e) { rekni(e.message || 'Nepovedlo se uložit.', true); return null; }
        finally { patka(); }
      });
      return fronta;
    }
    const sdileno = () => pristup.size > 0 || !!odkaz;
    function ulozLidi() {
      const k = (zac, jen) => [...pristup].filter(([id, r]) => id.startsWith(zac) && (!jen || r === jen)).map(([id]) => id.slice(2));
      return posli(() => (pristup.size || rel || odkaz ? {akce: 'zalozit', emaily: k('e:'), psat: k('e:', 'pise'), skupiny: k('g:'), skupiny_psat: k('g:', 'pise')} : null))
        .then((r) => { if (r) rel = r.id ? {...(rel || {}), id: r.id} : null; });
    }
    async function ulozOdkaz(zmeny) {
      const r = await posli(() => ({akce: 'odkaz', psat: odkaz ? odkaz.psat : true, ...zmeny}));
      if (r) {
        rel = {...(rel || {}), id: r.id};
        odkaz = {token: r.token, psat: !!r.psat, heslo: !!r.heslo, do: r.do || 0, vyprsel: !!r.vyprsel};
      }
      kresliOdkaz();
      return r;
    }
    function ulozOmezeni() {
      if (!io.tym) try { localStorage.setItem(PAMET, JSON.stringify(omezeni === null ? {vse: true} : omezeni)); } catch (_) { /* soukromé okno */ }
      clearTimeout(cas);
      if (!sdileno()) { rekni(''); return; }
      rekni('Ukládám…');
      cas = setTimeout(() => { cas = 0; (odkaz ? ulozOdkaz({}) : ulozLidi()); }, 350);
    }
    function patka() {
      prestat.hidden = !sdileno();
      if (!sdileno() && !stav.classList.contains('chyba')) rekni('Zatím to vidíš jen ty');
    }

    /* ── lidé ── */
    const sLide = sekce('Lidé');
    const hledat = el('div', 'so-hledat');
    const pole = el('input', 'so-pole');
    pole.type = 'text';
    pole.placeholder = skupiny.size ? 'Přidat člověka nebo skupinu' : 'Přidat člověka';
    pole.setAttribute('aria-label', pole.placeholder);
    pole.autocomplete = 'off';
    const nabidka = el('div', 'so-nabidka');
    nabidka.hidden = true;
    hledat.append(pole, nabidka);
    const kdo = el('div', 'so-karta');
    sLide.append(hledat, kdo);
    let ted = 0;
    const kolecko = (id, jm) => {
      const k = el('span', 'so-kolecko', id[0] === 'g' ? undefined : inicialy(jm));
      if (id[0] === 'g') k.innerHTML = io.icon('i-users');
      return k;
    };
    const kdoJe = (id) => {
      if (id[0] === 'g') { const g = skupiny.get(id.slice(2)) || {}; return [g.nazev || id.slice(2), 'každý, kdo do skupiny vidí']; }
      const p = lide.get(id.slice(2)) || {};
      return [p.name || p.email || id.slice(2), p.name ? p.email : ''];
    };
    function kresliNabidku() {
      const q = bezHacku(pole.value.trim());
      const vse = [...[...lide.keys()].map((e) => 'e:' + e), ...[...skupiny.keys()].map((g) => 'g:' + g)]
        .filter((id) => !pristup.has(id) && (!q || bezHacku(kdoJe(id).join(' ')).includes(q)));
      nabidka.textContent = '';
      ted = Math.max(0, Math.min(ted, vse.length - 1));
      if (!vse.length) nabidka.appendChild(el('div', 'so-nic', q ? 'Nikdo takový tu není.' + (io.tym ? '' : ' Komukoli jinému pošli odkaz.') : 'Všichni už přístup mají.'));
      vse.forEach((id, i) => {
        const [jm, pod] = kdoJe(id);
        const b = el('button', i === ted ? 'ted' : '');
        b.type = 'button';
        b.append(kolecko(id, jm), popisek(jm, pod));
        b.onmousedown = (ev) => ev.preventDefault();
        b.onclick = () => { pristup.set(id, 'pise'); pole.value = ''; ted = 0; kresliLidi(); kresliNabidku(); ulozLidi(); };
        nabidka.appendChild(b);
      });
    }
    pole.onfocus = () => { nabidka.hidden = false; kresliNabidku(); };
    pole.onblur = () => { nabidka.hidden = true; };
    pole.oninput = () => { ted = 0; nabidka.hidden = false; kresliNabidku(); };
    pole.onkeydown = (ev) => {
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); ted += ev.key === 'ArrowDown' ? 1 : -1; kresliNabidku(); const t = nabidka.querySelector('.ted'); if (t) t.scrollIntoView({block: 'nearest'}); }
      else if (ev.key === 'Enter') { ev.preventDefault(); const t = nabidka.querySelector('.ted'); if (t) t.click(); }
      else if (ev.key === 'Escape' && !nabidka.hidden) { ev.stopPropagation(); pole.blur(); }
    };
    function kresliLidi() {
      kdo.textContent = '';
      kdo.hidden = !pristup.size;
      for (const [id, r] of pristup) {
        const [jm, pod] = kdoJe(id);
        const radek = el('div', 'so-radek');
        radek.append(kolecko(id, jm), popisek(jm, pod), vyberPole([['pise', 'píše'], ['cte', 'jen čte'], ['', 'odebrat']], r, 'Co smí ' + jm, (v) => {
          if (v) pristup.set(id, v); else pristup.delete(id);
          kresliLidi();
          ulozLidi();
        }));
        kdo.appendChild(radek);
      }
    }

    /* ── odkaz ── */
    const sOdkaz = sekce(io.tym ? 'Co vidí' : 'Odkaz');
    const kOdkaz = el('div', 'so-karta');
    const kHoste = el('div', 'so-hoste');
    sOdkaz.append(kOdkaz, kHoste);
    let piseHeslo = false;
    const adresa = () => io.zaklad + '/s/' + odkaz.token;

    /* Kdo odkaz otevřel: jméno si host píše sám, pozná se podle prohlížeče. */
    const kdy = (t) => {
      const d = new Date(t * 1000), dnes = new Date(), vcera = new Date(Date.now() - 86400000);
      const cas = d.toLocaleTimeString('cs-CZ', {hour: '2-digit', minute: '2-digit'});
      if (Date.now() / 1000 - t < 90) return 'před chvílí';
      if (d.toDateString() === dnes.toDateString()) return 'dnes ' + cas;
      if (d.toDateString() === vcera.toDateString()) return 'včera ' + cas;
      return d.toLocaleDateString('cs-CZ', {day: 'numeric', month: 'numeric'}) + ' ' + cas;
    };
    const zprav = (n) => n + (n === 1 ? ' zpráva' : n < 5 ? ' zprávy' : ' zpráv');
    let hosteText = '';
    function kresliHoste(vzdy) {
      const text = odkaz && umi.has('hoste') ? JSON.stringify(hoste) : '';
      // Překreslení by zavřelo rozbalený výběr — jen když se něco změnilo a nikdo v něm není.
      if (!vzdy && (text === hosteText || (kHoste.contains(document.activeElement) && document.activeElement.tagName === 'SELECT'))) return;
      hosteText = text;
      const posun = (kHoste.querySelector('.so-hoste-seznam') || {}).scrollTop || 0;
      kHoste.textContent = '';
      if (!text) return;
      const ted = hoste.filter((x) => x.ted).length;
      const n = el('h4', '', 'Kdo odkaz otevřel');
      if (hoste.length) n.appendChild(el('span', '', hoste.length + (ted ? ' · teď tu ' + (ted === 1 ? 'je 1' : ted < 5 ? 'jsou ' + ted : 'je ' + ted) : '')));
      kHoste.appendChild(n);
      if (!hoste.length) { kHoste.appendChild(el('p', 'so-pozn', 'Zatím nikdo. Jakmile chat někdo otevře, uvidíš ho tady.')); return; }
      const k = el('div', 'so-karta so-hoste-seznam');
      for (const x of hoste) {
        const jm = x.jmeno || 'Zatím bez jména';
        const r = el('div', 'so-radek' + (x.smi === 'blok' ? ' so-blok' : ''));
        const kol = el('span', 'so-kolecko' + (x.ted ? ' tu' : ''), x.jmeno ? inicialy(x.jmeno) : undefined);
        if (!x.jmeno) kol.innerHTML = io.icon('i-user');
        const pod = [x.ted ? 'právě se dívá' : kdy(x.naposled), x.zprav ? zprav(x.zprav) : '', x.zarizeni].filter(Boolean).join(' · ');
        const t = popisek(jm, pod);
        if (x.jako) t.appendChild(el('small', 'so-varuj', 'Přišel ze stejného prohlížeče a sítě jako ' + x.jako + ', má stejný zákaz'));
        r.append(kol, t, vyberPole([['pise', 'píše'], ['cte', 'jen čte'], ['blok', 'nemá přístup']], x.smi, 'Co smí ' + jm, async (v) => {
          document.activeElement.blur();
          const res = await posli(() => ({akce: 'host', id: rel.id, host: x.id, prava: v}));
          if (res && res.hoste) hoste = res.hoste;
          kresliHoste(true);
        }));
        k.appendChild(r);
      }
      kHoste.appendChild(k);
      k.scrollTop = posun;
      if (hoste.some((x) => x.smi === 'blok') || (odkaz.psat && hoste.some((x) => x.smi === 'cte'))) {
        kHoste.appendChild(el('p', 'so-pozn', 'Zákaz platí hned. Kdo ale zná odkaz, může přijít z jiného zařízení jako někdo nový. Úplně ho odřízne „Vyměnit“ nebo nové heslo.'));
      }
    }
    async function obnovHosty() {
      if (!odkaz || !umi.has('hoste') || document.hidden) return;
      try {
        const h = await io.hoste();
        if (h && odkaz) { hoste = h; kresliHoste(); }
      } catch (_) { /* příště */ }
    }
    function kresliOdkaz() {
      kOdkaz.textContent = '';
      if (!odkaz) hoste = [];
      kresliHoste(true);
      const r1 = el('div', 'so-radek');
      r1.append(popisek('Kdo má odkaz', odkaz ? 'Otevře chat bez přihlášení' : 'Vypnuto'), prepinac(!!odkaz, 'Odkaz pro kohokoli', async (zap, i) => {
        i.disabled = true;
        if (zap) {
          const r = await ulozOdkaz({});
          if (r) { try { await io.kopiruj(adresa()); io.toast('Odkaz je zkopírovaný.'); } catch (_) { /* zkopíruje se tlačítkem */ } }
        } else {
          const r = await posli(() => ({akce: 'odkaz-zrusit', id: rel && rel.id}));
          if (r) { odkaz = null; piseHeslo = false; if (!pristup.size) rel = null; }
        }
        kresliOdkaz();
        patka();
      }));
      kOdkaz.appendChild(r1);
      if (!odkaz) return;
      const r2 = el('div', 'so-odkaz');
      const u = el('input', 'so-pole');
      u.readOnly = true;
      u.value = adresa();
      u.setAttribute('aria-label', 'Adresa odkazu');
      u.onfocus = () => u.select();
      const kop = el('button', 'so-tl hlavni');
      kop.type = 'button';
      kop.innerHTML = io.icon('i-copy');
      kop.appendChild(el('span', '', 'Kopírovat'));
      kop.onclick = async () => {
        await io.kopiruj(adresa());
        kop.lastChild.textContent = 'Zkopírováno';
        setTimeout(() => { kop.lastChild.textContent = 'Kopírovat'; }, 1600);
      };
      r2.append(u, kop);
      kOdkaz.appendChild(r2);
      const r3 = el('div', 'so-radek');
      r3.append(popisek('Host s odkazem', umi.has('hoste') && hoste.length ? 'Pokud u něj níž nenastavíš jinak' : ''), vyberPole([['1', 'píše'], ['', 'jen čte']], odkaz.psat ? '1' : '', 'Co smí host s odkazem', async (v) => { await ulozOdkaz({psat: !!v}); obnovHosty(); }));
      kOdkaz.appendChild(r3);
      if (umi.has('heslo')) {
        const r4 = el('div', 'so-radek' + (piseHeslo ? ' so-bez' : ''));
        r4.append(popisek('Heslo', odkaz.heslo ? 'Bez hesla se chat neotevře' : 'Odkaz otevře každý, kdo ho dostane'));
        if (odkaz.heslo && !piseHeslo) {
          const z = el('button', 'so-tl tiche', 'Změnit');
          z.type = 'button';
          z.onclick = () => { piseHeslo = true; kresliOdkaz(); };
          r4.appendChild(z);
        }
        r4.appendChild(prepinac(odkaz.heslo || piseHeslo, 'Chránit odkaz heslem', async (zap) => {
          if (zap) { piseHeslo = true; kresliOdkaz(); return; }
          piseHeslo = false;
          if (odkaz.heslo) await ulozOdkaz({heslo: ''}); else kresliOdkaz();
        }));
        kOdkaz.appendChild(r4);
        if (piseHeslo) {
          const f = el('form', 'so-heslo');
          const p = el('input', 'so-pole');
          p.type = 'text';
          p.placeholder = 'Aspoň 4 znaky';
          p.setAttribute('aria-label', 'Nové heslo k odkazu');
          p.autocomplete = 'off';
          p.spellcheck = false;
          const ok = el('button', 'so-tl', 'Uložit heslo');
          ok.type = 'submit';
          f.append(p, ok);
          f.onsubmit = async (ev) => {
            ev.preventDefault();
            if (p.value.trim().length < 4) { rekni('Heslo musí mít aspoň 4 znaky.', true); p.focus(); return; }
            ok.disabled = true;
            piseHeslo = false;
            const r = await ulozOdkaz({heslo: p.value.trim()});
            if (!r) { piseHeslo = true; kresliOdkaz(); }
          };
          kOdkaz.appendChild(f);
          setTimeout(() => p.focus(), 0);
        }
      }
      if (umi.has('platnost')) {
        const r5 = el('div', 'so-radek');
        const konec = odkaz.do ? new Date(odkaz.do * 1000).toLocaleString('cs-CZ', {day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit'}) : '';
        const volby = odkaz.do ? [['', odkaz.vyprsel ? 'skončila' : 'do ' + konec], ...PLATNOST] : PLATNOST;
        r5.append(popisek('Platnost', odkaz.vyprsel ? 'Odkaz už nikdo neotevře' : '', 'so-varuj'),
          vyberPole(volby, odkaz.do ? '' : '0', 'Jak dlouho odkaz platí', (v) => { if (v !== '') ulozOdkaz({platnost: +v}); }));
        kOdkaz.appendChild(r5);
      }
      const r6 = el('div', 'so-radek');
      const novy = el('button', 'so-tl', 'Vyměnit');
      novy.type = 'button';
      novy.onclick = async () => { const r = await ulozOdkaz({novy: true}); if (!r) return; hoste = []; kresliOdkaz(); io.toast('Nový odkaz je hotový, starý už neplatí.'); };
      r6.append(popisek('Dostal se odkaz, kam neměl?', 'Nový odkaz ten starý zneplatní'), novy);
      kOdkaz.appendChild(r6);
    }

    /* ── k čemu se ostatní dostanou ── */
    const sVyber = sekce('Když píše někdo jiný, Aladin smí');
    const volby = el('div', 'so-volby');
    volby.setAttribute('role', 'radiogroup');
    const vyberBox = el('div', 'so-vyber');
    const vysvetleni = el('p', 'so-pozn');
    sVyber.append(volby, vyberBox, vysvetleni);
    const REZIMY = [['nic', 'Jen si povídat'], ['vyber', 'Vybrané'], ['vse', 'Všechno jako já']];
    const VYSVETLENI = {
      nic: 'Odpovídá a hledá na webu. Tvoje napojení, poznámky, skilly ani soubory nepoužije.',
      vyber: 'Zbytek je zamčený a ostatní nevidí ani kroky, které s ním děláš ty.',
      vse: 'Každý, kdo smí psát, pracuje s tvými napojeními, poznámkami i počítačem jako ty.',
    };
    const rozbalene = new Set();
    function nastavRezim(r) {
      rezim = r;
      if (r === 'vse') omezeni = null;
      else if (r === 'nic') omezeni = PRAZDNE();
      else omezeni = posledniVyber || {...PRAZDNE(), soubory: 'cist'};
      kresliVyber();
      ulozOmezeni();
    }
    const zmeneno = () => { posledniVyber = omezeni; ulozOmezeni(); };
    function kresliVyber() {
      volby.textContent = '';
      for (const [id, t] of REZIMY) {
        const b = el('button', '', t);
        b.type = 'button';
        b.setAttribute('role', 'radio');
        b.setAttribute('aria-checked', String(rezim === id));
        b.onclick = () => { if (rezim !== id) nastavRezim(id); };
        volby.appendChild(b);
      }
      vysvetleni.textContent = VYSVETLENI[rezim] + ' Když píšeš ty, platí všechno jako dřív. Samotné odpovědi v chatu vidí každý, komu ho sdílíš.';
      vyberBox.textContent = '';
      if (rezim !== 'vyber') return;
      const k = el('div', 'so-karta');
      vyberBox.appendChild(k);
      if (!moznosti) { k.appendChild(el('div', 'so-nic', 'Načítám, co máš…')); return; }
      const kde = moznosti.domov ? 'celá domovská složka bez skrytých věcí' : (moznosti.slozka || io.slozka || '').replace(/^\/home\/[^/]+/, '~');
      const r = el('div', 'so-radek');
      r.append(popisek('Soubory projektu', kde), vyberPole([['nic', 'ne'], ['cist', 'čte'], ['psat', 'čte a upravuje']], omezeni.soubory, 'Soubory projektu', (v) => { omezeni.soubory = v; zmeneno(); }));
      k.appendChild(r);
      seznam(k, 'obsidian', 'Obsidian', moznosti.obsidian.map((v) => ({id: v.cesta, nazev: v.nazev, popis: v.druh})), 'jen ke čtení');
      seznam(k, 'mcp', 'Napojení', moznosti.mcp, 'e-mail, kalendář, e-shop…');
      seznam(k, 'skilly', 'Skilly', moznosti.skilly, '');
      const p = el('div', 'so-radek');
      p.append(popisek('Příkazy na počítači', 'Příkazem se dá dostat i k tomu, co je jinak zamčené', omezeni.prikazy ? 'so-varuj' : ''),
        prepinac(omezeni.prikazy, 'Příkazy na počítači', (zap) => { omezeni.prikazy = zap; kresliVyber(); zmeneno(); }));
      k.appendChild(p);
    }
    function seznam(k, klic, nazev, polozky, pod) {
      const mam = new Set(omezeni[klic]);
      const b = el('button', 'so-radek so-roz');
      b.type = 'button';
      const kolik = el('span', 'so-kolik');
      const spocti = () => { const n = polozky.filter((x) => mam.has(x.id)).length; kolik.textContent = !polozky.length ? 'nic nemáš' : n ? n + ' z ' + polozky.length : 'nic'; };
      spocti();
      const sipka = el('span');
      sipka.innerHTML = io.icon('i-chevron');
      b.append(popisek(nazev, pod), kolik, ...(polozky.length ? [sipka.firstChild] : []));
      b.disabled = !polozky.length;
      k.appendChild(b);
      const s = el('div', 'so-seznam');
      const seznamBox = el('div', 'so-polozky');
      const kresli = (q) => {
        seznamBox.textContent = '';
        // Vybrané nahoře (jak byly při otevření), pak podle abecedy.
        const videt = polozky.filter((x) => !q || bezHacku(x.nazev + ' ' + (x.popis || '')).includes(bezHacku(q)));
        for (const x of videt.sort((a, c) => (omezeni[klic].includes(c.id) - omezeni[klic].includes(a.id)))) {
          const l = el('label');
          const i = el('input');
          i.type = 'checkbox';
          i.checked = mam.has(x.id);
          i.onchange = () => { if (i.checked) mam.add(x.id); else mam.delete(x.id); omezeni[klic] = [...mam]; spocti(); zmeneno(); };
          const t = el('span', '', x.nazev);
          if (x.popis) { t.appendChild(el('small', '', x.popis)); t.title = x.popis; }
          l.append(i, t);
          seznamBox.appendChild(l);
        }
        if (!videt.length) seznamBox.appendChild(el('div', 'so-nic', 'Nic takového tu není.'));
      };
      if (polozky.length > 7) {
        const f = el('input', 'so-pole');
        f.type = 'text';
        f.placeholder = 'Hledat';
        f.setAttribute('aria-label', 'Hledat: ' + nazev);
        f.oninput = () => kresli(f.value.trim());
        s.appendChild(f);
      }
      s.appendChild(seznamBox);
      kresli('');
      k.appendChild(s);
      const ukaz = () => { s.hidden = !rozbalene.has(klic); b.setAttribute('aria-expanded', String(!s.hidden)); };
      ukaz();
      b.onclick = () => { if (rozbalene.has(klic)) rozbalene.delete(klic); else rozbalene.add(klic); ukaz(); };
    }

    /* ── zavření ── */
    const zavri = () => {
      if (cas) { clearTimeout(cas); cas = 0; if (odkaz) ulozOdkaz({}); else ulozLidi(); }
      document.removeEventListener('keydown', klavesy, true);
      clearInterval(hlidac);
      wrap.remove();
      fronta.then(() => io.obnov());
      try { if (predtim && predtim.focus) predtim.focus({preventScroll: true}); } catch (_) { /* nic */ }
    };
    const klavesy = (ev) => {
      if (document.querySelector('.hd-wrap')) return;           // potvrzení nad oknem
      if (ev.key === 'Escape' && nabidka.hidden) { ev.preventDefault(); ev.stopPropagation(); zavri(); }
      else if (ev.key === 'Tab') {
        const f = [...box.querySelectorAll('button, input, select')].filter((x) => !x.disabled && x.offsetParent);
        const i = f.indexOf(document.activeElement);
        if (i < 0 || (ev.shiftKey ? i === 0 : i === f.length - 1)) { ev.preventDefault(); f[ev.shiftKey ? f.length - 1 : 0].focus(); }
      }
    };
    document.addEventListener('keydown', klavesy, true);
    let zacalMimo = false;
    wrap.addEventListener('pointerdown', (ev) => { zacalMimo = ev.target === wrap; });
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap && zacalMimo) zavri(); });
    zavriBtn.onclick = hotovo.onclick = zavri;
    prestat.onclick = async () => {
      if (!(await global.HubDialog.confirm(io.tym ? 'Nikdo další už rozhovor neuvidí, agenti zůstanou.' : 'Všichni přestanou chat vidět a odkaz přestane platit.', {title: 'Přestat sdílet?', ok: 'Přestat sdílet'}))) return;
      clearTimeout(cas);
      cas = 0;
      const r = await posli(() => (rel ? {akce: 'zrusit', id: rel.id} : null));
      if (!r) return;
      rel = null; odkaz = null; piseHeslo = false;
      pristup.clear();
      kresliLidi(); if (!io.tym) kresliOdkaz(); patka();
    };

    kresliLidi();
    if (io.tym) {
      for (const [nazev, popis, zap, zmena] of io.tym.volby) {
        const r = el('div', 'so-radek');
        r.append(popisek(nazev, popis), prepinac(zap, nazev, (on) => { zmena(on); if (sdileno()) ulozLidi(); }));
        kOdkaz.appendChild(r);
      }
      kHoste.remove();
    } else kresliOdkaz();
    if (umi.has('omezeni')) {
      kresliVyber();
      io.moznosti().then((m) => { moznosti = m; }, () => { moznosti = {mcp: [], skilly: [], obsidian: [], slozka: io.slozka}; })
        .then(() => { if (wrap.isConnected && rezim === 'vyber') kresliVyber(); });
    } else {
      sVyber.querySelector('h3').remove();
      volby.remove();
      vysvetleni.textContent = 'Kdo smí psát, pracuje s tvým Aladinem jako ty. Heslo na odkaz a omezení přístupu přibudou s aktualizací serveru.';
    }
    patka();
    document.body.appendChild(wrap);
    const hlidac = setInterval(obnovHosty, 4000);
    hotovo.focus({preventScroll: true});
    return {zavri};
  }

  global.HubSdiletChat = {otevri};
})(window);
