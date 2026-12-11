"""W16 The audio keeps up on a poor cellular link.

Atin's cellular session on Dec 3 (Wi-Fi off, the phone on Tailscale's DERP relay) ran up to 77 s behind the room: the
link fell to between a fifth and a half of real time for a minute at a time, and PCM at 256 kbit/s needs all of it.
This check streams six minutes of speech from the app on a simulator through `ShapedLink`, a proxy that shapes only
this run's traffic (the app's uplink to this check's own server on 127.0.0.1), and reads every `ack` the server sends
on its way back to the phone. Phases, seconds after the app's first connection:

1. `poor`, 0 to 150 s: 300 kbit/s up, 300 ms round trip, 1% of segments lost (a lost segment comes one round trip
   and 200 ms late, and everything behind it waits: TCP keeps order).
2. `drop`, 150 to 156 s: every connection severed and new ones refused (the 6 s drop at 10:01:14).
3. `slow`, 156 to 270 s: 100 kbit/s up, 600 ms round trip, 1% lost (the session's slow stretches carried 20 to 60
   percent of 256 kbit/s).
4. `good`, 270 to 330 s: 2 Mbit/s, 300 ms round trip, nothing lost.

Lag is what the phone sees: each second, the seconds since the phone's Start (`began_at`) less the audio acked by
then. It passes when, outside the 15 s after the drop, no phase's 95th percentile lag is over 3 s; the lag is under
2 s again within 10 s of the link's return; every link was answered `codec` `opus` and the uplink carried under
64 kbit/s on average (the audio went compressed); and the server stored about all the phone recorded (by count).

`--opus off`: the server runs with FAMILIAR_OPUS off (the switch a deploy can flip in the room); 45 s on a good link
(2 Mbit/s, 300 ms): every link is answered `codec` `pcm`, the uplink carries PCM (over 200 kbit/s), the lag's 95th
percentile stays under 3 s and the server stores the audio.

`--first-hangs`: the proxy takes the app's first connection and never answers it (a connect stuck on a new cellular
path: on Dec 3 at 9:54 AM the phone's Start reached `started` 30.7 s later, under a second on Wi-Fi that morning).
30 s on a good link: the Start reaches `started` within 12 s (the app gives up a link not open in 5 s), a hello tells
the server of the link given up (`producer_link` in its log, with `tries`), and the audio goes as `opus`.

Run: `checks/on_atlas.sh w16_cellular.py [--opus off | --first-hangs]` (a phone check). Budget: about 8 minutes
(330 s of hold, the build, the simulator; the other two about 2); its deadline is raised to 780 s for that. Uses
`~/familiar-fixtures/talk.flac` (speech, so the codec's rate is honest) when it is there, else a generated tone.
"""
from __future__ import annotations

import contextlib
import json
import random
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent))
import ios as harness  # noqa: E402
from ios import IosRun, _rst, app_env, find_session, local, session_meta, ts  # noqa: E402
from lib import RATE, check_env, fail, passed, server, write_wav  # noqa: E402

CHECK = "w16_cellular.py"
HOLD_S = 330
DEADLINE_S = 780.0
SEGMENT = 1400                 # bytes per shaped segment (about one TCP segment)
QUEUE_BYTES = 64 * 1024        # the link's own buffer: past it, the phone's socket backs up
FIXTURE = Path.home() / "familiar-fixtures" / "talk.flac"
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"


class Phase:
    def __init__(self, name: str, start: float, end: float, kbps: float = 0, rtt_ms: float = 0, loss: float = 0,
                 down: bool = False):
        self.name, self.start, self.end = name, start, end
        self.rate = kbps * 1000 / 8          # bytes per second
        self.delay = rtt_ms / 2000           # one way, seconds
        self.rtt = rtt_ms / 1000
        self.loss = loss
        self.down = down


PHASES = [
    Phase("poor", 0, 150, kbps=300, rtt_ms=300, loss=0.01),
    Phase("drop", 150, 156, down=True),
    Phase("slow", 156, 270, kbps=100, rtt_ms=600, loss=0.01),
    Phase("good", 270, 10_000, kbps=2000, rtt_ms=300),
]
# --opus off: the app on a server with FAMILIAR_OPUS off sends PCM, and keeps up on a good link.
OFF_PHASES = [Phase("good", 0, 10_000, kbps=2000, rtt_ms=300)]
OFF_HOLD_S = 45
# --first-hangs: the app's first connection is taken and never answered (a connect stuck on a new cellular path); the
# Start must still reach `started` within OPEN_MAX_S (Dec 3, 9:54 AM on cellular: 30.7 s; on Wi-Fi 0.2 and 0.7 s).
HANG_HOLD_S = 30
OPEN_MAX_S = 12.0
SETTLE_AFTER_DROP_S = 15.0
P95_MAX_S = 3.0
RECOVER_S = 10.0
RECOVERED_BELOW_S = 2.0
WIRE_MAX_KBPS = 64.0


class _Conn:
    def __init__(self, client: socket.socket, upstream: socket.socket):
        self.client, self.upstream = client, upstream
        self.cut = threading.Event()
        self.closed = threading.Event()
        self.cond = threading.Condition()
        self.queued: deque[bytes] = deque()      # waiting for the link (its buffer)
        self.queued_bytes = 0
        self.flight: deque[tuple[float, bytes]] = deque()   # on the link: (deliver at, bytes), in order
        self.down: deque[tuple[float, bytes]] = deque()


class ShapedLink:
    """A TCP proxy on 127.0.0.1 between the app and the server, shaping the uplink by `phases` (seconds after the
    first connection it accepts) and delaying the downlink by the phase's one-way delay. It parses the server's
    WebSocket frames on their way to the phone and keeps every `ack` as (unix time delivered, samples), and counts
    the bytes it delivered upstream each second."""

    def __init__(self, target_port: int, phases: list[Phase], seed: int = 16, hang_first: bool = False):
        self.target = target_port
        self.phases = phases
        self.hang_first = hang_first        # the first connection is taken, read and never answered
        self._hung: list[socket.socket] = []
        self.t0: float | None = None
        self.acks: list[tuple[float, int]] = []
        self.up_bytes: list[tuple[float, int]] = []
        self.log: list[tuple[float, str]] = []
        self.rand = random.Random(seed)
        self._conns: set[_Conn] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(64)
        self._srv.settimeout(0.1)
        self.port = self._srv.getsockname()[1]
        self._threads = [threading.Thread(target=self._accept_loop, daemon=True),
                         threading.Thread(target=self._cut_loop, daemon=True)]

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def phase(self, now: float | None = None) -> Phase:
        if self.t0 is None:
            return self.phases[0]
        at = (time.time() if now is None else now) - self.t0
        return next((p for p in self.phases if p.start <= at < p.end), self.phases[-1])

    def __enter__(self) -> ShapedLink:
        for t in self._threads:
            t.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._srv.close()
        with self._lock:
            conns = list(self._conns)
        for c in conns:
            self._sever(c)
        for s in self._hung:
            with contextlib.suppress(OSError):
                s.close()
        for t in self._threads:
            t.join(3)

    def _swallow(self, c: socket.socket) -> None:
        """Reads what the phone sends on the hung connection and answers nothing, until either side closes."""
        c.settimeout(0.5)
        while not self._stop.is_set():
            try:
                if not c.recv(65536):
                    break
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                break
        self._note("the hung connection closed")

    def _note(self, text: str) -> None:
        self.log.append((time.time(), text))

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                c, _ = self._srv.accept()
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            now = time.time()
            if self.t0 is None:
                self.t0 = now
                self._note("first connection: the phase clock starts")
            if self.phase(now).down:
                self._note("refused (drop)")
                _rst(c)
                continue
            if self.hang_first and not self._hung:
                self._hung.append(c)
                self._note("hung (taken, never answered)")
                threading.Thread(target=self._swallow, args=(c,), daemon=True).start()
                continue
            try:
                u = socket.create_connection(("127.0.0.1", self.target), timeout=5)
            except OSError as e:
                self._note(f"upstream refused: {e}")
                _rst(c)
                continue
            c.setblocking(True)
            u.setblocking(True)
            conn = _Conn(c, u)
            with self._lock:
                self._conns.add(conn)
            self._note("accepted")
            for target in (self._up_read, self._up_link, self._up_deliver, self._down_read, self._down_deliver):
                threading.Thread(target=target, args=(conn,), daemon=True).start()

    def _sever(self, conn: _Conn) -> None:
        if conn.cut.is_set():
            return
        conn.cut.set()
        with conn.cond:
            conn.cond.notify_all()
        _rst(conn.client)
        _rst(conn.upstream)
        with self._lock:
            self._conns.discard(conn)

    def _end(self, conn: _Conn) -> None:
        conn.closed.set()
        with conn.cond:
            conn.cond.notify_all()
        for s in (conn.client, conn.upstream):
            with contextlib.suppress(OSError):
                s.close()
        with self._lock:
            self._conns.discard(conn)

    def _live(self, conn: _Conn) -> bool:
        return not (conn.cut.is_set() or conn.closed.is_set() or self._stop.is_set())

    # uplink: the phone's socket -> the link's buffer -> the link (rate, loss) -> delivered after the delay
    def _up_read(self, conn: _Conn) -> None:
        try:
            while self._live(conn):
                with conn.cond:
                    while conn.queued_bytes >= QUEUE_BYTES and self._live(conn):
                        conn.cond.wait(0.1)
                data = conn.client.recv(16384)
                if not data:
                    break
                with conn.cond:
                    for i in range(0, len(data), SEGMENT):
                        conn.queued.append(data[i:i + SEGMENT])
                    conn.queued_bytes += len(data)
                    conn.cond.notify_all()
        except OSError:
            pass
        if not conn.cut.is_set():
            self._end(conn)

    def _up_link(self, conn: _Conn) -> None:
        last = 0.0
        while self._live(conn):
            with conn.cond:
                while not conn.queued and self._live(conn):
                    conn.cond.wait(0.1)
                if not self._live(conn):
                    return
                seg = conn.queued[0]
            p = self.phase()
            if p.down:
                time.sleep(0.05)
                continue
            time.sleep(len(seg) / p.rate)              # the link's rate
            extra = p.rtt + 0.2 if self.rand.random() < p.loss else 0.0
            at = max(time.time() + p.delay + extra, last)    # in order: nothing passes a late segment
            last = at
            with conn.cond:
                conn.queued.popleft()
                conn.queued_bytes -= len(seg)
                conn.flight.append((at, seg))
                conn.cond.notify_all()

    def _up_deliver(self, conn: _Conn) -> None:
        try:
            while self._live(conn):
                with conn.cond:
                    while not conn.flight and self._live(conn):
                        conn.cond.wait(0.1)
                    if not self._live(conn):
                        return
                    at, seg = conn.flight[0]
                wait = at - time.time()
                if wait > 0:
                    time.sleep(wait)
                conn.upstream.sendall(seg)
                self.up_bytes.append((time.time(), len(seg)))
                with conn.cond:
                    conn.flight.popleft()
        except OSError:
            pass

    # downlink: delayed, not shaped; every server frame parsed for `ack`
    def _down_read(self, conn: _Conn) -> None:
        try:
            while self._live(conn):
                data = conn.upstream.recv(65536)
                if not data:
                    break
                at = time.time() + self.phase().delay
                with conn.cond:
                    conn.down.append((at, data))
                    conn.cond.notify_all()
        except OSError:
            pass
        if not conn.cut.is_set():
            self._end(conn)

    def _down_deliver(self, conn: _Conn) -> None:
        parser = _ServerFrames()
        try:
            while self._live(conn):
                with conn.cond:
                    while not conn.down and self._live(conn):
                        conn.cond.wait(0.1)
                    if not self._live(conn):
                        return
                    at, data = conn.down.popleft()
                wait = at - time.time()
                if wait > 0:
                    time.sleep(wait)
                conn.client.sendall(data)
                now = time.time()
                for msg in parser.feed(data):
                    if msg.get("type") == "ack":
                        self.acks.append((now, int(msg.get("samples") or 0)))
                    elif msg.get("type") in ("started", "resumed"):
                        self._note(f"{msg['type']} at {msg.get('next_sample')} codec {msg.get('codec')}")
                    elif msg.get("type") == "need":
                        self._note(f"need from {msg.get('from_sample')}")
        except OSError:
            pass

    def _cut_loop(self) -> None:
        cut = False
        while not self._stop.is_set():
            if self.t0 is not None and not cut and self.phase().down:
                cut = True
                with self._lock:
                    conns = list(self._conns)
                for c in conns:
                    self._sever(c)
                self._note(f"drop begins: severed {len(conns)} connection(s)")
            self._stop.wait(0.02)


class _ServerFrames:
    """The server's side of one WebSocket connection as it reaches the phone: the HTTP upgrade, then unmasked frames,
    compressed (permessage-deflate, RSV1, one context for the connection) when the two sides agreed it. Yields each
    text frame's JSON."""

    def __init__(self) -> None:
        self.buf = b""
        self.upgraded = False
        self.inflate = zlib.decompressobj(-zlib.MAX_WBITS)

    def feed(self, data: bytes):
        self.buf += data
        if not self.upgraded:
            end = self.buf.find(b"\r\n\r\n")
            if end < 0:
                return
            self.buf = self.buf[end + 4:]
            self.upgraded = True
        while len(self.buf) >= 2:
            b0, b1 = self.buf[0], self.buf[1]
            n, at = b1 & 0x7F, 2
            if n == 126:
                if len(self.buf) < 4:
                    return
                n, at = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                if len(self.buf) < 10:
                    return
                n, at = struct.unpack(">Q", self.buf[2:10])[0], 10
            if b1 & 0x80:
                at += 4
            if len(self.buf) < at + n:
                return
            payload, self.buf = self.buf[at:at + n], self.buf[at + n:]
            if b0 & 0x40:
                payload = self.inflate.decompress(payload + b"\x00\x00\xff\xff")
            if b0 & 0x0F == 1:
                with contextlib.suppress(ValueError):
                    yield json.loads(payload)


def speech_clip(folder: Path, seconds: float) -> Path:
    clip = folder / "w16-speech.wav"
    if FIXTURE.exists():
        cp = subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", str(FIXTURE), "-t", str(seconds), "-ac", "1",
                             "-ar", str(RATE), str(clip)], capture_output=True, text=True, timeout=60)
        if cp.returncode == 0:
            return clip
        print(f"ffmpeg could not cut the fixture ({cp.stderr.strip()[-200:]}); a tone instead", flush=True)
    return write_wav(clip, seconds)


def lag_series(acks: list[tuple[float, int]], began: float, start: float, end: float) -> list[tuple[float, float]]:
    """(unix second, lag) each second from `start` to `end`: seconds since `began` less the audio acked by then."""
    out, i, acked = [], 0, 0
    t = start
    acks = sorted(acks)
    while t <= end:
        while i < len(acks) and acks[i][0] <= t:
            acked = max(acked, acks[i][1])
            i += 1
        out.append((t, (t - began) - acked / RATE))
        t += 1.0
    return out


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))] if s else 0.0


def started_after(d: Path, began: float) -> float | None:
    """Seconds from the phone's Start to the server's `started` event."""
    for line in (d / "events.jsonl").read_text().splitlines():
        e = json.loads(line)
        if e.get("kind") == "started":
            return round(ts(e["at"]) - began, 2)
    return None


def link_lines(home: Path) -> list[dict]:
    """The server's `producer_link` lines (what each hello said about reaching it)."""
    out = []
    for line in (home / "serve.log").read_text(errors="replace").splitlines():
        if '"producer_link"' in line:
            with contextlib.suppress(ValueError):
                out.append(json.loads(line))
    return out


def main() -> None:
    args = sys.argv[1:]
    off = args == ["--opus", "off"]
    hang = args == ["--first-hangs"]
    if args and not (off or hang):
        fail("usage: w16_cellular.py [--opus off | --first-hangs]")
    phases, hold = (OFF_PHASES, OFF_HOLD_S) if off else (OFF_PHASES, HANG_HOLD_S) if hang else (PHASES, HOLD_S)
    harness._deadline_s = DEADLINE_S
    with IosRun(CHECK) as run:
        clip = speech_clip(run.dir, hold + 60)
        home = run.home("w16")
        env = check_env(home, extra={"FAMILIAR_OPUS": "off" if off else "on"})
        with server(env, "--stub", "--host", "127.0.0.1") as srv, \
                ShapedLink(urlparse(srv["ws"]).port or 0, phases, hang_first=hang) as link:
            ui = run.ui_test("A0AppStarts", "testOrdinaryStartGoesLive",
                             app_env(link.ws, clip, autostart=False, CHECK_HOLD=str(hold),
                                     CHECK_LIVE_TIMEOUT="90"),
                             timeout=hold + 200)
            ended_at = time.time()
            time.sleep(3)
        if not ui.ok:
            fail(f"the app's session did not run through the shaped link: {ui.why()}")
        d = find_session(home)
        if d is None or link.t0 is None:
            fail("the server holds no session from the app")
        meta = session_meta(d)
        began = ts(meta.get("began_at") or meta["started_at"])
        t0 = link.t0
        bad: list[str] = []
        opened_s = started_after(d, began)
        links = link_lines(home)
        if hang:
            # (w16) A stuck first connect: the lag is measured from the session's opening, which is what is judged.
            if opened_s is None or opened_s > OPEN_MAX_S:
                bad.append(f"the Start reached `started` {opened_s} s after the phone's Start, over {OPEN_MAX_S} s "
                           "with the first connection stuck")
            tried = [t for line in links for t in line.get("tries", [])]
            if not any(str(t.get("why", "")).startswith("not open") for t in tried):
                bad.append(f"no hello told the server of the link given up: producer_link {links}")
            t0 = began + (opened_s or 0)
        last_ack = max((t for t, _ in link.acks), default=t0)
        series = lag_series(link.acks, began, t0 + 5, min(ended_at, last_ack + 1))
        drop = next((p for p in phases if p.down), None)
        report: dict[str, dict] = {}
        for p in phases:
            lo = t0 + p.start + (SETTLE_AFTER_DROP_S if drop is not None and p.start == drop.end else 0)
            hi = t0 + min(p.end, hold)
            lags = [lag for t, lag in series if lo <= t < hi]
            if not lags:
                continue
            row = {"median": round(statistics.median(lags), 1), "p95": round(pct(lags, 0.95), 1),
                   "max": round(max(lags), 1), "n": len(lags)}
            report[p.name] = row
            if not p.down and row["p95"] > P95_MAX_S:
                bad.append(f"{p.name}: p95 lag {row['p95']} s over {P95_MAX_S} s")
        recover_s = None
        if drop is not None:
            back = t0 + drop.end
            recovered = next((t for t, lag in series if t >= back and lag < RECOVERED_BELOW_S), None)
            recover_s = None if recovered is None else round(recovered - back, 1)
            if recover_s is None or recover_s > RECOVER_S:
                took = "longer than the run" if recover_s is None else f"{recover_s} s"
                bad.append(f"after the {drop.end - drop.start:.0f} s drop the lag was not under {RECOVERED_BELOW_S} s "
                           f"within {RECOVER_S:.0f} s (took {took})")
        sent = sum(n for t, n in link.up_bytes if t0 <= t <= ended_at)
        wire_kbps = round(sent * 8 / max(1.0, ended_at - t0) / 1000, 1)
        codecs = sorted({text.split(" codec ")[1] for _, text in link.log if " codec " in text})
        want = "pcm" if off else "opus"
        if codecs != [want]:
            bad.append(f"the server answered codec {codecs or 'never'}, not only {want}")
        if not off and wire_kbps > WIRE_MAX_KBPS:
            bad.append(f"the uplink carried {wire_kbps} kbit/s on average, over {WIRE_MAX_KBPS:.0f} (not compressed)")
        # PCM is 256 kbit/s; the average over a 45 s run with its opening was 200.1 at 11:20 AM; Opus about 28.
        if off and wire_kbps < 150:
            bad.append(f"with FAMILIAR_OPUS off the uplink carried {wire_kbps} kbit/s, not PCM's (256)")
        whole = [lag for _, lag in series]
        summary = {"opus": "off" if off else "on", "phases": report, "recover_s": recover_s, "wire_kbps": wire_kbps,
                   "codecs": codecs, "started_after_s": opened_s, "producer_link": links,
                   "overall": {"median": round(statistics.median(whole), 1) if whole else None,
                               "max": round(max(whole), 1) if whole else None},
                   "began": local(began), "events": [f"{local(t)} {text}" for t, text in link.log]}
        print("W16 " + json.dumps(summary), flush=True)
        stored = (d / "audio.pcm").stat().st_size // 2
        if stored < (ended_at - began - 30) * RATE:
            bad.append(f"the server stored {stored / RATE:.0f} s of audio of about {ended_at - began:.0f} s recorded")
        if bad:
            fail("; ".join(bad))
        passed(f"{CHECK}{' --opus off' if off else ' --first-hangs' if hang else ''}: codec {want}; "
               f"started {opened_s} s after the Start; lag p95 "
               f"{', '.join(f'{k} {v['p95']} s' for k, v in report.items())}"
               + (f"; back under {RECOVERED_BELOW_S} s {recover_s} s after the drop" if drop is not None else "")
               + f"; uplink {wire_kbps} kbit/s")


if __name__ == "__main__":
    main()
