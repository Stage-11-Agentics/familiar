"""W12 Help: an "app question" is answered about Familiar from its help text, and a "feedback item" is logged for
the Captain (Atin, Wed Dec 2, 9:54 PM, in a session on his phone: "How can I log feedback items? App question." met
with silence).

Through `familiar serve --listener live` with the deploy's settings (FAMILIAR_ANSWER_BY compose, the composer Opus),
pointed at a local recording Messages endpoint (no network, no model, no spend), `--stt script:` for what is said, and
a WebSocket client as the phone:

(a) his exact line, spoken: the app question in it is answered with a `help` card, by a request of its own (trigger
    and step `help`) to the composer's model, with the canon as its system prompt and the help text in its turn; and
    "Oh, that's a feedback item." in it is logged, with the words before it, and confirmed with a `feedback` card;
(b) "App question." said alone takes the next line said as its question;
(c) a typed app question is answered; its `say` event says `to` `app`;
(d) a question the help does not cover (the model says NOTHING) gets a notice that says so;
(e) a spoken feedback item and a typed one (`feedback:`) are logged and confirmed;
(f) said by chance in the room ("the killer app question", "every feedback item"), nothing fires, and that line
    reaches the room's listener, which never sees any of his words to the app;
(g) `familiar feedback` lists the items, newest first, with the lines before them; serve.log holds none of his
    words or the answers;
(h) "Okay, mark that. Ask her about the vagus paper." keeps the moment: a `mark` card ("Marked <time>: Ask her ..."),
    no model request, a marks.jsonl row with the 90 s before it, and `familiar marks` lists it with the line just after;
(i) a line said, then "That's a feedback item." on the next line: the item is that line, and no room request after
    the claim carries it (here none comes between: too little speech since the last for a pause).
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    Client,
    Recorder,
    check_env,
    fail,
    familiar,
    passed,
    read_jsonl,
    run,
    server,
    session_dirs,
    temp_home,
    tone_pcm,
)

REPO = Path(__file__).resolve().parent.parent
HIS_LINE = ("Testing one, two, three, four. Oh, that's a feedback item. How can I log feedback items? App question. "
            "How can I log feedback items?")
ROOM = "The killer app question is who pays for it, and we read every feedback item our users sent in, all of them."
TURNS = [
    (0.0, 8.0, HIS_LINE),                                                         # (a)
    (10.0, 11.5, "App question."),                                                # (b)
    (12.0, 14.0, "How do I make it stop listening?"),
    (16.0, 23.0, "Feedback item. The countdown said ended for a talk that has not started."),   # (e)
    (25.0, 45.0, ROOM),                                                           # (f)
    (47.0, 50.0, "Okay, mark that. Ask her about the vagus paper."),             # (h)
    (51.0, 55.0, "And the second brain line was hers."),
    (90.0, 95.0, "The photo on the second slide never loads at all."),             # (i)
    (96.0, 97.5, "That's a feedback item."),
]
ANSWERS = {
    "How can I log feedback items?": 'Say "feedback item" with what you noticed; it is logged for the Captain.',
    "How do I make it stop listening?": "Tap RECORDING at the bottom left; it reads PAUSED and nothing is heard.",
    "what does the little clock mean?": "It is how long has been recorded today, across every session.",
}
REPLIES = {k: json.dumps({"kind": "answer", "text": v}) for k, v in ANSWERS.items()}
FRAME = "[familiar: an app question]"


def help_requests(rec: Recorder) -> list[dict]:
    return [r for r in rec.requests if FRAME in json.dumps(r["messages"][-1], ensure_ascii=False)]


async def stream_to(c: Client, sent: int, seconds: float) -> int:
    """Send tone audio up to `seconds` of session audio; returns the samples sent."""
    pcm, step = tone_pcm(seconds), 8000
    for i in range(sent, len(pcm) // 2, step):
        await c.audio(i, pcm[2 * i: 2 * min(len(pcm) // 2, i + step)])
    return len(pcm) // 2


async def help_card(c: Client, mark: int, what: str) -> tuple[dict, dict]:
    """The `help` request begun since `mark`: its `thinking`, `done` and card."""
    thinking = await c.wait("listener", 15, since=mark, state="thinking", trigger="help")
    done = await c.wait("listener", 30, since=mark, state="done", id=thinking["id"])
    if done["outcome"] != "card":
        fail(f"{what}: the app question's request ended {done}")
    card = await c.wait("card", 2, since=mark, id=done["card_id"])
    if card["kind"] != "help":
        fail(f"{what}: its card is {card}; want a `help` card")
    return done, card


async def scenario(ws: str, rec: Recorder) -> dict:
    out: dict = {}
    async with Client(ws) as c:
        c.follow()
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)

        mark = len(c.seen)                                                    # (a)
        sent = await stream_to(c, 0, 9.0)
        await c.wait("transcript", 15, since=mark, text=HIS_LINE)
        noted = await c.wait("card", 10, since=mark, kind="feedback")
        if noted["text"] != "Noted for the Captain: Testing one, two, three, four.":
            fail(f"(a) the feedback card reads {noted['text']!r}")
        done, card = await help_card(c, mark, "(a) his line")
        if card["text"] != ANSWERS["How can I log feedback items?"] or [x["model"] for x in done["calls"]] != [
                "claude-opus-5-5"]:
            fail(f"(a) answer {card['text']!r} from {done['calls']}; want the composer's answer in one call")
        out["a"] = done

        mark = len(c.seen)                                                    # (b)
        sent = await stream_to(c, sent, 15.0)
        _, card = await help_card(c, mark, "(b) app question said alone, then the question")
        if card["text"] != ANSWERS["How do I make it stop listening?"]:
            fail(f"(b) answer {card['text']!r}")

        mark = len(c.seen)                                                    # (c)
        await c.send(type="say", text="App question: what does the little clock mean?")
        _, card = await help_card(c, mark, "(c) a typed app question")
        say = await c.wait("event", 2, since=mark, kind="say")
        if card["text"] != ANSWERS["what does the little clock mean?"] or say.get("to") != "app":
            fail(f"(c) answer {card['text']!r}, say event {say}")

        mark = len(c.seen)                                                    # (d)
        await c.send(type="say", text="app question can it read my email")
        thinking = await c.wait("listener", 15, since=mark, state="thinking", trigger="help")
        done = await c.wait("listener", 30, since=mark, state="done", id=thinking["id"])
        notice = await c.wait("card", 2, since=mark, kind="notice")
        want = ('No answer to app question "can it read my email": the help does not cover it. Say "feedback item" '
                'with it to ask the Captain.')
        if notice["text"] != want or (done["outcome"], done["reason"], done["card_id"]) != ("pass", "nothing",
                                                                                         notice["id"]):
            fail(f"(d) notice {notice['text']!r}, done {done}")

        mark = len(c.seen)                                                    # (e)
        sent = await stream_to(c, sent, 24.0)
        spoken = await c.wait("card", 15, since=mark, kind="feedback")
        if spoken["text"] != "Noted for the Captain: The countdown said ended for a talk that has not started.":
            fail(f"(e) the spoken item's card reads {spoken['text']!r}")
        mark = len(c.seen)
        await c.send(type="say", text="feedback: the stripes when paused are great")
        typed = await c.wait("card", 10, since=mark, kind="feedback")
        if typed["text"] != "Noted for the Captain: the stripes when paused are great":
            fail(f"(e) the typed item's card reads {typed['text']!r}")

        mark, asked = len(c.seen), len(rec.requests)                         # (f)
        sent = await stream_to(c, sent, 46.0)
        await c.wait("transcript", 15, since=mark, text=ROOM)
        room = await c.wait("listener", 20, since=mark, state="done")         # the room's own pause request
        await asyncio.sleep(1.0)
        fired = [m for m in c.seen[mark:] if m.get("type") == "card" or (m.get("type") == "listener"
                                                                           and m.get("trigger") == "help")]
        if fired or room.get("outcome") != "pass":
            fail(f"(f) said by chance, something fired: {fired}, room request {room}")
        newer = [r for r in rec.requests[asked:] if r.get("model") == "claude-check-recorder"]
        if not any(ROOM in json.dumps(r["messages"], ensure_ascii=False) for r in newer):
            fail("(f) the room's line never reached the room's listener")

        mark = len(c.seen)                                                    # (h)
        sent = await stream_to(c, sent, 57.0)
        card = await c.wait("card", 15, since=mark, kind="mark")
        if not (card["text"].startswith("Marked ") and card["text"].endswith("M: Ask her about the vagus paper.")):
            fail(f"(h) the mark card reads {card['text']!r}")
        await c.wait("transcript", 15, since=mark, text="And the second brain line was hers.")

        mark = len(c.seen)                                                    # (i)
        sent = await stream_to(c, sent, 99.0)
        card = await c.wait("card", 15, since=mark, kind="feedback")
        if card["text"] != "Noted for the Captain: The photo on the second slide never loads at all.":
            fail(f"(i) the item's card reads {card['text']!r}")
        await asyncio.sleep(3.0)                                              # a room request it could have reached
        await c.send(type="stop")
        await c.wait("stopped", 30)
    return out


def main() -> None:
    help_text = (REPO / "familiar" / "help.md").read_text()
    for key in ANSWERS:
        if key in help_text:
            fail(f"the check's question {key!r} is in help.md: the recorder could not tell the requests apart")
    with temp_home("familiar-w12-help-") as home:
        ref = home / "ref.json"
        ref.write_text(json.dumps({"turns": [{"start": s, "end": e, "text": t} for s, e, t in TURNS]}))
        with Recorder(REPLIES) as rec:
            env = {**check_env(home), **rec.env(home), "FAMILIAR_ANSWER_BY": "compose"}
            for name in ("FAMILIAR_ANSWER_DEADLINE", "FAMILIAR_COMPOSE_MODEL", "FAMILIAR_COMPOSE_FOR"):
                env.pop(name, None)                                        # the deploy's defaults
            with server(env, "--stt", f"script:{ref}", "--listener", "live") as info:
                got = run(asyncio.wait_for(scenario(info["ws"], rec), 240))
            helps = help_requests(rec)
        canon = Path(env["FAMILIAR_CANON_PRIVATE"]).read_text()
        if len(helps) != 4:
            fail(f"{len(helps)} app-question requests reached the endpoint; want 4")
        for r in helps:
            system = "".join(b.get("text", "") for b in r.get("system") or [])
            frame = r["messages"][0]["content"][0]["text"]
            if r["model"] != "claude-opus-5-5" or system != canon or help_text.strip() not in frame or len(
                    r["messages"]) != 1:
                fail(f"an app question's request: model {r['model']}, system is the canon {system == canon}, "
                     f"help text in its turn {help_text.strip() in frame}, {len(r['messages'])} messages")
        room = [r for r in rec.requests if r.get("model") == "claude-check-recorder"]
        for r in room:
            said = json.dumps(r["messages"], ensure_ascii=False)
            for words in ("How can I log feedback items", "make it stop listening", "little clock", "read my email",
                          "countdown said ended", "stripes when paused", "vagus paper", "second slide never"):
                if words in said:
                    fail(f"the room's listener was sent his words to the app: {words!r}")
        d = next(iter(session_dirs(home, "personal")), None)
        if d is None:
            fail("no session folder")
        items = read_jsonl(d / "feedback.jsonl")
        if [(i["source"], i["text"]) for i in items] != [
                ("spoken", "Testing one, two, three, four."),
                ("spoken", "The countdown said ended for a talk that has not started."),
                ("typed", "the stripes when paused are great"),
                ("spoken", "The photo on the second slide never loads at all.")]:
            fail(f"feedback.jsonl holds {[(i['source'], i['text']) for i in items]}")
        if [x["text"] for x in items[1]["before"]] != [HIS_LINE, "App question.", "How do I make it stop listening?"]:
            fail(f"the spoken item's lines before: {items[1]['before']}")
        steps = [(r.get("trigger"), r.get("step")) for r in read_jsonl(d / "requests.jsonl")]
        if steps.count(("help", "help")) != 4:
            fail(f"requests.jsonl rows: {steps}; want 4 of trigger and step `help`")
        listed = familiar(["feedback", "--json"], env, timeout=60, check=True)
        rows = [json.loads(x) for x in listed.stdout.splitlines() if x.strip()]
        if [r["text"] for r in rows] != [i["text"] for i in reversed(items)] or rows[0]["session_id"] != d.name:
            fail(f"`familiar feedback --json` listed {[r.get('text') for r in rows]}")
        shown = familiar(["feedback"], env, timeout=60, check=True).stdout
        if "4 feedback items" not in shown or "before [" not in shown:
            fail(f"`familiar feedback` printed: {shown[:600]}")
        marks = [json.loads(x) for x in familiar(["marks", "--json"], env, timeout=60, check=True).stdout.splitlines()
                 if x.strip()]
        if len(marks) != 1 or not 47.0 <= marks[0]["said"] <= 51.0 or marks[0]["text"] != (
                "Ask her about the vagus paper.") or ROOM not in [
                x["text"] for x in marks[0]["before"]] or [x["text"] for x in marks[0]["after"]] != [
                "And the second brain line was hers."]:
            fail(f"`familiar marks --json` listed {marks}")
        log = (home / "serve.log").read_text()
        for secret in ("Testing one", "make it stop listening", "little clock", "stripes when paused", "vagus",
                       "second slide",
                       *ANSWERS.values()):
            if secret in log:
                fail(f"serve.log holds {secret!r}: his words and the answers belong only in the session files")
    passed(f"his line tonight is answered ({got['a']['calls'][0]['latency_s']} s) and its feedback item logged; an app "
           "question said alone takes the next line; typed ones are answered and kept from the agent; one the help "
           "does not cover gets a notice saying so; spoken and typed items are logged and confirmed; said by chance "
           "in the room nothing fires; `familiar feedback` lists all four, newest first; \"mark that\" keeps the "
           "moment with the 90 s before and the line after; a line \"That's a feedback item.\" claims on the next "
           "line is in no room request after; serve.log holds none of it")


if __name__ == "__main__":
    main()
