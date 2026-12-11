// The lens core (PROTOCOL.md, "The lens (G2)"): follows one session over the server's WebSocket and decides what the
// glasses show: a pager over the session's cards, the newest on top, with proposals over it and off the record over
// everything. It uses neither the Even Hub SDK nor the DOM; `main.ts` wires it to the glasses, and the check drives
// it from Node (`dist/lens.mjs`) with a recording bridge.
import { measureTextWrap } from '@evenrealities/pretext'

export type ViewKind = 'card' | 'person' | 'proposal' | 'accepted' | 'off' | 'idle'

export interface View {
  kind: ViewKind
  id: string | null
  body: string
  footer: string
}

/** `swipe_up` is the SDK's SCROLL_TOP_EVENT (to the newer card), `swipe_down` its SCROLL_BOTTOM_EVENT (to the older
 *  card). A bare `swipe` (a direction the bridge could not tell) acts as `swipe_down`. */
export type Gesture = 'click' | 'double_click' | 'swipe_up' | 'swipe_down' | 'swipe'

export interface Bridge {
  show(view: View): void
  onInput(fn: (gesture: Gesture) => void): () => void
}

export interface LensOptions {
  server: string
  session?: string
  acceptedMs?: number
  retryMs?: number
  log?: (event: string, fields?: Record<string, unknown>) => void
}

export interface Lens {
  stop(): void | Promise<void>
  /** How many messages, proposals and feed cards the lens remembers (bounded for a long session). */
  size(): { seen: number; proposals: number; feed: number }
}

// --- layout ------------------------------------------------------------------------------------------------------

export const LINE_PX = 560
export const BODY_LINES = 7
const ELLIPSIS = '...'

const FOOTER_PROPOSAL = 'CLICK: SPEAK · SWIPE: DISMISS'
const OFF: View = { kind: 'off', id: null, body: 'OFF THE RECORD', footer: 'NOTHING IS RECORDED' }
/** The idle views: no card to show. The body is empty (the plugin writes a single space). */
export const IDLE_LISTENING: View = { kind: 'idle', id: null, body: '', footer: 'FAMILIAR · LISTENING' }
export const IDLE_NO_SESSION: View = { kind: 'idle', id: null, body: '', footer: 'FAMILIAR · NO SESSION' }
const SEP = ' · '

let measures = 0
/** How many times the layout has measured text since the module loaded (for the probe). */
export const measureCount = (): number => measures

const fits = (text: string): boolean => {
  measures++
  return measureTextWrap(text, LINE_PX).lineCount <= 1
}

/** The most code points of `chars` (at least 1) that fit one line, by binary search: the prefix widths only grow. */
function widestPrefix(chars: string[]): number {
  let lo = 1 // fits, or is the least a line may take
  let hi = chars.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (fits(chars.slice(0, mid).join(''))) lo = mid
    else hi = mid - 1
  }
  return lo
}

/** Greedy word wrap at 560 px, a new line per paragraph, over-wide words split by code points, at most 7 lines with
 *  the 7th cut to fit `...` when the text is longer. */
export function layout(paragraphs: string[]): string {
  const lines: string[] = []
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
        const n = widestPrefix(chars)
        lines.push(chars.slice(0, n).join(''))
        word = chars.slice(n).join('')
      }
      cur = word
    }
    if (cur) lines.push(cur)
  }
  if (lines.length <= BODY_LINES) return lines.join('\n')
  let last = lines[BODY_LINES - 1]
  while (!fits(last + ELLIPSIS)) {
    const space = last.lastIndexOf(' ')
    last = space > 0 ? last.slice(0, space) : Array.from(last).slice(0, -1).join('')
  }
  return [...lines.slice(0, BODY_LINES - 1), last + ELLIPSIS].join('\n')
}

/** A long session keeps at most this many remembered messages, proposals and feed cards; the oldest (finished)
 *  ones go first. */
export const MAX_REMEMBERED = 512

// --- session state -----------------------------------------------------------------------------------------------

type Msg = Record<string, any>

interface Item {
  id: string
  view: View
  until: number // epoch ms the item leaves on its own
  gone: boolean // accepted, dismissed, closed or dropped: never shown again
}

/** A card in the session's feed: its view without the position, its place in the session, and whether it is kept. */
interface Entry {
  ids: string[] // its own id first, then the ids of the cards it replaced (a react on any of them is on this card)
  kind: 'card' | 'person'
  body: string
  label: string // the footer's first part: the card's kind in capitals, or PERSON
  n: number // 1 for the session's first card; never reused, so a card keeps its number as the feed grows
  kept: boolean
}

const str = (v: unknown): string => (typeof v === 'string' ? v : '')

// (w12) A Markdown link `[name](url)`, as the server's pattern reads it (familiar/research.py LINK): bounded, so it
// takes time in line with its text.
const LINK = /\[([^[\]]{0,300})\]\((?:[^()]|\([^()]{0,200}\)){0,1000}\)/g

/** (w12) `text` with each Markdown link `[name](url)` as its name: the lens shows plain text, never brackets. */
export const linkText = (text: string): string => text.replace(LINK, '$1')

function at(ts: unknown, fallback: number): number {
  const t = typeof ts === 'string' ? Date.parse(ts) : NaN
  return Number.isFinite(t) ? t : fallback
}

// --- when a person speaks (w6) -------------------------------------------------------------------------------------

/** The conference's clock: a talk's day and time read in Pacific time, whatever the phone's own zone. */
export const TALK_ZONE = 'America/Los_Angeles'

const WHEN = new Intl.DateTimeFormat('en-US', {
  timeZone: TALK_ZONE, weekday: 'short', hour: 'numeric', minute: '2-digit', hour12: true,
})

/** `Sat 12:00 PM` in Pacific time, assembled from parts (Intl may put a narrow no-break space before PM). */
function when(ms: number): string {
  const part = (type: string): string => WHEN.formatToParts(ms).find((x) => x.type === type)?.value ?? ''
  return `${part('weekday')} ${part('hour')}:${part('minute')} ${part('dayPeriod').toUpperCase()}`
}

/**
 * The line a person card shows under the name when that person speaks (PROTOCOL.md, w6), on the clock at `now`: the
 * first talk that is not over, else the last; "Speaks Sat 12:00 PM, Stage 1 · <title>" before it, "Speaking now,
 * Stage 1 · <title>" while it runs, "Spoke Sat 12:00 PM, ..." after. No talk: the `speaking` line as written, or null.
 */
export function talkLine(p: Msg, now: number): string | null {
  const talks = (Array.isArray(p.talks) ? p.talks : [])
    .map((t: Msg) => ({ start: at(t?.starts_at, NaN), end: at(t?.ends_at, NaN), stage: str(t?.stage),
      title: str(t?.title) }))
    .filter((t: { start: number }) => Number.isFinite(t.start))
    .sort((a: { start: number }, b: { start: number }) => a.start - b.start)
  const over = (t: { start: number; end: number }): number => (Number.isFinite(t.end) ? t.end : t.start)
  const talk = talks.find((t: { start: number; end: number }) => over(t) > now) ?? talks[talks.length - 1]
  if (!talk) return str(p.speaking) || null
  const tail = (talk.stage ? `, ${talk.stage}` : '') + (talk.title ? ` · ${talk.title}` : '')
  if (over(talk) <= now) return `Spoke ${when(talk.start)}${tail}`
  if (talk.start <= now) return `Speaking now${tail}`
  return `Speaks ${when(talk.start)}${tail}`
}

function cardContent(m: Msg, now: number): Pick<Entry, 'kind' | 'body' | 'label'> {
  if (m.kind === 'person' && m.person && typeof m.person === 'object') {
    const p = m.person
    const openers = Array.isArray(p.openers) ? p.openers : []
    const speaks = talkLine(p, now)
    const paras = [str(p.name), ...(speaks ? [speaks] : []), linkText(str(p.one_line)), // (w12) plain text
      ...(openers.length ? [`Ask: ${linkText(str(openers[0]))}`] : [])]
    return { kind: 'person', body: layout(paras), label: 'PERSON' }
  }
  return { kind: 'card', body: layout([str(m.text)]), label: str(m.kind).toUpperCase() }
}

/** The pager's footer: `COMMENT · 3/12`, `PERSON · 12/12 · KEPT`. Numbered oldest first: the newest is `n/n`. */
function entryView(e: Entry, total: number): View {
  const footer = `${e.label}${SEP}${e.n}/${total}` + (e.kept ? `${SEP}KEPT` : '')
  return { kind: e.kind, id: e.ids[0], body: e.body, footer }
}

class Session {
  sid: string | null = null
  seen = new Map<string, number>() // message key -> when it was emitted, oldest first
  floor = -Infinity // messages at or before this time that are no longer in `seen` were seen and forgotten
  off = false
  stopped = false
  feed: Entry[] = [] // the session's cards, oldest first, at most MAX_REMEMBERED
  cursor = -1 // the feed card on the lens; the newest when a card arrives
  count = 0 // cards the feed has taken this session (the newest card's number)
  proposals = new Map<string, Item>()
  proposal: Item | null = null // the open proposal
  accepted: Item | null = null
  kept = new Set<string>() // proposals this lens accepted, so a second click sends nothing

  constructor(private acceptedMs: number) {}

  /** Applies one message once, keyed by type and id. */
  apply(m: Msg, now: number): void {
    const type = str(m.type)
    const id = str(m.id)
    if (id && ['card', 'proposal', 'speak', 'event', 'transcript'].includes(type)) {
      const key = `${type}:${id}`
      if (this.seen.has(key)) return
      const when = at(m.emitted_at, at(m.at, now)) // events carry `at`; replay order follows the server's time, not arrival
      if (when <= this.floor) return // forgotten, but seen: a replay does not bring it back
      this.seen.set(key, when)
      this.trim()
    }
    if (type === 'card' && id) this.onCard(m, now)
    else if (type === 'proposal' && id) this.onProposal(m, now)
    else if (type === 'speak' && id) this.onSpeak(m, now)
    else if (type === 'event') this.onEvent(m)
    else if (type === 'status') this.onStatus(m)
  }

  /** Holds `seen`, `proposals` and the feed to MAX_REMEMBERED: the oldest seen keys go (their time raises the floor),
   *  the oldest proposals that are gone and not kept, and the oldest feed cards (the cursor stays on its card, or on
   *  the oldest left when its card went). */
  private trim(): void {
    while (this.seen.size > MAX_REMEMBERED) {
      const [key, when] = this.seen.entries().next().value as [string, number]
      this.seen.delete(key)
      this.floor = Math.max(this.floor, when)
    }
    if (this.proposals.size > MAX_REMEMBERED) {
      for (const [id, p] of this.proposals) {
        if (this.proposals.size <= MAX_REMEMBERED) break
        if (p.gone && p !== this.proposal && p !== this.accepted) {
          this.proposals.delete(id)
          this.kept.delete(id)
        }
      }
    }
    // A kept proposal whose entry is gone has nothing left to guard.
    if (this.kept.size > MAX_REMEMBERED) {
      for (const id of this.kept) {
        if (this.kept.size <= MAX_REMEMBERED) break
        if (!this.proposals.has(id)) this.kept.delete(id)
      }
    }
    if (this.feed.length > MAX_REMEMBERED) {
      const drop = this.feed.length - MAX_REMEMBERED
      this.feed.splice(0, drop)
      this.cursor = Math.max(0, this.cursor - drop)
    }
  }

  /** The feed card that answers to `id` (its own, or one it replaced). */
  private entry(id: string): Entry | undefined {
    for (let i = this.feed.length - 1; i >= 0; i--) if (this.feed[i].ids.includes(id)) return this.feed[i]
    return undefined
  }

  private onCard(m: Msg, now: number): void {
    if (this.stopped) return
    const content = cardContent(m, now)
    // (w13) A card that names an earlier card in `replaces` takes its place, its number and its kept mark; the
    // wearer stays where he is. One that names anything else (a listener id, a card the feed forgot) is a new card.
    const old = typeof m.replaces === 'string' ? this.entry(m.replaces) : undefined
    if (old) {
      Object.assign(old, content)
      old.ids = [m.id, ...old.ids.filter((x) => x !== m.id)].slice(0, 8)
      return
    }
    this.feed.push({ ids: [m.id], ...content, n: ++this.count, kept: false })
    this.cursor = this.feed.length - 1 // a new card: the lens goes to it
    this.trim()
  }

  private onProposal(m: Msg, now: number): void {
    const p: Item = {
      id: m.id,
      view: { kind: 'proposal', id: m.id, body: layout([str(m.text)]), footer: FOOTER_PROPOSAL },
      until: at(m.expires_at, now),
      gone: this.off || this.stopped,
    }
    this.proposals.set(p.id, p)
    this.trim()
    if (p.gone) return
    if (this.proposal) this.proposal.gone = true
    this.proposal = p // over the feed while it is open; the feed keeps its place under it
  }

  private onSpeak(m: Msg, now: number): void {
    const p = this.proposals.get(m.id)
    if (!p || this.off || this.stopped || (p.gone && !this.kept.has(p.id) && this.proposal !== p)) return
    p.gone = true
    this.kept.delete(p.id) // resolved: the accepted view takes over, and a second click has nothing to send
    if (this.proposal === p) this.proposal = null
    this.accepted = {
      id: p.id,
      view: { ...p.view, kind: 'accepted', footer: 'ACCEPTED' },
      until: at(m.emitted_at, now) + this.acceptedMs,
      gone: false,
    }
  }

  private onEvent(m: Msg): void {
    switch (m.kind) {
      case 'ai_out':
        this.goOff()
        break
      case 'ai_in':
        this.off = false
        break
      case 'react': {
        // A keep from any client (this lens's own included, and in a replay) marks the card kept.
        if (m.verdict !== 'keep') break
        const e = this.entry(str(m.target_id))
        if (e) e.kept = true
        break
      }
      case 'proposal_closed': {
        const p = this.proposals.get(str(m.proposal_id))
        if (!p) break
        // An accepted proposal stays on the lens until its speak, which turns it into the accepted view.
        if (m.reason === 'accepted' && this.proposal === p) break
        p.gone = true
        if (m.reason !== 'accepted') this.kept.delete(p.id)
        if (this.proposal === p) this.proposal = null
        break
      }
      case 'stopped':
        this.stopped = true
        this.dropOverlays()
        break
      case 'reconnect':
        // A session the server closed (a deploy, or its phone away past the grace) reopens when its phone returns,
        // with a `reconnect` after its `stopped`: live again, the feed back at the newest card.
        if (this.stopped) {
          this.stopped = false
          this.cursor = this.feed.length - 1
        }
        break
    }
  }

  private onStatus(m: Msg): void {
    if (m.ai_out === true && !this.off) this.goOff()
    else if (m.ai_out === false) this.off = false
  }

  private goOff(): void {
    this.off = true
    this.dropOverlays()
  }

  /** Off the record and a stop end the open proposal and the accepted view; the feed stays. */
  private dropOverlays(): void {
    if (this.proposal) this.proposal.gone = true
    this.proposal = null
    this.accepted = null
  }

  /** What the lens shows now, in priority order: never nothing. */
  view(now: number): View {
    if (this.stopped) return IDLE_NO_SESSION
    if (this.off) return OFF
    if (this.accepted && now < this.accepted.until) return this.accepted.view
    if (this.proposal && !this.proposal.gone && now < this.proposal.until) return this.proposal.view
    const e = this.feed[this.cursor]
    if (e) return entryView(e, this.count)
    return this.sid ? IDLE_LISTENING : IDLE_NO_SESSION
  }

  /** The next time the view may change on its own (an overlay's end). */
  nextChange(now: number): number | null {
    if (this.off || this.stopped) return null
    const times = [this.accepted, this.proposal]
      .filter((x): x is Item => x !== null && !x.gone && x.until > now)
      .map((x) => x.until)
    return times.length ? Math.min(...times) : null
  }

  /** The user's gesture on what is shown; returns the react to send, if any. A react changes no state until
   *  `sent` confirms it went out, so an unsent one stays retryable. Paging changes the cursor at once. */
  input(gesture: Gesture, shown: View | null): Msg | null {
    if (!shown || gesture === 'double_click' || shown.kind === 'off' || shown.kind === 'idle') return null
    const swipe = gesture !== 'click'
    if (shown.kind === 'accepted') {
      if (swipe && this.accepted) this.accepted = null
      return null
    }
    const id = shown.id as string
    if (shown.kind === 'proposal') {
      const p = this.proposals.get(id)
      if (!p) return null
      if (swipe) return { type: 'react', id, verdict: 'dismiss', via: 'g2' }
      if (this.kept.has(id)) return null
      return { type: 'react', id, verdict: 'keep', via: 'g2' }
    }
    // A feed card: a swipe pages (down to the older card, up to the newer); a click keeps it, once.
    if (swipe) {
      const step = gesture === 'swipe_up' ? 1 : -1
      this.cursor = Math.min(this.feed.length - 1, Math.max(0, this.cursor + step))
      return null
    }
    const e = this.entry(id)
    if (!e || e.kept) return null
    return { type: 'react', id, verdict: 'keep', via: 'g2' }
  }

  /** The react from `input` went out: a proposal is accepted (awaiting its speak) or dismissed; a card is kept. */
  sent(react: Msg, shown: View): void {
    const id = str(react.id)
    if (shown.kind === 'proposal') {
      const p = this.proposals.get(id)
      if (!p) return
      if (react.verdict === 'keep') {
        this.kept.add(id)
        return
      }
      p.gone = true
      if (this.proposal === p) this.proposal = null
      return
    }
    const e = this.entry(id)
    if (e && react.verdict === 'keep') e.kept = true
  }
}

// --- the lens ----------------------------------------------------------------------------------------------------

function sameView(a: View | null, b: View | null): boolean {
  if (a === null || b === null) return a === b
  return a.kind === b.kind && a.id === b.id && a.body === b.body && a.footer === b.footer
}

export function startLens(bridge: Bridge, opts: LensOptions): Lens {
  const target = opts.session ?? 'latest'
  const acceptedMs = opts.acceptedMs ?? 2_000
  const retryMs = opts.retryMs ?? 2_000
  const log = opts.log ?? (() => {})

  let session = new Session(acceptedMs)
  let drawn: View | null = null
  let ws: WebSocket | null = null
  let lastAttempt = 0
  let replay: Msg[] | null = null // messages held until the next status, then applied once and drawn once
  let confirmed = false // a status has arrived on this socket: the replay is over and the session is known
  let stopped = false
  let retryTimer: ReturnType<typeof setTimeout> | null = null
  let viewTimer: ReturnType<typeof setTimeout> | null = null

  function render(): void {
    if (stopped) return
    const now = Date.now()
    const v = session.view(now)
    if (!sameView(v, drawn)) {
      drawn = v
      bridge.show({ ...v })
      log('draw', { kind: v.kind, id: v.id, footer: v.footer })
    }
    if (viewTimer) clearTimeout(viewTimer)
    viewTimer = null
    const next = session.nextChange(now)
    if (next !== null) viewTimer = setTimeout(render, Math.max(0, next - now) + 5)
  }

  function endReplay(status: Msg): void {
    const held = replay ?? []
    replay = null
    confirmed = true
    const sid = typeof status.session_id === 'string' ? status.session_id : null
    if (sid && session.sid && sid !== session.sid) {
      log('fresh', { from: session.sid, to: sid })
      session = new Session(acceptedMs)
    }
    if (sid) session.sid = sid
    const now = Date.now()
    for (const m of held) session.apply(m, now)
    session.apply(status, now)
    render()
  }

  function onMessage(m: Msg): void {
    if (m.type === 'status') {
      endReplay(m)
      return
    }
    if (m.type === 'event' && m.kind === 'started') {
      replay = replay ?? []
      confirmed = false
    }
    if (replay) {
      replay.push(m)
      return
    }
    session.apply(m, Date.now())
    render()
  }

  function connect(): void {
    if (stopped) return
    retryTimer = null
    lastAttempt = Date.now()
    let sock: WebSocket
    try {
      sock = new WebSocket(opts.server)
    } catch (e) {
      log('link_error', { error: String(e) })
      scheduleRetry()
      return
    }
    ws = sock
    sock.onopen = () => {
      replay = []
      confirmed = false
      sock.send(JSON.stringify({ type: 'watch', session_id: target }))
      log('watch', { session_id: target })
    }
    sock.onmessage = (e: MessageEvent) => {
      if (ws !== sock || typeof e.data !== 'string') return
      let m: unknown
      try {
        m = JSON.parse(e.data)
      } catch {
        return
      }
      if (m && typeof m === 'object') onMessage(m as Msg)
    }
    sock.onclose = () => {
      if (ws !== sock) return
      ws = null
      replay = null
      confirmed = false
      log('link_down', {})
      scheduleRetry()
    }
    sock.onerror = () => {
      // close follows
    }
  }

  function scheduleRetry(): void {
    if (stopped || retryTimer) return
    retryTimer = setTimeout(connect, Math.max(0, lastAttempt + retryMs - Date.now()))
  }

  const unsubscribe = bridge.onInput((gesture) => {
    if (stopped) return
    const shown = drawn
    const react = session.input(gesture, shown)
    if (react && shown) {
      // Reactions go only to the confirmed current session; otherwise the gesture is ignored and the item stays.
      let ok = false
      if (confirmed && ws && ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify(react))
          ok = true
        } catch {
          ok = false
        }
      }
      if (ok) session.sent(react, shown)
      else log('react_unsent', react)
    }
    render()
  })

  render() // never blank: the idle view until the session is known
  connect()

  return {
    size: () => ({ seen: session.seen.size, proposals: session.proposals.size, feed: session.feed.length }),
    stop() {
      stopped = true
      unsubscribe()
      if (retryTimer) clearTimeout(retryTimer)
      if (viewTimer) clearTimeout(viewTimer)
      const sock = ws
      ws = null
      if (sock) sock.close()
    },
  }
}
