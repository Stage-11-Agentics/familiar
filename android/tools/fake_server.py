"""A stand-in Familiar server for the Android client: the real `familiar serve` from this repo, with the e2e harness's
fake model (every request answered with one comment card) and scripted speech, so the phone sees transcript lines,
a person card and comment cards without a model, a key or the live server. Synthetic words and people only.

Run from the repo root (on Atlas, never on Hyperion):

    uv run --frozen python android/tools/fake_server.py                      # 127.0.0.1, a free port, no TLS
    uv run --frozen python android/tools/fake_server.py --port 8797 \
        --host "$(/Applications/Tailscale.app/Contents/MacOS/Tailscale ip -4 | head -n 1)" \
        --tls-cert ~/familiar-fixtures/tls/atlas.example.ts.net.crt \
        --tls-key ~/familiar-fixtures/tls/atlas.example.ts.net.key --name atlas.example.ts.net

It prints one JSON line (`url`, `ws`, `pid`, `folder`) once ready, writes it to `--ready-file` when given, and serves
until SIGTERM or SIGINT; then it stops the server and removes its folder.
"""
from __future__ import annotations

import argparse
import json
import shutil
import signal
import struct
import sys
import tempfile
import threading
import zlib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "e2e"))
import harness  # noqa: E402  (e2e/harness.py: the real server and the fake model)

CYCLE_S = 21.0   # one round of the script: 17.5 s of speech, then a pause the listener takes (15 s of speech + 1.5 s)
LINES = (
    "My grandmother planted the orchard on the hill above the river.",
    "She kept bees between the old rows and sold the honey in town.",
    "Every autumn the whole street came to press cider in her barn.",
)
PERSON_LINE = "This is Odile Marchetti, she restores old orchards like that one."
# (w15) A speaker's request for no AIs, for `--no-ais-every`: a server with W15 Rules raises `no_ais_ask` on it.
NO_AIS_LINE = "Before we begin, a reminder: no AIs in this session, please."
PEOPLE = [{"slug": "odile-marchetti", "name": "Odile Marchetti", "one_line": "Restores old orchards.",
           "openers": ["Which apple would you save?"], "photos": [{"src": "photos/odile.png"}],
           "links": [{"kind": "site", "url": "https://example.org/odile", "label": "example.org"}]}]
REPLY = harness.reply("comment", "Ask what the bees pollinated.")
SAY = harness.reply("say", "Ask her which apple she would save first.")   # a typed "what should I say"
# A typed "what should I say at length": a line long enough to open the Schedule and STOP it while it is said (29
# words: the server takes at most 30).
LONG = harness.reply("say", "Ask her which apple she would save first, then which one her grandmother would have "
                     "saved, and whether the bees between the old rows ever told the two apart.")


def png(size: int = 96, rgb: tuple[int, int, int] = (255, 106, 0)) -> bytes:
    """A plain square PNG: a synthetic photo."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


SPEAKERS = [{"slug": "ines-okafor", "name": "Ines Okafor", "one_line": "Runs [Tide Lab](https://example.org/tide).",
             "links": [{"kind": "profile", "url": "https://example.org/ines", "label": "Profile"}]},
            {"slug": "bram-solheim", "name": "Bram Solheim", "one_line": "Studies estuaries."},
            {"slug": "osric-adeyemi", "name": "Osric Adeyemi", "one_line": "Builds paper batteries."}]


def schedule(now: datetime) -> dict:
    """*(w17)* A synthetic programme of three days from today on the conference's clock (Pacific), so the Schedule shows
    EARLIER, NOW, NEXT and LATER at any hour: today a session on each of two stages every hour from three hours ago to
    six hours ahead, then two quieter days. Synthetic people and titles only."""
    zone = ZoneInfo("America/Los_Angeles")
    here = now.astimezone(zone).replace(minute=0, second=0, microsecond=0)
    rows: list[dict] = []
    titles = ("Tidal Clocks", "Paper Batteries", "Orchards and Bees", "Shared Memory", "Listening to Rivers",
              "Salt Marsh Maps", "Seed Libraries", "Night Sky Survey", "Open Workshop")
    people = [s["slug"] for s in SPEAKERS] + ["odile-marchetti"]

    def add(start: datetime, minutes: int, stage: str, title: str, slugs: list[str], kind: str = "talk",
            printed: list[str] | None = None, numbered: bool = True) -> None:
        end = start + timedelta(minutes=minutes)
        rows.append({"date": start.date().isoformat(), "start": start.strftime("%H:%M"),
                     "end": end.strftime("%H:%M"), "kind": kind, "title": title, "stage": stage, "tags": [],
                     "slugs": slugs, "people": printed or [], "hosts": [],
                     "url": f"https://example.org/schedule/{900 + len(rows)}"})
        if numbered:
            rows[-1]["id"] = 900 + len(rows) - 1

    for k, hour in enumerate(range(-3, 7)):
        start = here + timedelta(hours=hour)
        if start.date() != here.date():
            continue
        add(start, 45, "Stage 1", titles[k % len(titles)], [people[k % len(people)]])
        add(start + timedelta(minutes=15), 30, "Stage 2", f"{titles[(k + 4) % len(titles)]} Panel",
            [people[(k + 1) % len(people)], people[(k + 2) % len(people)]], printed=["Rowan Ilves", "Tamsin Okoro"])
    for day in (1, 2):
        morning = (here + timedelta(days=day)).replace(hour=9)
        add(morning, 60, "Main hall", "Arrival and badges", [], kind="checkin")
        keynote = people[day].replace("-", " ").title()          # the title only its speaker's name, as most are
        add(morning.replace(hour=10), 60, "Stage 1", keynote, [people[day]], kind="keynote")
        add(morning.replace(hour=11, minute=30), 60, "Stage 1, Stage 2 and Stage 3", "Lunch", [], kind="meal")
    # Two held slots with no number at one time on one stage: the server gives both the id `<date>T14:00/Stage 2`.
    for _ in range(2):
        add((here + timedelta(days=2)).replace(hour=14), 30, "Stage 2", "To be announced", [], numbered=False)
    return {"crawled": here.strftime("%Y-%m-%d %H:%M %Z"), "sessions": rows}


def script(minutes: float, no_ais_every: int = 0) -> list[dict]:
    """The lines the room 'hears', on session time: the three lines each round, the person named every third round,
    and (w15) with `no_ais_every` N above 0, a speaker's request for no AIs as the last line of every Nth round."""
    lines = []
    for k in range(max(1, int(minutes * 60 / CYCLE_S))):
        base = k * CYCLE_S
        second = PERSON_LINE if k % 3 == 1 else LINES[1]
        third = NO_AIS_LINE if no_ais_every > 0 and k % no_ais_every == no_ais_every - 1 else LINES[2]
        lines += [(base + 0.5, base + 6.5, LINES[0]), (base + 7.0, base + 12.5, second),
                  (base + 13.0, base + 19.0, third)]
    return harness.turns(*lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=0, help="0 binds a free port")
    p.add_argument("--tls-cert", type=Path)
    p.add_argument("--tls-key", type=Path)
    p.add_argument("--name", help="the host name the ready line gives (the TLS certificate's name)")
    p.add_argument("--minutes", type=float, default=120.0, help="how long the scripted speech lasts per session")
    p.add_argument("--ready-file", type=Path)
    p.add_argument("--schedule", action="store_true",
                   help="(w17) serve GET /schedule: a synthetic programme of three days from today")
    p.add_argument("--no-ais-every", type=int, default=0, metavar="N",
                   help="(w15) a speaker asks for no AIs in every Nth round of the script (21 s each); 0, never")
    args = p.parse_args()
    if bool(args.tls_cert) != bool(args.tls_key):
        p.error("--tls-cert and --tls-key go together")

    folder = Path(tempfile.mkdtemp(prefix="familiar-fake-"))
    env = {"FAMILIAR_TAILNET_HOST": args.name} if args.name else {}
    if args.schedule:
        env["FAMILIAR_SCHEDULE_PHONE"] = "on"
    room = harness.Room(folder / "room", stt=script(args.minutes, args.no_ais_every),
                        replies={"what should I say at length": LONG, "what should I say": SAY, "": REPLY},
                        people=PEOPLE + (SPEAKERS if args.schedule else []), photos={"photos/odile.png": png()},
                        env=env)
    if args.schedule:   # beside the people file, where the server looks for it
        (Path(room.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json").write_text(
            json.dumps(schedule(datetime.now().astimezone())))
    room.args += ["--host", args.host, "--port", str(args.port)]   # after the harness's `--port 0`: these win
    if args.tls_cert:
        room.args += ["--tls-cert", str(args.tls_cert.expanduser()), "--tls-key", str(args.tls_key.expanduser())]

    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    try:
        room.open()
        ready = {"url": room.url, "ws": room.ws, "pid": room.proc.pid if room.proc else None, "folder": str(folder)}
        line = json.dumps(ready)
        if args.ready_file:
            tmp = Path(str(args.ready_file) + ".tmp")
            tmp.write_text(line)
            tmp.replace(args.ready_file)
        print(line, flush=True)
        while not stop.wait(1.0):
            if room.proc is not None and room.proc.poll() is not None:
                print(f"server exited {room.proc.returncode}; log: {folder / 'room' / 'serve.log'}", file=sys.stderr)
                return 1
        return 0
    finally:
        room.close()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
