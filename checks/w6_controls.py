"""W6 Controls: like, then why; and one key for the record (PROTOCOL.md w6, seat W6 Controls; Atin, Nov 30).

One personal talk session (server `--stt off --listener fake`; the app's input a generated tone). A viewer the check
opens says until the fake listener has made one card, waits for the UI test's tap on its `like`, then says until it has
made a second. On the first card (*(w13)* once it has been in view 1 s, past rule 8's guard) the UI test taps like,
waits for the second card, then taps excellent, like, dislike,
useful, looking after each; then it turns the record key off and on. *(w7)* Feedback is sent once, with its reason; a
side alone waits FAMILIAR_SEND_PAUSE (here SEND_PAUSE_S, longer than the run needs) before it goes. Then:

- a card with only a side chosen counts as unanswered: the second card arrived after the `like` tap and the first
  stayed the card in view (*(w13)* rule 7: `feed` reads its id, nothing in the feed moved, and `↑ 1 NEW`,
  `feed.latest` with value 1, counts the newcomer), and took its reason (exactly two cards were made);

- before any tap: like and dislike read `off` and no reason key is present (the reasons' row is a quiet line);
- after like: like `on`, dislike `off`, the five positive reasons present and `off`, no negative reason present,
  `feedback.<id>.state` `choosing`; after excellent: excellent `on` too and the state `sent`, "Sent: Like · Excellent";
  after like, dislike and useful: exactly as after excellent (locked);
- the server logged exactly one react on the card, excellent, `via` phone with a `ref`, within 2 s of its tap;
- nothing moved: the card's frame and both side keys' frames are the same after like as before it, and the same at
  every look from the second card's arrival on (an arrival may move the stack; a choice never does), and every reason
  key sits in the one row kept for the reasons (one top and height for all, below the side keys, inside the card);
- the record key: value `on`, label `Recording` on the record; after a tap `off`, `Paused`, with `record.state` `off`;
  after another `on`, `Recording`; its frame the same in all three; one `ai_out` and one `ai_in`, after their taps.

Run: `checks/on_atlas.sh w6_controls.py` or `uv run --frozen python checks/w6_controls.py` on Atlas.
Budget: about 60 s plus the build (cold on every on_atlas.sh run).
"""
import asyncio
import contextlib
import json
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, app_env, events, find_session, session_meta, ts, wait_session
from lib import Client, check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w6_controls.py"
LIKED = ("excellent", "right_time", "new_to_me", "right_level", "useful")
DISLIKED = ("not_great", "wrong_time", "too_basic", "too_technical", "miss")
LOOKS = ("none", "like", "arrived", "excellent", "like", "dislike", "useful")
SENT = "excellent"
SEND_PAUSE_S = 120.0            # the like alone must still be waiting when the second card arrives
REACT_S = 2.0
SLACK = 0.6                     # points: frames read from two snapshots may differ by rounding


def want_values(chosen: str | None) -> dict[str, str]:
    """What every feedback key reads once `chosen` is the last verdict that counts (None: nothing chosen)."""
    side = None if chosen is None else "like" if chosen in ("like", *LIKED) else "dislike"
    out = {"like": "on" if side == "like" else "off", "dislike": "on" if side == "dislike" else "off"}
    for reasons, mine in ((LIKED, "like"), (DISLIKED, "dislike")):
        for r in reasons:
            out[r] = "<none>" if side != mine else "on" if r == chosen else "off"
    return out


def same(a: list[float], b: list[float]) -> bool:
    return len(a) == len(b) == 4 and all(abs(x - y) <= SLACK for x, y in zip(a, b, strict=True))


def judge_feedback(ui, d: Path) -> list[str]:
    problems: list[str] = []
    card = ui.need("card", "the card")["id"]
    steps = ui.all("step")
    if [s["verdict"] for s in steps] != list(LOOKS):
        return [f"the UI test looked after {[s['verdict'] for s in steps]}; want {list(LOOKS)}"]
    arrived = ui.need("arrived", "the second card")
    cards = read_jsonl(d / "cards.jsonl")
    like_tap = ui.all("tap")[0]
    if not arrived.get("arrived") or len(cards) != 2:
        problems.append(f"the second card: seen {arrived.get('arrived')}, {len(cards)} cards made; want seen, 2 made")
    elif ts(cards[1]["emitted_at"]) < ts(like_tap["start"]):
        problems.append(f"the second card ({cards[1]['emitted_at']}) came before the like ({like_tap['start']})")
    if arrived.get("in_view") != card or arrived.get("latest") != "1":
        problems.append(f"when {arrived.get('second')} arrived, the card in view (`feed`) was "
                        f"{arrived.get('in_view')!r} and `feed.latest` read {arrived.get('latest')!r}; want the liked "
                        f"card {card} still in view and `↑ 1 NEW` (value 1): while a side waits for its reason on the "
                        "card in view nothing in the feed moves, and LATEST counts the newcomer (w13 rule 7)")
    chosen: str | None = None
    for s in steps:
        if s["verdict"] not in ("none", "arrived") and chosen != SENT:
            chosen = s["verdict"]                   # once sent, no tap changes anything
        line = {None: ("open", ""), SENT: ("sent", "Sent: Like · Excellent")}.get(chosen, ("choosing", None))
        if s.get("state") != line[0] or (line[1] is not None and s.get("line") != line[1]):
            problems.append(f"after {s['verdict']}, `feedback.<id>.state` read {s.get('state')!r}, "
                            f"{s.get('line')!r}; want {line}")
        want = want_values(chosen)
        got = {k: s["values"].get(k) for k in want}
        if got != want:
            diff = {k: (got[k], want[k]) for k in want if got[k] != want[k]}
            problems.append(f"after {s['verdict']} the keys read wrong (got, want): {diff}")
    first, after = steps[0]["frames"], steps[2]["frames"]
    for ref, name_ in ((first, "before any tap"), (after, "once the second card arrived")):
        if not ref.get("card") or not ref.get("like") or not ref.get("dislike"):
            problems.append(f"the look {name_} found no frame for the card or a side key: {ref}")
            return problems
    for s, ref, name_ in [(steps[1], first, "before any tap")] + [(s, after, "when the second card arrived")
                                                                    for s in steps[3:]]:
        for name in ("card", "like", "dislike"):
            if not same(s["frames"].get(name, []), ref[name]):
                problems.append(f"after {s['verdict']} the {name} frame was {s['frames'].get(name)}; {name_} "
                                f"{ref[name]} (a choice moves nothing)")
    rows = 0
    for s in steps:
        frames = s["frames"]
        row = {k: f for k, f in frames.items() if k in LIKED + DISLIKED}
        if not row:
            continue
        rows += 1
        top, height = next(iter(row.values()))[1], next(iter(row.values()))[3]
        sides_bottom = max(frames["like"][1] + frames["like"][3], frames["dislike"][1] + frames["dislike"][3])
        card_bottom = frames["card"][1] + frames["card"][3]
        if any(abs(f[1] - top) > SLACK or abs(f[3] - height) > SLACK for f in row.values()):
            problems.append(f"after {s['verdict']}, the reasons do not share one row: {row}")
        if top < sides_bottom - SLACK or top + height > card_bottom + SLACK:
            problems.append(f"after {s['verdict']}, the reasons' row (y {top}, height {height}) is not between the "
                            f"side keys (bottom {sides_bottom}) and the card's bottom ({card_bottom})")
    if rows < len(steps) - 1:
        problems.append(f"reason keys had frames at {rows} looks; want every look after the first")

    reacts = [e for e in events(d, "react") if e.get("target_id") == card]
    if [(e.get("verdict"), e.get("via")) for e in reacts] != [(SENT, "phone")] or not reacts[0].get("ref"):
        problems.append(f"the server's reacts on {card}: "
                        f"{[(e.get('verdict'), e.get('via'), e.get('ref')) for e in reacts]}; want one, {SENT} via "
                        "phone, with a ref")
    else:
        tap = next(t for t in ui.all("tap") if t["verdict"] == SENT)
        if not ts(tap["start"]) - 0.05 <= ts(reacts[0]["at"]) <= ts(tap["end"]) + REACT_S:
            problems.append(f"the {SENT} react was logged at {reacts[0]['at']}; its tap ran {tap['start']} to "
                            f"{tap['end']} (within {REACT_S:.0f} s)")
    return problems


def judge_record(ui, d: Path) -> list[str]:
    problems: list[str] = []
    looks = {r["when"]: r for r in ui.all("record")}
    want = {"on_before": ("on", "Recording", "on"), "off": ("off", "Paused", "off"),
            "on_after": ("on", "Recording", "on")}
    for when, (value, label, state) in want.items():
        r = looks.get(when)
        if r is None:
            problems.append(f"no look at the record key {when}")
            continue
        if (r["value"], r["label"], r["state"]) != (value, label, state):
            problems.append(f"the record key {when}: value {r['value']!r}, label {r['label']!r}, record.state "
                            f"{r['state']!r}; want {value!r}, {label!r}, {state!r}")
    frames = [looks[w]["frame"] for w in want if w in looks]
    if len(frames) == 3 and not (same(frames[0], frames[1]) and same(frames[0], frames[2])):
        problems.append(f"the record key's frame changed with its state: {frames}")
    outs, ins = events(d, "ai_out"), events(d, "ai_in")
    taps = ui.all("record_tap")
    if len(outs) != 1 or len(ins) != 1 or len(taps) != 2:
        problems.append(f"{len(outs)} ai_out and {len(ins)} ai_in events for {len(taps)} record taps; want one each")
    elif not ts(taps[0]["start"]) - 0.05 <= ts(outs[0]["at"]) <= ts(taps[0]["end"]) + 1.0 \
            or not ts(taps[1]["start"]) - 0.05 <= ts(ins[0]["at"]) <= ts(taps[1]["end"]) + 1.0:
        problems.append(f"ai_out at {outs[0]['at']} and ai_in at {ins[0]['at']}; taps at {taps[0]['start']} and "
                        f"{taps[1]['start']} (each within 1 s)")
    return problems


async def drive(ws_url: str, home: Path, alive: Callable[[], bool], liked: Callable[[], bool]) -> dict:
    """Joins the app's session as a viewer and says once a second until the fake listener has made one card; waits for
    the UI test's `like` tap; then says until it has made a second. Keeps watching until the UI test ends."""
    d = await asyncio.to_thread(wait_session, home, 150, alive)
    if d is None:
        return {"says": 0}
    sid = json.loads((d / "session.json").read_text())["session_id"]
    said = 0
    async with Client(ws_url) as c:
        await c.send(type="watch", session_id=sid)

        async def drain() -> None:
            while True:
                msg = await c.next(timeout=3600)
                if msg is None or msg.get("type") == "__closed__":
                    return

        async def say_until(cards: int) -> None:
            nonlocal said
            while alive() and len(read_jsonl(d / "cards.jsonl")) < cards and said < 3 * cards + 2:
                said += 1
                await c.send(type="say", text=f"w6 controls driver {said}")
                await asyncio.sleep(1.0)

        reader = asyncio.create_task(drain())
        try:
            await say_until(1)
            while alive() and not liked():
                await asyncio.sleep(0.2)
            await say_until(2)
            while alive():
                await asyncio.sleep(0.25)
        finally:
            reader.cancel()
            with contextlib.suppress(BaseException):
                await reader
    return {"says": said}


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w6-controls-clip.wav", 60)
        home = run.home("personal")
        env = check_env(home)
        drove: dict = {}
        with server(env, "--stt", "off", "--listener", "fake", "--host", "127.0.0.1") as srv:
            def during(ui) -> None:
                drove.update(asyncio.run(drive(srv["ws"], home, ui.running,
                                               lambda: any(k == "tap" for k, _ in ui.checks))))

            ui = run.ui_test("W6Controls", "testLikeThenWhyAndTheRecordKey",
                             app_env(srv["ws"], clip, FAMILIAR_MODE="talk", FAMILIAR_SEND_PAUSE=SEND_PAUSE_S),
                             timeout=150, during=during)
        if not ui.ok:
            fail(f"the session: {ui.why()}")
        d = find_session(home)
        if d is None:
            fail("the server holds no session")
        if session_meta(d).get("mode") != "talk":
            fail(f"the session's mode is {session_meta(d).get('mode')!r}; want talk")
        problems = judge_feedback(ui, d) + judge_record(ui, d)
        print(run.summary())
        if problems:
            fail(f"{len(problems)} problem(s): " + " | ".join(problems[:8])
                 + (f" | and {len(problems) - 8} more" if len(problems) > 8 else ""))
    passed("W6 controls: on one card like, then excellent, gave exactly one react, excellent via phone with a ref, and "
           "like, dislike, useful after it changed nothing (Sent: Like · Excellent); the liked card stayed above a "
           "card that arrived after the like and took its reason; the side showed only its reasons, the chosen ones "
           "latched; no choice moved the card or its keys; the record key read Recording, Paused, Recording in one "
           "frame, with one ai_out and one ai_in")


if __name__ == "__main__":
    main()
