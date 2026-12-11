"""`familiar archive`: copy sessions to FAMILIAR_ARCHIVE_DEST and verify them by sha256 (PROTOCOL.md, S8b).

`--day D [--verify]` copies the day's session folders. `--due` *(w11)* is the nightly job's command: every session of
the days up to the day just ended (`--until`, default yesterday) whose verified copy is missing or older than the
session itself, always verified. *(w14)* Everything a realm keeps beside its sessions goes the same way: each day's
own folder, `<realm>/days/<day>/`, every other top-level folder whole (`attended/`, `morning-star/`, `digests/`, ...),
and the realm's own files (`my-day.json`). Each is copied, verified, and copied again whenever a file there changes,
also long after its day ended, to the same path under the destination. A file that cannot be read, or a folder that
cannot be listed, fails its own unit, never the night. A symlink is never followed: only what is in FAMILIAR_HOME goes.
`--session <realm>/sessions/<day>/<id>` *(w18)* copies that one session the same way, always verified and recorded,
and skips it when its recorded copy is as it is: the server runs it at each stop and every 90 minutes of an open
session (`familiar.archive_live`), and the nightly `--due` finds those copies settled. One run at a time per
FAMILIAR_HOME (the run lock): `--session` waits for another run's lock, trying it every LOCK_POLL_S for up to
SESSION_LOCK_WAIT_S, so a session stopped while the nightly run copies goes once it is done, not a day later (the
verifier of 63f9cf40); `--day` and `--due` fail at once, as they always have.

DEST is `host:/abs/path` (over ssh, rsync) or an absolute local directory. Its root is made once, by hand, and holds
the marker `.familiar-archive` (MARKER_TEXT); `familiar archive` never makes either. On a host, rsync runs through
the marker itself (`sh <root>/.familiar-archive`), so a copy cannot start unless the folder holding it is there: a
sealed dataset that is not mounted (an encrypted volume after a reboot) or a mistyped path fails, rather than filling
an unsealed disk. Each session folder lands at `<path>/<realm>/sessions/<day>/<session_id>/`, so a company session
stays under company/. With FAMILIAR_ARCHIVE_SUDO=1 the destination's side (its check, rsync, the hashing) runs as root
through `sudo -n`, for a root only root may enter. Nothing on the destination is ever deleted.

What is copied is a point-in-time clone of each session's files (APFS clonefile, else a plain copy; a `*.tmp` file
mid-rename is left out) under $FAMILIAR_HOME/archive/, so a session still being written is copied as it was at one
moment and verified against that moment. A verified copy is recorded in $FAMILIAR_HOME/archive/state.json with the
session's fingerprint (each file's path, size and modification time) taken just before the clone. `--due` copies a
session again whenever its fingerprint has changed, at any age, so the copy that stands is the one taken after the
session's last write. A session copied again is sent whole (rsync `-I`: nothing skipped for its size and time).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from familiar.protocol import CANON, REOPENS

REALMS = ("personal", "company")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30",
       "-o", "ServerAliveCountMax=10"]
RSYNC_STALL = 600              # seconds without progress before rsync gives up
HASH_TIMEOUT = 3600            # seconds the destination may take to hash what was copied
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
SESSION_UNIT = re.compile(r"(personal|company)/sessions/\d{4}-\d{2}-\d{2}/[A-Za-z0-9_-][A-Za-z0-9_.-]*")   # (w18)
GRACE_REASON = "producer never returned"   # familiar.server.GRACE_REASON: a session stopped so is still open
STATE_DIR = "archive"          # under FAMILIAR_HOME: state.json, the run lock, and the clones while a run copies
SESSION_LOCK_WAIT_S = 30 * 60.0   # (w18) how long `--session` (a live copy) waits for another run's lock
LOCK_POLL_S = 1.0              # (w18) how often a run that waits tries the lock again (never a blocking flock)
MARKER = ".familiar-archive"   # in the destination's root: proof it is the archive, and the rsync a copy runs through
MARKER_TEXT = ("# The root of a Familiar session archive (PROTOCOL.md, S8b). `familiar archive` runs rsync through\n"
               "# this file, so nothing is copied unless the folder holding it is there (its dataset mounted).\n"
               'exec rsync "$@"\n')
SAFE_PATH = re.compile(r"/[A-Za-z0-9._/-]*")


class ArchiveError(Exception):
    pass


def familiar_home() -> Path:
    return Path(os.environ.get("FAMILIAR_HOME") or "~/.familiar").expanduser()


def split_dest(dest: str) -> tuple[str | None, str]:
    """`host:/path` -> (host, path); a plain path -> (None, path). A leading `/`, `./` or `~` is a local path. Both
    must be absolute, a host's path plain (letters, digits, `._/-`), and a host never an option."""
    if dest.startswith(("/", "./", "../", "~")) or ":" not in dest:
        local = Path(dest).expanduser()
        if not local.is_absolute():
            raise ArchiveError(f"FAMILIAR_ARCHIVE_DEST must be an absolute directory, got {dest!r}")
        return None, str(local)
    host, _, root = dest.partition(":")
    if not host or host.startswith("-") or not SAFE_PATH.fullmatch(root):
        raise ArchiveError(f"FAMILIAR_ARCHIVE_DEST must be host:/path (an absolute, plain path), got {dest!r}")
    return host, root.rstrip("/") or "/"


def sudo_wanted() -> bool:
    return os.environ.get("FAMILIAR_ARCHIVE_SUDO", "").strip().lower() in ("1", "true", "yes")


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# --- what there is to copy -------------------------------------------------------------------------------------------


def subfolders(folder: Path) -> list[Path] | None:
    """*(w14)* `folder`'s own folders by name (a symlink is not one); `[]` when it is not there, `None` when it cannot
    be listed or entered."""
    try:
        return [p for p, mode in entries(folder) if stat.S_ISDIR(mode)]
    except OSError:
        return None


def realms(home: Path) -> list[Path]:
    """*(w14)* The realm folders whose sessions and days can be looked for. One that cannot be listed or entered is
    left to its own unit, `<realm>` (beside), which fails and names it."""
    return [home / realm for realm in REALMS if subfolders(home / realm) is not None]


def is_session(folder: Path) -> bool:
    """`folder` holds a session.json. *(w14)* One that cannot be entered to tell is taken for a session, so it fails as
    one (named, tried again) rather than the night."""
    try:
        os.stat(folder / "session.json")
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        pass
    return True


def day_sessions_of(day: Path) -> list[Path]:
    """The day's sessions. *(w14)* When the day's folder cannot be listed or entered, it is taken for one session."""
    found = subfolders(day)
    return [day] if found is None else [p for p in found if is_session(p)]


def sessions_of(home: Path, keep: Callable[[str], bool]) -> list[Path]:
    """Every session of the days `keep` takes, oldest day first. *(w14)* A folder on the way that cannot be listed or
    entered (`<realm>/sessions/`, a day's, a session's own) is taken for a session, so it fails as one: named, exit 1,
    tried again the next night; never the night, never the sessions in it unseen."""
    out: list[Path] = []
    for r in realms(home):
        days = subfolders(r / "sessions")
        if days is None:
            out.append(r / "sessions")
            continue
        for day in days:
            if DAY.fullmatch(day.name) and keep(day.name):
                out += day_sessions_of(day)
    return out


def day_sessions(home: Path, day: str) -> list[Path]:
    return sessions_of(home, lambda d: d == day)


def sessions_until(home: Path, until: str) -> list[Path]:
    """Every session of every day up to and including `until`, oldest day first."""
    return sessions_of(home, lambda d: d <= until)


def holding(d: Path, home: Path | None = None) -> Path | None:
    """`d` when it is a folder holding a file to copy, or a folder it cannot list (which fails the unit, not unseen)."""
    if not d.is_dir():
        return None
    files, closed = unit_listing(d, home)
    return d if files or closed else None


def beside(home: Path) -> list[Path]:
    """*(w14)* Everything a realm keeps beside its sessions and day folders: each other top-level folder, whole (the
    talks attended, Morning Stars, the night's requests, pages, the energy scale, leave, promise drafts, digests, and
    whatever a later wave adds), and the realm's own files (`my-day.json`, `leave.json`) as one more unit."""
    out: list[Path] = []
    for realm in REALMS:
        r = home / realm
        if not r.is_dir():
            continue
        try:
            found = entries(r)
        except OSError:
            found = []                                    # the realm's own unit, below, fails and names it
        out += [d for d, mode in found
                if stat.S_ISDIR(mode) and d.name not in ("sessions", "days") and holding(d) is not None]
        if holding(r, home) is not None:
            out.append(r)
    return out


def day_folders(home: Path, keep: Callable[[str], bool]) -> list[Path]:
    """*(w14)* Each `<realm>/days/<day>/` of the days `keep` takes that holds something, oldest first. When
    `<realm>/days/` cannot be listed or entered, it is taken for one unit, which fails, named."""
    out: list[Path] = []
    for r in realms(home):
        days = subfolders(r / "days")
        if days is None:
            out.append(r / "days")
            continue
        out += [d for d in days if DAY.fullmatch(d.name) and keep(d.name) and holding(d) is not None]
    return out


def folders_of_day(home: Path, day: str) -> list[Path]:
    """*(w14)* The day's own folders, `<realm>/days/<day>/`, and everything else beside the sessions."""
    return day_folders(home, lambda d: d == day) + beside(home)


def folders_until(home: Path, until: str) -> list[Path]:
    """*(w14)* Every day folder up to and including `until`, oldest day first, and everything else beside the
    sessions."""
    return day_folders(home, lambda d: d <= until) + beside(home)


def is_folder(home: Path, d: Path) -> bool:
    """Kept beside the sessions (a day folder, another folder, or a realm's own files), not a session."""
    return d.relative_to(home).parts[1:2] != ("sessions",)


def entries(folder: Path) -> list[tuple[Path, int]]:
    """*(w14)* `folder`'s entries by name, each with its own mode (a symlink's, never its target's). A folder or entry
    gone meanwhile is left out; a folder that cannot be listed (mode 000) or entered (0600) raises OSError."""
    try:
        with os.scandir(folder) as it:
            names = sorted(e.name for e in it)
    except (FileNotFoundError, NotADirectoryError):
        return []
    out: list[tuple[Path, int]] = []
    for name in names:
        with contextlib.suppress(FileNotFoundError, NotADirectoryError):
            out.append((folder / name, os.lstat(folder / name).st_mode))
    return out


def listing(d: Path, deep: bool = True) -> tuple[list[Path], dict[Path, str]]:
    """*(w14)* (files, {folder: why} for each folder that cannot be listed or entered): every file under `d`, or with
    `deep` False its own only, less a `*.tmp` about to be renamed over one of them. A symlink is neither followed nor
    kept, so every file is inside FAMILIAR_HOME."""
    files: list[Path] = []
    closed: dict[Path, str] = {}
    folders = [d]
    while folders:
        folder = folders.pop()
        try:
            found = entries(folder)
        except OSError as e:
            closed[folder] = e.strerror or str(e)
            continue
        for p, mode in found:
            if stat.S_ISREG(mode) and not p.name.endswith(".tmp"):
                files.append(p)
            elif deep and stat.S_ISDIR(mode):
                folders.append(p)
    return sorted(files), closed


def unit_listing(d: Path, home: Path | None = None) -> tuple[list[Path], dict[Path, str]]:
    """A unit's files and the folders in it that cannot be listed: a realm's own (top level only) when `d` is a realm
    folder of `home`, else all under `d`."""
    return listing(d, deep=home is None or d.parent != home)


def unit_files(d: Path, home: Path | None = None) -> list[Path]:
    return unit_listing(d, home)[0]


def unit_of(rel: str, units: set[str]) -> str:
    """The unit a file or folder (relative to the home) belongs to: the nearest of it and its folders that is one."""
    path = PurePosixPath(rel)
    return next((str(p) for p in (path, *path.parents) if str(p) in units), rel)


def inside(home: Path, d: Path) -> bool:
    """*(w14)* `d` is reached from FAMILIAR_HOME through no symlink, so what is under it is in the home."""
    return d.resolve() == home.resolve() / d.relative_to(home)


def files_of(home: Path, sessions: list[Path]) -> list[str]:
    """Every file of every unit, as paths relative to `home`."""
    return sorted(str(f.relative_to(home)) for d in sessions for f in unit_files(d, home))


def fingerprint(session: Path, home: Path | None = None) -> tuple[str, int, int, bool]:
    """(digest of every file's path, size and modification time; files; bytes; whether every folder in it was listed).
    Any write to the unit changes it. *(w14)* A folder in it that cannot be listed keeps it from matching any copy
    recorded, and the night from recording it."""
    h = hashlib.sha256()
    files = size = 0
    found, closed = unit_listing(session, home)
    for folder in sorted(closed):
        h.update(f"{folder.relative_to(session).as_posix()}/\0cannot be listed\n".encode())
    for f in found:
        try:
            st = f.stat()
        except FileNotFoundError:
            continue                                      # gone since the listing: the next look has it as it is
        h.update(f"{f.relative_to(session).as_posix()}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
        files += 1
        size += st.st_size
    return h.hexdigest(), files, size, not closed


def ended(session: Path) -> bool:
    """`stopped_at` is set and the last stop was not the server's own after the grace period or *(w12)* at its shutdown
    (the app resumes such a private-canon session on its next connect; familiar.server.ended_by_grace)."""
    try:
        meta = json.loads((session / "session.json").read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(meta, dict) or not meta.get("stopped_at"):
        return False
    last: dict[str, Any] = {}
    with contextlib.suppress(OSError), open(session / "events.jsonl", errors="replace") as f:
        for line in f:
            if '"stopped"' in line:
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, dict) and row.get("kind") == "stopped":
                        last = row
    return last.get("reason") not in REOPENS or meta.get("canon") != CANON


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# --- the run's own folder: lock, state, clones -----------------------------------------------------------------------


@contextlib.contextmanager
def locked(home: Path, wait_s: float = 0.0) -> Iterator[Path]:
    """One archive run at a time per FAMILIAR_HOME; yields the run's folder. Clones a killed run left are removed.
    *(w18)* `wait_s`: how long to wait for another run's lock, trying it every LOCK_POLL_S (a blocking lock busy-waits
    in the kernel on macOS); none fails at once."""
    folder = home / STATE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "lock", "a") as fh:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                left = deadline - time.monotonic()
                if left <= 0:
                    waited = f" (waited {wait_s:g} s)" if wait_s > 0 else ""
                    raise ArchiveError(f"another archive run holds {folder / 'lock'}{waited}") from None
                time.sleep(min(LOCK_POLL_S, left))
        for stale in folder.glob("clone-*"):
            shutil.rmtree(stale, ignore_errors=True)
        yield folder


def load_state(folder: Path) -> dict[str, Any]:
    try:
        state = json.loads((folder / "state.json").read_text())
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict) or not isinstance(state.get("dests"), dict):
        state = {"version": 1, "dests": {}}
    return state


def save_state(folder: Path, state: dict[str, Any]) -> None:
    tmp = folder / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, folder / "state.json")


def clone(home: Path, sessions: list[Path], into: Path) -> dict[str, str]:
    """Each unit's files at `into/<its path under home>/...`, as they are now, with their times; folders 0700. A file
    gone between the listing and its clone is left out (the fingerprint, taken before, sees it next night). Returns
    {file: problem} for a file that cannot be read, and {folder: problem} for a folder that cannot be listed: each
    fails its own unit, never the run."""
    problems: dict[str, str] = {}
    for d in sessions:
        files, closed = unit_listing(d, home)
        for folder, why in closed.items():
            rel = str(folder.relative_to(home))
            problems[rel] = f"cannot list {rel}: {why}"
        for f in files:
            target = into / f.relative_to(home)
            parent = into
            for part in target.parent.relative_to(into).parts:
                parent = parent / part
                parent.mkdir(mode=0o700, exist_ok=True)
            cp = subprocess.run(["/bin/cp", "-c", "-p", str(f), str(target)], capture_output=True, check=False) \
                if sys.platform == "darwin" else None
            if cp is None or cp.returncode != 0:
                try:
                    shutil.copy2(f, target)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    rel = str(f.relative_to(home))
                    problems[rel] = f"cannot read {rel}: {e.strerror or e}"
    return problems


# --- the destination -------------------------------------------------------------------------------------------------


def remote(host: str, script: str, sudo: bool, **kw: Any) -> subprocess.CompletedProcess:
    command = f"sudo -n sh -c {shlex.quote(script)}" if sudo else script
    return subprocess.run([*SSH, "--", host, command], capture_output=True, check=False, **kw)


def not_archive(root: str, host: str | None) -> ArchiveError:
    where = f"{root} on {host}" if host else root
    return ArchiveError(f"{where} is not an archive root: no {MARKER} there (a root and its marker are made once, by "
                        "hand, never by a copy: is its dataset mounted?)")


def check_root(host: str | None, root: str, sudo: bool) -> None:
    """The destination's root holds the marker (neither is ever created here)."""
    if host is None:
        if not (Path(root) / MARKER).is_file():
            raise not_archive(root, None)
        return
    marker = shlex.quote(f"{root}/{MARKER}")
    cp = remote(host, f"if [ -f {marker} ]; then echo present; else echo absent; fi", sudo, text=True, timeout=120)
    answer = cp.stdout.strip()
    if cp.returncode != 0 or answer not in ("present", "absent"):
        raise ArchiveError(f"cannot reach {root} on {host} (exit {cp.returncode}): {cp.stderr.strip()[-300:]}")
    if answer == "absent":
        raise not_archive(root, host)


def copy(clones: Path, host: str | None, root: str, sudo: bool) -> None:
    """The clones' realm folders merged into the root. Every file is sent whole or not at all (no `--partial`: an
    interrupted copy never replaces a good one), and none is skipped for its size and time (`-I`: a file rewritten
    within the second of the clone, at the same length, is still repaired). On a host, rsync runs as
    `[sudo -n] sh <root>/.familiar-archive`, so it cannot start where the marker is not."""
    sources = [str(clones / realm) for realm in REALMS if (clones / realm).is_dir()]
    target = f"{root.rstrip('/')}/"
    cmd = ["rsync", "-rlpt", "-I", f"--timeout={RSYNC_STALL}"]
    if host:
        cmd += ["-e", " ".join(SSH), f"--rsync-path={'sudo -n ' if sudo else ''}sh {root}/{MARKER}"]
        target = f"{host}:{target}"
    cp = subprocess.run([*cmd, *sources, target], capture_output=True, text=True, check=False)
    if cp.returncode != 0:
        raise ArchiveError(f"rsync to {target} failed ({cp.returncode}): {cp.stderr.strip()[-300:]}")


def remote_hashes(rels: list[str], host: str | None, root: str, sudo: bool) -> dict[str, str]:
    if host is None:
        return {rel: sha256_file(Path(root) / rel) for rel in rels if (Path(root) / rel).is_file()}
    script = (f"cd {shlex.quote(root)} && if command -v sha256sum >/dev/null 2>&1; then xargs -0 sha256sum; "
              "else xargs -0 shasum -a 256; fi; exit 0")
    cp = remote(host, script, sudo, input="\0".join(rels).encode(), timeout=HASH_TIMEOUT)
    if cp.returncode != 0:
        raise ArchiveError(f"hashing on {host} failed ({cp.returncode}): {cp.stderr.decode(errors='replace')[-300:]}")
    out: dict[str, str] = {}
    for line in cp.stdout.decode(errors="replace").splitlines():
        digest, _, name = line.partition("  ")
        out[name.strip().lstrip("*")] = digest.strip()
    return out


def verify(base: Path, rels: list[str], host: str | None, root: str, sudo: bool = False) -> dict[str, str]:
    """{file: problem} comparing sha256 of `base/<file>` with the destination's copy; empty when every file matches."""
    theirs = remote_hashes(rels, host, root, sudo)
    problems: dict[str, str] = {}
    for rel in rels:
        ours = sha256_file(base / rel)
        if rel not in theirs:
            problems[rel] = f"missing on the destination: {rel}"
        elif theirs[rel] != ours:
            problems[rel] = f"hash differs: {rel} (local {ours[:12]}, destination {theirs[rel][:12]})"
    return problems


# --- the command -----------------------------------------------------------------------------------------------------


def session_unit(home: Path, given: str) -> str:
    """*(w18)* The session folder `--session` names, as its path under `home` (`<realm>/sessions/<day>/<id>`): given
    so or as an absolute path inside `home`, reached through no symlink, holding a session.json."""
    path = Path(given).expanduser()
    if path.is_absolute():
        try:
            path = path.relative_to(home)
        except ValueError:
            raise ArchiveError(f"{given} is not under FAMILIAR_HOME {home}") from None
    rel = path.as_posix()
    if not SESSION_UNIT.fullmatch(rel) or not inside(home, home / rel) or not (home / rel / "session.json").is_file():
        raise ArchiveError(f"{given} is not a session folder (<realm>/sessions/<YYYY-MM-DD>/<id> under {home})")
    return rel


def run(home: Path, dest: str, *, day: str | None, until: str | None, check: bool,
        session: str | None = None) -> tuple[dict[str, Any], list[str]]:
    """Copy (and with `check`, verify and record) the sessions asked for; returns (summary, problems). *(w18)*
    `session`: that one session folder alone (its path under `home`), skipped when its copy recorded is as it is; it
    waits up to SESSION_LOCK_WAIT_S for another run's lock (the nightly run's), and its summary says how long
    (`waited_s`)."""
    host, root = split_dest(dest)
    sudo = sudo_wanted()
    key = f"{host}:{root}" if host else root.rstrip("/")
    asked = time.monotonic()
    with locked(home, SESSION_LOCK_WAIT_S if session is not None else 0.0) as folder:
        waited_s = round(time.monotonic() - asked, 1)
        state = load_state(folder)
        done: dict[str, Any] = state["dests"].setdefault(key, {})
        if session is not None:
            found = [home / session]
        else:
            found = day_sessions(home, day) if day else sessions_until(home, until or "")
            found += folders_of_day(home, day) if day else folders_until(home, until or "")
        found = [d for d in found if inside(home, d)]
        today = dt.date.today().isoformat()
        todo, settled = [], []
        for d in found:
            rel = str(d.relative_to(home))
            fp, files, size, listed = fingerprint(d, home)
            if (until or session) and done.get(rel, {}).get("fingerprint") == fp:
                settled.append(d)
                continue
            kept_beside = is_folder(home, d)
            todo.append({"dir": d, "rel": rel, "fingerprint": fp, "files": files, "bytes": size, "folder": kept_beside,
                         "ended": (d.name < today if DAY.fullmatch(d.name) else True) if kept_beside else ended(d),
                         "listed": listed})
        if todo or until:
            check_root(host, root, sudo)
        problems: dict[str, str] = {}
        rels: list[str] = []
        if todo:
            clones = folder / f"clone-{os.getpid()}"
            clones.mkdir(mode=0o700)
            try:
                unread = clone(home, [t["dir"] for t in todo], clones)
                copy(clones, host, root, sudo)
                rels = [f for f in files_of(clones, [clones / t["rel"] for t in todo]) if f not in unread]
                if check:
                    problems = verify(clones, rels, host, root, sudo)
                problems.update(unread)
            finally:
                shutil.rmtree(clones, ignore_errors=True)
        units = {t["rel"] for t in todo}
        failed = {unit_of(f, units) for f in problems}
        if check:
            for t in todo:
                if t["rel"] not in failed and t["listed"]:
                    done[t["rel"]] = {"fingerprint": t["fingerprint"], "copied_at": _now(), "files": t["files"],
                                      "bytes": t["bytes"], "ended": t["ended"]}
            save_state(folder, state)
    good = [t for t in todo if t["rel"] not in failed]
    if session is not None:
        summary = {"session": session, "copied": len(good), "failed": len(todo) - len(good), "settled": len(settled),
                   "open": sum(1 for t in good if not t["ended"]), "files": len(rels),
                   "bytes": sum(t["bytes"] for t in good), "verified": check and bool(good) and not problems,
                   "waited_s": waited_s}
    elif day:
        summary: dict[str, Any] = {"day": day, "sessions": sum(1 for t in todo if not t["folder"]),
                                   "folders": sum(1 for t in todo if t["folder"]), "files": len(rels),
                                   "verified": check and bool(todo) and not problems}
    else:
        def count(folder: bool) -> dict[str, int]:
            return {"found": sum(1 for d in found if is_folder(home, d) == folder),
                    "copied": sum(1 for t in good if t["folder"] == folder),
                    "failed": sum(1 for t in todo if t["folder"] == folder and t["rel"] in failed),
                    "settled": sum(1 for d in settled if is_folder(home, d) == folder)}
        summary = {"until": until, **count(False),
                   "open": sum(1 for t in good if not t["folder"] and not t["ended"]), "files": len(rels),
                   "bytes": sum(t["bytes"] for t in good),
                   "days": sorted({parts[2] for t in good if len(parts := t["rel"].split("/")) > 2}),
                   "folders": count(True)}
    return summary, list(problems.values())


def archive_main(args: argparse.Namespace) -> int:
    dest = os.environ.get("FAMILIAR_ARCHIVE_DEST")
    if not dest:
        print("failed: set FAMILIAR_ARCHIVE_DEST (host:/path or a directory)", file=sys.stderr)
        return 1
    day = getattr(args, "day", None)
    due = bool(getattr(args, "due", False))
    session = getattr(args, "session", None)
    if sum((due, bool(day), bool(session))) != 1:
        print("failed: give --day YYYY-MM-DD, --due or --session <folder>", file=sys.stderr)
        return 2
    until = (getattr(args, "until", None) or (dt.date.today() - dt.timedelta(days=1)).isoformat()) if due else None
    for name, value in (("--until", until), ("--day", day)):
        if value is not None and not DAY.fullmatch(value):
            print(f"failed: {name} must be YYYY-MM-DD, not {value!r}", file=sys.stderr)
            return 2
    home = familiar_home()
    if not home.is_dir():
        print(f"failed: FAMILIAR_HOME {home} does not exist", file=sys.stderr)
        return 1
    try:
        if session:                                       # (w18) one session, at its stop or while it is open
            summary, problems = run(home, dest, day=None, until=None, check=True,
                                    session=session_unit(home, session))
            for p in problems:
                print(f"verify: {p}", file=sys.stderr)
            print(f"{summary['session']}: " + ("already there as it is" if summary["settled"] else
                  f"{summary['files']} files copied to {dest}"
                  + (" and verified by sha256" if summary["verified"] else ", not verified")), file=sys.stderr)
            print(json.dumps(summary))
            return 1 if problems or summary["failed"] else 0
        if day and not day_sessions(home, day) and not folders_of_day(home, day):
            print(f"no sessions on {day}; nothing to archive", file=sys.stderr)
            print(json.dumps({"day": day, "sessions": 0, "folders": 0, "files": 0, "verified": False}))
            return 0
        summary, problems = run(home, dest, day=day, until=until, check=due or bool(getattr(args, "verify", False)))
    except (ArchiveError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    for p in problems:
        print(f"verify: {p}", file=sys.stderr)
    if day:
        print(f"archived {summary['sessions']} session(s) and {summary['folders']} folder(s) kept beside them, "
              f"{summary['files']} files to {dest}"
              + (", verified by sha256" if summary["verified"] else ""), file=sys.stderr)
    else:
        days = summary["folders"]
        print(f"{summary['copied']} session(s) and {days['copied']} folder(s) kept beside them up to {until} copied to"
              f" {dest} and"
              f" verified by sha256, {summary['failed'] + days['failed']} failed;"
              f" {summary['settled'] + days['settled']} already there as they are;"
              f" {summary['open']} session(s) copied while open", file=sys.stderr)
    print(json.dumps(summary))
    return 1 if problems else 0
