"""The agent listening to the room: when it is asked, what it is shown, and when its answer is not (PROTOCOL.md,
`listener`, `requests.jsonl`, `unshown.jsonl`, the card gap). Speech is scripted; audio goes faster than real time, so
what waits on the clock is only the 1.5 s of quiet that makes a pause."""
import pytest
from harness import DECIDER, Room, reply, turns

ORCHARD = turns((0.5, 6.5, "My grandmother planted the orchard on the hill."),
                (7.0, 12.5, "She kept bees between the old rows."),
                (13.0, 19.0, "Every autumn the whole street came to press cider."))
LONG_TALK = turns((0.5, 47.0, "The lighthouse keeper logged every ship that passed, year after year, "
                              "and the logbooks now sit in a museum."))


@pytest.mark.room(stt=ORCHARD, replies={"planted the orchard": reply("comment", "Ask what the bees pollinated.")})
async def test_after_enough_speech_and_a_pause_the_agent_is_asked_and_its_card_shown(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        await phone.heard("Every autumn the whole street came to press cider.")
        thinking = await phone.wait("listener", state="thinking")
        done = await phone.wait("listener", state="done", id=thinking["id"])
        card = await phone.wait("card")
        await phone.never("listener", 0.5, since=phone.seen.index(done) + 1, state="thinking")
        await phone.stop()
    assert thinking["trigger"] == "pause"
    assert (card["kind"], card["text"]) == ("comment", "Ask what the bees pollinated.")
    assert (done["outcome"], done["held"], done["card_id"]) == ("card", None, card["id"])
    assert [c["model"] for c in done["calls"]] == [DECIDER]
    rows = room.rows("requests")
    assert [(r["trigger"], r["step"], r["card_id"], r["listener_id"]) for r in rows] == [
        ("pause", "decide", card["id"], thinking["id"])]
    for line in ("My grandmother planted the orchard", "She kept bees", "press cider"):
        assert line in room.model.said_to_it()
    assert room.rows("unshown") == []


@pytest.mark.room(stt=LONG_TALK,
                  replies={"lighthouse keeper": reply("fact", "Lighthouse logbooks are kept for decades.")})
async def test_a_long_stretch_of_speech_asks_the_agent_without_waiting_for_a_pause(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(48.0)
        thinking = await phone.wait("listener", state="thinking")
        done = await phone.wait("listener", state="done", id=thinking["id"])
        card = await phone.wait("card")
        await phone.stop()
    assert thinking["trigger"] == "interval"
    assert (card["kind"], done["outcome"], done["card_id"]) == ("fact", "card", card["id"])
    assert [r["trigger"] for r in room.rows("requests")] == ["interval"]
    assert "The lighthouse keeper logged every ship" in room.model.said_to_it()


@pytest.mark.room(stt=ORCHARD)
async def test_when_the_agent_has_nothing_to_say_no_card_is_shown(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        thinking = await phone.wait("listener", state="thinking")
        done = await phone.wait("listener", state="done", id=thinking["id"])
        await phone.never("card", 0.5)
        await phone.stop()
    assert (done["outcome"], done["held"], done["card_id"], done["reason"]) == ("pass", None, None, None)
    assert room.rows("cards") == []
    assert [(u["reason"], u["trigger"], u["listener_id"]) for u in room.rows("unshown")] == [
        ("nothing", "pause", thinking["id"])]
    assert [(r["trigger"], r["card_id"]) for r in room.rows("requests")] == [("pause", None)]
    assert room.model.requests, "the agent was never asked, so its silence proves nothing"


FIRST_THEN_SECOND = [*ORCHARD, *turns((21.0, 67.0, "The lighthouse stands where the river meets the sea, "
                                                    "and its lamp was lit by hand."))]


@pytest.mark.room(stt=FIRST_THEN_SECOND, replies={
    "planted the orchard": reply("comment", "Ask what the bees pollinated."),
    "lighthouse stands": reply("comment", "Ask who tends the lamp now."),
    "who built": reply("answer", "A harbour board built it in 1870.")})
async def test_a_second_card_inside_the_card_gap_is_held_but_a_typed_line_is_answered(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        first = await phone.wait("card")
        await phone.hear(47.0)
        held = await phone.wait("listener", state="done", held="card_gap")
        assert phone.all("card") == [first]
        done, cards = await phone.say("who built it?")
        await phone.stop()
    assert (held["outcome"], held["card_id"]) == ("held", None)
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", "A harbour board built it in 1870.")]
    assert done["outcome"] == "card"
    assert [c["kind"] for c in room.rows("cards")] == ["comment", "answer"]
    assert [(u["reason"], u["trigger"]) for u in room.rows("unshown")] == [("card_gap", "interval")]
    assert "Ask who tends the lamp now." in room.rows("unshown")[0]["text"]
    assert [r["trigger"] for r in room.rows("requests") if r["step"] == "decide"] == ["pause", "interval", "say"]


@pytest.mark.room(stt=turns((0.5, 9.5, "The ferry timetable changed on Monday."),
                            (11.0, 19.5, "Nobody posted the new times at the pier.")),
                  replies={"ferry timetable": reply("comment", "Ask where the new times are posted.")})
async def test_speech_too_short_to_ask_about_is_kept_for_the_next_pause(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(10.0)
        await phone.heard("The ferry timetable changed on Monday.")
        mark = phone.mark()
        await phone.never("listener", 3.0, since=mark)             # a pause is 1.5 s and the server ticks each second
        assert room.model.requests == []
        await phone.hear(10.0)
        thinking = await phone.wait("listener", state="thinking")
        card = await phone.wait("card")
        await phone.stop()
    assert thinking["trigger"] == "pause" and card["kind"] == "comment"
    said = room.model.said_to_it()
    assert "The ferry timetable changed" in said and "Nobody posted the new times" in said
    assert len(room.model.requests) == 1
