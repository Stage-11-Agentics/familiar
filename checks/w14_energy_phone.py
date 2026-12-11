"""W14 Energy on the phone: the room's energy in Tech, his more or less, and the switch (Atin's idea 17, seat W14
Energy; on 0.7 the energy line shows inside Tech only).

One personal session (autostart) against a scripted WebSocket server of the check's own (`EnergyServer`; no
`familiar serve`, no model): it plays the server's side of one producer session as far as this needs (`started`,
`status`, `ack`, `need`, `resumed`, `stopped`) and the w14 messages. Its `status` carries `energy` (`on` unless the
`start` said false, then as switched). READING_DELAY_S after `started` it sends the reading FIRST (`en3`: level 7,
lively, by claude-haiku-5-5, raw 6, offset +1, $0.0012, emitted then) and right after it OLDER (`en2`, emitted
OLDER_AGE_S earlier), which must not replace it. `energy_feedback` is answered as the server answers it: its
`energy_feedback` event carrying the same `ref` (the same event again for a repeated ref, recorded once), or an `error`
`unknown_id` with the ref for a reading it never sent. `energy_switch` is answered by its `energy_switch` event when it
changes the setting, then a `status`; switched back on, the server sends SECOND (`en4`: level 3, calm, raw 2, $0.0009)
READING_DELAY_S later. Then:

1. the app's `start` carried `energy` true, a JSON boolean (the stored setting, on by default);
2. in Tech (`tech.open`), `energy.reading` reads `ENERGY 7 · LIVELY` with value 7 (the older en2 changed nothing),
   `energy.less` and `energy.more` are enabled and `off`, `setting.energy.on` reads `on` and `.off` `off`, and
   `tech.energy` is labelled `by claude-haiku-5-5 · raw 6 · offset +1.0 · $0.0012`, value `on`;
3. MORE sends exactly one `energy_feedback`, `id` en3, `feedback` more, a `ref` of 1 to 64 of [A-Za-z0-9_-], within
   FEEDBACK_S of the tap, and never again once the server answered it (the UI test waits RESEND_WAIT_S, past the app's
   5 s answer wait, before its next tap); after it `energy.more` reads `on`, `energy.less` `off`, and neither key is
   enabled;
4. OFF (`setting.energy.off`) sends exactly one `energy_switch` with `on` false, a JSON boolean, within FEEDBACK_S of
   the tap; then the line reads `ENERGY · —` with an empty value, both keys `off` and not enabled,
   `setting.energy.off` `on`, `setting.energy.on` `off`, and `tech.energy`'s value is `off`;
5. ON sends exactly one `energy_switch` with `on` true, after the off; the second reading then reads
   `ENERGY 3 · CALM` with value 3, both keys enabled and `off` again, `setting.energy.on` `on`, and `tech.energy`
   `by claude-haiku-5-5 · raw 2 · offset +1.0 · $0.0009`, value `on`;
6. End reaches the server: the app sends `stop` (the UI test's End waits for its `stopped`).

Run: `checks/on_atlas.sh w14_energy_phone.py` or `uv run --frozen python checks/w14_energy_phone.py` on Atlas.
Budget: about 60 s plus the build (cold on every on_atlas.sh run).
"""
import asyncio
import contextlib
import json
import re
import socket
import struct
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, local, ts
from lib import fail, passed, write_wav

CHECK = "w14_energy_phone.py"
CLIP_S = 90.0                   # a tone: the room is scripted, and the file plays once while the session runs
SESSION_ID = "20261204-103100-e14e14"
MODEL = "claude-haiku-5-5"
READING_DELAY_S = 1.0
OLDER_AGE_S = 300.0
FEEDBACK_S = 3.0                # a tap's message reaches the server within this
RESEND_WAIT_S = 7.0             # the UI test's wait after MORE: past the app's 5 s answer wait
REF = re.compile(r"[A-Za-z0-9_-]{1,64}")
FIRST = {"id": "en3", "level": 7, "word": "lively", "by": MODEL, "raw_level": 6.0, "offset": 1.0, "audio_end": 540.2,
         "window_s": 180.0, "spend_usd": 0.0012}
OLDER = {"id": "en2", "level": 2, "word": "hushed", "by": MODEL, "raw_level": 1.0, "offset": 1.0, "audio_end": 360.1,
         "window_s": 180.0, "spend_usd": 0.0011}
SECOND = {"id": "en4", "level": 3, "word": "calm", "by": MODEL, "raw_level": 2.0, "offset": 1.0, "audio_end": 900.4,
          "window_s": 180.0, "spend_usd": 0.0009}
FIRST_LABEL = "ENERGY 7 · LIVELY"
SECOND_LABEL = "ENERGY 3 · CALM"
NONE_LABEL = "ENERGY · —"
FIRST_DETAIL = f"by {MODEL} · raw 6 · offset +1.0 · $0.0012"
SECOND_DETAIL = f"by {MODEL} · raw 2 · offset +1.0 · $0.0009"
# What each field of a UI look is, for the verdicts' words.
NAMES = {"reading": "`energy.reading` label", "level": "`energy.reading` value", "less": "`energy.less`",
         "more": "`energy.more`", "less_enabled": "`energy.less` enabled", "more_enabled": "`energy.more` enabled",
         "setting_on": "`setting.energy.on`", "setting_off": "`setting.energy.off`", "detail": "`tech.energy` label",
         "state": "`tech.energy` value"}


class EnergyServer:
    """A WebSocket server on 127.0.0.1 playing the server's side of one phone session, scripted as the module docstring
    says. `got` holds (unix time, message) for every text frame the app sent, in order; `sent` the same for every
    message it sent but `ack` and `need`; `samples` the audio it took; `missed` what it could not send."""

    def __init__(self) -> None:
        self.got: list[tuple[float, dict]] = []
        self.sent: list[tuple[float, dict]] = []
        self.missed: list[str] = []
        self.samples = 0
        self.connections = 0
        self.energy = "on"
        self.mode = "casual"
        self.input = "unknown"
        self.shown: set[str] = set()
        self.history: list[dict] = []       # the readings sent, in order
        self.answers: dict[str, dict] = {}  # reading id -> its energy_feedback event
        self.by_ref: dict[str, dict] = {}
        self.port = 0
        self._events = 0
        self._first_due = True
        self._second_due = True
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._runner = None
        self._tasks: set[asyncio.Task] = set()
        self._open: set = set()

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def __enter__(self) -> "EnergyServer":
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
        app.router.add_get("/ws", self._session)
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

    async def _session(self, request):
        import aiohttp
        from aiohttp import web

        ws = web.WebSocketResponse(max_msg_size=8 * 1024 * 1024)
        await ws.prepare(request)
        self.connections += 1
        self._open.add(ws)
        lock = asyncio.Lock()             # one writer at a time on the app's socket: the answers and the readings
        try:
            async for m in ws:
                if m.type == aiohttp.WSMsgType.TEXT:
                    await self._text(ws, lock, m.data)
                elif m.type == aiohttp.WSMsgType.BINARY:
                    await self._audio(ws, lock, m.data)
        finally:
            self._open.discard(ws)
        return ws

    async def _text(self, ws, lock: asyncio.Lock, data: str) -> None:
        try:
            msg = json.loads(data)
        except ValueError:
            self.missed.append(f"a text frame from the app that is not JSON: {data[:80]!r}")
            return
        if not isinstance(msg, dict):
            return
        self.got.append((time.time(), msg))
        kind = msg.get("type")
        if kind == "start":
            if msg.get("energy") is False:
                self.energy = "off"
            self.mode = str(msg.get("mode") or "talk")
            self.input = str(msg.get("input") or "unknown")
            await self._send(ws, lock, {"type": "started", "session_id": SESSION_ID, "realm": msg.get("realm"),
                                        "agent": msg.get("agent") or "gregorovich", "canon": "private",
                                        "mode": self.mode, "next_sample": self.samples})
            await self._catch_up(ws, lock)
            await self._send(ws, lock, self._status())
            if self._first_due:
                self._first_due = False
                self._spawn(self._first(ws, lock))
        elif kind == "resume":
            await self._send(ws, lock, {"type": "resumed", "session_id": SESSION_ID, "next_sample": self.samples,
                                        "paused_spans": []})
            await self._catch_up(ws, lock)
            await self._send(ws, lock, self._status())
        elif kind == "energy_feedback":
            await self._feedback(ws, lock, msg)
        elif kind == "energy_switch":
            await self._switch(ws, lock, msg)
        elif kind == "stop":
            await self._send(ws, lock, {"type": "stopped", "session_id": SESSION_ID})

    async def _audio(self, ws, lock: asyncio.Lock, data: bytes) -> None:
        """Audio is taken only at `next_sample`, as the server takes it, and acknowledged at once."""
        if len(data) < 8:
            return
        first = struct.unpack(">Q", data[:8])[0]
        if first > self.samples:
            await self._send(ws, lock, {"type": "need", "from_sample": self.samples}, keep=False)
            return
        self.samples = max(self.samples, first + (len(data) - 8) // 2)
        await self._send(ws, lock, {"type": "ack", "samples": self.samples}, keep=False)

    def _status(self) -> dict:
        return {"type": "status", "session_id": SESSION_ID, "realm": "personal", "agent": "gregorovich",
                "canon": "private", "mode": self.mode, "input": self.input, "ai_out": False, "spend_usd": 0.0,
                "samples": self.samples, "consent": None, "energy": self.energy}

    def _event(self, kind: str, **detail) -> dict:
        self._events += 1
        return {"type": "event", "id": f"e-w14-{self._events}", "kind": kind, "at": local(time.time()), **detail}

    async def _feedback(self, ws, lock: asyncio.Lock, msg: dict) -> None:
        rid, feedback, ref = msg.get("id"), msg.get("feedback"), msg.get("ref")
        good_ref = ref is None or (isinstance(ref, str) and REF.fullmatch(ref) is not None)
        if not isinstance(rid, str) or feedback not in ("more", "less", "right") or not good_ref:
            await self._send(ws, lock, {"type": "error", "code": "bad_message",
                                        "message": "`energy_feedback` needs an id, a feedback and an optional ref",
                                        **({"ref": ref} if isinstance(ref, str) and good_ref else {})})
            return
        if ref is not None and ref in self.by_ref:
            await self._send(ws, lock, self.by_ref[ref])
            return
        if rid not in self.shown:
            await self._send(ws, lock, {"type": "error", "code": "unknown_id",
                                        "message": f"no energy reading {rid!r} was sent in this session",
                                        **({"ref": ref} if ref is not None else {})})
            return
        event = self._event("energy_feedback", reading_id=rid, feedback=feedback,
                            **({"ref": ref} if ref is not None else {}))
        if ref is not None:
            self.by_ref[ref] = event
        self.answers[rid] = event
        await self._send(ws, lock, event)

    async def _catch_up(self, ws, lock: asyncio.Lock) -> None:
        """What the server's `catch_up` (familiar/server.py) sends a returning producer before its status: the newest
        reading and his answer to it, nothing older."""
        if not self.history:
            return
        newest = max(self.history, key=lambda m: m["emitted_at"])
        await self._send(ws, lock, newest)
        if newest["id"] in self.answers:
            await self._send(ws, lock, self.answers[newest["id"]])

    async def _switch(self, ws, lock: asyncio.Lock, msg: dict) -> None:
        on = msg.get("on")
        if not isinstance(on, bool):
            await self._send(ws, lock, {"type": "error", "code": "bad_message",
                                        "message": "`energy_switch` needs `on`: true or false"})
            return
        state = "on" if on else "off"
        if state != self.energy:
            self.energy = state
            await self._send(ws, lock, self._event("energy_switch", on=on))
        await self._send(ws, lock, self._status())
        if on and self._second_due:
            self._second_due = False
            self._spawn(self._later(ws, lock, SECOND))

    async def _first(self, ws, lock: asyncio.Lock) -> None:
        await asyncio.sleep(READING_DELAY_S)
        await self._reading(ws, lock, FIRST, age=0.0)
        await self._reading(ws, lock, OLDER, age=OLDER_AGE_S)

    async def _later(self, ws, lock: asyncio.Lock, fields: dict) -> None:
        await asyncio.sleep(READING_DELAY_S)
        await self._reading(ws, lock, fields, age=0.0)

    async def _reading(self, ws, lock: asyncio.Lock, fields: dict, age: float) -> None:
        msg = {"type": "energy", **fields, "emitted_at": local(time.time() - age)}
        self.shown.add(fields["id"])
        self.history.append(msg)
        await self._send(ws, lock, msg)

    async def _send(self, ws, lock: asyncio.Lock, msg: dict, keep: bool = True) -> None:
        async with lock:
            if ws.closed:
                self.missed.append(f"the app's socket was closed before {msg.get('type')} {msg.get('id', '')}")
                return
            await ws.send_str(json.dumps(msg))
            if keep:
                self.sent.append((time.time(), msg))

    def of(self, type_: str) -> list[tuple[float, dict]]:
        """Every message of `type_` the app sent, with when it arrived."""
        return [(t, m) for t, m in self.got if m.get("type") == type_]

    def when(self, type_: str, **match) -> float | None:
        """When this server first sent a message of `type_` matching `match`."""
        for t, m in self.sent:
            if m.get("type") == type_ and all(m.get(k) == v for k, v in match.items()):
                return t
        return None


def compare(what: str, look: dict, want: dict) -> None:
    wrong = [f"{NAMES[k]} {look.get(k)!r} (want {v!r})" for k, v in want.items() if look.get(k) != v]
    if wrong:
        fail(f"{what}: {'; '.join(wrong)}")


def within(what: str, at: float, tap: dict) -> None:
    """`at` falls between the tap's start and FEEDBACK_S after its end."""
    if not ts(tap["start"]) - 0.05 <= at <= ts(tap["end"]) + FEEDBACK_S:
        fail(f"{what} reached the server at {local(at)}; the tap on `{tap['id']}` ran {tap['start']} to {tap['end']} "
             f"(want within {FEEDBACK_S:.0f} s of it)")


def judge(ui: UiResult, srv: EnergyServer) -> str:
    starts = srv.of("start")
    if not starts:
        fail(f"the app never sent `start` ({srv.connections} connections)")
    if starts[0][1].get("energy") is not True:
        fail(f"the app's `start` carried energy {starts[0][1].get('energy')!r}; want true, a JSON boolean (the stored "
             "setting, on by default and after FAMILIAR_RESET)")
    if srv.when("energy", id=OLDER["id"]) is None:
        fail(f"the check's server never sent the readings ({srv.missed or 'no start reached it'})")

    # 2. The reading in Tech; the older one sent after it changed nothing.
    first = ui.need("reading", "the first reading in Tech")
    compare("in Tech with en3 shown and the older en2 sent after it", first,
            {"reading": FIRST_LABEL, "level": "7", "less": "off", "more": "off", "less_enabled": True,
             "more_enabled": True, "setting_on": "on", "setting_off": "off", "detail": FIRST_DETAIL, "state": "on"})

    # 3. MORE: one feedback, answered, never again; the keys latched.
    feedbacks = srv.of("energy_feedback")
    if len(feedbacks) != 1:
        fail(f"the app sent {len(feedbacks)} `energy_feedback` messages for one tap on MORE (want exactly one, never "
             f"sent again once answered): {[m for _, m in feedbacks]}")
    at, msg = feedbacks[0]
    ref = msg.get("ref")
    if msg.get("id") != FIRST["id"] or msg.get("feedback") != "more" or not isinstance(ref, str) \
            or REF.fullmatch(ref) is None:
        fail(f"the app's `energy_feedback` was {msg}; want id {FIRST['id']}, feedback more and a ref of 1 to 64 of "
             "[A-Za-z0-9_-]")
    within("the `energy_feedback`", at, ui.need("more", "the tap on MORE"))
    answered = srv.when("event", kind="energy_feedback", ref=ref)
    if answered is None:
        fail(f"the check's server never answered the `energy_feedback` ({srv.missed})")
    off_tap = ui.need("off", "the tap on OFF")
    if ts(off_tap["start"]) - answered < 5.0:
        fail(f"the tap on OFF came {ts(off_tap['start']) - answered:.1f} s after the feedback was answered; a resend "
             "could not be judged (want at least the app's 5 s answer wait)")
    compare("after MORE", ui.need("answered", "the keys after MORE"),
            {"reading": FIRST_LABEL, "more": "on", "less": "off", "more_enabled": False, "less_enabled": False})

    # 4. OFF: one switch, a JSON boolean; nothing to show.
    switches = srv.of("energy_switch")
    loose = [m for _, m in switches if not isinstance(m.get("on"), bool)]
    if loose:
        fail(f"`energy_switch` with `on` not a JSON boolean: {loose}")
    offs = [(t, m) for t, m in switches if m["on"] is False]
    ons = [(t, m) for t, m in switches if m["on"] is True]
    if len(offs) != 1:
        fail(f"the app sent {len(offs)} `energy_switch` off for one tap on OFF: {[m for _, m in switches]}")
    within("the `energy_switch` off", offs[0][0], off_tap)
    compare("switched off", ui.need("switched_off", "the line once switched off"),
            {"reading": NONE_LABEL, "level": "", "less": "off", "more": "off", "less_enabled": False,
             "more_enabled": False, "setting_on": "off", "setting_off": "on", "state": "off"})

    # 5. ON: one switch; the second reading opens the keys afresh.
    if len(ons) != 1 or ons[0][0] < offs[0][0]:
        fail(f"the app's `energy_switch` messages were {[m for _, m in switches]}; want one off, then one on")
    within("the `energy_switch` on", ons[0][0], ui.need("on", "the tap on ON"))
    if srv.when("energy", id=SECOND["id"]) is None:
        fail(f"the check's server never sent the second reading ({srv.missed})")
    compare("with the second reading", ui.need("second", "the second reading"),
            {"reading": SECOND_LABEL, "level": "3", "less": "off", "more": "off", "less_enabled": True,
             "more_enabled": True, "setting_on": "on", "setting_off": "off", "detail": SECOND_DETAIL, "state": "on"})

    # 6. The end.
    if not srv.of("stop"):
        fail("the app never sent `stop` after End")
    lag = at - ts(ui.need("more", "")["start"])
    return (f"en3 shown over the older en2; MORE sent once ({lag:.2f} s after the tap, ref {ref}) and answered, the "
            "keys latched; OFF and ON each one boolean `energy_switch`; en4 opened the keys afresh")


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w14-clip.wav", CLIP_S)
        steer = {"CHECK_READING_LABEL": FIRST_LABEL, "CHECK_SECOND_LABEL": SECOND_LABEL, "CHECK_OFF_LABEL": NONE_LABEL,
                 "CHECK_RESEND_WAIT": str(RESEND_WAIT_S)}
        with EnergyServer() as srv:
            ui = run.ui_test("W14EnergyCheck", "testEnergyInTech", app_env(srv.ws, clip, **steer), timeout=150)
        for t, m in srv.got:
            if m.get("type") in ("start", "resume", "energy_feedback", "energy_switch", "stop"):
                print(f"  app {local(t)[11:23]} {json.dumps(m)}")
        for t, m in srv.sent:
            print(f"  server {local(t)[11:23]} {m.get('type')} {m.get('id') or m.get('kind') or ''}".rstrip())
        if not ui.ok:
            fail(f"the UI test: {ui.why()}")
        verdict = judge(ui, srv)
        print(run.summary())
    passed(f"W14 Energy on the phone: {verdict}")


if __name__ == "__main__":
    main()
