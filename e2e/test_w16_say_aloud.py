"""(w16, F61) SAY OUT LOUD on any card (PROTOCOL.md, `say_aloud`): his press says the card's own text as written, and
nothing is said aloud without it; a card that is not a sentence for the room (a notice) is never said."""
import datetime as dt

import pytest
from harness import Room, reply

ANSWER = "The second half carries it."
ON = {"FAMILIAR_SAY_CARDS": "on"}   # the deploy's default is off since Dec 5; off, `say_aloud` is refused `off`


@pytest.mark.room(env=ON, replies={"which half": reply("answer", ANSWER)})
async def test_a_cards_own_text_is_said_aloud_only_on_his_press_and_a_notice_never(room: Room):
    async with room.phone() as phone:
        await phone.start()
        status = await phone.wait("status")
        _, (card,) = await phone.say("which half carries the story?")
        await phone.never("speak", 0.5)                            # a card alone says nothing
        await phone.send(type="say_aloud", id=card["id"], ref="press1")
        speak = await phone.wait("speak", ref="press1")
        began = dt.datetime.now().astimezone()
        await phone.send(type="spoken", id=speak["id"], started_at=began.isoformat(timespec="milliseconds"),
                         ended_at=(began + dt.timedelta(seconds=2)).isoformat(timespec="milliseconds"))
        await phone.wait("event", kind="spoken", line_id=speak["id"])
        _, (notice,) = await phone.say("anything to add?")
        mark = phone.mark()
        await phone.send(type="say_aloud", id=notice["id"], ref="press2")
        refused = await phone.wait("say_aloud", since=mark, ref="press2")
        await phone.never("speak", 0.5, since=mark)
        await phone.stop()

    assert status["say_cards"] is True
    assert (speak["card"], speak["text"], speak["agent"]) == (card["id"], ANSWER, "gregorovich")
    assert (notice["kind"], refused["error"]) == ("notice", "not_aloud")
    said = [(e["kind"], e.get("card_id"), e.get("line_id")) for e in room.rows("events")
            if e["kind"] in ("speak", "spoken")]
    assert said == [("speak", card["id"], speak["id"]), ("spoken", card["id"], speak["id"])]
    assert room.rows("proposals") == []                            # no offer was made of it: the card is the line
