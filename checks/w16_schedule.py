"""W16 Schedule: the agent knows the conference's programme, asked of the real models with the real schedule.

Thu Dec 3, 9:59 and 10:07 AM: Atin asked what to ask tomorrow's first speaker, and for one thing to remember from the
first round of talks; the agent answered "still unknown to me" and "Give me the schedule". The schedule was on the
server and no request carried it (PROTOCOL.md, "The programme").

Through `familiar serve --listener live` as the deploy runs it (the real canon, Haiku decides, the composer answers a
typed line), the people file and the schedule of `~/familiar-fixtures/people/`, the server's clock set to 10 AM on
the day before the conference opens, a WebSocket client as the phone. What is right is read from the programme
itself, so the check holds when the schedule changes:

(a) typed "Who is tomorrow's first speaker, and at what time?": the answer names that speaker and that time;
(b) typed "What's something I should ask the first speaker?" (his words that morning): an answer or a question, and
    never that the speaker or the schedule is unknown;
(c) typed "Say out loud: one thing to remember tomorrow from first round of speaker presentations" (his words): a
    line that names a speaker or a title of the day's first rounds, and never asks for the schedule;
(d) the cost: the prompt and the price of the first request (the programme written to the cache) and of a later one
    (read from it), beside the same question asked of a server with FAMILIAR_PROGRAMME off, whose answer is printed.

A few cents of model spend, recorded in the checks' ledger; refused at its cap.
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    FIXTURES,
    REPO,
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
)

sys.path.insert(0, str(REPO))
from familiar import people as fpeople  # noqa: E402
from familiar import programme as fp  # noqa: E402

RATE = 16000
FIRST = "Who is tomorrow's first speaker, and at what time?"
ASK = "What's something I should ask the first speaker?"
REMEMBER = "Say out loud: one thing to remember tomorrow from first round of speaker presentations"
UNKNOWN = ("unknown", "don't know", "do not know", "don't have", "do not have", "give me the schedule",
           "no schedule", "haven't been given", "not been given", "not sure who")
SMALL = {"the", "and", "for", "with", "from", "that", "this", "what", "your", "into", "about", "have", "will",
         "talk", "talks", "path", "how", "build", "known"}


def step(msg: str) -> None:
    print(f"  ok {msg}", flush=True)


async def start(c: Client) -> None:
    await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=RATE, mode="casual")
    await c.wait("started", 20)


async def ask(c: Client, text: str) -> tuple[str, str]:
    """Type `text`; what showed for it, as (kind, text): a card's, or `say` for a line offered to be said."""
    mark = len(c.seen)
    await c.send(type="say", text=text)
    thinking = await c.wait("listener", 30, mark, state="thinking", trigger="say")
    done = await c.wait("listener", 150, mark, state="done", id=thinking["id"])
    if done.get("card_id"):
        card = await c.wait("card", 10, mark, id=done["card_id"])
        return card["kind"], card["text"]
    if done.get("proposal_id"):
        return "say", (await c.wait("proposal", 10, mark, id=done["proposal_id"]))["text"]
    fail(f"typed {text!r}: nothing showed ({done.get('outcome')}, {done.get('reason')})")
    raise AssertionError


def says_unknown(text: str) -> str | None:
    low = text.lower().replace("’", "'")
    return next((u for u in UNKNOWN if u in low), None)


def session_rows(home: Path) -> tuple[Path, list[dict]]:
    session = session_dirs(home, "personal")[0]
    return session, read_jsonl(session / "requests.jsonl")


def prompt(row: dict) -> int:
    return sum(int(row.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def cost_line(rows: list[dict], trigger_index: int) -> str:
    """The calls of the `trigger_index`-th typed line: each model's prompt, how much of it was read from the cache,
    and its price."""
    ids = list(dict.fromkeys(r.get("listener_id") for r in rows if r.get("trigger") == "say"))
    mine = [r for r in rows if r.get("listener_id") == ids[trigger_index]]
    parts = [f"{r['step']} on {r['model']}: {prompt(r):,} prompt tokens "
             f"({int(r.get('cache_read_input_tokens') or 0):,} read from cache), ${float(r.get('usd') or 0):.4f}"
             for r in mine]
    return "; ".join(parts) + f"; in all ${sum(float(r.get('usd') or 0) for r in mine):.4f}"


def main() -> None:
    spend_guard()
    people = FIXTURES / "people" / "people.json"
    schedule = people.parent / "schedule.json"
    if not people.exists() or not schedule.exists():
        fail(f"the real people file and schedule are not here ({people.parent})")
    programme = fp.read(schedule, people)
    if not programme or programme.origin != "schedule":
        fail(f"the schedule could not be read: {programme.problems}")
    opening = programme.days[0]
    first = programme.first_speakers(opening)
    rounds = programme.rounds(opening)
    if not first or not rounds:
        fail(f"the first day ({opening}) has no named speaker or no round of talks")
    eve = dt.date.fromisoformat(opening) - dt.timedelta(days=1)
    clock = dt.datetime.combine(eve, dt.time(10, 0), fp.ZONE).isoformat()
    surname = fpeople.words(first[0].names[0])[-1]
    when = fp._clock(first[0].starts_at)[:-3]                 # `4:15`
    early = [s for r in rounds[:2] for s in r] + first       # what "the first round" may fairly mean
    keys = {w for s in early for w in fpeople.words(" ".join((*s.names, s.topic))) if len(w) > 3} - SMALL
    step(f"the programme: {len(programme.items)} sessions over {len(programme.days)} days, version "
         f"{programme.version}; the clock is {clock}; the block is {len(programme.text().split()):,} words")

    base = {"FAMILIAR_PEOPLE": str(people), "FAMILIAR_CLOCK": clock, "FAMILIAR_EVENT": "the conference",
            "FAMILIAR_MODEL": "claude-haiku-5-5", "FAMILIAR_EFFORT": "medium", "FAMILIAR_ANSWER_BY": "compose",
            "FAMILIAR_THRESHOLD": "off", "FAMILIAR_SCHEDULE_PHONE": "on"}
    spent = 0.0
    with temp_home("familiar-check-w16-") as home:
        env = check_env(home, real_canon=True, extra={**base, "FAMILIAR_PROGRAMME": "on"})
        try:
            with server(env, "--stt", "off", "--listener", "live") as srv:
                async def scenario() -> list[tuple[str, str]]:
                    async with Client(srv["ws"]) as c:
                        await start(c)
                        got = [await ask(c, FIRST), await ask(c, ASK), await ask(c, REMEMBER)]
                        await c.send(type="stop")
                        await c.wait("stopped", 60)
                        return got
                (k1, a1), (k2, a2), (k3, a3) = run(scenario())
            session, rows = session_rows(home)
        finally:
            if session_dirs(home, "personal"):
                spent += spend_record("w16_schedule", session_dirs(home, "personal")[0])
        print(f"  (a) {k1}: {a1}\n  (b) {k2}: {a2}\n  (c) {k3}: {a3}", flush=True)
        if surname not in fpeople.words(a1) or when not in a1:
            fail(f"(a) the answer does not name the first speaker ({surname!r}) and the time ({when}): {a1!r}")
        step(f"(a) tomorrow's first speaker is named with the time ({when})")
        if says_unknown(a2) or k2 not in ("answer", "question"):
            fail(f"(b) asked what to ask the first speaker, it said ({k2}): {a2!r}")
        step("(b) a question for the first speaker, not 'unknown'")
        named = sorted(keys & set(fpeople.words(a3)))
        if says_unknown(a3) or not named:
            fail(f"(c) asked for one thing to remember from the first round, it said ({k3}): {a3!r}; none of "
                 f"{sorted(keys)[:12]} in it")
        step(f"(c) one thing from the first rounds of talks (it names {', '.join(named[:4])})")
        with_first, with_later = cost_line(rows, 0), cost_line(rows, 1)

    with temp_home("familiar-check-w16-off-") as home:
        env = check_env(home, real_canon=True, extra={**base, "FAMILIAR_PROGRAMME": "off"})
        try:
            with server(env, "--stt", "off", "--listener", "live") as srv:
                async def before() -> tuple[str, str]:
                    async with Client(srv["ws"]) as c:
                        await start(c)
                        got = await ask(c, FIRST)
                        await c.send(type="stop")
                        await c.wait("stopped", 60)
                        return got
                kind, text = run(before())
            _, off_rows = session_rows(home)
        finally:
            if session_dirs(home, "personal"):
                spent += spend_record("w16_schedule", session_dirs(home, "personal")[0])
        without = cost_line(off_rows, 0)
    print(f"  (d) without the programme, the same first question was answered ({kind}): {text}\n"
          f"      a first request without it: {without}\n"
          f"      a first request with it:    {with_first}\n"
          f"      a later request with it:    {with_later}", flush=True)
    print(json.dumps({"w16_cost": {"without_first": without, "with_first": with_first, "with_later": with_later}}))
    passed(f"W16 Schedule: the real models, given the real programme, name tomorrow's first speaker and time, offer "
           f"a question for them and one thing from the first rounds of talks (${spent:.4f} spent)")


if __name__ == "__main__":
    main()
