"""W16 Words Tap: a tap on what it hears opens the Transcript in the Menu's sheet, and closing it puts him back on the
live screen as he left it (Atin, Thu Dec 3, 10:09 AM, a feedback item from his 0.8 session: "Tap the words at the top
that are appearing to have it slide down and show me a transcript"; W12 Settings, "The words open the Transcript").

One personal session in talk mode on `serve --stt script:<ref> --listener fake`: the script makes a line every 1.5 s,
so the band always has words and the Transcript grows while it is open; a viewer says until the fake listener has made
CARDS comment cards. The UI test (`checks/ios/W16WordsTap.swift`) moves the feed back to an earlier card by hand, then:

1. The words' touch (`hearing.open`, label `Transcript`) is the band at its full width, at least 44 pt tall; its top
   16 pt take nothing (a tap there opens nothing).
2. A tap in the middle of the words, near the touch's top left and near its foot right, and a double tap, each bring
   down the Transcript (`transcript.view`) with `✕ CLOSE` (`drawer.close`) and no `← MENU`, its lines, the label
   `TRANSCRIPT · N`, and nothing of the live screen under it touchable; the recording stays on.
3. `✕ CLOSE`, and a drag up on the sheet's bar, each close it: the same card in view at the same place, and the words'
   touch, the menu key, the recording key, CHAT and the feed where they were (no layout jump); still recording.
4. The list holds back: dragged toward earlier lines, a line in view stays where it is while two more arrive; flicked
   back to its end, the newest line is in view after the next one arrives, with 12 pt of room under it. At the end, a
   finger resting on it (drifting 30 pt up) for 2.5 s while a line arrives does not stop it following, from the
   words and from the Menu's row (the Merge Captain's review, Dec 3).
5. Off the record the same tap brings the same sheet with PAUSED at its right; closed, still off the record and the
   feed where it was.
6. From the Menu's Transcript row the sheet keeps `← MENU` and has no `✕ CLOSE`, as built.

Run: `checks/on_atlas.sh w16_words_tap.py [--shots DIR]` (`--shots`: pictures of the simulator's screen at four
moments, written to DIR on Atlas: the live screen, the Transcript open, the same off the record, the live screen after
close). Budget: about 120 s of UI test plus the build.
"""
import argparse
import asyncio
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, app_env, drive_says, quiet_simctl
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w16_words_tap.py"
CARDS = 3
LINES = 16          # transcript lines before the list is held back (more than a sheet's height)
EVERY = 1.5         # seconds between the script's lines
CLIP_S = 240
SAY_EVERY = 0.25
SLACK = 1.0         # points
ROOM = 12.0         # points under the Transcript's newest line at its end (W12 Settings, Dec 3)
TEXT = ("Line {n} of the tide talk: the tables were wrong all summer, so the harbour master printed new ones for the "
        "whole coast.")
TURNS = [(1.0 + EVERY * i, 2.2 + EVERY * i, TEXT.format(n=i + 1)) for i in range(int((CLIP_S - 20) / EVERY))]
SHEETS = ["open", "open_top", "open_foot", "double"]
CLOSED = ["closed", "flicked", "closed_foot", "closed_double"]
STEADY = ["open", "menu_key", "toggle_frame", "chat", "stage"]


def app_log(run: IosRun) -> list[str]:
    """The app's lines about the words' tap, the sheet and the Transcript's list (`familiar:feed`)."""
    cp = quiet_simctl("spawn", run.sim.udid, "log", "show", "--last", "15m", "--style", "compact", "--info",
                      "--predicate", 'subsystem == "com.gregorovich.familiar" AND category == "feed"', timeout=60)
    keep = ("words tapped", "menu sheet", "transcript")
    lines = [ln.split("familiar:feed] ")[-1] for ln in (cp.stdout if cp else "").splitlines()
             if "familiar:feed" in ln and any(k in ln for k in keep)]
    (run.dir / "feed.log").write_text("\n".join(lines) + "\n")
    return lines


def comments(d: Path) -> int:
    return sum(1 for c in read_jsonl(d / "cards.jsonl") if c.get("kind") == "comment")


def same(a: list, b: list) -> bool:
    return len(a) == len(b) == 4 and all(abs(x - y) <= SLACK for x, y in zip(a, b, strict=True))


def judge(ui) -> list[str]:
    p: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            p.append(what)

    rows = {k: v for k, v in ui.checks}
    missing = [k for k in ["before", "deaf", *SHEETS, *CLOSED, "held", "follows", "paused_live", "paused_open",
                           "paused_closed", "menu_transcript", "end"] if k not in rows]
    if missing:
        return [f"the UI test never reported {', '.join(missing)}"]
    before = rows["before"]
    want(before["count"] >= CARDS and before["index"] >= 1,
         f"the feed was not moved back to an earlier card first: {before['feed']!r}, index {before['index']} of "
         f"{before['count']}")
    want(before["toggle"] == "on", f"not recording before the first tap: {before['toggle']!r}")
    touch, screen = before["open"], before["screen"]
    want(len(touch) == 4 and touch[3] >= 44 and abs(touch[2] - screen[0]) <= SLACK,
         f"the words' touch is not the band's full width and at least 44 pt tall: {touch} on a screen {screen}")
    want(before["open_label"] == "Transcript", f"the words' touch reads {before['open_label']!r}, not 'Transcript'")
    deaf = rows["deaf"]
    want(not deaf["sheet"] and deaf["toggle"] == "on",
         f"a tap in the band's top 16 pt did something: sheet {deaf['sheet']}, recording {deaf['toggle']!r}")
    for name in SHEETS:
        s = rows[name]
        want(s["shown"], f"{name}: the tap on the words brought no Transcript")
        if not s["shown"]:
            continue
        want(len(s["close"]) == 4 and not s["back"],
             f"{name}: the sheet's left key is not ✕ CLOSE (close {s['close']}, ← MENU {s['back']})")
        want(s["title"].upper().startswith("TRANSCRIPT"), f"{name}: the sheet's label reads {s['title']!r}")
        want(s["lines"] >= 1, f"{name}: the Transcript showed no line")
        want(s["toggle"] == "on", f"{name}: the tap changed the recording ({s['toggle']!r})")
        want(not s["touchable"], f"{name}: the live screen is still touchable under the sheet: {s['touchable']}")
    want(rows["flick"]["closed"], "a drag up on the sheet's bar did not close it")
    for name in CLOSED:
        c = rows[name]
        tag = f"after {name}"
        want(not c["sheet"], f"{tag}: the Transcript is still open")
        want(c["feed"] == before["feed"], f"{tag}: the feed is on {c['feed']!r}, not {before['feed']!r}")
        want(same(c["card"], before["card"]), f"{tag}: the card in view moved from {before['card']} to {c['card']}")
        moved = [k for k in STEADY if not same(c[k], before[k])]
        want(not moved, f"{tag}: the live screen moved: " + ", ".join(f"{k} {before[k]} to {c[k]}" for k in moved))
        want(c["toggle"] == "on", f"{tag}: the recording is {c['toggle']!r}")
    held = rows["held"]
    want(held["arrived"] and held["watched"] and abs(held["y_after"] - held["y_before"]) <= SLACK,
         f"held back, the list moved: {held['watched'][:40]!r} from {held['y_before']:.0f} to {held['y_after']:.0f} "
         f"while lines went from {held['before']} to {held['after']}")
    follows = rows["follows"]
    last = follows["last"]
    want(follows["arrived"] and len(last) == 2 and follows["top"] <= last[0]
         and last[1] <= follows["bottom"] - ROOM + SLACK,
         f"back at its end the list did not follow the newest line with {ROOM:.0f} pt under it: {last} in "
         f"{follows['top']:.0f} to {follows['bottom']:.0f} (a line arrived: {follows['arrived']})")
    for name in ("still_words", "still_menu"):
        st = rows.get(name)
        if st is None:
            p.append(f"the UI test never reported {name}")
            continue
        fits = [len(r) == 2 and st["top"] <= r[0] and r[1] <= st["bottom"] - ROOM + SLACK for r in (st["released"],
                                                                                                    st["next"])]
        want(st["under"] > st["before"] and st["next_arrived"] and all(fits),
             f"{name}: a finger resting at the end ({st['before']} lines, {st['under']} at its lift) stopped the "
             f"list following: the newest line at {st['released']} after the lift and {st['next']} after the next "
             f"(want inside {st['top']:.0f} to {st['bottom'] - ROOM:.0f})")
    paused_live, paused_open, paused_closed = rows["paused_live"], rows["paused_open"], rows["paused_closed"]
    want(paused_live["toggle"] == "off", f"the record key did not go off the record: {paused_live['toggle']!r}")
    want(paused_open["shown"] and paused_open["toggle"] == "off" and paused_open["kind"].upper() == "PAUSED"
         and not paused_open["back"],
         f"off the record the tap brought {'a' if paused_open['shown'] else 'no'} sheet, recording "
         f"{paused_open['toggle']!r}, label {paused_open['kind']!r} (want PAUSED)")
    want(paused_closed["toggle"] == "off" and paused_closed["feed"] == before["feed"]
         and same(paused_closed["card"], paused_live["card"]),
         f"off the record, closed: recording {paused_closed['toggle']!r}, feed {paused_closed['feed']!r}, card "
         f"{paused_live['card']} to {paused_closed['card']}")
    menu = rows["menu_transcript"]
    want(menu["shown"] and menu["back"] and not menu["close"],
         f"from the Menu's row the Transcript lost ← MENU: shown {menu['shown']}, ← MENU {menu['back']}, "
         f"✕ CLOSE {menu['close']}")
    want(rows["end"]["toggle"] == "on", f"at the end the recording is {rows['end']['toggle']!r}")
    return p


def take_shots(run: IosRun, ui, folder: Path) -> None:
    """A picture of the simulator's screen for each `shot` the UI test reports, while it holds still."""
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    while ui.running():
        shots = [row for k, row in list(ui.checks) if k == "shot"]
        for row in shots[done:]:
            quiet_simctl("io", run.sim.udid, "screenshot", str(folder / f"w16-{row['name']}.png"), timeout=10)
            done += 1
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="write pictures of the simulator's screen here")
    args = parser.parse_args()
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w16-words-clip.wav", CLIP_S)
        ref = run.dir / "w16-words-ref.json"
        ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
        home = run.home("personal")
        with server(check_env(home), "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv:
            def during(ui) -> None:
                def viewer() -> None:
                    asyncio.run(drive_says(srv["ws"], home, every=SAY_EVERY, enough=lambda d: comments(d) >= CARDS,
                                           max_says=CARDS * 3 + 6, alive=ui.running, text="w16 words driver"))

                t = threading.Thread(target=viewer, daemon=True)
                t.start()
                try:
                    if args.shots:
                        take_shots(run, ui, args.shots.expanduser())
                    else:
                        while ui.running():
                            time.sleep(0.2)
                finally:
                    t.join(10)

            ui = run.ui_test("W16WordsTap", "testTheWordsOpenTheTranscript",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk", CHECK_CARDS=str(CARDS),
                                     CHECK_LINES=str(LINES), CHECK_SHOT_PAUSE="1.5" if args.shots else "0"),
                             timeout=300, during=during)
        log = app_log(run)
        print("app log:\n  " + "\n  ".join(log[-40:]))
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        problems = judge(ui)
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed(f"W16 words tap: a tap on the words (the band's full width, {LINES} lines on) brought down the Transcript "
           f"with ✕ CLOSE in the middle, near its top, near its foot and as a double tap, never in the band's top "
           f"16 pt; the recording never changed; ✕ CLOSE and a drag up on the bar each put the same card back in the "
           f"same place with nothing on the live screen moved; held back the list stayed while lines arrived and at "
           f"its end it followed; off the record the same, with PAUSED; from the Menu's row it keeps ← MENU")


if __name__ == "__main__":
    main()
