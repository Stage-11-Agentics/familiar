"""W16 Wake Words: "hey GregorOvich", "hey Phosphor" and "hey Familiar" (Atin, Thu Dec 3, 10:00 AM). A wake word said
as an address is a direct question, answered at once in that agent's voice (a quick card, then the writer's in its
place), or, to Familiar, his words to the app; said about the wake words, or reported, it is the room's."""
import asyncio
import json
import sys
import time
import types

import pytest
from test_w5_listener import CANON, COMPOSE, DECIDE, Script
from test_w14_day import PEOPLE, SCHEDULE

from familiar import help as fhelp
from familiar import listener as fl
from familiar import protocol, wake
from hearth import canon as hcanon

PHOSPHOR_CANON = CANON.replace("v.\n", "phosphor's voice.\n")


# --- what is a wake word ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, agent, words", [
    # said in the room on Dec 3 (session 20261203-095436), as Whisper wrote them
    ("Hey Grigorovich, what's something I should ask the first speaker?", "gregorovich",
     "what's something I should ask the first speaker?"),
    ("Hey Grigorevich.", "gregorovich", ""),
    ("Hey Grigorovich, can you say out loud...", "gregorovich", "can you say out loud..."),
    # how Whisper spells the names, and where the wake stands
    ("Okay, hey Phosphor, what is she working on?", "phosphor", "what is she working on?"),
    ("Hey Fosper what's the vagus paper about", "phosphor", "what's the vagus paper about"),
    ("Hey Gregor Ovich, who is speaking next?", "gregorovich", "who is speaking next?"),
    ("Hey Gregorovic, tell me about her.", "gregorovich", "tell me about her."),
    ("What should I ask her, hey Phosphor?", "phosphor", "What should I ask her?"),
    ("Hi Phosphor.", "phosphor", ""),
    ("Hey Familiar, how do I end a session?", "familiar", "how do I end a session?"),
    ("Hey familiar, the cards are too small.", "familiar", "the cards are too small."),
])
def test_an_address_is_a_wake_word(line, agent, words):
    assert wake.read(line) == wake.Wake(agent, words, wake.read(line).at)


@pytest.mark.parametrize("line", [
    # Atin talking about the wake words on Dec 3: never an address
    "I think if I say hey Grigorovich",
    "Or hey familiar or hey phosphor. Those should be like wake words. So",
    "I think hey Grigorevich, hey Fosper, and hey familiar.",
    "Hate familiar should be for app and system level",
    "this is a test of the familiar app and Grigorovich.",
    "Familiarize yourself and embody your Vorovich and have",
    # reported speech, and names that are not the agents'
    "He said, hey Familiar, how do I end this?",
    'She goes "Hey Phosphor, tell me more."',
    "Hey family, are you coming?",
    "Hey Gregor, good to see you.",
    "hey familiar faces everywhere",
    "Hey Sapphire, nice talk.",
    "Hey. Phosphor is a lovely word.",
])
def test_talk_about_a_wake_word_is_the_rooms(line):
    assert wake.read(line) is None


def test_the_names_are_matched_by_their_consonants():
    for heard in ("Gregorovich", "Grigorovich", "Grigorevich", "Gregorovic", "Gagorovic", "Gregorovitch"):
        assert wake.name_of(heard) == "gregorovich", heard
    for heard in ("Phosphor", "Fosfor", "Fosper", "Phosphorus"):
        assert wake.name_of(heard) == "phosphor", heard
    assert wake.name_of("familiar") == "familiar"
    for heard in ("Family", "Familia", "female", "Gregor", "Sapphire", "formula", "safer",
                  "Fisher", "Foster", "Fischer", "Faster", "phosphate"):    # one consonant off Phosphor: the room's
        assert wake.name_of(heard) is None, heard
    assert wake.name_of("familyare", joined=True) is None          # "family are" is never Familiar


# --- the desk: his, never the room's -------------------------------------------------------------------------------

def heard(desk: fhelp.Desk, text: str, t: float, n: int) -> tuple[list, bool]:
    return desk.heard(text, f"t{n}", f"2026-12-04T10:00:{n:02d}.000-08:00", t, t)[:2]


def test_a_direct_question_is_his_and_asked_at_once():
    desk = fhelp.Desk()
    out, mine = heard(desk, "Hey Grigorovich, what's something I should ask the first speaker?", 0.0, 1)
    assert mine and out == [wake.Direct("gregorovich", "what's something I should ask the first speaker?",
                                        "Hey Grigorovich, what's something I should ask the first speaker?")]
    assert out[0].ids == ("t1",)
    assert heard(desk, "So the next speaker is up.", 3.0, 2) == ([], False)        # the room's again


def test_a_name_said_alone_takes_the_next_line_or_the_question_before_it():
    desk = fhelp.Desk()
    assert heard(desk, "Hey Phosphor.", 0.0, 1) == ([], True)
    out, mine = heard(desk, "Who is speaking after lunch?", 4.0, 2)
    assert mine and out == [wake.Direct("phosphor", "Who is speaking after lunch?",
                                        "Hey Phosphor. Who is speaking after lunch?")]
    desk = fhelp.Desk()
    assert heard(desk, "What is the vagus paper about?", 0.0, 1) == ([], False)
    out, mine = heard(desk, "Hey Grigorevich.", 3.0, 2)
    assert mine and [d.question for d in out] == ["What is the vagus paper about?"]
    desk = fhelp.Desk()                                                        # nothing in time: nothing asked
    assert heard(desk, "Hi Phosphor.", 0.0, 1) == ([], True)
    assert desk.due(100.0, 100.0)[0] == [] and heard(desk, "Lovely weather.", 100.0, 2) == ([], False)


def test_hey_familiar_is_an_app_question_or_a_feedback_item():
    desk = fhelp.Desk()
    out, mine = heard(desk, "Hey Familiar, how do I end a session?", 0.0, 1)
    assert mine and out == [fhelp.Ask("how do I end a session?", "Hey Familiar, how do I end a session?", False)]
    out, mine = heard(desk, "Hey familiar, the cards are too small.", 30.0, 2)
    assert mine and isinstance(out[0], fhelp.Note) and out[0].words == "the cards are too small."
    out, _ = heard(desk, "Hey Familiar, feedback item: the countdown is wrong.", 60.0, 3)   # the key's, as ever
    assert isinstance(out[0], fhelp.Note) and out[0].words == "the countdown is wrong."
    out, _ = heard(desk, "Hey GregorOvich, app question: how do I go off the record?", 90.0, 4)
    assert out == [fhelp.Ask("how do I go off the record?",
                             "Hey GregorOvich, app question: how do I go off the record?", False)]


def test_wake_words_switched_off_leave_every_line_the_rooms(monkeypatch):
    monkeypatch.setenv("FAMILIAR_WAKE", "off")
    assert heard(fhelp.Desk(), "Hey Phosphor, what is next?", 0.0, 1) == ([], False)
    monkeypatch.setenv("FAMILIAR_WAKE", "on")
    assert heard(fhelp.Desk(), "Hey Phosphor, what is next?", 0.0, 1)[1]


def test_a_typed_wake_word_is_the_agents_as_any_typed_line():
    desk = fhelp.Desk()
    assert desk.typed("Hey Phosphor, what is next?", "e1", "2026-12-04T10:00:00.000-08:00", 0.0, 0.0)[:2] == (
        [], False)


# --- the request: a quick card, then the writer's in its place -------------------------------------------------------

class Slow(Script):
    def __init__(self, model: str, replies: list, delay: float):
        super().__init__(model, replies)
        self.delay = delay

    def call(self, request: dict) -> fl.Answer:
        time.sleep(self.delay)
        return super().call(request)


def engine(decide, compose=None, agent="gregorovich", mode=None) -> fl.Engine:
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent=agent,
                  config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                  compose_for="proposals", room_text="You are at the Harbor Conference.")
    e.set_mode(mode)
    return e


def asked(e: fl.Engine, d: wake.Direct) -> list:
    async def go():
        e.direct(d)
        e.poll(0.0)
        return await e.drain()
    return asyncio.run(go())


ASK = wake.Direct("gregorovich", "what should I ask the first speaker?",
                  "Hey Grigorovich, what should I ask the first speaker?", lines=((61.0, "Welcome, everyone."),))
QUICK = '{"kind": "answer", "text": "Ask Teodor what she means by tides."}'
FULL = '{"kind": "question", "text": "Teodor, what would change your mind about what is known?"}'


def test_the_quick_card_shows_first_and_the_writers_takes_its_place():
    decide, compose = Script("claude-haiku-5-5", [QUICK]), Slow("claude-opus-5-5", [FULL], 0.3)
    started, quick, full = asked(engine(decide, compose), ASK)
    assert started.trigger == protocol.DIRECT
    assert quick.key == started.key and quick.card == {"kind": "answer", "text": "Ask Teodor what she means by tides.",
                                                       "agent": "gregorovich"}
    assert (quick.request["model"], quick.request["step"], quick.request["trigger"]) == (
        "claude-haiku-5-5", "quick", "direct")
    assert full.key is None and full.replaces == started.key and full.card["kind"] == "question"
    assert full.request["model"] == "claude-opus-5-5" and full.request["step"] == "write"
    q, = decide.requests
    w, = compose.requests
    assert q["messages"] == w["messages"] and q["system"][0]["text"] == CANON      # one turn, the canon verbatim
    assert q["output_config"]["effort"] == "low" and w["output_config"]["effort"] == COMPOSE.effort
    frame, ask = q["messages"][0]["content"]
    assert "direct question" in frame["text"] and frame["cache_control"]["ttl"] == "1h"
    assert "Harbor Conference" in frame["text"]
    assert "[01:01] Welcome, everyone." in ask["text"] and '"what should I ask the first speaker?"' in ask["text"]


def test_a_line_to_say_is_offered_in_the_named_voice_never_a_stand_in(tmp_path, monkeypatch):
    (tmp_path / "phosphor.md").write_text(PHOSPHOR_CANON)
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(tmp_path / "phosphor.md"))
    say = '{"kind": "say", "text": "Teodor, what would you unlearn first?"}'
    decide, compose = Script("claude-haiku-5-5", [say]), Slow("claude-opus-5-5", [say], 0.2)
    to_phosphor = wake.Direct("phosphor", "say out loud one thing to ask her", "Hey Phosphor, say out loud ...")
    started, reply = asked(engine(decide, compose), to_phosphor)        # a gregorovich session
    assert reply.key == started.key and reply.card is None
    assert reply.proposal == {"text": "Teodor, what would you unlearn first?", "agent": "phosphor"}
    assert compose.requests[0]["system"][0]["text"] == PHOSPHOR_CANON    # Phosphor's canon, verbatim
    assert all(r["agent"] == "phosphor" for r in reply.rows)
    assert reply.rows[0]["system_sha256"] != engine(Script("x", [])).system_sha256
    _, reply = asked(engine(Script("claude-haiku-5-5", [say]), Script("claude-opus-5-5", [say]), mode="talk"),
                     to_phosphor)                                        # talk mode: the same (Dec 5)
    assert reply.card is None and reply.proposal["text"] == "Teodor, what would you unlearn first?"


def test_nothing_from_both_is_a_notice_and_off_the_record_asks_again():
    _, reply = asked(engine(Script("claude-haiku-5-5", ["NOTHING"]), Script("claude-opus-5-5", ["NOTHING"])), ASK)
    assert reply.card is None and reply.typed == (ASK.question,) and reply.reason == "nothing"
    off = fl.Answer(False, reason="ai_out")
    e = engine(Script("claude-haiku-5-5", [off]), Script("claude-opus-5-5", [off]))
    _, reply = asked(e, ASK)
    assert (reply.held, reply.typed) == ("off_record", ()) and e.directs == [ASK]
    assert e.messages == []                                              # never the room's conversation


def test_a_question_said_again_takes_the_earlier_answers_place():
    first = wake.Direct("gregorovich", "what's something I should ask the first speaker?", "...", said=283.3)
    again = wake.Direct("gregorovich", "What's something I should ask the first speaker tomorrow?", "...", said=294.2,
                        alone=True)                                     # "Hey Grigorevich." first, then the question
    other = wake.Direct("gregorovich", "who is she?", "...", said=290.0)
    assert wake.restates(again, first) and not wake.restates(other, first)
    assert not wake.restates(wake.Direct("phosphor", again.question, "...", said=294.2), first)
    assert not wake.restates(wake.Direct("gregorovich", again.question, "...", said=310.0), first)
    decide = Slow("claude-haiku-5-5", [QUICK, QUICK], 0.05)
    compose = Slow("claude-opus-5-5", [FULL, FULL], 0.4)
    e = engine(decide, compose)

    async def go():
        e.direct(first)
        e.poll(0.0)
        await asyncio.sleep(0.2)                                   # its quick card is up
        e.direct(again)
        e.poll(0.0)
        return await e.drain()
    out = asyncio.run(go())
    starts = [x.key for x in out if isinstance(x, fl.engines.Started)]
    shown = [(x.key, x.replaces, x.card["text"] if x.card else x.held) for x in out
             if not isinstance(x, fl.engines.Started)]
    k1, k2 = starts
    assert (k1, None, QUICK.split('"text": "')[1][:-2]) in shown          # the first quick card showed
    assert (None, k1, "superseded") in shown                               # its writer's card never does
    assert (k2, k1, QUICK.split('"text": "')[1][:-2]) in shown             # the second takes its place
    assert any(x[0] is None and x[1] == k2 and x[2] != "superseded" for x in shown)


def test_the_notice_says_ask_it_again():
    assert protocol.no_answer("what should I ask?", "nothing", said=True).endswith("Ask it again.")


# --- his day ---------------------------------------------------------------------------------------------------------

def programme_module(monkeypatch, module):
    """`familiar.programme` stood in for by `module`, to see what the direct turn asks of it."""
    import familiar
    monkeypatch.setitem(sys.modules, "familiar.programme", module)
    monkeypatch.setattr(familiar, "programme", module, raising=False)


def test_the_request_carries_the_programme_and_the_clock(tmp_path, monkeypatch):
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "on")
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-03T22:00:00-08:00")
    stable, now = wake.programme_text(wake.dt.datetime.fromisoformat("2026-12-03T22:00:00-08:00"))
    assert stable.startswith("[familiar: the programme]") and "Teodor Kask: Salt and Signal" in stable
    assert "Dagny Ferreol" in stable                                         # the whole of it, Sunday's too
    assert now.startswith("[familiar: the clock] It is Thursday December 3, 10:00 PM Pacific.")
    assert "Tomorrow, Friday December 4, opens with" in now and now.endswith("\n\n")
    decide = Script("claude-haiku-5-5", [QUICK])
    asked(engine(decide), ASK)
    first, second = decide.requests[0]["messages"][0]["content"]
    assert first["text"].endswith(stable) and first["cache_control"]
    assert "Never say you lack the schedule" in first["text"]
    assert second["text"].startswith(now)
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "off")                      # the switch keeps it out of this turn too
    assert wake.programme_text(wake.dt.datetime.fromisoformat("2026-12-03T22:00:00-08:00")) == ("", "")
    off = Script("claude-haiku-5-5", [QUICK])
    asked(engine(off), ASK)
    assert "programme" not in json.dumps(off.requests[0]["messages"]) and "Teodor Kask" not in json.dumps(
        off.requests[0]["messages"])


def test_the_direct_turn_asks_the_programme_module_for_both_texts():
    seam = types.SimpleNamespace(for_turn=lambda at, personal=True: ("PROGRAMME\n", f"NOW picks={personal}"))
    at = wake.dt.datetime.fromisoformat("2026-12-03T22:00:00-08:00")
    with pytest.MonkeyPatch.context() as mp:
        programme_module(mp, seam)
        assert wake.programme_text(at, personal=False) == ("PROGRAMME", "NOW picks=False\n\n")
        first = wake.turn(wake.Direct(wake.GREGOROVICH, "who is next?", "Hey GregorOvich, who is next?"),
                          "GregorOvich", "", "NOW\n\n", "PROGRAMME")[0]["text"]
        assert first.endswith("PROGRAMME") and "Never say you lack the schedule" in first
        seam.for_turn = lambda at, personal=True: ("", "")    # FAMILIAR_PROGRAMME off, or no programme
        assert wake.programme_text(at) == ("", "")
        first = wake.turn(wake.Direct(wake.GREGOROVICH, "who is next?", "Hey GregorOvich, who is next?"),
                          "GregorOvich", "", "", "")[0]["text"]
        assert "schedule" not in first

        def broken(at, personal=True):
            raise OSError("the people file went away")
        seam.for_turn = broken                                # a programme not read costs it, never the ask
        assert wake.programme_text(at) == ("", "")


# --- review of 6924467 (familiar-merge, Thu Dec 3, 10:54 AM: K1 to K5; reproductions by Fable and Astra) -------------

@pytest.mark.parametrize("first, second", [                             # K1: a follow-up is a question of its own
    ("who is speaking next?", "who is speaking after that?"),
    ("who is the first speaker?", "who is the second speaker?"),
    ("what is she working on?", "what is he working on?"),
    ("what should I ask Teodor?", "what should I ask Dagny?"),
    ("what should I ask the first speaker tomorrow?", "what should I ask the second speaker tomorrow?"),
    ("who is speaking?", "who is speaking after that?"),
    ("where is lunch?", "when is lunch?"),                               # review of f08534c: the same words but one
    ("where is Teodor speaking?", "when is Teodor speaking?"),
    ("who is she?", "where is she from?"),
    ("what is she working on?", "who is she working with?"),
    ("what is this talk about?", "who is this talk by?"),
    ("who is he?", "who is he with?"),
    ("who is speaking next?", "what about tomorrow?"),
    ("what is Teodor's talk about?", "what is Teodor's other talk about?"),
    ("who is speaking in room B?", "who is speaking in room B tomorrow?"),
    ("tell me about Teodor's talk.", "tell me more about Teodor's talk."),
])
def test_a_different_question_is_not_the_first_said_again(first, second):
    a = wake.Direct("phosphor", first, "...", said=100.0)
    b = wake.Direct("phosphor", second, "...", said=112.0)
    assert not wake.restates(b, a)
    if "other" in second or "more" in second:                            # asking past the first answer: never again
        assert not wake.restates(wake.Direct("phosphor", second, "...", said=112.0, alone=True), a)


@pytest.mark.parametrize("first, second, alone", [
    ("what's something I should ask the first speaker?", "What's something I should ask the first speaker tomorrow?",
     True),                                                              # Dec 3: the name called alone first
    ("who is speaking next?", "Who's speaking next?", False),
    ("what should I ask Teodor?", "So what should I ask Teodor?", False),
    ("what should I ask Teodor?", "um, what should I ask Teodor?", False),
])
def test_the_same_question_said_again_still_is(first, second, alone):
    assert wake.restates(wake.Direct("phosphor", second, "...", said=112.0, alone=alone),
                         wake.Direct("phosphor", first, "...", said=100.0))


def test_dec_3_through_the_desk_the_name_called_alone_then_the_question_again():
    desk = fhelp.Desk()
    (first,), _ = heard(desk, "Hey Grigorovich, what's something I should ask the first speaker?", 283.3, 1)
    assert heard(desk, "Hey Grigorevich.", 293.0, 2) == ([], True)
    (again,), _ = heard(desk, "What's something I should ask the first speaker tomorrow?", 294.2, 3)
    assert not first.alone and again.alone and wake.restates(again, first)
    (other,), _ = heard(desk, "Hey Grigorovich, what's something I should ask the second speaker tomorrow?", 300.0, 4)
    assert not wake.restates(other, again)


STARTERS = ["am I late for the talk", "are we late for the talk", "is it recording", "may I ask you something",
            "should I ask about her paper", "was that the last talk"]


@pytest.mark.parametrize("name, agent", [("Grigorovich", "gregorovich"), ("Phosphor", "phosphor"),
                                         ("Familiar", "familiar")])
@pytest.mark.parametrize("words", STARTERS)
@pytest.mark.parametrize("stop", ["?", ""])
def test_every_question_opener_wakes_with_no_comma(name, agent, words, stop):   # K4
    line = f"Hey {name} {words}{stop}"
    woke = wake.read(line)
    assert woke is not None and woke.agent == agent and woke.words == f"{words}{stop}"
    out, mine = heard(fhelp.Desk(), line, 0.0, 1)
    assert mine and len(out) == 1
    assert isinstance(out[0], fhelp.Ask if agent == "familiar" else wake.Direct)


@pytest.mark.parametrize("line", ["Hey familiar should be for app and system level stuff.",
                                  "Hey Phosphor is great.", "Hey Phosphor is the best.", "Hey Familiar was fun",
                                  "He said hey Phosphor is it recording?",
                                  "So hey, Phosphor is a great name, isn't it?",       # review of f08534c
                                  "Hey, Familiar is the app you built, right?", "Hey, Familiar is the app you built?",
                                  "Hey Fisher are you coming?", "Hey Fisher, are you coming?", "Hi Foster, welcome."])
def test_an_opener_that_asks_nothing_wakes_nothing(line):
    assert wake.read(line) is None


def test_the_writers_card_does_not_wait_for_a_slow_quick_call():           # K3
    decide, compose = Slow("claude-haiku-5-5", [QUICK], 1.5), Script("claude-opus-5-5", [FULL])
    e = engine(decide, compose)
    got: dict = {}

    async def go():
        t0 = time.monotonic()
        e.ready = lambda: got.setdefault("at", time.monotonic() - t0)
        e.direct(ASK)
        e.poll(0.0)
        return await e.drain()
    out = asyncio.run(go())
    assert got["at"] < 1.0, f"the writer answered at once; its card went out after {got['at']:.2f} s"
    started, reply, late = out
    assert reply.key == started.key and reply.card["kind"] == "question" and [r["step"] for r in reply.rows] == [
        "write"] and reply.typed == (ASK.question,)
    assert isinstance(late, fl.engines.Decision) and late.key == started.key and late.row == {}
    assert [c["step"] for c in late.calls] == ["quick"]                     # its row, when it ends; logged only
    assert [(m["step"], m["reason"]) for m in late.unshown] == [("quick", "replaced")]


def test_the_early_and_writer_replies_owe_the_question():                    # K2, in the engine
    decide, compose = Slow("claude-haiku-5-5", [QUICK], 0.05), Slow("claude-opus-5-5", [FULL], 0.3)
    started, early, writer = asked(engine(decide, compose), ASK)
    assert early.typed == (ASK.question,) and writer.typed == (ASK.question,) and writer.replaces == started.key


# K2, K5: through the server

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from test_w5_server import START, barrier, next_of  # noqa: E402

from familiar import server  # noqa: E402


def scripted(decide, compose=None):
    return lambda info: fl.SessionListener(engine(decide, compose))


def serve(tmp_path, monkeypatch, factory, scenario):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def go():
        hub = server.Hub(None, factory)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(hub, client)
    asyncio.run(go())


async def spoken(hub, sid, text, at):
    await hub.live[sid].emit_line({"text": text, "audio_start": at, "audio_end": at + 3.0, "final": True})


async def off_while_answered(hub, client, decide_s: float = 0.2) -> list:
    """He asks, goes off the record while both answers come, and comes back: what he was sent."""
    ws = await client.ws_connect("/ws")
    await ws.send_json(START)
    sid = (await next_of(ws, "started"))["session_id"]
    seen: list = []
    await spoken(hub, sid, "Hey Grigorovich, what should I ask the first speaker?", 0.0)
    await next_of(ws, "listener", seen, state="thinking", trigger="direct")
    await ws.send_json({"type": "ai_out"})
    await asyncio.sleep(1.0)                                              # both answers end while he is off
    off = [m for m in seen if m["type"] == "card"]
    await ws.send_json({"type": "ai_in"})
    await barrier(ws, seen)
    await asyncio.sleep(0.5)
    await barrier(ws, seen)
    await ws.send_json({"type": "stop"})
    await next_of(ws, "stopped", seen)
    assert off == [], f"shown while off the record: {off}"
    return [m for m in seen if m["type"] == "card"]


def test_off_the_record_while_both_answers_come_owes_one_notice(tmp_path, monkeypatch):
    decide, compose = Slow("claude-haiku-5-5", [QUICK], 0.2), Slow("claude-opus-5-5", [FULL], 0.5)

    async def scenario(hub, client):
        cards = await off_while_answered(hub, client)
        assert [c["kind"] for c in cards] == ["notice"] and "Ask it again." in cards[0]["text"], cards

    serve(tmp_path, monkeypatch, scripted(decide, compose), scenario)


def test_off_the_record_then_the_writer_fails_owes_one_notice(tmp_path, monkeypatch):
    decide = Slow("claude-haiku-5-5", [QUICK], 0.2)
    compose = Slow("claude-opus-5-5", [fl.Answer(False, reason="error", status=500)], 0.5)

    async def scenario(hub, client):
        cards = await off_while_answered(hub, client)
        assert [c["kind"] for c in cards] == ["notice"], cards

    serve(tmp_path, monkeypatch, scripted(decide, compose), scenario)


def test_off_the_record_before_any_answer_owes_the_notice(tmp_path, monkeypatch):
    decide, compose = Slow("claude-haiku-5-5", ["NOTHING"], 0.2), Slow("claude-opus-5-5", [FULL], 0.5)

    async def scenario(hub, client):
        cards = await off_while_answered(hub, client)
        assert [c["kind"] for c in cards] == ["notice"] and "Ask it again." in cards[0]["text"], cards

    serve(tmp_path, monkeypatch, scripted(decide, compose), scenario)


@pytest.mark.parametrize("first, second", [("who is speaking next?", "who is speaking after that?"),
                                           ("where is lunch?", "when is lunch?")])
def test_a_follow_up_answer_does_not_take_the_first_answers_place(tmp_path, monkeypatch, first, second):   # K1
    a1 = '{"kind": "answer", "text": "Teodor Kask, at 5:10 PM on Stage 1."}'
    a2 = '{"kind": "answer", "text": "Dagny Ferreol, at 5:40 PM on Stage 1."}'
    decide = Script("claude-haiku-5-5", [a1, a2])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, f"Hey Phosphor, {first}", 0.0)
        one = await next_of(ws, "card", seen, kind="answer")
        await spoken(hub, sid, f"Hey Phosphor, {second}", 9.0)
        two = await next_of(ws, "card", seen, kind="answer")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert one["text"].startswith("Teodor") and two["text"].startswith("Dagny")
        assert "replaces" not in two, f"the second answer replaces the first: {two}"

    serve(tmp_path, monkeypatch, scripted(decide), scenario)


def test_a_rating_of_a_direct_notice_is_not_the_room_listeners(tmp_path, monkeypatch):   # K5
    decide, compose = Script("claude-haiku-5-5", ["NOTHING"]), Script("claude-opus-5-5", ["NOTHING"])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await spoken(hub, sid, "Hey Grigorovich, what should I ask the first speaker?", 0.0)
        notice = await next_of(ws, "card", seen, kind="notice")
        live = hub.live[sid]
        assert notice["id"] in live.direct_ids
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        assert notice["id"] in server.direct_ids_in(live.session)           # rebuilt from the files on revive

    serve(tmp_path, monkeypatch, scripted(decide, compose), scenario)
