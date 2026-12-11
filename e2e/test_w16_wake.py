"""Wake words (PROTOCOL.md, w16): "hey GregorOvich" and "hey Phosphor" said in the room are direct questions, answered
at once in that agent's voice (a quick card, then the writer's in its place); "hey Familiar" is his words to the app;
talk about the wake words is the room's."""
import json

import pytest
from harness import CANON, CANON_PHOSPHOR, COMPOSER, DECIDER, Room, lib, reply, turns

ROOM = "Welcome to the first session, everyone."
ASKED = "Hey Grigorovich, what should I ask the first speaker?"
QUICK = "Ask her what she means by known."
FULL = "What would change your mind about what is known?"


@pytest.mark.room(
    stt=turns((0.5, 3.0, ROOM), (4.0, 7.0, ASKED)),
    replies={COMPOSER: reply("question", FULL), "first speaker": reply("answer", QUICK)})
async def test_hey_gregorovich_is_answered_at_once_and_the_writers_card_takes_the_quick_ones_place(room: Room):
    room.model.delays[COMPOSER] = 1.0                 # the writer comes second, as Opus does after Haiku
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(8.0)
        line = await phone.heard(ASKED)
        thinking = await phone.wait("listener", state="thinking", trigger="direct")
        quick = await phone.wait("card", kind="answer")
        full = await phone.wait("card", kind="question")
        await phone.wait("listener", state="done", outcome="card", card_id=full["id"])
        await phone.stop()
    assert (quick["text"], quick["agent"]) == (QUICK, "gregorovich") and quick["id"] != full["id"]
    assert (full["text"], full["agent"], full["replaces"]) == (FULL, "gregorovich", quick["id"])
    assert thinking["at"] >= line["emitted_at"]
    direct = [r for r in room.rows("requests") if r["trigger"] == "direct"]
    assert sorted((r["step"], r["model"]) for r in direct) == [("quick", DECIDER), ("write", COMPOSER)]
    for request in room.model.asked("first speaker"):  # the wake line went to no request of the room's listener
        turn = json.dumps(request["messages"], ensure_ascii=False)
        assert "[familiar: a direct question]" in turn and ROOM in turn   # the room's lines before it ride along
        assert lib.system_text(request) == CANON.read_text()
    assert [c["id"] for c in room.rows("cards")] == [quick["id"], full["id"]]


@pytest.mark.room(
    stt=turns((0.5, 4.0, "Hey Phosphor, can you say out loud one thing I should ask her?")),
    replies={"say out loud": reply("say", "What would you unlearn first?")})
async def test_hey_phosphor_asked_to_say_something_answers_with_a_card_in_phosphors_voice(room: Room):
    async with room.phone() as phone:
        await phone.start()                           # a GregorOvich session
        await phone.hear(5.0)
        card = await phone.wait("card", kind="answer")
        await phone.react(card["id"], "keep")
        await phone.never("speak", 0.5)               # (Dec 5) nothing is spoken: the line is a card he reads
        await phone.never("proposal", 0)
        await phone.stop()
    assert (card["text"], card["agent"], card["would_say"]) == ("What would you unlearn first?", "phosphor", True)
    assert len(phone.all("card", kind="answer")) == 1    # a line to say is never shown as a quick card first
    asked = room.model.asked("say out loud")
    assert asked and all(lib.system_text(r) == CANON_PHOSPHOR.read_text() for r in asked)


@pytest.mark.room(
    stt=turns((0.5, 4.0, "Hey Familiar, how do I end a session?")),
    replies={"how do I end a session": reply("answer", "Tap Menu at the top left, then End.")})
async def test_hey_familiar_is_an_app_question(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(5.0)
        card = await phone.wait("card", kind="help")
        await phone.stop()
    assert card["text"] == "Tap Menu at the top left, then End."
    assert [r["trigger"] for r in room.rows("requests")] == ["help"]


@pytest.mark.room(
    stt=turns((0.5, 4.0, "I think hey Grigorevich, hey Fosper, and hey familiar."),
              (4.5, 8.0, "He said, hey Phosphor, what is next?")))
async def test_talk_about_the_wake_words_is_the_rooms(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(9.0)
        await phone.heard("He said, hey Phosphor, what is next?")
        await phone.never("listener", 1.5, trigger="direct")
        await phone.stop()
    assert not [r for r in room.rows("requests") if r["trigger"] in ("direct", "help")]
    assert not (room.session() / "feedback.jsonl").exists()
