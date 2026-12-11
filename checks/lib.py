"""Shared helpers for the statement checks. Owned by the swarm lead; no task owns files under checks/.

Every check runs from the repo root as `uv run --frozen python checks/<name>.py`, prints `PASS: ...` or
`FAIL: ...` as its last line, exits 0 only when its statement is true, and leaves the working tree untouched
(all state goes to a temporary FAMILIAR_HOME outside the repo).
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(os.environ.get("FAMILIAR_FIXTURES", "~/familiar-fixtures")).expanduser()
SYNTHETIC_CANON = REPO / "checks" / "fixtures" / "canon.md"
SPEND_LEDGER = FIXTURES / "spend-ledger.jsonl"
# Atin, Nov 30: $20 -> $40; Dec 5: $40 -> $80 through Sun Dec 6
SPEND_CAP_USD = float(os.environ.get("FAMILIAR_CHECK_SPEND_CAP", "80"))
# Live checks run the listener on the deployed model unless a check sets its own (production: scripts/deploy).
os.environ.setdefault("FAMILIAR_MODEL", "claude-haiku-5-5")
os.environ.setdefault("FAMILIAR_EFFORT", "medium")
RATE = 16000


def fail(msg: str) -> None:
    """One line, always the last: a message that quotes a log keeps its lines, joined with ` | `."""
    print("FAIL: " + " | ".join(x.strip() for x in str(msg).strip().splitlines() if x.strip()), flush=True)
    sys.exit(1)


def passed(msg: str) -> None:
    print(f"PASS: {msg}", flush=True)
    sys.exit(0)


def fixture(name: str) -> Path:
    p = FIXTURES / name
    if not p.exists():
        fail(f"fixture {p} is missing (fixtures live on Atlas in ~/familiar-fixtures; set FAMILIAR_FIXTURES)")
    return p


def private_canon() -> Path:
    """The real private canon: the Atlas copy beside the fixtures, else the Hearth home."""
    for p in (FIXTURES / "canon" / "private.md", Path("~/.gregorovich/hearth/canon.md").expanduser()):
        if p.exists():
            return p
    fail("no private canon found (FAMILIAR_FIXTURES/canon/private.md or ~/.gregorovich/hearth/canon.md)")
    raise AssertionError


# --- running the product ------------------------------------------------------------------------------------

def check_env(home: Path, *, real_canon: bool = False, extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env["FAMILIAR_HOME"] = str(home)
    env["FAMILIAR_CANON_PRIVATE"] = str(private_canon() if real_canon else SYNTHETIC_CANON)
    for name in ("ANTHROPIC_API_KEY", "FAMILIAR_CANON_PUBLIC", "FAMILIAR_PEOPLE"):
        env.pop(name, None)                       # a check sets these itself (in `extra`) when it means to
    default_key = Path.home() / ".gregorovich" / "familiar-key.env"
    env["FAMILIAR_KEY_FILE"] = os.environ.get("FAMILIAR_KEY_FILE") or str(default_key)
    env.setdefault("FAMILIAR_ORIGIN_CHECK", "on")    # as serve.sh: every check proves its client still gets in
    env.update(extra or {})
    return env


def familiar(args: list[str], env: dict, timeout: float = 600, check: bool = False) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "familiar", *args]
    try:
        cp = subprocess.run(cmd, env=env, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail(f"`familiar {' '.join(args)}` did not finish in {timeout:.0f} s")
        raise AssertionError from None
    if check and cp.returncode != 0:
        fail(f"`familiar {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout)[-800:]}")
    return cp


def last_json(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    fail(f"no JSON line on stdout: {stdout[-400:]!r}")
    raise AssertionError


@contextlib.contextmanager
def temp_home(prefix: str = "familiar-check-"):
    home = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield home
    finally:
        shutil.rmtree(home, ignore_errors=True)


@contextlib.contextmanager
def server(env: dict, *args: str, ready_timeout: float = 120):
    """`familiar serve --port 0` with a ready file; yields the ready JSON. SIGTERM on exit, kill if it lingers."""
    ready = Path(env["FAMILIAR_HOME"]) / f"ready-{os.getpid()}-{time.time_ns()}.json"
    log = open(Path(env["FAMILIAR_HOME"]) / "serve.log", "ab")
    cmd = [sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready), *args]
    if "--tls-cert" in args and not env.get("FAMILIAR_TAILNET_HOST"):
        env = {**env, "FAMILIAR_TAILNET_HOST": tailnet_host()}   # its name over TLS is its own (Host allow-list)
    proc = subprocess.Popen(cmd, env=env, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + ready_timeout
        while not ready.exists() or not ready.read_text().strip():
            if proc.poll() is not None:
                fail(f"`familiar serve {' '.join(args)}` exited {proc.returncode} before ready; log: "
                     + (Path(env['FAMILIAR_HOME']) / 'serve.log').read_text()[-800:])
            if time.monotonic() > deadline:
                fail(f"`familiar serve` not ready within {ready_timeout:.0f} s")
            time.sleep(0.1)
        time.sleep(0.05)
        info = json.loads(ready.read_text())
        info["proc"] = proc
        yield info
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
        log.close()


def tailnet_hosts() -> tuple[str, ...]:
    """(The verifier of b6b5aa9c, 5) `--host` for a check's server reached by this machine's tailnet name: loopback
    and its tailnet address alone, never every address."""
    for cli in ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "tailscale", "/usr/local/bin/tailscale"):
        exe = shutil.which(cli) or (cli if Path(cli).exists() else None)
        if exe:
            out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, check=False, timeout=10)
            ip = (out.stdout.split() or [""])[0]
            if out.returncode == 0 and ip.startswith("100."):
                return ("--host", "127.0.0.1", "--host", ip)
    fail("cannot find this machine's tailnet address (is Tailscale up?)")
    raise AssertionError


def tailnet_host() -> str:
    """This machine's tailnet name (its TLS cert lives in the fixtures as tls/<name>.crt and .key)."""
    if os.environ.get("FAMILIAR_TAILNET_HOST"):
        return os.environ["FAMILIAR_TAILNET_HOST"]
    for cli in ("tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        exe = shutil.which(cli) or (cli if Path(cli).exists() else None)
        if exe:
            out = subprocess.run([exe, "status", "--self", "--json"], capture_output=True, text=True, check=False)
            if out.returncode == 0:
                return json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")
    fail("cannot find this machine's tailnet name (set FAMILIAR_TAILNET_HOST)")
    raise AssertionError


def tls_args() -> list[str]:
    host = tailnet_host()
    return ["--tls-cert", str(fixture(f"tls/{host}.crt")), "--tls-key", str(fixture(f"tls/{host}.key"))]


# --- the session folder --------------------------------------------------------------------------------------

def session_dirs(home: Path, realm: str | None = None) -> list[Path]:
    realms = [realm] if realm else ["personal", "company"]
    out: list[Path] = []
    for r in realms:
        out += sorted(p.parent for p in (home / r / "sessions").glob("*/*/session.json"))
    return out


def one_session(home: Path, realm: str) -> Path:
    dirs = session_dirs(home, realm)
    if len(dirs) != 1:
        fail(f"expected one {realm} session under {home}, found {len(dirs)}")
    return dirs[0]


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def parse_local(ts: str, what: str) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        fail(f"{what}: {ts!r} is not ISO 8601")
        raise AssertionError from None
    if t.tzinfo is None:
        fail(f"{what}: {ts!r} has no UTC offset (times are local with offset)")
    local = t.astimezone().utcoffset()
    if t.utcoffset() != local:
        fail(f"{what}: {ts!r} is not local time (local offset is {local})")
    return t


# --- audio ---------------------------------------------------------------------------------------------------

def decode_pcm(path: Path, start: float | None = None, duration: float | None = None) -> bytes:
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", str(start)]
    if duration is not None:
        cmd += ["-t", str(duration)]
    cmd += ["-i", str(path), "-f", "s16le", "-acodec", "pcm_s16le", "-ac", "1", "-ar", str(RATE), "-"]
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frame(sample_index: int, pcm: bytes) -> bytes:
    return struct.pack(">Q", sample_index) + pcm


def tone_pcm(seconds: float) -> bytes:
    """A quiet 250 Hz sine, s16le mono 16 kHz: audio for checks whose speech-to-text is fake or scripted."""
    cycle = b"".join(struct.pack("<h", round(1200 * math.sin(2 * math.pi * k / 64))) for k in range(64))
    n = round(seconds * RATE)
    return (cycle * (n // 64 + 1))[: 2 * n]


def write_wav(path: Path, seconds: float) -> Path:
    """`tone_pcm(seconds)` as a WAV file (standard library only): a clip for `familiar replay` with no fixture."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(tone_pcm(seconds))
    return path


# --- raw protocol client --------------------------------------------------------------------------------------

class Client:
    """A bare WebSocket client speaking PROTOCOL.md, for checks that test the server's rules directly."""

    def __init__(self, url: str):
        self.url = url
        self.http = None
        self.ws = None
        self.seen: list[dict] = []
        self.at: list[float] = []             # time.time() at which each message of `seen` arrived
        self.closed = False
        self.followed = False

    async def __aenter__(self) -> "Client":
        import aiohttp
        self.http = aiohttp.ClientSession()
        self.ws = await self.http.ws_connect(self.url, heartbeat=20)
        return self

    async def __aexit__(self, *exc) -> None:
        with contextlib.suppress(Exception):
            await self.ws.close()
        await self.http.close()

    async def send(self, **msg) -> None:
        await self.ws.send_str(json.dumps(msg))

    async def audio(self, sample_index: int, pcm: bytes) -> None:
        await self.ws.send_bytes(frame(sample_index, pcm))

    async def next(self, timeout: float = 10) -> dict | None:
        import aiohttp
        try:
            msg = await self.ws.receive(timeout=timeout)
        except asyncio.TimeoutError:
            return None
        if msg.type == aiohttp.WSMsgType.TEXT:
            data = json.loads(msg.data)
            self.seen.append(data)
            self.at.append(time.time())
            return data
        if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
            self.closed = True
            return {"type": "__closed__"}
        return await self.next(timeout)

    async def expect(self, type_: str, timeout: float = 10, **match) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = await self.next(max(0.05, deadline - time.monotonic()))
            if msg is None:
                break
            if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
                return msg
            if msg.get("type") == "__closed__":
                break
        fail(f"no `{type_}` {match or ''} within {timeout:.0f} s; got {[m.get('type') for m in self.seen[-8:]]}")
        raise AssertionError from None

    async def drain(self, seconds: float) -> list[dict]:
        """Every message that arrives in the next `seconds` (each also kept in `seen`); stops early on close."""
        out: list[dict] = []
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            msg = await self.next(left)
            if msg is None or msg.get("type") == "__closed__":
                break
            out.append(msg)
        return out

    def follow(self) -> asyncio.Task:
        """Read every message into `seen` in the background. Cancel the task before leaving the client; on a followed
        client use `find` and `wait`, never `next`, `expect` or `drain`."""
        self.followed = True

        async def loop() -> None:
            while True:
                msg = await self.next(3600)
                if msg is not None and msg.get("type") == "__closed__":
                    return
        return asyncio.get_running_loop().create_task(loop())

    def find(self, type_: str, since: int = 0, **match) -> dict | None:
        """The first message of `type_` matching `match` among those received from index `since` on."""
        for m in self.seen[since:]:
            if m.get("type") == type_ and all(m.get(k) == v for k, v in match.items()):
                return m
        return None

    async def wait(self, type_: str, timeout: float, since: int = 0, **match) -> dict:
        """`find`, waiting up to `timeout` seconds for the message to arrive (followed or not)."""
        deadline = time.monotonic() + timeout
        while (m := self.find(type_, since, **match)) is None:
            if time.monotonic() > deadline:
                fail(f"no `{type_}` {match} within {timeout:.1f} s; last received: "
                     f"{[(x.get('type'), x.get('kind') or x.get('code')) for x in self.seen[-8:]]}")
            if self.followed:
                await asyncio.sleep(0.02)
            else:
                await self.drain(0.05)
        return m

    async def refused(self, code: str, timeout: float = 5) -> None:
        """A refused `start`: the answer is error `code`, then the server closes the socket within `timeout`."""
        reply = await self.next(10)
        if not reply or reply.get("type") != "error" or reply.get("code") != code:
            fail(f"a start that must be refused ({code}) was answered {reply}")
        after = await self.next(timeout)
        if after is None:
            fail(f"the socket was still open {timeout:.0f} s after a refused start ({code}); a refusal closes it")
        if after.get("type") != "__closed__":
            fail(f"after refusing a start ({code}) the server sent {after} instead of closing")


# --- a local stand-in for the Messages API -----------------------------------------------------------------------

class Recorder:
    """A local recording Messages endpoint: no network, no model, no key. Every request body is kept in `requests`;
    each is answered, as a stream the SDK reads, with the reply of the first `replies` key found in its newest user
    turn, else NOTHING. `env(home)` points a `familiar` process at it with a dummy key and an empty Hearth home."""

    def __init__(self, replies: dict[str, str] | None = None):
        self.replies = dict(replies or {})
        self.requests: list[dict] = []
        self.server = None

    def __enter__(self) -> "Recorder":
        import http.server
        import threading
        rec = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                self.send_error(404)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self.path.split("?")[0].endswith("/v1/messages"):
                    self.send_error(404)
                    return
                rec.requests.append(body)
                users = [m for m in body.get("messages") or [] if m.get("role") == "user"] or [{}]
                newest = json.dumps(users[-1], ensure_ascii=False)   # (w6) a system message may follow it
                text = next((r for k, r in rec.replies.items() if k in newest), "NOTHING")
                data = rec.stream(body.get("model") or "claude-check-recorder", text).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    @staticmethod
    def stream(model: str, text: str) -> str:
        usage = {"input_tokens": 120, "output_tokens": 1, "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 0}
        events = [
            ("message_start", {"type": "message_start", "message": {
                "id": f"msg_check_{time.time_ns()}", "type": "message", "role": "assistant", "model": model,
                "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}}),
            ("content_block_start", {"type": "content_block_start", "index": 0,
                                     "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                     "delta": {"type": "text_delta", "text": text}}),
            ("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": max(1, len(text.split()))}}),
            ("message_stop", {"type": "message_stop"}),
        ]
        return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)

    def env(self, home: Path) -> dict:
        """Environment for a process whose live listener must talk to this recorder and nothing else."""
        key = home / "recorder-key.env"
        key.write_text("export ANTHROPIC_API_KEY=sk-ant-check-dummy-not-a-key\n")
        (home / "recorder-hearth").mkdir(exist_ok=True)
        return {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.server.server_address[1]}",
                "FAMILIAR_KEY_FILE": str(key), "HEARTH_HOME": str(home / "recorder-hearth"),
                "HEARTH_STONES_CACHE": str(home / "recorder-hearth" / "stones.json"),
                "FAMILIAR_MODEL": "claude-check-recorder"}


def system_text(request: dict) -> str:
    """A Messages request's system prompt as one string (a string, or text blocks)."""
    system = request.get("system")
    return system if isinstance(system, str) else "".join(b.get("text", "") for b in system or [])


def run(coro):
    return asyncio.run(coro)


# --- text and spend -------------------------------------------------------------------------------------------

def words(s: str) -> list[str]:
    s = s.lower().replace("’", "'")
    return re.sub(r"[^a-z0-9' ]+", " ", s).split()


def wer(ref: str, hyp: str) -> float:
    r, h = words(ref), words(hyp)
    prev = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        cur = [i] + [0] * len(h)
        for j in range(1, len(h) + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r[i - 1] != h[j - 1]))
        prev = cur
    return prev[-1] / max(1, len(r))


ATLAS_NODENAME = os.environ.get("FAMILIAR_ATLAS_NODENAME", "studio.local")  # the build host's `uname -n`


def on_atlas() -> bool:
    return os.uname().nodename == ATLAS_NODENAME


def _ledger_rows() -> list[dict]:
    """The one spend ledger lives on Atlas, so the cap counts every machine's checks."""
    if on_atlas():
        return read_jsonl(SPEND_LEDGER)
    cp = subprocess.run(["ssh", "-o", "BatchMode=yes", "atlas", "cat ~/familiar-fixtures/spend-ledger.jsonl"],
                        capture_output=True, text=True, check=False, timeout=30)
    if cp.returncode not in (0, 1):
        fail(f"cannot read the spend ledger on Atlas: {cp.stderr.strip()[-200:]}")
    return [json.loads(line) for line in cp.stdout.splitlines() if line.strip()]


def spend_guard() -> None:
    spent = sum(float(r.get("usd") or 0) for r in _ledger_rows())
    if spent >= SPEND_CAP_USD:
        fail(f"model spend for checks is ${spent:.2f}, at the run's cap ${SPEND_CAP_USD:.0f}; the lead must ask Atin")


def spend_record(label: str, session: Path) -> float:
    usd = sum(float(r.get("usd") or 0) for r in read_jsonl(session / "requests.jsonl"))
    row = json.dumps({"at": dt.datetime.now().astimezone().isoformat(), "check": label,
                      "host": os.uname().nodename, "usd": round(usd, 4)}) + "\n"
    if on_atlas():
        SPEND_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with open(SPEND_LEDGER, "a") as f:
            f.write(row)
    else:
        subprocess.run(["ssh", "-o", "BatchMode=yes", "atlas", "cat >> ~/familiar-fixtures/spend-ledger.jsonl"],
                       input=row, text=True, check=False, timeout=30)
    return usd


def keep_live(cli: str, show_output: str) -> None:
    """A `c11 show` viewer in a hidden workspace is suspended by WebKit and renders nothing; keep its page live."""
    m = re.search(r"panel:\d+", show_output)
    if not m:
        fail(f"`c11 show` did not name its panel: {show_output.strip()[-200:]}")
    cp = subprocess.run([cli, "browser", m.group(0), "keep-live", "on"], capture_output=True, text=True, timeout=30,
                        check=False)
    if cp.returncode != 0:
        fail(f"`c11 browser {m.group(0)} keep-live on` exited {cp.returncode}: {(cp.stderr or cp.stdout)[-200:]}")



# --- bars (Atin, 2026-11-15 18:58: "S1 and S2 seem a little bit too strict"; "S4, that could be five seconds") ---

WER_FACTOR = 2.0          # S2: streaming WER at most 2x offline whisper-large-v3 on the same clip
LAG_MEDIAN_S = 8.0        # S2: median lag from speech to transcript
RENDER_MAX_S = 5.0        # S4: emission to panel render
GAP_MAX_FRACTION = 0.01   # S1: logged gaps may total at most 1% of the stream


def audio_matches(stored: bytes, expected: bytes, events: list[dict]) -> str | None:
    """S1's bar: the stored PCM equals the expected PCM sample for sample, except ranges the server logged as `gap`
    events (`from_sample`, `to_sample`, zero-filled in place), totalling at most GAP_MAX_FRACTION of the stream.
    Returns None when it holds, else what is wrong."""
    if stored == expected:
        return None
    if len(stored) != len(expected):
        return f"stored {len(stored) // 2} samples, expected {len(expected) // 2}"
    gaps = [(int(e["from_sample"]), int(e["to_sample"])) for e in events if e.get("kind") == "gap"]
    missing = sum(max(0, b - a) for a, b in gaps)
    if missing > GAP_MAX_FRACTION * len(expected) / 2:
        return f"logged gaps total {missing} samples, over {GAP_MAX_FRACTION:.0%} of the stream"
    patched = bytearray(expected)
    for a, b in gaps:
        patched[2 * a:2 * b] = bytes(2 * max(0, b - a))
    if bytes(patched) != stored:
        return "stored audio differs from the source outside logged gaps"
    return None


# (w16) Apple's Opus at 24 kbit/s on the marked clip, 1 s and 0.1 s frames, each 0.5 s block against the source at
# zero lag: min 0.957, median 0.99; the same blocks a frame's priming (104 samples) out of place: median -0.02 (Atlas,
# Dec 3, 10:50 AM, synthetic tones).
OPUS_BLOCK_CORR = 0.9


def link_codecs(events: list[dict]) -> set[str]:
    """(w16) The codecs a session's links carried, from its `started` and `reconnect` events (`pcm` where unnamed)."""
    return {str(e.get("codec") or "pcm") for e in events if e.get("kind") in ("started", "reconnect")}


def audio_heard(stored: bytes, expected: bytes, events: list[dict]) -> str | None:
    """S1's bar (`audio_matches`) where every link carried PCM. (w16) Where a link carried Opus the stored audio is
    the phone's through a lossy codec, so the bar is: the same sample count, the same logged-gap allowance with the
    gaps silent, and outside them each 0.5 s block correlates with the phone's at zero lag at OPUS_BLOCK_CORR or
    more (a block in the wrong place does not), a block quiet on the phone quiet in the store too."""
    if "opus" not in link_codecs(events):
        return audio_matches(stored, expected, events)
    import numpy as np

    if len(stored) != len(expected):
        return f"stored {len(stored) // 2} samples, expected {len(expected) // 2}"
    gaps = [(int(e["from_sample"]), int(e["to_sample"])) for e in events if e.get("kind") == "gap"]
    missing = sum(max(0, b - a) for a, b in gaps)
    if missing > GAP_MAX_FRACTION * len(expected) / 2:
        return f"logged gaps total {missing} samples, over {GAP_MAX_FRACTION:.0%} of the stream"
    want = np.frombuffer(expected, dtype="<i2").astype(np.float64)
    got = np.frombuffer(stored, dtype="<i2").astype(np.float64)
    for a, b in gaps:
        if got[a:b].any():
            return f"stored audio inside the logged gap {a}-{b} (zero-filled in place)"
        want[a:b] = 0
    block, low = RATE // 2, []
    for i in range(0, len(want), block):
        x, y = want[i:i + block], got[i:i + block]
        ex, ey = float((x * x).sum()), float((y * y).sum())
        if ex < 100.0 ** 2 * len(x):
            if ey > 300.0 ** 2 * len(y):
                return f"stored audio is loud at {i / RATE:.1f} s where the phone's is quiet"
            continue
        c = float((x * y).sum()) / (ex * ey) ** 0.5 if ey else 0.0
        if c < OPUS_BLOCK_CORR:
            low.append((i, c))
    if low:
        at, c = low[0]
        return (f"{len(low)} blocks of 0.5 s differ from the phone's beyond Opus's loss (first at {at / RATE:.1f} s, "
                f"correlation {c:.2f}, the bar {OPUS_BLOCK_CORR})")
    return None


# --- when a person speaks (w6) --------------------------------------------------------------------------------------

TALK_ZONE = "America/Los_Angeles"   # the conference's clock: a talk's day and time read in Pacific time


def talk_when(at: dt.datetime) -> str:
    """`Sat 12:00 PM`: a talk's start as the phone and the lens print it, in Pacific time."""
    from zoneinfo import ZoneInfo
    d = at.astimezone(ZoneInfo(TALK_ZONE))
    return f"{d:%a} {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"


def talk_line(talks: list[dict], speaking: str | None, now: float) -> tuple[str, str] | None:
    """The reference for the line under a person card's name (PROTOCOL.md, w6) at epoch `now`, with its state:
    `talks` as {start, end (or None), stage, title}, `start` and `end` aware datetimes. The talk is the first not over
    (its end passed, or its start when it has no end), else the last. None when there is neither a talk nor a line."""
    def over(t: dict) -> float:
        return (t["end"] or t["start"]).timestamp()

    ordered = sorted(talks, key=lambda t: t["start"])
    pick = next((t for t in ordered if over(t) > now), ordered[-1] if ordered else None)
    if pick is None:
        return (speaking, "listed") if speaking else None
    tail = (f", {pick['stage']}" if pick["stage"] else "") + (f" · {pick['title']}" if pick["title"] else "")
    if over(pick) <= now:
        return f"Spoke {talk_when(pick['start'])}{tail}", "past"
    if pick["start"].timestamp() <= now:
        return f"Speaking now{tail}", "now"
    return f"Speaks {talk_when(pick['start'])}{tail}", "upcoming"


# --- (w12) when a person speaks, as the phone shows it since w12: its own zone, the day as a word, a countdown --------

def phone_day(at: dt.datetime, now: float, zone: str, in_sentence: bool = False) -> str:
    """`Today`, `Tomorrow`, `Yesterday`, `Sat`, or `Sat Dec 12` beyond six days, on the phone's clock in `zone`;
    lowercased words inside a sentence."""
    from zoneinfo import ZoneInfo
    z = ZoneInfo(zone)
    days = (at.astimezone(z).date() - dt.datetime.fromtimestamp(now, z).date()).days
    word = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days)
    if word:
        return word.lower() if in_sentence else word
    d = at.astimezone(z)
    return f"{d:%a}" if abs(days) <= 6 else f"{d:%a %b} {d.day}"


def phone_clock(at: dt.datetime, zone: str) -> str:
    """`5:00 PM` in `zone`."""
    from zoneinfo import ZoneInfo
    d = at.astimezone(ZoneInfo(zone))
    return f"{d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"


def phone_countdown(start: dt.datetime, end: dt.datetime | None, now: float) -> str:
    """`in 2 d` from 48 h, `in 21 h` from 2 h, `in 1 h 25 min` from 1 h, `in 25 min` (whole minutes rounded up); `now`
    while it runs, `ended` after (a talk with no end is over at its start)."""
    if (end or start).timestamp() <= now:
        return "ended"
    if start.timestamp() <= now:
        return "now"
    minutes = math.ceil((start.timestamp() - now) / 60)
    if minutes < 60:
        return f"in {minutes} min"
    if minutes < 120:
        return "in 1 h" if minutes == 60 else f"in 1 h {minutes - 60} min"
    if minutes < 48 * 60:
        return f"in {minutes // 60} h"
    return f"in {minutes // (24 * 60)} d"


def phone_talk_line(talks: list[dict], speaking: str | None, now: float,
                    zone: str) -> tuple[str, str, str] | None:
    """(w12) The reference for the line under a person's name on the phone, at epoch `now` in the phone's `zone`:
    (text, state, countdown), the countdown empty for a `speaking` line as written. `talks` as talk_line takes them."""
    def over(t: dict) -> float:
        return (t["end"] or t["start"]).timestamp()

    ordered = sorted(talks, key=lambda t: t["start"])
    pick = next((t for t in ordered if over(t) > now), ordered[-1] if ordered else None)
    if pick is None:
        return (speaking, "listed", "") if speaking else None
    tail = (f", {pick['stage']}" if pick["stage"] else "") + (f" · {pick['title']}" if pick["title"] else "")
    when = f"{phone_day(pick['start'], now, zone, in_sentence=True)} {phone_clock(pick['start'], zone)}"
    countdown = phone_countdown(pick["start"], pick["end"], now)
    if over(pick) <= now:
        return f"Spoke {when}{tail}", "past", countdown
    if pick["start"].timestamp() <= now:
        return f"Speaking now{tail}", "now", countdown
    return f"Speaks {when}{tail}", "upcoming", countdown


def phone_talk_when(start: dt.datetime, end: dt.datetime | None, stage: str, now: float, zone: str) -> str:
    """(w12) A talk's time on the full card: `Today 5:00 PM to 5:30 PM · Stage 2`."""
    text = f"{phone_day(start, now, zone)} {phone_clock(start, zone)}"
    if end is not None:
        text += f" to {phone_clock(end, zone)}"
    return f"{text} · {stage}" if stage else text


def card_talks(person: dict) -> list[dict]:
    """A person card's `talks` (the server's, w6) in talk_line's form."""
    return [{"start": dt.datetime.fromisoformat(t["starts_at"]),
             "end": dt.datetime.fromisoformat(t["ends_at"]) if t.get("ends_at") else None,
             "stage": t.get("stage") or "", "title": t.get("title") or ""} for t in person.get("talks") or []]
