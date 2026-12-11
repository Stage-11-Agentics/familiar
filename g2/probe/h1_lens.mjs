// H1.4's probe (run after `npm run build`, from g2/): the lens layout splits an over-wide token in O(log n) measures
// with the same result as the linear scan, and a long session holds bounded memory.
import assert from 'node:assert/strict'
import { measureTextWrap } from '@evenrealities/pretext'
import { MAX_REMEMBERED, layout, measureCount, startLens } from '../dist/lens.mjs'

const fits = (t) => measureTextWrap(t, 560).lineCount <= 1

// The linear scan the lens used before: the reference result.
function reference(paragraphs) {
  const lines = []
  for (const paragraph of paragraphs) {
    let cur = ''
    for (let word of paragraph.split(/\s+/).filter(Boolean)) {
      const candidate = cur ? `${cur} ${word}` : word
      if (fits(candidate)) {
        cur = candidate
        continue
      }
      if (cur) lines.push(cur)
      while (!fits(word)) {
        const chars = Array.from(word)
        let n = chars.length - 1
        while (n > 1 && !fits(chars.slice(0, n).join(''))) n--
        lines.push(chars.slice(0, n).join(''))
        word = chars.slice(n).join('')
      }
      cur = word
    }
    if (cur) lines.push(cur)
  }
  return lines
}

// 1. Same result as the linear scan, on tokens of several scripts and lengths.
const samples = ['W'.repeat(300), 'abcdefghij'.repeat(60), '界'.repeat(150), '😀a'.repeat(120), 'x'.repeat(2), 'i'.repeat(900)]
for (const token of samples) {
  const lines = reference([`short ${token} tail`])
  const want = lines.length <= 7 ? lines.join('\n') : null
  const got = layout([`short ${token} tail`])
  if (want !== null) assert.equal(got, want, `layout of ${token.slice(0, 8)}…`)
  else assert.equal(got.split('\n').length, 7)
  assert.ok(got.split('\n').every((l) => fits(l)), 'every line fits')
}

// 2. An over-wide 2000-character token costs few measures (the linear scan costs about 2000 per line).
const before = measureCount()
layout(['W'.repeat(2000)])
const cost = measureCount() - before
console.log(`measures for a 2000-char token: ${cost}`)
assert.ok(cost < 1500, `a 2000-char token took ${cost} measures`)

// 3. Bounded memory over a long session.
class FakeSocket {
  static OPEN = 1
  static instances = []
  readyState = 1
  constructor() {
    FakeSocket.instances.push(this)
    queueMicrotask(() => this.onopen?.())
  }
  send() {}
  close() {}
}
globalThis.WebSocket = FakeSocket

const draws = []
const bridge = { show: (v) => draws.push(v), clear: () => draws.push(null), onInput: () => () => {} }
const lens = startLens(bridge, { server: 'ws://probe', cardMs: 60_000, retryMs: 60_000 })
await new Promise((r) => setTimeout(r, 10))
const sock = FakeSocket.instances[0]
const deliver = (m) => sock.onmessage({ data: JSON.stringify(m) })
deliver({ type: 'status', session_id: 's1', ai_out: false })

const stamp = (i) => new Date(Date.now() + i).toISOString()
const N = 2000
for (let i = 0; i < N; i++) {
  deliver({ type: 'card', id: `c${i}`, kind: 'fact', text: `card ${i}`, emitted_at: stamp(i - N) })
  deliver({ type: 'proposal', id: `p${i}`, text: `proposal ${i}`, emitted_at: stamp(i - N), expires_at: stamp(60_000) })
}
const size = lens.size()
console.log(`remembered after ${2 * N} messages:`, size)
assert.ok(size.seen <= MAX_REMEMBERED, `seen grew to ${size.seen}`)
assert.ok(size.proposals <= MAX_REMEMBERED, `proposals grew to ${size.proposals}`)

// A replay of a forgotten message does not bring it back on the lens.
const drawn = draws.length
deliver({ type: 'card', id: 'c0', kind: 'fact', text: 'card 0', emitted_at: stamp(-N) })
deliver({ type: 'proposal', id: 'p0', text: 'proposal 0', emitted_at: stamp(-N), expires_at: stamp(60_000) })
assert.equal(draws.length, drawn, 'a forgotten message was shown again')

await lens.stop()

// 4. A fresh watch with a long history still shows a five-second-old card: replay order follows the event's `at`.
{
  const shown = []
  const b = { show: (v) => shown.push(v), clear: () => {}, onInput: () => () => {} }
  const before = FakeSocket.instances.length
  const l = startLens(b, { server: 'ws://probe2', retryMs: 60_000 })
  await new Promise((r) => setTimeout(r, 10))
  const s = FakeSocket.instances[before]
  const d = (m) => s.onmessage({ data: JSON.stringify(m) })
  const t = Date.now()
  for (let i = 0; i < MAX_REMEMBERED + 2; i++) d({ type: 'event', kind: 'say', id: `e${i}`, at: new Date(t - 120_000 + i).toISOString() })
  d({ type: 'card', id: 'live', kind: 'fact', text: 'live', emitted_at: new Date(t - 5000).toISOString() })
  d({ type: 'status', session_id: 's2', ai_out: false })
  assert.equal(shown.at(-1)?.id, 'live', 'the live card survives a long replay')
  await l.stop()
}
console.log('h1_lens: ok')
process.exit(0)
