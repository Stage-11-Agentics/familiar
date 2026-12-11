"""W8 a typed line always gets an answer, or a shown reason why not; nothing is dropped silently.

Through `familiar serve --listener live`, pointed at a local recording Messages endpoint (no network, no model, no
spend), with a WebSocket client as the phone, in talk mode:

(a) speech whose reply is over-long (an `interval` request, nothing typed) shows nothing: its `listener` `done` is
    `dropped`, reason `too_long`, and `unshown.jsonl` keeps the reply's text, which `serve.log` never holds;
(b) a typed line is answered: an `answer` card, the `done` naming it;
(c) a typed line whose reply is over 300 words (w22 D1) is asked once more (`again`) and answered short, both calls
    on its rows, the long reply in `unshown.jsonl`;
(d) a typed line answered NOTHING twice gets a `notice` card naming the line and the reason, `done` `pass` `nothing`;
(e) a line to say is read as an `answer` card with `would_say: true` (Atin, Dec 5: nothing is offered or spoken);
(f) a typed line whose answer comes after Atin goes off the record: nothing is sent while off, and once he is back a
    notice says why; a line typed while off is answered once he is back.

Every typed line ends in an answer or a notice, within the deadline. No `proposal` or `speak` reaches the phone.

(g) With the deploy's FAMILIAR_ANSWER_BY `compose`, a second server: the composer writes the answer to a typed line
    (a call of its model after the deciding call), and an over-long one is asked of it once more.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import Client, Recorder, check_env, fail, passed, read_jsonl, run, server, session_dirs, temp_home, tone_pcm

LONG_TEXT = ("The story turns from a keeper counting ships to a keeper who forgets the lighthouse, then makes us "
             "the ones adrift. The turn lands on the listener. I can't tell from here whether it means it as warning "
             "or as elegy, and perhaps it means both at once.")
LONG = json.dumps({"kind": "comment", "text": LONG_TEXT})
OVER = json.dumps({"kind": "comment", "text": " ".join([LONG_TEXT] * 8)})    # over a typed answer's 300 words
SHORT_TEXT = "It turns on us: the keeper adrift is the listener."
REPLIES = {
    "w8 heard long": LONG,                                               # (a) the transcript line that starts it
    "w8 plain": json.dumps({"kind": "answer", "text": "The second half carries it."}),
    "w8 long": OVER,
    "too long for his phone": json.dumps({"kind": "answer", "text": SHORT_TEXT}),   # the turn that asks once more
    "w8 line": json.dumps({"kind": "say", "text": "Ask her what the garden taught her."}),
    "w8 slow": json.dumps({"kind": "answer", "text": "Came after the pause."}),
    "w8 typed while off": json.dumps({"kind": "answer", "text": "Answered once you were back."}),
}
SLOW_S = 2.5
DEADLINE_S = 25.0
REF = {"turns": [{"start": 0.0, "end": 46.0, "text": "w8 heard long: a story about a lighthouse keeper."}]}


class SlowRecorder(Recorder):
    """The recording endpoint, with one reply held back `SLOW_S` seconds before it is sent."""

    def stream(self, model: str, text: str) -> str:
        if "Came after the pause" in text:
            time.sleep(SLOW_S)
        return Recorder.stream(model, text)


async def ask(c: Client, text: str) -> tuple[dict, list[dict], float]:
    """Type `text`; its `listener` done and the cards since, and the seconds from the `say` to the done."""
    mark, t0 = len(c.seen), time.monotonic()
    await c.send(type="say", text=text)
    thinking = await c.wait("listener", 10, since=mark, state="thinking", trigger="say")
    done = await c.wait("listener", DEADLINE_S + 5, since=mark, state="done", id=thinking["id"])
    return done, [m for m in c.seen[mark:] if m.get("type") == "card"], round(time.monotonic() - t0, 2)


def one_card(cards: list[dict], kind: str, what: str) -> dict:
    if [c.get("kind") for c in cards] != [kind]:
        fail(f"{what}: cards {[(c.get('kind'), c.get('text')) for c in cards]}; want one `{kind}`")
    return cards[0]


async def scenario(ws: str, rec: Recorder) -> dict:
    out: dict = {}
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)
        pcm, step = tone_pcm(47.0), 8000                                  # (a) 47 s of audio: the line is due at 46 s
        for i in range(0, len(pcm) // 2, step):
            await c.audio(i, pcm[2 * i: 2 * (i + step)])
        await c.wait("transcript", 30, text=REF["turns"][0]["text"])
        done = await c.wait("listener", 30, state="done", outcome="dropped")
        if (done.get("reason"), done.get("card_id")) != ("too_long", None):
            fail(f"(a) the over-long reply to speech: done {done}; want dropped, reason too_long, no card")
        out["a"] = done

        done, cards, took = await ask(c, "w8 plain: which half carries it?")       # (b)
        card = one_card(cards, "answer", "(b) a plain question")
        if (done["outcome"], done["card_id"], card["text"]) != ("card", card["id"], "The second half carries it."):
            fail(f"(b) done {done} for card {card}")
        out["b"] = (done, took)

        done, cards, took = await ask(c, "w8 long: thoughts on that story?")                  # (c)
        card = one_card(cards, "answer", "(c) an over-long reply")
        if card["text"] != SHORT_TEXT or len(card["text"].split()) >= 40:
            fail(f"(c) the answer after asking once more is {card['text']!r}; want {SHORT_TEXT!r}")
        if [x["model"] for x in done["calls"]] != ["claude-check-recorder"] * 2 or done["card_id"] != card["id"]:
            fail(f"(c) done {done}: want two calls, the card on the done")
        out["c"] = (done, took)

        done, cards, took = await ask(c, "w8 silent: anything?")                      # (d)
        card = one_card(cards, "notice", "(d) NOTHING twice")
        want = 'No answer to "w8 silent: anything?": the agent had nothing to say. Type it again to ask again.'
        if card["text"] != want or (done["outcome"], done["reason"], done["card_id"]) != ("pass", "nothing",
                                                                                          card["id"]):
            fail(f"(d) notice {card['text']!r}, done {done}")
        out["d"] = (done, took)

        done, cards, took = await ask(c, "w8 line: what should I say to her?")        # (e)
        card = one_card(cards, "answer", "(e) a line to say, in talk mode")
        if (card["text"], card.get("would_say"), done["outcome"], done["card_id"]) != (
                "Ask her what the garden taught her.", True, "card", card["id"]):
            fail(f"(e) card {card}, done {done}")
        out["e"] = (done, took)

        mark, sent = len(c.seen), len(rec.requests)                                    # (f)
        await c.send(type="say", text="w8 slow: and now?")
        thinking = await c.wait("listener", 10, since=mark, state="thinking", trigger="say")
        deadline = time.monotonic() + 10
        while len(rec.requests) == sent:                                # off only once the call is under way
            if time.monotonic() > deadline:
                fail("(f) the slow request never reached the recording endpoint")
            await asyncio.sleep(0.02)
        await c.send(type="ai_out")
        await c.wait("event", 5, since=mark, kind="ai_out")
        done = await c.wait("listener", SLOW_S + 10, since=mark, state="done", id=thinking["id"])
        if (done["outcome"], done["held"], done["card_id"]) != ("held", "off_record", None):
            fail(f"(f) an answer that came while off the record: done {done}")
        await c.send(type="say", text="w8 typed while off")
        await c.drain(1.5)
        while_off = [m for m in c.seen[mark:] if m.get("type") == "card"
                     or (m.get("type") == "listener" and m.get("id") != thinking["id"])]
        if while_off:
            fail(f"(f) sent while off the record: {while_off}")
        back = len(c.seen)
        await c.send(type="ai_in")
        notice = await c.wait("card", 5, since=back, kind="notice")
        if notice["text"] != ('No answer to "w8 slow: and now?": you went off the record before it came. Type it '
                              'again to ask again.'):
            fail(f"(f) the notice once back on: {notice['text']!r}")
        later = await c.wait("listener", DEADLINE_S + 5, since=back, state="done", outcome="card")
        answer = await c.wait("card", 1, since=back, kind="answer")
        if answer["text"] != "Answered once you were back." or later["card_id"] != answer["id"]:
            fail(f"(f) the line typed while off: card {answer}, done {later}")
        out["f"] = later

        if [m for m in c.seen if m.get("type") in ("proposal", "speak")]:
            fail("a proposal or speak reached the phone")
        marked = [m.get("text") for m in c.seen if m.get("type") == "card" and "would_say" in m]
        if marked != ["Ask her what the garden taught her."]:
            fail(f"cards carrying would_say: {marked}; only the line to say does")
        await c.send(type="stop")
        await c.wait("stopped", 30)
    return out


async def composed(ws: str) -> dict:
    """(g): the composer answers; an over-long answer is asked of it once more."""
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000)
        await c.wait("started", 10)
        out = {}
        for key, text, want, calls in (("plain", "w8 plain: which half?", "The second half carries it.", 2),
                                       ("long", "w8 long: thoughts on that story?", SHORT_TEXT, 3)):
            done, cards, took = await ask(c, text)
            card = one_card(cards, "answer", f"(g) {key}, by the composer")
            models = [x["model"] for x in done["calls"]]
            if card["text"] != want or len(models) != calls or not all(m.startswith("claude-opus")
                                                                       for m in models[1:]):
                fail(f"(g) {key}: card {card['text']!r} from calls {models}; want {want!r} from the deciding call "
                     f"and {calls - 1} of the composer's")
            out[key] = took
        await c.send(type="stop")
        await c.wait("stopped", 30)
    return out


def main() -> None:
    with temp_home("familiar-w8-") as home:
        ref = home / "ref.json"
        ref.write_text(json.dumps(REF))
        with SlowRecorder(REPLIES) as rec:
            env = {**check_env(home), **rec.env(home)}
            for name in ("FAMILIAR_ANSWER_BY", "FAMILIAR_ANSWER_DEADLINE", "FAMILIAR_COMPOSE_MODEL"):
                env.pop(name, None)                                    # the defaults are what is proved
            with server(env, "--stt", f"script:{ref}", "--listener", "live") as info:
                got = run(asyncio.wait_for(scenario(info["ws"], rec), 180))
            with temp_home("familiar-w8-compose-") as other:               # (g) the deploy's setting
                cenv = {**check_env(other), **rec.env(other), "FAMILIAR_ANSWER_BY": "compose"}
                cenv.pop("FAMILIAR_COMPOSE_MODEL", None)
                with server(cenv, "--stt", "off", "--listener", "live") as info:
                    by_opus = run(asyncio.wait_for(composed(info["ws"]), 120))
        d = next(iter(session_dirs(home, "personal")), None)
        if d is None:
            fail("no session folder")
        unshown = read_jsonl(d / "unshown.jsonl")
        reasons = [(u.get("trigger"), u.get("step"), u.get("reason")) for u in unshown]
        want = [("interval", "decide", "too_long"), ("say", "decide", "too_long"), ("say", "decide", "nothing"),
                ("say", "again", "nothing"), ("say", "decide", "off_record")]
        if reasons != want:
            fail(f"unshown.jsonl holds {reasons}; want {want}")
        if unshown[0].get("text") != LONG or not all(u.get("at") and u.get("listener_id") for u in unshown):
            fail(f"unshown.jsonl's first row does not keep the reply's text, time and request: {unshown[0]}")
        log = (home / "serve.log").read_text()
        for secret in (LONG_TEXT[:40], SHORT_TEXT, "w8 silent", "Came after the pause"):
            if secret in log:
                fail(f"serve.log holds {secret!r}: a reply's or a typed line's text belongs only in the session files")
        steps = [(r.get("listener_id"), r.get("step")) for r in read_jsonl(d / "requests.jsonl")]
        if steps.count((got["c"][0]["id"], "again")) != 1:
            fail(f"the over-long reply's request has no `again` row: {steps}")
        cards = [c.get("kind") for c in read_jsonl(d / "cards.jsonl")]
        if cards != ["answer", "answer", "notice", "answer", "notice", "answer"]:
            fail(f"cards.jsonl holds {cards}")
        times = {k: got[k][1] for k in "bcde"}
        if max(times.values()) > DEADLINE_S:
            fail(f"a typed line took longer than the deadline: {times}")
    passed(f"a typed line always ends in an answer or a notice (seconds from say to done: {times}); an over-long reply "
           f"to speech is `dropped` too_long; unshown.jsonl keeps {len(unshown)} replies with their reasons, serve.log "
           f"none of their text; off the record nothing is sent and the reason follows once back on; with "
           f"FAMILIAR_ANSWER_BY compose the composer writes the answer ({by_opus} s)")


if __name__ == "__main__":
    main()
