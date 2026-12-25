import test from 'node:test'
import assert from 'node:assert/strict'
import {
  mediaOf,
  reactionEvent, rememberMessage, validEmoji, reactionKey, quoteFor,
  membersOf, withMentions, zminkaJmena, buildEvent, chunk, phoneOf, senderPhone, stripMention, quotedMedia } from './lib.mjs'

const BOT = ['420111222333@s.whatsapp.net', '99887766@lid']

test('phoneOf ignores LID identities', () => {
  assert.equal(phoneOf('420777123456:12@s.whatsapp.net'), '420777123456')
  assert.equal(phoneOf('99887766@lid'), '')
})

test('senderPhone prefers the real phone JID over a LID', () => {
  const key = { participant: '5551@lid', participantPn: '420777123456@s.whatsapp.net' }
  assert.equal(senderPhone(key), '420777123456')
  assert.equal(senderPhone({ participant: '5551@lid' }), '')
})

test('direct message becomes a dm event', () => {
  const m = { key: { remoteJid: '420777123456@s.whatsapp.net' }, message: { conversation: ' ahoj ' }, pushName: 'Eva' }
  assert.deepEqual(buildEvent(m, BOT), { typ: 'dm', od: '420777123456', chat: m.key.remoteJid, text: 'ahoj', jmeno: 'Eva' })
})

test('own messages and status are dropped', () => {
  assert.equal(buildEvent({ key: { remoteJid: 'a@s.whatsapp.net', fromMe: true }, message: { conversation: 'x' } }, BOT), null)
  assert.equal(buildEvent({ key: { remoteJid: 'status@broadcast' }, message: { conversation: 'x' } }, BOT), null)
})

test('group mention and reply to the bot are detected, mention token stripped', () => {
  const key = { remoteJid: '1203@g.us', participant: '420777123456@s.whatsapp.net' }
  const mention = { key, message: { extendedTextMessage: { text: '@420111222333 kolik je 2+2', contextInfo: { mentionedJid: [BOT[0]] } } } }
  const ev = buildEvent(mention, BOT)
  assert.equal(ev.typ, 'skupina')
  assert.equal(ev.skupina, '1203@g.us')
  assert.equal(ev.oznacen, true)
  assert.equal(ev.odpoved_botovi, false)
  assert.equal(ev.text, 'kolik je 2+2')
  assert.equal(ev.od, '420777123456')

  const reply = { key, message: { extendedTextMessage: { text: 'díky', contextInfo: { participant: BOT[1] } } } }
  const ev2 = buildEvent(reply, BOT)
  assert.equal(ev2.oznacen, false)
  assert.equal(ev2.odpoved_botovi, true)
})

test('chunk splits long text on paragraphs and keeps everything', () => {
  const text = Array.from({ length: 40 }, (_, i) => `Odstavec ${i} ${'x'.repeat(200)}`).join('\n\n')
  const parts = chunk(text, 1000)
  assert.ok(parts.every((p) => p.length <= 1000))
  assert.equal(parts.join('\n\n').replace(/\s+/g, ''), text.replace(/\s+/g, ''))
  assert.deepEqual(chunk('krátké'), ['krátké'])
})

test('stripMention removes only leading mentions', () => {
  assert.equal(stripMention('@420111222333   ahoj @420999'), 'ahoj @420999')
})

test('group message carries the quoted text and names mentioned people', () => {
  const names = new Map([['420555666777', 'Adam Uher']])
  const m = {
    key: { remoteJid: '1@g.us', participant: '420777123456@s.whatsapp.net' }, pushName: 'Tomáš',
    message: { extendedTextMessage: {
      text: 'Toto myslim @99887766 a @420555666777',
      contextInfo: { mentionedJid: [BOT[1], '420555666777@s.whatsapp.net'], participant: '420555666777@s.whatsapp.net',
        quotedMessage: { conversation: 'Aladine mame tu nejaky nehovoty tasky ?' } } } },
  }
  const ev = buildEvent(m, BOT, names)
  assert.equal(ev.text, 'Toto myslim a @Adam Uher')
  assert.deepEqual(ev.citovano, { od: 'Adam Uher', text: 'Aladine mame tu nejaky nehovoty tasky ?', id: '' })
})

test('reply to a bot message carries its id so the bot can delete it', () => {
  const m = { key: { remoteJid: '1@g.us', participant: '420777123456@s.whatsapp.net' }, pushName: 'Jiří',
    message: { extendedTextMessage: { text: 'smaž to',
      contextInfo: { stanzaId: 'ABC123', participant: BOT[0], quotedMessage: { pollCreationMessage: { name: 'Kdy sraz?' } } } } } }
  const ev = buildEvent(m, BOT)
  assert.equal(ev.citovano_id, 'ABC123')
  assert.equal(ev.citovano_botovo, true)
  assert.equal(ev.odpoved_botovi, true)
})

test('the name in the text wakes the bot up, other words do not', () => {
  for (const txt of ['Aladine, kdy je porada?', 'hele aladin', 'zeptej se Aladinka', 'ALADÍNE', 'ať to řekne AI',
    'a.i. by to věděla', 'Claudíku pomoz', 'co na to umělá inteligence?', 'bote, ty víš?']) {
    assert.equal(zminkaJmena(txt), true, txt)
  }
  for (const txt of ['ahoj všichni', 'paladin', 'mám nové boty', 'bot', 'aid', 'mail', 'kai']) {
    assert.equal(zminkaJmena(txt), false, txt)
  }
  const key = { remoteJid: '1203@g.us', participant: '420777123456@s.whatsapp.net' }
  const ev = buildEvent({ key, message: { conversation: 'Aladine, kdy je porada?' } }, BOT)
  assert.equal(ev.zminen, true)
  assert.equal(ev.oznacen, false)
})

test('mentions of people by phone become WhatsApp tags, lid ids in lid groups', () => {
  const members = membersOf({ participants: [
    { id: '111@lid', jid: '420777000002@s.whatsapp.net' },
    { id: '420777000003@s.whatsapp.net', jid: '420777000003@s.whatsapp.net' },
    { id: BOT[0], jid: BOT[0] },
    { id: '999@lid', jid: '' },
  ] }, BOT)
  assert.deepEqual(members.map((m) => m.tel), ['420777000002', '420777000003', ''])
  const r = withMentions('@{420777000002} můžu to poslat?', ['420777000002'], members)
  assert.equal(r.text, '@111 můžu to poslat?')
  assert.deepEqual(r.mentions, ['111@lid'])
  const r2 = withMentions('@{420777000009} ahoj', ['420777000009'], [])
  assert.deepEqual(r2, { text: '@420777000009 ahoj', mentions: ['420777000009@s.whatsapp.net'] })
})

test('a reaction in a group becomes an event that knows what it reacted to', () => {
  const key = { remoteJid: '1203@g.us', participant: '420777123456@s.whatsapp.net', id: 'R1' }
  const seen = new Map([['M1', { od: 'Petr', text: 'sraz v pátek' }]])
  const r = { key, pushName: 'Eva', message: { reactionMessage: { key: { id: 'M1' }, text: '👍' } } }
  const ev = reactionEvent(r, seen)
  assert.equal(ev.druh, 'reakce')
  assert.equal(ev.emoji, '👍')
  assert.equal(ev.skupina, '1203@g.us')
  assert.deepEqual(ev.na, { od: 'Petr', text: 'sraz v pátek' })
  assert.equal(ev.od, '420777123456')
  assert.equal(ev.na_id, 'M1')
  assert.equal(ev.na_botovo, false)                              // a stranger's message
  assert.equal(reactionEvent({ ...r, key: { ...key, fromMe: true } }, seen), null)
  assert.equal(reactionEvent({ ...r, key: { ...key, remoteJid: 'status@broadcast' } }, seen), null)
  assert.equal(reactionEvent({ key, message: { conversation: 'x' } }, seen), null)
  assert.equal(reactionEvent(r, new Map()).na, null)
})

test('a taken-back reaction is relayed with the emoji it had', () => {
  const key = { remoteJid: '1203@g.us', participant: '420777123456@s.whatsapp.net', id: 'R1' }
  const reacted = new Map()
  const dej = (text) => reactionEvent({ key, message: { reactionMessage: { key: { id: 'M1' }, text } } }, new Map(), new Map(), BOT, reacted)
  assert.equal(dej('❤️').zruseno, undefined)
  const zpet = dej('')
  assert.equal(zpet.zruseno, true)
  assert.equal(zpet.emoji, '')
  assert.equal(zpet.puvodni, '❤️')
  assert.equal(dej('').puvodni, '')                               // nothing remembered any more
})

test('reaction in a private chat on the bot\'s own message', () => {
  const seen = new Map()
  rememberMessage(seen, { key: { remoteJid: '420777123456@s.whatsapp.net', id: 'B1', fromMe: true }, message: { conversation: 'Porada je v 10.' } })
  const m = { key: { remoteJid: '420777123456@s.whatsapp.net', id: 'R2' }, pushName: 'Jan',
    message: { reactionMessage: { key: { id: 'B1', fromMe: true }, text: '👍' } } }
  const ev = reactionEvent(m, seen, new Map(), BOT)
  assert.equal(ev.typ, 'dm')
  assert.equal(ev.skupina, undefined)
  assert.equal(ev.od, '420777123456')
  assert.equal(ev.na_botovo, true)
  assert.deepEqual(ev.na, { od: 'Asistent', text: 'Porada je v 10.' })
  // the bot is recognised by its id in the reacted key even without the cache (lid group)
  const g = { key: { remoteJid: '1203@g.us', participant: '420777000002@s.whatsapp.net', id: 'R3' },
    message: { reactionMessage: { key: { id: 'X', participant: '99887766@lid' }, text: '😂' } } }
  assert.equal(reactionEvent(g, new Map(), new Map(), BOT).na_botovo, true)
})

test('buildEvent carries the message id and swipe-replies, also in private chats', () => {
  const dmKey = { remoteJid: '420777123456@s.whatsapp.net', id: 'Q1', fromMe: false }
  const ev = buildEvent({ key: dmKey, message: { extendedTextMessage: { text: 'jo, to platí',
    contextInfo: { stanzaId: 'B1', participant: BOT[0], quotedMessage: { conversation: 'Porada v 10?' } } } } }, BOT)
  assert.equal(ev.id, 'Q1')
  assert.deepEqual(ev.citovano, { od: '', text: 'Porada v 10?', id: 'B1', botovo: true })
  assert.equal(ev.citovano_botovo, true)
  // a quote of somebody else in a group is not addressed to the bot
  const g = buildEvent({ key: { remoteJid: '1203@g.us', participant: '420777000002@s.whatsapp.net', id: 'Q2' },
    message: { extendedTextMessage: { text: 'souhlas', contextInfo: { stanzaId: 'P1', participant: '420777000003@s.whatsapp.net',
      quotedMessage: { conversation: 'jdeme v pátek' } } } } }, BOT, new Map([['420777000003', 'Petr']]))
  assert.equal(g.odpoved_botovi, false)
  assert.deepEqual(g.citovano, { od: 'Petr', text: 'jdeme v pátek', id: 'P1' })
  assert.equal(g.citovano_botovo, undefined)
})

test('rememberMessage keeps the newest messages and skips reactions', () => {
  const seen = new Map()
  for (let i = 0; i < 5; i++) rememberMessage(seen, { key: { remoteJid: 'c@g.us', id: `M${i}` }, pushName: 'Eva', message: { conversation: `t${i}` } }, 3)
  assert.deepEqual([...seen.keys()], ['M2', 'M3', 'M4'])
  rememberMessage(seen, { key: { remoteJid: 'c@g.us', id: 'R' }, message: { reactionMessage: { text: '👍' } } }, 3)
  assert.equal(seen.has('R'), false)
  rememberMessage(seen, { key: { remoteJid: 'c@g.us', id: 'V' }, message: { audioMessage: { ptt: true } } }, 3)
  assert.equal(seen.get('V').text, '[hlas]')
  assert.equal(seen.get('V').msg.key.id, 'V')
})

test('validEmoji: one emoji only, never text', () => {
  for (const e of ['👍', '❤️', '😂', '🙏🏻', '👨‍👩‍👧', '🇨🇿', '✅']) assert.equal(validEmoji(e), true, e)
  for (const e of ['', 'ok', ':)', '👍 díky', '1', '<script>', 'x'.repeat(20), '—']) assert.equal(validEmoji(e), false, e)
})

test('reactionKey and quoteFor find the message by id, in the same chat only', () => {
  const seen = new Map()
  rememberMessage(seen, { key: { remoteJid: 'c@g.us', id: 'M1', participant: '420777000002@s.whatsapp.net' }, message: { conversation: 'sraz?' } })
  const incoming = { key: { remoteJid: 'c@g.us', id: 'IN', participant: '420777000003@s.whatsapp.net' }, message: { conversation: 'díky' } }
  assert.equal(reactionKey('', 'c@g.us', seen, incoming), incoming.key)
  assert.equal(reactionKey('IN', 'c@g.us', seen, incoming), incoming.key)
  assert.equal(reactionKey('M1', 'c@g.us', seen, incoming).id, 'M1')
  assert.equal(reactionKey('M1', 'jina@g.us', seen, null), null)      // never across chats
  assert.equal(reactionKey('NIC', 'c@g.us', seen, null), null)
  assert.equal(quoteFor({ komu: 'c@g.us', citovat_id: 'M1' }, seen, incoming).key.id, 'M1')
  assert.equal(quoteFor({ komu: 'c@g.us', citovat: true }, seen, incoming), incoming)
  assert.equal(quoteFor({ komu: 'c@g.us', citovat: true, citovat_id: 'NIC' }, seen, incoming), incoming) // unknown id: the incoming one
  assert.equal(quoteFor({ komu: 'c@g.us', citovat: false }, seen, incoming), null)
  assert.equal(quoteFor({ komu: 'jina@g.us', citovat_id: 'M1' }, seen, null), null)
  const reakce = { key: incoming.key, message: { reactionMessage: { text: '👎' } } }
  assert.equal(quoteFor({ komu: 'c@g.us', citovat: true }, seen, reakce), null)  // a reaction is never quoted
})

test('mediaOf: voice note, video, picture, document', () => {
  assert.deepEqual(mediaOf({ message: { audioMessage: { ptt: true, mimetype: 'audio/ogg; codecs=opus', seconds: 12, fileLength: '5000' } } }),
    { typ: 'hlas', mime: 'audio/ogg; codecs=opus', nazev: '', velikost: 5000, sekundy: 12 })
  assert.equal(mediaOf({ message: { audioMessage: { ptt: false } } }).typ, 'audio')
  assert.equal(mediaOf({ message: { videoMessage: { mimetype: 'video/mp4', seconds: 3 } } }).typ, 'video')
  assert.equal(mediaOf({ message: { imageMessage: { mimetype: 'image/jpeg' } } }).typ, 'obrazek')
  const d = mediaOf({ message: { documentMessage: { fileName: 'nabidka.pdf', mimetype: 'application/pdf' } } })
  assert.equal(d.typ, 'dokument'); assert.equal(d.nazev, 'nabidka.pdf')
  assert.equal(mediaOf({ message: { conversation: 'ahoj' } }), null)
})

test('buildEvent: attachment without text is relayed, with a caption keeps it, a bare reaction is not', () => {
  const key = { remoteJid: '420777@s.whatsapp.net', id: 'A1', fromMe: false }
  const ev = buildEvent({ key, pushName: 'Eva', message: { audioMessage: { ptt: true, seconds: 5 } } }, ['999@s.whatsapp.net'])
  assert.equal(ev.typ, 'dm'); assert.equal(ev.text, ''); assert.equal(ev.priloha.typ, 'hlas')
  const cap = buildEvent({ key, message: { imageMessage: { caption: 'co je to?', mimetype: 'image/png' } } }, [])
  assert.equal(cap.text, 'co je to?'); assert.equal(cap.priloha.typ, 'obrazek')
})

test('stickers, GIFs, round videos and wrapped messages are read', () => {
  const key = { remoteJid: '420777@s.whatsapp.net', id: 'A2', fromMe: false }
  const typ = (message) => buildEvent({ key, message }, [])?.priloha?.typ
  assert.equal(typ({ stickerMessage: { mimetype: 'image/webp' } }), 'samolepka')
  assert.equal(typ({ lottieStickerMessage: { message: { stickerMessage: { mimetype: 'application/was' } } } }), 'samolepka')
  assert.equal(typ({ videoMessage: { gifPlayback: true } }), 'gif')
  assert.equal(typ({ ptvMessage: {} }), 'video')
  assert.equal(typ({ ephemeralMessage: { message: { imageMessage: {} } } }), 'obrazek')
  assert.equal(typ({ viewOnceMessageV2: { message: { videoMessage: {} } } }), 'video')
  assert.equal(buildEvent({ key, message: { ephemeralMessage: { message: { conversation: 'ahoj' } } } }, []).text, 'ahoj')
})

test('places, contacts, polls and events arrive as text', () => {
  const key = { remoteJid: '420777@s.whatsapp.net', id: 'A3', fromMe: false }
  const text = (message) => buildEvent({ key, message }, []).text
  assert.match(text({ locationMessage: { degreesLatitude: 49.36, degreesLongitude: 16.64, name: 'Blansko' } }), /Poloha: Blansko.*q=49\.36,16\.64/)
  assert.match(text({ contactMessage: { displayName: 'Eva', vcard: 'BEGIN:VCARD\nTEL;type=CELL:+420 111\nEND:VCARD' } }), /Kontakt: Eva, \+420 111/)
  assert.match(text({ pollCreationMessageV3: { name: 'Kdy?', options: [{ optionName: 'dnes' }, { optionName: 'zítra' }] } }), /Anketa: Kdy\?.*dnes \/ zítra/)
  assert.match(text({ eventMessage: { name: 'Porada' } }), /Událost: Porada/)
})

test('a reply to a picture carries the quoted file', () => {
  const m = { key: { remoteJid: '420777@s.whatsapp.net' }, message: { extendedTextMessage: { text: 'co to je?', contextInfo: { stanzaId: 'Q', quotedMessage: { imageMessage: {} } } } } }
  assert.equal(mediaOf(quotedMedia(m)).typ, 'obrazek')
  assert.equal(quotedMedia({ key: m.key, message: { conversation: 'x' } }), null)
})
