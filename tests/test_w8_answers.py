"""Wave 8: a typed line always gets an answer, or a shown reason why not, and every reply that shows nothing is
recorded with its reason and its text (a typed question once met with silence)."""
import asyncio
import copy
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, COMPOSE, DECIDE, USAGE, Script
from test_w5_server import START, next_of, rows
from test_w6_research import research, wants_research

from familiar import canon as fcanon
from familiar import engines, protocol, server
from familiar import listener as fl
from hearth import canon as hcanon

ASK = "Thoughts on that story?"
GOOD = '{"kind": "answer", "text": "It turns on us: the keeper adrift is the listener."}'
GOOD_TEXT = "It turns on us: the keeper adrift is the listener."
SENTENCES = ("The story turns from a keeper counting ships to a keeper who forgets the lighthouse, then makes us the "
             "ones adrift. The turn lands on the listener. I can't tell from here whether it means it as warning or as "
             "elegy, and perhaps it means both.")
LONG = json.dumps({"kind": "comment", "text": SENTENCES})            # too long for a card of the room's
OVER_TEXT = " ".join([SENTENCES] * 8)                                # (w22 D1) too long for a typed line's answer
OVER = json.dumps({"kind": "comment", "text": OVER_TEXT})
NETWORK = fl.Answer(False, reason="network")
REFUSAL = fl.Answer(False, usage={**USAGE, "output_tokens": 3}, reason="refusal")


def engine(decide, compose=None, **kw) -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                     compose_for="proposals", **kw)


def typed(e: fl.Engine, now: float = 0.0, text: str = ASK) -> engines.Reply:
    async def go():
        e.say(text)
        await e.poll(now)
        return e.take()
    started, reply = asyncio.run(go())
    assert started.trigger == "say" and reply.key == started.key
    return reply


def heard(e: fl.Engine, now: float, text: str = "a line") -> engines.Reply:
    async def go():
        e.heard(now, now + 50.0, text, now)
        await e.poll(now)
        return e.take()
    return asyncio.run(go())[-1]


def text_of(message: dict) -> str:
    c = message["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c)


def why(reply: engines.Reply) -> list[tuple[str, str]]:
    return [(m["step"], m["reason"]) for m in reply.unshown]


# --- what is said to the model -------------------------------------------------------------------------------------

def test_the_frame_and_the_turn_say_a_typed_line_is_owed_an_answer():
    frame = fcanon.listening_frame("personal")
    assert "It is always owed a direct answer to what he asked" in frame and '"answer"' in frame
    turn = fcanon.user_turn([(1.0, "a line")], [ASK], "[now 00:10]")
    assert turn.endswith(fcanon.TYPED_NOTE) and f"<atin_types>{ASK}</atin_types>" in turn
    assert fcanon.TYPED_NOTE not in fcanon.user_turn([(1.0, "a line")], [], "[now 00:10]")
    assert '"kind": "say"' in fcanon.ask_again("too_long", "say") and "too long" in fcanon.ask_again("too_long")
    assert "did not answer" in fcanon.ask_again("empty") and "could not be read" in fcanon.ask_again("no_text")


def test_with_research_the_last_word_to_the_deciding_model_is_never_nothing(tmp_path):
    decide = Script("claude-haiku-5-5", [GOOD])
    e = engine(decide, Script("claude-opus-5-5", []), research=research(tmp_path))
    typed(e)
    note = text_of(decide.requests[0]["messages"][-1])
    assert "Atin typed to you" in note and "NOTHING" not in note
    heard(e, 200.0)
    assert "NOTHING" in text_of(decide.requests[1]["messages"][-1])


def test_settings(monkeypatch):
    for name in ("FAMILIAR_ANSWER_BY", "FAMILIAR_ANSWER_DEADLINE"):
        monkeypatch.delenv(name, raising=False)
    assert (fcanon.answer_by(), fcanon.answer_within()) == ("decide", 25.0)
    monkeypatch.setenv("FAMILIAR_ANSWER_BY", "Compose")
    monkeypatch.setenv("FAMILIAR_ANSWER_DEADLINE", "12.5")
    assert (fcanon.answer_by(), fcanon.answer_within()) == ("compose", 12.5)
    monkeypatch.setenv("FAMILIAR_ANSWER_BY", "opus")
    with pytest.raises(ValueError):
        fcanon.answer_by()
    for bad in ("0", "601", "soon"):
        monkeypatch.setenv("FAMILIAR_ANSWER_DEADLINE", bad)
        with pytest.raises(ValueError):
            fcanon.answer_within()


# --- reading a reply -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, want", [
    (GOOD, (("answer", GOOD_TEXT), None)),
    ('{"kind": "comment", "text": "A  view."}', (("answer", "A view."), None)),
    ('{"kind": "question", "text": "Ask who wrote it?"}', (("question", "Ask who wrote it?"), None)),
    ('{"kind": "say", "text": "A line."}', (("say", "A line."), None)),
    ('{"kind": "rant", "text": "A view."}', (("answer", "A view."), None)),
    ('{"text": "A view."}', (("answer", "A view."), None)),
    (f"Here is my view:\n```json\n{GOOD}\n```\nShall I go on?", (("answer", GOOD_TEXT), None)),
    ('{"kind": "answer", "text": "The "us" line lands."}', (("answer", 'The "us" line lands.'), None)),
    ('{"text": "The "us" line lands.", "kind": "answer"}', (("answer", 'The "us" line lands.'), None)),
    ("I think it is about us.", (("answer", "I think it is about us."), None)),
    ("NOTHING", (None, "nothing")),
    ('"Nothing."', (None, "nothing")),
    ("NOTHING\n\nHe asked the room, not me.", (None, "nothing")),
    ('{"kind": "answer", "text": "NOTHING"}', (None, "nothing")),
    ("", (None, "empty")),
    ('{"kind": "answer", "text": " "}', (None, "no_text")),
    ('{"kind": "answer"}', (None, "not_json")),
    ('{"kind": "answer", "text": "cut off in the mid', (None, "not_json")),
])
def test_a_reply_to_a_typed_line_is_read_leniently(text, want):
    got = fl.read_answer(text)
    assert got == want or (text == '{"kind": "answer"}' and got[0] is None)


def test_why_an_untyped_reply_shows_nothing():
    for text, reason in (("NOTHING", "nothing"), ("", "empty"), ("a thought", "not_json"), ("[1]", "not_json"),
                         (f"Sure: {GOOD}", "not_json"), ('{"kind": "rant", "text": "x"}', "unknown_kind"),
                         ('{"kind": "fact", "text": 7}', "no_text"), (LONG, "too_long")):
        assert fl.read_reply(text) == (None, reason) and fl.parse_reply(text) is None
    assert fl.read_reply('{"kind": "fact", "text": "x"}') == (("fact", "x"), None)
    assert fl.read_reply('{"kind": "answer", "text": "x"}') == (("comment", "x"), None)   # answered aloud: a comment
    assert set(protocol.UNREADABLE) | {"nothing"} <= set(protocol.UNSHOWN_REASONS)


def test_shorten():
    assert fl.shorten("short enough") == "short enough"
    assert fl.shorten(SENTENCES) == SENTENCES.split(" I can't")[0]               # whole sentences
    run_on = " ".join(f"word{i}," for i in range(60))
    cut = fl.shorten(run_on)
    assert cut.endswith("word38…") and len(cut.split()) == fl.MAX_WORDS - 1


# --- a typed line, through the engine ------------------------------------------------------------------------------

def test_an_over_long_answer_is_asked_for_once_more():
    decide = Script("claude-haiku-5-5", [OVER, GOOD, "NOTHING"])
    e = engine(decide)
    reply = typed(e)
    assert reply.card == {"kind": "answer", "text": GOOD_TEXT} and reply.reason is None
    assert [r["step"] for r in reply.rows] == ["decide", "again"] and reply.shown == 1
    assert why(reply) == [("decide", "too_long")] and reply.unshown[0]["text"] == OVER
    first, second = decide.requests
    assert [m["role"] for m in second["messages"]] == ["user", "assistant", "user"]
    assert "too long" in text_of(second["messages"][-1])
    assert second["messages"][1]["content"][0]["signature"] == "sig-claude-haiku-5-5"    # its thinking is replayed
    # the conversation keeps the line that showed, right after the typed turn: append-only, no repair turns
    heard(e, 200.0)
    kept = decide.requests[2]["messages"]
    assert [m["role"] for m in kept] == ["user", "assistant", "user"]
    assert text_of(kept[0]) == text_of(first["messages"][0]) and json.loads(text_of(kept[1])) == json.loads(GOOD)


def test_over_long_twice_is_shortened_never_dropped():
    longer = json.dumps({"kind": "answer", "text": "Again. " + OVER_TEXT})
    reply = typed(engine(Script("claude-haiku-5-5", [OVER, longer])))
    assert reply.card["kind"] == "answer" and 250 < len(reply.card["text"].split()) < protocol.LONG_MAX_WORDS
    assert reply.card["text"].startswith("Again. The story turns") and reply.shown == 1
    assert why(reply) == [("decide", "too_long"), ("again", "too_long")]
    say = json.dumps({"kind": "say", "text": OVER_TEXT})
    reply = typed(engine(Script("claude-haiku-5-5", [say, NETWORK])))
    assert reply.proposal is None and reply.card["kind"] == "answer" and reply.shown == 0   # a cut line is only read


@pytest.mark.parametrize("bad, reason", [("NOTHING", "nothing"), ("", "empty"), ('{"kind": "answer", "te', "not_json")])
def test_a_reply_that_answers_nothing_is_asked_once_more(bad, reason):
    reply = typed(engine(Script("claude-haiku-5-5", [bad, GOOD])))
    assert reply.card == {"kind": "answer", "text": GOOD_TEXT} and why(reply) == [("decide", reason)]


def test_text_around_the_object_and_loose_quotes_need_no_second_call():
    loose = '{"kind": "answer", "text": "The "us" line lands."}'
    for text in (f"My view: {GOOD.replace('answer', 'rant')}", loose, "It is about us."):
        decide = Script("claude-haiku-5-5", [text])
        e = engine(decide)
        reply = typed(e)
        assert reply.card["kind"] == "answer" and len(decide.requests) == 1 and reply.unshown == ()
        assert json.loads(text_of(e.messages[-1])) == reply.card       # kept in the shape the frame asks for
    e = engine(Script("claude-haiku-5-5", ['{"kind": "question", "text": "Ask who wrote it?"}']))
    assert typed(e).card["kind"] == "question" and e.messages[-1]["content"][0]["type"] == "thinking"   # as it came


def test_nothing_twice_gives_the_reason_and_the_next_turn_knows():
    decide = Script("claude-haiku-5-5", ["NOTHING", "NOTHING", "NOTHING"])
    e = engine(decide)
    reply = typed(e)
    assert (reply.card, reply.proposal, reply.reason, reply.error) == (None, None, "nothing", None)
    assert reply.typed == (ASK,) and why(reply) == [("decide", "nothing"), ("again", "nothing")]
    assert e.says == [] and e.last_card is None
    heard(e, 100.0)
    assert fcanon.not_shown_line("no_answer") in text_of(decide.requests[2]["messages"][-1])


def test_an_api_error_is_tried_once_more_then_gives_the_reason():
    reply = typed(engine(Script("claude-haiku-5-5", [NETWORK, GOOD])))
    assert reply.card == {"kind": "answer", "text": GOOD_TEXT} and why(reply) == [("decide", "error")]
    decide = Script("claude-haiku-5-5", [NETWORK, NETWORK])
    e = engine(decide)
    e.heard(0.0, 4.0, "a line said before", 0.0)
    reply = typed(e)
    assert (reply.error, reply.reason, reply.typed) == ("network", "network", (ASK,)) and len(decide.requests) == 2
    assert e.says == [] and e.lines == [(0.0, "a line said before")]      # he is told; what was heard is kept
    assert e.due(1.0) is None and e.retry_at == 10.0
    e.say("again?")                                                        # a typed line never waits out a failure
    assert e.due(1.0) == "say"
    for answer, reason in ((REFUSAL, "refusal"), (fl.Answer(False, reason="overloaded"), "overloaded"),
                           (fl.Answer(False, reason="error: busy", status=529), "overloaded"),
                           (fl.Answer(False, reason="error: key", status=401), "error")):
        decide = Script("claude-haiku-5-5", [answer, GOOD])
        reply = typed(engine(decide))
        assert (reply.card, reply.reason, reply.typed) == (None, reason, (ASK,)) and len(decide.requests) == 1


def test_an_exception_ends_in_the_reason():
    class Boom:
        model, guarded = "claude-haiku-5-5", False

        def call(self, request):
            raise RuntimeError("socket closed")

    e = engine(Boom())
    reply = typed(e)
    assert (reply.reason, reply.typed, e.says) == ("error", (ASK,), []) and why(reply) == [("decide", "error")]


def test_a_rejected_conversation_is_begun_afresh_with_the_typed_line():
    rejected = fl.Answer(False, reason="error: refused", status=400)
    decide = Script("claude-haiku-5-5", ["NOTHING", rejected, GOOD])
    e = engine(decide)
    heard(e, 0.0)
    reply = typed(e, 60.0)
    assert reply.error and reply.typed == () and e.says == [ASK] and e.typed_at is not None   # still owed

    async def go():
        await e.poll(60.1)
        return e.take()
    assert asyncio.run(go())[-1].card == {"kind": "answer", "text": GOOD_TEXT}
    reply = typed(engine(Script("claude-haiku-5-5", [rejected])))       # with nothing before it, it cannot be mended
    assert reply.reason == "error" and reply.typed == (ASK,)


class Slow(Script):
    """Every call takes `delay` seconds."""

    def __init__(self, replies: list, delay: float, model: str = "claude-haiku-5-5", guarded: bool = False):
        super().__init__(model, replies, guarded)
        self.delay = delay

    def call(self, request: dict) -> fl.Answer:
        time.sleep(self.delay)
        return super().call(request)


def test_the_time_bound_gives_the_reason(monkeypatch):
    monkeypatch.setattr(fl, "WAIT_PAST_S", 0.05)
    e = engine(Slow([GOOD], 0.6), rules=fl.Rules(answer_within=0.2))
    t0 = time.monotonic()

    async def go():
        e.say(ASK)
        await e.poll(0.0)
        return e.take()[-1], time.monotonic() - t0
    reply, took = asyncio.run(go())
    assert (reply.reason, reply.error, reply.typed) == ("late", "late", (ASK,)) and took < 0.5


def test_no_time_to_ask_again_shortens_or_says_late(monkeypatch):
    monkeypatch.setattr(fl, "MIN_AGAIN_S", 100.0)
    reply = typed(engine(Script("claude-haiku-5-5", [OVER])))
    cut = fl.shorten(OVER_TEXT, protocol.LONG_MAX_WORDS)
    assert reply.card == {"kind": "answer", "text": cut, "long": True} and reply.shown == 0
    reply = typed(engine(Script("claude-haiku-5-5", ["NOTHING"])))
    assert reply.card is None and reply.reason == "late" and reply.typed == (ASK,)


def test_a_typed_line_behind_a_stuck_request_is_not_left_waiting():
    e = engine(Slow(["NOTHING"], 0.5), rules=fl.Rules(answer_within=0.1))

    async def go():
        e.heard(0.0, 50.0, "a line", 0.0)
        task = e.poll(0.0)
        await asyncio.sleep(0)                                            # under way: it no longer takes new lines
        e.say(ASK)
        assert e.poll(0.1) is None and len(e.take()) == 1                # waiting its turn, not yet late
        await asyncio.sleep(0.15)
        assert e.poll(0.3) is None
        out = e.take()
        await task
        return out
    started, reply = asyncio.run(go())
    assert (started.trigger, reply.key, reply.reason, reply.typed) == ("say", started.key, "late", (ASK,))
    assert e.says == [] and e.typed_at is None


def test_the_clock_starts_again_when_he_is_back_on_the_record():
    e = engine(Script("claude-haiku-5-5", [fl.Answer(False, reason="ai_out"), GOOD]),
               rules=fl.Rules(answer_within=5.0))
    li = fl.SessionListener(e)
    reply = typed(e)
    assert (reply.held, reply.typed, e.says) == ("off_record", (), [ASK])     # still owed: asked when he is back
    e.typed_at = stamp = time.monotonic() - 600
    li.set_out(False)                                                    # a mode switch tells it too: no change
    assert e.typed_at == stamp
    li.set_out(True)
    li.set_out(False)
    assert e.typed_at is None

    async def go():
        await e.poll(700.0)
        return e.take()
    assert asyncio.run(go())[-1].card == {"kind": "answer", "text": GOOD_TEXT}


def test_the_card_gap_never_holds_an_answer():
    decide = Script("claude-haiku-5-5", ['{"kind": "fact", "text": "a card"}', GOOD,
                                         '{"kind": "fact", "text": "held back"}'], guarded=True)
    e = engine(decide)
    assert heard(e, 0.0).card == {"kind": "fact", "text": "a card"}
    assert typed(e, 10.0).card == {"kind": "answer", "text": GOOD_TEXT}
    held = heard(e, 20.0)
    assert held.held == held.reason == "card_gap" and why(held) == [("decide", "card_gap")]
    assert "held back" in held.unshown[0]["text"]


def test_a_backoff_that_would_outlast_the_call_fails_at_once(monkeypatch):
    def overloaded(client, request, on_text, *, sleep, **kw):
        sleep(2)
        raise AssertionError("waited")

    monkeypatch.setattr(fl.hclient, "run_turn", overloaded)
    t0 = time.monotonic()
    answer = fl.LiveBackend(object(), "claude-haiku-5-5").call({"model": "m"}, 1.0)
    assert (answer.ok, answer.reason) == (False, "overloaded") and time.monotonic() - t0 < 0.5


# --- the composer and a typed line ---------------------------------------------------------------------------------

def test_by_default_the_deciding_model_answers_and_a_line_to_say_is_composed():
    compose = Script("claude-opus-5-5", ['{"kind": "say", "text": "the composed line"}'])
    e = engine(Script("claude-haiku-5-5", [GOOD, '{"kind": "say", "text": "a draft"}']), compose)
    assert typed(e).card["text"] == GOOD_TEXT and not compose.requests
    e.set_mode("casual")
    assert typed(e, 200.0, "Give me a line to say.").proposal == {"text": "the composed line"}


def test_answer_by_compose():
    compose = Script("claude-opus-5-5", ['{"kind": "answer", "text": "composed"}', OVER, GOOD, "NOTHING",
                                         NETWORK, REFUSAL, OVER, OVER])
    decide = Script("claude-haiku-5-5", ['{"kind": "answer", "text": "decided"}'] * 6)
    e = engine(decide, compose, answer_by="compose")
    reply = typed(e)
    assert reply.card["text"] == "composed" and reply.shown == 1 and reply.unshown == ()
    reply = typed(e, 1.0)                                                  # over-long: the composer says it shorter
    assert reply.card["text"] == GOOD_TEXT and [r["step"] for r in reply.rows] == ["decide", "compose", "again"]
    assert reply.rows[-1]["model"] == "claude-opus-5-5" and reply.shown == 2
    for now in (2.0, 3.0):                                                 # NOTHING, then a network error
        reply = typed(e, now)
        assert reply.card["text"] == "decided" and reply.shown == 0
    reply = typed(e, 4.0)                                                  # it declined: so does the request
    assert (reply.card, reply.reason) == (None, "refusal")
    assert why(reply) == [("compose", "refusal"), ("decide", "replaced")]
    reply = typed(e, 5.0)                                                  # over-long twice: the whole shorter reply
    assert reply.card["text"] == "decided" and why(reply) == [("compose", "too_long"), ("again", "too_long")]


def test_wanting_a_tool_asks_the_composer_in_talk_mode_too(tmp_path):
    compose, r = Script("claude-opus-5-5", [GOOD]), research(tmp_path)
    e = engine(Script("claude-haiku-5-5", [wants_research()]), compose, research=r)
    e.set_mode("talk")
    assert typed(e).card["text"] == GOOD_TEXT and len(compose.requests) == 1
    # with the composer too late, the deciding model is asked once more, and never to call a tool
    decide = Script("claude-haiku-5-5", [wants_research(), GOOD])
    e = engine(decide, Script("claude-opus-5-5", []), research=r,
               rules=fl.Rules(answer_within=fl.FALLBACK_S + 0.5))
    reply = typed(e)
    assert reply.card["text"] == GOOD_TEXT and why(reply) == [("decide", "empty"), ("compose", "late")]
    again = decide.requests[1]
    assert again["tool_choice"] == {"type": "none"}
    assert [m["role"] for m in again["messages"]] == ["user", "system", "system"]   # W8-2: the ask joins the turn


# --- an untyped reply that shows nothing -----------------------------------------------------------------------------

def test_untyped_replies_say_why_they_show_nothing(tmp_path):
    for text, reason in (("NOTHING", "nothing"), (LONG, "too_long"), ("A thought.", "not_json"),
                         ('{"kind": "rant", "text": "x"}', "unknown_kind")):
        reply = heard(engine(Script("claude-haiku-5-5", [text])), 0.0)
        assert (reply.card, reply.reason, reply.typed) == (None, reason, ())
        assert reply.unshown == ({"step": "decide", "model": "claude-haiku-5-5", "reason": reason, "text": text},)
    say = '{"kind": "say", "text": "a draft"}'
    reply = heard(engine(Script("claude-haiku-5-5", [say]), Script("claude-opus-5-5", ["NOTHING"])), 0.0)
    assert reply.reason == "nothing" and why(reply) == [("decide", "replaced"), ("compose", "nothing")]
    reply = heard(engine(Script("claude-haiku-5-5", [say]), Script("claude-opus-5-5", [REFUSAL])), 0.0)
    assert reply.reason == "refusal" and why(reply) == [("decide", "replaced"), ("compose", "refusal")]
    reply = heard(engine(Script("claude-haiku-5-5", [say]), Script("claude-opus-5-5", [say]),
                         research=research(tmp_path, deadline=0.5)), 0.0)
    assert reply.held == reply.reason == "late" and why(reply) == [("compose", "late"), ("decide", "late")]
    reply = heard(engine(Script("claude-haiku-5-5", [NETWORK])), 0.0)
    assert reply.error == reply.reason == "network" and why(reply) == [("decide", "error")]
    reply = heard(engine(Script("claude-haiku-5-5", ['{"kind": "fact", "text": "shows"}'])), 0.0)
    assert reply.card and reply.reason is None and reply.unshown == ()
    assert "thought" not in json.dumps([m["text"] for m in reply.unshown])


def test_listen_records_what_showed_nothing(tmp_path):
    folder = fl.Folder(tmp_path)
    e = engine(Script("claude-haiku-5-5", [LONG]))
    folder.replies([heard(e, 0.0)])
    row, = [json.loads(x) for x in (tmp_path / "unshown.jsonl").read_text().splitlines()]
    assert (row["listener_id"], row["trigger"], row["reason"], row["text"]) == ("r1", "interval", "too_long", LONG)


# --- through the server ----------------------------------------------------------------------------------------------

def test_a_notice_names_the_line_and_the_reason_in_under_40_words():
    reasons = {*protocol.NO_ANSWER, *protocol.UNSHOWN_REASONS}
    for reason in reasons:
        text = protocol.no_answer("word " * 60, reason)
        assert text.startswith('No answer to "word word') and len(text.split()) < protocol.CARD_MAX_WORDS
    assert protocol.no_answer(ASK, "late") == ('No answer to "Thoughts on that story?": it took too long. '
                                                "Type it again to ask again.")
    assert protocol.no_answer(ASK, None) == protocol.no_answer(ASK, "anything else")


def scripted(decide, compose=None, rules: fl.Rules | None = None):
    def make(info):
        e = engine(decide, compose, rules=rules or fl.Rules())
        return fl.SessionListener(e)
    return make


async def open_session(client, **start):
    ws = await client.ws_connect("/ws")
    await ws.send_json({**START, **start})
    return ws, (await next_of(ws, "started"))["session_id"]


def run(tmp_path, monkeypatch, factory, scenario) -> None:
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def go() -> None:
        hub = server.Hub(None, factory)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(hub, client)
    asyncio.run(go())


async def say(ws, text: str, seen: list) -> dict:
    await ws.send_json({"type": "say", "text": text})
    return await next_of(ws, "listener", seen, state="done")


def test_the_server_shows_the_answer_or_the_notice_and_records_the_rest(tmp_path, monkeypatch, capsys):
    secret = "zebra-quartz"
    decide = Script("claude-haiku-5-5", [OVER.replace("lighthouse", secret), GOOD, "NOTHING", "NOTHING", NETWORK,
                                         NETWORK, '{"kind": "answer', f'{{"broken {secret}'])

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        done = await say(ws, ASK, seen)
        assert (done["outcome"], done["card_id"], done["reason"], done["held"]) == ("card", "c1", None, None)
        assert [c["model"] for c in done["calls"]] == ["claude-haiku-5-5"] * 2
        got = [(await say(ws, ASK, seen)) for _ in range(3)]
        assert [(d["outcome"], d["reason"], d["card_id"]) for d in got] == [
            ("pass", "nothing", "c2"), ("error", "network", "c3"), ("dropped", "not_json", "c4")]
        cards = [m for m in seen if m["type"] == "card"]
        assert [(c["kind"], c["text"]) for c in cards] == [
            ("answer", GOOD_TEXT), *(("notice", protocol.no_answer(ASK, r)) for r in ("nothing", "network",
                                                                                        "not_json"))]
        assert not [m for m in seen if m["type"] in ("proposal", "speak")]     # text to read, never spoken
        await ws.send_json({"type": "react", "id": "c2", "verdict": "dislike"})   # a notice can be rated like a card
        await next_of(ws, "event", kind="react", target_id="c2")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide), scenario)
    unshown = rows(tmp_path, "unshown.jsonl")
    assert [(u["listener_id"], u["step"], u["reason"]) for u in unshown] == [
        ("r1", "decide", "too_long"), ("r2", "decide", "nothing"), ("r2", "again", "nothing"),
        ("r3", "decide", "error"), ("r3", "decide", "error"), ("r4", "decide", "not_json"),
        ("r4", "again", "not_json")]
    assert all(u["trigger"] == "say" and u["at"] for u in unshown) and secret in unshown[0]["text"]
    assert "thought" not in json.dumps(unshown)                                # never the model's thinking
    assert [(r["listener_id"], r["step"], r["card_id"]) for r in rows(tmp_path, "requests.jsonl")][:2] == [
        ("r1", "decide", None), ("r1", "again", "c1")]
    err = capsys.readouterr().err
    assert secret not in err and "Thoughts on" not in err and GOOD_TEXT not in err


def test_an_untyped_drop_is_dropped_and_nothing_is_a_pass(tmp_path, monkeypatch):
    class Speech:
        """Two requests started by speech: an over-long reply, then NOTHING."""

        def __init__(self, info):
            self.e = engine(Script("claude-haiku-5-5", [LONG, "NOTHING"]))
            self.li, self.n = fl.SessionListener(self.e), 0

        async def said(self, text, now):
            self.n += 100
            return await self.li.heard({"text": text, "audio_start": self.n, "audio_end": self.n + 50,
                                        "final": True}, float(self.n))

        async def heard(self, line, now):
            return []

        async def tick(self, now):
            return await self.li.tick(float(self.n))

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        first, second = await say(ws, "a line", seen), await say(ws, "another", seen)
        assert (first["outcome"], first["reason"], first["held"]) == ("dropped", "too_long", None)
        assert (second["outcome"], second["reason"], second["held"]) == ("pass", None, None)
        assert not [m for m in seen if m["type"] == "card"]
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, Speech, scenario)
    assert [u["reason"] for u in rows(tmp_path, "unshown.jsonl")] == ["too_long", "nothing"]


def test_a_line_to_say_in_talk_mode_is_read_not_offered(tmp_path, monkeypatch):
    line = '{"kind": "say", "text": "Ask her about the garden."}'

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client, mode="talk")
        seen: list[dict] = []
        done = await say(ws, "Give me a line.", seen)
        assert (done["outcome"], done["card_id"], done["proposal_id"]) == ("card", "c1", None)
        assert [(m["kind"], m["text"]) for m in seen if m["type"] == "card"] == [
            ("answer", "Ask her about the garden.")]
        assert not [m for m in seen if m["type"] in ("proposal", "speak")]
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", [line])), scenario)
    assert not [e for e in rows(tmp_path, "events.jsonl") if e["kind"] in ("proposal_closed", "speak")]
    assert rows(tmp_path, "unshown.jsonl") == []


def test_off_the_record_before_the_reply_waits_and_after_it_is_told_why(tmp_path, monkeypatch):
    """Off before the reply: the answer is held for good, nothing is sent while off, and a notice says why once he is
    back, after a restart too. Typed while off: asked, and answered, once he is back."""
    slow = Slow([GOOD.replace("listener", "held"), GOOD], 0.3)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": ASK})
        await next_of(ws, "listener", seen, state="thinking")
        await ws.send_json({"type": "ai_out"})
        done = await next_of(ws, "listener", seen, state="done")
        assert (done["outcome"], done["held"], done["reason"], done["card_id"]) == (
            "held", "off_record", "off_record", None)
        await ws.send_json({"type": "say", "text": "typed while off"})
        await next_of(ws, "event", seen, kind="say", text="typed while off")
        await asyncio.sleep(0.1)
        assert len(slow.requests) == 1 and not [m for m in seen if m["type"] == "card"]
        live = hub.live.pop(sid)                                    # the server goes away; what it owes is on disk
        assert json.loads((live.session.path / "session.json").read_text())["notices_owed"] == [
            {"typed": ASK, "earlier": 0, "reason": "off_record"}]
        for task in (*live.tasks, live.lis_task):
            task.cancel()
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid})
        await next_of(back, "resumed")
        after: list[dict] = []
        await back.send_json({"type": "ai_in"})
        done = await next_of(back, "listener", after, state="done")
        assert done["outcome"] == "card"
        assert [(m["kind"], m["text"]) for m in after if m["type"] == "card"] == [
            ("notice", protocol.no_answer(ASK, "off_record")), ("answer", GOOD_TEXT)]
        await back.send_json({"type": "stop"})
        await next_of(back, "stopped")

    run(tmp_path, monkeypatch, scripted(slow), scenario)
    assert "typed while off" in text_of(slow.requests[1]["messages"][-1])
    held, = rows(tmp_path, "unshown.jsonl")
    assert (held["reason"], held["step"]) == ("off_record", "decide") and "held" in held["text"]
    assert [c["kind"] for c in rows(tmp_path, "cards.jsonl")] == ["notice", "answer"]
    meta = json.loads(next((tmp_path / "personal" / "sessions").glob("*/*/session.json")).read_text())
    assert "notices_owed" not in meta


def test_a_held_answer_is_known_to_be_unseen(tmp_path, monkeypatch):
    slow = Slow([GOOD, GOOD], 0.2)

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        await next_of(ws, "listener", state="thinking")
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "listener", state="done")
        await ws.send_json({"type": "ai_in"})
        await next_of(ws, "card", kind="notice")
        await say(ws, ASK, [])
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(slow), scenario)
    assert fcanon.not_shown_line("off_record") in text_of(slow.requests[1]["messages"][-1])


def test_a_listener_that_raises_on_a_typed_line_is_a_notice(tmp_path, monkeypatch):
    class Raises:
        def __init__(self, info):
            pass

        async def said(self, text, now):
            raise RuntimeError("no")

        async def heard(self, line, now):
            return []

        async def tick(self, now):
            return []

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        card = await next_of(ws, "card")
        assert (card["kind"], card["text"]) == ("notice", protocol.no_answer(ASK, "error"))
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, Raises, scenario)


def test_the_kept_conversation_stays_append_only():
    """Every request after the first replays the one before it, whatever was repaired between them."""
    decide = Script("claude-haiku-5-5", [GOOD, "NOTHING", GOOD, OVER, NETWORK, "It is about us.", "NOTHING"])
    e = engine(decide)
    for now in range(4):
        typed(e, float(now))
    heard(e, 300.0)
    plain = [[text_of(m) for m in copy.deepcopy(r["messages"])] for r in decide.requests
             if not text_of(r["messages"][-1]).startswith("[familiar:")]
    for before, after in zip(plain, plain[1:], strict=False):
        assert after[:len(before)] == before
    assert [m["role"] for m in e.messages] == ["user", "assistant"] * 5


# --- the review (Dec 1), one test per finding fixed ------------------------------------------------------------------

def test_asking_once_more_never_puts_two_user_turns_together():
    """Item 1: a deciding reply with no text leaves no assistant turn to follow; the ask joins the typed turn."""
    empty = fl.Answer(True, text="", content=[{"type": "thinking", "thinking": "t", "signature": "s"}],
                      usage=dict(USAGE), stop="end_turn")
    decide = Script("claude-haiku-5-5", ["NOTHING", empty, GOOD])
    e = engine(decide)
    heard(e, 0.0)
    assert typed(e, 10.0).card["text"] == GOOD_TEXT
    again = decide.requests[-1]["messages"]
    assert [m["role"] for m in again] == ["user", "assistant", "user"]
    assert "[familiar: You did not answer." in text_of(again[-1]) and ASK in text_of(again[-1])
    assert [m["role"] for m in e.messages] == ["user", "assistant", "user", "assistant"]
    assert "You did not answer" not in json.dumps(e.messages)            # the kept conversation is unchanged


def test_a_reply_that_ends_just_before_ai_in_is_still_held(tmp_path, monkeypatch):
    """Item 3: a request that ends while off, with ai_in before any tick takes it: held, and a notice instead."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 3600.0)                    # no tick collects it
    slow = Slow([GOOD], 0.2)

    async def go() -> None:
        hub = server.Hub(None, scripted(slow))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, _ = await open_session(client)
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": ASK})
            await next_of(ws, "listener", seen, state="thinking")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", seen, kind="ai_out")
            await asyncio.sleep(0.4)                                      # it ends now, off the record
            await ws.send_json({"type": "ai_in"})
            done = await next_of(ws, "listener", seen, state="done")
            card = await next_of(ws, "card", seen)
            assert (done["outcome"], done["held"]) == ("held", "off_record")
            assert (card["kind"], card["text"]) == ("notice", protocol.no_answer(ASK, "off_record"))
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
    asyncio.run(go())
    assert [c["kind"] for c in rows(tmp_path, "cards.jsonl")] == ["notice"]


def test_lines_still_waiting_at_stop_are_told_so(tmp_path, monkeypatch):
    """Item 5: a typed line no request took before the stop gets a notice, reason stopped."""
    e = engine(Slow(["NOTHING", GOOD], 0.3))
    li = fl.SessionListener(e)

    async def go():
        e.heard(0.0, 50.0, "a line", 0.0)
        e.poll(0.0)
        await asyncio.sleep(0)
        e.say(ASK)
        e.say("and this?")
        return await li.finish()
    out = asyncio.run(go())
    last = out[-1]
    assert (last.typed, last.reason, last.request) == ((ASK, "and this?"), "stopped", None) and e.says == []
    assert protocol.no_answer("and this?", "stopped", 1) == ('No answer to "and this?" and 1 earlier line: the '
                                                             'session was ending. Type it again to ask again.')


def test_an_untyped_composer_is_bounded_without_research(monkeypatch):
    """Item 6: with no research the composer of an untyped request is closed at the deciding bound."""
    monkeypatch.setattr(fl, "WAIT_PAST_S", 0.05)
    e = engine(Script("claude-haiku-5-5", ['{"kind": "say", "text": "a draft"}']),
               Slow(['{"kind": "say", "text": "late"}'], 0.5, "claude-opus-5-5"), rules=fl.Rules(decide_within=0.2))
    t0 = time.monotonic()
    reply = heard(e, 0.0)
    assert time.monotonic() - t0 < 0.45 and reply.held == "late" and reply.proposal is None


# --- a typed line that needs looking up (R1 on Atlas, Dec 1: "Search the web: ..." was answered with no search) -----

LOOKUP = '{"kind": "research", "text": "Harbor conference news this week"}'


def test_a_typed_line_that_needs_looking_up_goes_to_the_composer(tmp_path):
    r = research(tmp_path)
    assert '"kind": "research"' in r.decide_note(True)["content"] and '"research"' not in r.decide_note()["content"]
    decide, compose = Script("claude-haiku-5-5", [LOOKUP]), Script("claude-opus-5-5", [GOOD])
    e = engine(decide, compose, research=r)
    e.set_mode("talk")                                                   # in any mode
    reply = typed(e, 0.0, "Search the web: what was announced this week?")
    assert reply.card == {"kind": "answer", "text": GOOD_TEXT} and reply.unshown == ()
    assert [x["step"] for x in reply.rows] == ["decide", "compose"] and reply.shown == 1
    assert "tool_choice" not in compose.requests[0]                     # the composer may search
    assert "Harbor conference news" not in json.dumps(e.messages)  # the hand-off is not kept


def test_when_the_look_up_fails_the_deciding_model_answers_from_what_it_knows(tmp_path):
    decide = Script("claude-haiku-5-5", [LOOKUP, GOOD])
    e = engine(decide, Script("claude-opus-5-5", [NETWORK]), research=research(tmp_path))
    reply = typed(e)
    assert reply.card == {"kind": "answer", "text": GOOD_TEXT} and why(reply) == [("compose", "error")]
    again = decide.requests[1]
    assert again["tool_choice"] == {"type": "none"} and "could not be looked up" in text_of(again["messages"][-2])
    assert [m["role"] for m in again["messages"]] == ["user", "system", "system", "assistant", "user", "system"]
    decide = Script("claude-haiku-5-5", [LOOKUP, LOOKUP])               # asked to answer, it asks to look up again
    (tmp_path / "again").mkdir()
    reply = typed(engine(decide, Script("claude-opus-5-5", [NETWORK]), research=research(tmp_path / "again")))
    assert (reply.card, reply.reason) == (None, "network") and reply.typed == (ASK,)   # (W9) the look-up's reason
    assert why(reply) == [("decide", "replaced"), ("compose", "error"), ("again", "unknown_kind")]  # the hand-over too


# --- W9 Review (Dec 1, 3:37 AM): W8-1 to W8-3, each failing before its fix --------------------------------------------

def test_a_line_typed_while_the_session_stops_is_told_so(tmp_path, monkeypatch):
    """W8-1: typed after `stop`, while the stop waits on the request in flight: a `stopped` notice, never silence."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def go() -> None:
        hub = server.Hub(None, scripted(Slow([GOOD, GOOD], 0.6)))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, _ = await open_session(client)
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": ASK})
            await next_of(ws, "listener", seen, state="thinking")
            await ws.send_json({"type": "stop"})
            await asyncio.sleep(0.15)
            await ws.send_json({"type": "say", "text": "and one more thing"})
            await next_of(ws, "stopped", seen)
    asyncio.run(go())
    cards = [(c["kind"], c["text"]) for c in rows(tmp_path, "cards.jsonl")]
    assert ("notice", protocol.no_answer("and one more thing", "stopped")) in cards
    assert ("answer", GOOD_TEXT) in cards                               # the line before it is still answered


def test_lines_typed_while_off_and_never_asked_are_owed_at_stop(tmp_path, monkeypatch):
    """W8-1's corner: a stop while off, with nothing behind the held lines in the queue."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def go() -> None:
        hub = server.Hub(None, scripted(Script("claude-haiku-5-5", [GOOD])))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, _ = await open_session(client)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "say", "text": "typed while off"})
            await next_of(ws, "event", kind="say")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
    asyncio.run(go())
    meta = json.loads(next((tmp_path / "personal" / "sessions").glob("*/*/session.json")).read_text())
    assert meta["notices_owed"] == [{"typed": "typed while off", "earlier": 0, "reason": "stopped"}]
    assert rows(tmp_path, "cards.jsonl") == []                          # nothing is sent while off


def test_a_first_request_with_research_asks_again_in_its_one_user_turn(tmp_path):
    """W8-2: on a conversation's first request the tools' system message follows the typed turn."""
    empty = fl.Answer(True, text="", content=[{"type": "thinking", "thinking": "t", "signature": "s"}],
                      usage=dict(USAGE), stop="end_turn")
    decide = Script("claude-haiku-5-5", [empty, GOOD])
    e = engine(decide, Script("claude-opus-5-5", [NETWORK]), research=research(tmp_path))
    assert typed(e).card["text"] == GOOD_TEXT
    again = decide.requests[-1]["messages"]
    assert [m["role"] for m in again] == ["user", "system", "system"]
    assert ASK in text_of(again[0]) and "[familiar: You did not answer." in text_of(again[0])
    assert "You did not answer" not in json.dumps(e.messages)


def test_a_line_no_request_took_before_the_stop_is_held_stopped(tmp_path, monkeypatch):
    """W8-3: its `done` is `held` `stopped`, not `dropped`: no model replied."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def go() -> list[dict]:
        hub = server.Hub(None, scripted(Slow([GOOD, GOOD], 0.6)))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, _ = await open_session(client)
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": ASK})
            await next_of(ws, "listener", seen, state="thinking")
            await ws.send_json({"type": "say", "text": "waiting its turn"})
            await next_of(ws, "event", seen, kind="say", text="waiting its turn")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen
    seen = asyncio.run(go())
    done = [m for m in seen if m["type"] == "listener" and m["state"] == "done"]
    assert [(d["outcome"], d["held"], d["reason"]) for d in done] == [("card", None, None),
                                                                      ("held", "stopped", "stopped")]
    assert done[1]["card_id"] and done[1]["calls"] == []
    assert [c["kind"] for c in rows(tmp_path, "cards.jsonl")] == ["answer", "notice"]
