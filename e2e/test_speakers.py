"""Every transcript line says who spoke (PROTOCOL.md, *Who said what*, w13): `speaker` and `speaker_name` on the line;
a `speakers` event when a voice gives its name or two voices turn out to be one, so the lines already on the phone
follow; the same for someone who opens the panel late; and `Name: text` for the agent. The voices here are the
script's (`voice`, `voice_name`, `same` on a turn): the voice model itself is proven on Atlas
(`checks/w13_diarize.py`)."""
from typing import Any

import pytest
from harness import Room, reply

from familiar import speakers

PEOPLE = [{"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies shared memory."}]


def said(start: float, text: str, voice: str | None = None, name: str | None = None, **more: Any) -> dict[str, Any]:
    turn: dict[str, Any] = {"start": start, "end": start + 0.9, "text": text, **more}
    return turn | ({"voice": voice, "voice_name": name} if voice else {})


TALK = [
    said(0.1, "So the phone listens, and the cards come to me.", "atin", "Atin"),
    said(1.1, "Oh, hello there.", "s2", "Speaker 2"),               # a greeting: its turn is still at its start
    said(2.1, "Well, I'm Mara Quillfeather.", "s2", "Speaker 2"),
    said(3.1, "Mm."),                                                  # too short to tell: no voice
    said(4.1, "It starts at two, I think.", "s3", "Speaker 3"),
    said(5.1, "Through Sunday, yes.", "atin", "Atin", same={"s3": "s2"}),   # Speaker 3 was Mara all along
]
WHO = [("atin", "Atin"), ("s2", "Speaker 2"), ("s2", "Mara Quillfeather"), (None, None), ("s3", "Speaker 3"),
       ("atin", "Atin")]
IN_THE_END = ["Atin", "Mara Quillfeather", "Mara Quillfeather", None, "Mara Quillfeather", "Atin"]


def who(lines: list[dict]) -> list[tuple[str | None, str | None]]:
    return [(m.get("speaker"), m.get("speaker_name")) for m in lines]


def in_the_end(messages: list[dict]) -> list[str | None]:
    """The name each line stands under for a client that has read `messages` in order (PROTOCOL.md, *Who said what*):
    a line shows the name of its voice; a `speakers` event's `lines` moves lines to a voice and its `names` renames."""
    voice_of: dict[str, str] = {}
    name_of: dict[str, str] = {}
    order: list[str] = []
    for m in messages:
        if m.get("type") == "transcript":
            order.append(m["id"])
            if m.get("speaker"):
                voice_of[m["id"]] = m["speaker"]
                name_of[m["speaker"]] = m.get("speaker_name") or m["speaker"]
        elif m.get("type") == "event" and m.get("kind") == "speakers":
            voice_of.update(m.get("lines") or {})
            name_of.update(m.get("names") or {})
    return [name_of.get(voice_of[i], voice_of[i]) if i in voice_of else None for i in order]


@pytest.mark.room(stt=TALK, people=PEOPLE, listener="off")
async def test_each_line_says_who_spoke_and_a_voice_that_gives_its_name_is_named_on_its_earlier_lines(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(7.0)
        await phone.heard("Through Sunday, yes.")
        lines = phone.all("transcript")
        assert [m["text"] for m in lines] == [t["text"] for t in TALK]
        assert who(lines) == WHO
        changes = phone.all("event", kind="speakers")
        assert [(e["why"], e["speaker"], e.get("was"), e.get("person"), e["lines"]) for e in changes] == [
            ("introduced", "s2", None, "mara-quillfeather", {}),
            ("same_voice", "s2", "s3", None, {lines[4]["id"]: "s2"})]
        assert changes[0]["names"] == {"atin": "Atin", "s2": "Mara Quillfeather"}
        # each correction reaches the phone before the line it came with
        assert phone.seen.index(changes[0]) < phone.seen.index(lines[2])
        assert phone.seen.index(changes[1]) < phone.seen.index(lines[5])
        assert in_the_end(phone.seen) == IN_THE_END

        async with room.phone() as late:                               # the web panel, opened after it was all said
            await late.watch()
            assert who(late.all("transcript")) == WHO
            assert in_the_end(late.seen) == IN_THE_END
        await phone.stop()
    assert who(room.rows("transcript")) == WHO                         # the file keeps each line as first told
    in_the_files = speakers.resolved(room.rows("transcript"), room.rows("events"))
    assert [row.get("speaker_name") for row in in_the_files] == IN_THE_END


@pytest.mark.room(stt=TALK, people=PEOPLE, replies={"who was that": reply("answer", "Mara Quillfeather.")})
async def test_the_agent_reads_who_said_each_line(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(7.0)
        await phone.heard("Through Sunday, yes.")
        done, cards = await phone.say("who was that?")
        await phone.stop()
    assert [c["text"] for c in cards] == ["Mara Quillfeather."]
    told = room.model.said_to_it()
    for line in ("Atin: So the phone listens, and the cards come to me.",
                 "Speaker 2: Oh, hello there.",
                 "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)",
                 "Mara Quillfeather: Well, I'm Mara Quillfeather.",
                 "Speaker 3: It starts at two, I think.",
                 "(the voices labeled Speaker 3 and Mara Quillfeather above are one voice: Mara Quillfeather)",
                 "Atin: Through Sunday, yes."):
        assert line in told, line
    assert "Speaker 2: Well" not in told and ": Mm." not in told       # a line with no voice has no name


@pytest.mark.room(stt=[said(0.1, "Nobody told whose voice this is.")], listener="off")
async def test_a_line_whose_voice_was_not_told_carries_no_speaker(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(2.0)
        line = await phone.heard("Nobody told whose voice this is.")
        await phone.never("event", 0.3, kind="speakers")
        await phone.stop()
    assert "speaker" not in line and "speaker_name" not in line
    assert all("speaker" not in row for row in room.rows("transcript"))


@pytest.mark.room(stt=TALK, people=PEOPLE, listener="off")
async def test_a_phone_that_resumes_is_told_where_the_voices_stand(room: Room):
    """A phone away when a `speakers` event went out would keep the old names for good: on resume it is sent every
    correction of the session at once; applied to the lines it kept, it gives what the files say."""
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(7.0)
        await phone.heard("Through Sunday, yes.")
        kept = [m for m in phone.seen if m.get("type") == "transcript"]
        await phone.drop()
    async with room.phone() as phone:
        mark = phone.mark()
        await phone.resume(sid)
        now = await phone.wait("event", since=mark, kind="speakers", why="resumed")
        assert now["names"] == {"atin": "Atin", "s2": "Mara Quillfeather"} and len(now["lines"]) == 1
        assert in_the_end(kept + [now]) == IN_THE_END          # for a phone that had missed both events
        await phone.stop()
    assert [e["why"] for e in room.rows("events") if e.get("kind") == "speakers"] == ["introduced", "same_voice"]


UNVOUCHED = [
    said(0.1, "It gets names wrong all the time, honestly.", "s2", "Speaker 2"),
    said(1.1, "Hi, I'm Mara Quillfeather.", "s2", "Speaker 2", voice_own=False),   # a newcomer, heard as the neighbour
    said(2.1, "Is that right?", "s2", "Speaker 2"),
]


@pytest.mark.room(stt=UNVOUCHED, people=PEOPLE, listener="off")
async def test_words_not_heard_as_the_voices_own_do_not_name_it(room: Room):
    """Speech-to-text gives a short stretch the voice beside it, or cannot hear an "I'm ..." as that voice by its
    sound: the line shows under the voice, and its words rename no one."""
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(4.0)
        await phone.heard("Is that right?")
        await phone.never("event", 0.3, kind="speakers")
        assert who(phone.all("transcript")) == [("s2", "Speaker 2")] * 3
        assert all("speaker_own" not in m for m in phone.all("transcript"))
        await phone.stop()
    assert all("speaker_own" not in row for row in room.rows("transcript"))


STORY = [
    said(0.1, "So he walks up to me at the bar and says.", "s2", "Speaker 2"),
    said(1.1, "Mm-hmm.", "atin", "Atin"),                              # a listener's noise ends no one's turn
    said(2.1, "I'm Mara Quillfeather.", "s2", "Speaker 2"),           # the story's quote, not the one telling it
    said(3.1, "Okay. If I'm Mara Quillfeather, I say yes.", "s3", "Speaker 3"),   # a supposition
]


@pytest.mark.room(stt=STORY, people=PEOPLE, listener="off")
async def test_a_story_and_a_supposition_name_no_one(room: Room):
    """A name is given at the start of a turn, in the voice's own "I'm ...": a quote that follows its story past a
    listener's "Mm-hmm.", and "If I'm ..." after an "Okay.", leave the voices as they were."""
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(5.0)
        await phone.heard("Okay. If I'm Mara Quillfeather, I say yes.")
        await phone.never("event", 0.3, kind="speakers")
        assert who(phone.all("transcript")) == [("s2", "Speaker 2"), ("atin", "Atin"), ("s2", "Speaker 2"),
                                                 ("s3", "Speaker 3")]
        await phone.stop()


CONTRADICTED = [
    said(0.1, "My name is Ann Lee.", "s2", "Speaker 2"),
    said(1.1, "My name is Bo Diaz.", "s3", "Speaker 3"),
    said(2.1, "It ran long.", "s2", "Speaker 2", same={"s3": "s2"}),  # the voice model: one voice all along
]


@pytest.mark.room(stt=CONTRADICTED, people=PEOPLE, listener="off")
async def test_voices_heard_as_one_after_giving_different_names_show_no_name(room: Room):
    """Their own words and the voice model cannot both be right, so neither name is shown: a `speakers` event
    (`apart`) gives both voices their numbers back, on the phone as it happens and for a phone that was away."""
    numbers = ["Speaker 2", "Speaker 3", "Speaker 2"]
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(4.0)
        await phone.heard("It ran long.")
        apart = await phone.wait("event", kind="speakers", why="apart")
        assert (apart["speaker"], apart["was"], apart["lines"]) == ("s2", "s3", {})
        assert in_the_end(phone.seen) == numbers
        kept = [m for m in phone.seen if m.get("type") == "transcript"]
        await phone.drop()
    async with room.phone() as phone:
        mark = phone.mark()
        await phone.resume(sid)
        now = await phone.wait("event", since=mark, kind="speakers", why="resumed")
        assert in_the_end(kept + [now]) == numbers
        await phone.stop()
    assert [e["why"] for e in room.rows("events") if e.get("kind") == "speakers"] == ["introduced", "introduced",
                                                                                      "apart"]
    rows = speakers.resolved(room.rows("transcript"), room.rows("events"))
    assert [r["speaker_name"] for r in rows] == numbers
