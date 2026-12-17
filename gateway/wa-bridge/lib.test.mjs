import test from 'node:test'
import assert from 'node:assert/strict'
import {
  reactionEvent,
  membersOf, withMentions, zminkaJmena, buildEvent, chunk, phoneOf, senderPhone, stripMention } from './lib.mjs'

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

test('own messages, status and empty text are dropped', () => {
  assert.equal(buildEvent({ key: { remoteJid: 'a@s.whatsapp.net', fromMe: true }, message: { conversation: 'x' } }, BOT), null)
  assert.equal(buildEvent({ key: { remoteJid: 'status@broadcast' }, message: { conversation: 'x' } }, BOT), null)
  assert.equal(buildEvent({ key: { remoteJid: 'a@s.whatsapp.net' }, message: { imageMessage: {} } }, BOT), null)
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
  assert.equal(reactionEvent({ ...r, message: { reactionMessage: { key: { id: 'M1' }, text: '' } } }, seen), null)
  assert.equal(reactionEvent({ ...r, key: { ...key, remoteJid: 'a@s.whatsapp.net' } }, seen), null)
  assert.equal(reactionEvent({ ...r, key: { ...key, fromMe: true } }, seen), null)
  assert.equal(reactionEvent(r, new Map()).na, null)
})
