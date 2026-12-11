"""His words to the app (PROTOCOL.md, w12): an `app question` is answered from the help text, a `feedback item` is
logged for the Captain, `mark that` keeps the moment, and none of them reaches the agent listening to the room."""
import json

import pytest
from harness import CANON, COMPOSER, REPO, Room, lib, local_time, reply, turns

# Until w12 Help is on main. Only its absence skips: a `familiar/help.py` that is there and broken fails every scenario.
if not (REPO / "familiar" / "help.py").exists():
    pytest.skip("this tree has no familiar/help.py (w12 Help)", allow_module_level=True)

END = "Tap Menu at the top left, then End."
CLOSING = "That is all for now."


def app_file(room: Room, name: str) -> list[dict]:
    """The rows of a session file that exists only once he has spoken to the app."""
    path = room.session() / name
    return lib.read_jsonl(path) if path.exists() else []


def listed(room: Room, command: str) -> list[dict]:
    """What `familiar feedback --json` or `familiar marks --json` prints: one object a line, newest first."""
    done = room.familiar(command, "--json")
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


@pytest.mark.room(replies={"how do I end a session": reply("answer", END)})
async def test_an_app_question_is_answered_from_the_help_text(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="say", text="App question: how do I end a session?")
        thinking = await phone.wait("listener", state="thinking", trigger="help")
        done = await phone.wait("listener", 40.0, state="done", id=thinking["id"])
        card = await phone.wait("card", kind="help")
        await phone.stop()
    assert card["text"] == END and (done["outcome"], done["card_id"]) == ("card", card["id"])
    assert [(r["trigger"], r["step"], r["model"]) for r in room.rows("requests")] == [("help", "help", COMPOSER)]
    (request,) = room.model.requests                                # one call of its own: the room's agent never asked
    assert lib.system_text(request) == CANON.read_text()
    turn = json.dumps(request["messages"], ensure_ascii=False)
    assert "how do I end a session?" in turn
    assert json.dumps((REPO / "familiar" / "help.md").read_text(), ensure_ascii=False)[1:-1] in turn
    assert [e.get("to") for e in room.rows("events") if e["kind"] == "say"] == ["app"]


async def test_an_app_question_the_help_does_not_cover_gets_a_notice(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="say", text="App question: what colour is the moon?")
        notice = await phone.wait("card", kind="notice")
        await phone.stop()
    assert notice["text"] == ('No answer to app question "what colour is the moon?": the help does not cover it. '
                              'Say "feedback item" with it to ask the Captain.')
    assert phone.all("card", kind="help") == []
    assert [u["reason"] for u in room.rows("unshown")] == ["nothing"]


ITEM = "The countdown said ended for a talk that has not started."


@pytest.mark.room(stt=turns((0.2, 1.8, "The second speaker ran long."), (2.2, 5.8, f"Feedback item. {ITEM}"),
                            (6.2, 7.8, CLOSING)))
async def test_a_feedback_item_is_logged_for_the_captain_and_confirmed(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(9.0)
        card = await phone.wait("card", kind="feedback")
        await phone.heard(CLOSING)
        await phone.send(type="say", text="feedback: the photo never loaded")
        typed = await phone.wait("card", kind="feedback", text="Noted for the Captain: the photo never loaded")
        await phone.stop()
    assert card["text"] == f"Noted for the Captain: {ITEM}"
    rows = app_file(room, "feedback.jsonl")
    assert [(r["source"], r["text"]) for r in rows] == [("spoken", ITEM), ("typed", "the photo never loaded")]
    assert [b["text"] for b in rows[0]["before"]] == ["The second speaker ran long."] and local_time(rows[0]["at"])
    assert room.model.requests == [], "a feedback item is logged without a word to any model"
    assert [i["text"] for i in listed(room, "feedback")] == ["the photo never loaded", ITEM]
    assert typed["id"] != card["id"] and "countdown" not in room.log() and "photo never" not in room.log()


REQUEST = "The cards are too small to read at arm's length."
ATIN_833 = "So that's an app request."                          # Atin, Dec 3, 8:33 AM: nothing was saved


@pytest.mark.room(stt=turns((0.2, 3.8, REQUEST), (4.2, 5.8, ATIN_833), (6.2, 7.8, CLOSING)))
async def test_so_thats_an_app_request_logs_the_request_before_it(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(9.0)
        card = await phone.wait("card", kind="feedback")
        await phone.heard(CLOSING)
        await phone.send(type="say", text="bug report: the photo never loaded")
        await phone.wait("card", kind="feedback", text="Noted for the Captain: the photo never loaded")
        await phone.stop()
    assert card["text"] == f"Noted for the Captain: {REQUEST}"
    rows = app_file(room, "feedback.jsonl")
    assert [(r["source"], r["text"]) for r in rows] == [("spoken", REQUEST), ("typed", "the photo never loaded")]
    assert [x["text"] for x in rows[0]["lines"]] == [REQUEST, ATIN_833]
    assert [i["text"] for i in listed(room, "feedback")] == ["the photo never loaded", REQUEST]
    assert "app request" not in room.model.said_to_it() and "photo never" not in room.model.said_to_it()
    assert "too small" not in room.log() and "photo never" not in room.log()


@pytest.mark.room(stt=turns((0.2, 1.8, "She said the gut talks to the brain all day."),
                            (2.2, 4.8, "Okay, mark that. Ask her about the vagus paper."), (5.2, 6.8, CLOSING)))
async def test_mark_that_keeps_the_moment_with_what_was_said_before_it(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(8.0)
        card = await phone.wait("card", kind="mark")
        await phone.heard(CLOSING)
        await phone.stop()
    assert card["text"].startswith("Marked ") and card["text"].endswith("M: Ask her about the vagus paper.")
    (row,) = app_file(room, "marks.jsonl")
    assert (row["source"], row["text"]) == ("spoken", "Ask her about the vagus paper.")
    assert [b["text"] for b in row["before"]] == ["She said the gut talks to the brain all day."]
    assert room.model.requests == [], "a mark asks no model"
    assert [m["text"] for m in listed(room, "marks")] == ["Ask her about the vagus paper."]


IN_PASSING = ("The killer app question is who pays for it, and we read every feedback item our users sent in, "
              "then asked whether to mark that date on the calendar.")


@pytest.mark.room(stt=turns((0.2, 17.0, IN_PASSING), (18.9, 19.6, CLOSING)),
                  replies={"killer app question": reply("comment", "Ask who pays today.")})
async def test_the_same_words_said_in_passing_in_the_room_are_the_rooms(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        await phone.heard(CLOSING)
        card = await phone.wait("card")                              # the room's agent hears the line, after the pause
        await phone.stop()
    assert (card["kind"], card["text"]) == ("comment", "Ask who pays today.")
    assert [c["kind"] for c in room.rows("cards")] == ["comment"]
    assert app_file(room, "feedback.jsonl") == [] and app_file(room, "marks.jsonl") == []
    assert [r["trigger"] for r in room.rows("requests")] == ["pause"] and IN_PASSING in room.model.said_to_it()
