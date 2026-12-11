"""W12 Help: "app question" gets an answer about Familiar from its help text, and "feedback item" is logged for the
Captain (Atin, Wed Dec 2, 9:54 PM: "I should be able to say app question, and it should just be able to tell me
something right"). The lines below are what Whisper wrote for these phrases (docs/research/w12-help.md)."""
import asyncio
import datetime as dt
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, COMPOSE, DECIDE, Script
from test_w5_server import START, barrier, next_of, rows
from test_w8_answers import Slow, text_of

from familiar import cli, engines, protocol, server
from familiar import help as fhelp
from familiar import listener as fl
from hearth import canon as hcanon

HIS_LINE = ("Testing one, two, three, four. Oh, that's a feedback item. How can I log feedback items? App question. "
            "How can I log feedback items?")
HOW = '{"kind": "answer", "text": "Say \\"feedback item\\" and what you noticed. It is logged for the Captain."}'
HOW_TEXT = 'Say "feedback item" and what you noticed. It is logged for the Captain.'


# --- reading a line ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, ask, item", [
    (HIS_LINE, "How can I log feedback items?", "Testing one, two, three, four."),
    ("Testing 1, 2, 3, 4, oh, that's a feedback item, how can I log feedback items, app question, how can I log "
     "feedback items.", "how can I log feedback items.", "Testing 1, 2, 3, 4"),
    ("App question. How can I log feedback items?", "How can I log feedback items?", None),
    ("App question, how do I go off the record?", "how do I go off the record?", None),
    ("How do I end a session? App question.", "How do I end a session?", None),
    ("Okay, app question. What does the countdown mean?", "What does the countdown mean?", None),
    ("Hey Familiar, app question: what does TECH show?", "what does TECH show?", None),
    ("I have an app question. How do I rest a card?", "How do I rest a card?", None),
    ("At question, what does the tech button show?", "what does the tech button show?", None),
    ("How do I end a session? Ask question.", "How do I end a session?", None),
    ("App question.", "", None),
    ("App question - how do I end", "how do I end", None),
    ("Up question.", "", None),
    ("Feedback item. The countdown said ended for a talk that has not started.", None,
     "The countdown said ended for a talk that has not started."),
    ("Feedback item, the cards are too small to read from across the room.", None,
     "the cards are too small to read from across the room."),
    ("feedback item the cards are too small to read from across the room", None,
     "the cards are too small to read from across the room"),
    ("The photo never loaded for Marlow Prentice. Feedback item.", None, ""),     # it ends its line: it waits (below)
    ("The cards are too small, feedback item.", None, ""),
    ("That's a feedback item: the cards are too small.", None, "the cards are too small."),
    ("Oh, that's a feedback item.", None, ""),
    ("Feedback item.", None, ""),
    ("App question. Feedback item: the photo is wrong.", "", "the photo is wrong."),
    ("Okay, feedback item. The photo never loaded.", None, "The photo never loaded."),   # a filler is no words before
    ("So, app request. The cards are too small.", None, "The cards are too small."),
    ("The photo never loaded. Okay, feedback item. So the next slide ...", None,
     "The photo never loaded. the next slide ..."),
])
def test_what_whisper_wrote_is_read_as_his_words_to_the_app(line, ask, item):
    got = fhelp.read(line)
    assert (got.ask.words if got.ask else None, got.item.words if got.item else None) == (ask, item)


@pytest.mark.parametrize("line", [
    "How can I log feedback items?",                  # a question about items is an app question, never an item
    "How do you log feedback items in your tracker?",
    "We read every feedback item our users sent in.",
    "Is that a feedback item?",
    "Feedback item?",
    "The killer app question is who pays for it.",
    "The killer at question is who pays for it.",
    "That is a question for the App Store, not for us.",
    "A question. How can I log feedback items?",      # what Whisper writes for "app question" now and then: never
    "I have a question. What does the tech button show?",
    "A question, how do I go off the record?",
    "At question time we will take three.",            # a sound-alike counts only as its own punctuated label
    "Ask questions. Be curious.",
    "He said the app, question everything.",
    "I have an app question for the speaker.",
    "Well, that's a feedback item for the vendor.",
    "feedback: the cards are too small",              # spoken, "feedback:" is not a key; typed, it is (below)
    "testing 1 2 3 4 oh that's a feedback item how can I log feedback items app question how can I log feedback items",
])
def test_said_by_chance_it_is_the_rooms(line):
    assert not fhelp.read(line).mine


def test_typed_feedback_colon_is_an_item():
    got = fhelp.read("feedback: the countdown is wrong", typed=True)
    assert got.item is not None and got.item.words == "the countdown is wrong" and got.ask is None


@pytest.mark.parametrize("line, words", [
    ("Mark that.", ""),
    ("Mark that: ask her about the vagus paper.", "ask her about the vagus paper."),
    ("Okay, mark that. Ask her about the vagus paper.", "Ask her about the vagus paper."),
    ("mark that ask her about the vagus paper", "ask her about the vagus paper"),
    ("Oh, mark that one.", ""),
    ("That's great, mark that.", ""),
    ("Mark that - the slide with the loop.", "the slide with the loop."),
    ("Mark that: now is the time to ask her.", "now is the time to ask her."),         # his words as he said them
    ("Mark that: one of the speakers said it is wrong.", "one of the speakers said it is wrong."),
    ("Mark that. So the next slide shows the results. And then more.", "So the next slide shows the results."),
    ("Mark that. Mark that again.", ""),
])
def test_mark_that(line, words):
    got = fhelp.read(line)
    assert got.mark is not None and got.mark.words == words and got.mine


@pytest.mark.parametrize("line", [
    "Mark, that's a great point.",
    "Did you mark that down in the notes?",
    "We should mark that date on the calendar.",
    "I'll mark that as done.",
    "Mark Thatcher is speaking next.",
    "Hey Mark that was a great talk.",
    "So Mark that is why we built it.",
    "Mark that is a great point.",
])
def test_mark_said_by_chance_is_the_rooms(line):
    assert not fhelp.read(line).mine


def test_mark_that_inside_his_other_words_is_theirs():
    got = fhelp.read("Feedback item: mark that is too easy to trigger.")
    assert got.mark is None and got.item.words == "mark that is too easy to trigger."
    got = fhelp.read("App question: mark that, what does it keep?")
    assert got.mark is None and got.ask.words == "mark that, what does it keep?"
    got = fhelp.read("Mark that: ask her about the vagus paper. App question.")
    assert got.mark.words == "ask her about the vagus paper." and got.ask.words == ""   # never the mark's words


def test_the_mark_card():
    assert fhelp.marked("ask her about the vagus paper", "2026-12-04T15:42:10.000-08:00") == (
        "Marked 3:42 PM: ask her about the vagus paper")
    assert fhelp.marked("", "2026-12-04T09:05:00-08:00") == "Marked 9:05 AM"
    assert len(fhelp.marked("word " * 60, "2026-12-04T09:05:00-08:00").split()) < protocol.CARD_MAX_WORDS


# --- one session's desk ------------------------------------------------------------------------------------------

def heard(desk: fhelp.Desk, text: str, t: float, n: int) -> tuple[list, bool]:
    """A final line said at `t` (and heard then: the two clocks agree here)."""
    return desk.heard(text, f"t{n}", f"2026-12-04T10:00:{n:02d}.000-08:00", t, t)[:2]


def typed(desk: fhelp.Desk, text: str, t: float, line_id: str) -> tuple[list, bool]:
    return desk.typed(text, line_id, "2026-12-04T10:00:00.000-08:00", t, t)[:2]


def test_a_key_said_alone_takes_the_next_line_said_and_typed_alone_the_next_typed():
    desk = fhelp.Desk()
    assert heard(desk, "App question.", 0.0, 1) == ([], True)
    out, mine = heard(desk, "How do I end a session?", 3.0, 2)
    assert mine and out == [fhelp.Ask("How do I end a session?", "App question. How do I end a session?", False)]
    assert heard(desk, "Feedback item.", 10.0, 3) == ([], True)
    assert typed(desk, "what do you make of her talk?", 11.0, "e1") == ([], False)   # his line to the agent, still
    note, = heard(desk, "The photo never loads.", 12.0, 4)[0]
    assert note.words == "The photo never loads." and note.typed is False
    assert [x["text"] for x in note.lines] == ["Feedback item.", "The photo never loads."]
    assert [x["id"] for x in note.before] == ["t1", "t2"]            # the lines just before, oldest first
    assert typed(desk, "feedback item", 20.0, "e2") == ([], True)
    assert heard(desk, "And the next speaker is Marlow.", 21.0, 5) == ([], False)   # the room never fills his
    note, = typed(desk, "the cards are small", 22.0, "e3")[0]
    assert note.typed and [x["id"] for x in note.lines] == ["e2", "e3"]


def test_his_line_split_where_whisper_pauses():
    desk = fhelp.Desk()
    heard(desk, "Testing one, two, three, four.", 0.0, 1)
    out, mine = heard(desk, "Oh, that's a feedback item. How can I log feedback items?", 2.0, 2)
    assert mine and [n.words for n in out] == ["Testing one, two, three, four."]
    out, mine = heard(desk, "App question. How can I log feedback items?", 4.0, 3)
    assert mine and out == [fhelp.Ask("How can I log feedback items?", "App question. How can I log feedback items?",
                                      False)]
    desk = fhelp.Desk()                                # the question first, then the key, then the question again
    assert heard(desk, "How can I log feedback items?", 0.0, 1) == ([], False)
    ask, = heard(desk, "App question.", 2.0, 2)[0]
    assert ask.question == "How can I log feedback items?"
    assert heard(desk, "How can I log feedback items?", 4.0, 3) == ([], True)      # said again: his, not the room's
    assert heard(desk, "How can I log feedback items?", 30.0, 4) == ([], False)    # much later: the room's
    desk = fhelp.Desk()
    heard(desk, "How can I log feedback items?", 0.0, 1)
    heard(desk, "App question.", 2.0, 2)
    assert heard(desk, "How can I lock feedback items?", 4.0, 3) == ([], False)    # not the same words: the room's


def test_a_feedback_item_about_the_question_he_just_asked():
    desk = fhelp.Desk()
    heard(desk, "App question. How do I change the voice?", 0.0, 1)
    note, = heard(desk, "That's a feedback item.", 5.0, 2)[0]
    assert note.words == "How do I change the voice?" and [x["id"] for x in note.lines] == ["t1", "t2"]
    assert heard(desk, "App question.", 6.0, 3) == ([], True)        # never asks his own question twice: it waits
    desk = fhelp.Desk()
    heard(desk, "App question.", 0.0, 1)
    heard(desk, "How do I change the voice?", 2.0, 2)
    note, = heard(desk, "That's a feedback item, it should have one.", 5.0, 3)[0]
    assert note.words == "How do I change the voice?"
    desk = fhelp.Desk()
    note, = heard(desk, "That's a feedback item, it should have one.", 5.0, 1)[0]
    assert note.words == "it should have one."                      # nothing before it: the words after


def test_an_app_question_alone_takes_the_question_just_before_it():
    desk = fhelp.Desk()
    heard(desk, "How do I go off the record?", 0.0, 1)
    out, mine = heard(desk, "App question.", 4.0, 2)
    assert mine and out == [fhelp.Ask("How do I go off the record?", "How do I go off the record? App question.",
                                      False)]
    desk = fhelp.Desk()
    heard(desk, "How do I go off the record?", 0.0, 1)
    assert heard(desk, "App question.", 4.0 + fhelp.ASK_BACK_S, 2) == ([], True)   # too long ago: it waits


def test_a_wait_ends_as_it_is():
    desk = fhelp.Desk()
    heard(desk, "The countdown says ended for Saturday.", 0.0, 1)
    heard(desk, "Feedback item.", 5.0, 2)
    assert desk.due(10.0, 60.0)[0] == []
    note, = desk.due(5.0 + fhelp.WAIT_S, 60.0)[0]
    assert note.words == "The countdown says ended for Saturday." and note.before == ()
    heard(desk, "App question.", 40.0, 3)
    assert desk.due(40.0 + fhelp.WAIT_S, 40.0 + fhelp.WAIT_S)[0] == []          # its audio not all in yet
    assert desk.due(40.0 + fhelp.WAIT_S, 80.0)[0] == [fhelp.Alone("App question.")]
    heard(desk, "App question.", 60.0, 4)
    out, _ = heard(desk, "Feedback item: the cards are small.", 61.0, 5)     # a key of its own ends the wait
    assert out[0] == fhelp.Alone("App question.") and out[1].words == "the cards are small."


def test_that_is_a_feedback_item_looks_back_and_the_room_goes_on():
    desk = fhelp.Desk()
    assert heard(desk, "The photo never loaded.", 0.0, 1) == ([], False)
    out, mine = heard(desk, "Oh, that's a feedback item.", 2.0, 2)
    note, = out
    assert mine and note.words == "The photo never loaded." and [x["id"] for x in note.lines] == ["t1", "t2"]
    assert heard(desk, "Anyway, back to the talk.", 3.0, 3) == ([], False)


def test_before_is_three_lines_from_the_last_two_minutes():
    desk = fhelp.Desk()
    for n, t in enumerate((0.0, 100.0, 130.0, 140.0, 150.0), 1):
        heard(desk, f"line {n}", t, n)
    note, = heard(desk, "Feedback item: the cards.", 240.0, 6)[0]
    assert [x["text"] for x in note.before] == ["line 3", "line 4", "line 5"]
    note, = heard(desk, "Feedback item: again.", 500.0, 7)[0]
    assert note.before == ()


def test_a_mark_keeps_the_90_seconds_before_it():
    desk = fhelp.Desk()
    for n, t in enumerate((0.0, 50.0, 100.0, 130.0), 1):
        heard(desk, f"line {n}", t, n)
    mark, = heard(desk, "Mark that: ask her about the vagus paper.", 140.0, 5)[0]
    assert mark.words == "ask her about the vagus paper." and not mark.typed
    assert [x["id"] for x in mark.before] == ["t2", "t3", "t4"] and mark.line["id"] == "t5"
    assert "t" not in mark.line and all("t" not in x and "mine" not in x for x in mark.before)
    assert heard(desk, "And she said the vagus nerve was the key.", 141.0, 6) == ([], False)   # the room's, still
    mark, = typed(desk, "mark that", 150.0, "e4")[0]
    assert mark.typed and mark.words == "" and [x["id"] for x in mark.before] == ["t3", "t4", "t5", "t6"]


# --- the answer ------------------------------------------------------------------------------------------------------

def engine(decide, compose=None, **kw) -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                     compose_for="proposals", **kw)


def asked(e: fl.Engine, question: str = "How can I log feedback items?") -> list:
    async def go():
        e.help(fhelp.Ask(question, HIS_LINE, False))
        e.poll(0.0)
        return await e.drain()
    return asyncio.run(go())


def test_opus_answers_from_the_help_alone_in_a_request_of_its_own():
    decide, compose = Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [HOW])
    e = engine(decide, compose)
    started, reply = asked(e)
    assert started.trigger == protocol.HELP and reply.key == started.key
    assert reply.card == {"kind": "help", "text": HOW_TEXT} and reply.shown == 0
    assert reply.typed == ("How can I log feedback items?",)               # owed a notice should it be held
    assert (reply.request["model"], reply.request["trigger"], reply.request["step"]) == (
        "claude-opus-5-5", "help", "help")
    assert not decide.requests and e.messages == []                       # the room's conversation never sees it
    request, = compose.requests
    assert request["system"][0]["text"] == CANON                           # the canon, verbatim, as ever
    frame, ask = request["messages"][0]["content"]
    assert fhelp.help_text().strip() in frame["text"] and frame["cache_control"]["ttl"] == "1h"
    assert HIS_LINE in ask["text"] and '"How can I log feedback items?"' in ask["text"]
    assert "NOTHING" in frame["text"] and "never guess" in frame["text"]


def test_without_a_composer_the_deciding_model_answers():
    decide = Script("claude-haiku-5-5", [HOW])
    _, reply = asked(engine(decide))
    assert reply.card["text"] == HOW_TEXT and reply.request["model"] == "claude-haiku-5-5"


@pytest.mark.parametrize("answer, reason", [("NOTHING", "nothing"), ("", "empty"), ('{"kind": "answer"}', "no_text")])
def test_no_answer_says_why_and_keeps_the_reply(answer, reason):
    compose = Script("claude-opus-5-5", [answer])
    _, reply = asked(engine(Script("claude-haiku-5-5", []), compose))
    assert reply.card is None and reply.typed == ("How can I log feedback items?",) and reply.reason == reason
    assert [(m["step"], m["reason"]) for m in reply.unshown] == [("help", reason)]


def test_an_over_long_answer_is_shortened_and_a_failure_tried_once_more():
    long = json.dumps({"kind": "answer", "text": "Say feedback item. " * 15})
    _, reply = asked(engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [long])))
    assert len(reply.card["text"].split()) < protocol.CARD_MAX_WORDS and reply.unshown[0]["reason"] == "too_long"
    flaky = Script("claude-opus-5-5", [fl.Answer(False, reason="network"), HOW])
    _, reply = asked(engine(Script("claude-haiku-5-5", []), flaky))
    assert reply.card["text"] == HOW_TEXT and len(flaky.requests) == 2
    down = Script("claude-opus-5-5", [fl.Answer(False, reason="network")] * 2)
    _, reply = asked(engine(Script("claude-haiku-5-5", []), down))
    assert (reply.card, reply.error, reply.reason, reply.typed) == (None, "network", "network",
                                                                    ("How can I log feedback items?",))


def test_given_up_on_going_off_it_is_asked_again_once_back():
    off = Script("claude-opus-5-5", [fl.Answer(False, reason="ai_out")])
    e = engine(Script("claude-haiku-5-5", []), off)
    _, reply = asked(e)
    assert (reply.held, reply.typed) == ("off_record", ()) and [a.question for a in e.asks] == [
        "How can I log feedback items?"]


def test_it_never_waits_behind_the_rooms_request():
    slow, compose = Slow([], 0.4), Script("claude-opus-5-5", [HOW])
    e = engine(slow, compose)

    async def go():
        e.heard(0.0, 50.0, "a long stretch of the room", 0.0)
        e.poll(0.0)                                       # the room's request: 0.4 s
        e.help(fhelp.Ask("How do I end?", "App question: how do I end?", True))
        e.poll(0.1)
        await asyncio.wait_for(asyncio.shield(e.help_task), 0.3)          # done while the room's still runs
        assert e.busy
        return await e.drain()
    out = asyncio.run(go())
    assert [m.trigger for m in out if isinstance(m, engines.Started)] == ["pause", "help"] or \
           [m.trigger for m in out if isinstance(m, engines.Started)] == ["interval", "help"]
    assert any(isinstance(m, engines.Reply) and m.card and m.card["kind"] == "help" for m in out)


def test_the_notice_for_an_app_question():
    assert protocol.no_answer("how do I change the voice", "nothing", help=True) == (
        'No answer to app question "how do I change the voice": the help does not cover it. Say "feedback item" '
        "with it to ask the Captain.")
    assert protocol.no_answer("how do I end", "late", help=True) == (
        'No answer to app question "how do I end": it took too long. Ask it again.')
    assert len(fhelp.noted("word " * 60).split()) < protocol.CARD_MAX_WORDS


# --- the server ----------------------------------------------------------------------------------------------------

def scripted(decide, compose=None):
    def make(info):
        return fl.SessionListener(engine(decide, compose))
    return make


def run(tmp_path, monkeypatch, factory, scenario) -> None:
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def go() -> None:
        hub = server.Hub(None, factory)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(hub, client)
    asyncio.run(go())


async def spoken(hub, sid: str, text: str, at: float) -> None:
    await hub.live[sid].emit_line({"text": text, "audio_start": at, "audio_end": at + 3.0, "final": True})


def test_his_line_tonight_is_answered_and_logged(tmp_path, monkeypatch, capsys):
    decide, compose = Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [HOW, HOW])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await spoken(hub, sid, HIS_LINE, 0.0)
        thinking = await next_of(ws, "listener", seen, state="thinking")
        done = await next_of(ws, "listener", seen, state="done", id=thinking["id"])
        assert (thinking["trigger"], done["outcome"]) == ("help", "card")
        cards = [m for m in seen if m["type"] == "card"]
        assert [(c["kind"], c["text"]) for c in cards] == [
            ("feedback", "Noted for the Captain: Testing one, two, three, four."), ("help", HOW_TEXT)]
        assert done["card_id"] == cards[1]["id"]
        await ws.send_json({"type": "say", "text": "app question how do I end a session"})        # typed
        done = await next_of(ws, "listener", seen, state="done")
        event = next(m for m in seen if m["type"] == "event" and m["kind"] == "say")
        assert event["to"] == "app" and done["outcome"] == "card"
        await ws.send_json({"type": "react", "id": cards[1]["id"], "verdict": "like"})   # rated: kept, not the agent's
        await next_of(ws, "event", seen, kind="react")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, compose), scenario)
    assert not decide.requests                            # the room's listener never had his words to the app
    item, = rows(tmp_path, "feedback.jsonl")
    assert (item["source"], item["text"]) == ("spoken", "Testing one, two, three, four.")
    assert [x["text"] for x in item["lines"]] == [HIS_LINE] and item["lines"][0]["id"] == "t1"
    assert [(r["trigger"], r["step"], r["card_id"]) for r in rows(tmp_path, "requests.jsonl")] == [
        ("help", "help", "c2"), ("help", "help", "c3")]
    asks = [text_of(r["messages"][0]) for r in compose.requests]
    assert '"How can I log feedback items?"' in asks[0] and '"how do I end a session"' in asks[1]
    err = capsys.readouterr().err
    assert "Testing one" not in err and "how do I end" not in err and HOW_TEXT not in err   # words only on disk


def test_no_answer_is_a_notice_and_a_feedback_item_needs_no_model(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question: how do I change the voice?"})
        notice = await next_of(ws, "card", seen, kind="notice")
        assert notice["text"] == protocol.no_answer("how do I change the voice?", "unavailable", help=True)
        await ws.send_json({"type": "say", "text": "feedback: there is no way to change the voice"})
        noted = await next_of(ws, "card", seen, kind="feedback")
        assert noted["text"] == "Noted for the Captain: there is no way to change the voice"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, None, scenario)          # --listener off: nothing to ask, items still logged
    item, = rows(tmp_path, "feedback.jsonl")
    assert (item["source"], item["lines"][0]["source"], item["lines"][0]["id"]) == ("typed", "typed", "e3")


def test_the_help_does_not_cover_it(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question: how do I change the voice?"})
        done = await next_of(ws, "listener", seen, state="done")
        notice = next(m for m in seen if m["type"] == "card")
        assert (done["outcome"], done["reason"], done["card_id"]) == ("pass", "nothing", notice["id"])
        assert notice["text"].startswith('No answer to app question "how do I change the voice?": the help does not')
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", ["NOTHING"])),
        scenario)
    assert [(u["trigger"], u["step"], u["reason"]) for u in rows(tmp_path, "unshown.jsonl")] == [
        ("help", "help", "nothing")]


def test_off_the_record_it_all_waits_until_he_is_back(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [HOW])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "ai_out"})
        await ws.send_json({"type": "say", "text": "App question: how do I end?"})
        await ws.send_json({"type": "say", "text": "Feedback item: the stripes are great"})
        await barrier(ws, seen)
        await asyncio.sleep(0.1)
        assert not compose.requests and not [m for m in seen if m["type"] in ("card", "listener")]
        await ws.send_json({"type": "ai_in"})
        await next_of(ws, "card", seen, kind="feedback")
        await next_of(ws, "card", seen, kind="help")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), compose), scenario)
    assert len(rows(tmp_path, "feedback.jsonl")) == 1


def test_an_app_question_said_alone_waits_then_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(fhelp, "WAIT_S", 0.2)

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        hub.live[sid].next_sample = 16000 * 60             # the audio after it has come in (no audio sent here)
        await spoken(hub, sid, "App question.", 0.0)
        notice = await next_of(ws, "card", kind="notice")
        assert notice["text"] == fhelp.ALONE_TEXT
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [])), scenario)


def test_an_answer_that_comes_while_off_is_owed_a_notice(tmp_path, monkeypatch):
    slow = Slow([HOW], 0.3, model="claude-opus-5-5")

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "App question: how do I end?"})
        await next_of(ws, "listener", seen, state="thinking", trigger="help")
        await ws.send_json({"type": "ai_out"})
        done = await next_of(ws, "listener", seen, state="done")
        assert (done["outcome"], done["held"]) == ("held", "off_record")
        await ws.send_json({"type": "ai_in"})
        notice = await next_of(ws, "card", seen, kind="notice")
        assert notice["text"] == protocol.no_answer("how do I end?", "off_record", help=True)
        await ws.send_json({"type": "react", "id": notice["id"], "verdict": "dislike"})   # rated: not the agent's
        await next_of(ws, "event", seen, kind="react")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    decide = Script("claude-haiku-5-5", [])
    run(tmp_path, monkeypatch, scripted(decide, slow), scenario)
    assert not decide.requests
    assert server.app_card({"kind": "notice", "text": protocol.no_answer("how do I end?", "late", help=True)})
    assert server.app_card({"kind": "help", "text": "x"}) and server.app_card({"kind": "feedback", "text": "x"})
    assert not server.app_card({"kind": "notice", "text": protocol.no_answer("Thoughts on that story?", "late")})
    assert not server.app_card(None)


def test_the_words_just_before_a_pause_may_be_the_question(tmp_path, monkeypatch):
    compose = Script("claude-opus-5-5", [HOW])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await spoken(hub, sid, "App question.", 0.0)
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", seen, kind="ai_out")
        await spoken(hub, sid, "How do I end a session?", 2.0)           # the tail, transcribed after the pause
        await asyncio.sleep(0.1)
        assert not compose.requests
        await ws.send_json({"type": "ai_in"})
        card = await next_of(ws, "card", seen, kind="help")
        assert card["text"] == HOW_TEXT
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    decide = Script("claude-haiku-5-5", [])
    run(tmp_path, monkeypatch, scripted(decide, compose), scenario)
    assert '"How do I end a session?"' in text_of(compose.requests[0]["messages"][0]) and not decide.requests


def test_each_typed_line_keeps_its_own_id(tmp_path, monkeypatch):
    holder: dict = {}

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": "feedback item"})
        first = await next_of(ws, "event", seen, kind="say")
        await ws.send_json({"type": "say", "text": "Feedback item: the cards are small."})
        await next_of(ws, "card", seen, kind="feedback")
        await next_of(ws, "card", seen, kind="feedback")
        assert first["to"] == "app"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        holder["first"] = first["id"]

    run(tmp_path, monkeypatch, None, scenario)
    alone, small = rows(tmp_path, "feedback.jsonl")
    assert (alone["text"], [x["id"] for x in alone["lines"]]) == ("", [holder["first"]])
    assert small["text"] == "the cards are small." and small["lines"][0]["id"] != holder["first"]


def test_a_mark_is_kept_and_shown_and_never_the_rooms(tmp_path, monkeypatch, capsys):
    decide = Script("claude-haiku-5-5", [])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await spoken(hub, sid, "She just said the vagus nerve is a second brain.", 0.0)
        await spoken(hub, sid, "Okay, mark that. Ask her about the vagus paper.", 4.0)
        card = await next_of(ws, "card", seen, kind="mark")
        assert card["text"].startswith("Marked ") and card["text"].endswith(" PM: Ask her about the vagus paper.") \
            or card["text"].endswith(" AM: Ask her about the vagus paper.")
        await ws.send_json({"type": "ai_out"})
        await ws.send_json({"type": "say", "text": "mark that"})
        await barrier(ws, seen)
        assert len([m for m in seen if m["type"] == "card"]) == 1        # off: kept at once, its card later
        assert len(rows(tmp_path, "marks.jsonl")) == 2
        await ws.send_json({"type": "ai_in"})
        held = await next_of(ws, "card", seen, kind="mark")
        assert held["text"].startswith("Marked ") and ":" not in held["text"].split("M", 2)[-1]
        await ws.send_json({"type": "react", "id": card["id"], "verdict": "like"})
        await next_of(ws, "event", seen, kind="react")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, Script("claude-opus-5-5", [])), scenario)
    spoken_mark, typed_mark = rows(tmp_path, "marks.jsonl")
    assert (spoken_mark["source"], spoken_mark["text"]) == ("spoken", "Ask her about the vagus paper.")
    assert [x["text"] for x in spoken_mark["before"]] == ["She just said the vagus nerve is a second brain."]
    assert spoken_mark["said"] == 7.0 and spoken_mark["line"]["id"] == "t2"   # when said: its line's audio_end
    assert (typed_mark["source"], typed_mark["text"], typed_mark["line"]["source"]) == ("typed", "", "typed")
    assert "vagus" not in capsys.readouterr().err                       # his words only on disk


def test_a_mark_made_while_off_survives_a_restart_once(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await ws.send_json({"type": "ai_out"})
        await ws.send_json({"type": "say", "text": "mark that: the booth by the stairs"})
        await barrier(ws, seen)
        live = hub.live.pop(sid)                                         # the server goes away while he is off
        for task in (*live.tasks, live.lis_task):
            if task is not None:
                task.cancel()
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid})
        await next_of(back, "resumed")
        await back.send_json({"type": "ai_in"})
        card = await next_of(back, "card", kind="mark")
        assert card["text"].endswith(": the booth by the stairs")
        await back.send_json({"type": "stop"})
        await next_of(back, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [])), scenario)
    mark, = rows(tmp_path, "marks.jsonl")
    assert mark["text"] == "the booth by the stairs" and mark["source"] == "typed"


class Events:
    def __init__(self, events: list[dict]):
        self.events = events

    def rows(self, name: str) -> list[dict]:
        return self.events


def test_lines_to_the_app_a_stop_settled_are_not_done_again():
    say = {"kind": "say", "text": "feedback: the cards", "to": "app", "id": "e3"}
    assert server.held_says(Events([{"kind": "ai_out"}, say])) == []                      # never the agent's
    assert server.held_says(Events([{"kind": "ai_out"}, say]), server.APP) == [say]       # a restart: done once back
    assert server.held_says(Events([{"kind": "ai_out"}, say, {"kind": "stopped", "reason": "grace"}]),
                            server.APP) == []                                            # the stop logged it


# --- familiar feedback ---------------------------------------------------------------------------------------------

def write_items(home, realm: str, day: str, sid: str, items: list[dict]) -> None:
    d = home / realm / "sessions" / day / sid
    d.mkdir(parents=True)
    (d / "feedback.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))


def test_familiar_feedback_lists_every_item_newest_first(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    line = {"id": "t4", "at": "2026-12-04T10:12:05.000-08:00", "text": "Feedback item: the photo.", "source": "spoken"}
    write_items(tmp_path, "personal", "2026-12-04", "20261204-100000-aaaaaa", [
        {"at": "2026-12-04T10:12:05.100-08:00", "source": "spoken", "text": "the photo.", "lines": [line],
         "before": [{"id": "t3", "at": "2026-12-04T10:11:50.000-08:00", "text": "Marlow is on at eleven."}]}])
    write_items(tmp_path, "personal", "2026-12-05", "20261205-090000-bbbbbb", [
        {"at": "2026-12-05T09:01:00.000-08:00", "source": "typed", "text": "cards too small", "lines": [],
         "before": []}])
    write_items(tmp_path, "company", "2026-12-03", "20261203-090000-cccccc", [
        {"at": "2026-12-03T09:00:00.000-08:00", "source": "typed", "text": "old one", "lines": [], "before": []}])
    assert cli.main(["feedback"]) == 0
    out = capsys.readouterr().out
    assert out.index("cards too small") < out.index("the photo.") < out.index("old one")
    assert "3 feedback items" in out and "Marlow is on at eleven." in out and "Fri Dec 4, 10:12:05 AM" in out
    assert cli.main(["feedback", "--since", "2026-12-04", "--json"]) == 0
    got = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(g["text"], g["realm"], g["session_id"]) for g in got] == [
        ("cards too small", "personal", "20261205-090000-bbbbbb"), ("the photo.", "personal",
                                                                    "20261204-100000-aaaaaa")]
    assert cli.main(["feedback", "--since", "2026-12-05T09:01:00-08:00", "--json"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    with pytest.raises(SystemExit):
        cli.main(["feedback", "--since", "Friday"])


def test_familiar_marks_lists_them_with_the_lines_just_after(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    t = [{"id": f"t{n}", "emitted_at": f"2026-12-04T15:42:{s:02d}.000-08:00", "text": text, "final": True}
         for n, (s, text) in enumerate([(0, "She said the vagus nerve is a second brain."), (5, "Mark that."),
                                        (9, "And that it learns."), (20, "Then lunch.")], 1)]
    d = tmp_path / "personal" / "sessions" / "2026-12-04" / "20261204-150000-dddddd"
    write_items(tmp_path, "personal", "2026-12-03", "20261203-090000-eeeeee", [])
    d.mkdir(parents=True)
    (d / "transcript.jsonl").write_text("".join(json.dumps(x) + "\n" for x in t))
    (d / "marks.jsonl").write_text(json.dumps({
        "at": t[1]["emitted_at"], "source": "spoken", "text": "", "line": {**t[1], "source": "spoken"},
        "before": [{"id": "t1", "at": t[0]["emitted_at"], "text": t[0]["text"], "source": "spoken"}]}) + "\n")
    assert cli.main(["marks"]) == 0
    out = capsys.readouterr().out
    assert "1 mark under" in out and "Fri Dec 4, 3:42:05 PM" in out and "(no words with it)" in out
    assert out.index("before [") < out.index("said [") < out.index("after [") and "Then lunch." in out
    assert cli.main(["marks", "--json"]) == 0
    got, = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [a["text"] for a in got["after"]] == ["And that it learns.", "Then lunch."]
    assert got["session_id"] == "20261204-150000-dddddd"
    assert cli.main(["marks", "--since", "2026-12-05"]) == 0 and "No marks" in capsys.readouterr().out


def test_no_items_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    assert cli.main(["feedback"]) == 0
    assert "No feedback items" in capsys.readouterr().out


# --- the cross-family review at c967b46 (Astra, Fable): each blocker, reproduced, then held ------------------------

ROOM_LINE = "and the results were significant across all three cohorts."


def test_b1_a_typed_line_is_never_swallowed_as_a_repeat():
    for first, second in (("How do I turn it off?", "How do I turn it on?"),
                          ("How do I pause recording?", "How do I stop recording?"),
                          ("How do I change the voice?", "How do I change the volume?"),
                          ("How do I end a session?", "how do I end a session")):
        desk = fhelp.Desk()
        typed(desk, f"App question: {first}", 0.0, "e1")
        assert typed(desk, second, 3.0, "e2") == ([], False)      # to the agent, who owes it an answer (w8)
    desk = fhelp.Desk()
    heard(desk, "App question: how do I end a session?", 0.0, 1)
    assert typed(desk, "how do I end a session", 3.0, "e1") == ([], False)


def test_b1_a_typed_retry_after_a_spoken_question_is_answered(tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", ['{"kind": "answer", "text": "Tap End."}'] * 3)

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await spoken(hub, sid, "App question: how do I end a session?", 0.0)
        await next_of(ws, "card", seen, kind="help")
        await ws.send_json({"type": "say", "text": "how do I end a session"})
        card = await next_of(ws, "card", seen, kind="answer")
        assert card["text"] == "Tap End."
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, Script("claude-opus-5-5", [HOW] * 3)), scenario)


def test_b2_a_key_that_ends_its_line_waits_for_his_words():
    desk = fhelp.Desk()
    assert heard(desk, f"{ROOM_LINE} Feedback item.", 0.0, 1) == ([], True)
    note, = heard(desk, "The countdown is wrong for Saturday.", 6.0, 2)[0]
    assert note.words == "The countdown is wrong for Saturday." and [x["id"] for x in note.lines] == ["t1", "t2"]
    desk = fhelp.Desk()
    heard(desk, f"{ROOM_LINE} App question.", 0.0, 1)
    ask, = heard(desk, "How do I end a session?", 6.0, 2)[0]
    assert ask.question == "How do I end a session?"
    desk = fhelp.Desk()                                  # nothing of his comes: the words before it, as said
    heard(desk, "The photo never loaded for Marlow Prentice. Feedback item.", 0.0, 1)
    note, = desk.due(fhelp.WAIT_S, 60.0)[0]
    assert note.words == "The photo never loaded for Marlow Prentice." and [x["id"] for x in note.lines] == ["t1"]
    desk = fhelp.Desk()
    heard(desk, f"{ROOM_LINE} App question.", 0.0, 1)
    ask, = desk.due(fhelp.WAIT_S, 60.0)[0]
    assert ask.question == "the results were significant across all three cohorts."


def test_b2_his_words_first_then_the_room_goes_on_in_the_line():
    after = "So the next slide shows the results across all cohorts."
    assert fhelp.read(f"How do I end a session? App question. {after}").ask.words == "How do I end a session?"
    assert fhelp.read(f"The photo never loaded for Marlow. Feedback item. {after}").item.words == (
        "The photo never loaded for Marlow. the next slide shows the results across all cohorts.")   # both kept
    assert fhelp.read(f"{ROOM_LINE} Feedback item. The countdown is wrong.").item.words == (
        "the results were significant across all three cohorts. The countdown is wrong.")
    assert fhelp.read(f"{after} App question. How do I end a session?").ask.words == "How do I end a session?"


def test_b2_a_typed_label_takes_what_he_typed_never_the_room():
    desk = fhelp.Desk()
    heard(desk, "Our new speaker built a neural interface.", 0.0, 1)
    typed(desk, "App question: how do I change the voice?", 2.0, "e1")
    note, = typed(desk, "That's a feedback item.", 4.0, "e2")[0]
    assert note.words == "how do I change the voice?" and [x["id"] for x in note.lines] == ["e1", "e2"]
    desk = fhelp.Desk()                                  # no room at all
    typed(desk, "App question: how do I change the voice?", 0.0, "e1")
    note, = typed(desk, "That's a feedback item.", 2.0, "e2")[0]
    assert note.words == "how do I change the voice?"
    desk = fhelp.Desk()                                  # a typed key alone that runs out: never a later line
    typed(desk, "feedback item", 0.0, "e1")
    heard(desk, "The speaker goes on about the second study.", 5.0, 1)
    note, = desk.due(21.0)[0]
    assert note.words == "" and [x["id"] for x in note.lines] == ["e1"]


def test_b2_three_lines_said_a_question_its_label_and_a_feedback_item():
    desk = fhelp.Desk()
    assert heard(desk, "How do I change the voice?", 0.0, 1) == ([], False)
    ask, = heard(desk, "App question.", 2.0, 2)[0]
    assert ask.question == "How do I change the voice?"
    note, = heard(desk, "That's a feedback item.", 5.0, 3)[0]
    assert note.words == "How do I change the voice?" and [x["id"] for x in note.lines] == ["t1", "t2", "t3"]


def said_at(desk: fhelp.Desk, text: str, said: float, delivered: float, n: int) -> tuple[list, bool, list]:
    return desk.heard(text, f"t{n}", "2026-12-04T10:00:00.000-08:00", said, delivered)


@pytest.mark.parametrize("delay", [0.0, 100.0])          # heard as said, or all at once 100 s late
def test_b3_what_goes_with_what_follows_when_it_was_said(delay):
    desk = fhelp.Desk()
    said_at(desk, "The photo never loads.", 0.0, 0.0 + delay, 1)
    assert said_at(desk, "Feedback item.", 2.0, 2.0 + delay * 1.0001, 2)[:2] == ([], True)
    out, mine, _ = said_at(desk, "So the next speaker is Marlow.", 37.0, 2.0 + delay * 1.0002 + 1, 3)
    note, = out                                          # said 35 s after the key: never its words
    assert not mine and note.words == "The photo never loads." and [x["id"] for x in note.lines] == ["t1", "t2"]
    desk = fhelp.Desk()
    for n, s in enumerate((0.0, 50.0), 1):
        said_at(desk, f"line {n}", s, 200.0, n)
    mark, = said_at(desk, "Mark that.", 100.0, 200.0, 3)[0]
    assert [x["id"] for x in mark.before] == ["t2"] and mark.said == 100.0


def test_b3_a_mark_keeps_when_it_was_said_and_the_lines_said_after_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    d = tmp_path / "personal" / "sessions" / "2026-12-04" / "20261204-150000-ffffff"
    d.mkdir(parents=True)
    late = "2026-12-04T16:10:00.000-08:00"                 # all transcribed at once, long after
    t = [{"id": f"t{n}", "emitted_at": late, "text": text, "audio_start": s - 3, "audio_end": s, "final": True}
         for n, (s, text) in enumerate([(100.0, "Mark that."), (120.0, "And that it learns."),
                                        (140.0, "Then lunch.")], 1)]
    (d / "transcript.jsonl").write_text("".join(json.dumps(x) + "\n" for x in t))
    (d / "marks.jsonl").write_text(json.dumps({
        "at": "2026-12-04T15:01:40.000-08:00", "said": 400.0, "audio": 100.0, "source": "spoken", "text": "",
        "line": {"id": "t1", "at": late, "text": "Mark that.", "source": "spoken"}, "before": []}) + "\n")
    assert cli.main(["marks", "--json"]) == 0
    got, = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [a["text"] for a in got["after"]] == ["And that it learns."]                  # 140 s is past 30 s


def room_said(requests: list[dict]) -> str:
    return " ".join(json.dumps(r["messages"], ensure_ascii=False) for r in requests)


async def requested(decide: Script, words: str, since: int = 0) -> None:
    """Until a room request made since the `since`-th carries `words` (the pause: 1.5 s after the line)."""
    for _ in range(100):
        if words in room_said(decide.requests[since:]):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"no room request carried {words!r}")


@pytest.mark.parametrize("lines, his", [
    (["How do I end a session?", "App question."], "How do I end a session?"),
    (["The countdown is wrong for Saturday.", "That's a feedback item."], "countdown is wrong"),
    (["The photo never loads for Marlow.", "Feedback item."], "photo never loads"),
    (["The cards are too small to read at arm's length.", "So that's an app request."], "too small to read"),
    (["The countdown says ended for Saturday.", "That's a bug report."], "ended for Saturday"),
])
def test_b4_a_line_his_label_claims_is_in_no_later_room_request(tmp_path, monkeypatch, lines, his):
    """The room hears each line at once (its pause comes on time), so a request may carry his line before the label
    after it comes; from the claim on, no request does: not the lines not yet sent, not the conversation so far."""
    monkeypatch.setattr(fhelp, "WAIT_S", 0.3)
    decide = Script("claude-haiku-5-5", [])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        await live.emit_line({"text": "The keynote opened with a long story about the lab.", "audio_start": 0.0,
                              "audio_end": 20.0, "final": True})
        await spoken(hub, sid, lines[0], 21.0)
        await requested(decide, his)                       # the request before his label: it carries his line
        await spoken(hub, sid, lines[1], 25.0)             # the claim
        for _ in range(40):                                # its wait, if any, runs out (WAIT_S, CATCH_UP_S)
            await asyncio.sleep(0.05)
            if not live.desk.waits:
                break
        await asyncio.sleep(0.2)
        claimed = len(decide.requests)
        await live.emit_line({"text": "So the next slide shows the results across all cohorts.",
                              "audio_start": 30.0, "audio_end": 50.0, "final": True})
        await requested(decide, "next slide", claimed)
        later = room_said(decide.requests[claimed:])
        assert his not in later and "keynote" in later    # the conversation so far, without his line
        assert "App question" not in later and "feedback item" not in later.lower() and lines[1] not in later
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, Script("claude-opus-5-5", [HOW])), scenario)
    if "App question." not in lines:
        item, = rows(tmp_path, "feedback.jsonl")
        assert his in item["text"]


def test_finding_1_a_key_that_opens_its_sentence_takes_the_words_after_it():
    room = "and the results were significant across all three cohorts."
    assert fhelp.read(f"{room} Feedback item, the countdown is wrong for Saturday.").item.words == (
        "the countdown is wrong for Saturday.")
    assert fhelp.read(f"{room} App question, how do I end a session").ask.words == "how do I end a session"
    assert fhelp.read(f"{room} Feedback item: the countdown is wrong.").item.words == "the countdown is wrong."


def test_finding_2_a_wait_runs_on_until_the_audio_said_in_it_is_transcribed():
    desk = fhelp.Desk()
    desk.heard("The photo never loads.", "t1", "2026-12-04T10:00:00.000-08:00", 0.0, 0.0)
    desk.heard("Feedback item.", "t2", "2026-12-04T10:00:00.000-08:00", 2.0, 2.0)
    assert desk.due(30.0, heard_to=10.0) == ([], [])     # out of reach: the audio after it has not come in
    out, mine, _ = desk.heard("The countdown is wrong.", "t3", "2026-12-04T10:00:00.000-08:00", 5.0, 31.0)
    note, = out                                          # said 3 s after the key, transcribed 29 s after
    assert mine and note.words == "The countdown is wrong."
    desk = fhelp.Desk()
    desk.heard("Feedback item.", "t1", "2026-12-04T10:00:00.000-08:00", 2.0, 2.0)
    note, = desk.due(30.0, heard_to=2.0 + fhelp.WAIT_S + fhelp.CATCH_UP_S)[0]
    assert note.words == ""                              # all of its window transcribed, nothing of his: it ends
    assert desk.next_due(30.0) is None


def test_finding_3_a_line_heard_is_on_the_sessions_clock(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        live.off_spans = [(16000 * 10, 300.0)]             # five minutes off the record after 10 s of audio
        assert live.session_s(5.0) == 5.0 and live.session_s(20.0) == 320.0
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", [])), scenario)


# --- "app request", "feature request", "bug report": a feedback item by his own names (Atin, Thu Dec 3, 8:33 AM:
# "So that's an app request", and nothing was saved) --------------------------------------------------------------

ATIN_833 = "So that's an app request."
SMALL = "The cards are too small to read at arm's length."


def test_his_words_at_833_so_thats_an_app_request_claims_the_request_before_it():
    desk = fhelp.Desk()
    out, mine, claimed = desk.heard(SMALL, "t1", V_AT, 0.0, 0.0)
    assert (out, mine, claimed) == ([], False, [])                  # the room's, until his label comes
    out, mine, claimed = desk.heard(ATIN_833, "t2", V_AT, 3.0, 3.0)
    note, = out
    assert mine and note.words == SMALL and [x["id"] for x in note.lines] == ["t1", "t2"] and not note.typed
    assert [x["id"] for x in claimed] == ["t1"]                      # out of every later room request
    item = fhelp.item_row(note, V_AT)
    assert (item["source"], item["text"], [x["text"] for x in item["lines"]]) == ("spoken", SMALL, [SMALL, ATIN_833])
    got = fhelp.read(f"{SMALL} {ATIN_833}")                         # one line: the words before it
    assert got.item.words == SMALL and got.ask is None
    desk = fhelp.Desk()                                             # after an app question: notes that question
    heard(desk, "App question. How do I change the voice?", 0.0, 1)
    note, = heard(desk, ATIN_833, 5.0, 2)[0]
    assert note.words == "How do I change the voice?" and [x["id"] for x in note.lines] == ["t1", "t2"]


@pytest.mark.parametrize("phrase", ["app request", "feature request", "bug report"])
def test_app_request_feature_request_bug_report_lead_and_trail_as_a_feedback_item_does(phrase):
    key = phrase.capitalize()
    assert fhelp.read(f"{key}: the cards are too small.").item.words == "the cards are too small."
    assert fhelp.read(f"Okay, {phrase}. The photo never loaded.").item.words == "The photo never loaded."
    assert fhelp.read(f"Okay, {phrase}, the countdown is wrong.").item.words == "the countdown is wrong."
    assert fhelp.read(f"{key}, the photo never loads.").item.words == "the photo never loads."
    assert fhelp.read(f"{key}-the countdown is wrong").item.words == "the countdown is wrong"
    assert fhelp.read(f"The photo never loaded. This is a{'n' if phrase[0] == 'a' else ''} {phrase}.").item.words == (
        "The photo never loaded.")
    assert fhelp.read(f"The photo never loaded. That's a{'n' if phrase[0] == 'a' else ''} {phrase}.").item.words == (
        "The photo never loaded.")
    trail = fhelp.read(f"The photo never loaded, {phrase}.").item         # it ends its line: it waits, as an item does
    assert (trail.words, trail.fallback) == ("", "The photo never loaded")
    desk = fhelp.Desk()                                             # said alone: the next line said
    assert heard(desk, f"{key}.", 0.0, 1) == ([], True)
    note, = heard(desk, "The photo never loads.", 3.0, 2)[0]
    assert note.words == "The photo never loads." and [x["id"] for x in note.lines] == ["t1", "t2"]
    desk = fhelp.Desk()                                             # trailing after the room: nothing of his comes
    heard(desk, f"{ROOM_LINE} {key}.", 0.0, 1)
    note, = desk.due(fhelp.WAIT_S, 60.0)[0]
    assert note.words == "the results were significant across all three cohorts."
    desk = fhelp.Desk()                                             # looking back across lines
    heard(desk, "The photo never loaded.", 0.0, 1)
    note, = heard(desk, f"Oh, that's a{'n' if phrase[0] == 'a' else ''} {phrase}.", 2.0, 2)[0]
    assert note.words == "The photo never loaded." and [x["id"] for x in note.lines] == ["t1", "t2"]


@pytest.mark.parametrize("phrase", ["app request", "feature request", "bug report"])
def test_typed_app_request_colon_is_an_item_like_feedback_colon(phrase):
    got = fhelp.read(f"{phrase}: the countdown is wrong", typed=True)
    assert got.item is not None and got.item.words == "the countdown is wrong" and got.ask is None
    desk = fhelp.Desk()
    note, = typed(desk, f"{phrase}: the countdown is wrong", 0.0, "e1")[0]
    assert note.typed and note.words == "the countdown is wrong" and [x["id"] for x in note.lines] == ["e1"]


@pytest.mark.parametrize("phrase", ["app request", "feature request", "bug report"])
def test_app_request_refused_as_feedback_item_is(phrase):
    """The same refusals as "feedback item": asking with nothing after it, and inside a sentence. Each beside the same
    key claimed, so the refusal is the rule's and not the phrase going unheard. (The plural as a label of its own is
    his: below.)"""
    key, an = phrase.capitalize(), "an" if phrase[0] == "a" else "a"
    assert fhelp.read(f"{key}: the cards are too small.").item is not None
    for line in (f"{key}?", f"{key}s?", f"Is that {an} {phrase}?", f"How can I log {phrase}s?",
                 f"How do I file {an} {phrase}?", f"We read every {phrase} our users sent in.",
                 f"Well, that's {an} {phrase} for the vendor.", f"I filed {an} {phrase} last week."):
        assert not fhelp.read(line).mine, line
    got = fhelp.read(f"How can I log {phrase}s? App question.")      # asking how is an app question, never an item
    assert got.item is None and got.ask.words == f"How can I log {phrase}s?"
    assert fhelp.read(f"{key}: the cards are too small.", typed=True).item is not None
    assert not fhelp.read(f"{key}?", typed=True).mine


@pytest.mark.parametrize("phrase", ["app request", "feature request", "bug report"])
def test_his_names_are_everyday_words_in_the_room(phrase):
    """(Captain, Dec 3) "bug report" and "feature request" are said at a tech conference all day: his names lead only
    after fillers or in a that's-frame; after an article, a possessive, a verb or an intro, the line is the room's.
    "feedback item" keeps every lead it had."""
    an = "an" if phrase[0] == "a" else "a"
    room = (f"I filed {an} {phrase}.", f"We got {an} {phrase}.", f"Somebody wrote {an} {phrase}.",
            f"The {phrase}.", f"{an.capitalize()} {phrase}.", f"And {an} {phrase}.", f"My {phrase}.",
            f"Oh, my {phrase}.", f"Another {phrase}.", f"I have {an} {phrase}.", f"I've got {an} {phrase}.",
            f"Here's {an} {phrase}.", f"There's {an} {phrase}.", f"Got {an} {phrase}.", f"One more {phrase}.",
            f"Oh, a new {phrase}.", f"The cards are too small, {an} {phrase}.",
            f"I have {an} {phrase}: the API is slow.", f"So we shipped it. {an.capitalize()} {phrase}. Then lunch.")
    for line in room:
        assert not fhelp.read(line).mine, line
    desk = fhelp.Desk()                                             # nor does a room line ever claim the one before
    assert heard(desk, "The second study used a larger cohort.", 0.0, 1) == ([], False)
    assert heard(desk, f"And then my {phrase}.", 2.0, 2) == ([], False)
    for his in (f"So that's {an} {phrase}.", f"That's {an} {phrase}.", f"This is {an} {phrase}.",
                f"Okay, so, {phrase}.", f"{phrase.capitalize()}: the cards are small.", f"Um, {phrase}, the cards."):
        assert fhelp.read(his).item is not None, his
    for keeps in ("I have a feedback item.", "Here's a feedback item: the cards.", "My feedback item: the cards.",
                  "One more feedback item.", "The cards are too small, a feedback item."):
        assert fhelp.read(keeps).item is not None, keeps


def test_app_question_and_app_request_are_never_each_other():
    got = fhelp.read("App question: how do I make an app request?")
    assert got.ask.words == "how do I make an app request?" and got.item is None
    got = fhelp.read("App request: an app question key on the screen.")
    assert got.item.words == "an app question key on the screen." and got.ask is None
    got = fhelp.read("App question. App request: the photo is wrong.")
    assert (got.ask.words, got.item.words) == ("", "the photo is wrong.")
    got = fhelp.read("How do I end a session? App question.")
    assert got.ask.words == "How do I end a session?" and got.item is None
    got = fhelp.read("The cards are too small. App request.")
    assert got.ask is None and got.item is not None
    desk = fhelp.Desk()                                             # an app request alone never waits as a question
    heard(desk, "App request.", 0.0, 1)
    out = desk.due(fhelp.WAIT_S, 60.0)[0]
    assert len(out) == 1 and isinstance(out[0], fhelp.Note)          # never `Alone` ("Heard "app question" ...")
    desk = fhelp.Desk()
    heard(desk, "App question.", 0.0, 1)
    assert desk.due(fhelp.WAIT_S, 60.0)[0] == [fhelp.Alone("App question.")]


def test_typed_app_request_feature_request_bug_report_are_logged_and_never_the_agents(tmp_path, monkeypatch):
    lines = ("app request: bigger cards", "Feature request: rate a talk", "bug report: the photo never loaded")

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list[dict] = []
        for line, words in zip(lines, ("bigger cards", "rate a talk", "the photo never loaded"), strict=True):
            await ws.send_json({"type": "say", "text": line})
            noted = await next_of(ws, "card", seen, kind="feedback")
            assert noted["text"] == f"Noted for the Captain: {words}"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, None, scenario)
    assert [(r["source"], r["text"]) for r in rows(tmp_path, "feedback.jsonl")] == [
        ("typed", "bigger cards"), ("typed", "rate a talk"), ("typed", "the photo never loaded")]
    says = [e for e in rows(tmp_path, "events.jsonl") if e.get("kind") == "say"]
    assert [(e["text"], e.get("to")) for e in says] == [(x, "app") for x in lines]   # the digest and Leave skip them


# --- (w12) "App requests.": Whisper writes his spoken "app request" so (Atin, Thu Dec 3, 10:02 AM, in
# one of his sessions: twice, then his words on the next line, and nothing was logged). Only that artefact counts:
# "app requests" opening the line's first sentence, fillers alone before it, then nothing, a full stop or a colon;
# "feature requests" and "bug reports" are always the room's (Merge Captain, Dec 3, after the verifier's probe of
# 043b1f5, familiar-merge/verify/probe-app-plural) ------------------------------------------------------------------

TAP = ("Make it so that if I tap on these words at the top of the screen that they slide down and reveal a full "
       "transcript.")
P_ROOM = "And the results were significant across all three cohorts."


def test_his_words_at_1002_app_requests_said_twice_then_his_words_are_one_item():
    desk = fhelp.Desk()
    assert heard(desk, P_ROOM, 0.0, 1) == ([], False)
    assert heard(desk, "App requests.", 5.0, 2) == ([], True)        # 10:02:31
    assert heard(desk, "App requests.", 6.0, 3) == ([], True)        # 10:02:32: the label again, never an item
    out, mine, claimed = desk.heard(TAP, "t4", V_AT, 12.0, 12.0)
    note, = out
    assert mine and note.words == TAP and [x["id"] for x in note.lines] == ["t2", "t3", "t4"] and claimed == []
    assert [x["id"] for x in note.before] == ["t1"]                 # the room's line stays the room's
    assert desk.waits == [] and desk.close()[0] == []                # one item: never a second one, nor an empty one


@pytest.mark.parametrize("line, words", [
    ("App requests.", ""),
    ("app requests", ""),
    ("App requests: the cards are small.", "the cards are small."),
    ("So, app requests. The photo never loaded.", "The photo never loaded."),
    ("Okay, um, app requests: rate a talk.", "rate a talk."),
    (f"App requests. App requests. {TAP}", TAP),                     # the 10:02 lines as one line
    ("App requests. App requests.", ""),                             # said again alone: one label, waiting
])
def test_app_requests_opening_the_line_is_an_item(line, words):
    got = fhelp.read(line)
    assert got.item is not None and got.item.words == words and got.ask is None, got
    assert fhelp.read(line, typed=True).item is not None


def test_app_requests_said_alone_waits_as_the_singular_does():
    desk = fhelp.Desk()
    heard(desk, "App requests.", 0.0, 1)
    note, = heard(desk, "Rate a talk from its card.", 3.0, 2)[0]
    assert note.words == "Rate a talk from its card." and [x["id"] for x in note.lines] == ["t1", "t2"]
    desk = fhelp.Desk()                                              # said again 13 s on: the wait runs from the last
    heard(desk, P_ROOM, 0.0, 1)
    heard(desk, "App requests.", 2.0, 2)
    assert heard(desk, "App requests.", 15.0, 3) == ([], True)
    note, = heard(desk, "The photo never loads.", 30.0, 4)[0]
    assert note.words == "The photo never loads." and [x["id"] for x in note.lines] == ["t2", "t3", "t4"]
    desk = fhelp.Desk()                                              # said twice and nothing after: still one
    heard(desk, P_ROOM, 0.0, 1)
    heard(desk, "App requests.", 2.0, 2)
    heard(desk, "App requests.", 3.0, 3)
    note, = desk.due(3.0 + fhelp.WAIT_S, 60.0)[0]
    assert note.words == P_ROOM and [x["id"] for x in note.lines] == ["t1", "t2", "t3"]


@pytest.mark.parametrize("first, second", [("Feedback item.", "Feedback item."), ("App request.", "Feedback item.")])
def test_a_singular_said_twice_is_as_on_main(first, second):
    desk = fhelp.Desk()
    heard(desk, "The cards are too small to read.", 0.0, 1)
    heard(desk, first, 2.0, 2)
    out, _ = heard(desk, second, 8.0, 3)
    out += heard(desk, "The photo never loads.", 12.0, 4)[0]
    assert [(n.words, [x["id"] for x in n.lines]) for n in out] == [
        ("The cards are too small to read.", ["t1", "t2"]), ("The photo never loads.", ["t3", "t4"])]


# (verifier, c2a861d: verify/probe-app-plural/test_probe_c2a861d.py) Whisper may write his repeated "app request"
# once plural and once singular: "App requests" and a bare item label in a row, either way round, are one label, so
# the room's line before them stays the room's (on main a bare singular said alone logs only his words after it).

MIXED = [("App requests.", "App request."), ("App requests.", "Feedback item."), ("App request.", "App requests."),
         ("Feedback item.", "App requests.")]


@pytest.mark.parametrize("first, second", MIXED)
def test_app_requests_and_a_bare_singular_in_a_row_are_one_label(first, second):
    desk = fhelp.Desk()
    heard(desk, P_ROOM, 0.0, 1)
    assert heard(desk, first, 5.0, 2) == ([], True)
    assert heard(desk, second, 6.0, 3) == ([], True)
    out, mine, claimed = desk.heard(TAP, "t4", V_AT, 12.0, 12.0)
    assert mine and [(n.words, [x["id"] for x in n.lines]) for n in out] == [(TAP, ["t2", "t3", "t4"])]
    assert claimed == [] and desk.close()[0] == []


@pytest.mark.parametrize("first, second", MIXED)
def test_app_requests_and_a_bare_singular_then_silence_claim_the_line_before_once(first, second):
    """As a bare singular said alone does on main: the line before it, once."""
    desk = fhelp.Desk()
    heard(desk, P_ROOM, 0.0, 1)
    said = [desk.heard(first, "t2", V_AT, 5.0, 5.0), desk.heard(second, "t3", V_AT, 6.0, 6.0)]
    out, claimed = desk.due(6.0 + fhelp.WAIT_S, 60.0)
    notes = [n for step in said for n in step[0]] + out
    claims = [x["id"] for step in said for x in step[2]] + [x["id"] for x in claimed]
    assert [(n.words, [x["id"] for x in n.lines]) for n in notes] == [(P_ROOM, ["t1", "t2", "t3"])]
    assert claims == ["t1"]


@pytest.mark.parametrize("line", [f"{a} {b}" for a, b in MIXED])
def test_app_requests_and_a_bare_singular_on_one_line_are_one_label(line):
    got = fhelp.read(line).item
    assert (got.words, got.fallback) == ("", ""), got
    desk = fhelp.Desk()
    heard(desk, P_ROOM, 0.0, 1)
    assert heard(desk, line, 5.0, 2) == ([], True)
    out, mine, claimed = desk.heard(TAP, "t3", V_AT, 12.0, 12.0)
    assert mine and [(n.words, [x["id"] for x in n.lines]) for n in out] == [(TAP, ["t2", "t3"])] and claimed == []


def test_a_label_with_words_of_its_own_ends_the_wait_before_it_as_on_main():
    """(Merge Captain, Dec 3) "X." / "Feedback item." / "Bug report: Y" within 20 s: the wait ends and takes X, and Y
    is an item of its own."""
    desk = fhelp.Desk()
    assert heard(desk, "The cards are too small to read.", 0.0, 1) == ([], False)
    assert heard(desk, "Feedback item.", 2.0, 2) == ([], True)
    out, mine = heard(desk, "Bug report: the photo never loaded.", 5.0, 3)
    assert mine and [(n.words, [x["id"] for x in n.lines]) for n in out] == [
        ("The cards are too small to read.", ["t1", "t2"]), ("the photo never loaded.", ["t3"])]
    got = fhelp.read("The cards are too small to read. Feedback item. Bug report: the photo never loaded.").item
    assert got.words == "The cards are too small to read. Bug report: the photo never loaded."   # one line: as on main


@pytest.mark.parametrize("line", [
    # the verifier's probe of 043b1f5: each was claimed there, and is nobody's on main
    "Bug reports, we triage on Mondays.",
    "Feature requests, how do you prioritize them?",
    "Feature requests: how do you triage them?",
    "Bug reports - we get hundreds a week.",
    "Bug reports; we triage on Mondays.",
    "Bug reports, feature requests and questions.",
    "Bug reports, feature requests, app requests, they all land in Jira.",
    "bug reports, which come in from the app store.",
    "feature requests, and then we ship.",
    "What's in the backlog? Bug reports. Lots of them.",
    "What do we get most? App requests. Then bug reports.",
    "Bug reports. That's the hard part.",
    "Okay, so bug reports. Who owns those?",
    "Yeah, bug reports, those are the worst.",
    "App requests! So many.",
    "And bug reports.",
    "Right. Bug reports. And feature requests.",
    "Also feature requests, by the way.",
    "Hey, bug reports. Did you see the dashboard?",
    "Now feature requests. Let's look at the numbers.",
    "\"Bug reports,\" she said, \"are our lifeblood.\"",
    "Bug reports, I filed two of them.",
    # the narrow rule: no comma, semicolon, dash, "!" or "?" after it, never a later sentence, never after "and",
    # "also", "now" or "right"
    "App requests, the cards are small.",
    "App requests; the cards are small.",
    "App requests \u2013 location and camera.",                       # a dash after it too (Merge Captain, Dec 3)
    "App requests - the cards are small.",
    "App requests?",
    "The photo never loaded. App requests.",
    "And app requests.",
    "Also app requests: the cards are small.",
    "Now app requests.",
    "Right, app requests.",
    "Bug reports: the photo never loaded.",
    "Feature requests.",
    # held at 043b1f5 too
    "We triage bug reports on Mondays.",
    "How many feature requests did you get?",
    "The app requests location access.",
    "I filed two bug reports.",
    "Their app requests were ignored.",
    "App requests location access on first launch.",
    "The cards are small, app requests.",
    "So that's app requests.",
    "Feedback items.",
    "Feedback items: the cards are small.",
    "How can I log feedback items?",
])
def test_the_plural_said_in_the_rooms_sentences_is_the_rooms(line):
    assert not fhelp.read(line).mine, line
    assert not fhelp.read(line, typed=True).mine, line


def test_verifier_a_bare_plural_from_the_room_claims_no_line():
    desk = fhelp.Desk()
    assert heard(desk, "We get a lot of questions after every talk.", 0.0, 1) == ([], False)
    assert heard(desk, "And bug reports.", 4.0, 2) == ([], False)
    assert heard(desk, "We triage them on Mondays with the whole team.", 9.0, 3) == ([], False)
    desk = fhelp.Desk()
    heard(desk, "Most of what we get is feature requests from enterprise.", 0.0, 1)
    assert heard(desk, "And bug reports.", 4.0, 2) == ([], False)
    assert desk.due(4.0 + fhelp.WAIT_S, 60.0) == ([], [])          # nothing waits, nothing claimed from the listener
    desk = fhelp.Desk()                                              # a Whisper chunk cut mid-sentence
    heard(desk, "Every Monday morning we sit down and read all the", 0.0, 1)
    assert desk.heard("bug reports, which come in from the App Store.", "t2", V_AT, 6.0, 6.0) == ([], False, [])


def test_verifier_a_plural_beside_his_mark_or_day_is_their_words():
    desk = fhelp.Desk()
    mark, = heard(desk, "Mark that. Bug reports.", 0.0, 1)[0]
    assert isinstance(mark, fhelp.Mark) and mark.words == "Bug reports."
    assert heard(desk, "We triage them on Mondays.", 3.0, 2) == ([], False)
    desk = fhelp.Desk()
    assert heard(desk, "My day. Bug reports.", 0.0, 1)[0] == [fhelp.Day("Bug reports.", False)]
    assert heard(desk, "We triage them on Mondays.", 3.0, 2) == ([], False)


@pytest.mark.parametrize("source", ["spoken", "typed", "fallback"])
def test_verifier_b_a_singular_said_twice_keeps_both_items_as_on_main(source):
    """He says X, then "Feedback item." (it waits), the label again, then talks on: X and the next line, as on main."""
    steps = {"spoken": ["The cards are too small to read.", "Feedback item.", "Feedback item.",
                        "Anyway, how was your talk this morning?"],
             "typed": ["the cards are too small to read", "feedback item", "feedback item",
                       "also the photo never loaded"],
             "fallback": ["The photo never loaded. Feedback item.", "Feedback item.", "Anyway, how was your talk?"]}
    desk, notes = fhelp.Desk(), []
    for n, (text, t) in enumerate(zip(steps[source], (0.0, 2.0, 8.0, 12.0) if source != "fallback" else
                                      (0.0, 5.0, 9.0), strict=False), 1):
        notes += (typed(desk, text, t, f"e{n}") if source == "typed" else heard(desk, text, t, n))[0]
    want = {"spoken": ["The cards are too small to read.", "Anyway, how was your talk this morning?"],
            "typed": ["the cards are too small to read", "also the photo never loaded"],
            "fallback": ["The photo never loaded.", "Anyway, how was your talk?"]}
    assert [n.words for n in notes] == want[source]


@pytest.mark.parametrize("kind, label, question", [
    ("heard", "App question.", "Bug reports, how do I file them?"),
    ("heard", "App question.", "Feature requests, where do they go?"),
    ("typed", "app question", "bug reports, how do I file them?"),
    ("heard", "App question.", "App requests, how do I file them?"),
])
def test_verifier_c_an_app_question_said_alone_keeps_a_question_that_opens_with_the_plural(kind, label, question):
    desk = fhelp.Desk()
    say = (lambda text, t, n: typed(desk, text, t, f"e{n}")) if kind == "typed" else (
        lambda text, t, n: heard(desk, text, t, n))
    say(label, 0.0, 1)
    out, mine = say(question, 3.0, 2)
    assert mine and [(type(a).__name__, a.question) for a in out] == [("Ask", question)]


def test_verifier_c_my_day_said_alone_takes_a_line_that_opens_with_the_plural():
    line = "Bug reports, feature requests, then the 3 PM keynote."
    desk = fhelp.Desk()
    heard(desk, "My day.", 0.0, 1)
    assert heard(desk, line, 3.0, 2)[0] == [fhelp.Day(line, False, "t2")]


def test_asking_about_the_plural_is_an_app_question_never_an_item():
    got = fhelp.read("How can I log app requests? App question.")
    assert got.item is None and got.ask.words == "How can I log app requests?"
    got = fhelp.read("How can I log feedback items? App question.")
    assert got.item is None and got.ask.words == "How can I log feedback items?"


def test_his_words_at_1002_reach_the_phone_as_one_feedback_card(tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", [])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list[dict] = []
        await spoken(hub, sid, "App requests.", 0.0)
        await spoken(hub, sid, "App requests.", 1.0)
        await spoken(hub, sid, TAP, 4.0)
        noted = await next_of(ws, "card", seen, kind="feedback")
        assert noted["text"] == fhelp.noted(TAP) == f"Noted for the Captain: {TAP}"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert [m for m in seen if m["type"] == "card" and m["kind"] == "feedback"] == [noted]

    run(tmp_path, monkeypatch, scripted(decide), scenario)
    item, = rows(tmp_path, "feedback.jsonl")
    assert (item["source"], item["text"]) == ("spoken", TAP)
    assert [x["text"] for x in item["lines"]] == ["App requests.", "App requests.", TAP]
    assert "slide down" not in room_said(decide.requests)              # never the room's listener's


# --- the Merge Captain's verifier at d5d89f7 (familiar-merge/reviews/help-d5d89f7), carried over ---------------------

V_AT = "2026-12-04T10:00:00.000-08:00"
V_ROOM = "and the results were significant across all three cohorts."


def test_v1_room_then_key_comma_his_words_same_line():
    got = fhelp.read(f"{V_ROOM} Feedback item, the countdown is wrong for Saturday.")
    assert "countdown is wrong" in got.item.words, got.item


def test_v2_room_then_key_stop_his_words_same_line():
    got = fhelp.read(f"{V_ROOM} Feedback item. The countdown is wrong for Saturday.")
    assert "countdown is wrong" in got.item.words, got.item


def test_v3_room_then_ask_comma_his_question_without_qmark():
    got = fhelp.read(f"{V_ROOM} App question, how do I end a session.")
    assert "end a session" in got.ask.words, got.ask


# --- B3: the same audio, the key's next line delivered late (phone out of reach) -----------------------------------

def test_v4_wait_runs_on_delivery_clock():
    def go(delivered_late: bool):
        desk = fhelp.Desk()
        out, _, _ = desk.heard("The room says something.", "t0", V_AT, 10.0, 10.0)
        desk.heard("Feedback item.", "t1", V_AT, 12.0, 12.0)
        later = 12.0 + (30.0 if delivered_late else 3.0)
        out = []
        if delivered_late:                               # the server's timer fires on its own clock meanwhile
            out += desk.due(12.0 + fhelp.WAIT_S + 0.1)[0]
        out += desk.heard("The countdown is wrong for Saturday.", "t2", V_AT, 15.0, later)[0]
        return [a.words for a in out if isinstance(a, fhelp.Note)]
    assert go(False) == go(True) == ["The countdown is wrong for Saturday."]


# --- B3: a mark said after an off-the-record span keeps when it was said ---------------------------------------------

class MarkStt:
    """Emits "Mark that." over the second second of stored audio, timed as Whisper times it (stored audio)."""

    def __init__(self, rate: int):
        self.rate, self.done = rate, False

    async def feed(self, pcm: bytes, first: int) -> list[dict]:
        end = (first + len(pcm) // 2) / self.rate
        if end >= 2.0 and not self.done:
            self.done = True
            return [{"text": "Mark that.", "audio_start": end - 1.0, "audio_end": end, "final": True}]
        return []

    async def finish(self) -> list[dict]:
        return []


def test_v5_mark_after_off_record_is_dated_when_said(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    tone = b"\x10\x00" * 16000
    marks: list[dict] = []

    async def go() -> None:
        hub = server.Hub(lambda rate: MarkStt(rate), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_bytes(protocol.pack_frame(0, tone))
            await next_of(ws, "ack", samples=16000)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await asyncio.sleep(3.0)                        # 3 s off the record
            await ws.send_json({"type": "ai_in"})
            back = await next_of(ws, "event", kind="ai_in")
            marks.append(back)
            await ws.send_bytes(protocol.pack_frame(16000, tone))   # he says "Mark that." now
            card = await next_of(ws, "card", kind="mark")
            marks.append(card)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(go())
    back, _card = marks
    row, = rows(tmp_path, "marks.jsonl")
    assert dt.datetime.fromisoformat(row["at"]) >= dt.datetime.fromisoformat(back["at"]), (row["at"], back["at"])


# --- regression near B4: the room's pause request and the newest line ----------------------------------------------

def test_v6_room_pause_request_carries_the_last_line_before_the_pause(tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", [])
    got: dict = {}

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        await live.emit_line({"text": "The keynote opened with a long story about the lab.", "audio_start": 0.0,
                              "audio_end": 16.0, "final": True})
        await live.emit_line({"text": "And the vagus nerve result changed everything.", "audio_start": 16.0,
                              "audio_end": 20.0, "final": True})
        t0 = time.monotonic()
        while time.monotonic() - t0 < 12.0:
            await asyncio.sleep(0.05)
            if decide.requests and "first" not in got:
                got["first"] = (time.monotonic() - t0, json.dumps(decide.requests[0]["messages"]))
            if any("vagus" in json.dumps(r["messages"]) for r in decide.requests):
                got["vagus_after_s"] = time.monotonic() - t0
                break
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, Script("claude-opus-5-5", [HOW])), scenario)
    first_at, first = got["first"]
    print("first room request at", round(first_at, 2), "s; vagus reaches a request at", got.get("vagus_after_s"))
    assert "vagus" in first, f"the pause request ({first_at:.1f} s) went without the line just before the pause"


# --- B4 at the stop: a held line of the room's, not claimed, reaches the room's listener ---------------------------

def test_v7_held_room_line_reaches_listener_at_stop(tmp_path, monkeypatch):
    from test_w12_help import engine

    from familiar import listener as fl
    seen: list[str] = []

    class Rec(fl.SessionListener):
        async def heard(self, line, now):
            if line.get("final"):
                seen.append(str(line.get("text")))
            return await super().heard(line, now)

    decide = Script("claude-haiku-5-5", [])

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        await hub.live[sid].emit_line({"text": "The room's last sentence before the end.", "audio_start": 0.0,
                                       "audio_end": 4.0, "final": True})
        await asyncio.sleep(0.3)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, lambda info: Rec(engine(decide)), scenario)
    assert seen == ["The room's last sentence before the end."], seen


# --- the Merge Captain's verifier at 188d887 (familiar-merge/reviews/help-188d887), carried over ---------------------

def _room_said(requests) -> str:
    return " ".join(json.dumps(r["messages"], ensure_ascii=False) for r in requests)


def test_v8_claim_while_the_request_carrying_it_is_in_flight(tmp_path, monkeypatch):
    """The ruled limit: one room request may carry his line before the claim; none after it. Here the claim comes
    while that one request is still under way (a slow decide call), then the room goes on."""
    from test_w8_answers import Slow
    monkeypatch.setattr(fhelp, "WAIT_S", 0.3)
    decide = Slow([], 1.0)

    async def scenario(hub, client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        await live.emit_line({"text": "The keynote opened with a long story about the lab.", "audio_start": 0.0,
                              "audio_end": 20.0, "final": True})
        await live.emit_line({"text": "How do I end a session?", "audio_start": 21.0, "audio_end": 24.0,
                              "final": True})
        for _ in range(100):                               # the pause request starts and is under way
            await asyncio.sleep(0.05)
            if decide.requests or live.listener.engine.busy:
                break
        assert live.listener.engine.busy
        await live.emit_line({"text": "App question.", "audio_start": 25.0, "audio_end": 26.0, "final": True})
        for _ in range(100):                               # that request ends
            await asyncio.sleep(0.05)
            if not live.listener.engine.busy:
                break
        n = len(decide.requests)
        await live.emit_line({"text": "So the next slide shows the results across all cohorts.",
                              "audio_start": 30.0, "audio_end": 50.0, "final": True})
        for _ in range(200):
            await asyncio.sleep(0.05)
            if "next slide" in _room_said(decide.requests[n:]):
                break
        later = _room_said(decide.requests[n:])
        assert "next slide" in later
        assert "How do I end a session?" not in later, "the claimed line rides in the conversation of a later request"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide, Script("claude-opus-5-5", [HOW])), scenario)


def test_v9_forget_touches_only_the_claimed_line():
    """A claimed line is taken out whole; another line of the room's that merely contains its words is not."""
    e = engine(Script("claude-haiku-5-5", []))
    e.messages = [{"role": "user", "content": [{"type": "text", "text":
                   "<transcript>\n[00:05] Why? Because the lab had no money.\n[00:09] Why?\n</transcript>"}]}]
    e.lines = [(12.0, "Why? Because nobody asked.")]
    e.forget([(9.0, "Why?")])
    text = e.messages[0]["content"][0]["text"]
    assert "Why? Because the lab had no money." in text, text
    assert "[00:09] Why?" not in text and fl.FORGOTTEN in text
    assert e.lines == [(12.0, "Why? Because nobody asked.")]


# --- round 2: a wait across a dropout, the phone's backlog arriving faster than it is transcribed ------------------

class BurstStt:
    """Second 0-12 of audio: the room, then "Feedback item." (transcribed at once). The phone then drops; its backlog
    (12-52 s) comes in one burst, and its first chunk, which holds his words (said at 13-15 s), takes `infer` s."""

    def __init__(self, rate: int, infer: float):
        self.rate, self.infer, self.sent = rate, infer, 0

    async def feed(self, pcm: bytes, first: int) -> list[dict]:
        end = (first + len(pcm) // 2) / self.rate
        if self.sent == 0 and end >= 12.0:
            self.sent = 1
            return [{"text": "The speaker thanks the lab for the funding.", "audio_start": 2.0, "audio_end": 9.0,
                     "final": True},
                    {"text": "Feedback item.", "audio_start": 10.5, "audio_end": 12.0, "final": True}]
        if self.sent == 1 and end >= 20.0:
            self.sent = 2
            await asyncio.sleep(self.infer)                # Whisper on the backlog's first chunk
            return [{"text": "The countdown is wrong for Saturday.", "audio_start": 12.3, "audio_end": 13.5,
                     "final": True}]
        return []

    async def finish(self) -> list[dict]:
        return []


def test_v10_a_wait_across_a_dropout_keeps_his_words_when_the_backlog_comes_at_once(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(fhelp, "WAIT_S", 2.0)             # 20 s scaled down: the dropout outlasts it
    sec = b"\x10\x00" * 16000

    async def go() -> None:
        hub = server.Hub(lambda rate: BurstStt(rate, float(__import__("os").environ.get("INFER", "1.2"))), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_bytes(protocol.pack_frame(0, sec * 12))
            await next_of(ws, "ack", samples=16000 * 12)
            await asyncio.sleep(3.0)                        # the phone out of reach
            for i in range(12, 52, 4):                      # its backlog, at once
                await ws.send_bytes(protocol.pack_frame(i * 16000, sec * 4))
            await next_of(ws, "ack", samples=16000 * 52)
            await asyncio.sleep(2.0)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(go())
    item, = rows(tmp_path, "feedback.jsonl")
    assert "countdown" in item["text"], item["text"]


# --- the Merge Captain's verifier after train 2 (familiar-merge/verify/probe-help): a wait with no more words ------

def _verify_line(text, start, end):
    return {"text": text, "audio_start": start, "audio_end": end, "final": True}


class KeyThenSilence:
    """The room, then "Feedback item." at 12 s; after that only silence (no line), or, with `fail`, a failing feed."""

    def __init__(self, rate: int, fail: bool = False):
        self.rate, self.fail, self.sent = rate, fail, False

    async def feed(self, pcm: bytes, first: int) -> list[dict]:
        end = (first + len(pcm) // 2) / self.rate
        if not self.sent and end >= 12.0:
            self.sent = True
            return [_verify_line("The photo on the second slide never loads.", 2.0, 9.0),
                    _verify_line("Feedback item.", 10.5, 12.0)]
        if self.sent and self.fail:
            raise RuntimeError("whisper failed")
        return []

    async def finish(self) -> list[dict]:
        return []


def _key_then(tmp_path, monkeypatch, more_s: int, fail: bool = False) -> tuple[list, list]:
    """Returns the feedback rows before the stop, and after it."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(fhelp, "WAIT_S", 1.0)
    sec = b"\x00\x00" * 16000
    before: list = []

    async def go() -> None:
        hub = server.Hub(lambda rate: KeyThenSilence(rate, fail), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_bytes(protocol.pack_frame(0, sec * 12))
            await next_of(ws, "ack", samples=16000 * 12)
            for i in range(12, 12 + more_s, 2):
                await ws.send_bytes(protocol.pack_frame(i * 16000, sec * 2))
            if more_s:
                await next_of(ws, "ack", samples=16000 * (12 + more_s))
            await asyncio.sleep(3.0)
            d = next((tmp_path / "personal" / "sessions").glob("*/*"))
            if (d / "feedback.jsonl").exists():
                before.extend(rows(tmp_path, "feedback.jsonl"))
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(go())
    after = rows(tmp_path, "feedback.jsonl") if any((tmp_path / "personal" / "sessions").glob("*/*/feedback.jsonl")) \
        else []
    return before, after


def test_v13a_silence_after_the_key_ends_the_wait(tmp_path, monkeypatch):
    before, _ = _key_then(tmp_path, monkeypatch, 20)
    assert [r["text"] for r in before] == ["The photo on the second slide never loads."], before


def test_v13b_no_audio_after_the_key_the_stop_ends_the_wait(tmp_path, monkeypatch):
    before, after = _key_then(tmp_path, monkeypatch, 0)
    assert before == [] and [r["text"] for r in after] == ["The photo on the second slide never loads."], after


def test_v14_a_failing_transcriber_after_the_key_still_ends_the_wait(tmp_path, monkeypatch):
    before, _ = _key_then(tmp_path, monkeypatch, 20, fail=True)
    assert [r["text"] for r in before] == ["The photo on the second slide never loads."], before
