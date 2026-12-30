/* Výbava počítače (hub/vybava.py): co Aladin na tomhle PC potřebuje.
 *
 * Krok „Počítač“ v průvodci a sekce v Nastavení. Každá věc má stav, tlačítko
 * Nainstalovat (běží na pozadí, průběh je vidět) a když to samo nejde, příkaz
 * ke zkopírování s návodem, kam ho vložit. Rozhoduje a instaluje hub; tady se
 * jen kreslí a posílá. */
(function (global) {
  'use strict';

  const POLL = 1200;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function nazvy(data, ids) {
    return ids.map((id) => (data.polozky.find((p) => p.id === id) || {nazev: id}).nazev).join(', ');
  }

  /* Panel se seznamem. `opts.dev` ukáže i vývojářské věci (Obsidian, gh…),
     `opts.onChange(data)` dostane každý nový stav (průvodce podle něj
     hlídá, jestli je hotové to povinné). */
  function panel(io, opts) {
    opts = opts || {};
    const box = el('div', 'vyb');
    const seznam = el('div', 'vyb-seznam');
    const lista = el('div', 'vyb-lista');
    const znovu = el('button', 'btn ghost', 'Zkontrolovat znovu');
    znovu.type = 'button';
    // Všechno, co chybí, jedním klikem: položky se instalují samy jedna po druhé.
    const vsechno = el('button', 'btn primary', 'Nainstalovat vše');
    vsechno.type = 'button';
    vsechno.hidden = true;
    let vse = false;
    lista.append(vsechno, znovu);
    box.append(seznam, lista);
    let data = null;
    let timer = null;
    const zkouseno = new Set();      // co už se v průvodci samo instalovalo
    const otevreno = new Set();      // u kterých položek je rozbalený ruční návod

    const chyba = (e) => (io.toast ? io.toast(e.message || String(e)) : alert(e.message || e));

    async function nacti(tise) {
      clearTimeout(timer);
      if (!tise) znovu.disabled = true;
      try {
        data = await io.api('vybava');
      } catch (e) {
        seznam.textContent = '';
        seznam.appendChild(el('div', 'set-note', 'Nepodařilo se zjistit, co na počítači je: ' + (e.message || e)));
        znovu.disabled = false;
        return;
      }
      znovu.disabled = false;
      kresli();
      if (opts.onChange) opts.onChange(data);
      if (data.job && data.job.running) timer = setTimeout(() => nacti(true), POLL);
      else if (opts.auto || vse) {
        // V průvodci (a po „Nainstalovat vše“) se chybějící věci doinstalují samy, jedna po druhé;
        // co se jednou nepovedlo, se znovu nezkouší (ruční návod se ukáže).
        const dalsi = viditelne().find((p) => !p.ok && p.auto && !p.ceka_na.length && !zkouseno.has(p.id));
        if (dalsi) { zkouseno.add(dalsi.id); instaluj(dalsi); } else if (vse) { vse = false; kresli(); }
      }
    }

    // Ke které funkci z průvodce (onboarding.js, krok Funkce) položka patří.
    const KE_FUNKCI = {node: 'prohlizec', prohlizec: 'prohlizec', obsidian: 'pamet', gh: 'vyvoj', git: 'vyvoj'};
    function viditelne() {
      if (opts.funkce) {
        // V průvodci jen to povinné a to, co patří k vybraným funkcím.
        return data.polozky.filter((p) => p.povinne || !KE_FUNKCI[p.id] || opts.funkce.has(KE_FUNKCI[p.id]));
      }
      // Bez vývojářského režimu jen to, co se týká každého.
      return data.polozky.filter((p) => !p.dev || opts.dev);
    }

    function kresli() {
      seznam.textContent = '';
      const job = data.job || {};
      const chybi = viditelne().filter((p) => !p.ok && p.auto);
      vsechno.hidden = opts.auto || (!vse && chybi.length < 2);
      vsechno.disabled = vse || !!job.running;
      vsechno.textContent = vse ? 'Instaluju vše…' : 'Nainstalovat vše';
      for (const p of viditelne()) {
        const bezi = job.running && job.id === p.id;
        const row = el('div', 'vyb-polozka ' + (p.ok ? 'ok' : (p.povinne ? 'chybi' : 'volitelne')));
        const hlava = el('div', 'vyb-hlava');
        hlava.appendChild(el('span', 'vyb-ikona', p.ok ? '✓' : (bezi ? '…' : (p.povinne ? '!' : '○'))));
        const texty = el('div', 'vyb-texty');
        const jm = el('div', 'vyb-nazev', p.nazev);
        if (p.povinne && !p.ok) jm.appendChild(el('span', 'vyb-stitek', 'potřeba'));
        if (!p.povinne && !p.ok) jm.appendChild(el('span', 'vyb-stitek dim', 'volitelné'));
        texty.appendChild(jm);
        const popis = el('div', 'vyb-proc', p.ok && p.detail ? p.detail : p.proc);
        if (p.cesta) popis.title = p.cesta;
        texty.appendChild(popis);
        hlava.appendChild(texty);

        const tl = el('div', 'vyb-tlacitka');
        if (!p.ok && !bezi) {
          if (p.auto && !p.ceka_na.length) {
            const b = el('button', 'btn ' + (p.povinne ? 'primary' : 'ghost'), 'Nainstalovat');
            b.type = 'button';
            b.disabled = !!job.running;
            b.title = job.running ? 'Počkej, až doběhne předchozí instalace.' : '';
            b.onclick = () => instaluj(p);
            tl.appendChild(b);
          } else if (p.ceka_na.length) {
            tl.appendChild(el('span', 'vyb-ceka', 'Nejdřív: ' + nazvy(data, p.ceka_na)));
          }
          if (p.rucne || p.odkaz) {
            const r = el('button', 'btn ghost', otevreno.has(p.id) ? 'Skrýt návod' : 'Ručně');
            r.type = 'button';
            r.onclick = () => { otevreno.has(p.id) ? otevreno.delete(p.id) : otevreno.add(p.id); kresli(); };
            tl.appendChild(r);
          }
        }
        hlava.appendChild(tl);
        row.appendChild(hlava);

        // Průběh a výsledek instalace téhle položky.
        if (job.id === p.id && (job.running || job.error || job.lines.length)) {
          if (job.running) {
            const s = job.trva || 0;
            const cas = s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + (s % 60) + ' s';
            row.appendChild(el('div', 'vyb-stav busy', 'Instaluju… (' + cas + ') Stahování může pár minut trvat, okno nech otevřené.'));
          }
          else if (job.ok) row.appendChild(el('div', 'vyb-stav ok', 'Hotovo.'));
          else if (job.error) row.appendChild(el('div', 'vyb-stav err', job.error));
          if (job.lines.length && !job.ok) {
            const det = el('details', 'vyb-log');
            det.appendChild(el('summary', null, 'Podrobnosti'));
            const pre = el('pre');
            pre.textContent = job.lines.slice(-40).join('\n');
            det.appendChild(pre);
            if (job.running) det.open = true;
            row.appendChild(det);
          }
          // Nepovedlo se → rovnou ukázat ruční cestu.
          if (!job.running && !job.ok && (p.rucne || p.odkaz)) otevreno.add(p.id);
        }
        if (!p.ok && otevreno.has(p.id)) row.appendChild(navod(p));
        seznam.appendChild(row);
      }
    }

    function navod(p) {
      const box = el('div', 'vyb-navod');
      if (p.rucne) {
        box.appendChild(el('div', 'vyb-navod-t', 'Zkopíruj příkaz a vlož ho do aplikace ' + data.kde + ':'));
        const ol = el('ol', 'vyb-kroky');
        data.kroky.forEach((k) => ol.appendChild(el('li', null, k)));
        const cmd = el('div', 'vyb-prikaz');
        const code = el('code', null, p.rucne);
        const kop = el('button', 'btn primary', 'Zkopírovat');
        kop.type = 'button';
        kop.onclick = async () => {
          try {
            await io.copy(p.rucne);
            kop.textContent = 'Zkopírováno ✓';
            setTimeout(() => { kop.textContent = 'Zkopírovat'; }, 2500);
          } catch (e) {
            // Schránka nejde — aspoň označit text, ať jde Ctrl+C.
            const r = document.createRange();
            r.selectNodeContents(code);
            const s = getSelection();
            s.removeAllRanges();
            s.addRange(r);
            chyba(new Error('Zkopíruj označený příkaz klávesami Ctrl+C.'));
          }
        };
        cmd.append(code, kop);
        box.append(cmd, ol);
      }
      if (p.odkaz) {
        const a = el('a', 'vyb-odkaz', p.rucne ? 'Nebo stáhni instalačku ze stránek výrobce' : 'Stáhni instalačku ze stránek výrobce');
        a.href = p.odkaz;
        a.target = '_blank';
        a.rel = 'noopener';
        a.onclick = (ev) => { if (io.open) { ev.preventDefault(); io.open(p.odkaz); } };
        const po = el('div', 'vyb-pozn');
        po.append(a, document.createTextNode(' — nainstaluj ji jako jiný program, pak se vrať a klikni na Zkontrolovat znovu.'));
        box.appendChild(po);
      }
      return box;
    }

    async function instaluj(p) {
      otevreno.delete(p.id);
      try {
        data = await io.api('vybava', {akce: 'instaluj', id: p.id});
      } catch (e) {
        chyba(e);
        otevreno.add(p.id);
      }
      nacti(true);
    }

    znovu.onclick = () => nacti(false);
    vsechno.onclick = () => { vse = true; zkouseno.clear(); kresli(); nacti(true); };
    seznam.appendChild(el('div', 'set-dim', 'Zjišťuju, co na počítači je…'));
    nacti(true);
    box.obnov = () => nacti(true);
    box.zastav = () => clearTimeout(timer);
    return box;
  }

  /* Je hotové všechno povinné? (průvodce podle toho mění tlačítko Dál) */
  function hotovoPovinne(data) {
    return !!data && data.polozky.every((p) => !p.povinne || p.ok);
  }

  /* Sekce do Nastavení. */
  function sekce(io) {
    const box = el('div', 'set-sec');
    box.appendChild(el('div', 'set-title', 'Co Aladin v počítači potřebuje'));
    box.appendChild(el('div', 'set-note',
      'Když něco chybí, klikni na Nainstalovat vše. Když to samo nejde, klikni na Ručně — ' +
      'dostaneš příkaz ke zkopírování a návod, kam ho vložit.'));
    const dev = !!(io.state && io.state.config && io.state.config.dev_mode);
    box.appendChild(panel(io, {dev}));
    return box;
  }

  global.HubVybava = {panel, sekce, hotovoPovinne};
})(window);
