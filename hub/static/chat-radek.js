/* Seznam chatů: druh chatu (barva a ikonka), sloučení s chaty ze serveru a jeden řádek.
   Společné pro hlavní okno (hub.js) a widget na ploše (widget.js), ať mají stejné barvy.
   Stránka k tomu dodá STATE, ZRCADLO, RELACE, onServer() a prostorCesty(). */
'use strict';

/* Místní chaty doplněné o chaty ze serveru (jen na počítači). */
function slucZrcadlo(chats) {
  // Chaty ze serveru se ukazují vždycky, když je počítač přihlášený — i s volbou
  // „Počítač“ a s vypnutou kopií (Adam Uher a Jura, 6. 11. 2026: „osobní chaty na
  // serveru chci vidět i lokálně, modře“). Volba místa mění jen, kam se ukládají nové.
  if (onServer() || !ZRCADLO || !(ZRCADLO.zapnuto || ZRCADLO.pripojeno)) return chats;
  const drziServer = new Set(ZRCADLO.server || []);
  const out = chats.map((c) => (drziServer.has(c.id) ? {...c, server: true} : c));
  const mistni = new Map(out.map((c) => [c.id, c]));
  const skryt = new Set();
  for (const s of ZRCADLO.chaty || []) {
    const m = mistni.get(s.id);
    if (m) {
      // Druh chatu podle serveru: sdílený tam / firemní tam (barva v seznamu).
      if (s.sdileny) m.sdileny = true;
      if (s.firma && !m.firma) m.firma = s.firma;
      if (s.prohlizec) m.prohlizec = true;
      if (s.volani && !m.volani) m.volani = s.volani;
      // Kopie našeho chatu, nebo náš chat, ve kterém server pokračoval.
      if (s.drzi === 'server' && (drziServer.has(s.id) || s.updated > m.updated + 5)) {
        Object.assign(m, {server: true, title: s.title, posledni: s.posledni,
                          posledni_kdo: s.posledni_kdo, updated: Math.max(m.updated, s.updated)});
      }
      continue;
    }
    if (s.drzi === 'pc') continue;          // kopie z jiného počítače
    // Server v našem chatu pokračoval pod novým číslem: místní starší kopie pryč.
    for (const p of s.parents || []) {
      const st = mistni.get(p);
      if (st && st.updated <= s.updated) skryt.add(p);
    }
    out.push({id: s.id, title: s.title, prompt: s.prompt, posledni: s.posledni,
              posledni_kdo: s.posledni_kdo, updated: s.updated, cwd: '', project: '',
              exists: true, server: true, firma: s.firma || '', sdileny: !!s.sdileny,
              prohlizec: !!s.prohlizec, ...(s.volani ? {volani: s.volani} : {})});
  }
  return out.filter((c) => !skryt.has(c.id));
}

/* ── Řádek chatu jako ve WhatsAppu ────────────────────────────────────────
   Kulatá ikonka v barvě druhu chatu (osobní modrá, firemní fialová, sdílený
   zelená), název a čas poslední zprávy, pod tím začátek poslední odpovědi.
   Stejný řádek mají i chaty, které mi někdo sdílí (renderRelace). */
const DRUH_IKONA = {osobni: 'i-user', server: 'i-user', firma: 'i-firma', sdileny: 'i-users', terminal: 'i-terminal',
  prohlizec: 'i-globe', volani: 'i-phone'};

function druhChatu(c) {
  // Sdílený chat je zelený vždycky — i když vznikl jako firemní a sdílel se až potom
  // (Jura, 6. 11. 2026). Dřív zůstal fialový a sdílení nebylo na první pohled vidět.
  if (mojeRelace(c)) return 'sdileny';
  if (!onServer() && c.sdileny) return 'sdileny';     // na počítači: sdílený na serveru
  // Chat z rozšíření Aladin v prohlížeči (hub/rozsireni.py) — žlutý, filtr „Prohlížeč“.
  if (c.prohlizec) return 'prohlizec';
  // Hovor z Křemílka (hub/telefon.py) — oranžový s telefonem, filtr „Hovory“.
  if (c.volani) return 'volani';
  // Místo chatu (hub/misto.py): chat z počítače s místem na serveru je modrý / fialový.
  if (!onServer() && c.misto && c.misto.kde === 'server') return c.misto.firma ? 'firma' : 'server';
  if (prostorCesty(c.cwd) || (!onServer() && c.firma)) return 'firma';
  // Na počítači: osobní chat ze serveru modře, chat z tohohle počítače oranžově.
  if (!onServer() && c.server) return 'server';
  return 'osobni';
}

/* Čas jako v seznamu chatů ve WhatsAppu: dnes hodiny, včera „Včera“, tento
   týden den, starší datum. */
// Formátovače jednou: toLocale…String s volbami si pokaždé staví nový
// Intl.DateTimeFormat — u seznamu se stovkami chatů to bylo znát.
const CHAT_FMT = {
  hm: new Intl.DateTimeFormat('cs-CZ', {hour: '2-digit', minute: '2-digit'}),
  den: new Intl.DateTimeFormat('cs-CZ', {weekday: 'long'}),
  dmr: new Intl.DateTimeFormat('cs-CZ', {day: 'numeric', month: 'numeric', year: '2-digit'}),
  dm: new Intl.DateTimeFormat('cs-CZ', {day: 'numeric', month: 'numeric'}),
};
function chatCas(t) {
  if (!t) return '';
  const now = new Date();
  const dnes = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  const d = new Date(t * 1000);
  if (t >= dnes) return CHAT_FMT.hm.format(d);
  if (t >= dnes - 86400) return 'Včera';
  if (t >= dnes - 6 * 86400) {
    const den = CHAT_FMT.den.format(d);
    return den.charAt(0).toUpperCase() + den.slice(1);
  }
  const loni = d.getFullYear() !== now.getFullYear();
  return (loni ? CHAT_FMT.dmr : CHAT_FMT.dm).format(d);
}

/* Moje sdílení tohoto chatu — i když konverzace mezitím pokračovala pod novým
   id (obnovení): sdílení zná id z doby, kdy vzniklo (`predci`, hub/chats.py). */
function mojeRelace(c) {
  const predci = c.predci || [];
  return (RELACE.moje || []).find((x) => x.chat === c.id || predci.includes(x.chat)) || null;
}

function chatNahled(c) {
  const text = c.posledni || (c.prompt && c.prompt !== c.title ? c.prompt : '') || '';
  return (c.posledni_kdo === 'ty' && text ? 'Ty: ' : '') + text;
}

function chatRadek({druh, titulek, cas, nahled, stav, bezHvezdy, stitek}) {
  const item = document.createElement('button');
  item.type = 'button';
  item.className = 'chat-item chat-wa druh-' + druh;
  item.innerHTML =
    '<span class="chat-av"><svg class="ico"><use href="#' + (DRUH_IKONA[druh] || 'i-user') + '"/></svg></span>' +
    '<span class="chat-body">' +
      '<span class="chat-r1"><span class="chat-title"></span><span class="chat-cas"></span></span>' +
      '<span class="chat-r2">' + (stitek ? '<span class="chat-stitek"></span>' : '') + '<span class="chat-nahled"></span>' +
        (bezHvezdy ? '' : '<span class="chat-pin" role="button"><svg class="ico"><use href="#i-star"/></svg></span>') +
      '</span>' +
    '</span>';
  item.querySelector('.chat-title').textContent = titulek;
  item.querySelector('.chat-cas').textContent = chatCas(cas);
  const stEl = item.querySelector('.chat-stitek');
  if (stEl) { stEl.textContent = stitek; stEl.title = stitek; }
  const n = item.querySelector('.chat-nahled');
  n.textContent = stav || nahled || '';
  n.classList.toggle('stav', !!stav);
  return item;
}
