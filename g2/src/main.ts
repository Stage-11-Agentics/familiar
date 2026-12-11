// The plugin's entry: wires the lens core to the glasses through the Even Hub SDK bridge.
// The core (lens.ts) decides what shows; this file only draws it and reports the wearer's gestures.
import {
  CreateStartUpPageContainer,
  OsEventTypeList,
  StartUpPageCreateResult,
  TextContainerProperty,
  TextContainerUpgrade,
  waitForEvenAppBridge,
  type EvenAppBridge,
  type EvenHubEvent,
} from '@evenrealities/even_hub_sdk'
import { IDLE_NO_SESSION, startLens, type Bridge, type Gesture, type View, type ViewKind } from './lens'

// Display: 576 x 288 per eye. Body is 7 lines of 36 px with 8 px padding (560 px of text), the footer is one line.
const BODY = { id: 1, name: 'body', x: 0, y: 0, width: 576, height: 252 }
const FOOTER = { id: 2, name: 'footer', x: 0, y: 252, width: 576, height: 36 }
const PADDING = 8
// What an empty body draws: a container is never written empty. The page starts on the core's first view, the idle
// one, so the wearer sees the lens is up and the core's first draw costs no write.
const BLANK = ' '
const IDLE_FOOTER = IDLE_NO_SESSION.footer
// Views a swipe pages between: while the glasses are still drawing one of these over another, a swipe goes through
// (it moves the pager from the page asked for), so paging fast loses no swipe. Any other swipe or click waits for the
// glasses: it acts on what the wearer sees.
const PAGES = new Set<ViewKind>(['card', 'person', 'idle'])

const DEFAULT_SERVER = 'wss://atlas.example.ts.net:8795/ws'
const SERVER_KEY = 'familiar.server'
const SESSION_KEY = 'familiar.session'
// The same gesture reported twice by two event kinds inside this window is one gesture.
const DUPLICATE_MS = 120
// A write the glasses refused or failed is retried after this long, doubling up to RETRY_MAX_MS.
const RETRY_MS = 250
const RETRY_MAX_MS = 2000

type Log = (event: string, fields?: Record<string, unknown>) => void

const log: Log = (event, fields) => {
  console.log(`[familiar-lens] ${event}`, fields ?? {})
}

/** Gesture for an Even Hub event, or null when the event is not input (lifecycle, audio, IMU, menu). */
export function gestureOf(event: EvenHubEvent): Gesture | null {
  const raw = event.textEvent ?? event.sysEvent
  if (!raw) return null
  // The SDK reports a click as `undefined` (its protobuf default) as well as 0.
  const type = raw.eventType
  switch (type) {
    case undefined:
    case OsEventTypeList.CLICK_EVENT:
      return 'click'
    case OsEventTypeList.SCROLL_TOP_EVENT:
      return 'swipe_up'
    case OsEventTypeList.SCROLL_BOTTOM_EVENT:
      return 'swipe_down'
    case OsEventTypeList.DOUBLE_CLICK_EVENT:
      return 'double_click'
    default:
      return null
  }
}

function textContainer(
  box: typeof BODY,
  content: string,
  capture: boolean,
): TextContainerProperty {
  return new TextContainerProperty({
    xPosition: box.x,
    yPosition: box.y,
    width: box.width,
    height: box.height,
    borderWidth: 0,
    borderColor: 0,
    borderRadius: 0,
    paddingLength: PADDING,
    containerID: box.id,
    containerName: box.name,
    isEventCapture: capture ? 1 : 0,
    content,
  })
}

/** The lens core's Bridge over the glasses: one body container (captures input) and one footer container. */
export async function glassesBridge(sdk: EvenAppBridge, onLog: Log = log): Promise<Bridge> {
  // The page starts with visible text: an empty container may be refused, and the wearer sees the lens is up.
  const page = (): CreateStartUpPageContainer =>
    new CreateStartUpPageContainer({
      containerTotalNum: 2,
      textObject: [textContainer(BODY, BLANK, true), textContainer(FOOTER, IDLE_FOOTER, false)],
    })
  const created = await sdk.createStartUpPageContainer(page())
  if (created !== StartUpPageCreateResult.success) {
    // After a reload or a second scan the Even app still holds the page made before: it refuses a second start-up
    // call, and a rebuild takes the page back.
    onLog('startup_refused', { result: StartUpPageCreateResult[created] ?? created })
    const rebuilt = await sdk.rebuildPageContainer(page())
    if (rebuilt === false) {
      throw new Error(
        `createStartUpPageContainer failed: ${StartUpPageCreateResult[created] ?? created}, and the rebuild was refused`,
      )
    }
  }

  // Updates are sent one at a time; while one is in flight only the newest wanted state is kept. `shown` holds
  // only what the glasses acknowledged, field by field: a write that returns false or throws leaves it as it was.
  let wanted: { body: string; footer: string; kind: ViewKind } = { body: BLANK, footer: IDLE_FOOTER, kind: 'idle' }
  const shown: { body: string; footer: string } = { body: BLANK, footer: IDLE_FOOTER }
  let shownKind: ViewKind = 'idle' // the kind of the last view the glasses acknowledged whole
  let pumping = false
  let retry: ReturnType<typeof setTimeout> | null = null
  let retryMs = RETRY_MS

  const confirmed = (): boolean => wanted.body === shown.body && wanted.footer === shown.footer

  /** True when the glasses acknowledged the write. */
  const upgrade = async (box: typeof BODY, content: string): Promise<boolean> => {
    try {
      const ok = await sdk.textContainerUpgrade(
        new TextContainerUpgrade({ containerID: box.id, containerName: box.name, content }),
      )
      if (ok === false) onLog('draw_refused', { container: box.name })
      return ok !== false
    } catch (error) {
      onLog('draw_failed', { container: box.name, error: String(error) })
      return false
    }
  }

  const pump = async (): Promise<void> => {
    if (pumping || retry !== null) return
    pumping = true
    let failed = false
    try {
      while (!confirmed() && !failed) {
        const next = wanted
        if (next.body !== shown.body) {
          if (await upgrade(BODY, next.body)) shown.body = next.body
          else failed = true
        }
        if (!failed && next.footer !== shown.footer) {
          if (await upgrade(FOOTER, next.footer)) shown.footer = next.footer
          else failed = true
        }
      }
    } finally {
      pumping = false
    }
    if (failed) {
      // Transient (Bluetooth, a busy display): the newest wanted view is tried again, never abandoned.
      const wait = retryMs
      retryMs = Math.min(retryMs * 2, RETRY_MAX_MS)
      retry = setTimeout(() => {
        retry = null
        void pump()
      }, wait)
      return
    }
    retryMs = RETRY_MS
    if (confirmed()) shownKind = wanted.kind
    // A view asked for during the last await still needs drawing.
    else void pump()
  }

  const listeners = new Set<(gesture: Gesture) => void>()
  let lastGesture: { gesture: Gesture; at: number } | null = null
  sdk.onEvenHubEvent((event) => {
    const gesture = gestureOf(event)
    if (!gesture) return
    const now = Date.now()
    if (lastGesture && lastGesture.gesture === gesture && now - lastGesture.at < DUPLICATE_MS) return
    lastGesture = { gesture, at: now }
    // A click or swipe acts on what the wearer sees: until the glasses confirm the wanted view, the gesture was
    // aimed at older content and would act on the wrong target, so it is dropped. A swipe from one feed page to
    // another is the exception (PAGES): it only moves the pager.
    const paging = (gesture === 'swipe_up' || gesture === 'swipe_down') && PAGES.has(wanted.kind) && PAGES.has(shownKind)
    if (gesture !== 'double_click' && !confirmed() && !paging) {
      onLog('input_dropped', { gesture, reason: 'view_unconfirmed' })
      return
    }
    onLog('input', { gesture })
    // Review rule: the root page ends on a double click, handing the exit to the foreground layer.
    if (gesture === 'double_click') void sdk.shutDownPageContainer(1)
    for (const fn of [...listeners]) fn(gesture)
  })

  return {
    show(view: View): void {
      wanted = { body: view.body || BLANK, footer: view.footer || BLANK, kind: view.kind }
      void pump()
    },
    onInput(fn: (gesture: Gesture) => void): () => void {
      listeners.add(fn)
      return () => {
        listeners.delete(fn)
      }
    },
  }
}

/** Server URL and session: `?server=` and `?session=` on the plugin's URL, else what the bridge stored, else defaults. */
export async function readConfig(
  sdk: Pick<EvenAppBridge, 'getLocalStorage'>,
  search: string = typeof location === 'undefined' ? '' : location.search,
): Promise<{ server: string; session: string }> {
  const query = new URLSearchParams(search)
  const stored = async (key: string): Promise<string> => {
    try {
      return (await sdk.getLocalStorage(key)) || ''
    } catch {
      return ''
    }
  }
  const server = query.get('server') || (await stored(SERVER_KEY)) || DEFAULT_SERVER
  const session = query.get('session') || (await stored(SESSION_KEY)) || 'latest'
  return { server, session }
}

async function main(): Promise<void> {
  const sdk = await waitForEvenAppBridge()
  const bridge = await glassesBridge(sdk)
  const { server, session } = await readConfig(sdk)
  log('start', { server, session })
  const lens = startLens(bridge, { server, session, log })
  addEventListener('pagehide', () => {
    void lens.stop()
  })
}

// Only in the plugin's page: the check imports nothing from here.
if (typeof document !== 'undefined') {
  main().catch((error) => {
    console.error('[familiar-lens] failed to start', error)
    const app = document.getElementById('app')
    if (app) app.textContent = `Familiar Lens could not start: ${String(error)}`
  })
}
