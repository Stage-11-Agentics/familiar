"""Wave 16, W16 Schedule: the conference's programme as one model (familiar/programme.py), the two texts every model
request carries, relative time resolved from the clock, the phone's JSON and the data checked against itself
(PROTOCOL.md, "The programme"). Every person and session here is invented."""
import asyncio
import datetime as dt
import gzip
import json
import os
import sys
import threading
import time
from collections.abc import Mapping

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, COMPOSE, DECIDE, Script

from familiar import canon as fcanon
from familiar import engines, myday, server
from familiar import listener as fl
from familiar import programme as fp
from hearth import canon as hcanon

PT = fp.ZONE


def at(day: int, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2031, 3, day, hour, minute, tzinfo=PT)


def row(id_, day, start, end, kind, title, stage="Stage 1", slugs=(), people=(), hosts=(), description=None,
        going=None):
    out = {"id": id_, "date": f"2031-03-{day:02d}", "start": start, "end": end, "kind": kind, "title": title,
           "stage": stage, "tags": [], "slugs": list(slugs), "people": list(people), "hosts": list(hosts),
           "url": None if id_ is None else f"https://tickets.example/schedule/{id_}"}
    if description is not None:
        out["description"] = description
    if going is not None:
        out["going"] = going
    return out


SCHEDULE = {"crawled": "2031-03-06 21:40 PST", "source": "https://tickets.example/schedule", "sessions": [
    row(1, 7, "14:00", "15:00", "checkin", "Check-in", "Main hall", description="At the door."),
    row(2, 7, "15:00", "15:45", "keynote", "Ines Okafor", "Main hall", slugs=["ines-okafor"],
        people=["Ines Okafor"], going=40),
    row(3, 7, "16:00", "16:30", "talk", "Tidal Clocks", slugs=["bram-solheim"], people=["Bram Solheim"],
        description="How estuaries keep time.\n\nWith   a demonstration."),
    row(4, 7, "16:00", "16:30", "talk", "Osric Adeyemi on Paper Batteries", "Stage 2", slugs=["osric-adeyemi"],
        people=["Adeyemi"], hosts=["Adeyemi"]),
    row(5, 7, "16:30", "17:00", "talk", "Marguerite Lindqvist: Lichen Maps", slugs=["marguerite-lindqvist"],
        people=["marguerite @lichens", "Otto Varga", "Pia Nowhere"], hosts=["marguerite @lichens, Otto Varga"]),
    row(None, 7, "16:30", "17:00", "tba", "To be announced", "Stage 2"),
    row(None, 7, "16:00", "17:00", "parallel", "Parallel sessions", "Stage 1, Stage 2"),
    row(6, 7, "18:00", "19:00", "meal", "Dinner", "Main hall"),
    row(7, 8, "09:30", "10:00", "checkin", "Check-in", "Main hall"),
    row(8, 8, "10:00", "10:30", "keynote", "Opening Session", "Main hall"),
    row(9, 8, "11:00", "11:30", "talk", "Ines Okafor", slugs=["ines-okafor"], people=["Ines Okafor"]),
    row(10, 8, "11:00", "11:30", "talk", "Salt Roads", "Stage 2", slugs=["bram-solheim"], people=["Bram Solheim"]),
]}
PEOPLE = {"people": [
    {"name": "Ines Okafor", "slug": "ines-okafor", "listed_as": "Founder of a tide lab", "one_line": "Tides.",
     "sounds_like": ["Eenes Okafor"],
     "site_profile": {"line": "Founder, Tide Lab", "url": "https://tickets.example/people/1"},
     "talks": [{"date": "2031-03-07", "start": "15:00", "time": "3:00–3:45 PM", "stage": "Main hall",
                "kind": "keynote", "title": "", "url": "https://tickets.example/schedule/2"},
               {"date": "2031-03-08", "start": "11:00", "time": "11:00–11:30 AM", "stage": "Stage 1",
                "kind": "talk", "title": "", "url": "https://tickets.example/schedule/9"}]},
    {"name": "Bram Solheim", "slug": "bram-solheim", "one_line": "Estuaries.",
     "talks": [{"date": "2031-03-07", "start": "16:00", "time": "4:00–4:30 PM", "stage": "Stage 1", "kind": "talk",
                "title": "Tidal Clocks", "url": "https://tickets.example/schedule/3"},
               {"date": "2031-03-08", "start": "11:00", "time": "11:00–11:30 AM", "stage": "Stage 2",
                "kind": "talk", "title": "Salt Roads", "url": "https://tickets.example/schedule/10"}]},
    {"name": "Osric Adeyemi", "slug": "osric-adeyemi", "one_line": "Batteries.",
     "talks": [{"date": "2031-03-07", "start": "16:00", "time": "4:00–4:30 PM", "stage": "Stage 2", "kind": "talk",
                "title": "Paper Batteries", "url": "https://tickets.example/schedule/4"}]},
    {"name": "Marguerite Lindqvist", "slug": "marguerite-lindqvist", "one_line": "Lichen.",
     "talks": [{"date": "2031-03-07", "start": "16:30", "time": "4:30–5:00 PM", "stage": "Stage 1", "kind": "talk",
                "title": "Lichen Maps", "url": "https://tickets.example/schedule/5"}]},
    {"name": "Otto Varga", "slug": "attendee-7", "kind": "attendee"},
]}


@pytest.fixture
def files(tmp_path, monkeypatch):
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.delenv("FAMILIAR_CLOCK", raising=False)
    monkeypatch.setenv("FAMILIAR_EVENT", "the Tide Conference")
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "on")
    monkeypatch.setenv("FAMILIAR_SCHEDULE_PHONE", "on")
    return tmp_path


def by_id(programme: fp.Programme, ident: str) -> fp.Session:
    return programme.by_id(ident)


# --- the model -----------------------------------------------------------------------------------------------------

def test_sessions_come_in_order_with_their_speakers_as_people(files):
    p = fp.current()
    assert p.origin == "schedule" and p.days == ["2031-03-07", "2031-03-08"]
    assert [s.id for s in p.items][:6] == ["1", "2", "3", "4", "5", "6"]
    assert [s.kind for s in p.sessions if not s.item] == ["parallel", "tba"]
    talk = by_id(p, "3")
    assert (talk.start, talk.end, talk.stage, talk.label, talk.topic) == ("16:00", "16:30", "Stage 1",
                                                                          "Bram Solheim", "Tidal Clocks")
    assert talk.description == "How estuaries keep time.\n\nWith a demonstration."
    assert talk.speakers == (fp.Speaker("Bram Solheim", "bram-solheim"),)
    # a surname alone is the slug's person; "Name on Title" and "Name: Title" give the topic
    assert by_id(p, "4").speakers == (fp.Speaker("Osric Adeyemi", "osric-adeyemi"),)
    assert by_id(p, "4").topic == "Paper Batteries" and by_id(p, "5").topic == "Lichen Maps"
    # a handle is dropped; a printed name with no slug is linked by its exact name, else left unlinked
    assert by_id(p, "5").speakers == (fp.Speaker("Marguerite Lindqvist", "marguerite-lindqvist"),
                                      fp.Speaker("Otto Varga", "attendee-7"), fp.Speaker("Pia Nowhere", None))
    assert by_id(p, "5").label == "Marguerite Lindqvist and Otto Varga and Pia Nowhere"
    assert by_id(p, "2").topic == "" and by_id(p, "8").speakers == () and by_id(p, "8").label == "Opening Session"
    who = p.who["ines-okafor"]
    assert who.sessions == ("2", "9") and who.line == "Founder, Tide Lab" and who.sounds_like == ("Eenes Okafor",)
    assert who.person["slug"] == "ines-okafor" and who.person["talks"][0]["starts_at"] == "2031-03-07T15:00:00-08:00"


def test_his_day_reads_the_same_programme(files):
    items = {i.id: i for i in myday.programme()}
    assert list(items) == [s.id for s in fp.current().items]
    assert items["5"].names == ("Marguerite Lindqvist", "Otto Varga", "Pia Nowhere")
    assert items["5"].slugs == ("marguerite-lindqvist", "attendee-7")


def test_without_a_schedule_file_it_is_the_people_files_talks(files):
    (files / "schedule.json").unlink()
    p = fp.current()
    assert p.origin == "people" and [s.id for s in p.items] == ["2", "3", "4", "5", "9", "10"]
    assert by_id(p, "3").title == "Tidal Clocks" and p.read == ""


def test_a_changed_file_is_read_again_with_no_restart(files):
    first = fp.current()
    assert fp.current() is first and fp.loaded_version() == first.version
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    second = fp.current()
    assert second.version != first.version and by_id(second, "3").title == "Tidal Clocks, Revised"
    assert fp.loaded_version() == second.version
    for bad in ("{ not json", "", '{"sessions": []}', '{"sessions": [7, {"id": 3, "date": 12}]}', "[]"):
        (files / "schedule.json").write_text(bad)          # a push caught half-written, emptied or the wrong shape
        assert fp.current() is second, bad                 # changes nothing: the programme read before stands
    (files / "people.json").write_text('{"people": [')     # the people file caught half-written, the same
    assert fp.current() is second and fp.loaded_version() == second.version
    (files / "people.json").write_text(json.dumps(PEOPLE))
    (files / "schedule.json").write_text(json.dumps(SCHEDULE))
    assert fp.current().version == first.version           # whole again: read again


def test_a_bad_file_from_the_start_is_a_problem_said_and_never_an_error(files):
    (files / "schedule.json").write_text("{ not json")
    broken = fp.current()                                  # nothing read before: the people file's talks
    assert broken.origin == "people" and broken.problems and "schedule not read" in broken.problems[0]
    for bad in ('{"sessions": [7, null, {"id": {"a": 1}, "date": 12, "start": [], "end": "25:99", "slugs": 5}]}',
                '{"sessions": {"a": 1}}', "null", "7"):
        (files / "schedule.json").write_text(bad)
        assert fp.read(files / "schedule.json", files / "people.json") is not None, bad
    (files / "people.json").write_text("[1, 2")
    assert not fp.read(files / "schedule.json", files / "people.json")


def test_a_schedule_file_gone_for_a_moment_changes_nothing(files):
    """A push that removes the file and writes it again (rm, mv, cp) is one programme's, never the people file's."""
    first = fp.current()
    (files / "schedule.json").unlink()
    assert fp.current() is first and fp.loaded_version() == first.version
    (files / "schedule.json").write_text(json.dumps(SCHEDULE))
    assert fp.current().version == first.version and fp.current().origin == "schedule"


def pushed_people(line: str, more: tuple[dict, ...] = ()) -> str:
    """The people file with Ines Okafor's line on the site changed, and `more` people at its end."""
    data = json.loads(json.dumps(PEOPLE))
    data["people"][0]["site_profile"]["line"] = line
    data["people"] += list(more)
    return json.dumps(data)


@pytest.mark.parametrize("bad", ["{ not json", "", '{"sessions": []}', "[]", None])
def test_a_broken_schedule_never_holds_a_people_push(files, bad):
    """Thu Dec 3: while schedule.json was broken or gone the programme read before stood whole, speakers and all, so
    a people file pushed in that time did not reach the phone's speaker pages. Each file stands on its own."""
    first = fp.current()
    if bad is None:
        (files / "schedule.json").unlink()
    else:
        (files / "schedule.json").write_text(bad)
    assert fp.current() is first                           # nothing pushed: the programme read before, as it is
    (files / "people.json").write_text(pushed_people("Founder, Tide Observatory",
                                                     ({"name": "Pia Nowhere", "slug": "pia-nowhere"},)))
    held = fp.current()
    assert held.origin == "schedule" and [s.id for s in held.sessions] == [s.id for s in first.sessions]
    assert held.read == first.read and held.source == first.source
    assert held.who["ines-okafor"].line == "Founder, Tide Observatory"      # the push reached her page
    assert by_id(held, "5").speakers[2] == fp.Speaker("Pia Nowhere", "pia-nowhere")   # and the row's own names
    assert held.who["pia-nowhere"].sessions == ("5",)
    assert held.version != first.version and fp.loaded_version() == held.version
    assert any("schedule" in p and "read before stands" in p for p in held.problems)
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    whole = fp.current()                                   # the schedule reads again: both files as they are
    assert by_id(whole, "3").title == "Tidal Clocks, Revised" and not whole.problems
    assert whole.who["ines-okafor"].line == "Founder, Tide Observatory"


def test_a_broken_people_file_never_holds_a_schedule_push(files):
    first = fp.current()
    (files / "people.json").write_text('{"people": [')     # caught half-written
    assert fp.current() is first
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    held = fp.current()
    assert by_id(held, "3").title == "Tidal Clocks, Revised"                # the schedule's push is read
    assert by_id(held, "3").speakers == (fp.Speaker("Bram Solheim", "bram-solheim"),)
    assert held.who["ines-okafor"].line == "Founder, Tide Lab"              # with the people read before
    assert any("people file not read" in p and "read before stands" in p for p in held.problems)
    (files / "people.json").write_text(pushed_people("Founder, Tide Observatory"))
    whole = fp.current()
    assert whole.who["ines-okafor"].line == "Founder, Tide Observatory" and not whole.problems
    assert by_id(whole, "3").title == "Tidal Clocks, Revised"


def test_both_files_broken_the_programme_read_before_stands(files):
    first = fp.current()
    (files / "schedule.json").write_text("{ not json")
    (files / "people.json").write_text("[1, 2")
    assert fp.current() is first and fp.loaded_version() == first.version
    assert not fp.read(files / "schedule.json", files / "people.json")     # with no memory there is none


def test_half_an_emoji_in_a_file_costs_one_character_never_the_programme(files):
    text = json.dumps(SCHEDULE).replace("Tidal Clocks", "Tidal \\ud83d Clocks")     # JSON's lone surrogate
    (files / "schedule.json").write_text(text)
    people = json.dumps(PEOPLE).replace("Tides.", "Tides \\udc00.")
    (files / "people.json").write_text(people)
    p = fp.current()
    assert p.origin == "schedule" and not p.problems and by_id(p, "3").title == "Tidal ? Clocks"
    p.text().encode("utf-8")
    json.dumps(p.as_json(), ensure_ascii=False).encode("utf-8")


def test_a_photo_that_arrives_reaches_the_phones_copy(files):
    data = json.loads(json.dumps(PEOPLE))
    data["people"][0]["photos"] = [{"src": "photos/ines-okafor.jpg"}]
    (files / "people.json").write_text(json.dumps(data))
    first = fp.current()
    assert first.who["ines-okafor"].photo is False
    (files / "photos").mkdir()
    (files / "photos" / "ines-okafor.jpg").write_bytes(b"\xff\xd8\xff\xe0 a photo")   # neither file changed
    second = fp.current()
    assert second.who["ines-okafor"].photo_url == "/people/ines-okafor/photo" and second.version != first.version
    assert second.text() == first.text()                                # no model's text changes for a photo


def test_the_text_is_bounded_whatever_the_site_lists(files):
    long = " ".join(f"word{k}" for k in range(400))
    rows = [row(k, 7 + k % 2, f"{9 + k % 9:02d}:00", f"{9 + k % 9:02d}:30", "talk", f"Talk {k} " + long[:80],
                f"Stage {k % 5}", description=long) for k in range(1, 501)]
    rows.append(row(900, 7, "08:00", "08:30", "talk", "x" * 5000, description="y" * 9000))
    (files / "schedule.json").write_text(json.dumps({"sessions": rows}))
    text = fp.current().text()
    assert len(text.split()) <= fp.BLOCK_WORDS + 200 and len(text) < 90_000
    assert "Talk 2 " in text and "x" * 700 not in text and "y" * 3000 not in text
    (files / "schedule.json").write_text(json.dumps({"sessions": rows * 4}))        # 2,000 lines: cut, and said
    text = fp.current().text()
    assert len(text.split()) <= fp.BLOCK_WORDS + 200 and "more sessions are not listed" in text


@pytest.mark.parametrize("people, hosts", [(["Ada Field"], ["Ada @field"]), (["Ada @field"], ["Ada Field"]),
                                           (["Ada"], ["Ada Field, Ada @field"]), ([], ["Ada @field", "Ada Field"])])
def test_one_person_under_two_printed_names_is_one_speaker(files, people, hosts):
    roster = {"people": [{"name": "Ada Field", "slug": "ada-field", "one_line": "Fields.",
                          "talks": [{"date": "2031-03-07", "start": "10:00", "time": "10:00–10:30 AM",
                                     "stage": "Stage 1", "kind": "talk", "title": "",
                                     "url": "https://tickets.example/schedule/30"}]}]}
    one = row(30, 7, "10:00", "10:30", "talk", "Ada Field", slugs=["ada-field"], people=people, hosts=hosts)
    (files / "people.json").write_text(json.dumps(roster))
    (files / "schedule.json").write_text(json.dumps({"sessions": [one]}))
    p = fp.current()
    session = by_id(p, "30")
    assert [(s.name, s.slug) for s in session.speakers] == [("Ada Field", "ada-field")] and session.label == "Ada Field"
    assert p.who["ada-field"].sessions == ("30",) and myday.programme()[0].label == "Ada Field"
    assert not [f for f in fp.audit() if "with no slug" in f.text]
    by_name = dict(one, slugs=[], people=["Ada Field"], hosts=["Ada Field", "ada field"])   # no slug: its one entry
    (files / "schedule.json").write_text(json.dumps({"sessions": [by_name]}))
    assert [(s.name, s.slug) for s in by_id(fp.current(), "30").speakers] == [("Ada Field", "ada-field")]
    assert fp.current().who["ada-field"].sessions == ("30",)


def test_the_check_reads_a_talks_end_from_its_printed_span(files):
    data = json.loads(json.dumps(PEOPLE))
    talk = data["people"][1]["talks"][0]                     # Bram's 4:00 to 4:30 PM talk, session 3
    talk["time"] = "4:00–5:00 PM"
    (files / "people.json").write_text(json.dumps(data))
    found = [f for f in fp.audit() if f.level == "contradiction"]
    assert len(found) == 1 and "it ends at 17:00" in found[0].text and "session 3 has '16:30'" in found[0].text


def test_nothing_set_is_an_empty_programme(monkeypatch, tmp_path):
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "on")
    assert not fp.current() and fp.block() == "" and fp.now_note(at(7, 12)) == ""


# --- relative time ---------------------------------------------------------------------------------------------------

def test_on_now_and_next_follow_the_clock(files):
    p = fp.current()
    assert [s.id for s in p.on(at(7, 16, 10))] == ["3", "4"]
    assert [s.id for s in p.next(at(7, 16, 10))] == ["5"]
    assert [s.id for s in p.next(at(7, 15, 50))] == ["3", "4"]         # every session of the next round
    assert p.on(at(7, 17, 30)) == [] and [s.id for s in p.next(at(7, 17, 30))] == ["6"]
    assert p.next(at(7, 20)) == []
    assert [s.id for s in p.first_speakers("2031-03-07")] == ["2"]
    assert [s.id for s in p.first_speakers("2031-03-08")] == ["9", "10"]   # the opening session names nobody
    assert [[s.id for s in r] for r in p.rounds("2031-03-07")] == [["3", "4"], ["5"]]


def test_the_day_before_the_note_says_how_tomorrow_opens(files):
    note = fp.now_note(at(6, 10, 15), picks=False)
    assert note.startswith("[familiar: the clock] It is Thursday March 6, 10:15 AM Pacific.")
    assert "The conference has not started." in note
    assert "Tomorrow, Friday March 7, opens with Check-in at Fri Mar 7, 2:00 PM." in note
    assert "Its first speaker, at Fri Mar 7, 3:00 PM: Ines Okafor (keynote, Main hall)." in note
    assert ('Its first round of talks, at Fri Mar 7, 4:00 PM: Bram Solheim, "Tidal Clocks" (Stage 1); Osric Adeyemi, '
            '"Paper Batteries" (Stage 2).') in note


def test_during_a_day_the_note_says_what_is_on_and_next(files):
    note = fp.now_note(at(7, 16, 10), picks=False)
    assert "It is Friday March 7, 4:10 PM Pacific. It is day 1 of 2 of the conference." in note
    assert ('On now: Bram Solheim, "Tidal Clocks" (Stage 1, until Fri Mar 7, 4:30 PM); Osric Adeyemi, '
            '"Paper Batteries" (Stage 2, until Fri Mar 7, 4:30 PM).') in note
    assert ("Next, at Fri Mar 7, 4:30 PM: Marguerite Lindqvist and Otto Varga and Pia Nowhere, \"Lichen Maps\" "
            "(Stage 1).") in note
    assert "Tomorrow, Saturday March 8, opens with Check-in at Sat Mar 8, 9:30 AM." in note
    assert ("Its first speakers, at Sat Mar 8, 11:00 AM: Ines Okafor (Stage 1); Bram Solheim, \"Salt Roads\" "
            "(Stage 2).") in note
    morning = fp.now_note(at(7, 9), picks=False)
    assert "Nothing is on right now. Next, at Fri Mar 7, 2:00 PM: Check-in." in morning
    assert "Today's first speaker, at Fri Mar 7, 3:00 PM: Ines Okafor (keynote, Main hall)." in morning
    late = fp.now_note(at(7, 21), picks=False)
    assert "Nothing is on right now. Nothing more is on the programme today." in late
    last = fp.now_note(at(8, 11, 10), picks=False)
    assert "day 2 of 2" in last and "Tomorrow" not in last
    assert "The conference ended on Saturday March 8." in fp.now_note(at(9, 9), picks=False)


def test_a_pick_moved_or_dropped_by_the_site_is_said_as_the_programme_has_it_now(files):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["3"], items["5"]], via="cli")
    assert "Bram Solheim (Fri Mar 7, 4:00 PM, Stage 1)" in fp.now_note(at(7, 15, 10))
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2].update(start="17:30", end="18:00", stage="Stage 2")          # session 3 moves
    data["sessions"] = [s for s in data["sessions"] if s["id"] != 5]                  # session 5 is gone
    (files / "schedule.json").write_text(json.dumps(data))
    note = fp.now_note(at(7, 15, 10))
    picks = note.split("His picks still to come: ")[1]
    assert "Bram Solheim (Fri Mar 7, 5:30 PM, Stage 2)" in picks and "4:00 PM, Stage 1" not in picks
    assert "(Fri Mar 7, 4:30 PM, Stage 1, not on the programme now)" in picks   # as his day saved it, and said so
    late = fp.now_note(at(7, 17))                                      # its saved time passed: among today's, said so
    assert "His picks still to come: Bram Solheim (Fri Mar 7, 5:30 PM, Stage 2)." in late
    assert "(Fri Mar 7, 4:30 PM, Stage 1, not on the programme now)" in late.split("His picks earlier today: ")[1]


def test_a_pick_reads_as_the_programme_has_it_now_and_his_own_item_is_on_now(files):
    """The review's blocking test (familiar-merge, Thu Dec 3, 11:03 AM), as written."""
    pick = myday._item(fp.current().by_id("10"))            # picked while it stood at 11:00
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][-1].update(start="14:00", end="14:30")  # the site moves it
    (files / "schedule.json").write_text(json.dumps(data))
    note = fp.current().note(at(7, 20), [pick])
    assert "His picks still to come: Bram Solheim (Sat Mar 8, 2:00 PM, Stage 2)." in note
    assert "11:00 AM, Stage 2" not in note
    own = myday.Item(id="own-1", starts_at=at(7, 16), ends_at=at(7, 17), title="Coffee with Bram", kind=myday.OWN)
    assert "Coffee with Bram" in fp.current().note(at(7, 16, 10), [own])


def test_his_own_item_that_is_running_is_in_a_direct_question_and_never_a_company_one(files):
    from familiar import wake
    own = myday.own_item("Coffee with Ada", at(7, 16), at(7, 16, 30), stage="Lobby")
    myday.change([own], via="typed", keep_overlaps=True)
    stable, now = wake.programme_text(at(7, 16, 10), personal=True)
    assert "Coffee with Ada (his own, Lobby, until Fri Mar 7, 4:30 PM)" in now and "Nothing is on right now" not in now
    assert now.index("On now:") < now.index("Coffee with Ada") < now.index("Next, at")
    assert "Coffee with Ada" not in "".join(wake.programme_text(at(7, 16, 10), personal=False))
    assert "earlier today" not in now                                                 # running: said once
    over = wake.programme_text(at(7, 16, 40))[1]                                      # over: among today's picks
    assert "His picks earlier today: Coffee with Ada (Fri Mar 7, 4:00 PM, Lobby)." in over and "his own" not in over
    assert "Coffee with Ada" not in wake.programme_text(at(8, 9))[1]                  # the next day: said no more
    early = wake.programme_text(at(6, 9), personal=True)[1]                           # the day before: still to come
    assert "The conference has not started." in early and "On now" not in early
    assert "His picks still to come: Coffee with Ada (Fri Mar 7, 4:00 PM, Lobby)." in early
    before = myday.own_item("Call home", at(6, 9), at(6, 10))
    myday.change([before], via="typed", keep_overlaps=True)
    assert "On now: Call home (his own, until Thu Mar 6, 10:00 AM)." in wake.programme_text(at(6, 9, 30))[1]


def test_his_picks_are_marked_and_listed(files):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["4"], items["5"], items["10"]], via="cli")
    note = fp.now_note(at(7, 16, 10))
    assert '"Paper Batteries" (Stage 2, until Fri Mar 7, 4:30 PM, his pick)' in note
    assert "(Stage 1, his pick)" in note
    assert ("His picks still to come: Marguerite Lindqvist and Otto Varga and Pia Nowhere (Fri Mar 7, 4:30 PM, "
            "Stage 1); Bram Solheim (Sat Mar 8, 11:00 AM, Stage 2).") in note
    assert "his pick" not in fp.now_note(at(7, 16, 10), picks=False) and "earlier today" not in note
    later = fp.now_note(at(7, 16, 40))                    # one over, one running (under On now), one tomorrow
    assert "(Fri Mar 7, 4:00 PM, Stage 2)." in later.split("His picks earlier today: ")[1]
    assert "(Stage 1, until Fri Mar 7, 5:00 PM, his pick)" in later
    assert "4:30 PM, Stage 1" not in later.split("His picks")[1]


def test_a_sunday_item_says_sunday_wherever_a_model_reads_it():
    """Dec 4: Sunday talks were carded on Saturday, the model guessing the weekday from a bare time."""
    sat = fp.Session(id="a", starts_at=dt.datetime(2026, 12, 5, 15, 0, tzinfo=fp.ZONE),
                     ends_at=dt.datetime(2026, 12, 5, 15, 30, tzinfo=fp.ZONE), title="Dune Studies", stage="Stage 1")
    sun = fp.Session(id="b", starts_at=dt.datetime(2026, 12, 6, 15, 0, tzinfo=fp.ZONE),
                     ends_at=dt.datetime(2026, 12, 6, 15, 30, tzinfo=fp.ZONE), title="Reef Songs", stage="Stage 1")
    assert fp.when_words(sun.starts_at) == "Sun Dec 6, 3:00 PM"
    programme = fp.Programme(sessions=(sat, sun))
    assert "Sat Dec 5, 3:00–3:30 PM · Stage 1 · talk · Dune Studies" in programme.text()
    assert "Sun Dec 6, 3:00–3:30 PM · Stage 1 · talk · Reef Songs" in programme.text()
    note = programme.note(dt.datetime(2026, 12, 5, 15, 10, tzinfo=fp.ZONE))
    assert "until Sat Dec 5, 3:30 PM" in note and "opens with Reef Songs at Sun Dec 6, 3:00 PM" in note


# --- the text a request carries -------------------------------------------------------------------------------------

def test_the_block_reads_the_same_at_any_hour_and_names_every_session(files):
    block = fp.block()
    assert block.startswith("[familiar: the programme]\nThe programme of the Tide Conference. All times are Pacific.")
    assert "listed it" not in block                       # when the site was read is the clock's to say
    lines = block.splitlines()
    assert "Friday March 7" in lines and "Saturday March 8" in lines
    assert "Fri Mar 7, 2:00–3:00 PM · Main hall · Check-in" in lines
    assert "Fri Mar 7, 3:00–3:45 PM · Main hall · keynote · Ines Okafor" in lines
    assert "Fri Mar 7, 4:00–4:30 PM · Stage 1 · talk · Bram Solheim: Tidal Clocks" in lines
    assert "    About: How estuaries keep time. With a demonstration." in lines
    assert "Fri Mar 7, 4:30–5:00 PM · Stage 2 · to be announced" in lines
    assert "Fri Mar 7, 6:00–7:00 PM · Main hall · meal · Dinner" in lines
    # every line names its weekday and date with the time (a Sunday talk was carded on Saturday, Dec 4)
    items = [x for x in lines[lines.index("Friday March 7"):] if " · " in x and not x.startswith(" ")]
    assert items and all(x.split(",")[0] in ("Fri Mar 7", "Sat Mar 8") for x in items)
    assert not any("Parallel sessions" in line for line in lines)
    for word in ("today", "tomorrow", "right now"):       # nothing that changes with the clock: the cache keeps it
        assert word not in block.lower()
    near = fp.block("near", at(8, 9))
    assert "Saturday March 8" in near and "Friday March 7\n" not in near and "it runs Friday March 7 to" in near


def test_a_conference_sized_programme_stays_small(tmp_path):
    """Three days, 57 rows, 25 descriptions of 100 words: the size of the real one. The block is what every
    conversation carries once (cached after), so its size is watched here."""
    words = " ".join(["estuary"] * 100)
    sessions = [row(n, 7 + n % 3, f"{9 + n % 9:02d}:{'30' if n % 2 else '00'}", f"{10 + n % 9:02d}:00", "talk",
                    f"Speaker {n}: A Title Of About Seven Words Here", f"Stage {1 + n % 2}",
                    people=[f"Speaker {n}"], description=words if n < 25 else None) for n in range(57)]
    (tmp_path / "schedule.json").write_text(json.dumps({"sessions": sessions}))
    p = fp.read(tmp_path / "schedule.json", None)
    block = p.text(event="the Tide Conference")
    assert len(p.items) == 57
    assert len(block.split()) < 4200 and len(block) < 26000          # about 6,000 tokens at most
    note = p.note(at(7, 10, 10))
    assert 0 < len(note.split()) < 220


def test_more_about_a_card_carries_the_programme_as_a_cached_block(files):
    turn = fcanon.more_turn({"kind": "fact", "text": "x"}, [(1.0, "a line")], fp.block(), fp.now_note(at(7, 16, 10)))
    assert turn[0]["text"].startswith(fp.HEAD) and turn[0]["cache_control"] == {"type": "ephemeral"}
    assert "[familiar: the clock] It is Friday March 7, 4:10 PM Pacific." in turn[1]["text"]
    assert turn[1]["text"].endswith(fcanon.MORE_NOTE)
    assert isinstance(fcanon.more_turn({"kind": "fact", "text": "x"}, [(1.0, "a line")]), str)   # as before


def test_a_request_of_one_turn_reads_both_texts_at_once(files, monkeypatch):
    """`for_turn`: what a direct question (W16 Wake) and `more` read."""
    myday.change([{i.id: i for i in myday.programme()}["3"]], via="cli")
    block, note = fp.for_turn(at(7, 15, 50))
    assert block == fp.block() and note == fp.now_note(at(7, 15, 50)) and "his pick" in note
    assert "his pick" not in fp.for_turn(at(7, 15, 50), personal=False)[1]      # a company session: no picks
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "off")
    assert fp.for_turn(at(7, 15, 50)) == ("", "")


# --- the listener's conversation --------------------------------------------------------------------------------------

def engine(decide, compose=None, **kw) -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                     compose_for="proposals", room_text="You are at the Tide Conference.", **kw)


def text_of(message: dict) -> str:
    c = message["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c)


def ask(e: fl.Engine, now: float, text: str | None = None):
    async def go():
        if text is not None:
            e.say(text)
        else:
            e.heard(now, now + 50.0, "a line in the room", now)
        await e.poll(now)
        await e.drain()
    asyncio.run(go())


def test_the_first_turn_carries_the_programme_and_every_turn_the_clock(files):
    decide = Script("claude-haiku-5-5", ['{"kind": "answer", "text": "Ines Okafor, the keynote at 3 PM."}'])
    e = engine(decide)
    e.wall = lambda: at(6, 10, 15)
    ask(e, 0.0, "who is the first speaker tomorrow?")
    first = text_of(decide.requests[0]["messages"][0])
    assert fp.block() in first and first.index("[familiar: the listening frame]") < first.index(fp.HEAD)
    assert first.index(fp.HEAD) < first.index("<atin_types>who is the first speaker tomorrow?</atin_types>")
    assert "It is Thursday March 6, 10:15 AM Pacific." in first
    assert "Its first speaker, at Fri Mar 7, 3:00 PM: Ines Okafor (keynote, Main hall)." in first
    assert first.index("<transcript>") < first.index(fp.CLOCK_HEAD) < first.index(fcanon.TYPED_NOTE)
    assert "programme" not in json.dumps(decide.requests[0]["system"])       # never the canon's system prompt
    # the next turn says the time, and nothing else of the clock: nothing started or ended
    e.wall = lambda: at(6, 10, 40)
    ask(e, 100.0)
    second = text_of(decide.requests[1]["messages"][-1])
    assert second.endswith("[familiar: the clock] It is Thursday March 6, 10:40 AM Pacific.")
    assert fp.HEAD not in second
    assert text_of(decide.requests[1]["messages"][0]) == first                # the cached prefix never changes
    # across a start, what follows from the time is said again
    e.wall = lambda: at(7, 16, 10)
    ask(e, 200.0)
    third = text_of(decide.requests[2]["messages"][-1])
    assert "It is Friday March 7, 4:10 PM Pacific. It is day 1 of 2 of the conference. On now: Bram Solheim" in third


def test_the_composer_reads_the_same_programme(files):
    decide = Script("claude-haiku-5-5", ['{"kind": "say", "text": "x"}'])
    compose = Script("claude-opus-5-5", ['{"kind": "say", "text": "Remember: estuaries keep time."}'])
    e = engine(decide, compose, answer_by="compose")
    e.wall = lambda: at(6, 10, 15)
    ask(e, 0.0, "Say out loud: one thing to remember tomorrow from the first round of talks")
    asked = text_of(compose.requests[0]["messages"][0])
    assert fp.block() in asked and "Its first round of talks, at Fri Mar 7, 4:00 PM: Bram Solheim" in asked
    assert "How estuaries keep time." in asked


def test_a_file_changed_mid_conversation_reaches_the_next_turn_once(files):
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    e.wall = lambda: at(7, 16, 10)
    ask(e, 0.0)
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][4]["title"] = "Marguerite Lindqvist: Moss Maps"
    (files / "schedule.json").write_text(json.dumps(data))
    ask(e, 100.0)
    second = text_of(decide.requests[1]["messages"][-1])
    assert second.startswith(fcanon.PROGRAMME_AGAIN + "\n" + fp.HEAD) and "Moss Maps" in second
    assert '"Moss Maps" (Stage 1)' in second.split(fp.CLOCK_HEAD)[1]         # the clock's part, said again too
    ask(e, 200.0)
    assert fp.HEAD not in text_of(decide.requests[2]["messages"][-1])
    e.reset("size")                                                           # a fresh conversation: in the frame
    ask(e, 300.0)
    assert "Moss Maps" in text_of(decide.requests[3]["messages"][0])


def test_a_changed_page_of_a_speaker_sends_no_programme_again(files):
    """Only the text a conversation carries counts: a speaker's page changing (the phone's copy does) re-sends
    nothing."""
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    e.wall = lambda: at(7, 16, 10)
    ask(e, 0.0)
    before = fp.current().version
    data = json.loads(json.dumps(PEOPLE))
    data["people"][1]["one_line"] = "Estuaries, and now salt marshes."
    (files / "people.json").write_text(json.dumps(data))
    ask(e, 100.0)
    assert fp.current().version != before                                # the phone fetches its copy again
    later = text_of(decide.requests[1]["messages"][-1])
    assert fcanon.PROGRAMME_AGAIN not in later and fp.HEAD not in later


def test_a_new_crawl_that_changes_no_session_sends_no_programme_again(files):
    """When the site was read is the clock's to say: a crawl that finds nothing changed re-sends no block."""
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    e.wall = lambda: at(7, 16, 10)
    ask(e, 0.0)
    block = fp.block()
    assert "The programme is as its site listed it on Thursday March 6, 9:40 PM." in text_of(
        decide.requests[0]["messages"][0])
    (files / "schedule.json").write_text(json.dumps({**SCHEDULE, "crawled": "2031-03-07 07:05 PST"}))
    ask(e, 100.0)
    later = text_of(decide.requests[1]["messages"][-1])
    assert fp.block() == block and fcanon.PROGRAMME_AGAIN not in later and fp.HEAD not in later
    assert "as its site listed it on Friday March 7, 7:05 AM." in later.split(fp.CLOCK_HEAD)[1]
    ask(e, 200.0)                                         # said once: the time alone after that
    assert "listed it" not in text_of(decide.requests[2]["messages"][-1])


def with_parallel(files, where: str) -> None:
    data = json.loads(json.dumps(SCHEDULE))
    row_ = next(s for s in data["sessions"] if s["kind"] == "parallel")
    row_["description"] = f"Meet {where} first."
    (files / "schedule.json").write_text(json.dumps(data))


def test_a_corrected_parallel_round_reaches_a_live_conversation_once(files):
    """A described `parallel` row is in the text and not in the phone's copy: the text's own hash sees it change."""
    with_parallel(files, "upstairs")
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    ask(e, 0.0)
    assert "Meet upstairs first." in text_of(decide.requests[0]["messages"][0])
    before = fp.current().version
    with_parallel(files, "downstairs")
    assert fp.current().version == before                                # the phone's copy holds no such row
    ask(e, 100.0)
    second = text_of(decide.requests[1]["messages"][-1])
    assert second.startswith(fcanon.PROGRAMME_AGAIN) and second.count("Meet downstairs first.") == 1
    ask(e, 200.0)
    assert fp.HEAD not in text_of(decide.requests[2]["messages"][-1])


def test_the_gate_carries_the_programme_and_a_correction_once(files, tmp_path):
    """The gated listener (Jev opens, the deciding model and the writer read one turn): the same, on its path."""
    from test_w13_gate import FACT, KEEP, Rig, last_user, user_turns
    with_parallel(files, "upstairs")
    rig = Rig("jev", haiku={"can't remember": FACT, "You should talk to": KEEP},
              opus={"can't remember": FACT, "You should talk to": KEEP})
    asked_ = rig.opus.call

    def then_corrected(request):
        if not rig.opus.requests:                                        # while the first open is being answered
            with_parallel(files, "downstairs")
        return asked_(request)
    rig.opus.call = then_corrected
    rig.play(tmp_path / "gate", mode="casual")
    for model in (rig.haiku, rig.opus):
        first, second = model.requests[:2]                               # the two opens it was asked at
        assert fp.HEAD in user_turns(first)[0] and "Meet upstairs first." in user_turns(first)[0]
        assert last_user(second).startswith(fcanon.PROGRAMME_AGAIN) and fp.CLOCK_HEAD in last_user(second)
        assert "\n".join(user_turns(second)).count("Meet downstairs first.") == 1
        assert "the programme" not in json.dumps(first.get("system"))


def test_a_reset_while_the_programme_is_read_makes_the_turn_a_first_turn(files):
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    ask(e, 0.0)
    read = e._programme

    def racing():
        e.reset("unnamed")                                               # as `unname` does, while the files are read
        return read()
    e._programme = racing
    ask(e, 100.0)
    turn = text_of(decide.requests[1]["messages"][0])
    assert len(decide.requests[1]["messages"]) == 1 and "You are at the Tide Conference." in turn
    assert fp.HEAD in turn and fcanon.PROGRAMME_AGAIN not in turn


def test_with_no_programme_a_turn_is_as_it_was(monkeypatch):
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "on")
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    ask(e, 0.0)
    turn = text_of(decide.requests[0]["messages"][0])
    assert fp.HEAD not in turn and fp.CLOCK_HEAD not in turn
    assert turn.endswith("[now 00:00; your last card: none yet]")


# --- the phone's copy ----------------------------------------------------------------------------------------------

async def client() -> TestClient:
    c = TestClient(TestServer(server.build_app(server.Hub(None, engines.listener_factory("fake")))))
    await c.start_server()
    return c


def test_get_schedule_serves_the_programme_with_its_version(files):
    async def go():
        c = await client()
        try:
            r = await c.get("/schedule")
            body = await r.json()
            again = await c.get("/schedule", headers={"If-None-Match": r.headers["ETag"]})
            return r.status, r.headers["ETag"], body, again.status, await again.read()
        finally:
            await c.close()
    status, etag, body, again, nothing = asyncio.run(go())
    assert status == 200 and etag == f'"{body["version"]}"' and len(body["version"]) == 16
    assert (again, nothing) == (304, b"")
    assert body["event"] == "the Tide Conference" and body["zone"] == "America/Los_Angeles"
    assert body["read"] == "2031-03-06 21:40 PST"
    assert [d["date"] for d in body["days"]] == ["2031-03-07", "2031-03-08"]
    assert body["days"][0]["name"] == "Friday March 7"
    first = body["days"][0]["sessions"]
    assert [s["id"] for s in first] == ["1", "2", "3", "4", "5", "2031-03-07T16:30/Stage 2", "6"]   # no umbrella row
    talk = first[2]
    assert set(talk) == {"id", "date", "start", "end", "starts_at", "ends_at", "stage", "kind", "title", "label",
                         "topic", "speakers", "description", "url", "tags", "going"}
    assert talk["starts_at"] == "2031-03-07T16:00:00-08:00" and talk["speakers"] == [
        {"name": "Bram Solheim", "slug": "bram-solheim"}]
    assert first[1]["going"] == 40 and first[5]["kind"] == "tba" and first[4]["speakers"][2]["slug"] is None
    names = [s["name"] for s in body["speakers"]]
    assert names == sorted(names, key=str.casefold) and "Otto Varga" in names
    ines = next(s for s in body["speakers"] if s["slug"] == "ines-okafor")
    assert ines["sessions"] == ["2", "9"] and ines["person"]["name"] == "Ines Okafor" and ines["photo"] is False
    assert fp.current().version == body["version"]


def test_get_schedule_is_404_with_no_programme_or_switched_off(files, monkeypatch):
    async def go():
        c = await client()
        try:
            return (await c.get("/schedule")).status
        finally:
            await c.close()
    assert asyncio.run(go()) == 200 and fp.status_version() == fp.current().version
    monkeypatch.setenv("FAMILIAR_SCHEDULE_PHONE", "off")          # the room's switch: the phone keeps its copy
    assert asyncio.run(go()) == 404 and fp.status_version() is None
    monkeypatch.setenv("FAMILIAR_SCHEDULE_PHONE", "on")
    monkeypatch.delenv("FAMILIAR_PEOPLE")
    assert asyncio.run(go()) == 404


def fetch(accept: str | None, **more: str) -> tuple[int, Mapping[str, str], bytes]:
    """One `GET /schedule` with this `Accept-Encoding` (None: the header not sent), the body as it was on the wire."""
    async def go():
        c = TestClient(TestServer(server.build_app(server.Hub(None, engines.listener_factory("fake")))),
                       auto_decompress=False)
        await c.start_server()
        try:
            headers = {**more, **({"Accept-Encoding": accept} if accept is not None else {})}
            r = await c.get("/schedule", headers=headers,
                            skip_auto_headers=() if accept is not None else ("Accept-Encoding",))
            return r.status, r.headers, await r.read()
        finally:
            await c.close()
    return asyncio.run(go())


def test_get_schedule_is_gzipped_for_a_client_that_takes_it(files, monkeypatch):
    """The conference's programme is 204 KB as JSON and 50 KB gzipped: on cellular that is the wait."""
    monkeypatch.setenv("FAMILIAR_SCHEDULE_GZIP", "on")
    status, plain_headers, plain = fetch("identity")
    assert status == 200 and "Content-Encoding" not in plain_headers
    status, headers, packed = fetch("gzip, deflate, br")              # what URLSession sends
    assert status == 200 and headers["Content-Encoding"] == "gzip" and headers["Vary"] == "Accept-Encoding"
    assert headers["Content-Type"] == plain_headers["Content-Type"] == "application/json; charset=utf-8"
    assert gzip.decompress(packed) == plain and len(packed) < len(plain) / 2
    assert int(headers["Content-Length"]) == len(packed)
    body = json.loads(plain)
    assert headers["ETag"] == plain_headers["ETag"] == f'"{body["version"]}"'   # one name for the content
    assert plain_headers["Vary"] == "Accept-Encoding"
    assert fetch("gzip", **{"If-None-Match": headers["ETag"]})[::2] == (304, b"")
    for accept in (None, "", "deflate, br", "gzip;q=0", "gzip; q=0.0, deflate", "identity, gzip;q=0"):
        status, headers, raw = fetch(accept)
        assert (status, raw) == (200, plain) and "Content-Encoding" not in headers, accept
    for accept in ("GZIP", "deflate, gzip;q=0.5", "x-gzip", "br;q=1.0, gzip;q=0.8, *;q=0.1"):
        status, headers, raw = fetch(accept)
        assert headers.get("Content-Encoding") == "gzip" and gzip.decompress(raw) == plain, accept
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    status, headers, raw = fetch("gzip")                              # a changed file: its own bytes, never the kept
    assert json.loads(gzip.decompress(raw))["days"][0]["sessions"][2]["title"] == "Tidal Clocks, Revised"
    assert headers["ETag"] != plain_headers["ETag"]


def test_the_kept_body_holds_when_two_versions_are_asked_for_at_once(files):
    """The Merge Captain's verifier (Dec 3, 2:49 PM): a file changes while fetches are out, and eight threads ask for
    two versions; the kept bodies were cleared by one thread while another added one, which raised (a 500)."""
    a = fp.current()
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    b = fp.current()
    assert a.version != b.version
    want = {(p.version, packed): fp.wire(p, "x", packed) for p in (a, b) for packed in (False, True)}
    errors: list[BaseException] = []
    wrong: list[tuple[str, bool]] = []

    def ask(n: int) -> None:
        for i in range(400):
            p, packed = (a, b)[(i + n) % 2], bool((i // 2 + n) % 2)
            try:
                if fp.wire(p, "x", packed) != want[(p.version, packed)]:
                    wrong.append((p.version, packed))
            except BaseException as e:  # noqa: BLE001 - whatever a thread met
                errors.append(e)

    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        sys.setswitchinterval(old)
    assert not errors and not wrong, {f"{type(e).__name__}: {e}" for e in errors}
    assert len({k[:2] for k in fp._WIRE}) == 1                         # one version's bodies kept, never both


def test_a_changed_file_is_read_once_however_many_ask_at_once(files, monkeypatch):
    """The same verdict's smaller note: several threads read a changed file at once (the route, the watch, a turn,
    his day), each writing what the files last gave whole. One reads; the rest take what it read."""
    first = fp.current()
    reads: list[int] = []
    real = fp.read

    def slow(*args, **kw):
        reads.append(1)
        time.sleep(0.05)
        return real(*args, **kw)

    monkeypatch.setattr(fp, "read", slow)
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2]["title"] = "Tidal Clocks, Revised"
    (files / "schedule.json").write_text(json.dumps(data))
    got: list[fp.Programme] = []
    threads = [threading.Thread(target=lambda: got.append(fp.current())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(reads) == 1 and len(got) == 8 and all(p is got[0] for p in got)
    assert got[0].version != first.version and by_id(got[0], "3").title == "Tidal Clocks, Revised"


def test_switched_off_get_schedule_is_as_it_was(files, monkeypatch):
    for value in (None, "off"):
        if value is None:
            monkeypatch.delenv("FAMILIAR_SCHEDULE_GZIP", raising=False)
        else:
            monkeypatch.setenv("FAMILIAR_SCHEDULE_GZIP", value)
        status, headers, raw = fetch("gzip, deflate, br")
        assert status == 200 and "Content-Encoding" not in headers and "Vary" not in headers
        assert json.loads(raw)["version"] == fp.current().version
        assert headers["Content-Type"] == "application/json; charset=utf-8"
    monkeypatch.setenv("FAMILIAR_SCHEDULE_GZIP", "maybe")
    with pytest.raises(ValueError, match="FAMILIAR_SCHEDULE_GZIP must be on or off"):
        fp.check()
    assert "Content-Encoding" not in fetch("gzip")[1]                  # a bad value counts as off


def test_switched_off_no_request_carries_the_programme(files, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "off")
    decide = Script("claude-haiku-5-5", [])
    e = engine(decide)
    ask(e, 0.0)
    turn = text_of(decide.requests[0]["messages"][0])
    assert fp.HEAD not in turn and fp.CLOCK_HEAD not in turn
    assert fp.block() == "" and fp.now_note(at(7, 16, 10)) == ""
    assert [i.id for i in myday.programme()][:2] == ["1", "2"]     # his day reads it as before
    monkeypatch.setenv("FAMILIAR_PROGRAMME", "sometimes")
    with pytest.raises(ValueError, match="FAMILIAR_PROGRAMME must be on or off"):
        fp.check()
    assert not fp.in_requests()


# --- the data, checked ---------------------------------------------------------------------------------------------

def found(level: str | None = None) -> list[str]:
    return [f"{f.where}: {f.text}" for f in fp.audit() if level is None or f.level == level]


def test_the_check_finds_what_the_synthetic_data_lacks(files):
    gaps = found("gap")
    assert any("session 5" in g and "`Pia Nowhere` is printed on it with no slug; nobody of that name" in g
               for g in gaps)
    assert any("session 5" in g and "`Otto Varga`" in g and "`attendee-7`" in g for g in gaps)
    assert any("session 8" in g and "a keynote with no speaker" in g for g in gaps)
    assert found("contradiction") == []
    notes = found("note")
    assert any("2 talks have no title beyond the speaker's name: 2 Ines Okafor, 9 Ines Okafor" in n for n in notes)
    assert any("nothing listed from 17:00 to 18:00" in n for n in notes)
    assert any('1 slots are "to be announced"' in n for n in notes)


def test_the_check_finds_contradictions(files):
    data = json.loads(json.dumps(SCHEDULE))
    data["sessions"][2].update(end="15:50", when="4:00–4:30 PM")          # ends before it starts; `when` disagrees
    data["sessions"][3]["slugs"] = ["nobody-here"]
    data["sessions"].append(row(11, 8, "11:10", "11:40", "talk", "Overlap", slugs=["bram-solheim"]))
    data["sessions"].append(row(1, 8, "13:00", "14:00", "meal", "Lunch", "Main hall"))
    (files / "schedule.json").write_text(json.dumps(data))
    people = json.loads(json.dumps(PEOPLE))
    people["people"][3]["talks"][0].update(start="16:00", stage="Stage 9")
    (files / "people.json").write_text(json.dumps(people))
    wrong = found("contradiction")
    assert any("session 3" in w and "ends (15:50) at or before it starts (16:00)" in w for w in wrong)
    assert any("session 4" in w and "slug `nobody-here` is nobody in the people file" in w for w in wrong)
    assert any("session 9" in w and "overlaps session 11" in w and "on the same stage" in w for w in wrong)
    assert any("the same id as session 1" in w for w in wrong)
    assert any("marguerite-lindqvist's talk" in w and "`start` is '16:00'; session 5 has '16:30'" in w for w in wrong)
    assert any("marguerite-lindqvist's talk" in w and "`stage` is 'Stage 9'" in w for w in wrong)
    assert any("session 11" in w and "lists `bram-solheim`, whose `talks`" in w for w in wrong)
    assert any("osric-adeyemi's talk" in w and "session 4 does not list `osric-adeyemi`" in w for w in wrong)


def test_the_cli_prints_the_block_the_note_and_the_check(files, capsys):
    from familiar import cli
    assert cli.main(["programme"]) == 0
    assert capsys.readouterr().out.startswith(fp.HEAD)
    assert cli.main(["programme", "now", "--at", "2031-03-07T16:10", "--no-picks"]) == 0
    assert "On now: Bram Solheim" in capsys.readouterr().out
    assert cli.main(["programme", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == fp.current().version
    assert cli.main(["programme", "check", "--strict"]) == 0
    assert "a keynote with no speaker" in capsys.readouterr().out
    os.environ.pop("FAMILIAR_PEOPLE")
    assert cli.main(["programme"]) == 1
