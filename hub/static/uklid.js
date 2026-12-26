/* Týdenní úklid klikáním — jen v prostoru na serveru (gateway/uklid_tydne.py).
 *
 * Jednou za týden se samo otevře okno se seznamem, co v prostoru zabírá místo
 * a nejspíš už není potřeba. Člověk zaškrtne, co může pryč, a je hotovo.
 * Dočasné věci zmizí hned, všechno ostatní počká týden v koši.
 *
 *  - `apply(io)`  po každém načtení /api/state (hub.js, reload): začne hlídat,
 *                 jestli je čas okno ukázat. V cizím prostoru (host) nedělá nic.
 *  - `otevrit()`  okno hned (Nastavení → Úložiště).
 *
 * Kdy okno ukázat, ví brána (`ukazat`), takže se neopakuje na každém zařízení.
 * Nikdy neskočí do psaní ani přes jiné okno: počká, až je klid.
 */
'use strict';

(function (global) {

  const PO_STARTU = 20 * 1000;
  const ZNOVU = 3 * 60 * 60 * 1000;
  const KLID = 8 * 1000;
  let io = null;
  let hlidam = false;
  let posledniKlavesa = 0;
  let otevrene = false;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  const velikost = (b) => global.HubUloziste.velikost(b);

  async function gw(payload) {
    const r = await fetch('/gw/uloziste/uklid', payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'Server teď neodpovídá, zkus to za chvíli.');
    return d;
  }

  function apply(hubio) {
    io = hubio;
    const st = io.state || {};
    if (hlidam || st.guest || !(st.config && st.config.gateway_user)) return;
    hlidam = true;
    document.addEventListener('keydown', () => { posledniKlavesa = Date.now(); }, true);
    setTimeout(zkus, PO_STARTU);
    setInterval(zkus, ZNOVU);
  }

  async function zkus() {
    if (otevrene) return;
    if (document.hidden) {
      document.addEventListener('visibilitychange', () => setTimeout(zkus, KLID), {once: true});
      return;
    }
    if (Date.now() - posledniKlavesa < KLID || document.querySelector('.hd-wrap, [aria-modal="true"]')) {
      setTimeout(zkus, KLID);
      return;
    }
    let d;
    try { d = await gw(); } catch (e) { return; }     // starší brána okno nezná
    if (d.ukazat) okno(d, true);
  }

  async function otevrit() {
    let d;
    try { d = await gw(); } catch (e) { if (io) io.toast(e.message); return; }
    if (!d.polozky.length) { if (io) io.toast('Teď tu nic na smazání není.'); return; }
    okno(d, false);
  }

  function okno(d, sam) {
    if (otevrene) return;
    otevrene = true;
    const predtim = document.activeElement;
    const vybrane = new Set(d.polozky.filter((p) => p.vybrano).map((p) => p.id));
    let polozky = d.polozky.slice();
    const wrap = el('div', 'hd-wrap');
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-labelledby', 'uk-titul');
    const box = el('div', 'hd-box uk-box');
    wrap.appendChild(box);

    const konec = () => {
      if (!otevrene) return;
      otevrene = false;
      document.removeEventListener('keydown', klavesy, true);
      wrap.classList.add('zavira');
      setTimeout(() => wrap.remove(), 120);
      try { if (predtim && predtim.focus) predtim.focus({preventScroll: true}); } catch (_) { /* nic */ }
      document.dispatchEvent(new CustomEvent('hub-uklid'));
    };
    const klavesy = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); konec(); } };
    document.addEventListener('keydown', klavesy, true);
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap && !sam) konec(); });

    // Co leží uvnitř zaškrtnuté složky, odejde s ní — nepočítá se dvakrát.
    const uvnitr = (p) => {
      const slozky = polozky.filter((x) => x !== p && vybrane.has(x.id)).flatMap((x) => x.cesty);
      return p.cesty.every((c) => slozky.some((s) => c.startsWith(s + '/')));
    };
    const soucet = () => polozky.filter((p) => vybrane.has(p.id) && !uvnitr(p)).reduce((s, p) => s + p.bajtu, 0);

    function radek(p) {
      const spolu = uvnitr(p);
      const r = el('div', 'uk-radek' + (vybrane.has(p.id) || spolu ? ' on' : ''));
      const l = el('label', 'uk-volba');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.checked = vybrane.has(p.id) || spolu;
      cb.disabled = spolu;
      cb.onchange = () => { if (cb.checked) vybrane.add(p.id); else vybrane.delete(p.id); kresli(p.id); };
      cb.dataset.id = p.id;
      const t = el('span', 'uk-text');
      t.appendChild(el('span', 'uk-nazev', p.nazev));
      t.appendChild(el('span', 'uk-popis', spolu ? 'Odejde s celou složkou, kterou máš zaškrtnutou.' : p.popis));
      l.append(cb, t, el('span', 'uk-velikost', velikost(p.bajtu)));
      r.appendChild(l);
      const n = el('button', 'uk-nechat', 'Nechat');
      n.type = 'button';
      n.title = 'Tohle potřebuju, už mi to nenabízej';
      n.onclick = async () => {
        n.disabled = true;
        try { await gw({akce: 'nechat', id: p.id}); } catch (e) { if (io) io.toast(e.message); n.disabled = false; return; }
        polozky = polozky.filter((x) => x !== p);
        vybrane.delete(p.id);
        if (polozky.length) kresli(); else konec();
      };
      r.appendChild(n);
      return r;
    }

    function kresli(fokus) {
      const posun = box.querySelector('.uk-seznam') ? box.querySelector('.uk-seznam').scrollTop : 0;
      box.textContent = '';
      const h = el('div', 'hd-title', 'Co z tohohle můžeme smazat?');
      h.id = 'uk-titul';
      box.appendChild(h);
      box.appendChild(el('div', 'uk-uvod', 'Na serveru zabíráš ' + velikost(d.pouzito) +
        (d.kvota ? ' a tvůj limit je ' + velikost(d.kvota) : '') + '. Zaškrtni, co už nepotřebuješ.'));
      const seznam = el('div', 'uk-seznam');
      const skupina = (nadpis, popis, list) => {
        if (!list.length) return;
        seznam.appendChild(el('div', 'uk-skupina', nadpis));
        seznam.appendChild(el('div', 'uk-skupina-popis', popis));
        for (const p of list) seznam.appendChild(radek(p));
      };
      skupina('Dočasné věci', 'Smažou se hned. Kdyby byly potřeba, stáhnou se znovu.', polozky.filter((p) => p.hned));
      skupina('Tohle posuď ty', 'Počká to ' + d.kos_dni + ' dní v koši, do té doby to jde vrátit.', polozky.filter((p) => !p.hned));
      box.appendChild(seznam);
      const btns = el('div', 'hd-btns uk-btns');
      if (sam) {
        const v = el('button', 'uk-vypnout', 'Už neukazovat');
        v.type = 'button';
        v.title = 'Znovu zapnout jde v Nastavení → Úložiště';
        v.onclick = async () => {
          try { await gw({akce: 'nastavit', zapnout: false}); } catch (e) { if (io) io.toast(e.message); return; }
          if (io) io.toast('Dobře. Zapnout to zase jde v Nastavení → Úložiště.');
          konec();
        };
        btns.appendChild(v);
      }
      const ne = el('button', 'btn ghost', sam ? 'Teď ne' : 'Zavřít');
      ne.onclick = konec;
      const kolik = soucet();
      const ano = el('button', 'btn primary', kolik ? 'Smazat ' + velikost(kolik) : 'Smazat');
      ano.disabled = !kolik;
      ano.onclick = () => smaz(ano, ne);
      btns.append(ne, ano);
      box.appendChild(btns);
      seznam.scrollTop = posun;
      const f = fokus && box.querySelector('input[data-id="' + fokus + '"]');
      if (f) f.focus({preventScroll: true});
    }

    async function smaz(ano, ne) {
      ano.disabled = ne.disabled = true;
      ano.textContent = 'Mažu…';
      let r;
      try { r = await gw({akce: 'smazat', ids: [...vybrane]}); } catch (e) {
        if (io) io.toast(e.message);
        kresli();
        return;
      }
      box.textContent = '';
      const h = el('div', 'hd-title', r.hotovo ? 'Hotovo, díky' : 'Smazat se to nepovedlo');
      h.id = 'uk-titul';
      box.appendChild(h);
      const t = el('div', 'hd-text');
      if (r.uvolneno) t.appendChild(el('p', '', 'Uvolnilo se ' + velikost(r.uvolneno) + '.'));
      if (r.do_kose) t.appendChild(el('p', '', velikost(r.do_kose) + ' je v koši a za ' + d.kos_dni +
        ' dní zmizí. Vrátit to jde v Nastavení → Úložiště.'));
      if (r.chyby.length) t.appendChild(el('p', '', 'Nepovedlo se: ' + r.chyby.join(', ') + '.'));
      box.appendChild(t);
      const btns = el('div', 'hd-btns');
      const ok = el('button', 'btn primary', 'Zavřít');
      ok.onclick = konec;
      btns.appendChild(ok);
      box.appendChild(btns);
      ok.focus();
    }

    kresli();
    document.body.appendChild(wrap);
    if (sam) gw({akce: 'videno'}).catch(() => {});
  }

  /* Část Nastavení → Úložiště: okno kdykoli, vypínač, koš. */
  function sekce(hubio) {
    io = hubio;
    const s = el('div', 'ul-pod');
    const obnov = async () => {
      let d;
      try { d = await gw(); } catch (e) { s.textContent = ''; return; }
      s.textContent = '';
      s.appendChild(el('div', 'ul-nadpis', 'Úklid klikáním'));
      s.appendChild(el('div', 'set-note', d.polozky.length
        ? 'Zaškrtneš, co už nepotřebuješ, a je to pryč. Teď je na výběr ' + velikost(d.celkem) + '.'
        : 'Teď tu nic na smazání není.'));
      const a = el('div', 'set-row ul-akce');
      const b = el('button', 'btn primary', 'Vybrat, co smazat');
      b.disabled = !d.polozky.length;
      b.onclick = () => otevrit();
      a.appendChild(b);
      if (d.nechano) {
        const n = el('button', 'btn ghost', 'Vrátit do nabídky, co sis nechal(a) (' + d.nechano + ')');
        n.onclick = () => akce({akce: 'ukazat-nechane'});
        a.appendChild(n);
      }
      s.appendChild(a);
      if (d.server) {
        const l = el('label', 'set-row ul-cloud-auto');
        const cb = el('input');
        cb.type = 'checkbox';
        cb.checked = d.zapnuto;
        cb.onchange = () => akce({akce: 'nastavit', zapnout: cb.checked});
        l.append(cb, el('span', '', 'Jednou týdně mi samo ukázat, co jde smazat'));
        s.appendChild(l);
      }
      if (d.kos.length) {
        s.appendChild(el('div', 'ul-nadpis ul-cloud-pres', 'Koš (' + d.kos.length + ')'));
        const list = el('div', 'ul-slozky uk-kos');
        for (const k of d.kos) {
          const r = el('div', 'ul-slozka ul-cloud-zaznam');
          const jm = el('span', 'ul-slozka-jm', '~/' + k.cesta);
          jm.title = '~/' + k.cesta;
          const zbyva = Math.max(0, Math.ceil(d.kos_dni - (Date.now() / 1000 - k.kdy) / 86400));
          const v = el('button', 'btn ghost', 'Vrátit');
          v.onclick = () => akce({akce: 'vratit', id: k.id}, 'Vráceno na původní místo.');
          r.append(jm, el('span', 'set-dim', zbyva > 1 ? 'ještě ' + zbyva + (zbyva < 5 ? ' dny' : ' dní') : 'zmizí do zítřka'),
            el('span', 'ul-slozka-v', velikost(k.bajtu)), v);
          list.appendChild(r);
        }
        s.appendChild(list);
      }
    };
    const akce = async (payload, hlaska) => {
      try { await gw(payload); if (hlaska) io.toast(hlaska); } catch (e) { io.toast(e.message); }
      obnov();
    };
    const poOkne = () => { if (s.isConnected) obnov(); else document.removeEventListener('hub-uklid', poOkne); };
    document.addEventListener('hub-uklid', poOkne);
    obnov();
    return s;
  }

  global.HubUklid = {apply, otevrit, sekce};
})(window);
