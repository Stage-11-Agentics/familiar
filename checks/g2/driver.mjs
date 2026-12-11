// G1's driver: runs the lens core (`<g2>/dist/lens.mjs`) in Node with a recording bridge, for checks/g1_lens.py.
// Owned by the swarm lead, like the rest of checks/.
//
//   node checks/g2/driver.mjs <built g2 dir> '<startLens options as JSON>'
//
// Writes one JSON object per line on stdout, each with `t` (epoch seconds):
//   {"ev": "show", "view": {...}, "fit": bool}  bridge.show; `fit`: every body line and the footer fit one line
//   {"ev": "clear"}                              bridge.clear (the pager never clears; g1 asserts it)
//   {"ev": "socket", "n"} / {"ev": "open", "n"} / {"ev": "close", "n"}   the lens's WebSockets
//   {"ev": "sent", "n", "msg"}                   a message the lens sent on socket n
//   {"ev": "recv", "n", "type", "id", "kind", "session_id", "ai_out", "code"}   a message the lens received
//   {"ev": "layout", "tag", "body"}              the reference layout, on request
//   {"ev": "log", "event", "fields"} / {"ev": "error", "error"} / {"ev": "stopped"}
// Reads one JSON command per line on stdin:
//   {"cmd": "input", "input": "click" | "double_click" | "swipe_up" | "swipe_down" | "swipe"}
//     (the pager: swipe_down pages to the older card, swipe_up to the newer; a bare "swipe" counts as swipe_down)
//   {"cmd": "layout", "tag", "paragraphs": [...]}
//   {"cmd": "stop"}
import { readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { pathToFileURL } from 'node:url'

const BODY_PX = 560
const BODY_LINES = 7
const FOOTER_PX = 560
const ELLIPSIS = '...'

const [g2dir, optsJson] = process.argv.slice(2)
const emit = (rec) => process.stdout.write(JSON.stringify({ t: Date.now() / 1000, ...rec }) + '\n')
process.on('uncaughtException', (e) => emit({ ev: 'error', error: String(e && e.stack ? e.stack : e) }))
process.on('unhandledRejection', (e) => emit({ ev: 'error', error: String(e && e.stack ? e.stack : e) }))

async function pretext() {
  const dir = join(resolve(g2dir), 'node_modules', '@evenrealities', 'pretext')
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'))
  const entry = pkg.exports?.['.']?.import ?? pkg.module ?? pkg.main
  return import(pathToFileURL(join(dir, entry)).href)
}

const { measureTextWrap } = await pretext()
const fits = (text, px) => measureTextWrap(text, px).lineCount <= 1

// The reference layout (PROTOCOL.md, "The lens"), written apart from any lens build.
function layout(paragraphs) {
  const lines = []
  for (const paragraph of paragraphs) {
    let cur = ''
    for (let word of String(paragraph).split(/\s+/).filter(Boolean)) {
      const candidate = cur ? `${cur} ${word}` : word
      if (fits(candidate, BODY_PX)) {
        cur = candidate
        continue
      }
      if (cur) lines.push(cur)
      while (!fits(word, BODY_PX)) {
        const chars = Array.from(word)
        let n = chars.length - 1
        while (n > 1 && !fits(chars.slice(0, n).join(''), BODY_PX)) n--
        lines.push(chars.slice(0, n).join(''))
        word = chars.slice(n).join('')
      }
      cur = word
    }
    if (cur) lines.push(cur)
  }
  if (lines.length <= BODY_LINES) return lines.join('\n')
  let last = lines[BODY_LINES - 1]
  while (!fits(last + ELLIPSIS, BODY_PX)) {
    const space = last.lastIndexOf(' ')
    last = space > 0 ? last.slice(0, space) : Array.from(last).slice(0, -1).join('')
  }
  return [...lines.slice(0, BODY_LINES - 1), last + ELLIPSIS].join('\n')
}

function viewFits(view) {
  const lines = String(view?.body ?? '').split('\n')
  return lines.length <= BODY_LINES && lines.every((l) => fits(l, BODY_PX)) && fits(String(view?.footer ?? ''), FOOTER_PX)
}

// The lens's sockets, recorded: what it opened, sent and received.
const Base = globalThis.WebSocket
if (typeof Base !== 'function') {
  emit({ ev: 'error', error: 'this Node has no global WebSocket (Node 22 or later is needed)' })
  process.exit(1)
}
let sockets = 0
globalThis.WebSocket = class RecordedWebSocket extends Base {
  constructor(url, protocols) {
    super(url, protocols)
    const n = ++sockets
    this.n = n
    emit({ ev: 'socket', n, url: String(url) })
    this.addEventListener('open', () => emit({ ev: 'open', n }))
    this.addEventListener('close', () => emit({ ev: 'close', n }))
    this.addEventListener('message', (e) => {
      let m = {}
      try {
        m = JSON.parse(e.data)
      } catch {
        m = { type: '<not json>' }
      }
      emit({ ev: 'recv', n, type: m.type, id: m.id, kind: m.kind, session_id: m.session_id, ai_out: m.ai_out, code: m.code })
    })
  }

  send(data) {
    let msg
    try {
      msg = JSON.parse(data)
    } catch {
      msg = { type: '<not json>' }
    }
    emit({ ev: 'sent', n: this.n, msg })
    return super.send(data)
  }
}

let listener = null
const bridge = {
  show(view) {
    emit({ ev: 'show', view: { kind: view.kind, id: view.id, body: view.body, footer: view.footer }, fit: viewFits(view) })
  },
  clear() {
    emit({ ev: 'clear' })
  },
  onInput(fn) {
    listener = fn
    return () => {
      listener = null
    }
  },
}

const { startLens } = await import(pathToFileURL(join(resolve(g2dir), 'dist', 'lens.mjs')).href)
const opts = JSON.parse(optsJson)
const lens = startLens(bridge, { ...opts, log: (event, fields) => emit({ ev: 'log', event, fields: fields ?? {} }) })

for await (const line of createInterface({ input: process.stdin })) {
  if (!line.trim()) continue
  const c = JSON.parse(line)
  if (c.cmd === 'input') {
    if (!listener) emit({ ev: 'error', error: 'the lens has no input subscription' })
    else listener(c.input)
  } else if (c.cmd === 'layout') {
    emit({ ev: 'layout', tag: c.tag, body: layout(c.paragraphs) })
  } else if (c.cmd === 'stop') {
    await lens.stop()
    emit({ ev: 'stopped' })
    process.exit(0)
  }
}
