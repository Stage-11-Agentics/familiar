"""W13 Scroll: the vertical feed of Familiar 0.8 moved by hand on a simulator, with a long feed (Atin, Dec 3, 8:3x AM,
on 0.8: "if I hit scroll down or scroll up, there's some kind of odd behavior. If I scroll, for example, way down, the
cards should ... have some physicality, they should be on the page and they should bounce").

One personal session in talk mode on `serve --stt script:<ref> --listener fake`; a viewer says every SAY_EVERY s until
the fake listener has made CARDS comment cards (one on every third `say`). The UI test (`checks/ios/W13Scroll.swift`)
reports each move by hand (`move`) and the feed at rest after it (`rest`). The app's feed log (`familiar:feed`) gives
each move's travel at every change of the scroll's phase: its offset from the start, the furthest its content allows
(`end`), and the least and most it reached since the last rest. The verdict (rule 2 of W12 Settings' "The feed": it
rests only with a card's top 8 pt under the stage's top, or on the listening page):

1. Every rest is a place to rest: the card in view has its top 8 pt under the stage's top, or the listening page is in
   view at offset 0.
2. Flicks toward the oldest card reach it, and it rests on the page like any other card; the feed ends there (its
   rest is the furthest offset), so it never rests on an empty page past the day's first card.
3. A flick that runs into either end goes past it and comes back (a bounce), and a slow pull past either end gives way
   less than the finger moves and springs back to the same rest.
4. A slow drag moves the feed with the finger (within the touch's slop), and a long flick passes several cards.
5. No move by hand let go while the feed still moved (at MOMENTUM or more, as the feed log has it at the release)
   comes to rest behind where the finger let go, against the way it was moving. Let go still, it rests at the nearer
   place, as any paged scroll does.

Run: `checks/on_atlas.sh w13_scroll.py [--out DIR]` (`--out`: a video of the run, a picture during each held pull and
the feed log, written to DIR on Atlas). Budget: about 110 s of UI test plus the build.
"""
import argparse
import asyncio
import datetime as dt
import json
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, app_env, drive_says, quiet_simctl
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w13_scroll.py"
CARDS = 12
SAY_EVERY = 0.25
GAP = 8.0          # a resting card's top under the stage's top
SLACK = 1.5        # points, for a place at rest
SLOP = 16.0        # points a drag loses before the scroll takes it (the touch's slop and the first move)
GIVE = 0.75        # the most of a pull past an end the feed may follow
MOVES = 19         # the moves the UI test makes
MOMENTUM = 0.1     # the scroll view's velocity at a release still moving (it gives points a millisecond)
TURNS = [(1.0, 3.0, "Welcome back to the tide session.")]
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) .*phase (\S+) to (\S+), by hand \S+, at \S+; at (-?\d+) of "
                  r"(-?\d+), reached (-?\d+)\.\.\.(-?\d+)(?:, moving (-?[\d.]+))?")


def comments(d: Path) -> int:
    return sum(1 for c in read_jsonl(d / "cards.jsonl") if c.get("kind") == "comment")


def feed_log(run: IosRun) -> list[str]:
    cp = quiet_simctl("spawn", run.sim.udid, "log", "show", "--last", "15m", "--style", "compact", "--info",
                      "--predicate", 'subsystem == "com.gregorovich.familiar" AND category == "feed"', timeout=60)
    lines = [ln for ln in (cp.stdout if cp else "").splitlines() if "familiar:feed" in ln]
    (run.dir / "feed.log").write_text("\n".join(lines) + "\n")
    return lines


def phases(lines: list[str]) -> list[dict]:
    """Each change of the scroll's phase: when (unix time), from and to, and its travel (offset, end, low, high)."""
    out = []
    for ln in lines:
        m = LINE.match(ln)
        if m:
            at = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f").timestamp()
            out.append({"at": at, "old": m.group(2), "new": m.group(3), "offset": int(m.group(4)),
                        "end": int(m.group(5)), "low": int(m.group(6)), "high": int(m.group(7)),
                        "moving": float(m.group(8)) if m.group(8) else None})
    return out


def ts(iso: str) -> float:
    return dt.datetime.fromisoformat(iso).timestamp()


def judge(ui, lines: list[str]) -> list[str]:
    p: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            p.append(what)

    steps = phases(lines)
    rests = {r["name"]: r for r in ui.all("rest")}
    moves = ui.all("move")
    if len(moves) < MOVES or not steps:
        return [f"the UI test reported {len(moves)} moves and the feed log {len(steps)} phases"]
    start = rests.get("start") or {}
    want(start.get("index") == 0, f"the feed did not start on the newest card: {start}")
    before = 0
    for m in moves:
        name, dy = m["name"], float(m["dy"])
        r = rests.get(name)
        if r is None:
            p.append(f"{name}: no rest reported")
            continue
        window = [s for s in steps if ts(m["at"]) - 0.05 <= s["at"] <= ts(r["at"])]
        idle = [s for s in window if s["new"] == "idle"]
        let_go = next((s for s in window if s["old"] == "interacting"), None)
        if not idle or let_go is None:
            p.append(f"{name}: the feed log has no release and rest for it ({len(window)} phases)")
            continue
        end = idle[-1]["end"]
        at, low, high, released = idle[-1]["offset"], idle[-1]["low"], idle[-1]["high"], let_go["offset"]
        tag = f"{name} ({before} to {at} of {end}, reached {low}...{high}, let go at {released})"
        # 1. A place to rest.
        if r["feed"] == "listening":
            want(abs(at) <= SLACK, f"{tag}: the listening page is in view {at} pt from the start")
        else:
            top, card = r["stage"][1] + GAP, r["card"]
            empty = len(card) == 4 and card[1] + card[3] < r["stage"][1] + 40
            want(len(card) == 4 and abs(card[1] - top) <= SLACK,
                 f"{tag}: card {r['feed']} rested with its top at {card[1] if card else -1:.0f}, not {top:.0f} (8 pt "
                 f"under the stage's top){': the stage was an empty page' if empty else ''}")
        oldest = r["count"] > 0 and r["index"] == r["count"] - 1
        # 2. The day's first card ends the feed.
        if oldest:
            want(abs(at - end) <= 1, f"{tag}: on the day's first card the feed could still go {end - at} pt further")
        # 3. Bounces at the ends.
        if name.startswith("flick_old") and oldest:
            want(high > end + 1, f"{tag}: a flick into the oldest end stopped dead; it never ran past the end")
        if name.startswith("flick_new") and r["feed"] == "listening":
            # the feed log rounds to whole points: -1 is a bounce of at least half a point (Merge, Dec 3)
            want(low <= -1, f"{tag}: a flick into the newest end stopped dead at the listening page; it never ran "
                           f"past the start")
        if name == "pull_old":
            want(oldest and end < high < before + GIVE * abs(dy) and abs(at - before) <= 1,
                 f"{tag}: a pull of {abs(dy):.0f} pt past the oldest end did not give way less than the finger and "
                 f"spring back")
        if name == "pull_new":
            want(-GIVE * abs(dy) < low < -1 and abs(at) <= 1,
                 f"{tag}: a pull of {abs(dy):.0f} pt past the start did not give way less than the finger and "
                 f"spring back")
        # 4. With the finger (inside the feed: past an end a drag is a pull, which gives way less), and on with a long
        # flick.
        inside = 0 <= released <= end
        if name.startswith("step_") and inside:
            moved = abs(released - before)
            want(abs(dy) - SLOP <= moved <= abs(dy) + 2, f"{tag}: a slow drag of {abs(dy):.0f} pt moved it {moved} pt")
        if name == "flick_old_0":
            want(r["index"] >= 3, f"{tag}: a long flick from the newest card passed {r['index']} cards")
        # 5. Never back against the move while it still moves (let go past an end, it comes back: 3).
        speed = let_go["moving"]
        if name.startswith(("step_", "medium_")) and inside and (speed is None or abs(speed) >= MOMENTUM):
            onward = at >= released - 1 if dy < 0 else at <= released + 1
            want(onward, f"{tag}: let go moving {'on' if dy < 0 else 'back'}, it came to rest behind where it was "
                         f"let go")
        before = at
    return p


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, help="write a video, pictures and the feed log here")
    args = parser.parse_args()
    out = args.out.expanduser() if args.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w13-scroll-clip.wav", 240)
        ref = run.dir / "w13-scroll-ref.json"
        ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
        home = run.home("personal")
        with server(check_env(home), "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv:
            def during(ui) -> None:
                def viewer() -> None:
                    asyncio.run(drive_says(srv["ws"], home, every=SAY_EVERY, enough=lambda d: comments(d) >= CARDS,
                                           max_says=CARDS * 3 + 6, alive=ui.running, text="w13 scroll driver"))

                t = threading.Thread(target=viewer, daemon=True)
                t.start()
                video = None
                done = 0
                try:
                    while ui.running():
                        seen = [(k, row) for k, row in list(ui.checks) if k in ("move", "cards_ready")]
                        for k, row in seen[done:]:
                            done += 1
                            if out and k == "cards_ready" and video is None:
                                video = subprocess.Popen(["xcrun", "simctl", "io", run.sim.udid, "recordVideo",
                                                          "--codec=h264", "--force", str(out / "w13-scroll.mp4")],
                                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            elif out and k == "move" and row.get("hold"):
                                time.sleep(1.6)
                                quiet_simctl("io", run.sim.udid, "screenshot", str(out / f"w13-{row['name']}.png"),
                                             timeout=10)
                        time.sleep(0.05)
                finally:
                    if video is not None:
                        video.send_signal(signal.SIGINT)
                        try:
                            video.wait(15)
                        except subprocess.TimeoutExpired:
                            video.kill()
                    t.join(10)

            ui = run.ui_test("W13Scroll", "testTheFeedMovesLikeAPage",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk", CHECK_CARDS=str(CARDS)), timeout=240,
                             during=during)
        lines = feed_log(run)
        if out:
            (out / "feed.log").write_text("\n".join(lines) + "\n")
            (out / "ui.json").write_text(json.dumps(ui.checks, indent=1))
        if not ui.ok:
            print("\n".join(lines[-60:]))
            fail(f"the session: {ui.why()}")
        problems = judge(ui, lines)
        print(run.summary())
        if problems:
            print("\n".join(ln.split("familiar:feed] ")[-1] for ln in lines[-90:]))
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"W13 scroll: {CARDS} cards; every move by hand came to rest with a card's top 8 pt under the stage's "
           f"top or on the listening page; flicks reached the day's first card, which ends the feed at its rest; "
           f"flicks into either end ran past it and came back, and pulls past either end gave way less than the "
           f"finger and sprang back; slow drags moved with the finger and no move came to rest behind where it was "
           f"let go")


if __name__ == "__main__":
    main()
