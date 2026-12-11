"""(w22 T1) Talk detection: the room decides, the schedule hints (PROTOCOL.md, Day 2, T1; FAMILIAR_ROOM_TALK `offer`).
A talk that runs so late its slot's START has lapsed (day one: a START lapsed seconds before its talk) is introduced
by a made-up chair, applauded, then one voice holds the floor: the room offers START on a card of its own, naming the
programme's talk, and his START on it holds. When the room hears applause, thanks and then conversation, it asks
"Still in" with END under it. The model is the e2e fake: what it says of the room is scripted per phase."""
import asyncio
import datetime as dt
import json
from pathlib import Path

import pytest
from harness import Room, turns

PEOPLE = [
    {"name": "Juno Marsh", "slug": "juno-marsh", "one_line": "Studies tides."},
    {"name": "Wren Ito", "slug": "wren-ito", "one_line": "Builds paper batteries."},
]
SESSIONS = [
    {"id": 3, "date": "2031-03-07", "start": "16:00", "end": "16:20", "kind": "talk", "title": "Tidal Clocks",
     "stage": "Stage 1", "tags": [], "slugs": ["juno-marsh"], "people": [], "hosts": [],
     "url": "https://tickets.example/schedule/3"},
    {"id": 4, "date": "2031-03-07", "start": "16:40", "end": "17:00", "kind": "talk", "title": "Paper Batteries",
     "stage": "Stage 1", "tags": [], "slugs": ["wren-ito"], "people": [], "hosts": [],
     "url": "https://tickets.example/schedule/4"},
]
READ = "what a room at a conference is doing"            # words only the room's read carries


def said(now: str) -> str:
    return json.dumps({"now": now, "introduced": "", "applause": False, "thanks": False})


TALK = "The tide is a clock that runs on the moon, and every harbour keeps its own time by it, give or take."
LINES = [(5.0, 8.0, "Okay everyone, please find your seats, we are running a little late."),
         (10.0, 13.0, "Please welcome Juno Marsh."),
         (14.0, 16.0, "[Applause]")]
LINES += [(float(t), float(t) + 8.0, TALK) for t in range(20, 900, 10)]
LINES += [(900.0, 903.0, "That is all I have. Thank you all so much."), (904.0, 907.0, "[Applause]")]
LINES += [(float(t), float(t) + 6.0, "Hi, good to see you, did you grab a coffee yet?") for t in range(910, 1240, 10)]


def tapped() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def push_schedule(room: Room) -> None:
    path = Path(room.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"crawled": "2031-03-05 21:40 PST", "sessions": SESSIONS}))
    tmp.replace(path)


@pytest.mark.room(people=PEOPLE, stt=turns(*LINES), replies={READ: said("talk")},
                  env={"FAMILIAR_TALK_SIGNAL": "on", "FAMILIAR_ROOM_TALK": "offer", "FAMILIAR_SCHEDULE_PHONE": "on",
                       "FAMILIAR_THRESHOLD": "off", "FAMILIAR_CLOCK": "2031-03-07T16:27:00-08:00"})
async def test_the_room_offers_start_when_a_late_talk_begins_and_still_in_when_it_ends(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(200.0)                           # the introduction, applause, then three minutes of one voice
        card = await phone.wait("card", kind="notice", text="A talk has started: Tidal Clocks. START?")
        assert card["signal"]["talk"] == "room-1" and card["signal"]["schedule_id"] == "3"
        assert card["signal"]["by"] == "room"

        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="talk", talk="room-1", at=tap)   # his START on the room's card: good,
        status = await phone.wait("status", since=mark, mode_at=tap)         # though the slot's lapsed 2 minutes ago
        assert (status["mode"], status["talk"], status["mode_by"]) == ("talk", "room-1", "tap")

        await phone.hear(700.0)                           # the talk runs on
        room.model.replies[READ] = said("conversation")   # from here the room is talking among itself
        mark = phone.mark()
        await phone.hear(340.0)                           # thanks, applause, then conversation
        still = await phone.wait("card", since=mark, kind="notice",
                                 text="Still in Tidal Clocks? Tap END when it's over.")
        assert still["signal"]["talk"] == "room-1"        # the phone draws END under it
        await phone.stop()
    heard = [(e["state"], e["by"], e.get("talk")) for e in room.rows("events") if e.get("kind") == "room_talk"]
    assert heard == [("talk", "intro", "3"), ("between", "thanks", None)]
    reads = [r for r in room.rows("requests") if r.get("trigger") == "room_talk"]
    assert reads and all(r["ok"] for r in reads)
    assert "Juno" not in json.dumps(reads) and "tide" not in json.dumps(reads)   # what it said, never the room's words
    assert not [c for c in room.rows("cards") if str(c.get("text", "")).startswith("Scheduled now")]


@pytest.mark.room(people=PEOPLE, stt=turns(*LINES[:22]), replies={READ: said("talk")},
                  env={"FAMILIAR_TALK_SIGNAL": "on", "FAMILIAR_ROOM_TALK": "on", "FAMILIAR_SCHEDULE_PHONE": "on",
                       "FAMILIAR_THRESHOLD": "off", "FAMILIAR_CLOCK": "2031-03-07T16:27:00-08:00"})
async def test_with_the_room_switching_a_heard_talk_puts_him_in_talk_mode_and_his_end_undoes_it(room: Room):
    """Atin, Dec 5, 1:02 AM: "One switches itself." The phone is told the room set it (`mode_by`)."""
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        mark = phone.mark()
        await phone.hear(200.0)
        card = await phone.wait("card", since=mark, kind="notice",
                                text="A talk has started: Tidal Clocks. Talk mode is on; END undoes it.")
        status = await phone.wait("status", since=mark, mode="talk")
        assert (status["talk"], status["mode_by"]) == (card["signal"]["talk"], "room")
        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="casual", talk=card["signal"]["talk"], at=tap)   # his END undoes it
        status = await phone.wait("status", since=mark, mode_at=tap)
        assert (status["mode"], status["talk"], status["mode_by"]) == ("casual", None, "tap")
        await phone.stop()
    modes = [(e["mode"], e.get("by")) for e in room.rows("events") if e.get("kind") == "mode"]
    assert modes == [("talk", "room"), ("casual", None)]


@pytest.mark.room(people=PEOPLE, stt=turns(*[(float(t), float(t) + 8.0, TALK) for t in range(5, 400, 10)]),
                  replies={READ: said("talk")},
                  env={"FAMILIAR_TALK_SIGNAL": "on", "FAMILIAR_ROOM_TALK": "on", "FAMILIAR_SCHEDULE_PHONE": "on",
                       "FAMILIAR_THRESHOLD": "off", "FAMILIAR_CLOCK": "2031-03-07T16:42:00-08:00"})
async def test_a_talk_heard_with_no_introduction_is_recorded_and_switches_nothing(room: Room):
    """(T1-24) The Captain, Dec 5, 1:25 PM: a talk the room hears with no cue (no introduction, no applause: one voice
    holds the floor) begins for the record only. Under `on` the room switches nothing and shows no card of its own;
    the record names the programme's talk on then."""
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        mark = phone.mark()
        await phone.hear(300.0)
        began = await phone.wait("event", since=mark, kind="room_talk", by="read")
        assert (began["state"], began["talk"], began["record_only"]) == ("talk", "4", True)
        await phone.stop()
    assert not [c for c in room.rows("cards") if str(c.get("text", "")).startswith(("A talk has started", "Now in"))]
    assert [e for e in room.rows("events") if e.get("kind") == "mode"] == []


# (T1-28) Two stages at once, as on the second day: a hallway question names one stage's speaker by first name and
# finds him at that talk, then the chair introduces the other stage's speaker by first name alone ("... is up after
# this", no rule's phrase; the read names her). The talk is filed under the talk she was introduced to give, never the
# stage he was last found at (on main the two namings tie and the first talk found holds).
PARALLEL_PEOPLE = [
    {"name": "Tomas Reyes", "slug": "tomas-reyes", "one_line": "Maps rivers."},
    {"name": "Mira Okafor", "slug": "mira-okafor", "one_line": "Grows coral."},
]
PARALLEL = [
    {"id": 5, "date": "2031-03-07", "start": "16:30", "end": "17:00", "kind": "talk", "title": "River Maps",
     "stage": "Hall A", "tags": [], "slugs": ["tomas-reyes"], "people": [], "hosts": [],
     "url": "https://tickets.example/schedule/5"},
    {"id": 6, "date": "2031-03-07", "start": "16:30", "end": "17:00", "kind": "talk", "title": "Coral Gardens",
     "stage": "Hall B", "tags": [], "slugs": ["mira-okafor"], "people": [], "hosts": [],
     "url": "https://tickets.example/schedule/6"},
]
CORAL = "A reef is a city that grows its own walls, and every polyp in it keeps a little of the sea's time."
HALLWAY = [(float(t), float(t) + 6.0, "Hi, good to see you, did you grab a coffee yet?") for t in range(5, 60, 10)]
HALLWAY += [(62.0, 64.0, "Where's Tomas? I thought this was the river one."),
            (70.0, 76.0, "No idea, maybe the schedule changed again this morning."),
            (80.0, 86.0, "Hi, good to see you, did you grab a coffee yet?"),
            (100.0, 107.0, "Mira is up after this, she has the stage for the next half hour, so grab a chair.")]
HALLWAY += [(float(t), float(t) + 8.0, CORAL) for t in range(110, 700, 10)]


def introduced(name: str) -> str:
    return json.dumps({"now": "talk", "introduced": name, "applause": False, "thanks": False})


@pytest.mark.room(people=PARALLEL_PEOPLE, stt=turns(*HALLWAY),
                  replies={"Mira is up after this": introduced("Mira"), READ: said("conversation")},
                  env={"FAMILIAR_TALK_SIGNAL": "on", "FAMILIAR_ROOM_TALK": "on", "FAMILIAR_ATTENDED": "quiet",
                       "FAMILIAR_SCHEDULE_PHONE": "on", "FAMILIAR_THRESHOLD": "off",
                       "FAMILIAR_CLOCK": "2031-03-07T16:36:00-08:00"})
async def test_a_speaker_introduced_by_first_name_files_the_talk_under_her_stage_not_his_last(room: Room):
    path = Path(room.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"crawled": "2031-03-05 21:40 PST", "sessions": PARALLEL}))
    tmp.replace(path)
    attended = room.home / "personal" / "attended"
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(66.0)                            # the hallway and the question naming Hall A's speaker
        for _ in range(100):                              # a tick finds him there (Dec 5: two minutes before)
            if (attended / "2031-03-07-1630-hall-a.json").exists():
                break
            await asyncio.sleep(0.1)
        await phone.hear(44.0)                            # then the chair's introduction of Hall B's
        room.model.replies[READ] = said("talk")           # a read names her while its window holds her introduction
        mark = phone.mark()
        await phone.hear(240.0)
        began = await phone.wait("event", since=mark, kind="room_talk", state="talk")
        assert (began["by"], began.get("talk")) == ("intro", "6")
        await phone.hear(300.0)
        await phone.stop()
    records = {p.stem: json.loads(p.read_text()) for p in attended.glob("*.json")}
    river = records["2031-03-07-1630-hall-a"]           # where the question found him, to her introduction
    assert [v["source"] for v in river["visits"]] == ["heard"]
    assert not [line for line in river["lines"] if line["text"] == CORAL]
    coral = records["2031-03-07-1630-hall-b"]           # her talk, from where the room heard her introduced
    assert [v["source"] for v in coral["visits"]] == ["room"]
    assert sum(line["text"] == CORAL for line in coral["lines"]) > 30
