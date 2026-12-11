"""`familiar replay`: stream a clip to a server the way a phone would (PROTOCOL.md, "CLI" and "WebSocket").

The clip is decoded to 16 kHz mono s16le. A capture clock runs over the clip at `speed`; audio that exists by the
clock is sent as frames headed by their sample index. Outages sever the socket and reattach with `resume`; the
server's `next_sample` says what to send again. Spans the clip skips (before consent, between pause and resume)
are not part of the stream, so stream sample indices stay contiguous.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import os
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

RATE = 16000
FRAME = RATE // 2             # samples per frame (half a second)
TICK = 0.5                    # clip seconds between ticks
WINDOW = 30 * RATE            # most unacknowledged samples in flight
STALL_LIMIT = 60.0            # wall seconds without an ack before giving up
STOP_WAIT = 180.0             # wall seconds for `stopped`: the server finalizes after a model request in
                              # flight at stop, waiting up to its FINISH_TIMEOUT for it
REFUSALS = {"realm_required", "realm_invalid", "canon_refused"}
DEFAULT_SPEED = 20.0


class Refused(Exception):
    """A rule held at the server (no realm, private canon in a company session, ...): exit code 2."""


class Failed(Exception):
    """The replay could not finish: exit code 1."""


def decode_clip(path: str) -> bytes:
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path), "-f", "s16le", "-acodec", "pcm_s16le",
           "-ac", "1", "-ar", str(RATE), "-"]
    try:
        cp = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError:
        raise Failed("ffmpeg is not installed") from None
    if cp.returncode != 0:
        raise Failed(f"ffmpeg could not decode {path}: {cp.stderr.decode(errors='replace')[-300:]}")
    return cp.stdout


def parse_drop(value) -> float:
    """`10%` or `10` (percent) or `0.1` (fraction) -> share of the stream's duration."""
    if value in (None, "", 0):
        return 0.0
    text = str(value).strip()
    share = float(text[:-1]) / 100 if text.endswith("%") else float(text)
    if not text.endswith("%") and share > 1:
        share /= 100
    return min(max(share, 0.0), 0.9)


def local_now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


@dataclass
class Plan:
    """The clip timeline: which spans are kept, and what happens at which clip second."""
    duration: float
    skipped: list[tuple[float, float]]
    outages: list[tuple[float, float]]
    consent_at: float | None
    pause_at: float | None
    resume_at: float | None
    end: float

    def stream_samples(self, t: float) -> int:
        """Streamed samples before clip second `t`, in the integer sample bounds `stream` cuts at."""
        n = round(min(t, self.end) * RATE)
        gone = sum(max(0, min(round(b * RATE), n) - round(a * RATE)) for a, b in self.skipped)
        return max(0, n - gone)

    def stream(self, pcm: bytes) -> bytes:
        """The clip's samples that are streamed: everything up to `end` except the skipped spans."""
        cuts = sorted(self.skipped)
        out, at = [], 0.0
        for a, b in cuts:
            if a > at:
                out.append(pcm[round(at * RATE) * 2:round(a * RATE) * 2])
            at = max(at, b)
        if self.end > at:
            out.append(pcm[round(at * RATE) * 2:round(self.end * RATE) * 2])
        return b"".join(out)

    def times(self) -> list[float]:
        grid = {round(i * TICK, 6) for i in range(int(self.end / TICK) + 1)}
        special = {self.end}
        for a, b in self.outages:
            special |= {a, b}
        for t in (self.consent_at, self.pause_at, self.resume_at):
            if t is not None:
                special.add(t)
        return sorted(t for t in grid | special if 0 <= t <= self.end)


def make_plan(duration: float, *, drop: float, consent_at, pause_at, resume_at, stop_after) -> Plan:
    end = min(duration, stop_after) if stop_after else duration
    skipped: list[tuple[float, float]] = []
    if consent_at is not None and float(consent_at) > 0:
        skipped.append((0.0, float(consent_at)))
    if pause_at is not None:
        skipped.append((float(pause_at), float(resume_at) if resume_at is not None else end))
    outages: list[tuple[float, float]] = []
    if drop > 0 and end >= 2:
        n = 1 if end < 20 else min(20, max(3, int(end // 60)))
        each = drop * end / n
        for i in range(n):
            centre = (i + 0.5) * end / n
            start = max(TICK, centre - each / 2)
            outages.append((round(start, 3), round(min(end - TICK, start + each), 3)))
    merged: list[tuple[float, float]] = []
    for a, b in sorted(skipped):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        elif b > a:
            merged.append((a, b))
    skipped = merged
    return Plan(duration, skipped, outages,
                float(consent_at) if consent_at is not None else None,
                float(pause_at) if pause_at is not None else None,
                float(resume_at) if resume_at is not None else None, end)


@dataclass
class Replayer:
    url: str
    pcm: bytes
    plan: Plan
    start: dict
    speed: float
    log: object = sys.stderr
    http: object = None
    ws: object = None
    reader: asyncio.Task | None = None
    session_id: str | None = None
    sent: int = 0
    acked: int = 0
    reconnects: int = 0
    samples_sent: int = 0
    connected: bool = False
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    outbox: list[tuple[int, dict]] = field(default_factory=list)
    last_ack_at: float = field(default_factory=time.monotonic)
    started_local: str = ""
    t0: float = 0.0
    # A pause pressed elsewhere (the panel): while `out` nothing is sent, and the capture span it covered is
    # dropped from `pcm` at AI in, so the wire indices stay contiguous. `removed` counts the dropped samples.
    out: bool = False
    out_n: int = 0
    removed: int = 0
    gen: int = 0
    server_out: bool = False
    own_out: int = 0
    own_pause: bool = False
    blocked: bool = False                                 # the server refused audio (no consent yet)
    stop_sent: bool = False                               # our `stop` went out: a `stopped` after it is the answer
    early_stop: bool = False                              # `stopped` arrived with permitted audio still unstored
    # The capture clock and the pacing sleep, time.monotonic and asyncio.sleep in use; a test gives both a virtual
    # clock, so where the clip stands at a pause is decided by the test and never by how loaded the machine is.
    clock: object = time.monotonic
    sleep: object = asyncio.sleep

    # --- connection -----------------------------------------------------------------------------------------

    async def open(self, message: dict) -> dict:
        import aiohttp
        if self.http is None:
            self.http = aiohttp.ClientSession()
        self.ws = await self.http.ws_connect(self.url, heartbeat=20)
        await self.ws.send_str(json.dumps(message))
        want = "resumed" if message["type"] == "resume" else "started"
        while True:
            msg = await self.ws.receive(timeout=30)
            if msg.type != aiohttp.WSMsgType.TEXT:
                raise Failed(f"socket closed before `{want}`")
            data = json.loads(msg.data)
            if data.get("type") == "error":
                if data.get("code") in REFUSALS:
                    raise Refused(f"{data['code']}: {data.get('message', '')}")
                raise Failed(f"{data.get('code')}: {data.get('message', '')}")
            if data.get("type") == want:
                self.connected = True
                self.reader = asyncio.create_task(self.read())
                return data

    async def read(self) -> None:
        import aiohttp
        try:
            async for msg in self.ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue
                data = json.loads(msg.data)
                kind = data.get("type")
                if kind == "ack":
                    self.acked = max(self.acked, int(data["samples"]))
                    self.last_ack_at = time.monotonic()
                elif kind == "need":
                    self.sent = int(data["from_sample"])
                elif kind == "status":
                    self.on_status(data)
                elif kind == "stopped":
                    # Without our own stop, a finished session is only success if every permitted sample is on
                    # disk; a server that finalized while this producer was away (a restart) leaves a gap.
                    if not self.stop_sent and self.acked < self.permitted():
                        self.early_stop = True
                    self.stopped.set()
                elif kind == "error" and data.get("code") == "consent_required":
                    self.blocked = True
                elif kind == "error":
                    print(f"server error {data.get('code')}: {data.get('message')}", file=self.log)
        finally:
            self.connected = False

    def on_status(self, data: dict) -> None:
        """Follow the server's AI out state; a pause this replay did not send is a remote one (the panel's)."""
        out = bool(data.get("ai_out"))
        if out == self.server_out:
            return
        self.server_out = out
        if out:
            if self.own_out > 0:
                self.own_out -= 1
                self.own_pause = True
                return
            self.out = True
            self.out_n = int(data.get("samples", self.acked))
            print(f"AI out from the server at sample {self.out_n}; holding audio", file=self.log)
        elif self.own_pause:
            self.own_pause = False
        elif self.out:
            self.resume_remote()

    def resume_remote(self) -> None:
        """AI in after a remote pause: drop the audio captured while out and continue at the accepted index."""
        have = len(self.pcm) // 2
        n = min(self.out_n, have)
        clock = (self.clock() - self.t0) * self.speed
        cap = max(n, min(self.plan.stream_samples(clock) - self.removed, have))
        if cap > n:
            self.pcm = self.pcm[:n * 2] + self.pcm[cap * 2:]
            self.removed += cap - n
        self.sent = self.acked = n
        self.gen += 1
        self.out = False
        print(f"AI in; dropped {(cap - n) / RATE:.1f} s captured while out, resuming at sample {n}", file=self.log)

    async def drop(self) -> None:
        self.connected = False
        if self.reader:
            self.reader.cancel()
        with contextlib.suppress(Exception):
            await self.ws.close()

    async def reconnect(self) -> None:
        delay = 0.2
        for _ in range(12):
            try:
                data = await self.open({"type": "resume", "session_id": self.session_id})
                self.sent = int(data["next_sample"])
                self.acked = max(self.acked, self.sent)
                self.reconnects += 1
                print(f"reconnected, resuming at sample {self.sent}", file=self.log)
                return
            except (Refused, Failed):
                raise
            except Exception:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 3)
        raise Failed("could not reattach to the session after twelve tries")

    # --- sending --------------------------------------------------------------------------------------------

    def permitted(self) -> int:
        """The samples the server should hold once the whole clip is streamed (cut spans excluded)."""
        return min(self.plan.stream_samples(self.plan.end) - self.removed, len(self.pcm) // 2)

    def check_early_stop(self) -> None:
        if self.early_stop:
            raise Failed(f"the session was finalized with {self.acked} of {self.permitted()} samples stored")

    def due(self, captured: int) -> bool:
        """The next control message may go: its audio is sent (or, while out, captured and discarded)."""
        pos, message = self.outbox[0]
        if max(self.sent + self.removed, captured if self.out else 0) < pos:
            return False
        if message["type"] == "stop" and not self.out and not self.blocked:
            return self.acked >= len(self.pcm) // 2         # every stored sample is on disk before the stop
        return True

    async def send_control(self) -> bool:
        _, message = self.outbox[0]
        if message["type"] == "ai_out":
            self.own_out += 1
        elif message["type"] == "consent":
            self.blocked = False
        try:
            await self.ws.send_str(json.dumps(message))
        except Exception:
            if message["type"] == "ai_out":
                self.own_out -= 1
            self.connected = False
            return False
        self.outbox.pop(0)
        if message["type"] == "stop":
            self.stop_sent = True
        return True

    async def pump(self, ct: float) -> None:
        """Send the audio captured by clip time `ct` and the control messages at their sample boundaries.

        A control message goes out after exactly the audio before its position and before any later audio, so a
        consent or AI in is never behind a backlog the server would discard."""
        captured = self.plan.stream_samples(ct)
        self.check_early_stop()
        while self.connected:
            while self.outbox and self.connected and self.due(captured):
                if not await self.send_control():
                    return
            target = min(captured - self.removed, len(self.pcm) // 2)
            if self.outbox:
                target = min(target, max(self.sent, self.outbox[0][0] - self.removed))
            if self.out or self.sent >= target:
                return
            if self.sent - self.acked >= WINDOW:
                if time.monotonic() - self.last_ack_at > STALL_LIMIT:
                    raise Failed("the server stopped acknowledging audio")
                await asyncio.sleep(0.02)
                continue
            n = min(FRAME, target - self.sent)
            chunk = self.pcm[self.sent * 2:(self.sent + n) * 2]
            gen = self.gen
            try:
                await self.ws.send_bytes(struct.pack(">Q", self.sent) + chunk)
            except Exception:
                self.connected = False
                return
            if gen == self.gen:                           # no AI in rewound the stream while the frame was sent
                self.sent += n
                self.samples_sent += n
            await asyncio.sleep(0)

    def queue(self, ct: float, message: dict) -> None:
        self.outbox.append((min(self.plan.stream_samples(ct), len(self.pcm) // 2 + self.removed), message))

    # --- the run --------------------------------------------------------------------------------------------

    async def run(self) -> dict:
        plan = self.plan
        outage_ends = {b: a for a, b in plan.outages}
        outage_starts = {a for a, _ in plan.outages}
        t0 = self.clock()
        next_report = 0.0
        try:
            data = await self.open(self.start)
            self.session_id = data["session_id"]
            self.sent = int(data.get("next_sample", 0))
            self.started_local = local_now()
            t0 = self.t0 = self.clock()
            for ct in plan.times():
                wait = t0 + ct / self.speed - self.clock()
                if wait > 0:
                    await self.sleep(wait)
                if ct in outage_starts and self.connected:
                    await self.pump(ct)
                    print(f"outage at clip {ct:.1f} s", file=self.log)
                    await self.drop()
                if ct in outage_ends or (not self.connected and not self._in_outage(ct)):
                    if not self.connected:
                        await self.reconnect()
                if ct == plan.consent_at:
                    self.queue(ct, {"type": "consent", "note": "replay: everyone present agreed"})
                if ct == plan.pause_at:
                    self.queue(ct, {"type": "ai_out"})
                if ct == plan.resume_at:
                    self.queue(ct, {"type": "ai_in"})
                await self.pump(ct)
                if ct >= next_report:
                    print(f"clip {ct:6.1f} s  sent {self.sent / RATE:6.1f} s  acked {self.acked / RATE:6.1f} s",
                          file=self.log)
                    next_report = ct + 10
            await self.finish()
        finally:
            await self.close()
        return {"session_id": self.session_id, "session_dir": find_session_dir(self.session_id, self.started_local),
                "reconnects": self.reconnects, "samples_sent": self.samples_sent}

    def _in_outage(self, ct: float) -> bool:
        return any(a <= ct < b for a, b in self.plan.outages)

    async def finish(self) -> None:
        total = self.permitted()
        self.queue(self.plan.end, {"type": "stop"})
        deadline = time.monotonic() + STOP_WAIT
        while not self.stopped.is_set():
            self.check_early_stop()
            if time.monotonic() > deadline:
                raise Failed(f"the session did not stop within {STOP_WAIT:.0f} s")
            if not self.connected:
                await self.reconnect()
            await self.pump(self.plan.end)
            await asyncio.sleep(0.05)
        self.check_early_stop()
        print(f"stopped; {total / RATE:.1f} s of audio streamed", file=self.log)

    async def close(self) -> None:
        if self.reader:
            self.reader.cancel()
        if self.ws is not None:
            with contextlib.suppress(Exception):
                await self.ws.close()
        if self.http is not None:
            await self.http.close()


def find_session_dir(session_id: str | None, local_iso: str) -> str | None:
    """The session folder when the server shares this machine's FAMILIAR_HOME; else None."""
    if not session_id:
        return None
    home = Path(os.environ.get("FAMILIAR_HOME", "~/.familiar")).expanduser()
    for realm in ("personal", "company"):
        for p in (home / realm / "sessions").glob(f"*/{session_id}"):
            return str(p)
    return None


def replay_main(args) -> int:
    get = lambda name, default=None: getattr(args, name, default)  # noqa: E731
    speed = 1.0 if get("realtime") else float(get("speed") or DEFAULT_SPEED)
    try:
        pcm = decode_clip(get("clip"))
        duration = len(pcm) / 2 / RATE
        plan = make_plan(duration, drop=parse_drop(get("drop")), consent_at=get("consent_at"),
                         pause_at=get("pause_at"), resume_at=get("resume_at"), stop_after=get("stop_after"))
        start = {"type": "start", "agent": get("agent") or "gregorovich", "canon": get("canon") or "private",
                 "input": get("input") or "file", "sample_rate": RATE}
        if get("realm"):
            start["realm"] = get("realm")
        if get("mode"):
            start["mode"] = get("mode")
        replayer = Replayer(get("server"), plan.stream(pcm), plan, start, speed)
        result = asyncio.run(replayer.run())
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except Failed as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result), flush=True)
    return 0
