"""(d3; Astra on 9ea22921, items 8 and 9) A strike reaches the copies kept outside the session's folder: a note he
typed in CHAT inside the struck minute leaves the realm's notes.jsonl (his note on the NOTE key, and one typed before
the minute, stay) and no later request carries it; the day's digest made mid-session is written over, and made again
it reads the session as it stands. Every name and line here is made up."""
import asyncio
import json

import pytest
from harness import RATE, Room, reply, turns

PEOPLE = [{"slug": "wren-ito", "name": "Wren Ito", "one_line": "Builds memory tools for agents."},
          {"slug": "ada-quill", "name": "Ada Quill", "one_line": "Counts anemones."}]
EARLY = "The ferry timetable changed in the spring."
STORY = "My cousin smuggled a brass lighthouse lamp across the border."
SPOKEN = turns((0.5, 6.0, EARLY), (70.5, 76.0, STORY))
REPLIES = {"familiar_digest": "## What was said\n- A cousin's lighthouse lamp, smuggled.\n",   # it retells the minute
           "what do I owe Wren Ito": reply("answer", "The memory paper.")}
ENV = {"FAMILIAR_STRIKE": "on", "FAMILIAR_NOTES": "on", "FAMILIAR_COMPOSE_SEARCH": "off"}


@pytest.mark.room(people=PEOPLE, stt=SPOKEN, replies=REPLIES, env=ENV)
async def test_a_note_typed_in_the_struck_minute_and_the_days_digest_keep_nothing_of_it(room: Room):
    async with room.phone() as key:                    # the NOTE key's own link, before the session
        await key.send(type="note", slug="wren-ito", name="Wren Ito", text="Owes me the memory paper.", ref="k1")
        await key.wait("card", ref="k1")
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(10.0)
        await phone.heard(EARLY)
        await phone.send(type="say", text="Note on Ada Quill: counts anemones at dawn", ref="n-before",
                         sample=10 * RATE)
        await phone.wait("card", ref="n-before")
        await phone.hear(68.0)
        await phone.heard(STORY)
        await phone.send(type="say", text="Note on Wren Ito: her cousin carried a lighthouse lamp", ref="n-in",
                         sample=78 * RATE)
        await phone.wait("card", ref="n-in")
        day = room.session().parent.name
        made = await asyncio.to_thread(room.familiar, "digest", "--day", day)   # by hand, mid-session: it reads it
        assert made.returncode == 0, made.stderr
        digest = room.home / "personal" / "digests" / f"{day}.md"
        assert "lighthouse" in json.dumps(room.model.requests[-1]) and "lighthouse" in digest.read_text()
        await phone.send(type="say", text="delete that", ref="q-strike", sample=78 * RATE)
        offer = await phone.wait("card", kind="notice", ref="q-strike")
        mark = phone.mark()
        await phone.send(type="strike", id=offer["strike"]["id"])
        struck = await phone.wait("event", since=mark, kind="strike")
        asked = len(room.model.requests)
        await phone.say("what do I owe Wren Ito?")
        await phone.stop()
    assert "n-in" in struck["refs"] and "n-before" not in struck["refs"]
    notes = [json.loads(x) for x in (room.home / "personal" / "notes.jsonl").read_text().splitlines()]
    assert [(n["source"], n["text"]) for n in notes] == [("key", "Owes me the memory paper."),
                                                         ("chat", "counts anemones at dawn")]
    later = json.dumps(room.model.requests[asked:])
    assert "Owes me the memory paper." in later and "lighthouse" not in later, "no later request carries the note"
    assert f"familiar digest --day {day}" in digest.read_text()
    assert room.on_disk("lighthouse") == [] and room.on_disk("cousin") == []
    room.model.replies["familiar_digest"] = "## What was said\n- The ferry timetable.\n"
    again = room.familiar("digest", "--day", day)      # made again: from the session as it stands
    assert again.returncode == 0, again.stderr
    assert "lighthouse" not in json.dumps(room.model.requests[-1]) and room.on_disk("lighthouse") == []
