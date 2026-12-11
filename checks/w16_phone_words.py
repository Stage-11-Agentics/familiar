"""W16 Phone Words: how old his words are when the listener decides on them, and when a card shows, while the audio
runs a minute behind the room: before (Atlas's lines alone) and after (the phone's own lines, `words`).

Replays a window of one of Atin's real sessions, on Atlas only (the session stays there): its transcript lines as
the scripted speech-to-text (`--stt script:`), each falling due once the stored audio reaches its end; the private
canon and people file; the deployed listener's model and effort. The phone's audio is sent in real time, `--lag`
seconds behind the room. After, the phone also sends each line as `words` `--finalize` seconds after its last word
(the recognizer's finalize; the phone's own text was never kept, so Atlas's text stands in for it). Silences are closed
to `--close` seconds, so the listener still hears its pauses.

For every request the listener makes, its age: from the last word of the newest line it had heard when it began
(the newest line sent as `words`, or whose audio had been sent) to its `done`; for a card, to the card. Whether a
request shows a card is the model's choice, so the check holds the median age of the decisions (`--within`). A request
that begins with no line newer than the last one's adds nothing (Atlas's lines decided again would show here).

What it does not measure: Whisper's own time on Atlas after the audio lands (here 0), so "before" is the least it
could be. Spends real money (about 6 requests a run): guarded by the checks' spend ledger. Never touches :8795.

Usage: checks/on_atlas.sh w16_phone_words.py --session <folder> [--first t1] [--last t33] [--lag 60]
       [--finalize 1.0] [--close 3.0] [--within 12] [--only before|after]
"""
import argparse
import asyncio
import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    RATE,
    Client,
    check_env,
    fail,
    on_atlas,
    passed,
    read_jsonl,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    temp_home,
)

# One of the operator's own sessions (not in the repository): pass its folder with --session.
SESSION = None
FRAME_S = 0.2
SETTLE_S = 15.0          # after the last line is in, how long a last request may take


def window(folder: Path, first: str, last: str, close: float) -> list[dict]:
    """The lines from `first` to `last`, re-timed from 0.5 s, silences closed to `close`."""
    rows = [r for r in read_jsonl(folder / "transcript.jsonl") if r.get("final", True)]
    ids = [r["id"] for r in rows]
    if first not in ids or last not in ids or ids.index(first) > ids.index(last):
        fail(f"no window {first}..{last} in {folder.name}")
    out: list[dict] = []
    prev_end = 0.0                                        # where the line before ended, in the session's audio
    for r in rows[ids.index(first): ids.index(last) + 1]:
        start, end = float(r["audio_start"]), float(r["audio_end"])
        at = 0.5 if not out else out[-1]["end"] + min(max(start - prev_end, 0.0), close)
        prev_end = end
        out.append({"id": r["id"], "start": round(at, 2), "end": round(at + end - start, 2), "text": r["text"]})
    return out


async def replay(url: str, lines: list[dict], lag: float, finalize: float, words: bool) -> list[dict]:
    """One session: audio in real time `lag` s behind the room, and (`words`) each line as the phone's own. Returns
    each request: its trigger, outcome, the newest line it had heard, and its age at `done` and at its card."""
    async with Client(url) as phone:
        reader = phone.follow()
        await phone.send(type="start", realm="personal", mode="casual", input="replay", sample_rate=RATE,
                         began_at=dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
                         accepts_end=True)
        await phone.wait("started", 30)
        await phone.wait("status", 30)
        t0 = time.time()
        total = lines[-1]["end"] + 1.0
        heard: list[float | None] = [None] * len(lines)   # when each line reached the server (wall)
        sent_audio, sent_words, frame = 0, 0, int(FRAME_S * RATE)
        deadline = t0 + total + lag + SETTLE_S            # all the audio in, after too (its lines are not decided)
        while time.time() < deadline:
            room = time.time() - t0                           # seconds of the room so far
            while words and sent_words < len(lines) and lines[sent_words]["end"] + finalize <= room:
                line = lines[sent_words]
                await phone.send(type="words", text=line["text"], audio_start=line["start"],
                                 audio_end=line["end"], ref=f"r{sent_words + 1}",
                                 said_at=dt.datetime.fromtimestamp(t0 + line["end"]).astimezone()
                                 .isoformat(timespec="milliseconds"))
                heard[sent_words] = time.time()
                sent_words += 1
            due = min(total, room - lag) * RATE               # the audio that has reached the server by now
            while sent_audio + frame <= due:
                await phone.audio(sent_audio, bytes(2 * frame))
                sent_audio += frame
                for i, line in enumerate(lines):
                    if heard[i] is None and line["end"] * RATE <= sent_audio and not words:
                        heard[i] = time.time()
            await asyncio.sleep(0.05)
        await phone.send(type="stop")
        await phone.wait("stopped", 60)
        reader.cancel()
        seen = list(zip(phone.at, phone.seen, strict=False))
        cards = {m.get("id"): at for at, m in seen if m.get("type") == "card"}
        begun = {m.get("id"): (at, m.get("trigger")) for at, m in seen
                 if m.get("type") == "listener" and m.get("state") == "thinking"}
        out = []
        for at, m in seen:
            if m.get("type") != "listener" or m.get("state") != "done" or m.get("id") not in begun:
                continue
            started, trigger = begun[m["id"]]
            newest = max((i for i, h in enumerate(heard) if h is not None and h <= started), default=None)
            word = None if newest is None else t0 + lines[newest]["end"]
            card_at = cards.get(m.get("card_id"))
            out.append({"trigger": trigger, "outcome": m.get("outcome"),
                        "newest": None if newest is None else lines[newest]["id"],
                        "age_s": None if word is None else round(at - word, 1),
                        "card_s": None if word is None or card_at is None else round(card_at - word, 1)})
        return out


def run(mode: str, lines: list[dict], args: argparse.Namespace) -> list[dict]:
    with temp_home("familiar-w16-words-") as home:
        script = home / "script.json"
        script.write_text(json.dumps({"turns": [{k: x[k] for k in ("start", "end", "text")} for x in lines]}))
        env = check_env(home, real_canon=True, extra={
            "FAMILIAR_PHONE_WORDS": "on" if mode == "after" else "off", "FAMILIAR_MODEL": "claude-haiku-5-5",
            "FAMILIAR_EFFORT": "medium", "FAMILIAR_ANSWER_BY": "compose",
            "FAMILIAR_EVENT": "the conference",
            "FAMILIAR_PEOPLE": str(Path("~/familiar-fixtures/people/people.json").expanduser())})
        with server(env, "--stt", f"script:{script}", "--listener", "live") as info:
            got = asyncio.run(replay(info["ws"], lines, args.lag, args.finalize, mode == "after"))
        for folder in session_dirs(home):
            print(f"  {mode} spend ${spend_record(f'w16_phone_words {mode}', folder):.4f}")
        return got


def summary(requests: list[dict]) -> tuple[float | None, list[float]]:
    """The median age of the decisions that had a new line, and the ages of the cards."""
    ages = [r["age_s"] for r in requests if r["age_s"] is not None and r["trigger"] in ("pause", "interval")]
    cards = [r["card_s"] for r in requests if r["card_s"] is not None]
    return (statistics.median(ages) if ages else None), cards


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--session", default=SESSION, required=SESSION is None, help="a session folder of your own")
    p.add_argument("--first", default="t1")
    p.add_argument("--last", default="t33")
    p.add_argument("--lag", type=float, default=60.0)
    p.add_argument("--finalize", type=float, default=1.0)
    p.add_argument("--close", type=float, default=3.0)
    p.add_argument("--within", type=float, default=12.0)
    p.add_argument("--only", choices=("before", "after"))
    args = p.parse_args()
    if not on_atlas():
        fail("run it on Atlas (checks/on_atlas.sh w16_phone_words.py): the session it replays lives there")
    spend_guard()
    lines = window(Path(args.session).expanduser(), args.first, args.last, args.close)
    print(f"window {args.first}..{args.last}: {len(lines)} lines, {lines[-1]['end']:.1f} s; audio {args.lag:.0f} s "
          f"behind; the phone's lines {args.finalize:.1f} s after each line's end")
    results: dict[str, tuple[float | None, list[float]]] = {}
    for mode in [args.only] if args.only else ["before", "after"]:
        requests = run(mode, lines, args)
        for r in requests:
            print(f"  {mode:6} {r['trigger']:8} through {r['newest']}: decided {r['age_s']} s after its last word, "
                  f"{r['outcome']}" + ("" if r["card_s"] is None else f", card at {r['card_s']} s"))
        results[mode] = summary(requests)
        median, cards = results[mode]
        print(f"{mode:6}  {len(requests)} requests; median decision {median} s after the words; cards at {cards} s")
    after = results.get("after")
    if after is not None and (after[0] is None or after[0] > args.within):
        fail(f"after: the median decision came {after[0]} s after the words, not within {args.within:.0f} s")
    passed("w16 phone words: " + "; ".join(f"{m} median decision {r[0]} s, cards {r[1]} s" for m, r in results.items()))


if __name__ == "__main__":
    main()
