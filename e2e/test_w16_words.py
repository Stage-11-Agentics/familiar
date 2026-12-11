"""The phone's own words (PROTOCOL.md, `words`, w16): the lines its recognizer finalizes are decided on at once, so a
card comes while the audio is still on its way (on cellular it ran a minute behind the room). Atlas's lines for the
same audio land later and stay the record; they are never decided again.

Here no audio is sent until the phone's lines have been answered: the scripted Atlas lines fall due only once it is.
"""
import asyncio
import datetime as dt
import json
import time

import pytest
from harness import Phone, Room, lib, reply, turns

BEES = {"planted the orchard": reply("comment", "Ask what the bees pollinated.")}
ON = {"FAMILIAR_PHONE_WORDS": "on"}   # the deploy's default; off, `words` are dropped unread

ORCHARD = turns((0.5, 6.5, "My grandmother planted the orchard on the hill."),
                (7.0, 12.5, "She kept bees between the old rows."),
                (13.0, 19.0, "Every autumn the whole street came to press cider."))
# what the phone's recognizer wrote for the same three stretches: cut a little apart, one word its own way
PHONE_ORCHARD = [(0.4, 6.6, "My grandmother planted the orchard on the hill"),
                 (7.1, 12.4, "she kept bees between the old rows"),
                 (13.0, 19.1, "every autumn the whole street came to press sider")]
OAK = (19.6, 23.0, "she buried a letter under the old oak")   # (w15) said off the record: never written


def now_iso(ago: float = 0.0) -> str:
    return (dt.datetime.now().astimezone() - dt.timedelta(seconds=ago)).isoformat(timespec="milliseconds")


async def say_words(phone: Phone, lines: list[tuple[float, float, str]], prefix: str = "w",
                    said_at: str | None = None) -> None:
    for i, (start, end, text) in enumerate(lines, 1):
        await phone.send(type="words", text=text, audio_start=start, audio_end=end, ref=f"{prefix}{i}",
                         said_at=said_at or now_iso())


def words_rows(room: Room) -> list[dict]:
    path = room.session() / "words.jsonl"
    return lib.read_jsonl(path) if path.exists() else []


@pytest.mark.room(env=ON, stt=ORCHARD, replies=BEES)
async def test_the_phones_own_words_bring_a_card_before_the_audio_and_atlas_lines_bring_no_second(room: Room):
    async with room.phone() as phone:
        await phone.start()
        sent = time.monotonic()
        await say_words(phone, PHONE_ORCHARD)
        thinking = await phone.wait("listener", state="thinking")
        card = await phone.wait("card")
        took = time.monotonic() - sent
        assert phone.samples == 0 and phone.all("transcript") == []      # not one sample of audio went
        mark = phone.mark()
        await phone.hear(20.0)                                          # the audio lands late: Atlas's lines come
        await phone.heard("Every autumn the whole street came to press cider.", since=mark)
        await phone.never("listener", 2.0, since=mark, state="thinking")   # a pause's worth and more: no request
        await phone.stop()
    print(f"card {took:.1f} s after the phone's last line, with no audio sent")
    assert thinking["trigger"] == "pause" and card["text"] == "Ask what the bees pollinated."
    assert [r["trigger"] for r in room.rows("requests")] == ["pause"]
    assert "press sider" in room.model.said_to_it() and "press cider" not in room.model.said_to_it()
    assert [r["text"] for r in room.rows("transcript")] == [t["text"] for t in ORCHARD]   # the record is Atlas's
    rows = words_rows(room)
    assert [(r["row"], r.get("taken")) for r in rows if r["row"] == "words"] == [("words", True)] * 3
    assert sorted(r["line"] for r in rows if r["row"] == "seen") == ["t1", "t2", "t3"]
    assert [c["id"] for c in room.rows("cards")] == [card["id"]]


@pytest.mark.room(env=ON, stt=turns((0.2, 1.8, "Later we will hear from Odile Marchetti."), (2.2, 3.8, "That is all.")),
                  listener="off", people=[{"slug": "odile-marchetti", "name": "Odile Marchetti",
                                           "sounds_like": ["Odeel Marketti"], "one_line": "Restores old orchards."}])
async def test_a_name_in_the_phones_words_brings_its_persons_card_once(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, [(0.2, 1.9, "later we will hear from Odeel Marketti")])
        card = await phone.wait("card", kind="person")
        assert phone.samples == 0
        mark = phone.mark()
        await phone.hear(5.0)
        await phone.heard("That is all.", since=mark)
        await phone.never("card", 0.5, since=mark)
        await phone.stop()
    assert (card["person"]["slug"], card["heard"]) == ("odile-marchetti", "mentioned")
    assert [c["person"]["slug"] for c in room.rows("cards")] == ["odile-marchetti"]


END = "Tap Menu at the top left, then End."


@pytest.mark.room(env=ON, stt=turns((0.2, 3.0, "App question: how do I end a session?"), (3.4, 4.6, "That is all.")),
                  replies={"how do I end a session": reply("answer", END)})
async def test_an_app_question_in_the_phones_words_is_answered_once(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, [(0.2, 3.1, "app question how do I end a session")])
        card = await phone.wait("card", kind="help")
        assert phone.samples == 0
        mark = phone.mark()
        await phone.hear(6.0)
        await phone.heard("That is all.", since=mark)
        await phone.never("listener", 1.6, since=mark, state="thinking")
        await phone.stop()
    assert card["text"] == END and len(phone.all("card", kind="help")) == 1
    assert [r["trigger"] for r in room.rows("requests")] == ["help"] and len(room.model.requests) == 1


@pytest.mark.room(env=ON, stt=ORCHARD, replies=BEES)
async def test_off_the_record_the_phones_words_wait_for_his_tap_back_on(room: Room):
    """(w15) Lines that come while he is off wait for his tap back on. One said before the server took his pause is
    decided then; one said inside it (by its `said_at`) is dropped with no words kept, whatever the phone says."""
    async with room.phone() as phone:
        await phone.start()
        before = now_iso(ago=1.0)                         # on the record, a second before his pause
        mark = phone.mark()
        await phone.send(type="ai_out")                   # his own pause
        await phone.wait("event", since=mark, kind="ai_out")
        await say_words(phone, PHONE_ORCHARD, said_at=before)   # came late, while he was off
        await say_words(phone, [OAK], prefix="x")               # said inside his pause
        await phone.never("listener", 2.0, since=mark, state="thinking")
        await phone.send(type="ai_in")
        card = await phone.wait("card", since=mark)
        await phone.stop()
    assert card["text"] == "Ask what the bees pollinated."
    rows = [r for r in words_rows(room) if r["row"] == "words"]
    assert [(r.get("text"), r["taken"], r["why"]) for r in rows] == [
        *[(text, True, None) for _, _, text in PHONE_ORCHARD], (None, False, "off_record")]
    assert "under the old oak" not in json.dumps(rows) and "under the old oak" not in room.model.said_to_it()


@pytest.mark.room(env=ON, stt=ORCHARD, replies=BEES)
async def test_the_phones_words_from_a_pause_a_viewer_made_are_dropped(room: Room):
    async with room.phone() as phone, room.phone() as panel:
        await phone.start()
        await panel.watch(phone.session_id)
        mark = phone.mark()
        await panel.send(type="ai_out")                   # the panel's pause: the phone hears on until it knows
        await phone.wait("event", since=mark, kind="ai_out")
        await say_words(phone, PHONE_ORCHARD)
        await say_words(phone, PHONE_ORCHARD)             # sent again on a new link: the same refs, taken once
        await panel.send(type="ai_in")
        await phone.wait("event", since=mark, kind="ai_in")
        await phone.never("listener", 2.0, since=mark, state="thinking")
        await phone.stop()
    rows = [r for r in words_rows(room) if r["row"] == "words"]
    assert [(r["taken"], r["why"]) for r in rows] == [(False, "off_record")] * 3
    assert all("text" not in r for r in rows)             # (w15) nothing said off the record is written
    assert room.model.requests == [] and room.rows("cards") == []


@pytest.mark.room(stt=ORCHARD, replies=BEES)
async def test_switched_off_the_phones_words_are_dropped_and_atlas_lines_decide_as_before(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, PHONE_ORCHARD)
        await phone.never("listener", 2.5, state="thinking")
        await phone.hear(20.0)
        card = await phone.wait("card")
        await phone.stop()
    assert phone.all("error") == [] and card["text"] == "Ask what the bees pollinated."
    assert "press cider" in room.model.said_to_it() and "press sider" not in room.model.said_to_it()
    assert words_rows(room) == []


# (w16 repair, the Merge Captain's review of a26ef4d: PW2, PW3, PW5, PW7)

@pytest.mark.room(env=ON, listener="off",
                  stt=turns((0.2, 3.0, "The cards are too small, feedback item."), (3.4, 4.6, "That is all.")))
async def test_a_key_only_atlas_wrote_is_still_his(room: Room):
    """PW2 (Fable's): the phone heard the words but not the key; Atlas's matched line holds it."""
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, [(0.2, 3.1, "the cards are too small feedback item")])
        await phone.hear(6.0)
        await phone.wait("card", kind="feedback")
        await phone.stop()
    assert len(room.rows("feedback")) == 1 and "t1" in room.meta()["afterglow_left_out"]


@pytest.mark.room(env=ON, listener="off",
                  stt=turns((0.2, 3.0, "The orchard has apples and pears."), (3.4, 4.6, "That is all.")))
async def test_a_key_only_the_phone_wrote_is_his_when_atlas_came_first(room: Room):
    """PW2, the other way round (Astra's): on Wi-Fi Atlas's line lands first, without the key the phone heard."""
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(6.0)
        await phone.heard("That is all.")
        await say_words(phone, [(0.2, 3.1, "The orchard has apples and pears. Mark that.")])
        await phone.wait("card", kind="mark")
        await phone.stop()
    assert len(room.rows("marks")) == 1


@pytest.mark.room(env=ON, listener="off",
                  stt=turns((0.2, 3.0, "The cards are too small to read."), (3.4, 4.4, "Feedback item.")))
async def test_words_an_item_said_alone_takes_at_the_stop_leave_the_record_with_atlas_line(room: Room):
    """PW3 (Fable's): a claim made at the stop reaches Atlas's line matched with the phone's."""
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, [(0.2, 3.1, "the cards are too small to read"), (3.4, 4.5, "feedback item")])
        await phone.hear(6.0)
        await phone.heard("Feedback item.")
        await phone.stop()
    assert len(room.rows("feedback")) == 1
    assert {"t1", "t2"} <= set(room.meta()["afterglow_left_out"])


@pytest.mark.room(env=ON, stt=ORCHARD, replies=BEES)
async def test_a_line_heard_across_his_pause_is_dropped_and_one_after_it_is_taken(room: Room):
    """PW5: the phone hears nothing off the record; a line whose audio runs across the point he went off is dropped
    (`off_record`, *(w15)* with no words kept) even when its `said_at` is before the pause; one after it is taken."""
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(2.0)
        before = now_iso(ago=1.0)
        mark = phone.mark()
        await phone.send(type="ai_out")
        await phone.wait("event", since=mark, kind="ai_out")
        await say_words(phone, [(1.5, 2.5, "my grandmother planted")], said_at=before)
        await phone.send(type="ai_in")
        await phone.wait("event", since=mark, kind="ai_in")
        await asyncio.sleep(0.05)                         # past the millisecond his `ai_in` was written in
        await say_words(phone, [(2.6, 8.0, "the orchard on the hill and bees")], prefix="x")   # said back on
        await phone.stop()
    rows = [r for r in words_rows(room) if r["row"] == "words"]
    assert [(r.get("text"), r["taken"], r["why"]) for r in rows] == [
        (None, False, "off_record"), ("the orchard on the hill and bees", True, None)]


@pytest.mark.room(env=ON, stt=ORCHARD, replies=BEES)
async def test_more_on_a_card_from_the_phones_words_reads_them_before_the_audio(room: Room):
    """PW7 (Astra's): MORE on a card the phone's words made, before any audio, reads those words."""
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, PHONE_ORCHARD)
        card = await phone.wait("card")
        asked = len(room.model.requests)
        await phone.send(type="more", id=card["id"])
        await phone.wait("more", id=card["id"])
        await phone.stop()
    assert phone.samples == 0
    assert any("between the old rows" in json.dumps(r) for r in room.model.requests[asked:])


# (w16, the merge with W16 Wake)

@pytest.mark.room(env=ON, stt=turns((0.2, 3.5, "Hey Phosphor, what time is lunch?"), (4.0, 5.2, "That is all.")))
async def test_a_wake_word_only_atlas_wrote_is_still_asked(room: Room):
    """The phone heard the question but not the name; Atlas's matched line holds the wake word: it is asked, once."""
    async with room.phone() as phone:
        await phone.start()
        await say_words(phone, [(1.2, 3.6, "what time is lunch")])
        await phone.hear(6.0)
        await phone.wait("listener", state="thinking", trigger="direct")
        await phone.heard("That is all.")
        await phone.stop()
    direct = [r for r in room.rows("requests") if r["trigger"] == "direct" and r["step"] == "quick"]
    assert len(direct) == 1
