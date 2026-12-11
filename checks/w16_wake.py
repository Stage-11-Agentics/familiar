"""W16 Wake Words: how long from his words' transcript line to the first card, before and after (Atin, Thu Dec 3,
10:00 AM, after "Hey Grigorovich, what's something I should ask the first speaker?" took what he called "a super long
time").

A real session's lines (read on Atlas from its folder, never copied anywhere: `--session`), the minute before his
question and the question itself (`--ask`, words of that line), are replayed by `familiar serve --stt script:` with
the deploy's models (Haiku 5.5 deciding at medium, Opus 5.5 composing), the real canons, the people file and the
programme, and the session's own clock (FAMILIAR_CLOCK), twice:

(a) before: FAMILIAR_WAKE=off, as main was: the line goes to the room's listener, which asks at its pause;
(b) after: wake words on: the line is a direct question, asked at once; the quick card (Haiku, low effort) shows
    first and the writer's (Opus) takes its place (`replaces`). It passes when a card comes, every card of the ask
    after the first carries `replaces`, and the quick card is within QUICK_MAX_S of the line.

Prints, for each run, the seconds from the line's `emitted_at` to the first card, and to the writer's card; the spend
goes to the checks' ledger. Audio is sent faster than real time; the times are the server's own, from its files.
"""
import argparse
import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    FIXTURES,
    RATE,
    Client,
    check_env,
    fail,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    temp_home,
    tone_pcm,
)

WINDOW_S = 60.0          # seconds of the room before his question that are replayed
QUICK_MAX_S = 5.0        # the quick card within this many seconds of the transcript line (the brief's target)
WAIT_S = 45.0            # how long a run waits for the cards
ANSWER_KINDS = ("comment", "question", "fact", "answer")


def ref_from(session: Path, ask: str) -> tuple[dict, str, float]:
    """The replayed turns (the window before the line that holds `ask`, and that line, from 0), the line, and when
    its audio ends."""
    rows = [r for r in read_jsonl(session / "transcript.jsonl") if r.get("final", True) and r.get("text")]
    at = next((i for i, r in enumerate(rows) if ask.lower() in str(r["text"]).lower()), None)
    if at is None:
        fail(f"no line of the session holds {ask!r}")
    zero = max(0.0, float(rows[at]["audio_end"]) - WINDOW_S)
    turns = [{"start": round(float(r["audio_start"]) - zero, 2), "end": round(float(r["audio_end"]) - zero, 2),
              "text": r["text"]} for r in rows[:at + 1] if float(r["audio_start"]) >= zero]
    return {"turns": turns}, rows[at]["text"], turns[-1]["end"]


def clock_of(session: Path) -> str:
    """The session's own start, as FAMILIAR_CLOCK: today and tomorrow as they were."""
    meta = json.loads((session / "session.json").read_text())
    return str(meta.get("started_at") or meta.get("began_at"))


def when(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts)


async def replay(ws: str, seconds: float, done: str) -> None:
    """The session, its audio as fast as the server takes it, until a card that ends the ask (`done`: `first`, any
    answer; `replaced`, one that `replaces` another) or WAIT_S. The client is followed (one long receive: lib's
    rule)."""
    async with Client(ws) as c:
        reader = c.follow()
        try:
            await c.send(type="start", realm="personal", agent="gregorovich", mode="casual", input="check",
                         sample_rate=RATE)
            await c.wait("started", 30)
            pcm, step = tone_pcm(seconds + 1.0), RATE // 2
            total = len(pcm) // 2
            for k in range(0, total, step):
                await c.audio(k, pcm[2 * k:2 * min(total, k + step)])
            await c.wait("ack", 30, samples=total)
            deadline = time.monotonic() + WAIT_S
            while time.monotonic() < deadline and not any(
                    m.get("type") == "card" and m.get("kind") in ANSWER_KINDS
                    and (done == "first" or m.get("replaces")) for m in c.seen):
                await asyncio.sleep(0.2)
            await asyncio.sleep(3.0)                  # anything that follows it
            await c.send(type="stop")
            await c.wait("stopped", 90)
        finally:
            reader.cancel()


def measure(label: str, session: Path, ask: str, wake: str) -> dict:
    ref, line, seconds = ref_from(session, ask)
    with temp_home(f"familiar-check-w16-{label}-") as home:
        (home / "ref.json").write_text(json.dumps(ref))
        people = FIXTURES / "people" / "people.json"
        env = check_env(home, real_canon=True, extra={
            "FAMILIAR_CANON_PHOSPHOR": str(FIXTURES / "canon" / "phosphor.md"),
            "FAMILIAR_PEOPLE": str(people), "FAMILIAR_SCHEDULE": str(people.parent / "schedule.json"),
            "FAMILIAR_EVENT": "the conference", "FAMILIAR_CLOCK": clock_of(session),
            "FAMILIAR_MODEL": "claude-haiku-5-5", "FAMILIAR_EFFORT": "medium", "FAMILIAR_ANSWER_BY": "compose",
            "FAMILIAR_THRESHOLD": "off", "FAMILIAR_TALK_EVERY": "off", "FAMILIAR_AFTERGLOW": "off",
            "FAMILIAR_WAKE": wake, "FAMILIAR_PROGRAMME": "on"})   # the programme in requests, as the deploy runs
        with server(env, "--stt", f"script:{home / 'ref.json'}", "--listener", "live") as srv:
            run(replay(srv["ws"], seconds, "first" if wake == "off" else "replaced"))
        folder = session_dirs(home, "personal")[0]
        said = next(r for r in read_jsonl(folder / "transcript.jsonl") if r["text"] == line)
        cards = [c for c in read_jsonl(folder / "cards.jsonl")
                 if c.get("kind") in ANSWER_KINDS and when(c["emitted_at"]) >= when(said["emitted_at"])]
        rows = read_jsonl(folder / "requests.jsonl")
        usd = spend_record(f"w16_wake_{label}", folder)
    t0 = when(said["emitted_at"])
    out = {"label": label, "line": line[:60], "usd": round(usd, 4),
           "cards": [{"s": round((when(c["emitted_at"]) - t0).total_seconds(), 2), "kind": c["kind"],
                      "replaces": c.get("replaces"), "agent": c.get("agent"), "text": c["text"]} for c in cards],
           "calls": [{"trigger": r["trigger"], "step": r.get("step"), "model": r["model"],
                      "at_s": round((when(r["at"]) - when(said["emitted_at"])).total_seconds(), 2),
                      "latency_s": r.get("latency_s")} for r in rows]}
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--session", required=True, help="a real session's folder (on Atlas)")
    p.add_argument("--ask", default="first speaker", help="words of the line that asks")
    p.add_argument("--only", choices=("before", "after"), help="one run")
    args = p.parse_args()
    session = Path(args.session).expanduser()
    spend_guard()
    runs = {}
    for label, wake in (("before", "off"), ("after", "on")):
        if args.only in (None, label):
            runs[label] = measure(label, session, args.ask, wake)
    after = runs.get("after")
    if after is not None:
        cards = after["cards"]
        if not cards:
            fail("(b) no card answered the direct question")
        if cards[0]["s"] > QUICK_MAX_S:
            fail(f"(b) the first card came {cards[0]['s']} s after the line, past {QUICK_MAX_S} s")
        if any(c["replaces"] is None for c in cards[1:]):
            fail(f"(b) two cards for one ask: {[(c['kind'], c['replaces']) for c in cards]}")
        if any(c["agent"] != "gregorovich" for c in cards):
            fail(f"(b) not in GregorOvich's voice: {[c['agent'] for c in cards]}")
    before = runs.get("before", {}).get("cards") or [{"s": None}]
    passed(f"w16 wake: first card {before[0]['s']} s after the line before, "
           f"{after['cards'][0]['s'] if after else None} s after"
           + (f", the writer's {after['cards'][-1]['s']} s" if after and len(after["cards"]) > 1 else ""))


if __name__ == "__main__":
    main()
