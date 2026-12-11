"""What every end-to-end scenario stands on (how to write one: e2e/README.md).

A scenario gets a `Room`: one real `familiar serve` process on a free port with its own FAMILIAR_HOME, a `Model` that
stands in for the Messages API (it answers in milliseconds, keeps every request and costs nothing), and any number of
`Phone`s that speak PROTOCOL.md to the server over its WebSocket. Nothing here needs a Mac, a microphone, the network
or a key: speech arrives as `--stt script:` turns on session time, so a scenario's audio is a signal made to be told
apart sample by sample (`pcm`) and its transcript is whatever the scenario wrote. The canon and every person are
synthetic.

The raw protocol client, the recording endpoint's stream and the session-folder readers are `checks/lib.py`'s.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import time
from array import array
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "checks"))
import lib  # noqa: E402  (checks/lib.py, owned by the lead: imported, never edited)


def _fail(msg: str) -> None:
    """checks/lib.py ends a check with `FAIL:` and exit 1; under pytest the same message fails the scenario."""
    raise AssertionError(" | ".join(x.strip() for x in str(msg).strip().splitlines() if x.strip()))


lib.fail = _fail

RATE = lib.RATE
CANON = lib.SYNTHETIC_CANON
CANON_PHOSPHOR = REPO / "checks" / "fixtures" / "canon-phosphor.md"
DECIDER = "claude-haiku-5-5"          # the deploy's listening model (scripts/deploy)
COMPOSER = "claude-opus-5-5"          # the composer's default (PROTOCOL.md, FAMILIAR_COMPOSE_MODEL)
EVENT = "the conference"
WAIT_S = 15.0                         # how long a scenario waits for a message that normally comes within a second
INHERITED = ("FAMILIAR_", "ANTHROPIC_", "HEARTH_")   # settings of the caller's shell never reach a room


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pcm(first: int, count: int, take: int = 0) -> bytes:
    """`count` samples (s16le, mono, 16 kHz) of a session's audio from its sample `first`. The signal does not repeat
    within two minutes and differs from one `take` to the next, so stored audio equals `pcm(0, n)` only when every
    sample sent is there once, in order, and from the take that was meant to be kept."""
    at = first + take * 7_919_000
    sound = array("h", [(i * i // 89 + 37 * i) % 24001 - 12000 for i in range(at, at + count)])
    if sys.byteorder == "big":
        sound.byteswap()
    return sound.tobytes()


def reply(kind: str, text: str) -> str:
    """A model reply as the listener reads it: one JSON object (`comment`, `question`, `fact`, `remember`, `answer`,
    or `say` for a line to speak aloud)."""
    return json.dumps({"kind": kind, "text": text})


def turns(*lines: tuple[float, float, str]) -> list[dict[str, Any]]:
    """A script for `--stt script:`: each (start, end, text) is one final transcript line, emitted once the session's
    stored audio (plus time spent off the record) reaches its end."""
    return [{"start": s, "end": e, "text": t} for s, e, t in lines]


# --- the model -------------------------------------------------------------------------------------------------------

class Model(lib.Recorder):
    """A local Messages endpoint. Each request is kept in `requests` and answered with the reply of the first
    `replies` key found in its newest user turn, else NOTHING. `delays` holds a request back that many seconds by
    the same key; `statuses` answers it with that HTTP status instead of a reply. *(w16)* A key may also be the
    request's model (`COMPOSER`), for two models asked the same turn at once: put it first."""

    def __init__(self, replies: dict[str, str] | None = None):
        super().__init__(dict(replies or {}))      # its own copy: a scenario may add to it
        self.delays: dict[str, float] = {}
        self.statuses: dict[str, int] = {}

    def __enter__(self) -> "Model":
        model = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                self.send_error(404)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self.path.split("?")[0].endswith("/v1/messages"):
                    self.send_error(404)
                    return
                model.requests.append(body)
                newest = newest_user(body)
                named = str(body.get("model") or "")

                def keyed(k: str) -> bool:
                    return k in newest or k == named      # (w16) the words of its newest turn, or its model

                wait = next((s for k, s in model.delays.items() if keyed(k)), 0.0)
                if wait:
                    time.sleep(wait)
                status = next((s for k, s in model.statuses.items() if keyed(k)), None)
                if status is not None:
                    data = json.dumps({"type": "error", "error": {"type": "api_error", "message": "e2e"}}).encode()
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                else:
                    text = next((r for k, r in model.replies.items() if keyed(k)), "NOTHING")
                    data = model.stream(body.get("model") or "unknown", text).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                with contextlib.suppress(OSError):        # the server closed a call it gave up on
                    self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def asked(self, key: str) -> list[dict[str, Any]]:
        """The requests whose newest user turn holds `key`, in order."""
        return [r for r in self.requests if key in newest_user(r)]

    def said_to_it(self) -> str:
        """Every user turn of every request, as one string: what the model was ever told."""
        return "\n".join(json.dumps(m, ensure_ascii=False) for r in self.requests
                         for m in r.get("messages") or [] if m.get("role") == "user")


def newest_user(request: dict[str, Any]) -> str:
    users = [m for m in request.get("messages") or [] if m.get("role") == "user"] or [{}]
    return json.dumps(users[-1], ensure_ascii=False)



# --- the phone -------------------------------------------------------------------------------------------------------

class Phone(lib.Client):
    """A client of the server's WebSocket: the producer once it sends `start` or `resume`, a viewer once it sends
    `watch`. Every message is read in the background into `seen`; `wait` and `find` look there. `raw=True` leaves the
    socket unread, for `next`, `expect` and `refused`."""

    def __init__(self, url: str, raw: bool = False):
        super().__init__(url)
        self.raw = raw
        self.reader: asyncio.Task | None = None
        self.session_id: str | None = None
        self.samples = 0                      # audio sent so far, in samples

    async def __aenter__(self) -> "Phone":
        await super().__aenter__()
        if not self.raw:
            self.reader = self.follow()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self.reader is not None:
            self.reader.cancel()
        await super().__aexit__(*exc)

    def mark(self) -> int:
        """The place in `seen` to look from: pass it as `since`."""
        return len(self.seen)

    async def wait(self, type_: str, timeout: float = WAIT_S, since: int = 0, **match: Any) -> dict:
        return await super().wait(type_, timeout, since, **match)

    async def start(self, mode: str = "casual", realm: str = "personal", **fields: Any) -> dict:
        """Open a session as the app does (casual, personal, GregorOvich) and return its `started`."""
        mark = self.mark()
        await self.send(type="start", realm=realm, mode=mode, input="e2e", sample_rate=RATE, **fields)
        started = await self.wait("started", since=mark)
        self.session_id = started["session_id"]
        self.samples = started["next_sample"]
        return started

    async def resume(self, session_id: str) -> dict:
        mark = self.mark()
        await self.send(type="resume", session_id=session_id)
        resumed = await self.wait("resumed", since=mark)
        self.session_id, self.samples = session_id, resumed["next_sample"]
        return resumed

    async def watch(self, session_id: str = "latest") -> dict:
        """Attach as a viewer; returns the `status` that ends the replay."""
        mark = self.mark()
        await self.send(type="watch", session_id=session_id)
        return await self.wait("status", since=mark)

    async def hear(self, seconds: float, acked: bool = True, take: int = 0) -> int:
        """Send `seconds` of audio from where the stream stands (faster than real time: script lines fall due by
        stored audio, not by the clock), as `pcm(position, count, take)`. Returns the samples sent so far,
        acknowledged unless `acked` is false."""
        total, step = round(seconds * RATE), RATE // 2
        sound = pcm(self.samples, total, take)
        for i in range(0, total, step):
            await self.audio(self.samples + i, sound[2 * i: 2 * (i + step)])
        self.samples += total
        if acked:
            await self.wait("ack", samples=self.samples)
        return self.samples

    async def heard(self, text: str, timeout: float = WAIT_S, since: int = 0) -> dict:
        """The transcript line with exactly this text."""
        return await self.wait("transcript", timeout, since, text=text)

    async def say(self, text: str, timeout: float = 40.0) -> tuple[dict, list[dict]]:
        """Type a line to the agent. Returns its listener `done` and the cards that came with it."""
        mark = self.mark()
        await self.send(type="say", text=text)
        thinking = await self.wait("listener", since=mark, state="thinking", trigger="say")
        done = await self.wait("listener", timeout, since=mark, state="done", id=thinking["id"])
        return done, self.all("card", since=mark)

    async def react(self, target: str, verdict: str, **fields: Any) -> dict:
        """Send a react as the phone does and return its `react` event."""
        mark = self.mark()
        await self.send(type="react", id=target, verdict=verdict, via="phone", **fields)
        return await self.wait("event", since=mark, kind="react", target_id=target, verdict=verdict)

    async def stop(self) -> dict:
        """End the session: `stop`, then its `stopped`."""
        mark = self.mark()
        await self.send(type="stop")
        return await self.wait("stopped", 30.0, since=mark)

    def all(self, type_: str, since: int = 0, **match: Any) -> list[dict]:
        """Every message of `type_` matching `match` received from `since` on."""
        return [m for m in self.seen[since:] if m.get("type") == type_ and all(m.get(k) == v for k, v in match.items())]

    async def never(self, type_: str, seconds: float = 1.2, since: int = 0, **match: Any) -> None:
        """Fail if a message of `type_` matching `match` arrives within `seconds` (or already has, since `since`)."""
        await asyncio.sleep(seconds)
        got = self.all(type_, since, **match)
        if got:
            _fail(f"a `{type_}` {match or ''} arrived that never should: {got[0]}")

    async def drop(self) -> None:
        """Close the socket with the session still open, as a phone that walks out of range does."""
        if self.reader is not None:
            self.reader.cancel()
            self.reader = None
        await self.ws.close()


# --- the room --------------------------------------------------------------------------------------------------------

# `familiar serve` with the grace period shortened: the real server, one constant changed, for the scenarios that
# cannot wait 30 minutes for a producer that never returns. *(w17)* Also the 60 s after which a phone away counts as
# gone (FAMILIAR_ONE_PHONE). A 0 leaves the server's own value.
SHORT_GRACE = ("import sys\n"
               "import familiar.server as server\n"
               "from familiar.cli import main\n"
               "server.GRACE = float(sys.argv.pop(1)) or server.GRACE\n"
               "server.PHONE_GONE_S = float(sys.argv.pop(1)) or server.PHONE_GONE_S\n"
               "sys.exit(main(sys.argv[1:]))\n")


class Room:
    """One server and its model. `home` is its FAMILIAR_HOME, alone in a folder of the scenario's own.

    stt: `off`, `fake`, or a list of `turns(...)` for `--stt script:`. listener: `live` (the real listener, asking
    `model`), `fake` or `off`. people: entries for the people file (`write_people`), dossiers: `{slug: markdown}`.
    grace: seconds a session waits for a producer that never returns (the server's 30 minutes when 0). phone_gone
    *(w17)*: seconds a phone away still counts as recording under FAMILIAR_ONE_PHONE (the server's 60 when 0). env: any
    other setting, by name. stt_lag *(w13 My Card)*: the script's seconds of work per second of audio (a slow
    recognizer), 0 for none."""

    def __init__(self, folder: Path, *, stt: str | list[dict[str, Any]] = "off", listener: str = "live",
                 people: list[dict[str, Any]] | None = None, photos: dict[str, bytes] | None = None,
                 dossiers: dict[str, str] | None = None, replies: dict[str, str] | None = None,
                 proposal_ttl: float | None = None, grace: float = 0.0, phone_gone: float = 0.0,
                 env: dict[str, str] | None = None, typed_proposal_ttl: float | None = None,
                 stt_lag: float = 0.0):
        self.folder = folder
        self.home = folder / "home"
        self.home.mkdir(parents=True)
        self.model = Model(replies)
        self.grace = grace
        self.phone_gone = phone_gone
        self.args: list[str] = ["--listener", listener]
        if isinstance(stt, str):
            self.args += ["--stt", stt]
        else:
            ref = folder / "script.json"
            ref.write_text(json.dumps({"turns": stt, **({"lag": stt_lag} if stt_lag else {})}))
            self.args += ["--stt", f"script:{ref}"]
        if proposal_ttl is not None:
            self.args += ["--proposal-ttl", str(proposal_ttl)]
        if typed_proposal_ttl is not None:                # (w16) a proposal that answers a typed line
            self.args += ["--typed-proposal-ttl", str(typed_proposal_ttl)]
        self.settings: dict[str, str] = {"FAMILIAR_EVENT": EVENT, "FAMILIAR_ANSWER_BY": "compose",
                                         "FAMILIAR_EFFORT": "medium", "FAMILIAR_ORIGIN_CHECK": "on"}  # as serve.sh
        if people is not None:
            self.settings["FAMILIAR_PEOPLE"] = str(write_people(folder / "people", people, photos))
        if dossiers is not None:
            (folder / "dossiers").mkdir()
            for slug, text in dossiers.items():
                (folder / "dossiers" / f"{slug}.md").write_text(text)
            self.settings["FAMILIAR_DOSSIERS"] = str(folder / "dossiers")
        self.settings.update(env or {})
        self.proc: subprocess.Popen | None = None
        self.url = self.ws = ""
        self.starts = 0

    # the process ---------------------------------------------------------------------------------------------------

    def environment(self) -> dict[str, str]:
        """The server's whole environment: the caller's, less any Familiar, Anthropic or Hearth setting, then the
        synthetic canons, this room's model (a dummy key, an empty Hearth home) and its own settings."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(INHERITED)}
        env.update({"FAMILIAR_HOME": str(self.home), "FAMILIAR_CANON_PRIVATE": str(CANON),
                    "FAMILIAR_CANON_PHOSPHOR": str(CANON_PHOSPHOR), "PYTHONUNBUFFERED": "1"})
        env.update(self.model.env(self.folder))
        env["FAMILIAR_MODEL"] = DECIDER
        env.update(self.settings)
        return env

    def open(self) -> "Room":
        self.model.__enter__()
        try:
            self.serve()
        except BaseException:
            self.model.__exit__(None, None, None)
            raise
        return self

    def serve(self, ready_timeout: float = 60.0) -> None:
        """Start `familiar serve --port 0` and wait for its ready file."""
        self.starts += 1
        ready = self.folder / f"ready-{self.starts}.json"
        short = self.grace > 0 or self.phone_gone > 0
        python = [sys.executable, "-c", SHORT_GRACE, str(self.grace), str(self.phone_gone)] if short else [
            sys.executable, "-m", "familiar"]
        cmd = [*python, "serve", "--port", "0", "--ready-file", str(ready), *self.args]
        with open(self.folder / "serve.log", "ab") as log:
            self.proc = subprocess.Popen(cmd, env=self.environment(), cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + ready_timeout
        while not ready.exists():
            if self.proc.poll() is not None:
                _fail(f"`familiar serve {' '.join(self.args)}` exited {self.proc.returncode} before it was ready: "
                      + self.log()[-1500:])
            if time.monotonic() > deadline:
                self.kill()
                _fail(f"`familiar serve` was not ready within {ready_timeout:.0f} s: " + self.log()[-1500:])
            time.sleep(0.02)
        info = json.loads(ready.read_text())
        self.url, self.ws = info["url"], info["ws"]

    def terminate(self, timeout: float = 20.0) -> int:
        """SIGTERM, as a deploy stops it: the server finalizes its open sessions. Returns its exit code."""
        assert self.proc is not None
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                self.kill()
                _fail(f"`familiar serve` was still running {timeout:.0f} s after SIGTERM")
        return self.proc.returncode

    def kill(self) -> None:
        """SIGKILL, as a crash: nothing is finalized."""
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)

    def close(self) -> None:
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.send_signal(signal.SIGTERM)
                try:
                    self.proc.wait(20)
                except subprocess.TimeoutExpired:
                    self.kill()
        finally:
            self.model.__exit__(None, None, None)

    # what a scenario looks at ----------------------------------------------------------------------------------------

    def phone(self, raw: bool = False) -> Phone:
        return Phone(self.ws, raw=raw)

    def session(self, realm: str = "personal") -> Path:
        """The folder of this room's one session in `realm`."""
        return lib.one_session(self.home, realm)

    def rows(self, name: str, realm: str = "personal") -> list[dict[str, Any]]:
        """A session file's rows: `transcript`, `cards`, `events`, `requests`, `proposals`, `unshown`, `renders`."""
        return lib.read_jsonl(self.session(realm) / f"{name}.jsonl")

    def meta(self, realm: str = "personal") -> dict[str, Any]:
        return json.loads((self.session(realm) / "session.json").read_text())

    def log(self) -> str:
        path = self.folder / "serve.log"
        return path.read_text(errors="replace") if path.exists() else ""

    def on_disk(self, needle: str) -> list[str]:
        """Every file under this room's folder (the home, the log, the model's requests aside) that holds `needle`."""
        hits = []
        for path in sorted(self.folder.rglob("*")):
            if path.is_file() and path.name != "script.json" and needle.encode() in path.read_bytes():
                hits.append(str(path.relative_to(self.folder)))
        return hits

    async def get(self, path: str) -> tuple[int, str, bytes]:
        """GET `path` from the server: (status, content type, body)."""
        import aiohttp
        async with aiohttp.ClientSession() as http, http.get(self.url + path) as r:
            return r.status, r.headers.get("Content-Type", ""), await r.read()

    def familiar(self, *args: str) -> subprocess.CompletedProcess:
        """Run `familiar <args>` with this room's environment (its home, canons and settings)."""
        return subprocess.run([sys.executable, "-m", "familiar", *args], env=self.environment(), cwd=REPO,
                              capture_output=True, text=True, timeout=60)


def write_people(folder: Path, people: list[dict[str, Any]], photos: dict[str, bytes] | None = None) -> Path:
    """A people file (`{"people": [...]}`) in `folder`, with each photo at its path relative to the file."""
    folder.mkdir(parents=True, exist_ok=True)
    for src, data in (photos or {}).items():
        path = folder / src
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    out = folder / "people.json"
    out.write_text(json.dumps({"people": people}, ensure_ascii=False))
    return out


def local_time(value: Any) -> bool:
    """Whether `value` is a time as PROTOCOL.md writes them: ISO 8601 with this machine's UTC offset."""
    try:
        lib.parse_local(value, "time")
    except AssertionError:
        return False
    return True
