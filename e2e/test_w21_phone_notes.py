"""The NOTE key's wire (w21; PROTOCOL.md, "The iPhone app", Notes on people): the phone sends `note` `{slug, name, text,
at, ref}` on a WebSocket of its own, with no `start` or `resume`. Against a server without notes (today's, or w21's with
FAMILIAR_NOTES unset) the note is refused as an unknown message (`error` `bad_message` naming `note`, no `ref`) or
answered with nothing, the connection stays open, and a session on its own connection goes on as before. With
FAMILIAR_NOTES on, the answer on that same connection is the person's card carrying the note's `ref` and the note
(skipped while the server under test has no notes). Fake people only."""
import datetime as dt

import pytest
from harness import Room, turns

PEOPLE = [{"slug": "mara-vance", "name": "Mara Vance", "one_line": "Maps tide tables for small harbours."}]


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def note(ref: str, text: str = "Ask her about the harbour tide tables.") -> dict:
    return {"type": "note", "slug": "mara-vance", "name": "Mara Vance", "text": text, "at": now(), "ref": ref}


def refused_as_unknown(msg: dict) -> bool:
    return msg.get("code") == "bad_message" and "'note'" in msg.get("message", "") and "ref" not in msg


@pytest.mark.room(people=PEOPLE, stt=turns((0.5, 2.0, "The harbour tables were wrong all summer.")))
async def test_a_note_from_the_phone_leaves_a_server_without_notes_as_it_was(room: Room):
    async with room.phone() as link:
        mark = link.mark()
        await link.send(**note("note-e2e0000000000001"))
        await link.never("card", 1.5, since=mark)
        errors = link.all("error", since=mark)
        assert all(refused_as_unknown(e) for e in errors), f"the note was refused otherwise: {errors}"
        # The connection is still open: it answers the next message.
        await link.send(type="w21_probe")
        await link.wait("error", since=mark, code="bad_message")
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(2.5)
        await phone.heard("The harbour tables were wrong all summer.")
        await phone.stop()
    assert "Ask her about the harbour tide tables." not in room.log(), "a note's words reached the log"


@pytest.mark.room(people=PEOPLE, env={"FAMILIAR_NOTES": "on"})
async def test_a_note_from_the_phone_is_answered_on_its_own_link_with_the_persons_card(room: Room):
    async with room.phone() as link:
        mark = link.mark()
        await link.send(**note("note-e2e0000000000002"))
        try:
            card = await link.wait("card", 5.0, since=mark, ref="note-e2e0000000000002")
        except AssertionError:
            if any(refused_as_unknown(e) for e in link.all("error", since=mark)):
                pytest.skip("the server under test has no notes yet (w21 server not landed)")
            raise
    person = card["person"]
    assert card["kind"] == "person" and person["slug"] == "mara-vance"
    notes = person.get("notes", card.get("notes"))
    assert notes and notes[0]["text"] == "Ask her about the harbour tide tables.", f"the card has no note: {card}"
    assert {"id", "at", "text"} <= set(notes[0])
