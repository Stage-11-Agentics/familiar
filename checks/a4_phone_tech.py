"""A4 The phone shows what it hears and what the listener does.

One personal session (autostart; server `--stt script:<ref> --listener off`, so the real server never sends a
`listener` message of its own). The app's file input is a generated 40 s tone (lib's `write_wav`); the reference
transcript is five short turns from 4 s to 21 s of session time. The app reaches the server through a relay
(`ListenerRelay`) that passes every frame both ways and plays the parts main's server cannot yet. On the first `say`
the app sends (the UI test types SAY_TEXT, *(w13)* on a page of his own: CHAT on the listening page), it sends the app
alone this run of `listener` messages, each stamped `at` (local, with offset) as it goes, unknown fields included, the
offsets counted from LISTENER_LEAD_S (6 s) after the `say` (*(w13)* time for the UI test to close the page and open
Tech again from the Menu):

    +0.5 s  r1 thinking (trigger pause)
    +5 s    r1 done: card c-a4-1, calls Haiku 0.84 s $0.00012 and Opus 2.4 s $0.0031, spend $0.00322
    +6 s    r2 thinking;  +7 s r2 done: held cooldown, no calls, spend unchanged
    +8 s    r3 thinking;  +9 s r3 done: error, one call (Haiku 12.5 s $0.00009), spend $0.00331
    +10 s   r4 thinking, never done

From the first injected spend on, every `status` the server sends the app carries that spend when it is higher (a real
server's total would include it). On the app's `say` holding LINE_TEXT it sends the app the card `c-a4-say`, a line the
agent would have said (`would_say: true`; Atin, Dec 5: nothing is spoken). Every app frame about it (`react`,
`rendered`, `spoken`) is recorded and never forwarded (the server never made it). Then:

- before any line, `hearing.hint` shows (and *(w13)* the thinking mark `listener.thinking` reads `idle`, with no sheet
  over the top line and no listener message yet); once two lines have come it is gone, and the `hearing.line`
  elements are the last emitted lines (up to 2: *(w15)* the agent's line, `rules.agent`, holds the oldest slot),
  oldest first, valued with their ids and labelled with their texts, the newest the one emitted last before the look;
  after the fifth line, exactly the last two;
- *(w13)* Tech, opened from the Menu (`menu.open`, then `tech.open`), shows `tech.view` (since Dec 3, 8:35 AM in the
  Menu's sheet over the whole screen, which covers the top line: `menu.open` and the thinking mark `listener.thinking`
  are not there; the mark's `thinking` is read with the sheet closed, r4 in flight, off the record and back) with
  `tech.none` and `tech.connection` `live`;
- `tech.request.r1` reads `thinking` while r1 is in flight, then `card`, labelled
  `r1 · <HH:mm:ss of its thinking> · card c-a4-1` with ` · claude-haiku-5-5 0.84 s $0.0001` and
  ` · claude-opus-5-5 2.40 s $0.0031`, and `tech.spend` reads `0.0032`; r2 `held` (`held cooldown`), r3 `error`; at the
  end the requests are r4, r3, r2, r1 in tree order, r4 `thinking`, `listener.thinking` absent, `tech.spend`
  `0.0033`, `tech.none` gone, and a `tech.event` row starts with `listener`;
- `← MENU` then the Menu's ✕ CLOSE (`menu.back`, `drawer.close`) close the view (`menu.open` `closed`);
- the card (asked for by LINE_TEXT, typed on the page of the card in view; the page closed after SEND) comes into view
  in the feed as `card.c-a4-say`, its `.text` labelled with its text exactly, with no `proposal.` element, no SAY OUT
  LOUD (`card.c-a4-say.say`) and the top line's STOP key (`speech.stop`) not `speaking`; *(w6)*
  `feedback.c-a4-say.like` then the reason `.excellent` leave like and excellent `on`, the other positive reasons and
  dislike `off`, and no negative reason present; *(w7)* its feedback was sent once, with its reason (the relay echoes
  it as the server does), so `feedback.c-a4-say.state` reads `sent` ("Sent: Like · Excellent"), where `.dislike` then
  `.useful` (tapped past rule 8's guard) change nothing. The phone sent exactly one react on it, excellent (with a
  `ref`) `via` phone; no `spoken` for it, and its speech log holds no utterance since the launch
  (FAMILIAR_SPEECH=silent). The accept, the spoken line and its STOP are no longer proved (Atin, Dec 5: the server
  sends no `proposal` and no `speak`);
- `record.toggle` takes `record.state` and `record.toggle` to `off` together (label `Off the record`), then back to
  `on` (`On the record`); off the record the thinking mark is gone though r4 is still in flight, and it is back
  (`thinking`) on the record; the server logs one `ai_out` and one `ai_in`, after the taps.

Run: `checks/on_atlas.sh a4_phone_tech.py` or `uv run --frozen python checks/a4_phone_tech.py` on Atlas.
Budget: about 100 s plus the build (cold on every on_atlas.sh run).
"""
import asyncio
import contextlib
import datetime as dt
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, events, find_session, local, session_meta, ts
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "a4_phone_tech.py"
CLIP_S = 40.0
SAY_TEXT = "A4 listener marker 7316"
LINE_TEXT = "A4 line marker 5520"
CARD_ID = "c-a4-say"
CARD_TEXT = "Ask the panel which site they would build first."
LISTENER_LEAD_S = 6.0       # (w13) SCRIPT starts this long after the first `say`: the page closes and Tech reopens
# (w6) Each side's key, then its reasons, as the phone shows them (only the chosen side's reasons are present).
SIDES = {"like": ("like", "excellent", "right_time", "new_to_me", "right_level", "useful"),
         "dislike": ("dislike", "not_great", "wrong_time", "too_basic", "too_technical", "miss")}
SPEECH_LOG = "Library/Application Support/Familiar/speech.jsonl"
LOOK_SLACK_S = 1.0          # a line emitted this close before a look may not be on screen yet
TURNS = [
    {"start": 4.0, "end": 7.0, "text": "Morning, the room is filling up slowly."},
    {"start": 8.0, "end": 10.5, "text": "Coffee is at the back by the windows."},
    {"start": 11.5, "end": 14.0, "text": "The first talk starts at half past nine."},
    {"start": 15.0, "end": 17.5, "text": "Bring a question for the panel on storage."},
    {"start": 18.5, "end": 21.0, "text": "Lunch is at a quarter past twelve today."},
]
HAIKU = {"model": "claude-haiku-5-5", "usd": 0.00012, "latency_s": 0.84}
OPUS = {"model": "claude-opus-5-5", "usd": 0.0031, "latency_s": 2.4}
FAILED = {"model": "claude-haiku-5-5", "usd": 0.00009, "latency_s": 12.5}
# (seconds after LISTENER_LEAD_S after the app's first `say` reached the relay, the `listener` message less `type`
# and `at`)
SCRIPT: list[tuple[float, dict]] = [
    (0.5, {"id": "r1", "state": "thinking", "trigger": "pause", "x_unknown": {"ignored": [1, 2]}}),
    (5.0, {"id": "r1", "state": "done", "outcome": "card", "held": None, "card_id": "c-a4-1", "proposal_id": None,
           "calls": [HAIKU, OPUS], "spend_usd": 0.00322, "x_unknown_note": "an unknown field"}),
    (6.0, {"id": "r2", "state": "thinking", "trigger": "interval"}),
    (7.0, {"id": "r2", "state": "done", "outcome": "held", "held": "cooldown", "card_id": None, "proposal_id": None,
           "calls": [], "spend_usd": 0.00322}),
    (8.0, {"id": "r3", "state": "thinking", "trigger": "say"}),
    (9.0, {"id": "r3", "state": "done", "outcome": "error", "held": None, "card_id": None, "proposal_id": None,
           "calls": [FAILED], "spend_usd": 0.00331}),
    (10.0, {"id": "r4", "state": "thinking", "trigger": "pause"}),
]


def call_text(c: dict) -> str:
    """One call as `tech.request.<id>`'s label shows it."""
    return f"{c['model']} {c['latency_s']:.2f} s ${c['usd']:.4f}"


class ListenerRelay:
    """A WebSocket relay on 127.0.0.1 between the app and the server, playing the parts main's server cannot yet. Every
    frame passes at once both ways, except:

    - on the first app `say`, it sends the app (the server never hears of it) SCRIPT's `listener` messages at their
      offsets after LISTENER_LEAD_S, each stamped `at` as it goes; from the first carrying `spend_usd`, every
      `status` the server sends the app carries that spend when it is higher;
    - on the first app `say` holding LINE_TEXT, it sends the app the card CARD_ID, with `would_say`;
    - every app text frame whose `id` is CARD_ID (react, rendered, spoken) is recorded in `held` and never forwarded;
      *(w7)* a `react` with a `ref` (the phone's feedback) it answers with that `react` event, as the server does.

    `sent` holds (unix time, message) for every message it made up, in order; `said` (unix time, text) for each app
    `say` it passed; `rewrote` counts the statuses whose spend it raised; `missed` what it could not send."""

    def __init__(self, upstream: str):
        self.upstream = upstream
        self.sent: list[tuple[float, dict]] = []
        self.held: list[tuple[float, dict]] = []
        self.said: list[tuple[float, str]] = []
        self.missed: list[str] = []
        self.rewrote = 0
        self.connections = 0
        self.spend: float | None = None
        self.port = 0
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._runner = None
        self._tasks: set[asyncio.Task] = set()
        self._open: set = set()
        self._listener_due = True
        self._card_due = True

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def __enter__(self) -> "ListenerRelay":
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._start(), self._loop).result(15)
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(self._stop(), self._loop).result(15)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)

    async def _start(self) -> None:
        from aiohttp import web

        app = web.Application()
        app.router.add_get("/ws", self._relay)
        self._runner = web.AppRunner(app, shutdown_timeout=3.0)
        await self._runner.setup()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        await web.SockSite(self._runner, sock).start()

    async def _stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        for ws in list(self._open):
            with contextlib.suppress(Exception):
                await ws.close()
        if self._runner is not None:
            await self._runner.cleanup()

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _relay(self, request):
        import aiohttp
        from aiohttp import web

        client = web.WebSocketResponse(max_msg_size=8 * 1024 * 1024)
        await client.prepare(request)
        self.connections += 1
        lock = asyncio.Lock()             # one writer at a time on the app's socket: the pump and the injections
        self._open.add(client)
        try:
            async with aiohttp.ClientSession() as http:
                try:
                    up = await http.ws_connect(self.upstream, max_msg_size=8 * 1024 * 1024)
                except aiohttp.ClientError as e:
                    self.missed.append(f"upstream refused: {e}")
                    await client.close()
                    return client
                self._open.add(up)

                async def to_server() -> None:
                    async for m in client:
                        if m.type == aiohttp.WSMsgType.TEXT:
                            if self._from_app(m.data, client, lock):
                                await up.send_str(m.data)
                        elif m.type == aiohttp.WSMsgType.BINARY:
                            await up.send_bytes(m.data)
                    await up.close()

                async def to_app() -> None:
                    async for m in up:
                        if m.type == aiohttp.WSMsgType.TEXT:
                            async with lock:
                                await client.send_str(self._raise_spend(m.data))
                        elif m.type == aiohttp.WSMsgType.BINARY:
                            async with lock:
                                await client.send_bytes(m.data)
                    await client.close()

                await asyncio.gather(to_server(), to_app(), return_exceptions=True)
                self._open.discard(up)
        finally:
            self._open.discard(client)
        return client

    def _from_app(self, data: str, client, lock: asyncio.Lock) -> bool:
        """Notes an app text frame and starts what it triggers; False when the frame must not reach the server."""
        try:
            msg = json.loads(data)
        except ValueError:
            return True
        if not isinstance(msg, dict):
            return True
        now = time.time()
        if msg.get("id") == CARD_ID:
            self.held.append((now, msg))
            if msg.get("type") == "react" and msg.get("ref"):
                self._spawn(self._send(client, lock, {
                    "type": "event", "id": f"e-a4-react-{len(self.held)}", "kind": "react", "at": "",
                    "target_id": CARD_ID, "verdict": msg.get("verdict"), "via": msg.get("via"),
                    "ref": msg["ref"]}))
            return False
        if msg.get("type") == "say":
            text = str(msg.get("text", ""))
            self.said.append((now, text))
            if self._listener_due:
                self._listener_due = False
                self._spawn(self._listener(client, lock, now))
            elif self._card_due and LINE_TEXT in text:
                self._card_due = False
                self._spawn(self._card(client, lock))
        return True

    def _raise_spend(self, data: str) -> str:
        if self.spend is None or '"status"' not in data:
            return data
        try:
            msg = json.loads(data)
        except ValueError:
            return data
        spend = msg.get("spend_usd") if isinstance(msg, dict) and msg.get("type") == "status" else None
        if not isinstance(spend, int | float) or spend >= self.spend:
            return data
        msg["spend_usd"] = self.spend
        self.rewrote += 1
        return json.dumps(msg)

    async def _send(self, client, lock: asyncio.Lock, msg: dict) -> None:
        async with lock:
            if client.closed:
                self.missed.append(f"the app's socket was closed before {msg.get('type')} {msg.get('id')}")
                return
            if "at" in msg:
                msg["at"] = local(time.time())
            if isinstance(msg.get("spend_usd"), int | float):
                self.spend = max(self.spend or 0.0, float(msg["spend_usd"]))
            await client.send_str(json.dumps(msg))
            self.sent.append((time.time(), msg))

    async def _listener(self, client, lock: asyncio.Lock, said: float) -> None:
        for offset, fields in SCRIPT:
            await asyncio.sleep(max(0.0, said + LISTENER_LEAD_S + offset - time.time()))
            await self._send(client, lock, {"type": "listener", **fields, "at": ""})

    async def _card(self, client, lock: asyncio.Lock) -> None:
        await self._send(client, lock, {"type": "card", "id": CARD_ID, "kind": "comment", "text": CARD_TEXT,
                                        "would_say": True, "emitted_at": local(time.time())})

    def when(self, type_: str, **match) -> float | None:
        """When the relay sent the app its first made-up message of `type_` matching `match`."""
        for t, m in self.sent:
            if m.get("type") == type_ and all(m.get(k) == v for k, v in match.items()):
                return t
        return None


def norm(text: str) -> str:
    return " ".join(str(text).split())


def hms(iso: str) -> set[str]:
    """HH:mm:ss of a local time as the phone may print it: cut, or rounded up."""
    t = dt.datetime.fromisoformat(iso).astimezone()
    return {t.strftime("%H:%M:%S"), (t + dt.timedelta(seconds=1)).strftime("%H:%M:%S")}


BAND_LINES = 2   # (w15) the hearing band's line slots: the agent's line took the oldest (W12 Settings' spec)


def judge_band(what: str, look: dict, lines: list[dict]) -> list[str]:
    """The hearing band as one look saw it: the last emitted lines, up to BAND_LINES, oldest first, ending at the newest
    the phone could have had (allowing LOOK_SLACK_S before the look, and a line emitted during it)."""
    shown, labels = list(look.get("values") or []), list(look.get("labels") or [])
    ids = [m["id"] for m in lines]
    if not shown:
        fail(f"{what}: no `hearing.line` on screen at {look['start']} (the server had emitted {len(ids)} lines)")
    unknown = [i for i in shown if i not in ids]
    if unknown:
        fail(f"{what}: `hearing.line` values {shown} include {unknown}, which are not transcript ids the server "
             f"emitted ({ids})")
    k = ids.index(shown[-1])
    want = ids[max(0, k - (BAND_LINES - 1)): k + 1]
    if shown != want:
        fail(f"{what}: `hearing.line` values {shown}; want the last lines up to the newest shown, at most "
             f"{BAND_LINES}, oldest first: {want} (emitted in order: {ids})")
    start, end = ts(look["start"]), ts(look["end"])
    if ts(lines[k]["emitted_at"]) > end + 0.1:
        fail(f"{what}: shows {ids[k]}, emitted at {lines[k]['emitted_at']}, after the look ended ({look['end']})")
    due = [i for i, m in enumerate(lines) if ts(m["emitted_at"]) <= start - LOOK_SLACK_S]
    if due and k < due[-1]:
        m = lines[due[-1]]
        fail(f"{what}: the newest `hearing.line` is {ids[k]}, but {m['id']} ({m['text']!r}) was emitted at "
             f"{m['emitted_at']}, {start - ts(m['emitted_at']):.1f} s before the look")
    if len(labels) != len(shown):
        fail(f"{what}: {len(shown)} `hearing.line` values but {len(labels)} labels")
    texts = {m["id"]: m["text"] for m in lines}
    for i, label in zip(shown, labels, strict=True):
        if norm(label) != norm(texts[i]):
            fail(f"{what}: `hearing.line` {i} is labelled {label!r}; the server emitted {texts[i]!r}")
    return shown


def judge_hearing(ui: UiResult, lines: list[dict]) -> str:
    hint = ui.need("hint", "the look before any line")
    if hint.get("lines"):
        fail(f"the first look after live ({hint['at']}) already showed {hint['lines']} `hearing.line`(s); the hint "
             f"could not be judged (first line emitted {lines[0]['emitted_at'] if lines else 'never'})")
    if hint.get("hint") is not True:
        fail(f"before any transcript line (look at {hint['at']}), `hearing.hint` was absent; it shows until the first "
             "line arrives")
    if hint.get("thinking") != "idle":
        fail(f"before any listener message, with no sheet open (look at {hint['at']}), `listener.thinking` read "
             f"{hint.get('thinking')!r} (want idle)")
    look = ui.need("hearing", "the look once two lines had come")
    if len(look.get("values") or []) < 2:
        fail(f"fewer than two `hearing.line` elements appeared (saw {look.get('values')}; the server emitted "
             f"{[m['id'] for m in lines]})")
    if look.get("hint") is not False:
        fail(f"`hearing.hint` was still on screen at {look['start']}, with lines {look.get('values')} showing")
    first = judge_band("with two lines in", look, lines)
    after = ui.need("hearing_after", "the look after the last scripted line")
    before = [m for m in lines if ts(m["emitted_at"]) <= ts(after["start"]) - LOOK_SLACK_S]
    if len(before) < 4:
        fail(f"only {len(before)} lines were emitted before the last hearing look ({after['start']}); the cap of "
             f"{BAND_LINES} could not be judged")
    last = judge_band("after the last line", after, lines)
    if after.get("hint") is not False:
        fail(f"`hearing.hint` came back at {after['start']}")
    return f"hint before the first line; band {first} then {last}"


def judge_tech(ui: UiResult, relay: ListenerRelay) -> str:
    opened = ui.need("tech_opened", "the tech view's first look")
    want = {"view": True, "open": "<none>", "none": True, "connection": "live", "thinking": "<none>"}
    names = {"view": "`tech.view` present", "open": "`menu.open` (under the sheet)", "none": "`tech.none` present",
             "connection": "`tech.connection`", "thinking": "`listener.thinking` (under the sheet)"}
    wrong = [f"{names[k]} {opened.get(k)!r} (want {v!r})" for k, v in want.items() if opened.get(k) != v]
    if wrong:
        fail(f"the tech view before any listener message: {'; '.join(wrong)}")

    if not relay.said or norm(relay.said[0][1]) != norm(SAY_TEXT):
        fail(f"the app's first `say` was {relay.said[0][1] if relay.said else None!r}; the UI test typed {SAY_TEXT!r}")
    listeners = [m for _, m in relay.sent if m.get("type") == "listener"]
    if len(listeners) != len(SCRIPT):
        why = relay.missed or "the app's socket closed early"
        fail(f"the relay sent the app {len(listeners)} of {len(SCRIPT)} listener messages ({why})")

    r1 = ui.need("r1_thinking", "r1 in flight")
    if r1.get("value") != "thinking" or r1.get("thinking") != "<none>":
        fail(f"while r1 was in flight, `tech.request.r1` read {r1.get('value')!r} and `listener.thinking` "
             f"{r1.get('thinking')!r} (want thinking, and the mark under Tech's sheet: <none>)")
    done = ui.need("r1_done", "r1 done")
    label = norm(done.get("label", ""))
    started = hms(listeners[0]["at"])
    if done.get("value") != "card":
        fail(f"after r1's done (card), `tech.request.r1` read {done.get('value')!r}")
    pieces = ["card c-a4-1", call_text(HAIKU), call_text(OPUS)]
    missing = [p for p in pieces if p not in label]
    if missing or not label.startswith("r1 · ") or not any(f"r1 · {h} · card" in label for h in started):
        fail(f"`tech.request.r1` is labelled {label!r}; want `r1 · {sorted(started)[0]} · card c-a4-1` and "
             f"{pieces[1:]} (missing {missing})")
    if done.get("spend") != "0.0032":
        fail(f"after r1's done (spend_usd 0.00322), `tech.spend` read {done.get('spend')!r} (want 0.0032)")
    r2 = ui.need("r2_done", "r2 done")
    if r2.get("value") != "held" or "held cooldown" not in norm(r2.get("label", "")):
        fail(f"after r2's done (held, cooldown), `tech.request.r2` read {r2.get('value')!r}, labelled "
             f"{r2.get('label')!r} (want held, a label with `held cooldown`)")
    r3 = ui.need("r3_done", "r3 done")
    if r3.get("value") != "error" or call_text(FAILED) not in norm(r3.get("label", "")):
        fail(f"after r3's done (error), `tech.request.r3` read {r3.get('value')!r}, labelled {r3.get('label')!r} "
             f"(want error, a label with {call_text(FAILED)!r})")
    end = ui.need("requests", "the look once r4 was in flight")
    checks = [("`tech.request.*` in tree order", end.get("ids"), ["r4", "r3", "r2", "r1"]),
              ("`tech.request.r4`", end.get("r4"), "thinking"),
              ("`listener.thinking` (under the sheet)", end.get("thinking"), "<none>"),
              ("`tech.spend`", end.get("spend"), "0.0033"),
              ("`tech.none` present", end.get("none"), False)]
    wrong = [f"{name} {got!r} (want {want!r})" for name, got, want in checks if got != want]
    if wrong:
        fail(f"with r4 in flight after r1 to r3: {'; '.join(wrong)}")
    if not end.get("listener_event"):
        fail(f"no `tech.event` row starting with `listener` while the listener messages came; last rows: "
             f"{end.get('events')}")
    if relay.rewrote == 0:
        fail("the relay raised the spend of no `status` after the injected spend: the server sent none while it ran")
    closed = ui.need("tech_closed", "the look after closing the tech view")
    if closed.get("view") is not False or closed.get("open") != "closed":
        fail(f"after CLOSE (`drawer.close`) on Tech, `tech.view` present {closed.get('view')!r}, `menu.open` "
             f"{closed.get('open')!r} (want False, closed)")
    lag = ts(done["at"]) - (relay.when("listener", id="r1", state="done") or 0)
    return f"r1 to r4 drawn (r1's card seen {lag:.1f} s after its done), spend 0.0032 then 0.0033"


def judge_line(ui: UiResult, relay: ListenerRelay, run: IosRun, d: Path) -> str:
    """The line the agent would have said arrives as a card with `would_say` (Atin, Dec 5: nothing is spoken)."""
    if relay.when("card", id=CARD_ID) is None:
        fail(f"the relay never sent the card: no app `say` held {LINE_TEXT!r} (says: "
             f"{[s for _, s in relay.said]}) or {relay.missed}")
    seen = ui.need("line_seen", "the card on screen")
    if not seen.get("card") or norm(seen.get("label", "")) != norm(CARD_TEXT):
        fail(f"`card.{CARD_ID}` present {seen.get('card')}, its text labelled {seen.get('label')!r}; the card's text "
             f"is {CARD_TEXT!r}")
    if seen.get("proposals") or seen.get("say") or seen.get("stop_key") == "speaking":
        fail(f"beside the card: `proposal.` elements {seen.get('proposals')}, SAY OUT LOUD {seen.get('say')}, "
             f"`speech.stop` {seen.get('stop_key')!r} (want none, none, not speaking)")
    for key, when in (("feedback_line", "after like then excellent"), ("feedback_locked", "after dislike then useful")):
        row = ui.need(key, f"the feedback keys {when}")
        values = row.get("values") or {}
        if row.get("state") != ["sent", "Sent: Like · Excellent"]:
            fail(f"{key}: `feedback.{CARD_ID}.state` read {row.get('state')}; want sent, Sent: Like · Excellent")
        other = SIDES["dislike"]
        want = {v: "on" if v in ("like", "excellent") else "off" for v in SIDES["like"]}
        want.update({other[0]: "off", **{v: "<none>" for v in other[1:]}})
        if values != want:
            fail(f"{key}: `feedback.{CARD_ID}.*` read {values}; want {want} (like then excellent, sent once; later "
                 "taps change nothing)")

    reacts = [m for _, m in relay.held if m.get("type") == "react"]
    got = [(m.get("verdict"), m.get("via")) for m in reacts]
    if got != [("excellent", "phone")] or not reacts[0].get("ref"):
        fail(f"the phone's reacts on {CARD_ID}: {reacts}; want one, excellent via phone with a ref")
    spoken = [m for _, m in relay.held if m.get("type") == "spoken"] + events(d, "spoken")
    if spoken:
        fail(f"the phone said it voiced something: {spoken}")
    path = run.sim.data_container() / SPEECH_LOG
    since = ui.at("launching")
    rows = [r for r in (read_jsonl(path) if path.exists() else []) if ts(r["started_at"]) >= since - 0.05]
    if rows:
        fail(f"the phone's speech log holds utterances since the launch: {rows}")
    return f"the line to say shown as card {CARD_ID}, feedback excellent sent once and locked, nothing spoken"


def judge_record(ui: UiResult, d: Path) -> str:
    for key, value, words in (("off_state", "off", "Off the record"), ("on_state", "on", "On the record")):
        row = ui.need(key, f"the record state after going {value}")
        if row.get("state") != value or row.get("toggle") != value or norm(row.get("label", "")) != words:
            fail(f"after the {value} tap: `record.state` {row.get('state')!r} labelled {row.get('label')!r}, "
                 f"`record.toggle` {row.get('toggle')!r} (want {value}, {words!r}, {value})")
    marks = (ui.need("off_state", "")["thinking"], ui.need("on_state", "")["thinking"])
    if marks != ("<none>", "thinking"):
        fail(f"`listener.thinking` read {marks[0]!r} off the record and {marks[1]!r} back on, with r4 in flight "
             "(want it gone while off, `thinking` again on)")
    outs, ins = events(d, "ai_out"), events(d, "ai_in")
    if len(outs) != 1 or len(ins) != 1:
        fail(f"{len(outs)} ai_out and {len(ins)} ai_in events for one off-and-on")
    off, on = ui.need("off", "the off tap"), ui.need("on", "the on tap")
    if not ts(off["start"]) <= ts(outs[0]["at"]) < ts(on["start"]) <= ts(ins[0]["at"]):
        fail(f"ai_out at {outs[0]['at']} and ai_in at {ins[0]['at']} do not follow the taps ({off['start']}, "
             f"{on['start']})")
    return "off and on the record"


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "a4-clip.wav", CLIP_S)       # a tone: the transcript is scripted
        ref = run.dir / "a4-ref.json"
        ref.write_text(json.dumps({"turns": TURNS}))
        home = run.home("personal")
        steer = {"CHECK_SAY_TEXT": SAY_TEXT, "CHECK_LINE_TEXT": LINE_TEXT, "CHECK_CARD_ID": CARD_ID,
                 "CHECK_LAST_TEXT": TURNS[-1]["text"], "CHECK_LISTENER_LEAD": str(LISTENER_LEAD_S)}
        with server(check_env(home), "--stt", f"script:{ref}", "--listener", "off", "--host", "127.0.0.1") as srv, \
                ListenerRelay(srv["ws"]) as relay:
            ui = run.ui_test("A4PhoneTech", "testHearingAndTechView", app_env(relay.ws, clip, **steer), timeout=200)
        for t, m in relay.sent:
            what = m.get("state") or m.get("kind") or ""
            print(f"  relay {local(t)[11:23]} sent {m.get('type')} {m.get('id')} {what}".rstrip())
        if not ui.ok:
            fail(f"the UI test: {ui.why()}")
        d = find_session(home)
        if d is None:
            fail("the server holds no session")
        if session_meta(d).get("realm") != "personal":
            fail(f"the autostarted session's realm is {session_meta(d).get('realm')!r}, not personal")
        if not [e for e in events(d, "say") if norm(e.get("text", "")) == norm(SAY_TEXT)]:
            fail(f"the server logged no `say` of {SAY_TEXT!r}: says {[e.get('text') for e in events(d, 'say')]}")
        lines = read_jsonl(d / "transcript.jsonl")
        hearing = judge_hearing(ui, lines)
        tech = judge_tech(ui, relay)
        line = judge_line(ui, relay, run, d)
        record = judge_record(ui, d)
        print(f"{d.name}: {hearing}; {tech}; {relay.rewrote} statuses carried the injected spend; {line}; {record}")
        print(run.summary())
    passed(f"A4 the phone shows what it hears and what the listener does: {hearing}; {tech}; {line}; {record}")


if __name__ == "__main__":
    main()
