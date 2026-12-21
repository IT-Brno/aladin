/* GitHub jen do vybraných repozitářů (hub/github_repa.py).
 *
 * Tři místa, jeden výběr rep (checkbox + Jen čtení / Čtení i zápis):
 *  - Nastavení → Napojení → GitHub: u každého účtu tlačítko „Repozitáře“ —
 *    „Aladin smí jen do těchto repozitářů“ a výměna tokenu za omezený
 *    (fine-grained), aby to hlídal i GitHub, ne jen Aladin;
 *  - sdílení GitHubu kolegům / podkategorii firmy (settings.js shareForm volá
 *    HubGithubRepa.sdileni) — sdílí se jen vybraná repa;
 *  - editor agenta (postavy.js volá HubGithubRepa.agentPole).
 * Do karty GitHubu se tlačítko přidá samo (MutationObserver), settings.js
 * kvůli tomu měnit netřeba. */
(function (global) {
  'use strict';

  const io = () => (typeof global.hubIO === 'function' ? global.hubIO() : null);
  const api = (telo) => io().api('github-repa', telo);
  const toast = (t) => { const i = io(); if (i) i.toast(t); };

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function tl(text, cls, run) {
    const b = el('button', 'btn ' + (cls || 'ghost'), text);
    b.type = 'button';
    if (run) b.onclick = run;
    return b;
  }

  // Seznam rep účtu se načítá jednou za otevření okna (GitHub API, až 5 × 100).
  const CACHE = {};
  function nactiRepa(ucet, obnovit) {
    if (obnovit || !CACHE[ucet]) {
      CACHE[ucet] = api({akce: 'repa', ucet}).then((r) => r.repa || []).catch((e) => {
        delete CACHE[ucet];
        throw e;
      });
    }
    return CACHE[ucet];
  }

  /* Výběr rep. `vybrane` = {„Owner/Repo“: 'cteni'|'zapis'}. Vrací prvek
     s .value() → stejný tvar. Repo, které už ve výpisu není (ztracený
     přístup, ručně přidané), zůstává nahoře, ať se dá odebrat. */
  function vyber(ucet, vybrane, moznosti) {
    moznosti = moznosti || {};
    const stav = new Map(Object.entries(vybrane || {}).map(([k, v]) => [k.toLowerCase(), {repo: k, pravo: v}]));
    const box = el('div', 'ghr-vyber');
    const horni = el('div', 'ghr-horni');
    const hledat = el('input', 'ghr-hledat set-input');
    hledat.type = 'search';
    hledat.placeholder = 'Hledat repozitář…';
    hledat.setAttribute('aria-label', 'Hledat repozitář');
    const pocet = el('span', 'ghr-pocet');
    horni.append(hledat, pocet);
    const seznam = el('div', 'ghr-seznam');
    seznam.setAttribute('role', 'list');
    seznam.appendChild(el('div', 'set-dim', 'Načítám repozitáře z GitHubu…'));
    const rucne = el('div', 'ghr-rucne');
    const rucneIn = el('input', 'set-input');
    rucneIn.type = 'text';
    rucneIn.placeholder = 'vlastník/repo nebo adresa z GitHubu';
    rucneIn.setAttribute('aria-label', 'Přidat repozitář ručně');
    const rucneBtn = tl('Přidat', 'ghost');
    rucne.append(rucneIn, rucneBtn);
    box.append(horni, seznam, rucne);
    let repa = [];

    const prepocti = () => {
      pocet.textContent = stav.size ? `Vybráno: ${stav.size}` : 'Nic nevybráno';
    };

    function radek(r) {
      const klic = r.repo.toLowerCase();
      const row = el('label', 'ghr-radek');
      row.setAttribute('role', 'listitem');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.checked = stav.has(klic);
      const jmeno = el('span', 'ghr-jmeno');
      jmeno.appendChild(el('span', null, r.repo));
      const pozn = [r.soukrome ? 'soukromé' : 'veřejné', r.archiv ? 'archiv' : '',
                    r.chybi ? 'teď ho ve výpisu nevidím' : '', r.popis || ''].filter(Boolean).join(' · ');
      jmeno.appendChild(el('small', null, pozn));
      const pravo = el('select', 'ghr-pravo set-input');
      pravo.setAttribute('aria-label', 'Co smí Claude v ' + r.repo);
      const o1 = el('option', null, 'Jen čtení'); o1.value = 'cteni';
      const o2 = el('option', null, 'Čtení i zápis'); o2.value = 'zapis';
      pravo.append(o1, o2);
      const smiZapis = r.zapis !== false && !r.archiv && moznosti.zapis !== false;
      if (!smiZapis) {
        o2.disabled = true;
        pravo.title = r.archiv ? 'Archivované repo jde jen číst.' : 'Do tohohle repa sám zapisovat nesmíš.';
      }
      pravo.value = (stav.get(klic) || {}).pravo === 'zapis' && smiZapis ? 'zapis' : 'cteni';
      pravo.disabled = !cb.checked;
      cb.onchange = () => {
        if (cb.checked) stav.set(klic, {repo: r.repo, pravo: pravo.value});
        else stav.delete(klic);
        pravo.disabled = !cb.checked;
        prepocti();
      };
      pravo.onchange = () => { if (stav.has(klic)) stav.get(klic).pravo = pravo.value; };
      // Klik na výběr práva nemá přepínat zaškrtnutí labelu.
      pravo.onclick = (e) => e.stopPropagation();
      row.append(cb, jmeno, pravo);
      return row;
    }

    function kresli() {
      const h = hledat.value.trim().toLowerCase();
      seznam.textContent = '';
      const znam = new Set(repa.map((r) => r.repo.toLowerCase()));
      const navic = [...stav.values()].filter((v) => !znam.has(v.repo.toLowerCase()))
        .map((v) => ({repo: v.repo, chybi: true}));
      const vse = navic.concat(
        repa.filter((r) => stav.has(r.repo.toLowerCase())),
        repa.filter((r) => !stav.has(r.repo.toLowerCase())));
      const vidim = vse.filter((r) => !h || r.repo.toLowerCase().includes(h) || (r.popis || '').toLowerCase().includes(h));
      for (const r of vidim.slice(0, 300)) seznam.appendChild(radek(r));
      if (!vidim.length) seznam.appendChild(el('div', 'set-dim', h ? 'Nic takového.' : 'Žádné repozitáře.'));
      prepocti();
    }

    hledat.oninput = kresli;
    rucneBtn.onclick = () => {
      let v = rucneIn.value.trim().replace(/\.git$/i, '');
      const m = v.match(/github\.com[/:]([^/\s]+)\/([^/\s#?]+)/i);
      if (m) v = m[1] + '/' + m[2].replace(/\.git$/i, '');
      if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,38}\/[A-Za-z0-9._-]{1,100}$/.test(v)) {
        toast('Čekám vlastník/repo, třeba firma/web.');
        return;
      }
      stav.set(v.toLowerCase(), {repo: v, pravo: 'cteni'});
      rucneIn.value = '';
      kresli();
    };
    rucneIn.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); rucneBtn.click(); } };

    nactiRepa(ucet).then((r) => { repa = r; kresli(); }).catch((e) => {
      seznam.textContent = '';
      seznam.appendChild(el('div', 'set-warn', 'Repozitáře se nenačetly: ' + e.message +
        ' — přidat je jde i ručně níže.'));
      kresli();
    });
    prepocti();
    box.value = () => Object.fromEntries([...stav.values()].map((v) => [v.repo, v.pravo]));
    return box;
  }

  /* Panel účtu: zapnout omezení, vybrat repa, případně omezený token. */
  function panel(info, zavrit, poUlozeni) {
    const f = el('div', 'svc-form svc-share ghr-panel');
    const zap = el('label', 'svc-person ghr-zap');
    const zapCb = el('input');
    zapCb.type = 'checkbox';
    zapCb.checked = !!info.zapnuto;
    zap.append(zapCb, el('strong', null, 'Aladin smí jen do vybraných repozitářů'));
    f.appendChild(zap);
    f.appendChild(el('div', 'set-note',
      'Nástroje GitHubu v chatech, plánech i u agentů pustí Aladin jen do zaškrtnutých rep. ' +
      'Volání jinam odmítne, hledání zúží na tahle repa. „Jen čtení“ nepustí nic, co by repo měnilo.'));
    const telo = el('div', 'ghr-telo');
    const v = vyber(info.ucet, info.repa);
    telo.appendChild(v);
    f.appendChild(telo);

    const tokenBox = el('div', 'ghr-token');
    if (info.token === 'omezeny') {
      tokenBox.appendChild(el('div', 'set-ok ghr-ok',
        '✓ Token je omezený (fine-grained) — vybraná repa hlídá i GitHub, gh a git v chatu taky.'));
    } else {
      tokenBox.appendChild(el('div', 'mcp-warn',
        'Teď to hlídá jen Aladin. gh a git v chatu pořád používají token na celý účet. ' +
        'Aby to hlídal i GitHub, vytvoř si omezený token jen na tahle repa a vlož ho sem.'));
      const krok = el('div', 'ghr-kroky');
      const odkaz = tl('Vytvořit omezený token na GitHubu', 'ghost', async () => {
        try {
          const r = await api({akce: 'odkaz-token', ucet: info.ucet, repa: v.value()});
          const odkazy = r.odkazy || [];
          if (odkazy[0]) io().open(odkazy[0].url);
          toast(odkazy.length > 1
            ? 'Repa mají víc vlastníků (' + odkazy.map((o) => o.vlastnik).join(', ') + ') — omezený token jde jen pro jednoho. ' +
              'Otevřel jsem ho pro ' + odkazy[0].vlastnik + '. Použít ho jde, až v seznamu zůstanou jen repa ' +
              odkazy[0].vlastnik + ' — jinak nech hlídat jen Aladina.'
            : 'Na GitHubu v „Repository access“ vyber Only select repositories a zaškrtni stejná repa.');
        } catch (e) { toast('Nepovedlo se: ' + e.message); }
      });
      const vstup = el('input', 'ghr-token-in set-input');
      vstup.type = 'password';
      vstup.autocomplete = 'off';
      vstup.placeholder = 'github_pat_…';
      vstup.setAttribute('aria-label', 'Omezený token z GitHubu');
      const pouzit = tl('Ověřit a použít', 'ghost', async () => {
        if (!vstup.value.trim()) { toast('Vlož token z GitHubu.'); return; }
        pouzit.disabled = true;
        try {
          const r = await api({akce: 'token', ucet: info.ucet, token: vstup.value.trim()});
          vstup.value = '';
          toast(r.zprava || (r.ok ? 'Hotovo.' : 'Nepovedlo se.'));
          if (r.ok && poUlozeni) poUlozeni();
        } catch (e) { toast('Nepovedlo se: ' + e.message); }
        pouzit.disabled = false;
      });
      krok.append(odkaz, vstup, pouzit);
      tokenBox.appendChild(krok);
      tokenBox.appendChild(el('small', 'set-dim',
        'Nejdřív repa ulož. Token Aladin ověří (patří tvému účtu, vidí vybraná repa) a nastaví ho ' +
        'pro nástroje GitHubu i gh. Starý token tím z Aladina zmizí.'));
    }
    f.appendChild(tokenBox);

    const sync = () => { telo.hidden = !zapCb.checked; tokenBox.hidden = !zapCb.checked; };
    zapCb.onchange = sync;
    sync();

    const btns = el('div', 'svc-acc');
    const ulozit = tl('Uložit', 'primary', async () => {
      ulozit.disabled = true;
      try {
        await api({akce: 'uloz', ucet: info.ucet, zapnuto: zapCb.checked, repa: v.value()});
        const n = Object.keys(v.value()).length;
        toast(zapCb.checked ? `GitHub ${info.login}: Aladin smí jen do ${n} ${n === 1 ? 'repozitáře' : 'repozitářů'}. Platí hned.`
                            : `GitHub ${info.login}: zase celý účet.`);
        if (poUlozeni) poUlozeni();
      } catch (e) { toast('Nepovedlo se: ' + e.message); }
      ulozit.disabled = false;
    });
    btns.append(ulozit, tl('Zavřít', 'ghost', zavrit));
    f.appendChild(btns);
    return f;
  }

  /* Karta GitHubu v Nastavení → Napojení: tlačítko „Repozitáře“ u účtu
     a štítek, když je omezení zapnuté. */
  let STAV = null;
  let nacitani = null;
  function nactiStav(obnovit) {
    if (obnovit || !nacitani) {
      nacitani = api({akce: 'stav'}).then((s) => { STAV = s; return s; }).catch(() => { nacitani = null; return null; });
    }
    return nacitani;
  }

  const VIDENE = new WeakSet();
  async function doKarty(card) {
    // Nově nakreslená karta (otevřené Nastavení) = čerstvý stav.
    const cerstvy = !VIDENE.has(card);
    VIDENE.add(card);
    const s = await nactiStav(cerstvy);
    if (!s) return;
    for (const wrap of card.querySelectorAll('.svc-acc-wrap')) {
      if (wrap.dataset.ghr) continue;
      const row = wrap.querySelector('.svc-acc');
      const jmeno = row && row.querySelector('.onb-col > span');
      const info = jmeno && (s.ucty || []).find((u) => u.login.toLowerCase() === jmeno.textContent.trim().toLowerCase());
      if (!info) { wrap.dataset.ghr = '-'; continue; }  // nasdílený od jiného
      wrap.dataset.ghr = '1';
      const col = row.querySelector('.onb-col');
      if (info.zapnuto) {
        const n = Object.keys(info.repa || {}).length;
        col.appendChild(el('small', 'ghr-stitek', `jen ${n} ${n === 1 ? 'repozitář' : n < 5 ? 'repozitáře' : 'repozitářů'}` +
          (info.token === 'omezeny' ? ' · hlídá i GitHub' : ' · hlídá Aladin')));
      }
      const slot = el('div', 'svc-slot ghr-slot');
      const btn = tl('Repozitáře', 'ghost');
      btn.title = 'Vyber, do kterých repozitářů smí Claude přes Aladin';
      btn.onclick = () => {
        if (slot.firstChild) { slot.textContent = ''; return; }
        slot.appendChild(panel(info, () => { slot.textContent = ''; }, async () => {
          const nove = await nactiStav(true);
          const i = nove && (nove.ucty || []).find((u) => u.ucet === info.ucet);
          if (i) Object.assign(info, i);
          wrap.dataset.ghr = '';
          const st = col.querySelector('.ghr-stitek');
          if (st) st.remove();
          btn.remove();
          slot.remove();
          doKarty(card);
        }));
      };
      const x = row.querySelector('.mcp-odebrat, .set-x');
      row.insertBefore(btn, x || null);
      wrap.appendChild(slot);
    }
  }

  const obs = new MutationObserver(() => {
    for (const card of document.querySelectorAll('.svc-card[data-service="github"]')) {
      if ([...card.querySelectorAll('.svc-acc-wrap')].some((w) => !w.dataset.ghr)) doKarty(card);
    }
  });
  function start() { obs.observe(document.body, {childList: true, subtree: true}); }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);

  /* Sdílení GitHubu (settings.js shareForm): jen vybraná repa. */
  function sdileni(acc, mine) {
    const box = el('div', 'ghr-sdileni');
    box.appendChild(el('div', 'set-note', 'Do kterých repozitářů? Kolegové dostanou jen tahle repa — ' +
      'brána ostatní nepustí a token neuvidí nikdo z nich.'));
    const v = vyber(acc.name, (mine && mine.repa) || {});
    box.appendChild(v);
    box.value = v.value;
    return box;
  }

  /* Editor agenta (postavy.js): agent jen do vybraných rep účtu. */
  function agentPole(aid, ucet) {
    const box = el('div', 'ghr-agent');
    const login = ucet.replace(/^github-/, '');
    if (!aid) {
      box.appendChild(el('small', 'set-dim', 'Repozitáře pro ' + login + ' vybereš, až agenta uložíš.'));
      return box;
    }
    const btn = tl('Repozitáře…', 'ghost');
    const stitek = el('small', 'set-dim');
    const slot = el('div', 'ghr-slot');
    box.append(btn, stitek, slot);
    let repa = null;
    const popis = () => {
      const n = repa ? Object.keys(repa).length : 0;
      stitek.textContent = repa ? `agent smí jen do ${n} ${n === 1 ? 'repozitáře' : 'repozitářů'}` : 'agent smí, kam smí účet';
    };
    api({akce: 'stav', agent: aid}).then((s) => { repa = (s.agent || {})[ucet] || null; popis(); }).catch(() => {});
    btn.onclick = () => {
      if (slot.firstChild) { slot.textContent = ''; return; }
      const f = el('div', 'svc-form ghr-panel');
      const zap = el('label', 'svc-person');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.checked = !!repa;
      zap.append(cb, el('span', null, 'Agent smí jen do vybraných repozitářů'));
      const v = vyber(ucet, repa || {});
      const sync = () => { v.hidden = !cb.checked; };
      cb.onchange = sync;
      sync();
      const ok = tl('Uložit repa agenta', 'primary', async () => {
        ok.disabled = true;
        try {
          const r = await api({akce: 'agent', agent: aid, ucet, repa: v.value(), bez_omezeni: !cb.checked});
          repa = r.repa || null;
          popis();
          slot.textContent = '';
          toast('Uloženo — platí od dalšího chatu s agentem.');
        } catch (e) { toast('Nepovedlo se: ' + e.message); ok.disabled = false; }
      });
      f.append(zap, v, ok);
      slot.appendChild(f);
    };
    return box;
  }

  global.HubGithubRepa = {vyber, panel, sdileni, agentPole, nactiStav};
})(window);
