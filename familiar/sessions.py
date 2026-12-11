"""(w12) `familiar sessions` and `familiar stop` (PROTOCOL.md, CLI): the open sessions on this machine, read from their
files, and the server's own end to one that runs on (Dec 3: a session streamed for two hours after its End)."""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from familiar.protocol import (
    BYTES_PER_SAMPLE,
    CANON,
    EXIT_FAILED,
    EXIT_OK,
    REALMS,
    REOPENS,
    SAMPLE_RATE,
    start_id_valid,
)
from familiar.store import AUDIO, EVENTS, SESSION_JSON, familiar_home, read_jsonl

LIVE_S = 60.0              # audio written this recently: the session is live
PORT = 8795                # the deployed server's port (serve.sh) when FAMILIAR_PORT names none
STOP_TIMEOUT = 90.0        # seconds `familiar stop` waits for an answer (the server answers within about 60)
EXIT_UNREACHABLE = 2
EARLIEST = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

# What `familiar sessions` says of each session not finally stopped (PROTOCOL.md, CLI).
RECORDING, PAUSED, AWAY = "recording", "paused", "phone away"
END_ASKED, FINISHING = "end asked", "finishing"
GRACE_CLOSED = "closed by the server; reopens if its phone returns"
ON_DISK = "open on disk; no server holds it"


# --- the server's hold -----------------------------------------------------------------------------------------------

SIGN = "hold.lock"         # (w12) beside audio.pcm while a server holds the session: what `familiar sessions` reads


@dataclass
class Hold:
    """(w12) A server's hold on a session it has open (`hold`)."""
    audio: Any             # audio.pcm, locked exclusively: only a server ever locks it
    sign: Any              # the sign, locked exclusively before it was put in place
    path: Path
    ino: int


def hold(audio: Path) -> Hold | None:
    """(w12) A server holds a session it has open: an exclusive flock on its audio.pcm, which only servers take, so only
    another server's hold refuses it; then the sign beside it (SIGN), a new file locked before it is renamed into place.
    A look (`held_by_server`) locks only the sign, and only a sign a server already locked, so it can neither cost a
    server its hold (the reviewer's flock probe: a look's lock on audio.pcm refused the hold) nor find a held session
    unheld. The kernel lets both go with the process: a sign a crash left is unlocked. None when it cannot be held."""
    try:
        f = open(audio, "rb")
    except OSError:
        return None
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    path = audio.parent / SIGN
    tmp = audio.parent / f".{SIGN}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    sign = None
    try:
        sign = open(tmp, "wb")
        fcntl.flock(sign.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)   # a new file: no one else has it open
        os.replace(tmp, path)
        return Hold(f, sign, path, os.fstat(sign.fileno()).st_ino)
    except OSError:
        for x in (sign, f):
            if x is not None:
                x.close()
        with contextlib.suppress(OSError):
            tmp.unlink()
        return None


def release(held: Hold | None) -> None:
    """The hold let go: its sign leaves (when it is still this hold's), then both locks."""
    if held is None:
        return
    with contextlib.suppress(OSError):
        if held.path.stat().st_ino == held.ino:
            held.path.unlink()
    for f in (held.sign, held.audio):
        with contextlib.suppress(OSError):
            f.close()


def held_by_server(audio: Path) -> bool:
    """(w12) Whether a running server holds this session open (`hold`): its sign is locked. A shared lock on the sign
    alone; never on audio.pcm."""
    try:
        with open(audio.parent / SIGN, "rb") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    return False


# --- familiar sessions -----------------------------------------------------------------------------------------------

def grace_closed(meta: dict[str, Any], events: list[dict[str, Any]]) -> bool:
    """Stopped after the grace period, or *(w12)* as the server shut down, and reopens when its phone returns
    (familiar.server.ended_by_grace)."""
    stops = [e for e in events if e.get("kind") == "stopped"]
    return meta.get("canon") == CANON and bool(stops) and stops[-1].get("reason") in REOPENS


def told_to_end(events: list[dict[str, Any]]) -> bool:
    """(w12) A producer was attached when the server asked the session to end, or attached since: it was sent `end`."""
    attached = asked = told = False
    for e in events:
        kind = e.get("kind")
        if kind in ("started", "reconnect"):
            attached, told = True, told or asked
        elif kind in ("disconnect", "stopped"):
            attached = False
        elif kind == "end_asked":
            asked, told = True, told or attached
    return told


def paused(events: list[dict[str, Any]]) -> bool:
    """Off the record: the last `ai_out` has no `ai_in` after it."""
    out = False
    for e in events:
        if e.get("kind") == "ai_out":
            out = True
        elif e.get("kind") == "ai_in":
            out = False
    return out


def session_state(folder: Path, meta: dict[str, Any], written: float | None, now: float) -> str | None:
    """(w12) What `familiar sessions` says of a session, from its files; None when it is finally stopped (by its phone,
    or sealed: asked to end and stopped), so not listed."""
    events = read_jsonl(folder / EVENTS)
    if meta.get("stopped_at") is not None:
        return GRACE_CLOSED if not meta.get("end_asked") and grace_closed(meta, events) else None
    held = held_by_server(folder / AUDIO)
    if meta.get("end_asked"):
        return FINISHING if held and told_to_end(events) else END_ASKED
    if not held:
        return ON_DISK
    if paused(events):
        return PAUSED
    return RECORDING if written is not None and now - written <= LIVE_S else AWAY


def _when(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return when if when.tzinfo is not None else when.astimezone()


def _local(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="milliseconds")


def _clock(value: Any) -> str:
    when = _when(value)
    if when is None:
        return str(value)
    return f"{when:%a %b} {when.day}, {when:%I:%M:%S %p}".replace(", 0", ", ")


def _length(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _ago(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 90:
        return f"{s} s ago"
    if s < 90 * 60:
        return f"{round(s / 60)} min ago"
    if s < 48 * 3600:
        return f"{s // 3600} h {s % 3600 // 60} min ago"
    return f"{s // 86400} days ago"


def _row(folder: Path, meta: dict[str, Any], realm: str, now: float) -> dict[str, Any] | None:
    try:
        st = (folder / AUDIO).stat()
        written, size = st.st_mtime, st.st_size
    except OSError:
        written, size = None, 0
    said = session_state(folder, meta, written, now)
    if said is None:
        return None
    rate = meta.get("sample_rate")
    if not isinstance(rate, int) or isinstance(rate, bool) or rate <= 0:
        rate = SAMPLE_RATE
    asked = meta.get("end_asked")
    return {"session_id": str(meta.get("session_id") or folder.name), "realm": meta.get("realm") or realm,
            "agent": meta.get("agent"), "started_at": meta.get("started_at"), "began_at": meta.get("began_at"),
            "state": said, "end_asked": asked if isinstance(asked, dict) else None,
            "audio_written_at": _local(written) if written is not None else None,
            "audio_s": round(size // BYTES_PER_SAMPLE / rate, 1),
            "live": written is not None and now - written <= LIVE_S, "path": str(folder)}


def open_sessions(home: Path | None = None, now: float | None = None) -> list[dict[str, Any]]:
    """Every session not finally stopped, in both realms, newest first: open (`stopped_at` null), or closed after the
    grace period (it reopens when its phone returns). Each with its state (`state`) and its last audio: when audio.pcm
    was last written (local) and its length in seconds; `live` when that was in the last LIVE_S."""
    root = home or familiar_home()
    now = time.time() if now is None else now
    rows = []
    for realm in REALMS:
        for path in (root / realm / "sessions").glob(f"*/*/{SESSION_JSON}"):
            try:
                meta = json.loads(path.read_text())
            except (OSError, ValueError) as e:
                print(f"familiar: skipped {path}: {e}", file=sys.stderr)
                continue
            row = _row(path.parent, meta, realm, now) if isinstance(meta, dict) else None
            if row is not None:
                rows.append(row)
    rows.sort(key=lambda r: (_when(r["started_at"]) or EARLIEST, r["session_id"]), reverse=True)
    return rows


RECENT_DAYS = 2   # (w17) the day folders of each realm the one-phone scan reads: a phone's return comes within hours


def recent_open(home: Path | None = None) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """(w17) The sessions FAMILIAR_ONE_PHONE weighs at a start, from the newest RECENT_DAYS day folders of each realm:
    each open one (`stopped_at` null, or closed by the server: it reopens when its phone returns) that is not asked to
    end nor an ended recording's upload, as `{session_id, path, meta, written, stopped_by}` (`written`: when audio.pcm
    was last written, epoch seconds, or None; `stopped_by`: its last stop's reason, None when open). A session whose
    files cannot be read is skipped and named, `(path, why)`, so one bad file never stops the others being weighed."""
    root = home or familiar_home()
    rows: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for realm in REALMS:
        days = sorted((root / realm / "sessions").glob("*"), reverse=True)[:RECENT_DAYS]
        for path in (p for day in days for p in day.glob(f"*/{SESSION_JSON}")):
            try:
                meta = json.loads(path.read_text())
                if not isinstance(meta, dict) or meta.get("end_asked") or meta.get("ended") is True:
                    continue
                stopped_by = None
                if meta.get("stopped_at") is not None:
                    events = read_jsonl(path.parent / EVENTS)
                    if not grace_closed(meta, events):
                        continue
                    stopped_by = [e for e in events if e.get("kind") == "stopped"][-1].get("reason")
                try:
                    written: float | None = (path.parent / AUDIO).stat().st_mtime
                except FileNotFoundError:
                    written = None
            except (OSError, ValueError) as e:
                skipped.append((str(path.parent), repr(e)))
                continue
            rows.append({"session_id": str(meta.get("session_id") or path.parent.name), "path": str(path.parent),
                         "meta": meta, "written": written, "stopped_by": stopped_by})
    return rows, skipped


def show(rows: list[dict[str, Any]], root: Path, now: float) -> str:
    if not rows:
        return f"No open sessions under {root}."
    out = [f"{len(rows)} open session{'s' if len(rows) != 1 else ''} under {root}, newest first:"]
    for r in rows:
        out.append("")
        out.append(f"{r['session_id']} · {r['realm']} · {r['agent']} · {r['state']}")
        began = f"; the phone began {_clock(r['began_at'])}" if r.get("began_at") else ""
        out.append(f"  started {_clock(r['started_at'])}{began}")
        if r.get("end_asked"):
            out.append(f"  end asked {_clock(r['end_asked'].get('at'))}")
        written = _when(r["audio_written_at"])
        if written is None:
            out.append("  no audio file")
        else:
            out.append(f"  audio {_length(r['audio_s'])} ({r['audio_s']} s), last written "
                       f"{_clock(r['audio_written_at'])} ({_ago(now - written.timestamp())})")
    out.append("")
    out.append("End one from the server: familiar stop <session_id>")
    return "\n".join(out)


def sessions_main(args: argparse.Namespace) -> int:
    root, now = familiar_home(), time.time()
    rows = open_sessions(root, now)
    if args.json:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
    else:
        print(show(rows, root, now))
    return EXIT_OK


# --- familiar stop -------------------------------------------------------------------------------------------------

def _json(data: bytes) -> Any:
    try:
        return json.loads(data)
    except ValueError:
        return None


def _timed_out(e: OSError) -> bool:
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def post_stop(sid: str, port: int, timeout: float = STOP_TIMEOUT) -> tuple[int, Any]:
    """POST /sessions/<sid>/stop to the server on this machine: over TLS first (the deployed server's certificate names
    the tailnet host, not 127.0.0.1, so it is not checked), then plain HTTP. No proxy. Returns (status, JSON body or
    None); raises OSError when neither answers, at once on a timeout (the stop may be under way)."""
    tls = ssl.create_default_context()
    tls.check_hostname = False
    tls.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls))
    last: OSError | None = None
    for scheme in ("https", "http"):
        req = urllib.request.Request(f"{scheme}://127.0.0.1:{port}/sessions/{sid}/stop", data=b"", method="POST")
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.status, _json(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())
        except OSError as e:
            if _timed_out(e):
                raise
            last = e
    assert last is not None
    raise last


def stop_main(args: argparse.Namespace) -> int:
    sid = args.session_id
    try:
        port = args.port if args.port is not None else int(os.environ.get("FAMILIAR_PORT") or PORT)
    except ValueError:
        print(f"familiar stop: FAMILIAR_PORT {os.environ.get('FAMILIAR_PORT')!r} is not a port", file=sys.stderr)
        return EXIT_UNREACHABLE
    if not start_id_valid(sid):
        print(f"No session {sid!r}: a session id is 1 to 64 of A-Z, a-z, 0-9, _ and -.")
        return EXIT_FAILED
    try:
        status, body = post_stop(sid, port)
    except OSError as e:
        why = (f"no answer within {STOP_TIMEOUT:g} s; the stop may still be under way (familiar sessions shows it)"
               if _timed_out(e) else f"no server answers on 127.0.0.1:{port} ({e})")
        print(f"familiar stop: {why}", file=sys.stderr)
        return EXIT_UNREACHABLE
    body = body if isinstance(body, dict) else {}
    state, at, why = body.get("state"), _clock(body.get("stopped_at")), body.get("reason")
    left = (" It is an app that cannot end when the server asks: what it recorded and had not sent stays on the phone."
            if body.get("audio_left_on_phone") else "")
    said = {
        (200, "stopped"): (f"Stopped {sid} at {at} ({why}): its phone ended it and sent all it recorded; its files "
                           "are written." if not left else
                           f"Stopped {sid} at {at} ({why}): its phone was told `stopped`; its files are written."
                           + left),
        (202, "ending"): (f"Ending {sid} ({why}): its phone was asked to end and is sending what it recorded; the "
                          "server writes its files once the phone stops it (familiar sessions says finishing until "
                          "then)."),
        (202, "asked"): (f"Asked {sid} to end ({why}): its phone is away. When it comes back, an app that ends when "
                         "asked sends what it recorded and stops the session (familiar sessions says end asked until "
                         "then); the 0.7 app is told `stopped`, and what it had not sent stays on the phone."),
        (202, "stopping"): (f"Stopping {sid} ({why}): it takes no more audio, and the server is still writing its "
                            "files; familiar sessions no longer lists it once they are written." + left),
        (200, "sealed"): (f"Sealed {sid} at {at} ({why}): no server held it open. If its phone comes back, an app "
                          "that ends when asked sends what it recorded and the session ends; an older one is told "
                          "`stopped`."),
    }.get((status, state))
    if said is not None:
        print(said)
        return EXIT_OK
    if status == 409 and state == "held":
        print(f"Session {sid} is held open by another server on this machine, not the one on port {port}; nothing "
              "changed. Ask that server: familiar stop <session_id> --port <its port>.")
        return EXIT_FAILED
    if status == 404 and state in ("unknown", "stopped", "stopping"):
        print({"unknown": f"The server knows no session {sid}; nothing changed.",
               "stopped": f"Session {sid} already stopped at {at}; nothing changed.",
               "stopping": f"Session {sid} is already stopping; nothing changed."}[state])
        return EXIT_FAILED
    if status == 403:
        print(f"familiar stop: the server refused: {body.get('error')}", file=sys.stderr)
        return EXIT_UNREACHABLE
    print(f"familiar stop: the server on port {port} answered {status} and does not take stops (a build before w12?)",
          file=sys.stderr)
    return EXIT_UNREACHABLE
