// The pager's probe (run after `npm run build`, from g2/: `node probe/pager.mjs`): drives the lens core
// (`dist/lens.mjs`) with a fake WebSocket and a recording bridge through the pager's behaviour, gesture by gesture
// (PROTOCOL.md, "The lens (G2)"). Prints one line per step; exits non-zero on the first failed assertion.
import assert from 'node:assert/strict'
import { measureTextWrap } from '@evenrealities/pretext'
import { MAX_REMEMBERED, startLens } from '../dist/lens.mjs'

const fits = (t) => measureTextWrap(t, 560).lineCount <= 1
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const iso = (ms) => new Date(ms).toISOString()

class FakeSocket {
  static OPEN = 1
  static instances = []
  readyState = 1
  sent = []
  constructor(url) {
    this.url = url
    FakeSocket.instances.push(this)
    queueMicrotask(() => this.onopen?.())
  }
  send(data) {
    this.sent.push(JSON.parse(data))
  }
  close() {
    this.readyState = 3
  }
}
globalThis.WebSocket = FakeSocket

const draws = []
let input = null
const bridge = {
  show: (v) => draws.push({ ...v }),
  onInput: (fn) => {
    input = fn
    return () => {
      input = null
    }
  },
}

const ACCEPTED_MS = 300
const lens = startLens(bridge, { server: 'ws://probe', acceptedMs: ACCEPTED_MS, retryMs: 30 })
const sock = () => FakeSocket.instances.at(-1)
const history = [] // what the server would replay to a new watcher of s1
const deliver = (m, { keep = true } = {}) => {
  if (keep && m.type !== 'status') history.push(m)
  sock().onmessage({ data: JSON.stringify(m) })
}
const status = (sid, extra = {}) => deliver({ type: 'status', session_id: sid, ai_out: false, ...extra })
const last = () => draws.at(-1)
const reacts = () => FakeSocket.instances.flatMap((s) => s.sent).filter((m) => m.type === 'react')
let ids = 0
const card = (text, extra = {}) => ({ type: 'card', id: `c${++ids}`, kind: 'comment', text, emitted_at: iso(Date.now()), ...extra })
const person = (name) => ({
  type: 'card', id: `c${++ids}`, kind: 'person', emitted_at: iso(Date.now()),
  person: { name, one_line: 'Builds wearable interfaces.', openers: ['What do you take off first?'] },
})
const step = (name) => console.log(`ok  ${name}`)
const expectView = (want, what) => {
  const v = last()
  for (const [k, x] of Object.entries(want)) assert.equal(v[k], x, `${what}: ${k} is ${JSON.stringify(v[k])}`)
}
const still = async (fn, what) => {
  const n = draws.length
  await fn()
  await sleep(5)
  assert.equal(draws.length, n, `${what}: drew ${JSON.stringify(draws.slice(n))}`)
}

await sleep(5)

// 1. Never blank: before any session, the idle view.
expectView({ kind: 'idle', body: '', footer: 'FAMILIAR · NO SESSION' }, 'start')
assert.deepEqual(sock().sent[0], { type: 'watch', session_id: 'latest' })
step('start: idle, FAMILIAR · NO SESSION; watch latest')

// 2. A live session with no cards yet.
deliver({ type: 'event', id: 'e1', kind: 'started', at: iso(Date.now()) })
status('s1')
expectView({ kind: 'idle', footer: 'FAMILIAR · LISTENING' }, 'session live')
step('a session is live, no cards: idle, FAMILIAR · LISTENING')

// 3. Cards arrive: the newest shows and stays. One emitted two minutes ago shows all the same (no dwell).
const c1 = card('The first card of the day.', { emitted_at: iso(Date.now() - 120_000) })
deliver(c1)
expectView({ kind: 'card', id: c1.id, footer: 'COMMENT · 1/1' }, 'old card')
const c2 = person('Mara Quillfeather')
deliver(c2)
expectView({ kind: 'person', id: c2.id, footer: 'PERSON · 2/2' }, 'person card')
assert.ok(last().body.startsWith('Mara Quillfeather\n'))
const c3 = card('A fact worth a glance.', { kind: 'fact' })
deliver(c3)
expectView({ kind: 'card', id: c3.id, footer: 'FACT · 3/3' }, 'third card')
step('cards show newest first and stay (a card emitted 2 min ago still shows): FACT · 3/3')

// 4. Paging: swipe down to older, up to newer; the ends hold.
input('swipe_down')
expectView({ id: c2.id, footer: 'PERSON · 2/3' }, 'swipe down')
input('swipe_down')
expectView({ id: c1.id, footer: 'COMMENT · 1/3' }, 'swipe down again')
await still(() => input('swipe_down'), 'swipe down at the oldest')
input('swipe_up')
expectView({ id: c2.id, footer: 'PERSON · 2/3' }, 'swipe up')
input('swipe_up')
await still(() => input('swipe_up'), 'swipe up at the newest')
expectView({ id: c3.id, footer: 'FACT · 3/3' }, 'at the newest')
input('swipe') // a swipe with no direction acts as swipe_down
expectView({ id: c2.id }, 'bare swipe')
assert.equal(reacts().length, 0, 'paging sends nothing')
step('swipe_down to older (2/3, 1/3, holds at 1/3), swipe_up to newer (holds at 3/3); a bare swipe goes older; no react')

// 5. A new card while paged back: the lens jumps to it.
const c4 = card('A question for the room?', { kind: 'question' })
deliver(c4)
expectView({ id: c4.id, footer: 'QUESTION · 4/4' }, 'new card while paged back')
step('a new card while paged back jumps to it: QUESTION · 4/4')

// 6. Click keeps a card: react keep via g2, the card stays and is marked KEPT; a second click sends nothing.
input('click')
assert.deepEqual(reacts().at(-1), { type: 'react', id: c4.id, verdict: 'keep', via: 'g2' })
expectView({ id: c4.id, footer: 'QUESTION · 4/4 · KEPT' }, 'kept')
await still(() => input('click'), 'a second click')
assert.equal(reacts().length, 1, 'a second click sent a react')
deliver({ type: 'event', id: 'e2', kind: 'react', target_id: c4.id, verdict: 'keep', via: 'g2', at: iso(Date.now()) })
step('click: react keep via g2, the card stays, footer QUESTION · 4/4 · KEPT; a second click sends nothing')

// 7. A keep from another client (the phone) marks its card kept too.
deliver({ type: 'event', id: 'e3', kind: 'react', target_id: c1.id, verdict: 'keep', via: 'phone', at: iso(Date.now()) })
input('swipe_down'); input('swipe_down'); input('swipe_down')
expectView({ id: c1.id, footer: 'COMMENT · 1/4 · KEPT' }, 'kept by the phone')
input('swipe_up'); input('swipe_up'); input('swipe_up')
step("the phone's keep marks its card: COMMENT · 1/4 · KEPT")

// 8. A double click sends nothing and changes nothing.
await still(() => input('double_click'), 'a double click')
assert.equal(reacts().length, 1)
step('double click: nothing sent, nothing drawn')

// 9. `replaces`: the writer's card takes the quick card's place, number and kept mark.
const c5 = card('The writer says it better.', { replaces: c4.id })
deliver(c5)
expectView({ id: c5.id, footer: 'COMMENT · 4/4 · KEPT' }, 'replacement')
assert.ok(last().body.startsWith('The writer'))
step('a card that replaces another takes its place: COMMENT · 4/4 · KEPT, new text')

// 10. A proposal overlays the feed; a card that arrives under it joins the feed; any swipe dismisses it.
input('swipe_down') // paged back to 3/4
const p1 = { type: 'proposal', id: 'p1', text: 'Ask her about the archive.', emitted_at: iso(Date.now()), expires_at: iso(Date.now() + 30_000) }
deliver(p1)
expectView({ kind: 'proposal', id: 'p1', footer: 'CLICK: SPEAK · SWIPE: DISMISS' }, 'proposal')
const c6 = card('Arrived under the proposal.')
await still(() => deliver(c6), 'a card under a proposal')
input('swipe_up')
assert.deepEqual(reacts().at(-1), { type: 'react', id: 'p1', verdict: 'dismiss', via: 'g2' })
expectView({ id: c6.id, footer: 'COMMENT · 5/5' }, 'after the dismissed proposal')
step('a proposal overlays the feed; a card under it waits in the feed; swipe_up dismisses it; then COMMENT · 5/5')

// 11. Click on a proposal speaks it; accepted for acceptedMs; then back to the feed where it was.
input('swipe_down'); input('swipe_down') // 3/5
expectView({ id: c3.id, footer: 'FACT · 3/5' }, 'paged to 3/5')
const p2 = { type: 'proposal', id: 'p2', text: 'Say hello to Tobias.', emitted_at: iso(Date.now()), expires_at: iso(Date.now() + 30_000) }
deliver(p2)
input('click')
assert.deepEqual(reacts().at(-1), { type: 'react', id: 'p2', verdict: 'keep', via: 'g2' })
expectView({ kind: 'proposal', id: 'p2' }, 'clicked proposal waits for its speak')
deliver({ type: 'speak', id: 'p2', text: p2.text, emitted_at: iso(Date.now()) })
expectView({ kind: 'accepted', id: 'p2', footer: 'ACCEPTED' }, 'accepted')
const tAcc = Date.now()
await sleep(ACCEPTED_MS + 60)
expectView({ id: c3.id, footer: 'FACT · 3/5' }, 'after the accepted view')
assert.ok(Date.now() - tAcc >= ACCEPTED_MS)
step(`click on a proposal: keep via g2, accepted at its speak, back to the feed at FACT · 3/5 after ${ACCEPTED_MS} ms`)

// 12. An expired proposal leaves on its own.
deliver({ type: 'proposal', id: 'p3', text: 'Short lived.', emitted_at: iso(Date.now()), expires_at: iso(Date.now() + 150) })
expectView({ kind: 'proposal', id: 'p3' }, 'short proposal')
await sleep(220)
expectView({ id: c3.id, footer: 'FACT · 3/5' }, 'after expiry')
step('an expired proposal leaves the feed where it was')

// 13. Link drop: a replay of what the lens already has draws nothing; one with a missed card draws only that card.
const replayAll = (extra = []) => {
  sock().onclose?.()
  return sleep(60).then(() => {
    for (const m of [...history, ...extra]) sock().onmessage({ data: JSON.stringify(m) })
    status('s1')
  })
}
const before = FakeSocket.instances.length
await still(() => replayAll(), 'a reconnect with nothing new')
assert.equal(FakeSocket.instances.length, before + 1, 'the lens reconnected')
assert.deepEqual(sock().sent[0], { type: 'watch', session_id: 'latest' })
const missed = card('Missed while the link was down.')
const n = draws.length
await replayAll([missed])
history.push(missed)
assert.deepEqual(draws.slice(n).map((d) => [d.id, d.footer]), [[missed.id, 'COMMENT · 6/6']])
step('a dropped link: a replay draws nothing; with a missed card it draws only COMMENT · 6/6')

// 14. Off the record: the off view, gestures do nothing; back on, the feed where it was.
input('swipe_down') // 5/6
deliver({ type: 'event', id: 'e9', kind: 'ai_out', at: iso(Date.now()) })
expectView({ kind: 'off', body: 'OFF THE RECORD', footer: 'NOTHING IS RECORDED' }, 'off')
await still(() => { input('swipe_down'); input('click') }, 'gestures off the record')
deliver({ type: 'event', id: 'e10', kind: 'ai_in', at: iso(Date.now()) })
expectView({ id: c6.id, footer: 'COMMENT · 5/6' }, 'back on')
step('off the record: OFF view, gestures inert; back on at COMMENT · 5/6')

// 14b. A card that arrives while off (words said on the record, transcribed after the tap) joins the feed unseen;
// back on, the lens is on the newest card, not where it was.
input('swipe_down') // 4/6
deliver({ type: 'event', id: 'e10b', kind: 'ai_out', at: iso(Date.now()) })
const offCard = card('Said on the record, transcribed after the tap.')
await still(() => deliver(offCard), 'a card while off')
deliver({ type: 'event', id: 'e10c', kind: 'ai_in', at: iso(Date.now()) })
expectView({ id: offCard.id, footer: 'COMMENT · 7/7' }, 'back on after a card while off')
step('a card while off draws nothing; back on, the newest: COMMENT · 7/7')

// 15. Stop: the idle view, NO SESSION; gestures inert.
deliver({ type: 'event', id: 'e11', kind: 'stopped', at: iso(Date.now()) })
expectView({ kind: 'idle', footer: 'FAMILIAR · NO SESSION' }, 'stopped')
await still(() => { input('swipe_down'); input('click') }, 'gestures after stop')
step('stopped: idle, FAMILIAR · NO SESSION')

// 15b. A session the server closed (a deploy, or its phone away past the grace) reopens when its phone returns: the
// `reconnect` event after `stopped` brings the feed back, at the newest card, and new cards show again.
deliver({ type: 'event', id: 'e12', kind: 'reconnect', at: iso(Date.now()) })
expectView({ id: offCard.id, footer: 'COMMENT · 7/7' }, 'reopened')
const reopenedCard = card('After the session reopened.')
deliver(reopenedCard)
expectView({ id: reopenedCard.id, footer: 'COMMENT · 8/8' }, 'a card after the reopen')
step('a session reopened by its phone (reconnect after stopped): the feed again, COMMENT · 8/8')
const reopenedHistory = [...history]

// 16. A new session under latest starts fresh.
deliver({ type: 'event', id: 'e1', kind: 'started', at: iso(Date.now()) }, { keep: false })
status('s2')
expectView({ kind: 'idle', footer: 'FAMILIAR · LISTENING' }, 'new session')
const d1 = card('First of the new session.')
deliver(d1, { keep: false })
expectView({ id: d1.id, footer: 'COMMENT · 1/1' }, 'new session card')
step('a new session under latest: LISTENING, then COMMENT · 1/1')

// 17. A day-long session holds bounded memory; numbers stay the session's.
const N = 2000
for (let i = 0; i < N; i++) deliver(card(`bulk ${i}`), { keep: false })
const size = lens.size()
assert.ok(size.feed <= MAX_REMEMBERED, `feed grew to ${size.feed}`)
assert.ok(size.seen <= MAX_REMEMBERED, `seen grew to ${size.seen}`)
expectView({ footer: `COMMENT · ${N + 1}/${N + 1}` }, 'after the bulk')
for (let i = 0; i < MAX_REMEMBERED + 5; i++) input('swipe_down')
expectView({ footer: `COMMENT · ${N + 2 - MAX_REMEMBERED}/${N + 1}` }, 'the oldest kept')
step(`${N} more cards: feed ${size.feed}, seen ${size.seen}; newest ${N + 1}/${N + 1}, oldest kept ${N + 2 - MAX_REMEMBERED}/${N + 1}`)

// Over the run: every draw fits, no draw repeats the one before, nothing ever cleared.
for (const d of draws) {
  const lines = d.body.split('\n')
  assert.ok(lines.length <= 7 && lines.every(fits) && fits(d.footer), `does not fit: ${JSON.stringify(d)}`)
}
for (let i = 1; i < draws.length; i++) assert.notDeepEqual(draws[i], draws[i - 1], `repeated draw ${i}`)
const sent = FakeSocket.instances.flatMap((s) => s.sent)
assert.ok(sent.every((m) => m.type === 'watch' || (m.type === 'react' && m.via === 'g2')), 'sends only watch and react')
step(`${draws.length} draws, all fit, none repeated; sent only watch and ${reacts().length} reacts`)

await lens.stop()

// 18. A lens that first watches a reopened session (its history holds `stopped`, then `reconnect`), as after a
// reload, shows the feed, not NO SESSION.
const draws2 = []
const lens2 = startLens(
  { show: (v) => draws2.push({ ...v }), onInput: () => () => {} },
  { server: 'ws://probe', acceptedMs: ACCEPTED_MS, retryMs: 30 },
)
await sleep(5)
for (const m of reopenedHistory) sock().onmessage({ data: JSON.stringify(m) })
sock().onmessage({ data: JSON.stringify({ type: 'status', session_id: 's1', ai_out: false }) })
assert.equal(draws2.at(-1).id, reopenedCard.id, `a fresh lens on the reopened session: ${JSON.stringify(draws2.at(-1))}`)
assert.equal(draws2.at(-1).footer, 'COMMENT · 8/8')
await lens2.stop()
step('a fresh lens on a reopened session (stopped, then reconnect, in its replay): COMMENT · 8/8')

console.log('pager: ok')
process.exit(0)
