"""Leaving his card (PROTOCOL.md, "The leave-behind"; seat W14 Leave): at the end of a conversation the phone asks
`POST /leave` for one line Familiar writes from it, shows the code with the line he approved, and tells the server
(`POST /leave/shown`), which keeps it for the digest. Off the record no line is written and nothing he shows is kept.
*(w13 My Card)* The phone now only tells the server a card was left (a `leave` on the session's link); the server
writes the line in the background and keeps it the same way."""
import asyncio
import datetime as dt
import json

import aiohttp
import pytest
from harness import Room, turns

CONTACT = {"contact": {"name": "Ada Quill", "emails": ["ada@example.com"], "urls": ["https://example.com/ada"]},
           "event": "E2ECon"}
TALK = turns((0.2, 2.8, "So you count the anemones in each quadrat by hand at low tide?"),
             (3.0, 5.8, "Yes, and the fog on the lens ruins half the photographs every morning."),
             (6.0, 8.8, "I can send you the Monterey drone survey paper, it solved exactly that."))
BODY = "we talked about counting anemones by quadrat at low tide and fog on the lens. Ada will send the Monterey paper."
LEAVE = {"familiar_leave": json.dumps({"with": "Mara Lin", "began": "", "body": BODY})}


async def post(room: Room, path: str, body: dict) -> tuple[int, dict]:
    async with aiohttp.ClientSession() as http, http.post(room.url + path, json=body) as r:
        return r.status, await r.json()


def contact(room: Room) -> None:
    (room.home / "personal").mkdir(parents=True, exist_ok=True)
    (room.home / "personal" / "leave.json").write_text(json.dumps(CONTACT))


@pytest.mark.room(listener="off", stt=TALK, replies=LEAVE)
async def test_his_card_leaves_with_a_line_written_from_the_conversation_and_kept(room: Room):
    contact(room)
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(10.0)
        await phone.heard("I can send you the Monterey drone survey paper, it solved exactly that.")
        status, answer = await post(room, "/leave", {"session_id": sid, "with": "Mara Lin"})
        assert status == 200 and answer["reason"] is None, answer
        line = answer["line"] + " Mara will send her protocol."              # he edits it before SHOW CODE
        shown, _ = await post(room, "/leave/shown", {"session_id": sid, "line": line, "composed": answer["line"],
                                                     "with": answer["with"], "ref": "sheet-1", "rev": 1})
        await phone.stop()
    assert answer["head"].startswith("E2ECon, ") and answer["line"] == f"{answer['head']}: {BODY}"
    assert answer["with"] == "Mara Lin"
    asked = room.model.asked("familiar_leave")
    assert len(asked) == 1 and "the fog on the lens ruins half the photographs" in json.dumps(asked[0])
    assert shown == 200
    assert [(r["line"], r["edited"], r["ref"]) for r in room.rows("leave")] == [(line, True, "sheet-1")]


@pytest.mark.room(listener="off", stt=TALK, replies=LEAVE)
async def test_off_the_record_no_line_is_written_and_nothing_he_shows_is_kept(room: Room):
    contact(room)
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(10.0)
        await phone.heard("I can send you the Monterey drone survey paper, it solved exactly that.")
        await phone.send(type="ai_out")
        await phone.wait("event", kind="ai_out")
        status, answer = await post(room, "/leave", {"session_id": sid})
        shown, refused = await post(room, "/leave/shown", {"session_id": sid, "line": "anything", "ref": "sheet-1",
                                                           "rev": 1})
        await phone.stop()
    assert (status, answer["reason"], answer["body"]) == (200, "off_record", "")
    assert (shown, refused["reason"]) == (409, "off_record")
    assert room.model.asked("familiar_leave") == [] and not (room.session() / "leave.jsonl").exists()


@pytest.mark.room(listener="off", stt=TALK, replies=LEAVE)
async def test_my_card_records_the_card_he_left_and_its_line_is_written_in_the_background(room: Room):
    """(w13 My Card) The phone shows the code at once and only tells the server, on the session's own link behind the
    audio before it, that a card was left; the server writes the line, keeps it for the digest and answers by its
    ref, once per card however often the phone sends it."""
    contact(room)
    left = {"ref": "card-1", "with": "Mara Lin", "tz": "America/Los_Angeles"}
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(10.0)
        await phone.heard("I can send you the Monterey drone survey paper, it solved exactly that.")
        left["at"] = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        await phone.send(type="leave", **left)
        answer = await phone.wait("leave", ref="card-1")
        mark = phone.mark()
        await phone.send(type="leave", **left)                   # sent again, as on a new link
        repeat = await phone.wait("leave", ref="card-1", since=mark)
        await phone.stop()
    assert answer["kept"] is True and repeat["kept"] is True
    (row,) = room.rows("leave")
    assert row["line"].startswith("E2ECon, ") and row["line"].endswith(f": {BODY}"), row
    assert (row["composed"], row["edited"], row["with"], row["ref"], row["rev"], row["at"]) == (
        row["line"], False, "Mara Lin", "card-1", 1, left["at"])
    assert len(room.model.asked("familiar_leave")) == 1


SAYING = turns((0.2, 2.8, "So you count the anemones in each quadrat by hand at low tide?"),
               (3.0, 5.8, "Yes, and the fog on the lens ruins half the photographs every morning."),
               (6.0, 14.0, "I will send you the Monterey drone survey paper tonight, here is my card."))


@pytest.mark.room(listener="off", stt=SAYING, replies=LEAVE)
async def test_the_promise_he_is_still_saying_as_he_taps_is_on_his_card(room: Room):
    contact(room)
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(8.0)                             # the promise began at 6 s and is not finished
        await phone.heard("Yes, and the fog on the lens ruins half the photographs every morning.")
        status, answer = await post(room, "/leave", {"session_id": sid})
        await phone.stop()
    assert status == 200 and answer["reason"] is None, answer
    (asked,) = room.model.asked("familiar_leave")
    assert "I will send you the Monterey drone survey paper tonight" in json.dumps(asked)


@pytest.mark.room(listener="off", stt=SAYING, replies=LEAVE)
async def test_the_promise_he_is_still_saying_as_he_leaves_his_card_is_on_it(room: Room):
    """(review of 9e134f3, M2) The same through MY CARD: the card left goes behind the audio before it, and the words
    still being transcribed then are in its line."""
    contact(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(8.0)                             # the promise began at 6 s and is not finished
        await phone.heard("Yes, and the fog on the lens ruins half the photographs every morning.")
        tapped = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        await phone.send(type="leave", ref="tap-1", at=tapped)
        answer = await phone.wait("leave", ref="tap-1")
        await phone.stop()
    assert answer["kept"] is True
    (asked,) = room.model.asked("familiar_leave")
    assert "I will send you the Monterey drone survey paper tonight" in json.dumps(asked)
    (row,) = room.rows("leave")
    assert row["ref"] == "tap-1" and row["composed"].endswith(BODY)


@pytest.mark.room(listener="off", stt=TALK, replies=LEAVE)
async def test_after_a_pause_the_conversation_before_it_is_never_written_up(room: Room):
    contact(room)
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(10.0)
        await phone.heard("I can send you the Monterey drone survey paper, it solved exactly that.")
        await phone.send(type="ai_out")
        await phone.wait("event", kind="ai_out")
        await phone.send(type="ai_in")
        await phone.wait("event", kind="ai_in")
        status, answer = await post(room, "/leave", {"session_id": sid, "with": "Jun Park"})
        await phone.stop()
    assert (status, answer["reason"], answer["body"]) == (200, "nothing_heard", "")
    assert room.model.asked("familiar_leave") == []


LATER = turns(*[(t["start"], t["end"], t["text"]) for t in TALK],
              (25.0, 28.0, "Hi, I'm Jun Park, a different person, met long after the card was left."))


@pytest.mark.room(listener="off", stt=LATER, replies=LEAVE)
async def test_a_card_sent_late_reads_its_own_moment_by_the_place_it_carries(room: Room):
    """(The verifier's MC2, 11:25 AM) A card left at 10 s reaches the server only after 30 s of audio (a relaunch's
    queue, or a resend after a restart): its line is read at the place it carries, not where the audio stands."""
    contact(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(30.0)
        await phone.heard("Hi, I'm Jun Park, a different person, met long after the card was left.")
        tapped = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        await phone.send(type="leave", ref="late-1", at=tapped, sample=10 * 16000)
        answer = await phone.wait("leave", ref="late-1")
        await phone.stop()
    assert answer["kept"] is True
    (asked,) = room.model.asked("familiar_leave")
    assert "Monterey drone survey paper" in json.dumps(asked) and "Jun Park" not in json.dumps(asked)


BACKLOG = turns(*[(float(s), s + 3.5, f"At minute {s} we kept counting the anemones in each quadrat at low tide.")
                  for s in range(0, 32, 4)],
                (33.0, 38.5, "I will send you the Monterey drone survey paper tonight, here is my card."))


@pytest.mark.room(listener="off", stt=BACKLOG, replies=LEAVE, stt_lag=0.2)
async def test_a_card_left_after_a_backlog_is_written_once_its_words_are_heard(room: Room):
    """(The verifier's MC1, as the phone does it) Back online, 40 s of audio arrive at once and the card left behind
    them; the recognizer takes 8 s to read them (a real one's pace): the line waits for the promise said before the
    tap, however long the backlog takes (up to 120 s), not 5 s."""
    contact(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(40.0)
        tapped = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        await phone.send(type="leave", ref="late-1", at=tapped, sample=40 * 16000)
        answer = await phone.wait("leave", timeout=30, ref="late-1")
        await phone.stop()
    assert answer["kept"] is True
    (asked,) = room.model.asked("familiar_leave")
    assert "I will send you the Monterey drone survey paper tonight" in json.dumps(asked)


@pytest.mark.room(listener="off", stt=TALK, replies=LEAVE)
async def test_a_card_left_at_end_is_written_by_the_next_server_after_a_crash(room: Room):
    """(Captain, 1:59 PM: data loss first) He leaves his card and taps End; the server dies while the line is being
    written (the model still answering), after the session ended, so the phone has let it go. The next server writes
    it when it starts, once."""
    contact(room)
    room.model.delays["familiar_leave"] = 10.0
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(10.0)
        await phone.heard("I can send you the Monterey drone survey paper, it solved exactly that.")
        tapped = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        await phone.send(type="leave", ref="end-1", at=tapped, sample=10 * 16000)
        await phone.stop()
    for _ in range(100):                                  # the line is being written
        if room.model.asked("familiar_leave"):
            break
        await asyncio.sleep(0.05)
    assert room.model.asked("familiar_leave") and not room.rows("leave")
    room.kill()                                           # as a crash: nothing finalized
    room.model.delays.clear()
    room.serve()
    for _ in range(200):
        if room.rows("leave"):
            break
        await asyncio.sleep(0.05)
    (row,) = room.rows("leave")
    assert row["ref"] == "end-1" and row["at"] == tapped and row["composed"].endswith(BODY)
    assert len(room.model.asked("familiar_leave")) == 2
