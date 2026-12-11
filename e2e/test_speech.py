"""The agent never speaks aloud (Atin, Sat Dec 5: "remove speaking aloud"; PROTOCOL.md, `speak`): a line it would say is
an ordinary card he reads, in either mode, and nothing he does to that card makes the server send a `speak`."""
import pytest
from harness import Room, reply, turns

LINE = "Ask her what the garden taught her."
ROOM = {"replies": {"what should I say": reply("say", LINE)}}
CIDER = "Ask her who pressed the first cider."
GARDEN = turns((0.5, 6.5, "My grandmother planted the garden on the hill."),
               (7.0, 12.5, "She kept bees between the old rows."),
               (13.0, 19.0, "Every autumn the whole street came to press cider."))


def nothing_spoken(room: Room) -> None:
    assert [e for e in room.rows("events") if e["kind"] in ("speak", "proposal_closed")] == []
    assert room.rows("proposals") == []


@pytest.mark.parametrize("mode", ["casual", "talk"])
@pytest.mark.room(**ROOM)
async def test_a_line_he_asks_for_is_an_answer_card_and_a_keep_on_it_speaks_nothing(room: Room, mode: str):
    async with room.phone() as phone:
        await phone.start(mode=mode)
        done, cards = await phone.say("what should I say to her?")
        assert [(c["kind"], c["text"], c["would_say"]) for c in cards] == [("answer", LINE, True)]
        assert (done["outcome"], done["card_id"], done["proposal_id"]) == ("card", cards[0]["id"], None)
        await phone.react(cards[0]["id"], "keep")                  # the old SAY IT
        await phone.never("speak", 0.5)
        await phone.never("proposal", 0)
        assert phone.all("status")[-1]["speaker"] is False
        await phone.stop()
    nothing_spoken(room)


@pytest.mark.room(stt=GARDEN, replies={"press cider": reply("say", CIDER)})
async def test_a_line_the_agent_offers_from_the_room_is_a_comment_card(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        card = await phone.wait("card", text=CIDER)
        await phone.never("speak", 0.5)
        await phone.never("proposal", 0)
        await phone.stop()
    assert (card["kind"], card["would_say"]) == ("comment", True) and "ref" not in card
    nothing_spoken(room)


@pytest.mark.room(**ROOM)
async def test_off_the_record_a_line_to_say_is_held_and_the_session_stays_silent(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="ai_out")
        await phone.wait("event", kind="ai_out")
        await phone.send(type="say", text="what should I say to her?")
        await phone.never("card", 1.0)
        await phone.never("speak", 0, since=0)
        await phone.stop()
    nothing_spoken(room)
