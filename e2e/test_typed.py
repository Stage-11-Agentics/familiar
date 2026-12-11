"""A typed line is always answered, or he is told why not (PROTOCOL.md, w8), as the deploy runs it: Haiku decides,
the composer writes the answer (FAMILIAR_ANSWER_BY `compose`)."""
import pytest
from harness import COMPOSER, DECIDER, Room, reply

STORY_TALK = ("The story turns from a keeper counting ships to a keeper who forgets the lighthouse, then makes us "
              "the ones adrift. The turn lands on the listener. I can't tell from here whether it means it as warning "
              "or as elegy, and perhaps it means both at once.")
LONG = " ".join([STORY_TALK] * 8)                                    # (w22 D1) past a typed answer's 300 words


@pytest.mark.room(replies={"which half": reply("answer", "The second half carries it.")})
async def test_a_typed_line_is_answered(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("which half carries the story?")
        assert [(c["kind"], c["text"]) for c in cards] == [("answer", "The second half carries it.")]
        assert (done["outcome"], done["card_id"], done["reason"]) == ("card", cards[0]["id"], None)
        assert [c["model"] for c in done["calls"]] == [DECIDER, COMPOSER]
        status = await phone.wait("status", since=phone.seen.index(done))
        assert status["spend_usd"] == done["spend_usd"] > 0
        await phone.stop()

    assert "which half carries the story?" in room.model.said_to_it()
    rows = room.rows("requests")
    assert [(r["step"], r["trigger"], r["listener_id"]) for r in rows] == [
        ("decide", "say", done["id"]), ("compose", "say", done["id"])]
    assert [r["card_id"] for r in rows] == [None, cards[0]["id"]]
    assert room.rows("cards") == cards
    assert [e["text"] for e in room.rows("events") if e["kind"] == "say"] == ["which half carries the story?"]
    assert room.meta()["spend"]["requests"] == 2
    assert "second half" not in room.log() and "which half" not in room.log()   # text stays in the session's files


async def test_a_typed_line_with_no_answer_gets_a_notice(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("anything to add?")
        await phone.stop()
    assert [(c["kind"], c["text"]) for c in cards] == [
        ("notice", 'No answer to "anything to add?": the agent had nothing to say. Type it again to ask again.')]
    assert (done["outcome"], done["reason"], done["card_id"]) == ("pass", "nothing", cards[0]["id"])
    unshown = room.rows("unshown")
    assert unshown and {u["reason"] for u in unshown} == {"nothing"} and {u["trigger"] for u in unshown} == {"say"}
    assert all(r["card_id"] is None for r in room.rows("requests"))


SHORT = "It turns on us: the keeper adrift is the listener."


@pytest.mark.room(replies={"thoughts on that story": reply("answer", LONG),
                           "too long for his phone": reply("answer", SHORT)})
async def test_an_answer_too_long_for_the_phone_is_asked_for_again(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("thoughts on that story?")
        await phone.stop()
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", SHORT)]
    assert done["outcome"] == "card" and len(cards[0]["text"].split()) < 40
    assert "too_long" in {u["reason"] for u in room.rows("unshown")}
    assert any(LONG in u["text"] for u in room.rows("unshown"))


@pytest.mark.room(env={"FAMILIAR_ANSWER_DEADLINE": "6"})
async def test_a_typed_line_the_model_fails_on_gets_a_notice(room: Room):
    room.model.statuses["is it broken"] = 500
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("is it broken?")
        await phone.stop()
    assert [c["kind"] for c in cards] == ["notice"]
    assert cards[0]["text"].startswith('No answer to "is it broken?": ')
    assert cards[0]["text"].endswith("Type it again to ask again.")
    assert done["outcome"] == "error" and done["card_id"] == cards[0]["id"]
    assert room.model.asked("is it broken") and '"event": "request_failed"' in room.log()
    assert room.rows("requests") == []                              # no reply came back: nothing is on the books
    assert room.meta()["spend"]["requests"] == 0


@pytest.mark.room(replies={"what should I say": reply("say", "Ask her what the garden taught her.")})
async def test_in_talk_mode_a_line_to_say_is_read_never_spoken(room: Room):
    async with room.phone() as phone:
        await phone.start(mode="talk")
        done, cards = await phone.say("what should I say to her?")
        await phone.never("speak", 0.5)
        await phone.stop()
        assert phone.all("proposal") == []
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", "Ask her what the garden taught her.")]
    assert done["outcome"] == "card" and done["proposal_id"] is None and done["card_id"] == cards[0]["id"]
    assert [e for e in room.rows("events") if e["kind"] == "proposal_closed"] == []


async def test_a_message_the_server_cannot_read_is_refused_and_the_session_goes_on(room: Room):
    room.model.replies["still there"] = reply("answer", "Still here.")
    async with room.phone() as phone:
        await phone.start()
        for bad in ('{"type": "say", "text": "   "}', '{"type": "teleport"}', "not json", '["a", "list"]'):
            mark = phone.mark()
            await phone.ws.send_str(bad)
            error = await phone.wait("error", since=mark)
            assert error["code"] == "bad_message", bad
        _, cards = await phone.say("still there?")
        assert cards[0]["text"] == "Still here."
        await phone.stop()
