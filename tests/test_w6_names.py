"""W6 Names: the room in the listening frame (PROTOCOL.md, w6). The matcher's `sounds_like` is in test_people.py."""
import asyncio

from test_w5_listener import CANON, DECIDE, Script

from familiar import canon as fcanon
from familiar import listener as fl
from familiar import people as fp
from hearth import canon as hcanon

PEOPLE = fp.People([
    {"name": "Mira", "slug": "mira", "one_line": "Writes about harbor charts.", "sounds_like": ["Myra"]},
    {"name": "Wren  Orr", "slug": "wren", "one_line": " ".join(f"w{i}" for i in range(40)),
     "sounds_like": ["Renn", "Renn Orr"]},
    {"name": "ysolde", "slug": "ysolde", "speakable": False, "one_line": "Never said aloud."},
    {"name": "Ines Okonkwo", "slug": "ines"}])


def test_no_people_no_place_leaves_the_frame_as_it_was():
    assert fcanon.room(None) == "" and fcanon.room(fp.People([])) == ""
    assert fcanon.listening_frame("personal", room_text="") == fcanon.listening_frame("personal")
    assert "You are at" not in fcanon.listening_frame("personal")


def test_the_room_names_the_place_and_each_speakable_person():
    room = fcanon.room(PEOPLE, "the Harbor Conference")
    assert room.startswith("You are at the Harbor Conference.\n\n")
    assert '\n- Mira (speech-to-text has written it "Myra"): Writes about harbor charts.\n' in room
    assert ('\n- Wren Orr (speech-to-text has written it "Renn", "Renn Orr"): '
            + " ".join(f"w{i}" for i in range(fcanon.ROSTER_WORDS)) + "\n") in room
    assert "\n- Ines Okonkwo\n" in room                                # no one_line: the name alone
    assert "ysolde" not in room                                     # never said, so never heard
    assert "Familiar's server shows that person's card" in room and "never write a card that says who" in room
    assert "sounds like two of them as either, without choosing" in room   # (d1) the server's one card names both
    assert "(one card naming both, when it could be either)" in room and "NOT COMING" not in room
    assert fcanon.room(None, "the Harbor Conference") == "You are at the Harbor Conference."
    frame = fcanon.listening_frame("personal", room_text=room)
    assert frame.index(room) < frame.index("Session: realm personal")


def test_event_from_the_environment(monkeypatch):
    monkeypatch.setenv(fcanon.EVENT_ENV, "  the   Harbor Conference ")
    assert fcanon.event() == "the Harbor Conference"
    monkeypatch.delenv(fcanon.EVENT_ENV)
    assert fcanon.event() == ""


def test_the_room_is_in_the_first_user_turn_only_and_never_in_the_system_prompt():
    decide = Script("claude-haiku-5-5", ["NOTHING", "NOTHING"])
    room = fcanon.room(PEOPLE, "the Harbor Conference")
    e = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                  config=DECIDE, backend=decide, room_text=room)

    async def go() -> None:
        for now in (1.0, 100.0):
            e.heard(now, now + 50.0, "a line", now)
            await e.poll(now)
            await e.drain()
    asyncio.run(go())
    first, second = decide.requests
    text = [text_of(m["content"]) for m in second["messages"] if m["role"] == "user"]
    assert len(text) == 2 and room in text[0] and room not in text[1]
    assert text_of(first["messages"][0]["content"]) == text[0]          # the cached prefix holds
    assert all(room not in b["text"] for b in first["system"])


def text_of(content) -> str:
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)
