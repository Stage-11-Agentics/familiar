"""His day (PROTOCOL.md, "His day", w14): the first Start of a part of the day opens with the Threshold, and "my day"
said or typed changes his day without ever reaching the listener that hears the room."""
import json

import pytest
from harness import Room, newest_user, turns

PEOPLE = [
    {"name": "Ada Quill", "slug": "ada-quill",
     "talks": [{"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Stage 1", "kind": "talk",
                "title": "", "url": "https://tickets.example/schedule/132"}]},
    {"name": "Bram Ostrow", "slug": "bram-ostrow",
     "talks": [{"date": "2026-12-06", "start": "14:40", "time": "2:40–3:10 PM", "stage": "Stage 2", "kind": "talk",
                "title": "", "url": "https://tickets.example/schedule/133"}]},
]
SUNDAY = {"FAMILIAR_CLOCK": "2026-12-06T13:00:00-08:00"}
QUIET = {**SUNDAY, "FAMILIAR_THRESHOLD": "off"}
FRAME = "Here is the programme"          # in the user turn of every read of his day, never in the listener's


def change(**fields: list) -> str:
    return json.dumps({"kind": "change", **fields})


def listener_requests(room: Room) -> list[dict]:
    return [r for r in room.model.requests if FRAME not in newest_user(r)]


def picks(room: Room) -> list[str]:
    return [p["label"] for p in json.loads(room.familiar("myday", "--json", "show").stdout)]


@pytest.mark.room(people=PEOPLE, env=SUNDAY)
async def test_the_first_start_of_the_afternoon_says_his_day_once(room: Room):
    assert room.familiar("myday", "pick", "ada", "--day", "2026-12-06").returncode == 0
    async with room.phone() as phone:
        await phone.start()
        card = await phone.wait("card", kind="day")
        await phone.stop()
    async with room.phone() as again:
        await again.start()
        await again.never("card", 2.0, kind="day")
        await again.stop()
    assert card["day"]["reason"] == "threshold" and card["day"]["part"] == "afternoon"
    assert card["text"].startswith("Sunday afternoon at ") and "Next: Ada Quill 2:10 PM (Stage 1)." in card["text"]


@pytest.mark.room(people=PEOPLE, env=QUIET, replies={"Bram instead of Ada": change(add=["133"], remove=["132"])})
async def test_typed_my_day_changes_his_day_and_the_room_never_hears_it(room: Room):
    room.familiar("myday", "pick", "ada", "--day", "2026-12-06")
    async with room.phone() as phone:
        await phone.start()
        mark = phone.mark()
        await phone.send(type="say", text="my day: Bram instead of Ada")
        say = await phone.wait("event", since=mark, kind="say")
        card = await phone.wait("card", since=mark, kind="day")
        await phone.stop()
    assert say["to"] == "app"
    assert card["text"].startswith("Picked Bram Ostrow 2:40 PM Sun. Dropped Ada Quill 2:10 PM Sun.")
    assert picks(room) == ["Bram Ostrow"]
    reads = [r for r in room.rows("requests") if r["trigger"] == "day"]
    assert len(reads) == 1 and reads[0]["card_id"] == card["id"]
    assert not any("Bram instead" in newest_user(r) for r in listener_requests(room))


@pytest.mark.room(people=PEOPLE, env=QUIET,
                  stt=turns((0.5, 2.0, "So, my day, honestly, was a mess."), (3.0, 4.5, "My day. Pick Bram Ostrow.")),
                  replies={"was a mess": json.dumps({"kind": "none"}), "Pick Bram": change(add=["133"])})
async def test_said_my_day_changes_it_and_the_rooms_my_day_shows_nothing(room: Room):
    async with room.phone() as phone:
        await phone.start()
        mark = phone.mark()
        await phone.hear(5.0)
        card = await phone.wait("card", since=mark, kind="day")
        await phone.never("card", 1.5, since=phone.seen.index(card) + 1, kind="day")
        await phone.stop()
    assert card["text"].startswith("Picked Bram Ostrow 2:40 PM Sun.") and picks(room) == ["Bram Ostrow"]
    assert [r["trigger"] for r in room.rows("requests") if r["trigger"] == "day"] == ["day", "day"]
    assert not any("was a mess" in newest_user(r) or "Pick Bram" in newest_user(r) for r in listener_requests(room))
