"""(w22) P1: every conversation is read for promises and people met when it breaks up, cue or no cue (PROTOCOL.md,
"P1: promises and introductions"). Every person and line here is made up; the model is the room's fake."""
import json

import pytest
from harness import Room, turns

LEDGER = "[familiar: people met and promises]"
ON = {"FAMILIAR_MET": "on", "FAMILIAR_PROMISES": "on", "FAMILIAR_AFTERGLOW_QUIET": "30",
      "FAMILIAR_AFTERGLOW_SETTLE": "1"}


def found(person: str, what: str, quote: str) -> str:
    return json.dumps({"met": [], "promises": [{"person": person, "owner": "atin", "what": what, "quote": quote}]})


CHAT = turns((0.5, 2.0, "Hi, Juno. How was the walk through the old orchard this morning?"),
             (2.5, 5.0, "Long and muddy, but I finally found the grafted pear everyone talks about."),
             (5.5, 7.0, "I'll send you the paper on Signal."))


@pytest.mark.room(stt=CHAT, env=ON,
                  replies={LEDGER: found("Juno", "send Juno the paper on Signal", "I'll send you the paper on Signal")})
async def test_a_conversation_that_ends_in_a_promise_keeps_one_when_it_breaks_up(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(45.0)                      # the last line, then 38 s of quiet on the audio clock
        card = await phone.wait("card", kind="remember")
        await phone.stop()
    assert card["text"].startswith("Promise") and len(card["promises"]) == 1
    assert [r["what"] for r in room.rows("promises")] == ["send Juno the paper on Signal"]
    asked = room.model.asked(LEDGER)
    assert len(asked) == 1 and "read again whole" in json.dumps(asked[0]["messages"][-1])
    assert [r["boundary"] for r in room.rows("ledger") if "boundary" in r] == ["quiet"]


QUIET = turns((0.5, 3.0, "The pear map is nearly done and the last two rows only need their names copied across."),
              (3.5, 6.0, "Lovely, the finished map will be waiting in your inbox before the evening is over."))


@pytest.mark.room(stt=QUIET, env=ON, replies={LEDGER: found(
    "", "send them the finished pear map", "the finished map will be waiting in your inbox")})
async def test_a_promise_that_sounds_like_none_is_found_at_end(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(7.0)
        await phone.heard(QUIET[-1]["text"])
        await phone.stop()
    assert [r["what"] for r in room.rows("promises")] == ["send them the finished pear map"]
    assert [r["boundary"] for r in room.rows("ledger") if "boundary" in r] == ["end"]
