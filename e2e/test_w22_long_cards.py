"""Day 2 (w22 D1): card length goes by lane (PROTOCOL.md, "D1: longer cards"). What he types is answered as long as it
needs, whole in one card; the quick model's room card stays under 40 words; the deeper look's may run to 120. Every
line here is made up."""
import json

import pytest
from harness import Room, reply, turns


def prose(words: int) -> str:
    """Made-up sentences, `words` words in all."""
    sentence = "The keeper trimmed the lamp wick before the ferry came in."
    out = " ".join([sentence] * (words // len(sentence.split()) + 1)).split()[:words]
    return " ".join(out).rstrip(".") + "."


TALK = turns((0.5, 47.0, "The lighthouse keeper logged every ship that passed, year after year, and the logbooks now "
                         "sit in a museum."))


@pytest.mark.room(replies={"lamp room": reply("answer", prose(220))})
async def test_a_typed_line_with_a_220_word_answer_gets_it_whole_in_one_card(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("What did the keepers hold in the lamp room?")
        await phone.stop()
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", prose(220))] and "long" not in cards[0]
    assert (done["outcome"], done["card_id"], done["reason"]) == ("card", cards[0]["id"], None)
    assert "again" not in [r["step"] for r in room.rows("requests")], "it fit: never asked once more"
    assert room.rows("cards") == cards and room.rows("unshown") == []


@pytest.mark.room(stt=TALK, replies={"lighthouse keeper": reply("fact", prose(60))})
async def test_a_60_word_card_of_the_quick_model_is_still_too_long(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(48.0)
        done = await phone.wait("listener", state="done")
        await phone.stop()
    assert (done["outcome"], done["reason"], done["card_id"]) == ("dropped", "too_long", None)
    assert room.rows("cards") == []


@pytest.mark.room(stt=TALK, replies={"the deeper look": json.dumps({"facet": "point", "text": prose(110)})},
                  env={"FAMILIAR_DEEP": "on", "FAMILIAR_DEEP_EVERY": "30", "FAMILIAR_DEEP_GAP": "0"})
async def test_a_110_word_deeper_card_is_shown(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(48.0)
        card = await phone.wait("card", deep=True)
        await phone.stop()
    assert (card["kind"], card["text"], card["facet"]) == ("comment", prose(110), "point")
