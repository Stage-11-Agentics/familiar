"""(d3) Card Depth's simulator recording: the real app, built for a simulator on Atlas, against a scripted room of
this run's own, filmed while Maestro flings its feed. Made-up words, people and audio only.

Run from any checkout: `checks/on_atlas.sh ../ios/depth/record.py [--cards N]` (a phone lane, like every phone check).
On Atlas:

- The room: a WebSocket on 127.0.0.1 that starts the app's session, acks nothing, and once the listening page has
  been on screen a few seconds sends N cards (400 by default) shaped like a full day (made-up text of a day's lengths,
  every fortieth a person).
- The voice: the Mac's `say`, made-up sentences with pauses, as the app's input file, so the session has a room to
  hear and the listening page shows its input live.
- The simulator: a clone of checks/ios.py's template in one of its simulator slots, deleted at the end; the app built
  unsigned in one of its build slots, Debug, not still (no FAMILIAR_STILL).
- The take: the listening page with its rings, the cards arriving, a slow drag, flings down and up, a card opened and
  closed, the feed pulled back to the listening page. The film is kept in ~/swarm/familiar-device-sim/d3-depth-<stamp>/
  (`FILM <path>` is printed for the caller to copy back).
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "checks")]
from aiohttp import WSMsgType, web  # noqa: E402

from ios import build_slot, clone_template, ensure_template, simulator_slot, start_clock  # noqa: E402

BUNDLE = "com.gregorovich.familiar"
XCODEGEN = shutil.which("xcodegen") or "/opt/homebrew/bin/xcodegen"
MAESTRO = str(Path.home() / ".maestro" / "bin" / "maestro")
KEEP = Path.home() / "swarm" / "familiar-device-sim"
LENGTHS = [212, 69, 293, 144, 363, 180, 548, 230, 120, 310, 95, 260, 400, 175, 205, 330]
KINDS = ["comment", "question", "comment", "fact", "notice", "comment", "remember", "question"]
WORDS = ("the tide tables were wrong all summer and nobody checked them against the gauge until the August survey "
         "found the drift in the sensor which the board had replaced twice already while the harbour kept printing "
         "the old numbers for the boats that came in late each evening ")
VOICE = ("The tide tables were wrong all summer. [[slnc 900]] Nobody checked them against the gauge. [[slnc 2200]] "
         "The survey in August found the drift, [[slnc 400]] and the board replaced the sensor twice. [[slnc 1800]] "
         "Late boats kept reading the old numbers. [[slnc 2600]] So who reads the tables before they print? "
         "[[slnc 1500]]") * 6
FLOW = """appId: com.gregorovich.familiar
---
- swipe:
    start: 50%, 78%
    end: 50%, 40%
    duration: 1600
- waitForAnimationToEnd:
    timeout: 1500
- swipe:
    start: 50%, 86%
    end: 50%, 18%
    duration: 180
- swipe:
    start: 50%, 86%
    end: 50%, 18%
    duration: 180
- swipe:
    start: 50%, 86%
    end: 50%, 18%
    duration: 180
- waitForAnimationToEnd:
    timeout: 2500
- swipe:
    start: 50%, 22%
    end: 50%, 86%
    duration: 180
- swipe:
    start: 50%, 22%
    end: 50%, 86%
    duration: 180
- waitForAnimationToEnd:
    timeout: 2500
- tapOn:
    point: 50%, 30%
- waitForAnimationToEnd:
    timeout: 2000
- tapOn:
    id: full.close
- waitForAnimationToEnd:
    timeout: 2000
"""
FLOW_HOME = """appId: com.gregorovich.familiar
---
- swipe:
    start: 50%, 25%
    end: 50%, 88%
    duration: 150
- swipe:
    start: 50%, 25%
    end: 50%, 88%
    duration: 150
- swipe:
    start: 50%, 25%
    end: 50%, 88%
    duration: 150
- swipe:
    start: 50%, 25%
    end: 50%, 88%
    duration: 150
"""


def say(msg: str) -> None:
    print(msg, flush=True)


def simctl(*args: str, timeout: float = 120, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=timeout, check=check)


def stamp() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def card(n: int) -> dict:
    msg = {"type": "card", "id": f"d{n}", "emitted_at": stamp()}
    if n % 40 == 0:
        msg.update(kind="person", text=f"Person {n}", heard="introduced",
                   person={"slug": f"p{n}", "name": f"Wren Ito {n}",
                           "one_line": "Keeps the harbour's tide gauge and writes the board's notes on sea level."})
        return msg
    length = LENGTHS[n % len(LENGTHS)]
    text = f"Card {n}: "
    while len(text) < length:
        text += WORDS
    msg.update(kind=KINDS[n % len(KINDS)], text=text[:length].strip().capitalize())
    return msg


class Room:
    """The scripted room: starts the session, then sends `cards` cards `wait` seconds after the session started."""

    def __init__(self, cards: int, wait: float):
        self.cards, self.wait = cards, wait
        self.port = 0
        self.sent = 0
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.thread.start()
        time.sleep(0.5)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        app = web.Application()
        app.router.add_get("/ws", self._ws)
        runner = web.AppRunner(app)
        self.loop.run_until_complete(runner.setup())
        self.loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", self.port).start())
        self.loop.run_forever()

    async def _ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=0)
        await ws.prepare(request)
        started = False
        async for msg in ws:
            if msg.type == WSMsgType.BINARY and len(msg.data) >= 8:
                # Audio: its first sample (8 bytes, big-endian), then PCM s16le. Acked whole, so nothing is behind.
                sample = int.from_bytes(msg.data[:8], "big") + (len(msg.data) - 8) // 2
                await ws.send_str(json.dumps({"type": "ack", "samples": sample}))
                continue
            if msg.type != WSMsgType.TEXT or started:
                continue
            hello = json.loads(msg.data)
            if hello.get("type") not in ("start", "resume"):
                continue
            started = True
            await ws.send_str(json.dumps({"type": "started", "session_id": "d3-depth", "next_sample": 0}))
            await ws.send_str(json.dumps({"type": "status", "ai_out": False, "mode": "casual"}))
            say(f"room: session started ({hello.get('type')})")
            asyncio.ensure_future(self._cards(ws))
        return ws

    async def _cards(self, ws: web.WebSocketResponse) -> None:
        await asyncio.sleep(self.wait)
        for n in range(1, self.cards + 1):
            await ws.send_str(json.dumps(card(n)))
            self.sent = n
            await asyncio.sleep(0.004)
        say(f"room: {self.sent} cards sent")


def voice(folder: Path) -> Path:
    aiff, wav = folder / "voice.aiff", folder / "voice.wav"
    subprocess.run(["say", "-o", str(aiff), VOICE], check=True, timeout=120)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", str(aiff), str(wav)], check=True, timeout=60)
    return wav


def build(udid: str, work: Path) -> Path:
    src = work / "src"
    shutil.copytree(REPO / "ios", src / "ios", ignore=shutil.ignore_patterns("*.xcodeproj", "build", ".probes*"))
    shutil.copytree(REPO / "checks" / "ios", src / "checks" / "ios")
    app = src / "ios"
    subprocess.run([XCODEGEN, "generate", "--quiet"], cwd=app, check=True, timeout=120)
    dd = work / "dd.noindex"
    with build_slot("ios/depth/record.py"):
        t = time.monotonic()
        out = subprocess.run(["xcodebuild", "build", "-project", str(app / "Familiar.xcodeproj"), "-scheme", "Familiar",
                              "-destination", f"id={udid}", "-derivedDataPath", str(dd), "-quiet",
                              "COMPILER_INDEX_STORE_ENABLE=NO", "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Manual",
                              "DEVELOPMENT_TEAM="], capture_output=True, text=True, timeout=900)
        if out.returncode != 0:
            say(out.stdout[-3000:] + out.stderr[-3000:])
            raise SystemExit("FAIL: the app did not build")
        say(f"built in {time.monotonic() - t:.0f} s")
    return dd / "Build" / "Products" / "Debug-iphonesimulator" / "Familiar.app"


def maestro(udid: str, flow: str, folder: Path, name: str) -> None:
    path = folder / f"{name}.yaml"
    path.write_text(flow)
    # Maestro runs on Java: Atlas's is Homebrew's openjdk@17, which is not on a check's PATH.
    java = Path("/opt/homebrew/opt/openjdk@17")
    env = {**os.environ, "MAESTRO_CLI_NO_ANALYTICS": "1", "MAESTRO_CLI_ANALYSIS_NOTIFICATION_DISABLED": "true"}
    if (java / "bin" / "java").exists():
        env.update(JAVA_HOME=str(java), PATH=f"{java / 'bin'}:{env.get('PATH', '')}")
    # Bounded and never fatal: the film keeps what came before (Maestro's iOS driver hung past 600 s on Dec 6).
    try:
        out = subprocess.run([MAESTRO, "--device", udid, "test", str(path)], capture_output=True, text=True,
                             timeout=150, env=env)
    except subprocess.TimeoutExpired:
        say(f"maestro {name}: gave up after 150 s; the film has no {name}")
        return
    say(f"maestro {name}: exit {out.returncode}")
    if out.returncode != 0:
        say(out.stdout[-1500:] + out.stderr[-1500:])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cards", type=int, default=400)
    args = parser.parse_args()
    run = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    keep = KEEP / f"d3-depth-{run}"
    keep.mkdir(parents=True, exist_ok=True)
    work = Path.cwd() / ".depth-record.noindex"
    work.mkdir(exist_ok=True)
    udid = ""
    recorder: subprocess.Popen | None = None
    with simulator_slot("ios/depth/record.py"):
        template = ensure_template()
        start_clock()
        try:
            udid, _ = clone_template(template, f"familiar-probe-depth-{os.getpid()}-{int(time.time())}", timeout=60)
            simctl("boot", udid)
            app = build(udid, work)
            simctl("bootstatus", udid, "-b", timeout=300)
            simctl("install", udid, str(app), timeout=300)
            wav = voice(work)
            room = Room(args.cards, wait=9.0)
            room.start()
            film = keep / "depth.mov"
            recorder = subprocess.Popen(["xcrun", "simctl", "io", udid, "recordVideo", "--codec=h264", "--force",
                                         str(film)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(2)
            env = {"SIMCTL_CHILD_FAMILIAR_SERVER": f"ws://127.0.0.1:{room.port}/ws",
                   "SIMCTL_CHILD_FAMILIAR_AUTOSTART": "1", "SIMCTL_CHILD_FAMILIAR_RESET": "1",
                   "SIMCTL_CHILD_FAMILIAR_INPUT_FILE": str(wav), "SIMCTL_CHILD_FAMILIAR_SPEECH": "silent",
                   "SIMCTL_CHILD_FAMILIAR_WORDS": "off", "SIMCTL_CHILD_FAMILIAR_BADGE": "off",
                   "SIMCTL_CHILD_FAMILIAR_NOTIFY": "off"}
            launched = subprocess.run(["xcrun", "simctl", "launch", "--terminate-running-process", udid, BUNDLE],
                                      capture_output=True, text=True, timeout=60, env={**os.environ, **env})
            say(f"launched: {launched.stdout.strip()} {launched.stderr.strip()[-300:]}")
            # The listening page with its rings, then the cards arriving.
            deadline = time.monotonic() + 60
            while room.sent < args.cards and time.monotonic() < deadline:
                time.sleep(0.5)
            time.sleep(4)
            maestro(udid, FLOW, work, "fling")
            maestro(udid, FLOW_HOME, work, "home")
            time.sleep(6)   # the listening page again, its rings with the voice
        finally:
            if recorder is not None:
                recorder.send_signal(signal.SIGINT)
                try:
                    recorder.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    recorder.kill()
            if udid:
                simctl("shutdown", udid, timeout=60, check=False)
                simctl("delete", udid, timeout=60, check=False)
    film = keep / "depth.mov"
    if film.exists() and film.stat().st_size > 0:
        say(f"FILM {film}")
        say("PASS: recorded")
    else:
        raise SystemExit("FAIL: no film")


if __name__ == "__main__":
    main()
