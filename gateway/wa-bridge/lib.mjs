// Pure helpers of the bridge (no sockets), kept apart so they can be tested.

// Digits of a JID user part: "420777123456:12@s.whatsapp.net" -> "420777123456".
export const digitsOf = (jid) => String(jid || '').split('@')[0].split(':')[0].replace(/\D/g, '')

// Only a real phone JID carries a phone number. A @lid identity is an opaque id
// whose digits must never be mistaken for a number.
export const phoneOf = (jid) => (String(jid || '').endsWith('@s.whatsapp.net') ? digitsOf(jid) : '')

// First phone number found among the identifiers a message carries for its sender.
export function senderPhone(key, extra = []) {
  const candidates = [
    key.participantPn, key.senderPn, key.participantAlt, key.remoteJidAlt,
    key.participant, key.remoteJid, ...extra,
  ]
  for (const c of candidates) {
    const p = phoneOf(c)
    if (p) return p
  }
  return ''
}

// Disappearing, view-once, captioned-document… messages hide the real content one level (or more) down.
const WRAPPERS = ['ephemeralMessage', 'viewOnceMessage', 'viewOnceMessageV2', 'viewOnceMessageV2Extension',
  'documentWithCaptionMessage', 'lottieStickerMessage', 'associatedChildMessage', 'groupMentionedMessage',
  'botInvokeMessage', 'editedMessage']
export function unwrap(message) {
  let msg = message
  for (let i = 0; i < 6 && msg; i++) {
    const w = WRAPPERS.find((k) => msg[k]?.message)
    if (!w) break
    msg = msg[w].message
  }
  return msg
}

export function textOf(m) {
  const msg = unwrap(m.message) || {}
  return (
    msg.conversation ||
    msg.extendedTextMessage?.text ||
    msg.imageMessage?.caption ||
    msg.videoMessage?.caption ||
    msg.documentMessage?.caption ||
    ''
  ).trim()
}

const mapa = (lat, lon) => (Number.isFinite(lat) && Number.isFinite(lon) ? `https://maps.google.com/?q=${lat},${lon}` : '')

// A vCard down to what a person sees: name, numbers, e-mails.
function kontakt(c) {
  const v = String(c?.vcard || '')
  const udaje = [...v.matchAll(/^(?:item\d+\.)?(?:TEL|EMAIL|ORG)[^:\n]*:(.+)$/gim)].map((x) => x[1].replace(/;+/g, ' ').trim())
  return [c?.displayName, ...udaje].filter(Boolean).join(', ')
}

// Messages with no file that still say something: a place, a contact, a poll, an event, an invite.
export function popisOf(m) {
  const msg = unwrap(m.message) || {}
  const p = msg.locationMessage || msg.liveLocationMessage
  if (p) {
    const kde = [p.name, p.address, p.caption, mapa(p.degreesLatitude, p.degreesLongitude)].filter(Boolean).join(', ')
    return `[${msg.liveLocationMessage ? 'Živá poloha' : 'Poloha'}: ${kde}]`
  }
  if (msg.contactMessage) return `[Kontakt: ${kontakt(msg.contactMessage)}]`
  if (msg.contactsArrayMessage) return `[Kontakty: ${(msg.contactsArrayMessage.contacts || []).map(kontakt).join('; ')}]`
  const a = msg.pollCreationMessage || msg.pollCreationMessageV2 || msg.pollCreationMessageV3
  if (a) return `[Anketa: ${a.name || ''} – možnosti: ${(a.options || []).map((o) => o.optionName).join(' / ')}]`
  const e = msg.eventMessage
  if (e) {
    const kdy = Number(e.startTime) ? new Date(Number(e.startTime) * 1000).toLocaleString('cs-CZ', { timeZone: 'Europe/Prague' }) : ''
    return `[Událost: ${[e.name, kdy, e.location?.name, e.description, e.isCanceled ? 'ZRUŠENO' : ''].filter(Boolean).join(', ')}]`
  }
  const g = msg.groupInviteMessage
  if (g) return `[Pozvánka do skupiny: ${[g.groupName, g.caption].filter(Boolean).join(', ')}]`
  return ''
}

// Voice note, audio, video, GIF, sticker, picture or document in a message (what it is, not its bytes).
// typ: hlas (voice note) | audio | video | gif | samolepka | obrazek | dokument
export function mediaOf(m) {
  const msg = unwrap(m.message) || {}
  const info = (typ, x, nazev = '') => ({ typ, mime: x.mimetype || '', nazev, velikost: Number(x.fileLength || 0), sekundy: Number(x.seconds || 0) })
  const a = msg.audioMessage
  if (a) return info(a.ptt ? 'hlas' : 'audio', a)
  const v = msg.videoMessage || msg.ptvMessage // ptv = the round video note
  if (v) return info(v.gifPlayback ? 'gif' : 'video', v)
  const s = msg.stickerMessage
  if (s) {
    const nahled = s.pngThumbnail?.length ? Buffer.from(s.pngThumbnail).toString('base64') : ''
    return { ...info('samolepka', s), ...(nahled ? { nahled } : {}) }
  }
  if (msg.imageMessage) return info('obrazek', msg.imageMessage)
  const d = msg.documentMessage
  if (d) return info('dokument', d, String(d.fileName || ''))
  return null
}

// The file of the message this one replies to ("what is on this?"), as a message of its own.
export function quotedMedia(m) {
  const ctx = contextOf(m)
  if (!ctx.quotedMessage) return null
  const msg = { key: { remoteJid: m.key.remoteJid, id: ctx.stanzaId, participant: ctx.participant }, message: ctx.quotedMessage }
  return mediaOf(msg) ? msg : null
}

function contextOf(m) {
  const msg = unwrap(m.message) || {}
  return Object.values(msg).find((x) => x?.contextInfo)?.contextInfo || {}
}

// Is the bot mentioned / replied to? `botIds` = every JID the bot answers to.
export function addressedToBot(m, botIds) {
  const ctx = contextOf(m)
  const mine = new Set(botIds.map(digitsOf).filter(Boolean))
  const oznacen = (ctx.mentionedJid || []).some((j) => mine.has(digitsOf(j)))
  const odpoved = !!ctx.participant && mine.has(digitsOf(ctx.participant))
  return { oznacen, odpoved_botovi: odpoved }
}

// Somebody just says the name in the text: "Aladine", "Aladinku", "aládin", "AI", "Claudíku", "bote"…
// (a real @tag is `oznacen`). Diacritics and case do not matter.
const bezHacku = (t) => String(t || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
const JMENO = /(^|[^\p{L}\p{N}])(al+ad[iy]n\p{L}*|a\.?i\.?|ajck\p{L}*|ajin\p{L}*|claud\p{L}*|chatbot\p{L}*|bote|botovi|botik\p{L}*|umel\p{L}* inteligenc\p{L}*)(?=$|[^\p{L}\p{N}])/u
export const zminkaJmena = (text) => JMENO.test(bezHacku(text))

// "@{420777123456} díky" -> "@<id> díky" + mentions:[id]. `members` = [{tel, id}] of the group,
// the id is what WhatsApp tags by (a @lid id in lid groups, the phone JID otherwise).
export function withMentions(text, tels = [], members = []) {
  let out = String(text || '')
  const mentions = []
  for (const tel of tels) {
    const id = members.find((m) => m.tel === tel)?.id || `${tel}@s.whatsapp.net`
    out = out.split(`@{${tel}}`).join('@' + digitsOf(id))
    mentions.push(id)
  }
  return { text: out, mentions }
}

// Members of a group from its metadata, without the bot: [{tel, id}] (tel '' when WhatsApp hides it).
export function membersOf(meta, botIds = []) {
  const mine = new Set(botIds.map(digitsOf).filter(Boolean))
  return (meta?.participants || [])
    .map((p) => ({ tel: phoneOf(p.jid) || phoneOf(p.id), id: String(p.id || p.jid || '') }))
    .filter((p) => p.id && !mine.has(digitsOf(p.id)) && !mine.has(p.tel))
}

// Text of the message this one replies to, with who wrote it ("" when it is not a reply).
export function quotedOf(m, names = new Map()) {
  const ctx = contextOf(m)
  if (!ctx.quotedMessage) return null
  const q = { message: ctx.quotedMessage }
  const text = textOf(q) || popisOf(q)
  const d = digitsOf(ctx.participant)
  if (!text && !ctx.stanzaId) return null
  return { od: names.get(d) || '', text: text.slice(0, 1500), id: String(ctx.stanzaId || '') }
}

// "@4091463… adam se ba neco ptal" -> mentions of the bot vanish, mentions of other people
// become "@Name" when the name is known (people are named by the messages they sent).
export function cleanMentions(text, m, botIds, names = new Map()) {
  const mine = new Set(botIds.map(digitsOf).filter(Boolean))
  const ctx = contextOf(m)
  let out = String(text || '')
  for (const j of ctx.mentionedJid || []) {
    const d = digitsOf(j)
    if (!d) continue
    const token = new RegExp(`@${d}\\b`, 'g')
    out = out.replace(token, mine.has(d) ? '' : '@' + (names.get(d) || 'někdo'))
  }
  return out.replace(/\s{2,}/g, ' ').trim()
}

// Removes the leading @mention token of the bot ("@420777123456 ahoj" -> "ahoj").
export const stripMention = (text) => text.replace(/^(@\d{6,}\s*)+/, '').trim()

// WhatsApp caps a message near 4096 chars; split on paragraph, then line, then word.
export function chunk(text, size = 3500) {
  const parts = []
  let rest = String(text || '')
  while (rest.length > size) {
    let cut = rest.lastIndexOf('\n\n', size)
    if (cut < size * 0.4) cut = rest.lastIndexOf('\n', size)
    if (cut < size * 0.4) cut = rest.lastIndexOf(' ', size)
    if (cut < size * 0.4) cut = size
    parts.push(rest.slice(0, cut))
    rest = rest.slice(cut).replace(/^\n+/, '')
  }
  if (rest.trim()) parts.push(rest)
  return parts
}

// Event for the gateway from one incoming message. Returns null for what is never relayed.
export function buildEvent(m, botIds, names = new Map()) {
  if (!m.message || m.key.fromMe) return null
  const chat = m.key.remoteJid
  if (!chat || chat === 'status@broadcast' || chat.endsWith('@newsletter') || chat.endsWith('@broadcast')) return null
  const isGroup = chat.endsWith('@g.us')
  let text = textOf(m)
  const priloha = mediaOf(m)
  const popis = text || priloha ? '' : popisOf(m)
  if (!text && !priloha && !popis) return null
  const od = senderPhone(isGroup ? { ...m.key, remoteJid: '' } : m.key)
  const ev = { typ: isGroup ? 'skupina' : 'dm', od, chat, text, jmeno: m.pushName || '' }
  if (m.key.id) ev.id = String(m.key.id) // lets the gateway quote it or react to it later
  if (priloha) ev.priloha = priloha
  if (isGroup) {
    ev.skupina = chat
    Object.assign(ev, addressedToBot(m, botIds))
    ev.zminen = zminkaJmena(text)
    ev.text = stripMention(cleanMentions(text, m, botIds, names))
  }
  // A place, contact, poll… goes on as text; the name check above looked only at what the person typed.
  if (popis) Object.assign(ev, { text: popis, popis: true })
  // Swipe-reply: which message this one answers (groups and private chats alike).
  const q = quotedOf(m, names)
  if (q) ev.citovano = q
  // Reply to one of the bot's own messages (the gateway may delete it on "smaž").
  const ctx = contextOf(m)
  if (ctx.stanzaId && ctx.participant && addressedToBot(m, botIds).odpoved_botovi) {
    ev.citovano_id = String(ctx.stanzaId)
    ev.citovano_botovo = true
    if (ev.citovano) ev.citovano.botovo = true
  }
  return ev
}

// A reaction (👍, ❤️…) to a message, in a group or a private chat. `seen` = Map of message id ->
// {od, text, mine} the bridge saw (see rememberMessage). An empty emoji = the reaction was taken back
// (`zruseno`, with the emoji it had in `puvodni` when `reacted` remembers it).
// `na_botovo` = it reacts to one of the bot's own messages. Returns null for everything else.
export function reactionEvent(m, seen = new Map(), names = new Map(), botIds = [], reacted = new Map()) {
  const r = m.message?.reactionMessage
  const chat = m.key?.remoteJid
  if (!r || !m.key || m.key.fromMe || !chat) return null
  if (chat === 'status@broadcast' || chat.endsWith('@newsletter') || chat.endsWith('@broadcast')) return null
  const isGroup = chat.endsWith('@g.us')
  const naId = String(r.key?.id || '')
  const orig = seen.get(naId) || null
  const d = digitsOf(r.key?.participant)
  const mine = new Set(botIds.map(digitsOf).filter(Boolean))
  const od = senderPhone(isGroup ? { ...m.key, remoteJid: '' } : m.key)
  const emoji = String(r.text || '').trim().slice(0, 16)
  const klic = `${chat}|${naId}|${od || digitsOf(m.key.participant || chat)}`
  const ev = {
    druh: 'reakce', typ: isGroup ? 'skupina' : 'dm', chat,
    od, jmeno: m.pushName || '', emoji,
    na_id: naId,
    na_botovo: !!(r.key?.fromMe || orig?.mine || (d && mine.has(d))),
    na: orig ? { od: orig.od || names.get(d) || '', text: String(orig.text || '').slice(0, 300) } : null,
  }
  if (isGroup) ev.skupina = chat
  if (emoji) {
    reacted.set(klic, emoji)
    if (reacted.size > SEEN_MAX) reacted.delete(reacted.keys().next().value)
  } else {
    ev.zruseno = true
    ev.puvodni = reacted.get(klic) || ''
    reacted.delete(klic)
  }
  return ev
}

// ── short memory of messages, so the bot can quote them or react to them by id ─────────
export const SEEN_MAX = 2000

// Remembers a message (incoming or the bot's own sent one) under its id: who wrote it, its text,
// and the raw message for quoting. Reactions, polls updates and protocol messages are skipped.
export function rememberMessage(seen, m, max = SEEN_MAX) {
  const id = m?.key?.id
  const msg = m?.message
  const chat = m.key.remoteJid
  if (!id || !msg || !chat || chat === 'status@broadcast' || chat.endsWith('@newsletter') || chat.endsWith('@broadcast')) return
  if (msg.reactionMessage || msg.protocolMessage || msg.pollUpdateMessage) return
  const text = textOf(m) || (mediaOf(m) ? `[${mediaOf(m).typ}]` : popisOf(m))
  if (!text) return
  seen.delete(id) // re-insert = newest
  seen.set(id, { od: m.key.fromMe ? 'Asistent' : (m.pushName || ''), text, mine: !!m.key.fromMe,
    chat: m.key.remoteJid, msg: { key: m.key, message: msg, messageTimestamp: m.messageTimestamp } })
  while (seen.size > max) seen.delete(seen.keys().next().value)
}

// Emoji the bot may react with: one short emoji, no letters, digits or plain ASCII.
export function validEmoji(text) {
  const t = String(text || '').trim()
  if (!t || t.length > 16 || /[\p{L}\p{N}\x00-\x7f]/u.test(t)) return false
  return /\p{Extended_Pictographic}|\p{Regional_Indicator}/u.test(t)
}

// Key of the message to react to: the incoming one when `id` is empty or matches it, else one from `seen`.
export function reactionKey(id, chat, seen = new Map(), incoming = null) {
  if (incoming?.key && (!id || incoming.key.id === id) && incoming.key.remoteJid === chat) return incoming.key
  const e = id ? seen.get(id) : null
  return e && e.chat === chat ? e.msg.key : null
}

// Message to quote for a reply: `citovat_id` from the short memory, else the incoming one when `citovat`.
export function quoteFor(r, seen = new Map(), incoming = null) {
  if (r.citovat_id) {
    const e = seen.get(String(r.citovat_id))
    if (e && e.chat === r.komu) return e.msg
    if (incoming?.key?.id === r.citovat_id) return incoming
  }
  return r.citovat && incoming && !incoming.message?.reactionMessage ? incoming : null
}

// Remember who is who: the digits of every id a message carries -> its push name.
export function rememberNames(m, names) {
  const name = String(m.pushName || '').trim()
  if (!name) return
  for (const j of [m.key?.participant, m.key?.participantPn, m.key?.participantAlt, m.key?.senderPn]) {
    const d = digitsOf(j)
    if (d) names.set(d, name)
  }
}
