/* Nastavení → Předplatné v prostoru, část pro administrátora (gateway/tym.py, server-*):
 * co platí server, kdo na čem jede a brzda společného limitu.
 *
 * Token a klíč API se sem jen vkládají, zpátky je server nevydá. */
(function (global) {
  'use strict';

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  };

  const SERVER_STAV = {
    chybi: 'Aktivní předplatné je odebrané. Účty na předplatném serveru teď nemají na čem jet, vyber jiné.',
    neplatne: 'Přihlášení aktivního předplatného neplatí. Připoj ho znovu, nebo vyber jiné.',
    zadne: 'Server zatím nemá předplatné ani klíč API. Kdo nemá vlastní, přihlašuje se sám.',
    porucha: 'Uložená předplatná serveru jsou poškozená (server.json) a nejde je přečíst.',
  };
  // Na čem účet jede, když ne na předplatném serveru.
  const JEDE = {vlastni: 'Vlastní předplatné', klic: 'Klíč API', prihlaseni: 'Vlastní přihlášení', nic: 'Nic, musí se přihlásit'};

  async function gw(payload) {
    const r = await fetch('/gw/tym', payload === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-Hub-Account': '1'},
      body: JSON.stringify(payload),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || 'Server teď neodpovídá, zkus to za chvíli.');
    return data;
  }

  const lidi = (n) => n + (n === 1 ? ' účet' : n > 1 && n < 5 ? ' účty' : ' účtů');

  function limitClena(l) {
    const out = [];
    if (l.usd) out.push(Number(l.usd).toLocaleString('cs-CZ') + ' $');
    if (l.tokeny) out.push(Number(l.tokeny).toLocaleString('cs-CZ') + ' tokenů');
    if (l.pct) out.push(l.pct + ' %');
    return out.join(' · ');
  }

  /* `skupina(nadpis, [uzly], popis)` a `vyber(popis, volby)` dává settings.js, ať to vypadá
     jako zbytek Nastavení. */
  function blok(io, {skupina, vyber}) {
    const P = global.HubPredplatne;
    const box = el('div', 'pds');
    const zprava = el('div', 'set-note', 'Zjišťuji, na čem server jede…');
    box.appendChild(zprava);
    const ja = String(((io.state && io.state.config && io.state.config.gateway_user) || {}).email || '').toLowerCase();
    let tym = null;                  // seznam členů s nastavením brzdy (kvůli ní)
    let rozepsane = {jinak: false, brzda: false};
    let pokusy = 0;

    const tlacitko = (text, run, cls) => {
      const b = el('button', cls || 'btn ghost', text);
      b.type = 'button';
      b.onclick = run;
      return b;
    };
    async function volej(payload, hotovo) {
      try {
        const s = await gw(payload);
        kresli(s);
        if (hotovo) io.toast(typeof hotovo === 'function' ? hotovo(s) : hotovo);
        return s;
      } catch (err) { io.toast(err.message); return null; }
    }
    const nacti = () => volej({akce: 'server-stav'});

    /* ── co server platí ─────────────────────────────────────────────────── */
    function polozka(it, s) {
      const api = it.id === 'api';
      const on = s.aktivni === it.id;
      const r = el('div', 'pd-item' + (on ? ' on' : ''));
      const pouzit = async () => {
        if (!(await P.potvrd('Všechny účty na předplatném serveru přejdou na „' + it.label + '“. Rozdělaná práce ' +
            'doběhne na původním.', {title: 'Přepnout předplatné serveru?', ok: 'Přepnout'}))) return;
        volej({akce: 'server-aktivovat', id_predplatneho: it.id}, 'Server teď jede na „' + it.label + '“.');
      };
      const radio = tlacitko('', () => { if (!on) pouzit(); }, 'pd-radio');
      radio.setAttribute('role', 'radio');
      radio.setAttribute('aria-checked', on ? 'true' : 'false');
      radio.setAttribute('aria-label', (on ? 'Používá se: ' : 'Použít ') + it.label);
      const main = el('div', 'pd-main');
      const name = el('div', 'pd-name');
      name.appendChild(el('span', 'pd-label', it.label));
      if (on) name.appendChild(el('span', 'pd-tag', 'používá se'));
      main.appendChild(name);
      const sub = api ? ['platí se podle spotřeby']
        : [it.tarif_nazev, it.email, it.expires && (it.expiring ? 'brzy vyprší, platí do ' : 'platí do ') + P.date(it.expires)];
      main.appendChild(el('div', 'pd-sub' + (it.expiring ? ' warn' : ''), sub.filter(Boolean).join(' · ')));
      if (api && s.kredit && s.kredit.dosel) {
        const k = el('div', 'pd-sub chyba', 'Došel kredit, Claude neodpovídá: ' + s.kredit.lide.join(', ') + '. ');
        const a = el('a', null, 'Dobít kredit');
        a.href = s.kredit.odkaz;
        a.target = '_blank';
        a.rel = 'noopener';
        k.appendChild(a);
        main.appendChild(k);
      }
      const l = (s.limity || {})[it.id];
      if (l) main.appendChild(P.limity(l));
      else if (s.limity_pocita && !api) main.appendChild(el('div', 'pd-sub', 'Zjišťuji limit…'));
      const acts = el('div', 'pd-acts');
      if (!api) {
        acts.appendChild(tlacitko(it.email ? 'Upravit' : 'Doplnit e-mail', async () => {
          const u = await P.upravit(it, {title: 'Upravit předplatné'});
          if (u) volej({akce: 'server-udaje', id_predplatneho: it.id, nazev: u.label, email: u.email}, 'Uloženo.');
        }, 'pd-link'));
        if (it.expiring || (l && l.druh === 'vyprselo')) {
          acts.appendChild(tlacitko('Připojit znovu', () => pridej(it.id), 'pd-link'));
        }
      }
      acts.appendChild(tlacitko('Odebrat', async () => {
        const text = (api ? 'Klíč se ze serveru smaže.' : 'Token se ze serveru smaže, přidat ho můžeš kdykoli znovu.') +
          (on ? ' Právě se používá: účty na předplatném serveru nebudou mít na čem jet, dokud nevybereš jiné.' : '');
        if (!(await P.potvrd(text, {title: 'Odebrat „' + it.label + '“?', ok: 'Odebrat', danger: true}))) return;
        volej(api ? {akce: 'server-klic-smazat'} : {akce: 'server-odebrat', id_predplatneho: it.id}, 'Odebráno.');
      }, 'pd-link danger'));
      main.appendChild(acts);
      r.append(radio, main);
      if (!on) r.appendChild(tlacitko('Použít', pouzit, 'btn ghost pd-use'));
      return r;
    }

    async function pridej(replace) {
      const pred = new Set((posledni && posledni.items || []).map((x) => x.id));
      const r = await P.pridatServeru(io, {replace: replace || ''});
      if (!r || !r.done) return;
      const s = await nacti();
      const nove = !replace && s && (s.items || []).find((x) => !pred.has(x.id));
      if (!nove) return;
      const u = await P.upravit(nove, {title: 'Předplatné je přidané', nove: true});
      if (u) volej({akce: 'server-udaje', id_predplatneho: nove.id, nazev: u.label, email: u.email}, 'Uloženo.');
    }

    /* Druhé dvě cesty (hotový token, klíč API) potřebuje málokdo, proto sbalené. */
    function jinak(s) {
      const det = el('details', 'pds-det');
      det.open = rozepsane.jinak;
      det.ontoggle = () => { rozepsane.jinak = det.open; };
      det.appendChild(el('summary', null, 'Přidat tokenem nebo klíčem API'));
      const pole = (popis, misto, text, akce) => {
        const i = el('input', 'set-input');
        i.type = 'password';
        i.autocomplete = 'new-password';
        i.placeholder = misto;
        i.setAttribute('aria-label', popis);
        const r = el('div', 'clen-server-token');
        r.append(i, tlacitko(text, () => {
          if (!i.value.trim()) { io.toast('Nejdřív ho vlož.'); i.focus(); return; }
          akce(i.value.trim());
        }));
        det.append(el('div', 'set-note', popis), r);
      };
      pole('Token předplatného (příkaz claude setup-token)', 'sk-ant-oat…', 'Připojit',
        (v) => volej({akce: 'server-pridat', token: v}, 'Předplatné serveru je přidané.'));
      pole('Klíč API, platí se podle spotřeby (console.anthropic.com → API keys)',
        s.klic_api ? 'nový klíč nahradí uložený' : 'sk-ant-api…', 'Uložit klíč',
        (v) => volej({akce: 'server-klic-ulozit', klic: v}, 'Klíč API je uložený.'));
      return det;
    }

    /* ── kdo na čem jede ─────────────────────────────────────────────────── */
    function clovek(c) {
      const kdo = c.name || c.email;
      const r = el('div', 'pds-clovek');
      const jmeno = el('div', 'pds-kdo');
      jmeno.append(el('div', 'pd-label', kdo),
        el('div', 'pd-sub', [c.name ? c.email : '', c.role === 'admin' ? 'administrátor' : c.externi ? 'externí' : '']
          .filter(Boolean).join(' · ')));
      if (c.stoji) jmeno.appendChild(el('div', 'pd-sub chyba', 'Claude teď neodpovídá, došel kredit'));
      r.appendChild(jmeno);
      const jinde = JEDE[c.jede === 'server' ? c.bez : c.jede] || JEDE.nic;
      if (c.email.toLowerCase() === ja) {
        // Svoje si každý přepíná nahoře, ať je to na jednom místě.
        r.appendChild(el('div', 'pds-na', c.jede === 'server' ? 'Předplatné serveru' : jinde));
      } else {
        const v = vyber('Na čem jede ' + kdo, [['server', 'Předplatné serveru'], ['bez', jinde]]);
        v.classList.add('pds-na');
        const ted = c.jede === 'server' ? 'server' : 'bez';
        v.value = ted;
        v.onchange = async () => {
          const on = v.value === 'server';
          const text = on
            ? kdo + ' pojede na předplatném serveru a bude čerpat ze společného limitu.' +
              (c.externi ? ' Je to tvůj vlastní účet, který nepoužívá nikdo jiný?' : '')
            : kdo + ' přejde jinam: ' + jinde.toLowerCase().replace('api', 'API') + '.';
          if (!(await P.potvrd(text, {title: 'Přepnout ' + kdo + '?', ok: on && c.externi ? 'Ano, je můj' : 'Přepnout'}))) {
            v.value = ted;
            return;
          }
          v.disabled = true;
          try {
            await gw(c.externi || (on && !c.povoleno) ? {akce: 'predplatne-povolit', id: c.id, zapnout: on}
              : {akce: 'predplatne-zdroj', id: c.id, zdroj: on ? 'server' : 'vlastni'});
            io.toast(kdo + (on ? ' jede na předplatném serveru.' : ' už na předplatném serveru nejede.'));
            nacti();
          } catch (err) { io.toast(err.message); v.value = ted; v.disabled = false; }
        };
        r.appendChild(v);
      }
      const lim = limitClena(c.limit || {});
      r.appendChild(el('div', 'pds-limit', lim ? 'limit ' + lim + ' týdně' : 'bez limitu'));
      return r;
    }

    function lide(s) {
      const box = el('div', 'pds-lide');
      const poradi = (c) => (c.stoji ? 0 : 1);
      const vse = (s.lide || []).slice().sort((a, b) => poradi(a) - poradi(b)
        || (a.name || a.email).localeCompare(b.name || b.email, 'cs'));
      for (const c of vse) box.appendChild(clovek(c));
      if (s.zmeni && ['ok', 'api'].includes(s.stav)) {
        box.appendChild(tlacitko('Přepnout všechny na předplatné serveru', async () => {
          if (!(await P.potvrd('Přepne se ' + lidi(s.zmeni) + '. Vlastní předplatná zůstanou uložená a každý se může ' +
              'přepnout zpátky. Externích účtů se to netýká.', {title: 'Přepnout všechny?', ok: 'Přepnout'}))) return;
          volej({akce: 'vsichni-na-server'}, (o) => 'Přepnuto: ' + lidi(o.prepnuto) + '.');
        }, 'btn ghost pds-vsichni'));
      }
      return box;
    }

    /* ── brzda (gateway/brzda.py) ────────────────────────────────────────── */
    function brzda(d) {
      const det = el('details', 'pds-det');
      det.open = rozepsane.brzda;
      det.ontoggle = () => { rozepsane.brzda = det.open; };
      const s = el('summary', null, 'Brzda společného limitu ');
      s.appendChild(el('span', 'set-dim', d.brzda ? 'zapnutá' : 'vypnutá'));
      det.appendChild(s);
      det.appendChild(el('div', 'set-note', 'Hlídá, aby jeden člověk nevyčerpal společný limit dlouho před obnovením. ' +
        'Rozdělaná práce doběhne, nová zpráva počká. Platí jen pro účty na předplatném serveru.'));
      det.appendChild(el('div', 'set-note', 'Nejvýš smí být vyčerpáno: 4 h a víc před obnovením 5hodinového limitu 50 %, ' +
        '3 h 75 %, 2 h 90 %, 1 h 95 %, 30 min 98 %, 15 min 99 %, 5 min 99,5 %. Týdenní limit má stejný tvar ' +
        'roztažený na 7 dní (50 % do 5,6 dne před obnovením, 90 % 2,8 dne).'));
      const uloz = async (zmena) => {
        try {
          await gw(Object.assign({akce: 'brzda'}, zmena));
          tym = await gw();
          io.toast('Uloženo.');
          if (posledni) kresli(posledni);
          return true;
        } catch (err) { io.toast(err.message); return false; }
      };
      const rezim = vyber('Brzda společného limitu', [['0', 'Vypnutá'], ['1', 'Zapnutá']]);
      rezim.value = d.brzda ? '1' : '0';
      rezim.onchange = async () => {
        rezim.disabled = true;
        if (!(await uloz({zapnout: rezim.value === '1'}))) { rezim.disabled = false; rezim.value = d.brzda ? '1' : '0'; }
      };
      const pro = vyber('Pro koho brzda platí', [['vsichni', 'Všechny na předplatném serveru'], ['vybrane', 'Jen vybrané účty']]);
      pro.value = d.brzda_pro || 'vsichni';
      const radek = el('div', 'set-row');
      radek.append(rezim, pro);
      det.appendChild(radek);
      const vybrani = el('div', 'clen-brzda-ucty');
      const zaskrtnute = new Set(d.brzda_ucty || []);
      const seznam = el('div', 'clen-brzda-seznam');
      for (const c of (d.lide || []).filter((x) => !x.archivovany)) {
        const l = el('label', 'clen-brzda-ucet');
        const ch = el('input');
        ch.type = 'checkbox';
        ch.checked = zaskrtnute.has(c.id);
        ch.onchange = () => { if (ch.checked) zaskrtnute.add(c.id); else zaskrtnute.delete(c.id); };
        const kdo = el('span');
        kdo.appendChild(el('span', 'clen-brzda-jmeno', c.name || c.email));
        if (c.name) kdo.appendChild(el('span', 'set-dim', c.email));
        l.append(ch, kdo);
        seznam.appendChild(l);
      }
      const ulozit = tlacitko('Uložit výběr', async () => {
        if (!zaskrtnute.size) { io.toast('Zaškrtni aspoň jeden účet.'); return; }
        ulozit.disabled = true;
        if (!(await uloz({pro: 'vybrane', ucty: [...zaskrtnute]}))) ulozit.disabled = false;
      });
      vybrani.append(seznam, ulozit);
      vybrani.hidden = pro.value !== 'vybrane';
      det.appendChild(vybrani);
      pro.onchange = () => {
        vybrani.hidden = pro.value !== 'vybrane';
        if (pro.value === 'vsichni' && d.brzda_pro === 'vybrane') uloz({pro: 'vsichni'});
      };
      return det;
    }

    /* ── celé ────────────────────────────────────────────────────────────── */
    let posledni = null;
    function kresli(s) {
      posledni = s;
      box.textContent = '';
      const items = (s.items || []).concat(s.klic_api ? [{id: 'api', label: 'Klíč API serveru'}] : []);
      const akt = items.find((x) => x.id === s.aktivni);
      const jede = (s.lide || []).filter((c) => c.jede === 'server').length;
      const vadny = SERVER_STAV[s.stav] || s.chyba;
      const l = akt && (s.limity || {})[akt.id];
      const pruh = akt && !vadny
        ? P.pruh('Server teď jede na: ', akt.label, [jede ? 'Používá ho ' + lidi(jede) + ', limit mají společný.' : 'Zatím ho nikdo nepoužívá.',
          P.limitVeta(l)].filter(Boolean).join(' '), P.stupenLimitu(l))
        : P.pruh('Server teď nemá na čem jet', '', vadny || SERVER_STAV.zadne, s.stav === 'zadne' ? 'blizko' : 'nad');
      const plati = el('div', 'pds-plati');
      if (items.length) {
        const list = el('div', 'pd-list');
        list.setAttribute('role', 'radiogroup');
        list.setAttribute('aria-label', 'Na čem server jede');
        for (const it of items) list.appendChild(polozka(it, s));
        plati.appendChild(list);
      }
      const row = el('div', 'pd-row pd-foot');
      row.appendChild(tlacitko('+ Přidat předplatné', () => pridej(''), items.length ? 'btn ghost' : 'btn primary'));
      plati.append(row, jinak(s));
      box.append(pruh, skupina('Co server platí', [plati]), skupina('Kdo na čem jede', [lide(s)]));
      if (tym) box.appendChild(skupina('Pravidla', [brzda(tym)]));
      if (s.limity_pocita && pokusy++ < 4) {
        setTimeout(() => {
          // Kdo zrovna něco píše nebo vybírá, tomu se formulář pod rukama nepřekreslí.
          if (box.isConnected && !box.contains(document.activeElement)) nacti();
        }, 3000);
      }
    }

    (async () => {
      try { tym = await gw(); } catch (_) { tym = null; }
      if ((await nacti()) || posledni) return;
      zprava.textContent = 'Předplatné serveru se nepodařilo načíst. ';
      zprava.appendChild(tlacitko('Zkusit znovu', nacti, 'pd-link'));
    })();
    return box;
  }

  global.HubPredplatneSprava = {blok};
})(window);
