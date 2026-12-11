"""The device drive's checks on a simulator on Atlas: the same probe build and the same UI checks that
`scripts/device-drive` runs on Hoplite 17, before the phone, against a scripted room of their own.

Run by `scripts/device-drive --sim [--app-ref REF] [--only ...]`, which calls `checks/on_atlas.sh
../ios/device/sim.py` from the tree it built (REF's, with ios/device/ and scripts/device-drive laid over it), so the
run takes a phone lane like every phone check. Here, on Atlas:

- The room: the e2e harness's Room (`e2e/harness.py`), on 127.0.0.1 and a free port, for this run only and stopped
  with it, as every phone check starts its own server. It is W17 Pixel's scripted room (android/tools/fake_server.py
  on w17/pixel: three lines on a 21 s cycle, a comment card per listener request, Odile Marchetti named every third
  round, a typed "what should I say" answered with a line to say), with the repo's synthetic programme
  (ios/Probes/Fixtures/w16-schedule/schedule.json and its people) served to the phone (FAMILIAR_SCHEDULE_PHONE on) and
  SAY OUT LOUD on cards (FAMILIAR_SAY_CARDS on). Synthetic words, people and audio only.
- The simulator, the deadline, the build slot and the cleanup: checks/ios.py's IosRun (the lead's harness, imported,
  never edited), with its build replaced by the probe's (scripts/device-drive's mirror: the probe bundle id, the
  probe's FamiliarCheck copy, ios/device/DeviceChecks.swift and ProbeEnv.m), built for that simulator, unsigned. A
  fresh clone every run (never a kept lane simulator: their reset knows only Familiar's bundle id).
- Each chosen run as on the phone, silent; a simulator screenshot at the same moments, kept in
  ~/swarm/familiar-device-sim/<stamp>/ (`SCREENS <dir>` is printed for the caller to copy back); the CHECK lines and
  the drive's verdicts printed; exit 0 when every run passed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "checks"), str(REPO / "e2e")]
import harness  # noqa: E402  (e2e/harness.py: the real server and the fake model)

import ios  # noqa: E402  (checks/ios.py, the lead's harness: imported, never edited)

_loader = importlib.machinery.SourceFileLoader("device_drive", str(REPO / "scripts" / "device-drive"))
_spec = importlib.util.spec_from_loader("device_drive", _loader)
drive = importlib.util.module_from_spec(_spec)
_loader.exec_module(drive)

# W17 Pixel's scripted room (android/tools/fake_server.py on w17/pixel), as the test server on :8797 runs it.
CYCLE_S = 21.0
LINES = (
    "My grandmother planted the orchard on the hill above the river.",
    "She kept bees between the old rows and sold the honey in town.",
    drive.LAST_LINE,
)
PERSON_LINE = "This is Odile Marchetti, she restores old orchards like that one."
ODILE = {"slug": "odile-marchetti", "name": "Odile Marchetti", "one_line": "Restores old orchards.",
         "openers": ["Which apple would you save?"], "photos": [{"src": "photos/odile.png"}],
         "links": [{"kind": "site", "url": "https://example.org/odile", "label": "example.org"}]}
REPLY = harness.reply("comment", "Ask what the bees pollinated.")
SAY = harness.reply("say", "Ask her which apple she would save first.")
FIXTURE = REPO / "ios" / "Probes" / "Fixtures" / "w16-schedule"
SCREENS = Path("~/swarm/familiar-device-sim").expanduser()


def png(size: int = 96, rgb: tuple[int, int, int] = (255, 106, 0)) -> bytes:
    """A plain square PNG: a synthetic photo."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def script(minutes: float = 20.0) -> list[dict]:
    lines = []
    for k in range(max(1, int(minutes * 60 / CYCLE_S))):
        base = k * CYCLE_S
        second = PERSON_LINE if k % 3 == 1 else LINES[1]
        lines += [(base + 0.5, base + 6.5, LINES[0]), (base + 7.0, base + 12.5, second),
                  (base + 13.0, base + 19.0, LINES[2])]
    return harness.turns(*lines)


def room(folder: Path) -> harness.Room:
    """The scripted room with the synthetic programme beside its people file."""
    people = [ODILE]
    if (FIXTURE / "people.json").exists():
        people += json.loads((FIXTURE / "people.json").read_text()).get("people", [])
    r = harness.Room(folder, stt=script(), replies={"what should I say": SAY, "": REPLY}, people=people,
                     photos={"photos/odile.png": png()},
                     env={"FAMILIAR_SCHEDULE_PHONE": "on", "FAMILIAR_SAY_CARDS": "on"})
    if (FIXTURE / "schedule.json").exists():
        (Path(r.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json").write_bytes(
            (FIXTURE / "schedule.json").read_bytes())
    return r


class ProbeRun(ios.IosRun):
    """IosRun with the probe's build in place of the repo's."""

    def __init__(self, server: str):
        super().__init__("device_sim.py", label="device")
        self.server = server

    def build(self) -> None:
        self.stage = "mirroring the probe"
        t = time.monotonic()
        app = drive.mirror(REPO, self.mirror, self.server)
        log = self.dir / "xcodegen.log"
        rc = self._run([ios.XCODEGEN, "generate", "--quiet"], cwd=app, log=log, timeout=120, what="`xcodegen generate`")
        if rc != 0:
            ios.fail(f"`xcodegen generate` exited {rc}: {log.read_text(errors='replace')[-600:]}")
        self.project = ios.project_file(app)
        self.times["xcodegen"] = time.monotonic() - t
        log = self.dir / "build.log"
        self.stage = "waiting for a build slot"
        with ios.build_slot(self.check) as (_, waited):
            if waited > 1:
                ios.say(f"got a build slot after {waited:.0f} s")
            self.stage = "building the probe for testing"
            t = time.monotonic()
            cmd = ["xcodebuild", "build-for-testing", "-project", str(self.project), "-scheme", ios.SCHEME,
                   "-configuration", "Debug", "-destination", f"id={self.sim.udid}",
                   "-derivedDataPath", str(self.dd), "-quiet",
                   "-skipPackagePluginValidation", "-skipMacroValidation", "COMPILER_INDEX_STORE_ENABLE=NO",
                   "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Manual", "DEVELOPMENT_TEAM=",
                   "PROVISIONING_PROFILE_SPECIFIER="]
            rc = self._run(cmd, cwd=app, log=log, timeout=ios.time_left(), what="build-for-testing")
            self.times["build"] = time.monotonic() - t
        if rc != 0:
            errors = [ln.strip() for ln in log.read_text(errors="replace").splitlines() if "error:" in ln]
            ios.fail(f"build-for-testing failed (exit {rc}): {' | '.join(errors[:4]) or 'see ' + str(log)}")
        for app in self.dd.glob("Build/Products/Debug-iphonesimulator/Familiar.app"):
            drive.no_standing(app)
        ios.say(f"probe mirrored and generated in {self.times['xcodegen']:.1f} s, built in {self.times['build']:.1f} s")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--only", default="schedule,sayaloud")
    p.add_argument("--stamp", default=dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    p.add_argument("--deadline", type=float, default=480.0, help="seconds for the build and every run together")
    args = p.parse_args()
    chosen = [k.strip() for k in args.only.split(",") if k.strip()]
    if unknown := [k for k in chosen if k not in drive.RUNS]:
        ios.fail(f"unknown runs {unknown}")
    ios.require_atlas("../ios/device/sim.py")
    ios.KEEP_SIMS = False                   # a fresh clone: a kept lane's reset knows only Familiar's bundle id
    ios._deadline_s = args.deadline         # several UI tests in one run, the build included
    os.environ["FAMILIAR_CALLER_KEY"] = os.environ.get("FAMILIAR_CALLER_KEY", "device") + "-probe"
    shots_dir = SCREENS / args.stamp
    shots_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="device-sim-") as tmp:
        r = room(Path(tmp) / "room")
        r.open()
        try:
            ios.say(f"room {r.ws} (synthetic; schedule {'on' if (FIXTURE / 'schedule.json').exists() else 'none'})")
            with ProbeRun(r.ws) as run:
                for key in chosen:
                    spec = drive.RUNS[key]
                    env = {"FAMILIAR_SERVER": r.ws, "FAMILIAR_INPUT_FILE": f"bundle:{drive.CLIP}",
                           "FAMILIAR_RESET": "1", "FAMILIAR_WORDS": "off", **spec.env}
                    taken: set[int] = set()

                    def during(ui: ios.UiTest, spec: drive.Run = spec, taken: set[int] = taken) -> None:
                        ending = False
                        while ui.running():
                            for i, (k, row) in enumerate(list(ui.checks)):
                                if i in taken:
                                    continue
                                taken.add(i)
                                ending = ending or k in ("end", "done")
                                want = spec.shots.get(k)
                                if not ending and (want is True or (callable(want) and want(row))):
                                    tag = row.get("when") or ""
                                    dest = shots_dir / f"{spec.key}-{len(taken):02d}-{k}{'-' + tag if tag else ''}.png"
                                    subprocess.run(["xcrun", "simctl", "io", run.sim.udid, "screenshot", str(dest)],
                                                   capture_output=True, timeout=30)
                            time.sleep(0.2)

                    t = time.monotonic()
                    ui = run.ui_test(spec.cls, spec.method, env, timeout=spec.timeout, during=during)
                    results[key] = {"run": key, "test": f"{spec.cls}/{spec.method}", "ok": ui.ok, "rc": ui.rc,
                                    "seconds": round(time.monotonic() - t, 1), "checks": ui.checks,
                                    "failures": ui.failures[:8],
                                    "screens": sorted(f.name for f in shots_dir.glob(f"{key}-*.png"))}
        finally:
            r.close()
    print(f"SCREENS {shots_dir}", flush=True)
    for res in results.values():
        print(f"  {res['run']:9} {res['test']:56} {'passed' if res['ok'] else 'FAILED':7} {res['seconds']:6.1f} s"
              + ("" if res["ok"] else f"  {' | '.join(res['failures'][:3])}"), flush=True)
    for s in drive.verdicts(results):
        if s["verdict"] != "not run":
            print(f"  {s['step']}. {s['name']:24} {s['verdict']:8} {s['evidence']}", flush=True)
    (shots_dir / "checks.json").write_text(json.dumps({k: v["checks"] for k, v in results.items()}, indent=1))
    return 0 if results and all(res["ok"] for res in results.values()) else 1


if __name__ == "__main__":
    threading.current_thread().name = "device-sim"
    sys.exit(main())
