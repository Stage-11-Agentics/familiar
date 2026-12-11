"""W22 C1, conversation mode: a guest talks with GregorOvich through Atin's phone (Atin, Sat Dec 5, 1:02 AM: guests
read the answer; the full instance). Each turn is a `say` with `converse`, answered on the agent's own canon as a card
for the guest screen; the room's quick lane shows nothing while it is open, and going off the record closes it."""
import pytest
from harness import CANON, COMPOSER, Room, reply, turns

from familiar import converse

ROOM_TALK = turns((0.5, 6.5, "My grandmother planted the orchard on the hill."),
                  (7.0, 12.5, "She kept bees between the old rows."),
                  (13.0, 19.0, "Every autumn the whole street came to press cider."))
FIRST = "What is your favourite kind of lantern?"
SECOND = "And where do moths go in winter?"
ANSWER_1 = "Paper lanterns: the light comes through softened, like a room remembering a fire."
ANSWER_2 = "Many shelter as eggs or pupae under bark and leaf litter until spring."


@pytest.mark.room(stt=ROOM_TALK, env={"FAMILIAR_CONVERSE": "on"},
                  replies={"favourite kind of lantern": ANSWER_1, "moths go in winter": ANSWER_2,
                           "planted the orchard": reply("comment", "Ask what the bees pollinated.")})
async def test_a_guest_talks_with_gregorovich_and_the_room_holds_its_cards(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="converse", id="v1", on=True, agent="gregorovich", at="2026-12-05T10:30:00.000-08:00")
        assert (await phone.wait("converse", id="v1"))["state"] == "open"
        await phone.send(type="say", text=FIRST, ref="g1", converse="v1", heard=True)
        first = await phone.wait("card", converse="v1", ref="g1")
        await phone.hear(20.0)                                     # the room talks meanwhile: its card is held
        done = await phone.wait("listener", state="done", held="converse")
        await phone.send(type="say", text=SECOND, ref="g2", converse="v1", heard=True)
        second = await phone.wait("card", converse="v1", ref="g2")
        mark = phone.mark()
        await phone.send(type="ai_out")                            # off the record closes it
        closed = await phone.wait("converse", since=mark, id="v1", state="closed")
        await phone.stop()
    assert [(c["kind"], c["text"], c["who"]) for c in (first, second)] == [
        ("answer", ANSWER_1, "gregorovich"), ("answer", ANSWER_2, "gregorovich")]
    assert closed["reason"] == "off_record" and done["outcome"] == "held"
    assert [c for c in phone.all("card") if "converse" not in c] == []          # the quick lane showed nothing
    assert [r["reason"] for r in room.rows("unshown") if r.get("text") == "Ask what the bees pollinated."] == [
        "converse"]
    asked = [r for r in room.model.requests if r.get("model") == COMPOSER and converse.FRAME in str(r["messages"])]
    assert len(asked) == 2
    for r in asked:                                                 # the agent's canon, verbatim, and nothing else
        assert [b["text"] for b in r["system"]] == [CANON.read_text()]
    assert converse.FRAME not in str(asked[0]["system"])
    assert [r["trigger"] for r in room.rows("requests") if r.get("converse") == "v1"] == ["converse", "converse"]
