"""Day-one fix (d1): typed lines that do what he asked (PROTOCOL.md, w8 and w12). A line that asks for a long answer
gets one, whole; "log that as feedback" and "save this convo" are his feedback item and his mark; a line with more in
it than the key is marked or noted and answered too. Every line here is made up."""
import pytest
from harness import Room, lib, newest_user, reply

WORDS = ("The tide tables were drawn by hand until the survey office bought its first machine, and the keepers kept "
         "copies in the lamp room so the ferry crews could check them before a crossing. ")
LONG = (WORDS * 4).strip()                               # 136 words: over a card's 40


def app_file(room: Room, name: str) -> list[dict]:
    path = room.session() / name
    return lib.read_jsonl(path) if path.exists() else []


@pytest.mark.room(replies={"as long as you want": reply("answer", LONG)})
async def test_a_long_answer_asked_for_is_shown_whole(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("Tell me about the tide tables, as long as you want.")
        await phone.stop()
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", LONG)] and "long" not in cards[0]
    assert (done["outcome"], done["card_id"], done["reason"]) == ("card", cards[0]["id"], None)
    asked = room.model.asked("as long as you want")
    assert asked and all("asked for a long answer" in newest_user(r) for r in asked)
    assert "too_long" not in {u["reason"] for u in room.rows("unshown")}
    assert room.rows("cards") == cards


@pytest.mark.room(replies={"speaking next": reply("answer", "Wren Ito speaks next."),
                           "lamp colour": reply("answer", "The lamp is amber.")})
async def test_log_that_as_feedback_and_save_this_convo_typed(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.say("Who is speaking next?")
        done, cards = await phone.say("Log this as feedback: show the lamp colour.")
        mark_at = phone.mark()
        await phone.send(type="say", text="Save this convo")  # the key alone
        mark = await phone.wait("card", since=mark_at, kind="mark")
        await phone.stop()
    assert sorted(c["kind"] for c in cards) == ["answer", "feedback"]       # more than the key: answered too
    assert next(c for c in cards if c["kind"] == "feedback")["text"] == "Noted for the Captain: show the lamp colour."
    assert mark["text"].startswith("Marked ") and mark["text"].endswith(("AM", "PM"))   # no words with it
    assert [(r["source"], r["text"]) for r in app_file(room, "feedback.jsonl")] == [("typed", "show the lamp colour.")]
    assert [(r["source"], r["text"]) for r in app_file(room, "marks.jsonl")] == [("typed", "")]
    assert [e.get("to") for e in room.rows("events") if e["kind"] == "say"] == [None, None, "app"]
    assert not any("Save this convo" in newest_user(r) for r in room.model.requests), "the key alone asks no model"


@pytest.mark.room(replies={"second point": reply("answer", "She meant the tide always comes back.")})
async def test_a_question_after_save_this_is_marked_and_answered(room: Room):
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("Save this. What did Dana Reyes mean by the second point?")
        await phone.stop()
    assert sorted(c["kind"] for c in cards) == ["answer", "mark"]
    assert next(c for c in cards if c["kind"] == "answer")["text"] == "She meant the tide always comes back."
    assert [(r["source"], r["text"]) for r in app_file(room, "marks.jsonl")] == [("typed", "")]
    (say,) = [e for e in room.rows("events") if e["kind"] == "say"]
    assert "to" not in say and room.model.asked("second point")
