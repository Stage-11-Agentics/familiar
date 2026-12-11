"""The session folder (PROTOCOL.md): $FAMILIAR_HOME/<realm>/sessions/<YYYY-MM-DD>/<session_id>/.

A company session writes nothing outside $FAMILIAR_HOME/company/. Times are local with their offset.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import secrets
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from familiar.protocol import BYTES_PER_SAMPLE, DECIDE_BY, REALMS, SAMPLE_RATE, local_date, now_local

SESSION_JSON = "session.json"
AUDIO = "audio.pcm"
TRANSCRIPT = "transcript.jsonl"
CARDS = "cards.jsonl"
EVENTS = "events.jsonl"
REQUESTS = "requests.jsonl"
RENDERS = "renders.jsonl"
PROPOSALS = "proposals.jsonl"
UNSHOWN = "unshown.jsonl"   # (w8) every model reply that showed nothing, and why
DECISIONS = "decisions.jsonl"  # (w13) every look and decision of either lane (the model, Jev); made by its first row
FEEDBACK_ITEMS = "feedback.jsonl"   # (w12) his feedback items for the Captain, with the lines just before each
MARKS = "marks.jsonl"               # (w12) the moments he marked ("mark that"), with the 90 s before each
MORE_ANSWERS = "more.jsonl"   # (w13) the answer to each `more`, by its ref
PHONE_WORDS = "words.jsonl"   # (w16) the phone's own words as they came, and the lines of Atlas's they matched


def familiar_home() -> Path:
    return Path(os.environ.get("FAMILIAR_HOME", "~/.familiar")).expanduser()


def realm_root(realm: str, home: Path | None = None) -> Path:
    if realm not in REALMS:
        raise ValueError(f"realm {realm!r} is not one of {REALMS}")
    return (home or familiar_home()) / realm


def new_session_id() -> str:
    """Sortable by start time, unique: 20261115-174012-a1b2c3."""
    stamp = now_local()[:19].replace("-", "").replace(":", "").replace("T", "-")
    return f"{stamp}-{secrets.token_hex(3)}"


_ROWS_LOCKS: dict[str, threading.Lock] = {}
_ROWS_GUARD = threading.Lock()


def rows_lock(path: Path) -> threading.Lock:
    """(d3; Astra on 9ea22921, item 10) The lock a JSONL file's appends share, in this process, with a strike's last
    look at it before its rewrite replaces it (`strike.rewrite`): a row a thread appends then (the digest's clock) waits
    for the new file, never goes into the one replaced."""
    key = os.path.abspath(path)
    with _ROWS_GUARD:
        return _ROWS_LOCKS.setdefault(key, threading.Lock())


APPEND_WAIT_S = 5.0        # (d3; Astra on 1a756d96, item 11) how long an append waits for a strike to let go


@contextlib.contextmanager
def folder_lock(path: Path, wait: float) -> Iterator[bool]:
    """(d3; Astra on 1a756d96, item 11) An exclusive `flock` on the folder a JSONL file is in, shared with every
    process: the lock its appends (`append_jsonl`) and a strike's last look and rename (`strike.rewrite`) take. On the
    folder, not the file: the file is replaced by the rename, and some files' own flock is their writers' lock already
    (digest.jsonl's numbering, notes.jsonl). Polled, never a blocking wait (a blocking lock busy-waits in macOS's
    kernel), `wait` seconds at most; yields whether it is held."""
    try:
        fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        yield False
        return
    try:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(0.002)
        yield True
    finally:
        os.close(fd)                                      # its lock with it


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    """Appends one whole row. A write that fails (a full disk) raises and leaves nothing of it, so what is written
    next never joins half a row and the file stays readable. *(d3)* Under `rows_lock`; *(Astra on 1a756d96, item 11)*
    and under its folder's `folder_lock`, which a strike rewriting the file holds across its last look and the rename
    (`strike.rewrite`), in every process: the file is opened once it is had, so a row never goes into a file a
    strike replaced. One that cannot have it in APPEND_WAIT_S is written without it, as before."""
    data = memoryview((json.dumps(row, ensure_ascii=False) + "\n").encode())
    with rows_lock(path), folder_lock(path, APPEND_WAIT_S), open(path, "ab", buffering=0) as f:
        start = os.fstat(f.fileno()).st_size
        try:
            while data:
                data = data[f.write(data):]
        except OSError:
            with contextlib.suppress(OSError):
                f.truncate(start)
            raise


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class Session:
    """One session's folder. Every write is an append except session.json, which is replaced atomically."""

    def __init__(self, path: Path, meta: dict[str, Any]):
        self.path = path
        self.meta = meta

    @property
    def session_id(self) -> str:
        return self.meta["session_id"]

    @property
    def realm(self) -> str:
        return self.meta["realm"]

    @classmethod
    def create(cls, realm: str, agent: str, canon: str, input_: str, *, sample_rate: int = SAMPLE_RATE,
               mode: str = "talk", home: Path | None = None, session_id: str | None = None,
               path: Path | None = None, decide_by: str = DECIDE_BY[0]) -> "Session":
        """A new session folder. `path` overrides the store layout (`familiar listen --out`). *(w13)* `decide_by`: who
        the session asks to decide (switches are `decide` events)."""
        sid = session_id or new_session_id()
        d = path or realm_root(realm, home) / "sessions" / local_date() / sid
        d.mkdir(parents=True, exist_ok=True)
        meta = {"session_id": sid, "realm": realm, "agent": agent, "canon": canon, "mode": mode, "input": input_,
                "sample_rate": sample_rate, "started_at": now_local(), "stopped_at": None, "decide_by": decide_by}
        s = cls(d, meta)
        s.write_meta()
        (d / AUDIO).touch()
        for name in (TRANSCRIPT, CARDS, EVENTS, REQUESTS, RENDERS, PROPOSALS, UNSHOWN):
            (d / name).touch()
        return s

    @classmethod
    def open(cls, path: Path) -> "Session":
        return cls(path, json.loads((path / SESSION_JSON).read_text()))

    @classmethod
    def find(cls, session_id: str, home: Path | None = None) -> "Session | None":
        """The session with this id in any realm, or None. Ids never contain path separators."""
        if not session_id or "/" in session_id or session_id.startswith("."):
            return None
        for realm in REALMS:
            for p in sorted((realm_root(realm, home) / "sessions").glob(f"*/{session_id}/{SESSION_JSON}")):
                return cls.open(p.parent)
        return None

    @classmethod
    def latest(cls, home: Path | None = None) -> "Session | None":
        found = []
        for realm in REALMS:
            found += (realm_root(realm, home) / "sessions").glob(f"*/*/{SESSION_JSON}")
        if not found:
            return None
        return cls.open(max(found, key=lambda p: (p.parent.parent.name, p.parent.name)).parent)

    def write_meta(self) -> None:
        tmp = self.path / (SESSION_JSON + ".tmp")
        tmp.write_text(json.dumps(self.meta, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path / SESSION_JSON)

    # audio ---------------------------------------------------------------------------------------------------

    def samples(self) -> int:
        """Samples stored so far (the next sample index the session accepts)."""
        p = self.path / AUDIO
        return p.stat().st_size // BYTES_PER_SAMPLE if p.exists() else 0

    def append_audio(self, pcm: bytes, *, sync: bool = True) -> int:
        """Append whole samples and fsync. Returns the new sample count."""
        with open(self.path / AUDIO, "ab") as f:
            f.write(pcm)
            f.flush()
            if sync:
                os.fsync(f.fileno())
        return self.samples()

    def read_audio(self, start_sample: int = 0, end_sample: int | None = None) -> bytes:
        with open(self.path / AUDIO, "rb") as f:
            f.seek(start_sample * BYTES_PER_SAMPLE)
            n = -1 if end_sample is None else (end_sample - start_sample) * BYTES_PER_SAMPLE
            return f.read(n)

    # rows ----------------------------------------------------------------------------------------------------

    def append(self, name: str, row: dict[str, Any]) -> None:
        append_jsonl(self.path / name, row)

    def rows(self, name: str) -> list[dict[str, Any]]:
        return read_jsonl(self.path / name)

    def stop(self, spend: dict[str, Any] | None = None) -> None:
        self.meta["stopped_at"] = now_local()
        if spend is not None:
            self.meta["spend"] = spend
        self.write_meta()


def spend_summary(requests: list[dict[str, Any]], started_at: str, stopped_at: str) -> dict[str, Any]:
    """session.json `spend`: {usd, usd_per_hour, requests} over the session's wall time."""
    import datetime as dt

    usd = round(sum(float(r.get("usd") or 0) for r in requests), 6)
    hours = (dt.datetime.fromisoformat(stopped_at) - dt.datetime.fromisoformat(started_at)).total_seconds() / 3600
    per_hour = round(usd / hours, 6) if hours > 0 else 0.0
    return {"usd": usd, "usd_per_hour": per_hour, "requests": len(requests)}
