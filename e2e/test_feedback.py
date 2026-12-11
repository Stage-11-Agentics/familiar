"""What Atin's taps on a card do (PROTOCOL.md, `react`): recorded once, acknowledged by `ref`, refused when they
cannot be taken, and carried to the agent's next request in his words."""
from typing import Any

import pytest
from harness import Room, reply

ORCHARD = {"orchard": reply("answer", "It was planted in 1911.")}


def turn_of(request: dict[str, Any]) -> str:
    """The text of the newest user turn of a model request."""
    users = [m for m in request.get("messages") or [] if m.get("role") == "user"]
    content = users[-1]["content"]
    return content if isinstance(content, str) else "\n".join(b.get("text", "") for b in content)


def reacts(room: Room) -> list[dict[str, Any]]:
    return [e for e in room.rows("events") if e["kind"] == "react"]


@pytest.mark.room(replies={**ORCHARD, "second question": reply("answer", "Noted.")})
async def test_a_like_is_recorded_once_and_a_repeat_is_answered_to_its_sender_alone(room: Room):
    async with room.phone() as phone, room.phone() as viewer:
        await phone.start()
        _, cards = await phone.say("when was the orchard planted?")
        card = cards[0]["id"]
        await viewer.watch()

        viewed = viewer.mark()
        mark = phone.mark()
        await phone.send(type="react", id=card, verdict="like", via="phone", ref="like-1")
        first = await phone.wait("event", since=mark, kind="react", ref="like-1")
        assert (first["target_id"], first["verdict"], first["via"]) == (card, "like", "phone")
        assert (await viewer.wait("event", since=viewed, kind="react", ref="like-1"))["id"] == first["id"]

        viewed, mark = viewer.mark(), phone.mark()
        await phone.send(type="react", id=card, verdict="like", via="phone", ref="like-1")
        again = await phone.wait("event", since=mark, kind="react", ref="like-1")
        assert again["id"] == first["id"]
        await viewer.never("event", 0.5, since=viewed, kind="react")

        await phone.say("second question")
        await phone.stop()
    assert [(e["target_id"], e["verdict"], e["ref"]) for e in reacts(room)] == [(card, "like", "like-1")]
    assert turn_of(room.model.asked("second question")[0]).count('verdict="like"') == 1


@pytest.mark.room(replies=ORCHARD)
async def test_a_react_that_cannot_be_taken_is_refused_and_the_session_goes_on(room: Room):
    async with room.phone() as phone:
        await phone.start()
        _, cards = await phone.say("when was the orchard planted?")
        card = cards[0]["id"]

        mark = phone.mark()
        await phone.send(type="react", id="c999", verdict="like", via="phone", ref="ghost-1")
        unknown = await phone.wait("error", since=mark, code="unknown_id")
        assert unknown["ref"] == "ghost-1"

        mark = phone.mark()
        await phone.send(type="react", id=card, verdict="adore", via="phone", ref="bad-verdict")
        refused = await phone.wait("error", since=mark, code="bad_message")
        assert refused["ref"] == "bad-verdict"

        for fields in ({"verdict": "like", "via": "carrier-pigeon"}, {"verdict": "like", "ref": "two words"},
                       {"verdict": "like", "id": 7}, {"verdict": "like", "id": None}):
            mark = phone.mark()
            await phone.send(type="react", **{"id": card, **fields})
            await phone.wait("error", since=mark, code="bad_message")

        liked = await phone.react(card, "like", ref="like-1")    # the session is as it was
        assert liked["ref"] == "like-1"
        await phone.stop()
    assert [(e["target_id"], e["verdict"]) for e in reacts(room)] == [(card, "like")]


@pytest.mark.room(replies={"alpha question": reply("answer", "Plant it in April."),
                           "beta question": reply("answer", "Cut it back in autumn."),
                           "gamma question": reply("answer", "Noted."), "delta question": reply("answer", "Noted.")})
async def test_a_rating_reaches_the_agent_in_his_words_once(room: Room):
    async with room.phone() as phone:
        await phone.start()
        _, first = await phone.say("alpha question")
        _, second = await phone.say("beta question")
        await phone.react(first[0]["id"], "dislike")
        await phone.react(second[0]["id"], "like")
        await phone.react(second[0]["id"], "excellent")          # a reason replaces the side it was chosen under
        await phone.say("gamma question")
        await phone.say("delta question")
        await phone.stop()

    carried = turn_of(room.model.asked("gamma question")[0])
    assert carried.count("<atin_reacted") == 2
    disliked, praised = (line for line in carried.splitlines() if "<atin_reacted" in line)
    assert "Plant it in April." in disliked and 'verdict="dislike"' in disliked and "Didn't like it" in disliked
    assert "Cut it back in autumn." in praised and 'verdict="excellent"' in praised and "Excellent" in praised
    assert "Liked it" not in carried
    assert "<atin_reacted" not in turn_of(room.model.asked("delta question")[0])
    assert [e["verdict"] for e in reacts(room)] == ["dislike", "like", "excellent"]   # all three are on the record


@pytest.mark.room(replies={**ORCHARD, "second question": reply("answer", "Noted.")})
async def test_a_react_sent_again_after_the_link_dropped_is_still_recorded_once(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        _, cards = await phone.say("when was the orchard planted?")
        card = cards[0]["id"]
        await phone.send(type="react", id=card, verdict="like", via="phone", ref="like-1")
        await phone.drop()                                         # before any acknowledgement is waited for
    async with room.phone() as phone:
        await phone.resume(sid)
        mark = phone.mark()
        await phone.send(type="react", id=card, verdict="like", via="phone", ref="like-1")
        echo = await phone.wait("event", since=mark, kind="react", ref="like-1")
        assert (echo["target_id"], echo["verdict"]) == (card, "like")
        await phone.say("second question")
        await phone.stop()
    assert [(e["target_id"], e["verdict"], e["ref"]) for e in reacts(room)] == [(card, "like", "like-1")]
    assert turn_of(room.model.asked("second question")[0]).count('verdict="like"') == 1


@pytest.mark.room(replies=ORCHARD)
async def test_a_lens_watching_the_session_can_rate_a_card_too(room: Room):
    async with room.phone() as phone, room.phone() as lens:
        await phone.start()
        _, cards = await phone.say("when was the orchard planted?")
        card = cards[0]["id"]
        await lens.watch()
        mark = phone.mark()
        await lens.send(type="react", id=card, verdict="dislike", via="g2", ref="lens-1")
        seen = await phone.wait("event", since=mark, kind="react", ref="lens-1")
        assert (seen["target_id"], seen["verdict"], seen["via"]) == (card, "dislike", "g2")
        await lens.wait("event", kind="react", ref="lens-1")
        await phone.stop()
    assert [(e["target_id"], e["verdict"], e["via"]) for e in reacts(room)] == [(card, "dislike", "g2")]
