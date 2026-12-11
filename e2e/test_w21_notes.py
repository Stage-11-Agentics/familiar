"""(w21) Notes on people (PROTOCOL.md, w21): a note written on the phone's NOTE key, on a link of its own with no
session, is kept and answered with the person's card; once he names that person in the room, their card carries
the note and the agent's next request has it in its user turn, never its system prompt."""
import json

import pytest
from harness import Room, turns

PEOPLE = [{"slug": "wren-ito", "name": "Wren Ito", "one_line": "Builds memory tools for agents."},
          {"slug": "ada-quill", "name": "Ada Quill", "one_line": "Counts anemones."}]
LINE = "I just ran into Wren Ito by the coffee."


@pytest.mark.room(people=PEOPLE, stt=turns((0.5, 2.5, LINE)),
                  env={"FAMILIAR_NOTES": "on", "FAMILIAR_COMPOSE_SEARCH": "off"})  # web search on: no notes (ruled)
async def test_a_note_on_the_note_key_reaches_the_card_and_the_agent(room: Room):
    async with room.phone() as key:                    # the NOTE key's own link: no start, no resume
        await key.send(type="note", slug="wren-ito", name="Wren Ito", text="Owes me the memory paper.",
                       at="2026-12-04T14:31:00.000-08:00", ref="k1")
        answer = await key.wait("card", ref="k1")
    assert answer["kind"] == "person" and answer["person"]["notes_count"] == 1
    assert answer["person"]["notes"][0]["text"] == "Owes me the memory paper."
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(3.0)
        await phone.heard(LINE)
        card = await phone.wait("card", kind="person")
        await phone.say("what do I owe him?")
        await phone.stop()
    assert card["person"]["slug"] == "wren-ito" and card["person"]["notes"][0]["id"] == answer["note_id"]
    asked = room.model.asked("what do I owe him?")
    assert asked and "his notes on people here" in json.dumps(asked[-1])
    assert "Owes me the memory paper." in json.dumps(asked[-1]["messages"])
    assert "Owes me the memory paper." not in json.dumps(asked[-1].get("system"))
    status, _, body = await room.get("/people")
    assert status == 200 and [p["slug"] for p in json.loads(body)["people"]] == ["wren-ito"]
    listed = room.familiar("note", "list", "--json")
    assert listed.returncode == 0 and json.loads(listed.stdout)["source"] == "key"
