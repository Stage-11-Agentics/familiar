"""Runs the app's probes: XCTest cases in the hostless unit-test bundle FamiliarProbes (ios/Probes/*.swift, compiled
with the app's sources except FamiliarApp.swift), on a simulator this run creates and deletes.

Usage, on Atlas: `uv run --frozen python ios/probe.py [TestClass | TestClass/testMethod ...]` (none: every probe).
Prints `PASS: ...` or `FAIL: ...` last and exits 0 only when every named selector matched at least one test case that
ran and passed, no case failed, and the run's simulator is gone. A selector that matches no test (an unknown or empty
class, a misspelt method) fails the run and is named.

- Builds from a copy of ios/ in <repo>/.probes.noindex/src (git-ignored; derived data beside it), so a build never
  writes into the working tree and the A checks' generated project is never touched. One run per checkout at a time
  (an fcntl lock). Like the A checks, a run first takes one of checks/ios.py's machine-wide simulator slots (one
  Familiar simulator at a time on Atlas, probes included; the wait is outside the deadline) and builds in one of its
  build slots. From another machine, run it through `checks/on_atlas.sh ../ios/probe.py`, in the checks' one turn.
- Its simulator is named familiar-probe-<pid>-<epoch>, a clone of checks/ios.py's template *(w11)* (made there once,
  outside the deadline, if missing), so no probe run first-boots a device; it is deleted on exit, failure, deadline or
  SIGTERM/SIGINT, and a simulator that survives its deletion fails the run. A run first deletes familiar-probe-
  simulators whose creating process is gone or that are over an hour old. It never touches any other simulator.
- FAMILIAR_SPEECH=silent is set for the tests; nothing in a probe plays audio.
- The deadline (DEADLINE_S) bounds the build and the simulator. The tests are bounded by progress instead: a test case
  must finish within TESTS_STALL_S of the one before, and the whole test phase within TESTS_MAX_S (Dec 3, 4:13 PM:
  the bundle outgrew a fixed 540 s at 265 cases, about 2 s each, and a run cut by it had said nothing). A run cut
  short names the case it was in and how many had passed.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "checks"))
# the A checks' machine-wide slots and simulator template
from ios import (  # noqa: E402
    KEEP_SIMS,
    Simulator,
    Template,
    build_slot,
    clone_template,
    ensure_template,
    forget_slim,
    simulator_slot,
    start_clock,
)

SCHEME = "FamiliarProbes"
# Where nothing listens: what the probes' process is told as FAMILIAR_SERVER, so a probe that reads the environment
# never reaches the standing server on Atlas (one did on Dec 3, 8:49 AM, and composed a leave card on Atin's ended
# session; LaunchConfig under XCTest defaults to the same). Checks keep the same value in checks/ios.py.
UNROUTABLE_SERVER = "ws://127.0.0.1:9/ws"
SIM_PREFIX = "familiar-probe-"
SIM_MAX_AGE_S = 3600
DEADLINE_S = 540.0          # the build (cold, minutes) and the simulator; the tests have their own bounds below
TESTS_STALL_S = 180.0       # a test case must finish within this of the one before (the slowest probe takes 68 s)
TESTS_MAX_S = 1800.0        # and the test phase within this (checks/on_atlas.sh stops any check at 2400 s)
# "Test Case '-[FamiliarProbes.Class method]' started." then "... passed (0.3 seconds)." or failed; newer runners
# write "Class.method()".
CASE = re.compile(r"Test [Cc]ase '-?\[?(?:\w+\.)?(\w+)[ .](\w+)(?:\(\))?\]?' (started|passed|failed)")
WORK = REPO / ".probes.noindex"
XCODEGEN = shutil.which("xcodegen") or "/opt/homebrew/bin/xcodegen"
CLASS = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(/[A-Za-z_][A-Za-z0-9_]*)?$")

_start = time.monotonic()
_sim_name = ""
# (keep) The lane's kept simulator this run holds, never named by _sim_name: cleanup() deletes it only when the run
# is cut short (a signal, the deadline). Dec 3, 2:17 PM: the first probe run with FAMILIAR_KEEP_SIMS=1 put the
# lane's name in _sim_name and its exit cleanup deleted the lane a0 had just made.
_kept: Simulator | None = None


def say(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str) -> None:
    say("FAIL: " + " | ".join(x.strip() for x in msg.strip().splitlines() if x.strip()))
    sys.exit(1)


def left() -> float:
    return max(1.0, DEADLINE_S - (time.monotonic() - _start))


def simctl(*args: str, timeout: float = 60) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True,
                              timeout=max(1.0, timeout), stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return None


def devices() -> list[dict]:
    cp = simctl("list", "devices", "-j", timeout=30)
    if cp is None or cp.returncode != 0:
        return []
    with contextlib.suppress(ValueError):
        return [d for ds in json.loads(cp.stdout).get("devices", {}).values() for d in ds]
    return []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def delete(udid: str) -> None:
    simctl("shutdown", udid, timeout=30)
    simctl("delete", udid, timeout=60)
    forget_slim(udid)


def sweep() -> None:
    """Deletes this runner's leftovers: familiar-probe-<pid>-<epoch> whose process is gone or that are over an hour
    old. Any other name, familiar-probe- included when it does not match, is left alone."""
    for d in devices():
        m = re.fullmatch(rf"{SIM_PREFIX}(\d+)-(\d+)", str(d.get("name", "")))
        if not m:
            continue
        pid, born = int(m.group(1)), int(m.group(2))
        if pid != os.getpid() and (not alive(pid) or time.time() - born > SIM_MAX_AGE_S):
            delete(d["udid"])
            say(f"deleted leftover simulator {d['name']}")


def cleanup() -> str:
    """Deletes this run's own simulator by its unique name (the create may not have returned a UDID). A kept lane
    simulator is not this run's to delete: it stays for the lane's next check, unless this is a run cut short (a
    signal, the deadline), which taints and deletes it, as ios.py does for a check. Returns an error when a simulator
    survives its deletion, else ""."""
    global _sim_name, _kept
    if _kept is not None:
        kept, _kept = _kept, None
        kept.tainted = True
        return "" if kept.delete(budget=20) else f"the tainted kept simulator {kept.name} survived deletion"
    if not _sim_name:
        return ""
    name, _sim_name = _sim_name, ""
    for d in devices():
        if d.get("name") == name:
            delete(d["udid"])
    if any(d.get("name") == name for d in devices()):
        return f"simulator {name} survived its deletion"
    return ""


def finish(error: str) -> None:
    """Deletes the simulator, then fails with `error`; a surviving simulator fails the run too."""
    leftover = cleanup()
    fail(" | ".join(x for x in (error, leftover) if x))


def unmatched(selectors: list[str], passed: set[tuple[str, str]]) -> list[str]:
    """The selectors (`Class` or `Class/method`) that no passed test case matches."""
    out = []
    for sel in selectors:
        cls, _, method = sel.partition("/")
        if not any(c == cls and (not method or m == method) for c, m in passed):
            out.append(sel)
    return out


def on_signal(signum: int, _frame) -> None:
    finish(f"stopped by signal {signum}")


def on_alarm(_signum: int, _frame) -> None:
    passed, failed, running = progress(WORK / "logs" / "test.log")
    where = (f"in {running}" if running else
             "before the tests started" if not passed + failed else "between test cases")
    finish(f"the probes did not finish in time ({where}; {passed} passed, {failed} failed so far)")


def progress(log: Path) -> tuple[int, int, str]:
    """From a test log as far as it has been written: cases passed, cases failed, and the case running as
    `Class.method` ("" when none has started or the last one finished)."""
    try:
        text = log.read_text(errors="replace")
    except OSError:
        return 0, 0, ""
    passed = failed = 0
    running = ""
    for cls, method, state in CASE.findall(text):
        if state == "started":
            running = f"{cls}.{method}"
        else:
            running = ""
            if state == "passed":
                passed += 1
            else:
                failed += 1
    return passed, failed, running


def run(cmd: list[str], log: Path, cwd: Path, env: dict | None = None) -> int:
    with open(log, "w") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            return proc.wait(timeout=left())
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise


def run_tests(cmd: list[str], log: Path, cwd: Path, env: dict | None, stall_s: float = TESTS_STALL_S,
              max_s: float = TESTS_MAX_S, poll_s: float = 2.0) -> int:
    """The test phase: xcodebuild's exit code, unless no test case finishes for `stall_s` or the phase runs past
    `max_s`, when the process group is stopped and the run fails naming the case it was in and the count so far."""
    with open(log, "w") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        t0 = last = time.monotonic()
        done = 0
        try:
            while True:
                try:
                    return proc.wait(timeout=poll_s)
                except subprocess.TimeoutExpired:
                    pass
                passed, failed, running = progress(log)
                now = time.monotonic()
                if passed + failed != done:
                    done, last = passed + failed, now
                if now - last > stall_s:
                    why = f"no test case finished for {stall_s:.0f} s"
                elif now - t0 > max_s:
                    why = f"the tests ran past {max_s:.0f} s"
                else:
                    continue
                fail(f"{why}, in {running or 'no test case'} ({passed} passed, {failed} failed so far)")
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise


def errors(log: Path, limit: int = 6) -> str:
    lines = list(dict.fromkeys(ln.strip() for ln in log.read_text(errors="replace").splitlines() if "error:" in ln))
    return " | ".join(lines[:limit]) if lines else f"see {log}"


def runner_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment xcodebuild runs the probes with: the host app speaks silently and names the unroutable server,
    both as the test runner's and as a launched child's (`TEST_RUNNER_` and `SIMCTL_CHILD_` prefixes)."""
    given = {"FAMILIAR_SPEECH": "silent", "FAMILIAR_SERVER": UNROUTABLE_SERVER}
    env = dict(os.environ if base is None else base)
    for key, value in given.items():
        env[f"TEST_RUNNER_{key}"] = value
        env[f"SIMCTL_CHILD_{key}"] = value
    return env


def main() -> None:
    global _start
    classes = sys.argv[1:]
    bad = [c for c in classes if not CLASS.match(c)]
    if bad:
        fail(f"not a test class (or Class/method): {bad}")
    if sys.platform != "darwin":
        fail("the probes build an iOS simulator app: run them on Atlas")
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGHUP, on_signal)
    signal.signal(signal.SIGALRM, on_alarm)
    WORK.mkdir(exist_ok=True)
    lock = open(WORK / "run.lock", "a+")
    fcntl.flock(lock, fcntl.LOCK_EX)
    with simulator_slot("ios/probe.py") as (slot, waited):
        if waited > 1:
            say(f"got a simulator slot after {waited:.0f} s")
        template = ensure_template()   # outside the deadline: made once per key
        _start = time.monotonic()   # the deadline starts once the slot is held and the template is there
        start_clock()               # ios.py's clock too: a kept simulator's boot wait is bounded by it
        signal.alarm(int(DEADLINE_S))
        try:
            verdict = probe(classes, template, slot)
        except BaseException:   # SystemExit, and any error: the clone never outlives the run
            if leftover := cleanup():
                say("FAIL: " + leftover)
            raise
        signal.alarm(0)
        if leftover := cleanup():
            fail(leftover)
        say(verdict)


def probe(classes: list[str], template: Template, slot: int = 0) -> str:
    """Builds and runs the probes; returns the PASS line, or fails. The caller deletes the simulator (a kept lane
    simulator, with FAMILIAR_KEEP_SIMS=1, stays for the lane's next run unless tainted)."""
    global _sim_name, _kept
    src, dd, logs = WORK / "src", WORK / "dd.noindex", WORK / "logs"
    logs.mkdir(exist_ok=True)
    (logs / "test.log").unlink(missing_ok=True)   # a run cut short reads this run's progress, never the last run's
    sweep()

    t0 = time.monotonic()
    boot = None
    kept: Simulator | None = None
    if KEEP_SIMS:
        kept = Simulator("probe")
        kept.take_kept(template, slot)
        _kept = kept                          # the lane's, not this run's: _sim_name stays empty
        sim_name, udid, slim = kept.name, kept.udid, kept.slim
    else:
        _sim_name = sim_name = f"{SIM_PREFIX}{os.getpid()}-{int(time.time())}"
        udid, slim = clone_template(template, sim_name, timeout=60)
        boot = subprocess.Popen(["xcrun", "simctl", "bootstatus", udid, "-b"], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        # A mirror of ios/ with mtimes kept (rsync -a), so the next build is incremental; generated files survive.
        # The project also names checks/ios (the A checks' UI-test target), so it comes along, though never built.
        for rel, extra in (("ios", ["--exclude", "*.xcodeproj", "--exclude", "build/"]), ("checks/ios", [])):
            (src / rel).mkdir(parents=True, exist_ok=True)
            cp2 = subprocess.run(["rsync", "-a", "--delete", *extra, f"{REPO / rel}/", f"{src / rel}/"],
                                 capture_output=True, text=True)
            if cp2.returncode != 0:
                fail(f"copying {rel}/ failed: {cp2.stderr.strip()[-300:]}")
        app = src / "ios"
        if run([XCODEGEN, "generate", "--quiet"], logs / "xcodegen.log", app) != 0:
            fail(f"xcodegen failed: {(logs / 'xcodegen.log').read_text(errors='replace')[-400:]}")
        common = ["-project", str(app / "Familiar.xcodeproj"), "-scheme", SCHEME, "-destination", f"id={udid}",
                  "-derivedDataPath", str(dd)]
        with build_slot("ios/probe.py") as (_, waited):
            if waited > 1:
                say(f"got a build slot after {waited:.0f} s")
            t1 = time.monotonic()
            rc = run(["xcodebuild", "build-for-testing", *common, "-quiet", "COMPILER_INDEX_STORE_ENABLE=NO",
                      "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Manual", "DEVELOPMENT_TEAM="],
                     logs / "build.log", app)
            build_s = time.monotonic() - t1
        if rc != 0:
            fail(f"build-for-testing failed (exit {rc}): {errors(logs / 'build.log')}")
        if kept is not None:
            kept.wait_booted()                    # boots it if down; resets a reused one; taints one that fails
            up = "booted already" if kept.was_booted else "booted"
            how = (f"kept simulator {sim_name} reused ({up}, reset in {kept.reset_seconds:.1f} s)" if kept.reused
                   else f"kept simulator {sim_name} made for lane {slot}")
        else:
            if boot.wait(timeout=left()) != 0:
                fail("the simulator did not boot")
            how = f"simulator {sim_name} ({'slim ' if slim else ''}clone of {template.name})"
        say(f"built in {build_s:.0f} s; {how} ready after {time.monotonic() - t0:.0f} s")
        only = [f"-only-testing:{SCHEME}/{c}" for c in classes]
        env = runner_env()
        result = WORK / "result.xcresult"
        shutil.rmtree(result, ignore_errors=True)
        t2 = time.monotonic()
        signal.alarm(int(TESTS_MAX_S) + 60)       # the tests' backstop; run_tests bounds them by progress
        rc = run_tests(["xcodebuild", "test-without-building", *common, *only, "-resultBundlePath", str(result)],
                       logs / "test.log", app, env)
        test_s = time.monotonic() - t2
        text = (logs / "test.log").read_text(errors="replace")
        # "Test Case '-[FamiliarProbes.Class method]' passed" (or "Class.method()" on newer runners)
        cases = [(c, m, st) for c, m, st in re.findall(
            r"Test [Cc]ase '-?\[?(?:\w+\.)?(\w+)[ .](\w+)(?:\(\))?\]?' (passed|failed)", text)]
        for line in text.splitlines():
            if ": error: " in line or re.search(r"Test [Cc]ase .* (passed|failed)", line):
                say("  " + line.strip()[-300:])
        shutil.rmtree(result, ignore_errors=True)
        failed = [f"{c}/{m}" for c, m, st in cases if st == "failed"]
        passed = {(c, m) for c, m, st in cases if st == "passed"}
        missing = unmatched(classes, passed)
        what = " ".join(classes) or "every probe"
        if rc != 0 or failed or not cases or missing:
            parts = [f"{what}: {len(failed)} of {len(cases)} test cases failed (xcodebuild exit {rc})"]
            if failed:
                parts.append("failed: " + ", ".join(failed[:8]))
            if missing:
                parts.append("no passed test matches: " + ", ".join(missing))
            if not cases:
                parts.append("no test case ran; see " + str(logs / "test.log"))
            fail("; ".join(parts))
        total = time.monotonic() - _start
        return f"PASS: {what}: {len(cases)} test cases passed (tests {test_s:.0f} s, run {total:.0f} s)"
    finally:
        if kept is not None:
            _kept = None                      # from here the run's own exit (cleanup) has nothing of the lane's
            if not kept.delete(budget=30):
                say(f"FAIL: the tainted kept simulator {kept.name} survived deletion")
        elif boot is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(boot.pid, signal.SIGKILL)


if __name__ == "__main__":
    main()
