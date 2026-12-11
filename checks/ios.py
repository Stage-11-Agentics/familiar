"""The lead's harness for the iPhone app checks (A0 to A3). Owned by the swarm lead, like the rest of checks/.

Everything here runs on Atlas (Xcode 26.6, the iOS 26.5 runtime); a check refuses elsewhere and names
`checks/on_atlas.sh`. One check's use of the app is an `IosRun`:

    with IosRun("a1_phone_audio.py") as run:          # sweep leftovers, xcodegen, build, a fresh simulator
        home = run.home("personal")                    # FAMILIAR_HOME for this run, kept only if the check fails
        ...start a server, maybe a FlakyProxy and a Sampler...
        ui = run.ui_test("A1PhoneAudio", "testRecordingSurvivesDropoutsAndLock", app_env(...), timeout=150)
        local = run.local_session(session_id)          # the app's own recording, from its data container

- The app is always the repo's `ios/` (XcodeGen). Only the harness self-test, `ios.py stub <check.py>`, builds the
  throwaway stub at `~/familiar-pathfind/stubapp/ios` instead; statement commands never pass through it.
- A simulator slot first: at most SIM_SLOTS (3) runs of this harness hold a simulator at once on Atlas, across all
  callers (machine-wide fcntl locks in `~/swarm/familiar-ios/locks/sim-<n>.lock`, freed by the kernel when the process
  dies). A run waits for one before anything else, at most SIM_SLOT_WAIT_S (15 min), then fails saying who holds
  them; that wait is not part of the deadline. The run holds the slot until its simulator is deleted and verified
  gone (or, past the watchdog, until the process exits).
- One deadline: every A check fails by DEADLINE_S (270 s) after its simulator slot and build workspace are taken (both
  waits are the harness's queue, bounded on their own by SIM_SLOT_WAIT_S), the cold build, the other lock waits and
  every UI test included. A SIGALRM, independent of whatever the check's driver is doing, kills every
  xcodebuild process group the run started and unwinds the check; the last CLEANUP_S are kept for deleting the
  simulator and verifying it is gone. A watchdog thread finishes the job (kills what is left by PID, deletes the
  simulator, exits) if the unwinding itself stalls, so no run outlives its deadline holding a simulator, an
  xcodebuild or a lock.
- A run holds one of its caller's build workspaces (WORKSPACES_PER_CALLER, one per lane) for its whole life
  (`~/swarm/familiar-ios/ws/<caller>-<n>/`, an
  fcntl lock): `src/` (the app as `src/ios/` and the repo's `checks/ios/`, mirrored in with their mtimes, the project
  generated there) and `dd.noindex` (derived data). The caller is FAMILIAR_CALLER_KEY (on_atlas.sh: stable per caller
  checkout, while the copy each run comes from is fresh) or else this checkout, so a caller's next run builds warm
  and no two runs share build inputs. It takes the workspace after its simulator slot, so a caller's
  next run waits for the slot (outside the deadline), never for a workspace. One Familiar build runs at a time
  on Atlas (machine-wide slot locks). A workspace unused for WORKSPACE_IDLE_S (2 h), or the least recently used
  while they hold more than WORKSPACE_BUDGET_BYTES (3 GiB) in all, is deleted at the next run's start or by
  `ios.py prune`; a caller's run after that builds cold.
- The generated project's FamiliarChecks target must be a UI-testing bundle compiling exactly `checks/ios/*.swift`,
  read from the generated project itself.
- Each run clones its own simulator named `familiar-check-<pid>-<epoch>-<label>` (its cleanup is armed before the
  clone) from the harness's template, boots it while the app builds, and deletes it on exit, failure, deadline or
  SIGTERM/SIGHUP, then verifies the device is gone (a survivor fails the check). A run first deletes any
  `familiar-check-` simulator whose creating process is gone or that is over an hour old. It never touches any other
  simulator. CoreSimulator keeps working on a clone after `simctl clone` returns (it re-created one it found "in
  creation state", Dec 3, 11:28:57 AM), so detach_clone treats a folder or entry that vanishes while it empties the
  clone as emptied (`tests/test_detach_clone.py`).
- *(w11)* The template, `familiar-template-<key> Slim`, is made once per key (device type, runtime build,
  CoreSimulator, `checks/ios-sim-profile.json`, TEMPLATE_RECIPE) by `newsim slim`, then booted once until it settles
  and shut down; a run makes it after taking its simulator slot and before its deadline starts. A clone has booted
  before, so its boot skips a first boot's work (the host operator, Dec 1: each first boot of a stock device held Atlas
  at 0 to 14% idle for about a minute), and it gets the template's slim overrides (simslim keeps them per UDID, so a
  clone would start stock). The template never runs the app: every run reads its data folder and replaces it if it holds
  a Familiar container, so each run's device starts with nothing of an earlier check, as a created one did. Templates
  of another key are deleted once unused for a day; `ios.py template` makes or checks the template.
- *(keep)* With FAMILIAR_KEEP_SIMS=1 (the host operator's idea, Dec 3, 6:44 AM; built Dec 3 afternoon on the Captain's
  order) a run takes its lane's kept simulator, `familiar-lane-<slot>-<template key>`, instead of a clone of its own:
  made once per lane as a detached clone of the template and never deleted by a run, booted once and left booted.
  Before a reused one runs the check it is reset (the app terminated and uninstalled, `simctl privacy reset all`,
  `simctl keychain reset`, the pasteboard emptied; the test runner reinstalls the app and the test bundle), so the
  boot (19 s of a 41 s check, about two cores) and most of the file churn (fseventsd at 2 to 3 cores on the Dec 3
  merge night) are gone from every check after a lane's first. A run that hit its deadline, or failed cloning or
  booting, taints its simulator: that one is deleted and the next run makes the lane again; a lane simulator of
  another key, or in a state no check should inherit, is deleted when found. `ios.py lanes watch` (one per machine,
  started by any run) shuts a kept simulator down after LANE_IDLE_S with no check (the host operator's condition; the
  next check pays one boot); `ios.py lanes` lists them, `lanes shutdown` and `lanes delete` act on them all.
  checks/on_atlas.sh's room gate leaves settled kept simulators out of the cap. ios/probe.py uses the same lanes.
- The UI tests (`checks/ios/*.swift`, target FamiliarChecks) print `CHECK <key> <json>` lines; `UiResult` parses them.
  Every value they are given travels as `TEST_RUNNER_<KEY>`: `FAMILIAR_*` keys go on to the app's launch environment,
  `CHECK_*` keys steer the test.
- A run's folder (`~/swarm/familiar-ios/runs.noindex/<check>-<time>-<pid>/`: xcodebuild logs, FAMILIAR_HOME, the clip,
  the app's container and log on failure) is deleted when the check passes; when it fails it is marked FAILED and kept,
  newest twelve. Pruning removes only finished, failed runs.
- The A checks' input clips are generated (lib's tone, app_audio's time-marked blocks): none needs real speech, so a
  run never reads ~/familiar-fixtures.

`python checks/ios.py selftest` proves the FlakyProxy and the Sampler with `familiar replay` and no app (about 40 s);
`python checks/ios.py stub <check.py> [--deadline S]` runs an A check against the stub (the harness self-test; a
short deadline proves the cleanup); `python checks/ios.py sweep` deletes this harness's leftover simulators;
`python checks/ios.py template` makes the simulator template if it is missing (`checks/w11_warm.py` proves it).
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import plistlib
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import RATE, REPO, Client, fail, on_atlas, read_jsonl

BUNDLE_ID = "com.gregorovich.familiar"
SCHEME = "Familiar"
TEST_TARGET = "FamiliarChecks"
DEVICE_TYPE = "iPhone 17 Pro"
DEVICE_TYPE_ID = "com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro"
RUNTIME = "com.apple.CoreSimulator.SimRuntime.iOS-26-5"
SIM_PREFIX = "familiar-check-"
SIM_MAX_AGE_S = 3600
# (keep) One booted simulator kept per lane and reset between checks, instead of a clone, boot and delete per check:
# FAMILIAR_KEEP_SIMS=1 (off until proven on a full phone set; the host operator's terms, Dec 3, 2:02 PM: a settled kept
# simulator is outside the cap, and one with no check for LANE_IDLE_S is shut down).
KEEP_SIMS = os.environ.get("FAMILIAR_KEEP_SIMS", "0") == "1"
LANE_PREFIX = "familiar-lane-"
LANE_NAME = re.compile(rf"^{LANE_PREFIX}(\d+)-([0-9a-f]{{10}})$")   # <slot>-<template key>
LANE_IDLE_S = 30 * 60.0
TEMPLATE_PREFIX = "familiar-template-"
TEMPLATE_NAME = re.compile(rf"^{TEMPLATE_PREFIX}([0-9a-f]{{10}})(?:-building-(\d+)-(\d+))?(?: Slim)?$")
TEMPLATE_RECIPE = "2"          # bump to make every template again (2: clones detached, templates marked when made)
TEMPLATE_STALE_S = 86400.0     # a template of another key is deleted once unused this long
NEWSIM_S = 600.0
SETTLE_CORES = 1.0             # settled: the template's processes under one core (ps %cpu) for SETTLE_QUIET_S
SETTLE_QUIET_S = 60.0
SETTLE_MAX_S = 300.0
SIM_PROFILE = Path(__file__).resolve().parent / "ios-sim-profile.json"
NEWSIM = Path("~/.local/bin/newsim").expanduser()
SIMSLIM = Path("~/.local/bin/simslim").expanduser()
DEVICES = Path("~/Library/Developer/CoreSimulator/Devices").expanduser()
SIM_LOGS = Path("~/Library/Logs/CoreSimulator").expanduser()
# A clone's state generated from its source's absolute paths, rebuilt at boot (simslim clone.go, the pinned 7e374b3).
CLONE_RESET_DIRS = ("Library/AppleMediaServices/Engagement/internal/database", "Library/Spotlight",
                    "Library/chronod/replicator", "Library/com.apple.nsurlsessiond",
                    "private/var/MobileAsset/AssetsV2/locks", "private/var/MobileAsset/AssetsV2/persisted",
                    "private/var/db/assetsubscriptiond/history", "var/db/diagnostics/Persist",
                    "var/db/diagnostics/Special", "Library/Caches", "tmp")
ROOT = Path(os.environ.get("FAMILIAR_IOS_ROOT", "~/swarm/familiar-ios")).expanduser()
MACHINE_LOCKS = Path("~/swarm/familiar-ios/locks").expanduser()   # machine-wide slots, whatever ROOT is
XCODEGEN = shutil.which("xcodegen") or "/opt/homebrew/bin/xcodegen"
BUILD_SLOTS = 1   # one build at a time (engine-room, Dec 1: Atlas's load passed 340); a cached build is 3 to 4 s
SIM_SLOTS = 4     # four simulators for the day's queue (Familiar Test Speed, Dec 3, 10:30 AM; three after it clears):
                  # a UI test waits on the clock at a few percent of CPU, and a boot is 19 s on about two cores
SIM_SLOT_WAIT_S = 900.0
WORKSPACES_PER_CALLER = SIM_SLOTS   # a caller (one tree) can fill every lane without a wait: a train of 20 checks from
                                    # one tree ran four at once on two, and a3 spent 154 s of its deadline waiting
                                    # (train 39, Dec 3, 1:02 PM); ~140 MB each, under the budget above
WORKSPACE_IDLE_S = 2 * 3600.0   # a workspace unused this long is deleted at the next run's start or by `ios.py prune`
WORKSPACE_BUDGET_BYTES = 3 * 1024 ** 3   # and past this much in all, the least recently used go first
                                         # (the host operator, Dec 3, 10:22 AM: 4.7 GiB again 90 min after a prune,
                                         # Atlas near another project's floor)
WORKSPACE_WARM_S = 30 * 60.0    # one used this recently is never taken for the budget (10:26 to 10:57 AM the budget
                                # pass, with a build's own workspace held and large, took every free one, 19 of 21,
                                # and every seat built cold)
                                # (was 3 days: on the Dec 3 merge night 69 workspaces of 140 MB, one per train checkout
                                # and worktree, held 8.8 GiB as Atlas neared another project's 50 GiB floor;
                                # the host operator, 8:48 AM)
DEADLINE_S = 270.0
CLEANUP_S = 25.0
KEEP_FAILED_RUNS = 12
LOCAL_SESSIONS = "Library/Application Support/Familiar/sessions"
CHECK_LINE = re.compile(r"^CHECK (\S+) (\{.*\})\s*$")
CHECK_SOURCES = REPO / "checks" / "ios"
STUB_APP = Path("~/familiar-pathfind/stubapp/ios").expanduser()
UI_TESTING = "com.apple.product-type.bundle.ui-testing"

_STARTED = time.monotonic()            # the deadline's start: reset by start_clock() once the simulator slot is taken
_selftest_app: Path | None = None       # set only by `ios.py stub`: statement checks always build ios/
_deadline_s = DEADLINE_S                # shortened only by `ios.py stub --deadline`
_groups: set[int] = set()               # process groups this run started and has not reaped


def say(msg: str) -> None:
    print(msg, flush=True)


def local(t: float) -> str:
    """A unix time as local ISO 8601 with milliseconds and offset (PROTOCOL.md's form)."""
    return dt.datetime.fromtimestamp(t).astimezone().isoformat(timespec="milliseconds")


def ts(iso: str) -> float:
    """A local ISO 8601 time with offset (from the app, the server or a UI test) as a unix time."""
    t = dt.datetime.fromisoformat(iso)
    if t.tzinfo is None:
        fail(f"time {iso!r} has no UTC offset")
    return t.timestamp()


# --- where the app is -------------------------------------------------------------------------------------------

def require_atlas(check: str) -> None:
    if not on_atlas():
        fail(f"the app checks build and run simulators on Atlas only; run `checks/on_atlas.sh {check}` instead")


def ios_dir() -> Path:
    """The app under test: the repo's ios/. Only the harness self-test (`ios.py stub`) points it at the stub."""
    return _selftest_app or REPO / "ios"


def in_repo(path: Path) -> bool:
    return path.resolve().is_relative_to(REPO.resolve())


def require_app() -> Path:
    if os.environ.get("FAMILIAR_IOS_DIR"):
        say("note: FAMILIAR_IOS_DIR is ignored; the checks build the repo's ios/ (the stub is `ios.py stub` only)")
    d = ios_dir()
    if not (d / "project.yml").exists():
        fail(f"no app: {d}/project.yml is missing (the iPhone app is not in the tree yet; PROTOCOL.md, "
             "\"The iPhone app\")")
    return d


def tree_root(app: Path) -> Path:
    """The tree whose .gitignore rules apply: the repo, or the stub's own folder."""
    return REPO if in_repo(app) else app.parent


def caller_key() -> str:
    """Whose build workspaces a run uses: FAMILIAR_CALLER_KEY (set by on_atlas.sh, stable per caller checkout while
    each run's copy is fresh), else this checkout. The stub's builds keep workspaces of their own."""
    raw = os.environ.get("FAMILIAR_CALLER_KEY", "").strip()
    if not raw:
        raw = f"{REPO.name}-{hashlib.sha1(str(REPO.resolve()).encode()).hexdigest()[:10]}"
    return re.sub(r"[^A-Za-z0-9._-]", "_", raw)[:80] + ("-stub" if _selftest_app else "")


def generated(rel: str) -> bool:
    """Top-level paths of the app folder that xcodegen writes: never mirrored in, never deleted from the mirror."""
    return rel.split("/", 1)[0].endswith((".xcodeproj", ".xcworkspace"))


def mirror_tree(src: Path, dst: Path, keep: Callable[[str], bool] = lambda rel: False) -> None:
    """Makes `dst` a copy of `src`, contents and mtimes, rewriting only files whose size or mtime differ, so Xcode's
    incremental build sees an unchanged file as unchanged. Paths where keep(rel) is true are neither copied nor
    deleted (the project xcodegen generates in `dst`)."""
    want = {"."}
    for dirpath, dirnames, filenames in os.walk(src):
        rel_dir = Path(dirpath).relative_to(src)
        dirnames[:] = [d for d in dirnames if not keep(str(rel_dir / d))]
        target_dir = dst / rel_dir
        if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
            target_dir.unlink()
        target_dir.mkdir(parents=True, exist_ok=True)
        want.add(str(rel_dir))
        for name in filenames:
            rel = str(rel_dir / name)
            if keep(rel):
                continue
            want.add(rel)
            s, d = src / rel, dst / rel
            st = s.lstat()
            try:
                dst_st = d.lstat()
            except FileNotFoundError:
                dst_st = None
            if dst_st is not None and dst_st.st_size == st.st_size and dst_st.st_mtime_ns == st.st_mtime_ns \
                    and os.path.islink(s) == os.path.islink(d):
                continue
            if d.is_dir() and not d.is_symlink():
                shutil.rmtree(d)
            elif dst_st is not None:
                d.unlink()
            shutil.copy2(s, d, follow_symlinks=False)
    for dirpath, dirnames, filenames in os.walk(dst):
        rel_dir = Path(dirpath).relative_to(dst)
        for d in list(dirnames):
            rel = str(rel_dir / d)
            if keep(rel):
                dirnames.remove(d)
            elif rel not in want:
                shutil.rmtree(dst / rel)
                dirnames.remove(d)
        for name in filenames:
            rel = str(rel_dir / name)
            if rel not in want and not keep(rel):
                (dst / rel).unlink()


def test_target(project: Path) -> tuple[str, list[Path]]:
    """FamiliarChecks' product type and every Swift file it compiles, read from the generated project itself (its
    Sources phase, and any synchronized folder), never from project.yml."""
    cp = subprocess.run(["plutil", "-convert", "json", "-o", "-", str(project / "project.pbxproj")],
                        capture_output=True, text=True, timeout=30)
    if cp.returncode != 0:
        fail(f"cannot read {project}/project.pbxproj: {cp.stderr.strip()[-300:]}")
    data = json.loads(cp.stdout)
    objs: dict[str, dict] = data["objects"]
    base = project.parent / objs[data["rootObject"]].get("projectDirPath", "")
    parent = {child: oid for oid, o in objs.items() for child in o.get("children", [])}

    def where(oid: str) -> Path:
        o = objs[oid]
        tree, path = o.get("sourceTree", "<group>"), o.get("path", "")
        if tree == "<absolute>":
            return Path(path)
        if tree == "SOURCE_ROOT":
            return base / path
        if tree == "<group>":
            return (where(parent[oid]) if oid in parent else base) / path
        return Path(f"${tree}") / path

    targets = [o for o in objs.values() if o.get("isa") == "PBXNativeTarget" and o.get("name") == TEST_TARGET]
    if len(targets) != 1:
        fail(f"the generated project has {len(targets)} targets named {TEST_TARGET} (PROTOCOL.md: one, a UI-testing "
             "bundle whose sources are ../checks/ios/)")
    target = targets[0]
    sources: list[Path] = []
    for phase in target.get("buildPhases", []):
        if objs[phase].get("isa") != "PBXSourcesBuildPhase":
            continue
        for build_file in objs[phase].get("files", []):
            ref = objs[build_file].get("fileRef")
            if ref and objs[ref].get("isa") == "PBXFileReference":
                sources.append(where(ref))
            elif ref:
                sources += sorted(where(ref).rglob("*.swift"))
    for group in target.get("fileSystemSynchronizedGroups", []):
        folder = where(group)
        skipped = {folder / p for e in objs[group].get("exceptions", []) for p in
                   objs[e].get("membershipExceptions", [])}
        sources += [p for p in sorted(folder.rglob("*.swift")) if p not in skipped]
    swift = sorted({Path(os.path.normpath(p)) for p in sources if p.suffix == ".swift"})
    return str(target.get("productType", "")), swift


def project_file(app: Path) -> Path:
    found = sorted(app.glob("*.xcodeproj"))
    if len(found) != 1:
        fail(f"expected one generated .xcodeproj in {app}, found {[p.name for p in found]}")
    return found[0]


def snapshot(root: Path) -> dict[str, str]:
    """sha1 of every file under `root` (no .git, caches, venvs), keyed by path relative to the tree root."""
    out: dict[str, str] = {}
    skip = {".git", ".venv", "__pycache__", ".ruff_cache", ".pytest_cache", ".swarm"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:
            p = Path(dirpath) / name
            with contextlib.suppress(OSError):
                out[str(p.relative_to(root))] = hashlib.sha1(p.read_bytes()).hexdigest()
    return out


def not_ignored(root: Path, paths: list[str]) -> list[str]:
    """The paths (relative to `root`) that its .gitignore files do not ignore, judged by git itself in a scratch
    repository holding only those .gitignore files (works in an rsync copy with no .git; global excludes off)."""
    if not paths:
        return []
    with tempfile.TemporaryDirectory(prefix="familiar-ignore-") as tmp:
        scratch = Path(tmp)
        subprocess.run(["git", "init", "-q", str(scratch)], check=True, capture_output=True)
        for gi in root.rglob(".gitignore"):
            if any(part in {".git", ".venv"} for part in gi.relative_to(root).parts):
                continue
            dest = scratch / gi.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(gi, dest)
        for rel in paths:
            p = scratch / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
        cp = subprocess.run(["git", "-c", "core.excludesFile=/dev/null", "-C", str(scratch), "status", "--porcelain",
                             "--untracked-files=all"], capture_output=True, text=True, check=True)
        listed = {line[3:].strip().strip('"') for line in cp.stdout.splitlines() if line.startswith("??")}
        return sorted(p for p in paths if p in listed)


# --- locks ------------------------------------------------------------------------------------------------------

@contextlib.contextmanager
def one_of(names: list[str], label: str, what: str, *, folder: Path | None = None, limit: float | None = None):
    """Holds the first free lock among <folder>/<name>.lock (default ROOT/locks; fcntl, exclusive; the kernel frees it
    when the process dies), waiting while all are held, saying so once. Yields (index, seconds waited). Without
    `limit` the check's deadline bounds the wait; with it, the wait fails after `limit` seconds, naming the holders."""
    locks = folder or ROOT / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    announced = False

    def holders() -> str:
        out = []
        for name in names:
            with contextlib.suppress(OSError, ValueError):
                h = json.loads((locks / f"{name}.lock").read_text() or "{}")
                out.append(f"{h.get('check')} (pid {h.get('pid')}, since {h.get('since')})")
        return "; ".join(out)

    while True:
        for i, name in enumerate(names):
            f = open(locks / f"{name}.lock", "a+")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                f.close()
                continue
            f.seek(0)
            f.truncate()
            f.write(json.dumps({"pid": os.getpid(), "check": label, "repo": str(REPO), "since": local(time.time())}))
            f.flush()
            try:
                yield i, time.monotonic() - started
            finally:
                with contextlib.suppress(OSError, ValueError):
                    f.seek(0)
                    f.truncate()
                with contextlib.suppress(OSError, ValueError):
                    fcntl.flock(f, fcntl.LOCK_UN)
                f.close()
            return
        waited = time.monotonic() - started
        if limit is not None and waited >= limit:
            fail(f"waited {waited:.0f} s for {what} and none came free (limit {limit:.0f} s); all {len(names)} are "
                 f"held: {holders()}")
        if not announced:
            bound = f" (at most {limit:.0f} s)" if limit is not None else ""
            say(f"waiting for {what}{bound}: all {len(names)} are held: {holders()}")
            announced = True
        time.sleep(1)


def build_slot(label: str):
    """One of BUILD_SLOTS machine-wide Familiar build slots on Atlas."""
    return one_of([f"build-{i}" for i in range(BUILD_SLOTS)], label, "a Familiar build slot on Atlas",
                  folder=MACHINE_LOCKS)


def simulator_slot(label: str):
    """One of SIM_SLOTS machine-wide slots for this harness's simulators on Atlas, waited for at most SIM_SLOT_WAIT_S
    (outside the check's deadline, which starts once the slot is taken)."""
    return one_of([f"sim-{i}" for i in range(SIM_SLOTS)], label,
                  f"a Familiar simulator slot on Atlas (the {_deadline_s:.0f} s deadline starts once one is free)",
                  folder=MACHINE_LOCKS, limit=SIM_SLOT_WAIT_S)


def template_lock(label: str):
    """The one machine-wide lock on the simulator template: one run at a time looks it up (ensure_template, which may
    delete a duplicate, a tainted or a stale one and make a new one) or clones it (clone_template). With SIM_SLOTS
    above 1, two runs otherwise race: one deletes the template the other is in the middle of cloning. Held for the
    lookup and again for the clone, never across the workspace wait in between (that could deadlock two runs of one
    caller)."""
    return one_of(["template"], label, "the simulator template (one run looks it up or clones it at a time)",
                  folder=MACHINE_LOCKS)


def _tree_bytes(path: Path) -> int:
    """What the tree takes on disk (allocated blocks, as du counts), not the files' lengths."""
    total = 0
    for f in path.rglob("*"):
        if f.is_symlink() or not f.is_file():
            continue
        with contextlib.suppress(OSError):
            total += f.stat().st_blocks * 512
    return total


def _last_used(ws: Path) -> float:
    try:
        return (ws / "last-used").stat().st_mtime
    except OSError:
        return 0.0


def prune_workspaces(verbose: bool = False) -> int:
    """Removes build workspaces unused for WORKSPACE_IDLE_S, then, while they hold more than WORKSPACE_BUDGET_BYTES in
    all, the least recently used of those unused for WORKSPACE_WARM_S; each only while holding its lock. A warm or held
    one stays even over budget (the idle rule takes it later). How many went."""
    gone = 0
    root = ROOT / "ws"
    spaces = sorted(root.glob("*"), key=_last_used) if root.is_dir() else []    # oldest first
    sizes = {ws: _tree_bytes(ws) for ws in spaces}
    total = sum(sizes.values())
    for ws in spaces:
        unused = time.time() - _last_used(ws)
        idle = unused >= WORKSPACE_IDLE_S
        if not idle and (total <= WORKSPACE_BUDGET_BYTES or unused < WORKSPACE_WARM_S):
            continue
        lock = ROOT / "locks" / f"ws-{ws.name}.lock"
        with contextlib.suppress(OSError), open(lock, "a+") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            shutil.rmtree(ws, ignore_errors=True)
            gone += 1
            total -= sizes[ws]
            if verbose:
                say(f"deleted build workspace {ws.name} ({'idle' if idle else 'over budget'}, {sizes[ws] >> 20} MB)")
    return gone


# --- the deadline and the processes it ends ---------------------------------------------------------------------

def start_clock() -> None:
    """Starts the check's deadline now (IosRun calls it the moment its simulator slot is taken)."""
    global _STARTED
    _STARTED = time.monotonic()


def cleanup_reserve() -> float:
    return min(CLEANUP_S, _deadline_s / 2)


def time_left() -> float:
    """Seconds until the work deadline (the alarm): the check's deadline less the time kept for cleanup."""
    return _STARTED + _deadline_s - cleanup_reserve() - time.monotonic()


def watchdog_at() -> float:
    """When the watchdog takes over from a stalled unwinding: two thirds into the cleanup reserve, after the alarm."""
    return _STARTED + _deadline_s - cleanup_reserve() / 3


def kill_group(pgid: int) -> None:
    """SIGKILL to a process group this run started (start_new_session), while its leader is unreaped."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


def exited(pid: int, timeout: float | None) -> bool:
    """True once our child `pid` has exited, without reaping it, so its process group id stays ours until reaped."""
    kq = select.kqueue()
    try:
        ev = select.kevent(pid, filter=select.KQ_FILTER_PROC, flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                           fflags=select.KQ_NOTE_EXIT)
        try:
            return bool(kq.control([ev], 1, timeout))
        except ProcessLookupError:
            return True
    finally:
        kq.close()


class Group:
    """A child in its own process group, registered so the deadline can kill it and everything it started. A timer
    thread kills the group at `timeout`, independently of what the caller is doing."""

    def __init__(self, cmd: list[str], *, timeout: float, cwd: Path | None = None, env: dict | None = None,
                 stdout=None, text: bool = False):
        self.timeout = max(0.5, timeout)
        self.timed_out = False
        self.proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=stdout, stderr=subprocess.STDOUT, text=text,
                                     bufsize=1 if text else -1, stdin=subprocess.DEVNULL, start_new_session=True)
        self.pid = self.proc.pid
        _groups.add(self.pid)
        self._lock = threading.Lock()
        self._timer = threading.Timer(self.timeout, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _expire(self) -> None:
        with self._lock:
            if self.pid in _groups and not exited(self.pid, 0):
                self.timed_out = True
                kill_group(self.pid)

    def running(self) -> bool:
        return self.pid in _groups and not exited(self.pid, 0)

    def finish(self) -> int:
        """Waits for the leader to exit, kills whatever it left in its group, reaps it; returns its exit code."""
        if self.pid in _groups:
            exited(self.pid, None)
            with self._lock:
                self._timer.cancel()
                kill_group(self.pid)
                _groups.discard(self.pid)
        return self.proc.wait()

    def stop(self) -> None:
        self._timer.cancel()
        if self.pid in _groups:
            kill_group(self.pid)
        self.finish()


def descendants(pid: int) -> list[int]:
    cp = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=10)
    children: dict[int, list[int]] = {}
    for line in cp.stdout.splitlines():
        with contextlib.suppress(ValueError):
            c, p = (int(x) for x in line.split())
            children.setdefault(p, []).append(c)
    out, todo = [], list(children.get(pid, []))
    while todo:
        c = todo.pop()
        out.append(c)
        todo += children.get(c, [])
    return out


# --- simulators -------------------------------------------------------------------------------------------------

def simctl(*args: str, timeout: float = 120, check: bool = True) -> subprocess.CompletedProcess:
    try:
        cp = subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail(f"`simctl {' '.join(args)}` did not finish in {timeout:.0f} s")
        raise AssertionError from None
    if check and cp.returncode != 0:
        fail(f"`simctl {' '.join(args)}` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
    return cp


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def quiet_simctl(*args: str, timeout: float) -> subprocess.CompletedProcess | None:
    """simctl for cleanup: never fails the check, never waits past `timeout`; None when it could not run."""
    try:
        return subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=max(1.0, timeout),
                              stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return None


def sim_list(timeout: float = 30) -> list[dict] | None:
    """Every simulator device, or None when simctl could not say."""
    cp = quiet_simctl("list", "devices", "-j", timeout=timeout)
    if cp is None or cp.returncode != 0:
        return None
    with contextlib.suppress(ValueError):
        return [d for devices in json.loads(cp.stdout).get("devices", {}).values() for d in devices]
    return None


def our_simulators() -> list[dict]:
    return [d for d in sim_list() or [] if str(d.get("name", "")).startswith(SIM_PREFIX)]


def delete_simulator(udid: str, timeout: float = 60) -> None:
    quiet_simctl("shutdown", udid, timeout=min(30.0, timeout))
    quiet_simctl("delete", udid, timeout=timeout)
    forget_slim(udid)
    if re.fullmatch(r"[0-9A-F-]{36}", udid):
        shutil.rmtree(SIM_LOGS / udid, ignore_errors=True)


# --- the template every run clones (w11) ----------------------------------------------------------------------------

@dataclass
class Template:
    udid: str
    name: str
    slim: bool
    built_s: float = 0.0        # seconds this run spent making it (0: it was there)


def slim_file(udid: str) -> Path:
    """Where simslim keeps a device's launchd disable overrides: beside the device, per UDID (its README), so a clone
    starts stock unless it is given the template's."""
    return Path(f"/private/var/tmp/com.apple.CoreSimulator.SimDevice.{udid}/disabled.plist")


def forget_slim(udid: str) -> None:
    """Removes the overrides a clone was given (only that file, and its folder once empty)."""
    with contextlib.suppress(OSError):
        slim_file(udid).unlink()
    with contextlib.suppress(OSError):
        slim_file(udid).parent.rmdir()


def slim_tools() -> bool:
    return os.access(NEWSIM, os.X_OK) and os.access(SIMSLIM, os.X_OK) and SIM_PROFILE.is_file()


def template_key() -> str:
    """What a template is made from: device type, runtime and its build, CoreSimulator, the slim profile (or stock when
    newsim or simslim is missing), the recipe. Any change makes a new template."""
    profile = json.loads(SIM_PROFILE.read_text()) if slim_tools() else {}
    parts = [DEVICE_TYPE_ID, RUNTIME, TEMPLATE_RECIPE,
             [sorted(profile.get("except", [])), sorted(profile.get("keep", []))] if profile else "stock"]
    runtimes = json.loads(simctl("list", "runtimes", "-j", timeout=30).stdout).get("runtimes", [])
    parts += [r.get("buildversion", "") for r in runtimes if r.get("identifier") == RUNTIME]
    cp = subprocess.run(["xcrun", "simctl", "--version"], capture_output=True, text=True, timeout=30)
    parts.append(cp.stdout.strip())
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:10]


def familiar_containers(udid: str) -> list[str]:
    """The app's and its test runner's containers on a device, read from its data folder (works shut down): what a
    template must never hold."""
    found = []
    data = DEVICES / udid / "data"
    for meta in (data / "Containers").glob("*/*/*/.com.apple.mobile_container_manager.metadata.plist"):
        with contextlib.suppress(Exception):
            ident = str(plistlib.loads(meta.read_bytes()).get("MCMMetadataIdentifier", ""))
            if ident.startswith(BUNDLE_ID):
                found.append(f"{ident} ({meta.parent.relative_to(data)})")
    return sorted(found)


def device_load(udid: str) -> tuple[float, int] | None:
    """A booted simulator's CPU in cores (ps's %cpu, a decaying average, summed) and its process count: its
    launchd_sim and everything under it. None when it is not running."""
    cp = subprocess.run(["ps", "-axo", "pid=,ppid=,pcpu=,command="], capture_output=True, text=True, timeout=10,
                        errors="replace")   # another process's command line need not be UTF-8 (a3, Dec 3)
    cpu: dict[int, float] = {}
    children: dict[int, list[int]] = {}
    root = None
    for line in cp.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        with contextlib.suppress(ValueError):
            pid, ppid = int(parts[0]), int(parts[1])
            cpu[pid] = float(parts[2])
            children.setdefault(ppid, []).append(pid)
            if root is None and "launchd_sim" in parts[3] and udid in parts[3]:
                root = pid
    if root is None:
        return None
    total, n, todo = 0.0, 0, [root]
    while todo:
        p = todo.pop()
        total += cpu.get(p, 0.0)
        n += 1
        todo += children.get(p, [])
    return total / 100, n


def settle(udid: str) -> str:
    """Waits for a booted template to go quiet: its processes under SETTLE_CORES for SETTLE_QUIET_S, at most
    SETTLE_MAX_S (first-boot work such as media analysis and asset downloads then stays in the template)."""
    t0 = time.monotonic()
    quiet_since: float | None = None
    peak = 0.0
    while True:
        load = device_load(udid)
        now = time.monotonic()
        cores, n = load or (0.0, 0)
        peak = max(peak, cores)
        quiet_since = (quiet_since or now) if cores < SETTLE_CORES else None
        if quiet_since is not None and now - quiet_since >= SETTLE_QUIET_S:
            return f"settled after {now - t0:.0f} s (peak {peak:.1f} cores, {n} processes)"
        if now - t0 >= SETTLE_MAX_S:
            return f"still {cores:.1f} cores after {SETTLE_MAX_S:.0f} s (peak {peak:.1f}, {n} processes); kept anyway"
        time.sleep(5)


def ensure_template() -> Template:
    """The shut-down template every run clones, made here when missing (see the module docstring). Call it holding a
    simulator slot: it is outside every check's deadline. Deletes only templates this harness named: unfinished ones
    whose maker is gone, and other keys' once unused for TEMPLATE_STALE_S."""
    key = template_key()
    devices = sim_list()
    if devices is None:
        fail("`simctl list devices` did not answer")
        raise AssertionError
    marks = ROOT / "templates"
    marks.mkdir(parents=True, exist_ok=True)
    ready: dict | None = None
    for d in devices:
        m = TEMPLATE_NAME.match(str(d.get("name", "")))
        if not m:
            continue
        k, maker = m.group(1), m.group(2)
        if maker is not None:
            old = time.time() - int(m.group(3)) > NEWSIM_S + 300 + SETTLE_MAX_S + 120
            if int(maker) != os.getpid() and (old or not _pid_alive(int(maker))):
                delete_simulator(d["udid"])
                say(f"deleted an unfinished template {d['name']} (its maker, pid {maker}, is gone)")
        elif k == key and ready is None and d.get("isAvailable", True):
            ready = d
        else:
            used = marks / f"{k}.used"
            idle = time.time() - used.stat().st_mtime if used.exists() else float("inf")
            if k == key or idle > TEMPLATE_STALE_S:
                delete_simulator(d["udid"])
                say(f"deleted the template {d['name']} ({'a duplicate' if k == key else 'another key, unused a day'})")
    if ready is not None:
        why = template_taint(ready, key)
        if not why:
            (marks / f"{key}.used").touch()
            return Template(ready["udid"], ready["name"], ready["name"].endswith(" Slim"))
        say(f"the template {ready['name']} {why}: making a new one")
        delete_simulator(ready["udid"])
    return build_template(key)


def template_taint(device: dict, key: str) -> str:
    """Why a ready template cannot be cloned as it is, or "": booted (only build_template boots it, under its building
    name), its slim overrides gone, a Familiar container in it, or anything in its data folder newer than the mark
    build_template left once it was shut down (a clone wrote into it)."""
    udid = device["udid"]
    if device.get("state") != "Shutdown":
        return f"is {device.get('state')}, not shut down"
    if str(device.get("name", "")).endswith(" Slim") and not slim_file(udid).is_file():
        return f"has lost its slim overrides ({slim_file(udid)})"
    held = familiar_containers(udid)
    if held:
        return f"holds {held[:3]}"
    mark = ROOT / "templates" / f"{key}.made"
    if not mark.is_file():
        return f"has no mark of when it was made ({mark})"
    cp = subprocess.run(["find", str(DEVICES / udid / "data"), "-newer", str(mark), "-print", "-quit"],
                        capture_output=True, text=True, timeout=120)
    if cp.stdout.strip():
        return f"changed after it was made ({cp.stdout.strip()[len(str(DEVICES / udid)) + 1:]})"
    return ""


def build_template(key: str) -> Template:
    """`newsim slim` (or a stock device where newsim or simslim is missing), booted once, settled, shut down, then
    renamed ready. On any failure or signal the half-made device is deleted; a later run deletes one whose maker
    died."""
    t0 = time.monotonic()
    base = f"{TEMPLATE_PREFIX}{key}-building-{os.getpid()}-{int(time.time())}"
    slim = slim_tools()
    log = ROOT / "templates" / f"{key}-make.log"
    started: list[Group] = []
    try:
        if slim:
            say(f"making the simulator template (once for key {key}): newsim slim with {SIM_PROFILE.name}, then a "
                f"boot to settle; outside the deadline (log {log})")
            with open(log, "w") as f:
                g = Group([str(NEWSIM), "slim", base, DEVICE_TYPE_ID, RUNTIME], timeout=NEWSIM_S, stdout=f,
                          env=dict(os.environ, SIMSLIM_PROFILE=str(SIM_PROFILE)))
                started.append(g)
                rc = g.finish()
            out = log.read_text(errors="replace")
            ids = re.findall(r"^([0-9A-F-]{36})$", out, re.M)
            if rc != 0 or g.timed_out or not ids:
                fail(f"`newsim slim` {'timed out' if g.timed_out else f'exited {rc}'}: {out.strip()[-400:]}")
            udid = ids[-1]
        else:
            say(f"making a stock simulator template (newsim or simslim missing here; key {key})")
            udid = simctl("create", base, DEVICE_TYPE, RUNTIME, timeout=60).stdout.strip()
        t1 = time.monotonic()
        boot = Group(["xcrun", "simctl", "bootstatus", udid, "-b"], timeout=300, stdout=subprocess.DEVNULL)
        started.append(boot)
        if boot.finish() != 0 or boot.timed_out:
            fail(f"the template {base} did not boot")
        how = settle(udid)
        simctl("shutdown", udid, timeout=120)
        final = f"{TEMPLATE_PREFIX}{key}" + (" Slim" if slim else "")
        simctl("rename", udid, final, timeout=30)
        if slim and not slim_file(udid).is_file():
            fail(f"simslim left no {slim_file(udid)} for the template {base}")
        time.sleep(2)                    # the shutdown's last writes land before the mark
        (ROOT / "templates" / f"{key}.made").touch()
        (ROOT / "templates" / f"{key}.used").touch()
        built = time.monotonic() - t0
        say(f"template {final} ({udid}) made in {built:.0f} s: newsim {t1 - t0:.0f} s, then {how}")
        return Template(udid, final, slim, built)
    except BaseException:
        for g in started:
            g.stop()
        for d in sim_list() or []:
            if str(d.get("name", "")) in (base, base + " Slim"):
                delete_simulator(d["udid"])
        raise


def _under(path: str, root: Path) -> bool:
    return path == str(root) or path.startswith(str(root) + os.sep)


def detach_clone(src: Path, dst: Path, src_logs: Path, dst_logs: Path) -> int:
    """Makes a shut-down raw clone (`simctl clone` of src into dst) independent of its source before its first boot,
    offline, as simslim's own clone does (its clone.go: "CoreSimulator's raw clone carries absolute source paths in
    symlinks and generated registries", so a booted clone writes into the source; seen here on Dec 2, the template's
    Shortcuts database and a widget cache changed during a check). It deletes the LaunchServices and FrontBoard stores
    and the other path-bound state in CLONE_RESET_DIRS (the system rebuilds them at boot), rewrites the source's UDID
    to the clone's in every property list (same length, so binary plists stay valid), and re-points every symlink
    into the source's folder or log folder at the clone's. Fails if a symlink still leads into the source. Touches
    nothing outside dst but dst_logs (created for the re-pointed log link). Returns how many entries it changed."""
    data = dst / "data"
    root = os.path.realpath(dst)
    changed = 0

    def inside(p: Path) -> bool:
        return _under(os.path.realpath(p), Path(root))

    lsd = data / "var" / "db" / "lsd"
    stores = [*lsd.glob("com.apple.LaunchServices-*.csstore*")] if lsd.is_dir() and not lsd.is_symlink() else []
    stores += [data / "Library" / "FrontBoard" / f"applicationState.db{x}" for x in ("", "-shm", "-wal")]
    for f in stores:
        if f.is_file() and not f.is_symlink() and inside(f):
            f.unlink()
            changed += 1
    # CoreSimulator is still at work on a clone after `simctl clone` returns: on Dec 3, 11:29 AM a clone's data/tmp
    # was there for is_dir() and gone for iterdir() a moment later (W16 Words Tap, with four other phone runs beside
    # it), and the check failed before its app launched. Whatever vanishes under a folder being emptied is emptied.
    for rel in CLONE_RESET_DIRS:
        d = data / rel
        if not d.is_dir() or d.is_symlink() or not inside(d):
            continue
        try:
            entries = list(d.iterdir())
        except FileNotFoundError:
            continue
        for entry in entries:
            try:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            except FileNotFoundError:
                continue
            changed += 1
    old, new = src.name.encode(), dst.name.encode()
    if len(old) != len(new):
        fail(f"cannot detach {dst.name} from {src.name}: UDIDs of different lengths")
    links: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(dst):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                links.append((p, os.readlink(p)))
            elif name.lower().endswith(".plist") and p.is_file():
                with contextlib.suppress(OSError):
                    raw = p.read_bytes()
                    if old in raw:
                        tmp = p.with_name(f".{name}.w11")
                        tmp.write_bytes(raw.replace(old, new))
                        os.chmod(tmp, p.stat().st_mode & 0o7777)
                        os.replace(tmp, p)
                        changed += 1
    for p, target in links:
        full = os.path.normpath(target if os.path.isabs(target) else os.path.join(p.parent, target))
        for a, b in ((src, dst), (src_logs, dst_logs)):
            if _under(full, a):
                mapped = str(b) + full[len(str(a)):]
                if b == dst_logs:
                    dst_logs.mkdir(parents=True, exist_ok=True)
                try:
                    p.unlink()
                except FileNotFoundError:   # gone with its folder (the same race as above); nothing to re-point
                    break
                os.symlink(mapped if os.path.isabs(target) else os.path.relpath(mapped, p.parent), p)
                changed += 1
                break
    leaks = [str(p) for p, _ in links
             if p.is_symlink() and any(_under(os.path.realpath(p), a) or
                                       _under(os.path.normpath(os.path.join(p.parent, os.readlink(p))), a)
                                       for a in (src, src_logs, Path(os.path.realpath(src))))]
    if leaks:
        fail(f"the clone {dst.name} still links into its template {src.name}: {leaks[:3]}")
    return changed


def clone_template(template: Template, name: str, timeout: float) -> tuple[str, bool]:
    """Clones the shut-down template as `name`, detaches the clone from it (detach_clone) and gives it the template's
    slim overrides; (udid, slim). The clone is not booted."""
    udid = simctl("clone", template.udid, name, timeout=timeout).stdout.strip()
    if not re.fullmatch(r"[0-9A-F-]{36}", udid):
        fail(f"`simctl clone` returned {udid!r}")
    detach_clone(DEVICES / template.udid, DEVICES / udid, SIM_LOGS / template.udid, SIM_LOGS / udid)
    src = slim_file(template.udid)
    if not (template.slim and src.is_file()):
        return udid, False
    dst = slim_file(udid)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return udid, True


def sweep_leftovers(verbose: bool = False) -> int:
    """Deletes simulators this harness named (`familiar-check-<pid>-<epoch>-<label>`) whose creating process is gone or
    that are over SIM_MAX_AGE_S old (no run lives past its deadline). Every other simulator is left alone, including
    other `familiar-check-` names it did not make."""
    n = 0
    for d in our_simulators():
        m = re.match(rf"{SIM_PREFIX}(\d+)-(\d+)-", d["name"])
        if not m:
            continue  # not named by this harness (a reviewer's own probe, say): never ours to delete
        pid, born = int(m.group(1)), int(m.group(2))
        if pid == os.getpid() or (_pid_alive(pid) and time.time() - born < SIM_MAX_AGE_S):
            continue
        delete_simulator(d["udid"])
        n += 1
        if verbose:
            say(f"deleted leftover simulator {d['name']} ({d['udid']})")
    return n


# --- (keep) kept lane simulators -------------------------------------------------------------------------------------

def lane_name(slot: int, template_name: str) -> str:
    """The kept simulator of `slot` for a template: `familiar-lane-<slot>-<template key>`."""
    m = TEMPLATE_NAME.match(template_name)
    return f"{LANE_PREFIX}{slot}-{m.group(1) if m else 'unknown'}"


def lane_slot(name: str) -> int | None:
    m = LANE_NAME.match(name)
    return int(m.group(1)) if m else None


def lane_healthy(device: dict) -> bool:
    """A kept simulator a check may inherit: up or shut down, and available (not mid-creation, booting or shutting)."""
    return device.get("state") in ("Booted", "Shutdown") and device.get("isAvailable", True) is not False


def reset_commands(udid: str) -> list[list[str]]:
    """What a check leaves on a kept simulator, gone before the next (simctl arguments, in order)."""
    return [["terminate", udid, BUNDLE_ID], ["uninstall", udid, BUNDLE_ID], ["privacy", udid, "reset", "all"],
            ["keychain", udid, "reset"]]


def lane_mark(slot: int) -> Path:
    return ROOT / "lanes" / f"{slot}.used"


def mark_lane_used(slot: int) -> None:
    lane_mark(slot).parent.mkdir(parents=True, exist_ok=True)
    lane_mark(slot).touch()


def lane_idle(slot: int, now: float | None = None) -> bool:
    """No check has used the lane for LANE_IDLE_S (a lane never marked counts as idle)."""
    try:
        used = lane_mark(slot).stat().st_mtime
    except OSError:
        return True
    return (time.time() if now is None else now) - used >= LANE_IDLE_S


def lane_devices() -> list[dict]:
    return [d for d in sim_list() or [] if lane_slot(str(d.get("name", ""))) is not None]


def shut_lanes(idle_only: bool, verbose: bool = False) -> int:
    """Shuts down kept simulators that are up and whose lane no check holds (all, or the idle ones); how many went."""
    n = 0
    for d in lane_devices():
        slot = lane_slot(d["name"])
        if d.get("state") != "Booted" or slot is None or (idle_only and not lane_idle(slot)):
            continue
        MACHINE_LOCKS.mkdir(parents=True, exist_ok=True)
        with open(MACHINE_LOCKS / f"sim-{slot}.lock", "a+") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue                          # a check holds the lane
            try:
                quiet_simctl("shutdown", d["udid"], timeout=60)
                n += 1
                if verbose:
                    say(f"shut down kept simulator {d['name']} ({d['udid']}), idle" if idle_only else
                        f"shut down kept simulator {d['name']} ({d['udid']})")
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
    return n


def watch_lanes() -> None:
    """`ios.py lanes watch`: one per machine (its lock), shutting kept simulators down after LANE_IDLE_S with no check,
    until none is up."""
    (ROOT / "lanes").mkdir(parents=True, exist_ok=True)
    with open(ROOT / "lanes" / "watch.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return                                # one is running
        say(f"lane watch: a kept simulator with no check for {LANE_IDLE_S / 60:.0f} min is shut down")
        while True:
            if not any(d.get("state") == "Booted" for d in lane_devices()):
                say("lane watch: no kept simulator is up; done")
                return
            shut_lanes(idle_only=True, verbose=True)
            time.sleep(60)


def ensure_lane_watch() -> None:
    """Starts `ios.py lanes watch` detached when none runs (the shared environment's python; the run's tree may go)."""
    (ROOT / "lanes").mkdir(parents=True, exist_ok=True)
    with open(ROOT / "lanes" / "watch.lock", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(f, fcntl.LOCK_UN)
    with open(ROOT / "lanes" / "watch.log", "a") as log:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "lanes", "watch"], stdin=subprocess.DEVNULL,
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                         cwd=str(Path(__file__).resolve().parent))


class Simulator:
    """A simulator this run clones from the template. Its name is fixed before `clone`, so cleanup finds the device
    even when the clone half-failed or timed out and never returned a UDID."""

    def __init__(self, label: str):
        self.name = f"{SIM_PREFIX}{os.getpid()}-{int(time.time())}-{label}"
        self.udid = ""
        self.slim = False
        self.armed = False
        self._boot: Group | None = None
        self.boot_seconds = 0.0
        self.clone_seconds = 0.0
        self.reset_seconds = 0.0
        self._t0 = 0.0
        self.kept = False             # (keep) the lane's kept simulator, not this run's own
        self.lane: int | None = None
        self.reused = False           # it was there; reset before the check
        self.was_booted = False
        self.tainted = False          # deleted at exit even when kept: the next run makes the lane again

    def take_kept(self, template: Template, slot: int) -> None:
        """(keep) The lane's kept simulator: reused when one of this template's key is there and healthy, else made
        as a detached clone of the template and kept. Booted by wait_booted, which also resets a reused one."""
        self._t0 = time.monotonic()
        self.kept, self.lane, self.armed = True, slot, True
        self.name = lane_name(slot, template.name)
        with template_lock(self.name):
            found = [d for d in sim_list() or [] if lane_slot(str(d.get("name", ""))) == slot]
            for d in found:
                if d.get("name") != self.name or not lane_healthy(d):
                    say(f"deleting kept simulator {d.get('name')} ({d.get('udid')}, {d.get('state')}): "
                        f"{'another template' if d.get('name') != self.name else 'a state no check should inherit'}")
                    delete_simulator(d["udid"])
            good = [d for d in found if d.get("name") == self.name and lane_healthy(d)]
            if good:
                self.udid, self.reused = good[0]["udid"], True
                self.slim, self.was_booted = slim_file(self.udid).is_file(), good[0].get("state") == "Booted"
            else:
                self.udid, self.slim = clone_template(template, self.name, timeout=60.0)
        self.clone_seconds = time.monotonic() - self._t0
        mark_lane_used(slot)
        ensure_lane_watch()
        self._boot = Group(["xcrun", "simctl", "bootstatus", self.udid, "-b"], timeout=max(1.0, time_left()),
                           stdout=subprocess.DEVNULL)

    def reset(self) -> None:
        """(keep) What the last check left: the app and its data, the grants, the keychain, the pasteboard."""
        for args in reset_commands(self.udid):
            quiet_simctl(*args, timeout=30)
        with contextlib.suppress(Exception):
            subprocess.run(["xcrun", "simctl", "pbcopy", self.udid], input="", capture_output=True, text=True,
                           timeout=30)

    def clone_and_boot(self, template: Template) -> None:
        self._t0 = time.monotonic()
        self.armed = True
        with template_lock(self.name):
            self.udid, self.slim = clone_template(template, self.name, timeout=min(60.0, max(5.0, time_left())))
        self.clone_seconds = time.monotonic() - self._t0
        self._boot = Group(["xcrun", "simctl", "bootstatus", self.udid, "-b"], timeout=max(1.0, time_left()),
                           stdout=subprocess.DEVNULL)

    def wait_booted(self) -> None:
        assert self._boot is not None
        rc = self._boot.finish()
        if self._boot.timed_out:
            self.tainted = True
            fail(f"simulator {self.name} did not boot before the deadline")
        if rc != 0:
            self.tainted = True
            fail(f"simulator {self.name} failed to boot (simctl bootstatus exited {rc})")
        self.boot_seconds = time.monotonic() - self._t0
        if self.kept and self.reused:
            t = time.monotonic()
            self.reset()
            self.reset_seconds = time.monotonic() - t
        # Settings the checks rely on: no keyboard tutorial; a microphone grant where an app asks (none needed with
        # FAMILIAR_INPUT_FILE, but a prompt must never block a run).
        simctl("privacy", self.udid, "grant", "microphone", BUNDLE_ID, check=False)

    def data_container(self) -> Path:
        cp = simctl("get_app_container", self.udid, BUNDLE_ID, "data", check=False)
        if cp.returncode != 0:
            fail(f"the app {BUNDLE_ID} is not installed on {self.name}: {cp.stderr.strip()[-200:]}")
        return Path(cp.stdout.strip())

    def delete(self, budget: float = 20) -> bool:
        """Deletes this run's device (by its UDID, or by its unique name when the create never answered) and
        verifies it is gone. True when no device of ours remains; False when one survived or simctl could not
        say."""
        if self._boot is not None:
            self._boot.stop()
        if self.kept and not self.tainted:
            if self.lane is not None:
                mark_lane_used(self.lane)
            return True                           # (keep) it stays for the lane's next check
        if not self.armed:
            return True
        end = time.monotonic() + budget
        for _ in range(3):
            devices = sim_list(timeout=max(2.0, min(10.0, end - time.monotonic())))
            if devices is not None:
                owned = [d["udid"] for d in devices if d.get("name") == self.name or (self.udid and
                                                                                      d.get("udid") == self.udid)]
                if not owned:
                    return True
                for udid in owned:
                    delete_simulator(udid, timeout=max(2.0, end - time.monotonic()))
            if time.monotonic() > end:
                break
        devices = sim_list(timeout=10)
        return devices is not None and not any(d.get("name") == self.name or (self.udid and d.get("udid") == self.udid)
                                               for d in devices)


# --- UI tests -----------------------------------------------------------------------------------------------------

@dataclass
class UiResult:
    ok: bool
    rc: int
    seconds: float
    log: Path
    started: bool
    checks: list[tuple[str, dict]] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def all(self, key: str) -> list[dict]:
        return [v for k, v in self.checks if k == key]

    def get(self, key: str) -> dict | None:
        rows = self.all(key)
        return rows[-1] if rows else None

    def need(self, key: str, why: str) -> dict:
        row = self.get(key)
        if row is None:
            fail(f"the UI test never reported `{key}` ({why}); {self.why()}")
        return row

    def at(self, key: str, field_: str = "at") -> float:
        return ts(self.need(key, "a time the verdict needs")[field_])

    def why(self) -> str:
        if self.failures:
            return "UI test: " + " | ".join(self.failures[:3])
        return f"UI test exited {self.rc}; log {self.log}"


class UiTest:
    """One `xcodebuild test-without-building -only-testing:` run in the background, in its own process group, killed
    at `timeout` by a timer of its own whatever the driver beside it is doing; CHECK lines are echoed live."""

    def __init__(self, cmd: list[str], env: dict, log: Path, timeout: float):
        self.log = log
        self.timeout = timeout
        self.checks: list[tuple[str, dict]] = []
        self.lines: list[str] = []
        self.started = False
        self.t0 = time.monotonic()
        self._f = open(log, "w")
        self.group = Group(cmd, timeout=timeout, env=env, stdout=subprocess.PIPE, text=True)
        self.proc = self.group.proc
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self._f.write(line)
            self._f.flush()
            line = line.rstrip("\n")
            self.lines.append(line)
            if line.startswith("Test Case '-[") and "started" in line:
                self.started = True
            m = CHECK_LINE.match(line.strip())
            if m:
                with contextlib.suppress(ValueError):
                    row = json.loads(m.group(2))
                    self.checks.append((m.group(1), row))
                    shown = {k: v for k, v in row.items() if k != "at"}
                    say(f"  ui {row.get('at', '')[11:23]} {m.group(1)} {json.dumps(shown) if shown else ''}".rstrip())

    def running(self) -> bool:
        return self.group.running()

    def wait(self) -> UiResult:
        self.group.finish()
        self._reader.join(10)
        self._f.close()
        if self.group.timed_out:
            fail(f"the UI test did not finish within {self.timeout:.0f} s (log {self.log})")
        text = "\n".join(self.lines)
        ok = self.proc.returncode == 0 and "** TEST EXECUTE SUCCEEDED **" in text
        failures = [ln.strip() for ln in self.lines if re.search(r": error: |crashed|Crash:|Assertion Failure", ln)]
        if not ok and not failures:
            failures = [ln.strip() for ln in self.lines[-6:] if ln.strip()]
        return UiResult(ok, self.proc.returncode, time.monotonic() - self.t0, self.log, self.started,
                        list(self.checks), failures)

    def stop(self) -> None:
        self.group.stop()
        self._reader.join(5)
        with contextlib.suppress(Exception):
            self._f.close()


# Where nothing listens: the server a UI test's app is given when the check names none, so no check reaches the
# standing server on Atlas by default (ios/probe.py and LaunchConfig under XCTest use the same).
UNROUTABLE_SERVER = "ws://127.0.0.1:9/ws"


def runner_env(env: dict[str, str], base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment xcodebuild runs a UI test with: `env` as `TEST_RUNNER_<KEY>` values (FamiliarCheck passes the
    FAMILIAR_* ones to the app), with a server always named."""
    full = dict(os.environ if base is None else base)
    full.update({f"TEST_RUNNER_{k}": v for k, v in {"FAMILIAR_SERVER": UNROUTABLE_SERVER, **env}.items()})
    return full


def app_env(server_ws: str, input_file: Path, *, autostart: bool = True, **extra: str) -> dict[str, str]:
    """The launch environment of PROTOCOL.md (FAMILIAR_*) plus the UI test's own CHECK_* values. Checks always speak
    silently (Atlas sits in a friend's home). `autostart=False` leaves FAMILIAR_AUTOSTART out, so the app opens on its
    start screen (A0 drives realm, mode and Start)."""
    env = {"FAMILIAR_SERVER": server_ws, "FAMILIAR_INPUT_FILE": str(input_file), "FAMILIAR_RESET": "1"}
    if autostart:
        env["FAMILIAR_AUTOSTART"] = "1"
    env.update({k: str(v) for k, v in extra.items()})
    env["FAMILIAR_SPEECH"] = "silent"
    return env


# --- one check's run ------------------------------------------------------------------------------------------------

class IosRun:
    """A build workspace, mirror, xcodegen, build (two slots), a fresh booted simulator, all within the check's one
    deadline; everything removed on exit. See the module docstring."""

    def __init__(self, check: str, label: str | None = None):
        self.check = check
        self.label = label or Path(check).stem.split("_")[0]
        self.app = Path()
        self.sim = Simulator(self.label)
        self.template: Template | None = None
        self.dir = Path()
        self.ws = Path()
        self.mirror = Path()          # the build's copy of the sources: mirror/ios (the app), mirror/checks/ios
        self.dd = Path()
        self.project = Path()
        self.check_sources: list[Path] = []
        self.times: dict[str, float] = {}
        self.slot_wait = 0.0          # seconds waited for the simulator slot (outside the deadline)
        self.ui_runs: list[UiTest] = []
        self.stage = "starting"
        self.expired = False
        self._closing = False
        self._done = threading.Event()
        self._stack = contextlib.ExitStack()
        self._t0 = time.monotonic()
        self._old_handlers: dict[int, object] = {}

    # lifecycle
    def __enter__(self) -> IosRun:
        require_atlas(self.check)
        self.app = require_app()
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self._old_handlers[sig] = signal.signal(sig, self._on_signal)
        self._old_handlers[signal.SIGALRM] = signal.signal(signal.SIGALRM, self._on_deadline)
        try:
            runs = ROOT / "runs.noindex"      # Spotlight skips the name (Dec 3: it indexed every run)
            runs.mkdir(parents=True, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            self.dir = runs / f"{self.label}-{stamp}-{os.getpid()}"
            self.dir.mkdir()
            # The simulator slot comes before the deadline, the workspace and the simulator: the wait is bounded on its
            # own (SIM_SLOT_WAIT_S), and the slot is released last, after the simulator is verified gone.
            self.stage = "waiting for a simulator slot"
            slot, self.slot_wait = self._stack.enter_context(simulator_slot(self.check))
            if self.slot_wait > 1:
                say(f"got simulator slot {slot} after {self.slot_wait:.0f} s")
            self.stage = "making sure of the simulator template"
            with template_lock(self.check):        # outside the deadline: made once per key, minutes when it is
                self.template = ensure_template()
            if self.template.built_s:
                self.times["template (once)"] = self.template.built_s
            # The build workspace too comes before the deadline: its wait is the harness's queue, not the check's
            # work (a3 on train 39, Dec 3, 1:02 PM: 154 s of its 270 s went waiting, and its last UI test ran out).
            self.stage = "waiting for a build workspace"
            key = caller_key()
            n, waited = self._stack.enter_context(one_of(
                [f"ws-{key}-{i}" for i in range(WORKSPACES_PER_CALLER)], self.check,
                f"this caller's build workspaces ({key}; the {_deadline_s:.0f} s deadline starts once one is free)",
                limit=SIM_SLOT_WAIT_S))
            if waited > 1:
                say(f"got a build workspace after {waited:.0f} s")
            start_clock()
            left = time_left()
            if left < 5:
                fail(f"{self.check} has {left:.0f} s of its {_deadline_s:.0f} s deadline left before it builds")
            signal.setitimer(signal.ITIMER_REAL, left)
            threading.Thread(target=self._watchdog, name="ios-deadline", daemon=True).start()
            say(f"run folder (kept if this check fails): {self.dir}; deadline {_deadline_s:.0f} s; simulator slot "
                f"{slot} of {SIM_SLOTS}; build workspace {n} of {WORKSPACES_PER_CALLER}")
            self.stage = "sweeping leftover simulators"
            sweep_leftovers()
            prune_workspaces()
            self.ws = ROOT / "ws" / f"{key}-{n}"
            self.ws.mkdir(parents=True, exist_ok=True)
            (self.ws / "last-used").touch()
            self.mirror, self.dd = self.ws / "src", self.ws / "dd.noindex"
            self.stage = "cloning the simulator"
            if KEEP_SIMS:
                self.sim.take_kept(self.template, slot)
            else:
                self.sim.clone_and_boot(self.template)
            self.build()
            self.stage = "booting the simulator"
            self.sim.wait_booted()
            load = device_load(self.sim.udid)
            procs = f"{load[1] if load else '?'} processes"
            if self.sim.kept and self.sim.reused:
                up = "booted already" if self.sim.was_booted else f"booted in {self.sim.boot_seconds:.1f} s"
                say(f"kept simulator {self.sim.name} reused ({up}, reset in {self.sim.reset_seconds:.1f} s); {procs}")
            elif self.sim.kept:
                say(f"kept simulator {self.sim.name} made for lane {slot} (clone {self.sim.clone_seconds:.1f} s), "
                    f"booted in {self.sim.boot_seconds:.1f} s (in parallel with the build); {procs}")
            else:
                say(f"simulator {self.sim.name}, a {'slim ' if self.sim.slim else ''}clone of {self.template.name} "
                    f"(clone {self.sim.clone_seconds:.1f} s), booted in {self.sim.boot_seconds:.1f} s (in parallel "
                    f"with the build); {procs}")
            self.times["simulator"] = self.sim.boot_seconds
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        self.stage = "running the check"
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._closing:
            return
        self._closing = True
        signal.setitimer(signal.ITIMER_REAL, 0)
        failed = exc_type is not None and not (exc_type is SystemExit and exc.code in (0, None))
        gone = True
        try:
            for ui in self.ui_runs:
                ui.stop()
            for pgid in list(_groups):
                kill_group(pgid)
            if failed and self.ui_runs and self._has_dir() and self._hard_left() > 12:
                self._keep_diagnostics()
            if self.expired or (failed and self.stage in ("cloning the simulator", "booting the simulator")):
                self.sim.tainted = True           # (keep) no lane inherits a simulator a run ran out of time on
            self.stage = "deleting the simulator"
            gone = self.sim.delete(budget=max(5.0, self._hard_left() - 3))
        finally:
            self._stack.close()          # the workspace, then the simulator slot (after the simulator is gone)
            for sig, handler in self._old_handlers.items():
                signal.signal(sig, handler)
            if failed or not gone:
                self._mark_failed()
                self._prune()
            elif self._has_dir():
                shutil.rmtree(self.dir, ignore_errors=True)
            self._done.set()
        if not gone:
            fail(f"simulator {self.sim.name} ({self.sim.udid or 'no UDID'}) survived deletion; "
                 "`checks/on_atlas.sh ios.py sweep` removes it")

    def _hard_left(self) -> float:
        """Seconds until the watchdog takes over (a few before the deadline)."""
        return watchdog_at() - time.monotonic()

    def _has_dir(self) -> bool:
        """True once this run's folder exists (never the unset Path(), which is the working directory)."""
        return bool(self.dir.name) and self.dir.is_dir()

    def _on_deadline(self, _signum, _frame) -> None:
        if self._closing:
            return
        self.expired = True
        for pgid in list(_groups):
            kill_group(pgid)
        fail(f"{self.check} reached its {_deadline_s:.0f} s deadline while {self.stage} "
             f"({time.monotonic() - _STARTED:.0f} s in); its xcodebuild was killed and its simulator deleted")

    def _on_signal(self, signum, _frame) -> None:
        if self._closing:
            return
        for pgid in list(_groups):
            kill_group(pgid)
        print(f"FAIL: interrupted by signal {signum}; the run's simulator and servers are being removed", flush=True)
        raise SystemExit(1)

    def _watchdog(self) -> None:
        """At the hard deadline, if the check has not finished unwinding: kills every process it started (by PID),
        deletes its simulator, marks the run failed and exits. The kernel frees its locks."""
        hard = watchdog_at()
        while not self._done.wait(max(0.0, min(1.0, hard - time.monotonic()))):
            if time.monotonic() >= hard:
                break
        if self._done.is_set():
            return
        print(f"FAIL: {self.check} did not finish unwinding by its {_deadline_s:.0f} s deadline (while {self.stage}); "
              "killing what it started and deleting its simulator", flush=True)
        for pgid in list(_groups):
            kill_group(pgid)
        with contextlib.suppress(Exception):
            for pid in descendants(os.getpid()):
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGKILL)
        gone = False
        with contextlib.suppress(Exception):
            gone = self.sim.delete(budget=max(3.0, _STARTED + _deadline_s - 1 - time.monotonic()))
        with contextlib.suppress(Exception):
            self._mark_failed(f"watchdog; simulator {'deleted' if gone else 'NOT verified gone'}")
        sys.stdout.flush()
        os._exit(1)

    def _mark_failed(self, how: str = "") -> None:
        """Marks the run folder as a finished, failed run (the only kind pruning removes)."""
        if self._has_dir():
            with contextlib.suppress(OSError):
                (self.dir / "FAILED").write_text(json.dumps({"check": self.check, "pid": os.getpid(), "stage":
                                                             self.stage, "at": local(time.time()), "how": how}))

    def _keep_diagnostics(self) -> None:
        """The app's container and its recent log, into the run folder (silently: the FAIL line stays last), within
        what is left before the deadline."""
        with contextlib.suppress(Exception):
            cp = quiet_simctl("get_app_container", self.sim.udid, BUNDLE_ID, "data",
                              timeout=min(10.0, self._hard_left() - 10))
            if cp is not None and cp.returncode == 0:
                src = Path(cp.stdout.strip()) / "Library" / "Application Support" / "Familiar"
                if src.exists():
                    shutil.copytree(src, self.dir / "app-container", dirs_exist_ok=True)
        budget = self._hard_left() - 15
        if self.expired or budget < 5:
            return
        with contextlib.suppress(Exception):
            cp = subprocess.run(["xcrun", "simctl", "spawn", self.sim.udid, "log", "show", "--last", "10m", "--style",
                                 "compact", "--predicate", 'process == "Familiar" OR subsystem BEGINSWITH '
                                 '"com.gregorovich.familiar"'], capture_output=True, text=True,
                                timeout=min(60.0, budget), stdin=subprocess.DEVNULL)
            (self.dir / "app.log").write_text(cp.stdout[-4_000_000:])

    def _prune(self) -> None:
        """Keeps the newest KEEP_FAILED_RUNS finished, failed runs; never touches a run without a FAILED mark (still
        running, or passed and deleted by itself)."""
        done = []
        for d in self.dir.parent.iterdir():
            marker = d / "FAILED"
            m = re.search(r"-(\d+)$", d.name)
            if not marker.is_file() or (m and int(m.group(1)) != os.getpid() and _pid_alive(int(m.group(1)))):
                continue
            with contextlib.suppress(OSError):
                done.append((marker.stat().st_mtime, d))
        for _, old in sorted(done, reverse=True)[KEEP_FAILED_RUNS:]:
            shutil.rmtree(old, ignore_errors=True)

    def _run(self, cmd: list[str], *, cwd: Path, log: Path, timeout: float, what: str) -> int:
        """`cmd` in its own process group, output to `log`; fails when it outlives `timeout` or the deadline."""
        with open(log, "w") as f:
            g = Group(cmd, timeout=min(timeout, time_left()), cwd=cwd, stdout=f)
            rc = g.finish()
        if g.timed_out:
            fail(f"{what} did not finish in {g.timeout:.0f} s (log {log})")
        return rc

    # build
    def build(self) -> None:
        """Mirrors the app and checks/ios into this run's workspace (held for the whole run, so nothing else changes
        them), generates the project there, checks the test target from the generated project, and builds for
        testing into the workspace's derived data."""
        self.stage = "mirroring the sources into the build workspace"
        t = time.monotonic()
        app = self.mirror / "ios"
        mirror_tree(self.app, app, keep=generated)
        mirror_tree(CHECK_SOURCES, self.mirror / "checks" / "ios")
        self.stage = "generating the project"
        log = self.dir / "xcodegen.log"
        rc = self._run([XCODEGEN, "generate", "--quiet"], cwd=app, log=log, timeout=120, what="`xcodegen generate`")
        if rc != 0:
            fail(f"`xcodegen generate` exited {rc}: {log.read_text(errors='replace')[-600:]}")
        self.times["xcodegen"] = time.monotonic() - t
        self.project = project_file(app)
        kind, sources = test_target(self.project)
        if kind != UI_TESTING:
            fail(f"the generated {TEST_TARGET} is {kind or 'of no product type'}, not a UI-testing bundle "
                 "(PROTOCOL.md)")
        want = sorted(p.resolve() for p in (self.mirror / "checks" / "ios").glob("*.swift"))
        got = sorted({p.resolve() for p in sources})
        if got != want:
            missing = [p.name for p in want if p not in got]
            extra = [str(p) for p in got if p not in want]
            fail(f"the generated {TEST_TARGET} must compile exactly checks/ios/*.swift (PROTOCOL.md: its sources are "
                 f"../checks/ios/); missing {missing}, extra {extra[:4]}")
        self.check_sources = got
        log = self.dir / "build.log"
        self.stage = "waiting for a build slot"
        with build_slot(self.check) as (_, waited):
            if waited > 1:
                say(f"got a build slot after {waited:.0f} s")
            self.stage = "building for testing"
            t = time.monotonic()
            cmd = ["xcodebuild", "build-for-testing", "-project", str(self.project), "-scheme", SCHEME,
                   "-destination", f"id={self.sim.udid}", "-derivedDataPath", str(self.dd), "-quiet",
                   "-skipPackagePluginValidation", "-skipMacroValidation",
                   "COMPILER_INDEX_STORE_ENABLE=NO", "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Manual",
                   "DEVELOPMENT_TEAM=", "PROVISIONING_PROFILE_SPECIFIER="]
            rc = self._run(cmd, cwd=app, log=log, timeout=time_left(), what="build-for-testing")
            self.times["build"] = time.monotonic() - t
        if rc != 0:
            errors = [ln.strip() for ln in log.read_text(errors="replace").splitlines() if "error:" in ln]
            fail(f"build-for-testing failed (exit {rc}): {' | '.join(errors[:4]) or 'see ' + str(log)}")
        say(f"mirror and xcodegen {self.times['xcodegen']:.1f} s ({TEST_TARGET} compiles exactly the {len(got)} "
            f"files of checks/ios), build-for-testing {self.times['build']:.1f} s (workspace {self.ws.name})")

    def products(self) -> Path:
        return self.dd / "Build" / "Products" / "Debug-iphonesimulator"

    def built_app(self) -> Path:
        """The built .app whose bundle id is BUNDLE_ID."""
        for app in sorted(self.products().glob("*.app")):
            with contextlib.suppress(Exception):
                info = plistlib.loads((app / "Info.plist").read_bytes())
                if info.get("CFBundleIdentifier") == BUNDLE_ID:
                    return app
        fail(f"no built app with bundle id {BUNDLE_ID} in {self.products()}")
        raise AssertionError

    # state for a check
    def home(self, name: str) -> Path:
        h = self.dir / f"home-{name}"
        h.mkdir(parents=True, exist_ok=True)
        return h

    # UI tests
    def start_ui_test(self, cls: str, method: str, env: dict[str, str], timeout: float) -> UiTest:
        """Starts one UI test, killed by its own timer at `timeout` or at the check's deadline, whichever is
        first. FAMILIAR_SPEECH is always silent."""
        n = len(self.ui_runs) + 1
        env = {**env, "FAMILIAR_SPEECH": "silent"}
        limit = max(1.0, min(timeout, time_left()))
        cmd = ["xcodebuild", "test-without-building", "-project", str(self.project), "-scheme", SCHEME,
               "-destination", f"id={self.sim.udid}", "-derivedDataPath", str(self.dd),
               f"-only-testing:{TEST_TARGET}/{cls}/{method}", "-parallel-testing-enabled", "NO",
               "-disable-concurrent-destination-testing", "-collect-test-diagnostics", "never",
               "-resultBundlePath", str(self.dir / f"test-{n}.xcresult")]
        full = runner_env(env)
        say(f"ui test {cls}/{method} on {self.sim.name} (at most {limit:.0f} s)")
        ui = UiTest(cmd, full, self.dir / f"test-{n}-{cls}-{method}.log", limit)
        self.ui_runs.append(ui)
        return ui

    def ui_test(self, cls: str, method: str, env: dict[str, str], timeout: float,
                during: Callable[[UiTest], None] | None = None) -> UiResult:
        """Runs one UI test (and `during(ui)` beside it, in this thread). The test is killed at `timeout` or the
        check's deadline whatever `during` is doing; if `during` raises, the test is stopped. One retry if the test
        never started (a simulator hiccup) and time allows; a test that started and failed is the app's verdict."""
        for attempt in (1, 2):
            self.stage = f"running the UI test {cls}/{method}"
            ui = self.start_ui_test(cls, method, env, timeout)
            try:
                if during is not None:
                    during(ui)
            except BaseException:
                ui.stop()
                raise
            result = ui.wait()
            if result.started or attempt == 2 or time_left() < 30:
                break
            say(f"the UI test never started (exit {result.rc}); retrying once: {result.why()}")
        self.times[f"test {cls}.{method}"] = result.seconds
        say(f"ui test {cls}/{method}: {'passed' if result.ok else 'FAILED'} in {result.seconds:.1f} s")
        return result

    def local_session(self, session_id: str) -> Path:
        """The app's own folder for a session: Library/Application Support/Familiar/sessions/<id>/."""
        return self.sim.data_container() / LOCAL_SESSIONS / session_id

    def summary(self) -> str:
        total = time.monotonic() - _STARTED
        parts = [f"{k} {v:.0f} s" for k, v in self.times.items()]
        return (f"times: {', '.join(parts)}, total {total:.0f} s of the {_deadline_s:.0f} s deadline (after "
                f"{self.slot_wait:.0f} s waiting for a simulator slot, outside it)")


# --- watching the server ------------------------------------------------------------------------------------------

def find_session(home: Path) -> Path | None:
    found = sorted(home.glob("*/sessions/*/*/session.json"))
    return found[0].parent if found else None


def wait_session(home: Path, timeout: float, alive: Callable[[], bool] = lambda: True) -> Path | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and alive():
        d = find_session(home)
        if d is not None:
            return d
        time.sleep(0.2)
    return find_session(home)


class Sampler:
    """Samples the stored sample count (audio.pcm size / 2) of the session under a FAMILIAR_HOME every `every` s,
    as (unix time, samples); 0 before the session or its audio exists."""

    def __init__(self, home: Path, every: float = 0.2):
        self.home = home
        self.every = every
        self.rows: list[tuple[float, int]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> Sampler:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(5)

    def _run(self) -> None:
        path: Path | None = None
        while not self._stop.is_set():
            if path is None:
                d = find_session(self.home)
                path = d / "audio.pcm" if d else None
            n = 0
            if path is not None:
                with contextlib.suppress(OSError):
                    n = path.stat().st_size // 2
            self.rows.append((time.time(), n))
            self._stop.wait(self.every)

    def at(self, t: float) -> int:
        """The last sample taken at or before `t`."""
        n = 0
        for when, value in self.rows:
            if when > t:
                break
            n = value
        return n

    def between(self, a: float, b: float) -> list[tuple[float, int]]:
        return [(t, n) for t, n in self.rows if a <= t <= b]

    def stalls(self, a: float, b: float, excused: list[tuple[float, float]], span: float = 3.0) -> list[float]:
        """Starts of `span`-second stretches inside [a, b], none touching an excused window, in which the count did
        not grow."""
        out = []
        t = a
        while t + span <= b:
            if not any(t < y and t + span > x for x, y in excused) and self.at(t + span) <= self.at(t):
                out.append(t)
            t += 0.5
        return out


# --- the flaky link -------------------------------------------------------------------------------------------------

def _rst(sock: socket.socket) -> None:
    with contextlib.suppress(OSError):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    with contextlib.suppress(OSError):
        sock.close()


class _Pair:
    def __init__(self, client: socket.socket, upstream: socket.socket):
        self.client, self.upstream = client, upstream
        self.cut = threading.Event()


class FlakyProxy:
    """A TCP proxy on 127.0.0.1 between the app and the server. During each outage window (seconds after the first
    connection it accepts) it severs every open connection (RST) and refuses new ones (accepted, then RST). `ws` is
    the URL to give the app; `windows()` the outages in unix time; `log` what happened, (time, text)."""

    def __init__(self, target_port: int, outages: list[tuple[float, float]]):
        self.target = target_port
        self.outages = sorted(outages)
        self.t0: float | None = None
        self.log: list[tuple[float, str]] = []
        self.severed = 0
        self.refused = 0
        self.accepted = 0
        self._pairs: set[_Pair] = set()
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

    def windows(self) -> list[tuple[float, float]]:
        return [] if self.t0 is None else [(self.t0 + a, self.t0 + b) for a, b in self.outages]

    def __enter__(self) -> FlakyProxy:
        for t in self._threads:
            t.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._srv.close()
        with self._lock:
            pairs = list(self._pairs)
        for p in pairs:
            p.cut.set()
        for t in self._threads:
            t.join(3)

    def _note(self, text: str) -> None:
        self.log.append((time.time(), text))

    def _down(self, now: float) -> bool:
        return self.t0 is not None and any(a <= now - self.t0 < b for a, b in self.outages)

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
                self._note("first connection: outage clock starts")
            if self._down(now):
                self.refused += 1
                self._note("refused (outage)")
                _rst(c)
                continue
            try:
                u = socket.create_connection(("127.0.0.1", self.target), timeout=5)
            except OSError as e:
                self._note(f"upstream refused: {e}")
                _rst(c)
                continue
            c.setblocking(True)
            u.setblocking(True)
            pair = _Pair(c, u)
            with self._lock:
                self._pairs.add(pair)
            self.accepted += 1
            self._note("accepted")
            threading.Thread(target=self._pump, args=(pair,), daemon=True).start()

    def _pump(self, pair: _Pair) -> None:
        socks = [pair.client, pair.upstream]
        try:
            while not pair.cut.is_set() and not self._stop.is_set():
                ready, _, _ = select.select(socks, [], [], 0.05)
                for s in ready:
                    data = s.recv(65536)
                    if not data:
                        raise EOFError
                    (pair.upstream if s is pair.client else pair.client).sendall(data)
        except (OSError, EOFError, ValueError):
            pass
        finally:
            with self._lock:
                self._pairs.discard(pair)
            if pair.cut.is_set():
                _rst(pair.client)
                _rst(pair.upstream)
            else:
                for s in socks:
                    with contextlib.suppress(OSError):
                        s.close()

    def _cut_loop(self) -> None:
        begun: set[int] = set()
        ended: set[int] = set()
        while not self._stop.is_set():
            if self.t0 is not None:
                elapsed = time.time() - self.t0
                for i, (a, b) in enumerate(self.outages):
                    if i not in begun and elapsed >= a:
                        begun.add(i)
                        with self._lock:
                            pairs = list(self._pairs)
                        for p in pairs:
                            p.cut.set()
                        self.severed += len(pairs)
                        self._note(f"outage {i + 1} begins: severed {len(pairs)} connection(s)")
                    if i in begun and i not in ended and elapsed >= b:
                        ended.add(i)
                        self._note(f"outage {i + 1} ends")
            self._stop.wait(0.02)


# --- a viewer that drives the listener ------------------------------------------------------------------------------

async def drive_says(ws_url: str, home: Path, *, every: float, enough: Callable[[Path], bool], max_says: int,
                     alive: Callable[[], bool], stop_after: float | None = None, text: str = "check driver say",
                     wait_for_session: float = 150) -> dict:
    """Waits for the app's session under `home`, joins it as a viewer (`watch`) and sends `say` every `every` s, so
    the fake listener triggers, until `enough(session_dir)`, `max_says`, `stop_after` seconds after the session
    appeared, or the UI test ends. Returns {"session": dir, "says": n, "seen": [viewer messages]}."""
    d = await asyncio.to_thread(wait_session, home, wait_for_session, alive)
    if d is None:
        return {"session": None, "says": 0, "seen": []}
    appeared = time.monotonic()
    sid = json.loads((d / "session.json").read_text())["session_id"]
    async with Client(ws_url) as c:
        await c.send(type="watch", session_id=sid)

        async def drain() -> None:
            while True:
                msg = await c.next(timeout=3600)
                if msg is None or msg.get("type") == "__closed__":
                    return

        reader = asyncio.create_task(drain())
        n = 0
        try:
            while alive() and n < max_says and not enough(d):
                if stop_after is not None and time.monotonic() - appeared > stop_after:
                    break
                n += 1
                await c.send(type="say", text=f"{text} {n}")
                await asyncio.sleep(every)
            while alive():                      # keep watching (and reading) until the UI test ends
                await asyncio.sleep(0.25)
        finally:
            reader.cancel()
            with contextlib.suppress(BaseException):
                await reader
    return {"session": d, "says": n, "seen": list(c.seen)}


# --- verdict helpers ------------------------------------------------------------------------------------------------

def events(session: Path, kind: str | None = None) -> list[dict]:
    rows = read_jsonl(session / "events.jsonl")
    return [e for e in rows if kind is None or e.get("kind") == kind]


def session_meta(session: Path) -> dict:
    return json.loads((session / "session.json").read_text())


def phone_recording(run: IosRun, session_id: str) -> bytes:
    """The app's own recording of a session, once its session.json shows every written sample acked (PROTOCOL.md:
    `session.end` sends the rest and waits for the ack of the last sample before `stop`)."""
    local_dir = run.local_session(session_id)
    pcm = local_dir / "audio.pcm"
    if not pcm.exists():
        fail(f"the app has no local recording at {pcm} (PROTOCOL.md: the phone's recording comes first)")
    data = pcm.read_bytes()
    meta_path = local_dir / "session.json"
    if not meta_path.exists():
        fail(f"no {meta_path}")
    meta = json.loads(meta_path.read_text())
    written, acked = meta.get("samples_written"), meta.get("samples_acked")
    if written != len(data) // 2 or acked != written:
        fail(f"the app's session.json says samples_written {written}, samples_acked {acked}; its file holds "
             f"{len(data) // 2}, and session.end must wait for the ack of the last sample")
    return data


def ended_by_app(session: Path, end_tap: float) -> None:
    """One `stopped` event, from the app's `stop` (no reason), after the `session.end` tap: the session stayed open
    until then (a file input that runs out does not end it)."""
    stops = events(session, "stopped")
    if len(stops) != 1 or stops[0].get("reason"):
        fail(f"the app did not end the session itself: stopped events {stops} (session.end must send `stop`)")
    if ts(stops[0]["at"]) < end_tap:
        fail(f"the session stopped at {stops[0]['at']}, before the session.end tap ({local(end_tap)})")


# --- self-test: the proxy and the sampler, with `familiar replay` and no app ----------------------------------------

def selftest() -> None:
    """A realtime `familiar replay` of 30 s of noise through the FlakyProxy with three outages: the server logs three
    reconnects, stores the audio sample for sample, and the Sampler sees no growth inside any outage."""
    import random

    from lib import audio_matches, check_env, familiar, last_json, passed, server, temp_home

    with temp_home("familiar-ios-selftest-") as home:
        rnd = random.Random(7)
        pcm = struct.pack(f"<{RATE * 30}h", *(rnd.randint(-8000, 8000) for _ in range(RATE * 30)))
        clip = home / "noise.wav"
        with wave.open(str(clip), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        env = check_env(home)
        outages = [(4.0, 6.5), (12.0, 14.5), (20.0, 22.5)]
        with server(env, "--stt", "off", "--listener", "off", "--host", "127.0.0.1") as srv:
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            with FlakyProxy(port, outages) as proxy, Sampler(home) as sampler:
                cp = familiar(["replay", str(clip), "--server", proxy.ws, "--realtime", "--realm", "personal",
                               "--input", "file"], env, timeout=120, check=True)
                windows = proxy.windows()
        out = last_json(cp.stdout)
        d = find_session(home)
        if d is None:
            fail("no session folder")
        stored = (d / "audio.pcm").read_bytes()
        problem = audio_matches(stored, pcm, events(d))
        if problem:
            fail(f"through the proxy: {problem}")
        reconnects = events(d, "reconnect")
        if len(reconnects) < 3 or proxy.severed < 3:
            fail(f"expected three severed links and reconnects: severed {proxy.severed}, refused {proxy.refused}, "
                 f"reconnect events {len(reconnects)}, replay says {out.get('reconnects')}")
        for a, b in windows:
            inside = sampler.between(a + 0.3, b)
            if inside and inside[-1][1] > inside[0][1]:
                fail(f"the sampler saw audio stored inside the outage {local(a)} to {local(b)}")
        for t, text in proxy.log:
            say(f"  proxy {local(t)[11:23]} {text}")
        passed(f"FlakyProxy: {proxy.severed} severs, {proxy.refused} refusals, {len(reconnects)} reconnects; "
               f"{len(stored) // 2} samples stored sample for sample; Sampler flat inside every outage")


def run_on_stub(args: list[str]) -> None:
    """`ios.py stub <check.py> [--deadline S]`, the harness self-test: runs an A check against the throwaway stub app
    on Atlas (STUB_APP) instead of ios/, in workspaces of its own, optionally with a shorter deadline (which proves a
    run killed at its deadline leaves no simulator, xcodebuild or lock). Not a verdict on ios/; statement commands
    never come through here."""
    import runpy

    import ios as harness  # the module the check imports (this file runs as __main__)

    if not args or not args[0].endswith(".py"):
        print("usage: ios.py stub <check.py> [--deadline S]")
        sys.exit(2)
    if "--deadline" in args:
        harness._deadline_s = float(args[args.index("--deadline") + 1])
    harness._selftest_app = STUB_APP
    say(f"HARNESS SELF-TEST: {args[0]} against the stub at {STUB_APP}, not ios/; deadline {harness._deadline_s:.0f} s")
    sys.argv = [str(Path(__file__).parent / args[0])]
    runpy.run_path(sys.argv[0], run_name="__main__")


def main() -> None:
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "selftest":
        selftest()
    elif what == "stub":
        run_on_stub(sys.argv[2:])
    elif what == "sweep":
        require_atlas("ios.py sweep")
        n = sweep_leftovers(verbose=True)
        say(f"PASS: deleted {n} leftover familiar-check simulator(s)")
    elif what == "prune":
        require_atlas("ios.py prune")
        n = prune_workspaces(verbose=True)
        say(f"PASS: deleted {n} build workspace(s) unused for {WORKSPACE_IDLE_S / 3600:.0f} h or over "
            f"{WORKSPACE_BUDGET_BYTES >> 30} GiB in all")
    elif what == "lanes":
        require_atlas("ios.py lanes")
        sub = sys.argv[2] if len(sys.argv) > 2 else "list"
        if sub == "watch":
            watch_lanes()
        elif sub == "shutdown":
            say(f"PASS: shut down {shut_lanes(idle_only=False, verbose=True)} kept simulator(s)")
        elif sub == "delete":
            n = 0
            for d in lane_devices():
                delete_simulator(d["udid"])
                n += 1
                say(f"deleted kept simulator {d['name']} ({d['udid']})")
            say(f"PASS: deleted {n} kept simulator(s)")
        else:
            for d in lane_devices():
                slot = lane_slot(d["name"])
                try:
                    used = f"used {(time.time() - lane_mark(slot).stat().st_mtime) / 60:.0f} min ago"
                except OSError:
                    used = "never used"
                say(f"{d['name']} ({d['udid']}) {d.get('state')}, {used}")
            say(f"PASS: {len(lane_devices())} kept simulator(s)")
    elif what == "template":
        require_atlas("ios.py template")
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda signum, _f: fail(f"stopped by signal {signum}"))
        with simulator_slot("ios.py template"):
            t = ensure_template()
        say(f"PASS: template {t.name} ({t.udid}), {'slim' if t.slim else 'stock'}, "
            f"{f'made in {t.built_s:.0f} s' if t.built_s else 'already made'}; it holds no Familiar container")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
