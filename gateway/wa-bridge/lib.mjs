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

export function textOf(m) {
  const msg = m.message || {}
  return (
    msg.conversation ||
    msg.extendedTextMessage?.text ||
    msg.imageMessage?.caption ||
    msg.videoMessage?.caption ||
    msg.documentMessage?.caption ||
    msg.documentWithCaptionMessage?.message?.documentMessage?.caption ||
    ''
  ).trim()
}

function contextOf(m) {
  const msg = m.message || {}
  return (
    msg.extendedTextMessage?.contextInfo ||
    msg.imageMessage?.contextInfo ||
    msg.videoMessage?.contextInfo ||
    msg.documentMessage?.contextInfo ||
    {}
  )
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
  const q = ctx.quotedMessage
  if (!q) return null
  const text = String(
    q.conversation || q.extendedTextMessage?.text || q.imageMessage?.caption ||
    q.videoMessage?.caption || q.documentMessage?.caption || '').trim()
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
  if (!text) return null
  const od = senderPhone(isGroup ? { ...m.key, remoteJid: '' } : m.key)
  const ev = { typ: isGroup ? 'skupina' : 'dm', od, chat, text, jmeno: m.pushName || '' }
  if (isGroup) {
    ev.skupina = chat
    Object.assign(ev, addressedToBot(m, botIds))
    ev.zminen = zminkaJmena(text)
    ev.text = stripMention(cleanMentions(text, m, botIds, names))
    const q = quotedOf(m, names)
    if (q) ev.citovano = q
  }
  // Reply to one of the bot's own messages (the gateway may delete it on "smaž").
  const ctx = contextOf(m)
  if (ctx.stanzaId && ctx.participant && addressedToBot(m, botIds).odpoved_botovi) {
    ev.citovano_id = String(ctx.stanzaId)
    ev.citovano_botovo = true
  }
  return ev
}

// A reaction (👍, ❤️…) to a message in a group. `seen` = Map of message id -> {od, text} the bridge saw.
// Returns null for everything else, and for a removed reaction (empty emoji).
export function reactionEvent(m, seen = new Map(), names = new Map()) {
  const r = m.message?.reactionMessage
  const chat = m.key?.remoteJid
  if (!r || m.key.fromMe || !String(r.text || '').trim() || !chat?.endsWith('@g.us')) return null
  const orig = seen.get(String(r.key?.id || '')) || null
  const d = digitsOf(r.key?.participant)
  return {
    druh: 'reakce', typ: 'skupina', skupina: chat, chat,
    od: senderPhone({ ...m.key, remoteJid: '' }), jmeno: m.pushName || '',
    emoji: String(r.text).trim().slice(0, 16),
    na: orig ? { od: orig.od || names.get(d) || '', text: String(orig.text || '').slice(0, 300) } : null,
  }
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
