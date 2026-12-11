"""W11 Warm simulators: the phone checks clone one settled, slim template instead of first-booting a stock simulator
each run (the host operator, Tue Dec 1, 7:27 AM), and each run still starts with nothing of an earlier one.

`checks/on_atlas.sh w11_warm.py`, on Atlas, holding the checks' simulator slot (as an A check does):

1. The template (checks/ios.py `ensure_template`, made if missing): shut down, slim overrides present, and no Familiar
   container in its data folder.
2. Isolation: clone A boots and is given state of each kind a check could leave: a file in its data folder, a defaults
   key in the app's domain, a microphone grant for the app (TCC), and a root certificate in its keychain, each
   carrying one token. A is shut down, the token is found on its disk, and A is deleted. Clone B, from the same
   template, boots: the token is nowhere in B's data folder or the template's, B has no grant for the app, and its
   defaults have no such key.
3. The boot: B's clone and boot times, its process count (a slim clone: under SLIM_MAX_PROCESSES; stock is about
   280), `simslim verify` against checks/ios-sim-profile.json, the CPU seconds B's own processes used (`ps -S` over
   its launchd_sim tree, which does not depend on what else Atlas runs), and Atlas's idle (`top`, every 2 s) for
   BASELINE_S before the clone and until 60 s after the boot: minimum, median and seconds under 40%.

`checks/on_atlas.sh w11_warm.py idle <check.py> [args]` runs any check unchanged while sampling Atlas's idle the same
way through its first IDLE_WINDOW_S, and the CPU seconds of every familiar-check- or familiar-probe- simulator it
boots, then prints the samples and repeats the check's verdict line last; it exits as the check does (the before
and after in docs/research/w11-warmsim.md; it imports nothing from ios.py, so it also runs in an older tree).
"""
from __future__ import annotations

import contextlib
import os
import re
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import fail, passed

CHECK = "w11_warm.py"
IDLE_EVERY_S = 2
IDLE_WINDOW_S = 90
AFTER_BOOT_S = 60
BASELINE_S = 20
SLIM_MAX_PROCESSES = 150
DRILL_DEADLINE_S = 420
APP = "com.gregorovich.familiar"


def say(msg: str) -> None:
    print(msg, flush=True)


class IdleSampler:
    """Atlas's CPU idle from `top -l N -n 0 -s 2`, one (unix time, idle %) per sample; top's first sample (since
    boot) is dropped."""

    def __init__(self, seconds: float):
        self.rows: list[tuple[float, float]] = []
        n = int(seconds / IDLE_EVERY_S) + 2
        self.proc = subprocess.Popen(["top", "-l", str(n), "-n", "0", "-s", str(IDLE_EVERY_S)], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True)
        self.t0 = time.time()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        first = True
        for line in self.proc.stdout:
            m = re.search(r"CPU usage:.* ([0-9.]+)% idle", line)
            if not m:
                continue
            if first:
                first = False
                continue
            self.rows.append((time.time(), float(m.group(1))))

    def stop(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self.proc.terminate()
        self.proc.wait(10)
        self._thread.join(5)

    def summary(self, a: float, b: float) -> str:
        vals = [v for t, v in self.rows if a <= t <= b]
        if not vals:
            return "no idle samples"
        low = sum(IDLE_EVERY_S for v in vals if v < 40)
        return (f"idle min {min(vals):.0f}%, median {statistics.median(vals):.0f}%, {low} s under 40% "
                f"({len(vals)} samples every {IDLE_EVERY_S} s)")

    def timeline(self, a: float, b: float) -> list[str]:
        rows = [(t, v) for t, v in self.rows if a <= t <= b]
        out = []
        for i in range(0, len(rows), 15):
            chunk = rows[i:i + 15]
            out.append(f"  +{chunk[0][0] - a:4.0f} s  " + " ".join(f"{v:3.0f}" for _, v in chunk))
        return out


def cpu_seconds(text: str) -> float:
    """ps's `time` ([dd-][hh:]mm:ss.ss) in seconds."""
    days, _, rest = text.rpartition("-")
    secs = 0.0
    for part in rest.split(":"):
        secs = secs * 60 + float(part)
    return (int(days) if days else 0) * 86400 + secs


class DeviceCpu:
    """Every IDLE_EVERY_S, the CPU seconds each wanted simulator's own processes have used since it booted: its
    launchd_sim and everything under it, from `ps -S` (a reaped child's time counts in its parent). Independent of
    what else the Mac runs. `want(udid, name)` picks the devices."""

    def __init__(self, want: Callable[[str, str], bool]):
        self.want = want
        self.names: dict[str, str] = {}
        self.rows: list[tuple[float, dict[str, float]]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _names(self) -> None:
        import json
        cp = run(["xcrun", "simctl", "list", "devices", "-j"], timeout=30)
        with contextlib.suppress(ValueError):
            for devices in json.loads(cp.stdout).get("devices", {}).values():
                for d in devices:
                    self.names[d["udid"]] = d.get("name", "?")

    def sample(self) -> None:
        cp = run(["ps", "-S", "-axo", "pid=,ppid=,time=,command="], timeout=10)
        secs: dict[int, float] = {}
        children: dict[int, list[int]] = {}
        roots: dict[str, int] = {}
        for line in cp.stdout.splitlines():
            parts = line.split(None, 3)
            if len(parts) < 4:
                continue
            with contextlib.suppress(ValueError):
                pid, ppid = int(parts[0]), int(parts[1])
                secs[pid] = cpu_seconds(parts[2])
                children.setdefault(ppid, []).append(pid)
                m = re.search(r"launchd_sim .*/Devices/([0-9A-F-]{36})/", parts[3])
                if m:
                    roots[m.group(1)] = pid
        if any(u not in self.names for u in roots):
            self._names()
        row: dict[str, float] = {}
        for udid, root in roots.items():
            if not self.want(udid, self.names.get(udid, "?")):
                continue
            total, todo = 0.0, [root]
            while todo:
                p = todo.pop()
                total += secs.get(p, 0.0)
                todo += children.get(p, [])
            row[udid] = total
        self.rows.append((time.time(), row))

    def _run(self) -> None:
        while not self._stop.is_set():
            with contextlib.suppress(Exception):
                self.sample()
            self._stop.wait(IDLE_EVERY_S)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(15)

    def summary(self, a: float, b: float) -> list[str]:
        """Per device seen in [a, b]: the CPU seconds it had used 20, 40 and 60 s after it was first seen, the most
        seen (its total falls as it is torn down), and the peak rate."""
        out = []
        for udid in dict.fromkeys(u for _, row in self.rows for u in row):
            pts = [(t, row[udid]) for t, row in self.rows if udid in row and a <= t <= b]
            if not pts:
                continue
            seen = pts[0][0]

            def by(dt: float, pts=pts, seen=seen) -> str:
                vals = [v for t, v in pts if t <= seen + dt]
                return f"{vals[-1]:.0f}" if vals and pts[-1][0] >= seen + dt - IDLE_EVERY_S else "-"

            rates = [(v2 - v1) / (t2 - t1) for (t1, v1), (t2, v2) in zip(pts, pts[1:], strict=False) if t2 > t1]
            out.append(f"{self.names.get(udid, udid)}: {by(20)} / {by(40)} / {by(60)} CPU s by 20 / 40 / 60 s after "
                       f"it appeared (+{seen - a:.0f} s); at most {max(v for _, v in pts):.0f} CPU s; peak "
                       f"{max(rates, default=0):.1f} cores over {IDLE_EVERY_S} s")
        return out or ["no familiar simulator seen"]


# --- idle: any check, sampled -----------------------------------------------------------------------------------------

def idle(args: list[str]) -> None:
    if not args or not args[0].endswith(".py"):
        print("usage: w11_warm.py idle <check.py> [args]")
        sys.exit(2)
    sampler = IdleSampler(IDLE_WINDOW_S)
    devices = DeviceCpu(lambda _udid, name: name.startswith(("familiar-check-", "familiar-probe-")))
    t0 = time.time()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / args[0]), *args[1:]], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, bufsize=1,
                            start_new_session=True)   # signals reach it once, forwarded

    def forward(signum, _frame) -> None:
        with contextlib.suppress(ProcessLookupError):
            proc.send_signal(signum)

    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, forward)
    last = ""
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        say(f"[+{time.time() - t0:5.1f} s] {line}")
        if line.strip():
            last = line.strip()
    rc = proc.wait()
    sampler.stop()
    devices.stop()
    say(f"Atlas idle (%) every {IDLE_EVERY_S} s from the start of {args[0]}:")
    for row in sampler.timeline(t0, t0 + IDLE_WINDOW_S):
        say(row)
    say(f"IDLE {args[0]}, first {IDLE_WINDOW_S} s: {sampler.summary(t0, t0 + IDLE_WINDOW_S)}")
    for row in devices.summary(t0, t0 + IDLE_WINDOW_S):
        say(f"SIMCPU {args[0]}, first {IDLE_WINDOW_S} s: {row}")
    for row in devices.summary(t0, time.time()):
        say(f"SIMCPU {args[0]}, whole run: {row}")
    say(last if last.startswith(("PASS", "FAIL")) else f"FAIL: {args[0]} exited {rc} with no verdict line")
    sys.exit(rc)


# --- the drill --------------------------------------------------------------------------------------------------------

def run(cmd: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)


def holds_token(folder: Path, token: str) -> list[str]:
    """Files under `folder` whose bytes contain `token` (grep, binary as text)."""
    cp = run(["grep", "-rlaF", "--", token, str(folder)], timeout=180)
    return [ln for ln in cp.stdout.splitlines() if ln]


def mic_grants(data: Path, client: str) -> list[tuple]:
    """The device's TCC rows for `client` (read-only; tccd may hold the database)."""
    db = data / "Library" / "TCC" / "TCC.db"
    if not db.exists():
        return []
    for _ in range(5):
        try:
            with contextlib.closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)) as c:
                return c.execute("SELECT service, client, auth_value FROM access WHERE client = ?",
                                 (client,)).fetchall()
        except sqlite3.OperationalError:
            time.sleep(1)
    fail(f"could not read {db}")
    return []


def drill() -> None:
    import ios

    if not ios.on_atlas():
        fail(f"run it on Atlas: `checks/on_atlas.sh {CHECK}`")
    token = f"familiar-w11-{os.getpid()}-{int(time.time())}"
    names = {k: f"{ios.SIM_PREFIX}{os.getpid()}-{int(time.time())}-w11{k}" for k in "ab"}

    def cleanup() -> None:
        for d in ios.sim_list() or []:
            if d.get("name") in names.values():
                ios.delete_simulator(d["udid"])

    def on_alarm(_s, _f) -> None:
        fail(f"the drill did not finish within {DRILL_DEADLINE_S} s")

    def on_term(signum, _frame) -> None:
        fail(f"stopped by signal {signum}")

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_term)
    with ios.simulator_slot(CHECK) as (_, waited):
        if waited > 1:
            say(f"got the simulator slot after {waited:.0f} s")
        template = ios.ensure_template()
        signal.signal(signal.SIGALRM, on_alarm)
        signal.alarm(DRILL_DEADLINE_S)
        try:
            verdict = drill_with(ios, template, token, names)
        finally:
            signal.alarm(0)
            cleanup()
        devices = ios.sim_list()
        if devices is None:
            fail("`simctl list devices` did not answer, so the clones' deletion is unproven")
        left = [d["name"] for d in devices if d.get("name") in names.values()]
        if left:
            fail(f"simulators survived their deletion: {left}")
    passed(verdict)


def drill_with(ios, template, token: str, names: dict[str, str]) -> str:
    tdata = ios.DEVICES / template.udid / "data"
    held = ios.familiar_containers(template.udid)
    if held:
        fail(f"the template holds Familiar containers: {held}")
    if ios.slim_tools() and not (template.slim and ios.slim_file(template.udid).is_file()):
        fail(f"simslim is here but the template {template.name} has no slim overrides ({ios.slim_file(template.udid)})")
    say(f"template {template.name} ({template.udid}): shut down, {'slim' if template.slim else 'stock'}, no Familiar "
        f"container{f', made in {template.built_s:.0f} s' if template.built_s else ''}")

    # A: leave state of every kind, then prove it reached A's disk.
    a, _ = ios.clone_template(template, names["a"], timeout=60)
    if run(["xcrun", "simctl", "bootstatus", a, "-b"], timeout=240).returncode != 0:
        fail(f"clone A ({a}) did not boot")
    adata = ios.DEVICES / a / "data"
    (adata / "Library" / f"{token}.txt").write_text(token)
    cp = run(["xcrun", "simctl", "spawn", a, "defaults", "write", APP, "w11.marker", "-string", token])
    if cp.returncode != 0:
        fail(f"`defaults write` on A failed: {cp.stderr.strip()[-300:]}")
    client = APP     # the app is not installed on A; if simctl refuses its id, a system app's grant stands in
    cp = run(["xcrun", "simctl", "privacy", a, "grant", "microphone", client])
    if cp.returncode != 0:
        say(f"note: `simctl privacy grant microphone {APP}` refused ({cp.stderr.strip()[-160:]}); granting Safari")
        client = "com.apple.mobilesafari"
        cp = run(["xcrun", "simctl", "privacy", a, "grant", "microphone", client])
        if cp.returncode != 0:
            fail(f"`simctl privacy grant microphone {client}` on A failed: {cp.stderr.strip()[-300:]}")
    with tempfile.TemporaryDirectory(prefix="familiar-w11-") as tmp:
        pem = Path(tmp) / "root.pem"
        cp = run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(Path(tmp) / "key.pem"),
                  "-out", str(pem), "-days", "1", "-subj", f"/CN={token}"])
        if cp.returncode != 0:
            fail(f"openssl could not make the drill's certificate: {cp.stderr.strip()[-300:]}")
        cp = run(["xcrun", "simctl", "keychain", a, "add-root-cert", str(pem)])
        if cp.returncode != 0:
            fail(f"`simctl keychain add-root-cert` on A failed: {cp.stderr.strip()[-300:]}")
    time.sleep(2)
    run(["xcrun", "simctl", "shutdown", a], timeout=120)
    on_a = holds_token(adata, token)
    grants_a = mic_grants(adata, client)
    kinds = {"file": any(f.endswith(f"{token}.txt") for f in on_a),
             "defaults": any("Preferences" in f and APP in f for f in on_a),
             "keychain": any(re.search(r"(?i)trust|keychain", f) for f in on_a),
             "grant": bool(grants_a)}
    say(f"clone A ({a}) after the drill, shut down: the token in {len(on_a)} file(s) "
        f"({', '.join(sorted({Path(f).name for f in on_a})[:6])}); microphone grants {grants_a}; {kinds}")
    missing = [k for k, ok in kinds.items() if not ok]
    if missing:
        fail(f"the drill's state did not all reach A's disk ({missing} missing), so its absence on B would prove "
             f"nothing: token files {on_a[:8]}")
    ios.delete_simulator(a)

    # B: a fresh clone; sample Atlas's idle from BASELINE_S before the clone until AFTER_BOOT_S after the boot.
    sampler = IdleSampler(300)
    devices = DeviceCpu(lambda _udid, name: name == names["b"])
    time.sleep(BASELINE_S)
    t0 = time.time()
    b, slim = ios.clone_template(template, names["b"], timeout=60)
    t_clone = time.time() - t0
    boot = subprocess.Popen(["xcrun", "simctl", "bootstatus", b, "-b"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    try:
        if boot.wait(240) != 0:
            fail(f"clone B ({b}) did not boot")
    except subprocess.TimeoutExpired:
        boot.kill()
        fail(f"clone B ({b}) did not boot in 240 s")
    t_boot = time.time()
    time.sleep(AFTER_BOOT_S)
    procs = (ios.device_load(b) or (0.0, 0))[1]
    sampler.stop()
    devices.stop()
    idle_line = sampler.summary(t0, t_boot + AFTER_BOOT_S)
    cpu_line = devices.summary(t0, t_boot + AFTER_BOOT_S)[0]
    say(f"clone B ({b}): clone {t_clone:.1f} s, boot {t_boot - t0 - t_clone:.1f} s, {'slim' if slim else 'stock'}, "
        f"{procs} processes")
    say(f"Atlas idle (%) every {IDLE_EVERY_S} s from {BASELINE_S} s before B's clone (+0) until {AFTER_BOOT_S} s "
        "after its boot:")
    for row in sampler.timeline(t0 - BASELINE_S, t_boot + AFTER_BOOT_S):
        say(row)
    say(f"IDLE before B's clone: {sampler.summary(t0 - BASELINE_S, t0)}")
    say(f"IDLE clone B: {idle_line}")
    say(f"SIMCPU clone B: {cpu_line}")
    if slim:
        cp = run([str(ios.SIMSLIM), "verify", b, "--profile", str(ios.SIM_PROFILE)], timeout=120)
        if cp.returncode != 0:
            fail(f"`simslim verify` says B is not slim as the profile says: {(cp.stdout + cp.stderr).strip()[-400:]}")
        if procs >= SLIM_MAX_PROCESSES:
            fail(f"B runs {procs} processes; a slim clone runs under {SLIM_MAX_PROCESSES}")
        say("simslim verify: B matches checks/ios-sim-profile.json")

    # Isolation: nothing of A on B or in the template.
    bdata = ios.DEVICES / b / "data"
    cp = run(["xcrun", "simctl", "spawn", b, "defaults", "read", APP, "w11.marker"])
    if cp.returncode == 0:
        fail(f"B's defaults hold A's key: {cp.stdout.strip()}")
    grants_b = mic_grants(bdata, client)
    if grants_b:
        fail(f"B holds grants for the app: {grants_b}")
    on_b = holds_token(bdata, token)
    on_t = holds_token(tdata, token)
    if on_b or on_t:
        fail(f"A's token is on B ({on_b[:4]}) or in the template ({on_t[:4]})")
    say(f"B and the template hold nothing of A: no token in either data folder, no defaults key, no {client} grant")
    ios.delete_simulator(b)
    tdev = next((d for d in ios.sim_list() or [] if d.get("udid") == template.udid), None)
    taint = ios.template_taint(tdev, ios.template_key()) if tdev else "is gone"
    if taint:
        fail(f"after two clones booted, the template {template.name} {taint}")
    say("the template is untouched after two clones booted and were deleted (nothing newer than its mark)")
    return (f"template {template.name} {'(made now) ' if template.built_s else ''}holds no Familiar container; "
            f"A's file, defaults key, microphone grant and keychain certificate never reach B or the template, and "
            f"nothing of either clone reached the template; "
            f"B is a {'slim ' if slim else ''}clone ({procs} processes) up in {t_boot - t0:.1f} s; {cpu_line}")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "idle":
        idle(sys.argv[2:])
    elif len(sys.argv) == 1:
        drill()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
