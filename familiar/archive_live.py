"""(w18) Each session to the archive at its stop, and every 90 minutes while it is open (Atin, Dec 3: "I want to make
sure that we're streaming the audio off the phone to Vela, maybe 90-minute chunks ... when a session ends, that's
really when I want to start uploading it. What I want to avoid is running a recorder for 10 hours.").

Each copy is `familiar archive --session <realm>/sessions/<day>/<id>` (`familiar.archive`): the nightly run's own
verified path, a point-in-time clone of the session's files, rsync through the destination's marker, sha256 on both
sides and the copy recorded in state.json, so the nightly `--due` (which still runs) finds it settled. It runs as a
subprocess of the server, niced and one at a time (the archive takes one run per FAMILIAR_HOME), never awaited by the
live loop, so transcription, cards and a stop never wait on it. Its start and its result are JSON lines in the
server's log (`archive_live`); a copy that fails (the destination away, the nightly run holding the lock for more
than the 30 minutes a copy waits for it, `familiar.archive.SESSION_LOCK_WAIT_S`) is logged and left for the nightly
run.

Each copy runs in a process group of its own (`start_new_session`): the command and everything it starts (rsync, ssh).
A copy that is ended (its timeout, or the server's stop) is ended whole: SIGTERM to the group, SIGKILL to what is left
of it after KILL_AFTER_S, and the command reaped, so no transfer outlives the run lock it was started under (the Merge
Captain on 63f9cf40, item 1). The server's stop never waits for a copy: one under way is cut at once (item 2).

FAMILIAR_ARCHIVE_LIVE: `on` (or `1`, `yes`, `true`); unset or anything else is off. On, it copies to
FAMILIAR_ARCHIVE_DEST (and FAMILIAR_ARCHIVE_SUDO) as the nightly run does; with no destination it does nothing. The
deploy turns it on and gives the default root's server the nightly run's destination.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from familiar import archive as farchive

SWITCH = "FAMILIAR_ARCHIVE_LIVE"
EVERY_S = 90 * 60.0          # wall time between two copies of an open session
LOOK_S = 60.0                # how often an open session looks at the wall clock for its next copy
TIMEOUT_S = 3 * 3600.0       # a copy that takes longer is ended, and left for the nightly run
CLOSE_WAIT_S = 0.0           # at the server's stop a copy under way is cut at once: the nightly run takes it
KILL_AFTER_S = 0.5           # a copy ended: SIGTERM to its process group, SIGKILL to what is left of it after this
NICE = 10
TREE = Path(__file__).resolve().parent.parent   # `python -m familiar` run from here is this server's own code


def on() -> bool:
    """Whether FAMILIAR_ARCHIVE_LIVE is on."""
    return (os.environ.get(SWITCH) or "").strip().lower() in ("on", "1", "yes", "true")


def destination() -> str | None:
    """FAMILIAR_ARCHIVE_DEST, or None when it is unset or empty."""
    return (os.environ.get("FAMILIAR_ARCHIVE_DEST") or "").strip() or None


def last_json(text: str) -> dict[str, Any] | None:
    """The command's summary: its last stdout line that is a JSON object."""
    for line in reversed(text.splitlines()):
        if line.startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None


class Shipper:
    """The server's copies of its sessions to the archive: one at a time, each a niced subprocess."""

    def __init__(self, home: Path, dest: str, log: Callable[..., None]) -> None:
        self.home = home
        self.dest = dest
        self.log = log
        self.turn = asyncio.Lock()
        self.waiting: dict[str, str] = {}             # sessions with a copy waiting its turn, and why it goes
        self.tasks: set[asyncio.Task] = set()
        self.proc: asyncio.subprocess.Process | None = None
        self.closed = False

    @classmethod
    def from_env(cls, log: Callable[..., None]) -> "Shipper | None":
        """A shipper when FAMILIAR_ARCHIVE_LIVE is on and FAMILIAR_ARCHIVE_DEST names a destination; else None (a
        destination that does not read is logged once, and the nightly run says the same)."""
        dest = destination()
        if not on() or dest is None:
            return None
        try:
            farchive.split_dest(dest)
        except farchive.ArchiveError as e:
            log("archive_live", step="off", error=str(e))
            return None
        return cls(farchive.familiar_home(), dest, log)

    def argv(self, unit: str) -> list[str]:
        nice = shutil.which("nice")
        return [*([nice, "-n", str(NICE)] if nice else []), sys.executable, "-m", "familiar", "archive", "--session",
                unit]

    def ship(self, folder: Path, sid: str, why: str) -> asyncio.Task | None:
        """Copies the session in `folder` after any copy under way (`why`: `stopped` at its stop, `open` while it is
        open). None, and nothing more, when the shipper is closed, the folder is not under FAMILIAR_HOME, or a copy of
        it is already waiting its turn (that one takes its files as they are then, and goes as `stopped` once the
        session has stopped)."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:                              # no loop to run it on: the nightly run takes it
            return None
        if self.closed:
            return None
        try:
            unit = folder.resolve().relative_to(self.home.resolve()).as_posix()
        except (OSError, ValueError):
            self.log("archive_live", step="skipped", session=sid, why=why,
                     error=f"{folder} is not under FAMILIAR_HOME {self.home}")
            return None
        if unit in self.waiting:
            if why == "stopped":
                self.waiting[unit] = why
            return None
        self.waiting[unit] = why
        task = loop.create_task(self.copy(unit, sid, why))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def copy(self, unit: str, sid: str, why: str) -> dict[str, Any]:
        """One copy, in its turn: `familiar archive --session` as a subprocess, its start and result logged. Returns
        the result line."""
        record: dict[str, Any] = {"session": sid, "why": why, "unit": unit, "dest": self.dest}
        left = "the server is stopping; the nightly run takes it"
        try:
            await self.turn.acquire()
        except asyncio.CancelledError:
            record["why"] = self.waiting.pop(unit, why)
            self.log("archive_live", step="left", error=left, **record)
            raise
        try:
            record["why"] = self.waiting.pop(unit, why)
            if self.closed:
                record.update(step="left", error=left)
                self.log("archive_live", **record)
                return record
            return await self.run(unit, record)
        finally:
            self.turn.release()

    async def run(self, unit: str, record: dict[str, Any]) -> dict[str, Any]:
        """The copy itself, in its turn: started, waited on (never by the live loop) and logged with its result."""
        self.log("archive_live", step="start", **record)
        t0 = time.monotonic()
        out, err, code, why_not = b"", b"", None, None
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *self.argv(unit), cwd=TREE, env={**os.environ, "FAMILIAR_HOME": str(self.home)},
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True)                   # its own process group: rsync and ssh end with it
            out, err = await asyncio.wait_for(self.proc.communicate(), TIMEOUT_S)
            code = self.proc.returncode
        except asyncio.TimeoutError:
            await self.end()
            why_not = f"no result in {TIMEOUT_S:g} s; ended"
        except asyncio.CancelledError:
            await self.end()
            record.update(step="cut", took_s=round(time.monotonic() - t0, 1),
                          error="left at the server's stop; the nightly run takes it")
            self.log("archive_live", **record)
            raise
        except OSError as e:
            why_not = f"could not start: {e}"
        finally:
            self.proc = None
        result = last_json(out.decode(errors="replace"))
        ok = code == 0 and why_not is None
        step = ("settled" if result and result.get("settled") else "copied") if ok else "failed"
        record.update(step=step, took_s=round(time.monotonic() - t0, 1), exit=code, result=result)
        if not ok:
            record["error"] = why_not or err.decode(errors="replace").strip()[-600:]
        self.log("archive_live", **record)
        return record

    async def end(self) -> None:
        """Ends the copy under way whole: SIGTERM to its process group (the command, its rsync and ssh), SIGKILL to
        what is left of the group after KILL_AFTER_S, and the command reaped. Never longer than about twice
        KILL_AFTER_S."""
        proc = self.proc
        if proc is None:
            return
        group = proc.pid                                  # start_new_session: the command leads its own group
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(group, sig)
            except (ProcessLookupError, PermissionError):  # the group is gone (macOS says EPERM for one of zombies)
                pass
            try:
                await asyncio.wait_for(proc.wait(), KILL_AFTER_S)
            except asyncio.TimeoutError:
                pass

    async def close(self, wait_s: float = CLOSE_WAIT_S) -> None:
        """At the server's stop: nothing new starts, a copy under way has `wait_s` to finish (none: it is cut at once,
        so his phone's next server never waits on a copy), and then it and those still waiting are ended (each logged;
        the nightly run takes them)."""
        self.closed = True
        pending = set(self.tasks)
        if pending and wait_s > 0:
            _, pending = await asyncio.wait(pending, timeout=wait_s)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
