"""(w15) The conference's rules as a person in the room meets them: a speaker asks for no AIs and Familiar asks Atin on
a card; it never leaves on its own (Atin, Dec 3, 9:16 AM: "those sorts of state change actions require user interface
on a card"). His LEAVE takes it off the record, everything said before the leave stays a normal recording (8:22 AM),
and only his tap brings it back (PROTOCOL.md, "The conference's rules")."""
import pytest
from harness import Room, turns

ROOM = turns((0.5, 2.0, "Welcome to the morning circle."),
             (2.0, 3.0, "A world without AIs is hard to imagine now."),
             (4.0, 6.0, "Before we begin, no AIs in this session please."),
             (6.0, 7.0, "Said before he answered."),
             (8.5, 9.5, "Said after he left."))
KEPT = ["Welcome to the morning circle.", "A world without AIs is hard to imagine now.",
        "Before we begin, no AIs in this session please.", "Said before he answered."]
AFTER = "Said after he left."


def lines(msgs: list[dict]) -> list[str]:
    return [m["text"] for m in msgs if m.get("type") == "transcript"]


@pytest.mark.room(stt=ROOM)
async def test_a_speaker_asks_for_no_ais_familiar_asks_him_and_leaves_on_his_tap(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(8.0)                           # on the record throughout: every frame is taken
        ask = await phone.wait("event", kind="no_ais_ask")
        await phone.heard("Said before he answered.")   # still hearing until he answers
        await phone.never("event", 0.5, kind="ai_out")  # never out on its own
        mark = phone.mark()
        await phone.send(type="ai_out", reason="no_ais", by=ask["by"], heard=ask["heard"], at=ask["requested_at"])
        out = await phone.wait("event", since=mark, kind="ai_out")   # his LEAVE on the card
        await phone.wait("status", since=mark, ai_out=True, ai_out_reason="no_ais")
        await phone.hear(2.0, acked=False)              # audio sent after the leave is not taken
        phone.samples = out["samples"]                  # the phone records nothing while out either
        await phone.never("transcript", 1.0, text=AFTER)
        async with room.phone() as viewer:
            await viewer.watch(phone.session_id)
            late = lines(viewer.seen)
        mark = phone.mark()
        await phone.send(type="ai_in")                  # BACK ON THE RECORD: his tap only
        await phone.wait("event", since=mark, kind="ai_in")
        await phone.wait("status", since=mark, ai_out=False)
        await phone.hear(1.0)                           # audio is taken again
        await phone.stop()
        async with room.phone() as reader:              # the session read from disk
            await reader.watch(phone.session_id)
            disk = lines(reader.seen)
    assert ask["by"] == "server" and "no ais" in ask["heard"] and "reason" not in ask
    assert (out["reason"], out["by"], out["heard"]) == ("no_ais", "server", ask["heard"])
    assert lines(phone.seen) == KEPT and late == KEPT and disk == KEPT
    assert [r["text"] for r in room.rows("transcript")] == KEPT
    assert AFTER not in room.model.said_to_it()
