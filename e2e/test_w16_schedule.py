"""The conference's programme (PROTOCOL.md, "The programme", w16): the agent knows the schedule when it is asked
about it, typed or spoken, and the phone is served its own copy. Thu Dec 3, 9:59 AM: asked for tomorrow's first
speaker, the agent said "still unknown to me"; the schedule was on the server and no request carried it."""
import gzip
import json
from pathlib import Path

import aiohttp
import pytest
from harness import Room, newest_user, reply, turns

PEOPLE = [
    {"name": "Ines Okafor", "slug": "ines-okafor", "one_line": "Runs a tide lab."},
    {"name": "Bram Solheim", "slug": "bram-solheim", "one_line": "Studies estuaries."},
    {"name": "Osric Adeyemi", "slug": "osric-adeyemi", "one_line": "Builds paper batteries."},
]


def row(id_, day, start, end, kind, title, stage="Stage 1", slugs=(), description=None):
    out = {"id": id_, "date": f"2031-03-{day:02d}", "start": start, "end": end, "kind": kind, "title": title,
           "stage": stage, "tags": [], "slugs": list(slugs), "people": [], "hosts": [],
           "url": f"https://tickets.example/schedule/{id_}"}
    return {**out, "description": description} if description else out


SESSIONS = [
    row(1, 7, "14:00", "15:00", "checkin", "Check-in", "Main hall"),
    row(2, 7, "15:00", "15:45", "keynote", "Ines Okafor", "Main hall", ["ines-okafor"]),
    row(3, 7, "16:00", "16:30", "talk", "Tidal Clocks", "Stage 1", ["bram-solheim"],
        "How estuaries keep time, with a demonstration."),
    row(4, 7, "16:00", "16:30", "talk", "Paper Batteries", "Stage 2", ["osric-adeyemi"]),
    row(5, 7, "18:00", "19:00", "meal", "Dinner", "Main hall"),
]
ON = {"FAMILIAR_PROGRAMME": "on", "FAMILIAR_SCHEDULE_PHONE": "on", "FAMILIAR_THRESHOLD": "off",
      "FAMILIAR_EVENT": "the Tide Conference"}
THE_DAY_BEFORE = {**ON, "FAMILIAR_CLOCK": "2031-03-06T10:00:00-08:00"}
FIRST = "Its first speaker, at Fri Mar 7, 3:00 PM: Ines Okafor (keynote, Main hall)."
HEY = "Hey Gregorovich, who is the first speaker tomorrow?"
KEY, OPENS = "who is the first speaker tomorrow", "Ines Okafor opens it: the 3 PM keynote."
ROOM = turns((0.5, 8.0, "So who is the first speaker tomorrow, does anyone know?"),
             (8.5, 20.0, "I would like to have a question ready for whoever opens the conference."))


def push_schedule(room: Room, sessions: list[dict] = SESSIONS) -> None:
    """The schedule arrives beside the people file while the server runs, as the conference data seat pushes it."""
    path = Path(room.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"crawled": "2031-03-05 21:40 PST", "sessions": sessions}))
    tmp.replace(path)


@pytest.mark.room(people=PEOPLE, env=THE_DAY_BEFORE,
                  replies={"who is the first speaker tomorrow": reply("answer", "Ines Okafor, the keynote at 3 PM.")})
async def test_a_typed_question_about_tomorrows_first_speaker_is_asked_with_the_programme(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("who is the first speaker tomorrow?")
        await phone.stop()
    assert [c["text"] for c in cards] == ["Ines Okafor, the keynote at 3 PM."]
    asked = newest_user(room.model.asked("who is the first speaker tomorrow")[0])
    assert "[familiar: the programme]" in asked and "The programme of the Tide Conference" in asked
    assert "Fri Mar 7, 3:00–3:45 PM · Main hall · keynote · Ines Okafor" in asked
    assert "Fri Mar 7, 4:00–4:30 PM · Stage 1 · talk · Bram Solheim: Tidal Clocks" in asked
    assert "About: How estuaries keep time, with a demonstration." in asked
    assert "It is Thursday March 6, 10:00 AM Pacific. The conference has not started." in asked
    assert "Tomorrow, Friday March 7, opens with Check-in at Fri Mar 7, 2:00 PM." in asked and FIRST in asked
    assert asked.index("[familiar: the programme]") < asked.index("who is the first speaker tomorrow")
    for request in room.model.requests:                   # in the user turn, never a canon's system prompt
        assert "the programme" not in json.dumps(request.get("system"))


@pytest.mark.room(people=PEOPLE, env=THE_DAY_BEFORE, stt=turns((0.5, 6.0, HEY)),
                  replies={KEY: reply("answer", OPENS)})
async def test_hey_gregorovich_asked_aloud_about_the_first_speaker_answers_from_the_programme(room: Room):
    """His words of Thu Dec 3, 9:59 AM, as they now go: a direct question (W16 Wake), the programme in its turn."""
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(7.0)
        await phone.heard(HEY)
        thinking = await phone.wait("listener", state="thinking", trigger="direct")
        card = await phone.wait("card", kind="answer")
        await phone.wait("listener", state="done", id=thinking["id"])
        await phone.stop()
    assert card["text"] == "Ines Okafor opens it: the 3 PM keynote."
    direct = room.model.asked("who is the first speaker tomorrow")
    assert direct and {r["trigger"] for r in room.rows("requests")} == {"direct"}
    for request in direct:                                # the quick card's request and the writer's
        first, second = [m for m in request["messages"] if m["role"] == "user"][-1]["content"]
        assert "[familiar: a direct question]" in first["text"] and "Never say you lack the schedule" in first["text"]
        assert "[familiar: the programme]" in first["text"] and first["cache_control"]
        assert "Fri Mar 7, 3:00–3:45 PM · Main hall · keynote · Ines Okafor" in first["text"]
        assert second["text"].startswith("[familiar: the clock] It is Thursday March 6, 10:00 AM Pacific.")
        assert FIRST in second["text"] and "the programme" not in json.dumps(request.get("system"))


@pytest.mark.room(people=PEOPLE, env=THE_DAY_BEFORE, stt=ROOM,
                  replies={KEY: reply("comment", OPENS)})
async def test_the_rooms_talk_about_the_first_speaker_reaches_the_agent_with_the_programme(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(21.0)
        await phone.heard("I would like to have a question ready for whoever opens the conference.")
        card = await phone.wait("card", kind="comment")
        await phone.stop()
    assert card["text"] == "Ines Okafor opens it: the 3 PM keynote."
    heard = newest_user(room.model.asked("who is the first speaker tomorrow")[0])
    assert "Fri Mar 7, 3:00–3:45 PM · Main hall · keynote · Ines Okafor" in heard and FIRST in heard
    assert 'Its first round of talks, at Fri Mar 7, 4:00 PM: Bram Solheim, \\"Tidal Clocks\\" (Stage 1); ' \
           'Osric Adeyemi, \\"Paper Batteries\\" (Stage 2).' in heard


@pytest.mark.room(people=PEOPLE, env={**ON, "FAMILIAR_CLOCK": "2031-03-07T16:10:00-08:00"},
                  replies={"what is on now": reply("answer", "Tidal Clocks on Stage 1, Paper Batteries on Stage 2.")})
async def test_during_the_conference_the_agent_is_told_what_is_on_now_and_next(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        done, cards = await phone.say("what is on now?")
        await phone.stop()
    assert [c["text"] for c in cards] == ["Tidal Clocks on Stage 1, Paper Batteries on Stage 2."]
    asked = newest_user(room.model.asked("what is on now")[0])
    assert "It is Friday March 7, 4:10 PM Pacific. It is day 1 of 1 of the conference." in asked
    assert 'On now: Bram Solheim, \\"Tidal Clocks\\" (Stage 1, until Fri Mar 7, 4:30 PM); Osric Adeyemi, ' \
           '\\"Paper Batteries\\" (Stage 2, until Fri Mar 7, 4:30 PM). Next, at Fri Mar 7, 6:00 PM: Dinner.' in asked


@pytest.mark.room(people=PEOPLE, env=THE_DAY_BEFORE)
async def test_the_phone_is_served_the_schedule_and_a_pushed_file_with_no_restart(room: Room):
    assert (await room.get("/schedule"))[0] == 404        # nothing pushed yet
    push_schedule(room)
    async with aiohttp.ClientSession() as http:
        async with http.get(room.url + "/schedule") as r:
            first, etag = await r.json(), r.headers["ETag"]
        async with http.get(room.url + "/schedule", headers={"If-None-Match": etag}) as r:
            unchanged = r.status
        renamed = [dict(s, title="Tidal Clocks, Revised") if s["id"] == 3 else s for s in SESSIONS]
        push_schedule(room, renamed)
        async with http.get(room.url + "/schedule", headers={"If-None-Match": etag}) as r:
            second = await r.json()
    assert etag == f'"{first["version"]}"' and unchanged == 304
    day = first["days"][0]
    assert (day["date"], day["name"]) == ("2031-03-07", "Friday March 7")
    assert [s["label"] for s in day["sessions"]] == ["Check-in", "Ines Okafor", "Bram Solheim", "Osric Adeyemi",
                                                     "Dinner"]
    bram = next(s for s in first["speakers"] if s["slug"] == "bram-solheim")
    assert bram["sessions"] == ["3"] and bram["person"]["one_line"] == "Studies estuaries."
    assert second["version"] != first["version"]
    assert second["days"][0]["sessions"][2]["title"] == "Tidal Clocks, Revised"
    async with room.phone() as phone:                     # a session's status names the version to hold
        await phone.start()
        await phone.hear(1.0)
        await phone.wait("status", schedule=second["version"])
        await phone.stop()


@pytest.mark.room(people=PEOPLE, env=THE_DAY_BEFORE)
async def test_a_broken_schedule_file_never_holds_a_pushed_people_file(room: Room):
    """Thu Dec 3: while schedule.json was broken the whole programme read before stood, so a people file pushed in
    that time did not reach the phone's speaker pages. The schedule read before stands; the people are today's."""
    push_schedule(room)
    first = json.loads((await room.get("/schedule"))[2])
    people = Path(room.settings["FAMILIAR_PEOPLE"])
    (people.parent / "schedule.json").write_text('{"sessions": [')            # a push caught half-written, and left
    assert json.loads((await room.get("/schedule"))[2])["version"] == first["version"]
    pushed = [dict(p, one_line="Studies estuaries and salt marshes.") if p["slug"] == "bram-solheim" else p
              for p in PEOPLE]
    people.write_text(json.dumps({"people": pushed}))
    second = json.loads((await room.get("/schedule"))[2])
    bram = next(s for s in second["speakers"] if s["slug"] == "bram-solheim")
    assert bram["person"]["one_line"] == "Studies estuaries and salt marshes." and bram["sessions"] == ["3"]
    assert second["days"] == first["days"] and second["version"] != first["version"]
    push_schedule(room, [dict(s, title="Tidal Clocks, Revised") if s["id"] == 3 else s for s in SESSIONS])
    third = json.loads((await room.get("/schedule"))[2])                       # whole again: both as they are
    assert third["days"][0]["sessions"][2]["title"] == "Tidal Clocks, Revised"
    assert next(s for s in third["speakers"] if s["slug"] == "bram-solheim")["person"] == bram["person"]


@pytest.mark.room(people=PEOPLE, env={**THE_DAY_BEFORE, "FAMILIAR_PROGRAMME": "off", "FAMILIAR_SCHEDULE_PHONE": "off"},
                  replies={"who is the first speaker tomorrow": reply("answer", "I do not have the schedule.")})
async def test_switched_off_in_the_room_nothing_of_it_is_asked_or_served(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()
        await phone.say("who is the first speaker tomorrow?")
        await phone.hear(1.0)
        status = await phone.wait("status")
        await phone.stop()
    assert "[familiar: the programme]" not in room.model.said_to_it()
    assert "[familiar: the clock]" not in room.model.said_to_it()
    assert status["schedule"] is None and (await room.get("/schedule"))[0] == 404


@pytest.mark.room(people=PEOPLE, env={**THE_DAY_BEFORE, "FAMILIAR_SCHEDULE_GZIP": "on"})
async def test_the_schedule_is_gzipped_for_a_phone_that_asks(room: Room):
    """The conference's programme is 204 KB plain and 50 KB gzipped; the phone's URLSession asks for gzip."""
    push_schedule(room)
    async with aiohttp.ClientSession(auto_decompress=False) as http:
        async with http.get(room.url + "/schedule", headers={"Accept-Encoding": "identity"}) as r:
            plain, etag = await r.read(), r.headers["ETag"]
        async with http.get(room.url + "/schedule", headers={"Accept-Encoding": "gzip, deflate, br"}) as r:
            packed, headers = await r.read(), r.headers
        async with http.get(room.url + "/schedule", headers={"Accept-Encoding": "gzip", "If-None-Match": etag}) as r:
            unchanged = r.status
    assert headers["Content-Encoding"] == "gzip" and headers["Vary"] == "Accept-Encoding" and headers["ETag"] == etag
    assert gzip.decompress(packed) == plain and len(packed) < len(plain) and unchanged == 304
    assert json.loads(plain)["days"][0]["sessions"][2]["title"] == "Tidal Clocks"
    async with aiohttp.ClientSession() as http, http.get(room.url + "/schedule") as r:   # a client as the phone is
        assert (await r.json())["version"] == etag.strip('"')
