"""(w22 D3) The FEEDBACK key (PROTOCOL.md, "Day 2 (w22)", D3): one `feedback` message logs his item once, with the card
he wrote it on, and is confirmed to him alone by a "Noted for the Captain" card; on a session's link or one of its own,
off the record too; `familiar feedback` says where each came from. Every line here is made up."""
import json

import pytest
from harness import Room, lib, turns

WORDS = "The tide chart card should say which harbour it means."
ABOUT = {"id": "c1", "kind": "fact", "text": "The tide tables were drawn by hand."}
HEARD = "The keepers kept copies in the lamp room."


def rows(path) -> list[dict]:
    return lib.read_jsonl(path) if path.exists() else []


def listed(room: Room) -> str:
    done = room.familiar("feedback")
    assert done.returncode == 0, done.stderr
    return done.stdout


def listed_rows(room: Room) -> list[dict]:
    done = room.familiar("feedback", "--json")
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


@pytest.mark.room(stt=turns((0.2, 1.8, HEARD)))
async def test_the_feedback_key_logs_an_item_with_its_card_once(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(3.0)
        await phone.heard(HEARD)
        session = room.session()
        async with room.phone(raw=True) as link:                # a link of its own, as the phone sends it
            message = {"type": "feedback", "ref": "fb-one", "text": WORDS, "about": ABOUT,
                       "session_id": session.name}
            await link.send(**message)
            card = await link.expect("card")
            await link.send(**message)                          # sent again: kept once, answered again
            again = await link.expect("card")
        assert phone.all("card", kind="feedback") == [], "the confirmation goes to the sender alone"
        await phone.stop()
    assert (card["kind"], card["ref"], card["text"]) == ("feedback", "fb-one", f"Noted for the Captain: {WORDS}")
    assert (again["id"], again["text"]) == (card["id"], card["text"])
    (row,) = rows(session / "feedback.jsonl")
    assert (row["source"], row["text"], row["about"], row["ref"]) == ("key", WORDS, ABOUT, "fb-one")
    assert [b["text"] for b in row["before"]] == [HEARD]
    assert room.model.requests == [] and WORDS not in room.log() and ABOUT["text"] not in room.log()
    out = listed(room)
    assert "FEEDBACK key" in out and f"on the fact card c1: {ABOUT['text']}" in out


async def test_the_feedback_key_works_off_the_record_and_with_no_session(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="ai_out")
        await phone.wait("event", kind="ai_out")
        await phone.send(type="feedback", ref="fb-paused", text="Say which harbour.")
        paused = await phone.wait("card", kind="feedback", ref="fb-paused")
        session = room.session()
        await phone.send(type="ai_in")
        await phone.stop()
    async with room.phone(raw=True) as link:
        await link.send(type="feedback", ref="fb-later", text="The start screen is too dim.",
                        at="2026-12-05T09:15:00.000-08:00")
        later = await link.expect("card")
        await link.send(type="feedback", ref="fb-empty", text="   ")
        refused = await link.expect("error")
    assert paused["text"] == "Noted for the Captain: Say which harbour."
    assert later["text"] == "Noted for the Captain: The start screen is too dim."
    assert (refused["code"], refused["ref"]) == ("bad_message", "fb-empty")
    assert [r["text"] for r in rows(session / "feedback.jsonl")] == ["Say which harbour."]
    alone = [r for r in listed_rows(room) if r["session_id"] is None]
    dim = "The start screen is too dim."
    assert [(r["source"], r["realm"], r["text"]) for r in alone] == [("key", "personal", dim)]
    assert "(no session)" in listed(room)
