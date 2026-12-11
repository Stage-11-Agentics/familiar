"""(w13) Chat on a card's page: a `say` with a `ref` that the phone sends again on a new link is asked once and
answered; one whose answer a crash lost is told so, by a notice carrying its ref (PROTOCOL.md, `say`)."""
import asyncio

import pytest
from harness import Room, reply

ORCHARD = {"orchard": reply("answer", "It was planted in 1911.")}
CARD = {"id": "c7", "kind": "fact", "text": "The orchard is older than the house."}
LINE = {"type": "say", "text": "when was the orchard planted?", "ref": "q1", "about": CARD}


async def card_on_disk(room: Room, ref: str) -> dict:
    """The card that settled `ref`, once the server has written it (no phone is there to be sent it)."""
    for _ in range(200):
        found = [c for c in room.rows("cards") if c.get("ref") == ref]
        if found:
            return found[0]
        await asyncio.sleep(0.05)
    raise AssertionError(f"no card for {ref} within 10 s")


def requests_for_lines(room: Room) -> int:
    return len({r["listener_id"] for r in room.rows("requests") if r["trigger"] == "say"})


@pytest.mark.room(replies=ORCHARD)
async def test_a_say_sent_again_after_the_link_dropped_is_asked_once_and_answered(room: Room):
    room.model.delays = {"orchard": 0.5}                         # the link drops while the model writes
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.send(**LINE)
        said = await phone.wait("event", kind="say", ref="q1")
        await phone.drop()
    answer = await card_on_disk(room, "q1")                      # written, and sent to nobody
    async with room.phone() as phone:
        await phone.resume(sid)
        mark = phone.mark()
        await phone.send(**LINE)                                  # sent again on the new link, as the phone does
        assert (await phone.wait("event", since=mark, kind="say", ref="q1"))["id"] == said["id"]
        assert await phone.wait("card", since=mark, ref="q1") == answer
        await phone.stop()
    assert (answer["kind"], answer["text"]) == ("answer", "It was planted in 1911.")
    assert len(phone.all("card", since=mark, ref="q1")) == 1
    assert requests_for_lines(room) == 1 and [e["ref"] for e in room.rows("events") if e["kind"] == "say"] == ["q1"]


@pytest.mark.room(replies=ORCHARD)
async def test_a_say_whose_answer_a_crash_lost_is_told_so_when_sent_again(room: Room):
    room.model.delays = {"orchard": 30.0}                        # still writing when the server dies
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.send(**LINE)
        await phone.wait("event", kind="say", ref="q1")
    room.kill()
    room.model.delays = {}
    room.serve()
    async with room.phone() as phone:
        await phone.resume(sid)
        mark = phone.mark()
        await phone.send(**LINE)
        notice = await phone.wait("card", since=mark, ref="q1")
        mark = phone.mark()
        await phone.send(**LINE)                                  # again: the same notice, never asked again
        assert await phone.wait("card", since=mark, ref="q1") == notice
        await phone.stop()
    assert (notice["kind"], notice["text"]) == (
        "notice", 'No answer to "when was the orchard planted?": the server lost it. Type it again to ask again.')
    assert [c.get("ref") for c in room.rows("cards")] == ["q1"] and requests_for_lines(room) == 0
