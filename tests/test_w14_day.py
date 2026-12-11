"""Wave 14, W14 Day: his day's schedule (my-day.json, read through familiar/myday.py), "my day" said or typed, and
the Threshold card at the first Start of each part of the day (PROTOCOL.md, "His day")."""
import asyncio
import datetime as dt
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import START, next_of, rows

from familiar import engines, myday, server
from familiar import help as fhelp

PT = myday.ZONE


def at(day: int, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=PT)


def session(id_, day, start, end, kind, title, stage="Stage 1", slugs=(), hosts=()):
    return {"id": id_, "date": f"2026-12-0{day}", "start": start, "end": end, "kind": kind, "title": title,
            "stage": stage, "slugs": list(slugs), "hosts": list(hosts), "url": None if id_ is None else f"u/{id_}"}


SCHEDULE = {"sessions": [
    session(101, 4, "14:55", "16:25", "checkin", "Check-in", "Main hall"),
    session(102, 4, "16:25", "17:10", "plenary", "Opening session", "Main hall"),
    session(112, 4, "17:10", "17:40", "talk", "Salt and Signal", slugs=["teodor-kask"]),
    session(113, 4, "17:40", "18:10", "talk", "Anouk Pemberton", slugs=["anouk-pemberton"]),
    session(114, 4, "17:40", "18:10", "talk", "vesper", "Stage 2", hosts=["vesper @vespermoor"]),
    session(115, 4, "18:10", "18:40", "talk", "Calla Ruskin", slugs=["calla-ruskin"]),
    session(106, 4, "18:40", "19:40", "meal", "Dinner", "Main hall"),
    session(None, 4, "17:10", "19:10", "parallel", "Parallel sessions", "Stage 1, Stage 2"),
    session(None, 4, "18:10", "18:40", "tba", "To be announced", "Stage 2"),
    session(118, 6, "10:10", "10:40", "break", "Break", "Main hall"),
    session(131, 6, "11:40", "12:10", "talk", "Dagny Ferreol", slugs=["dagny-ferreol"]),
    session(132, 6, "14:10", "14:40", "keynote", "Rosalind", "Main hall", slugs=["rosalind"]),
    session(133, 6, "14:40", "15:10", "talk", "Ottilie Marne", slugs=["ottilie-marne"]),
]}
PEOPLE = {"people": [
    {"name": "Teodor Kask", "slug": "teodor-kask"}, {"name": "Anouk Pemberton", "slug": "anouk-pemberton"},
    {"name": "Calla Ruskin", "slug": "calla-ruskin"}, {"name": "Dagny Ferreol", "slug": "dagny-ferreol"},
    {"name": "Rosalind", "slug": "rosalind",
     "talks": [{"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Main hall",
                "kind": "keynote", "title": "", "url": "https://tickets.example.org/schedule/132"}]},
    {"name": "Ottilie Marne", "slug": "ottilie-marne",
     "talks": [{"date": "2026-12-06", "start": "14:40", "time": "2:40–3:10 PM", "stage": "Stage 1", "kind": "talk",
                "title": "", "url": "https://tickets.example.org/schedule/133"}]},
    {"name": "Co Speaker", "slug": "co-speaker",
     "talks": [{"date": "2026-12-06", "start": "14:40", "time": "2:40–3:10 PM", "stage": "Stage 1", "kind": "talk",
                "title": "", "url": "https://tickets.example.org/schedule/133"}]},
]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.delenv("FAMILIAR_THRESHOLD", raising=False)
    monkeypatch.delenv("FAMILIAR_THRESHOLD_GAP", raising=False)
    monkeypatch.setenv("FAMILIAR_EVENT", "the Harbor Conference")
    return tmp_path / "home"


def ids(items):
    return [i.id for i in items]


# --- the programme and the file -----------------------------------------------------------------------------------

def test_the_programme_is_the_schedule_beside_the_people_file(home):
    items = myday.programme()
    assert ids(items)[:4] == ["101", "102", "112", "113"] and "Parallel sessions" not in [i.title for i in items]
    assert all(i.kind != "tba" for i in items)
    cal = next(i for i in items if i.id == "115")
    assert cal.label == "Calla Ruskin" and cal.start == "18:10" and cal.end == "18:40" and cal.date == "2026-12-04"
    assert next(i for i in items if i.id == "114").label == "vesper"          # a host's handle left out
    assert next(i for i in items if i.id == "112").label == "Teodor Kask"
    assert next(i for i in items if i.id == "106").landmark


def test_without_a_schedule_the_programme_is_the_people_files_talks(home, tmp_path):
    (tmp_path / "schedule.json").unlink()
    items = myday.programme()
    assert ids(items) == ["132", "133"]
    assert items[1].names == ("Ottilie Marne", "Co Speaker") and items[1].label == "Ottilie Marne and Co Speaker"
    assert items[0].kind == "keynote" and items[0].ends_at == at(6, 14, 40)


def test_a_pick_drops_what_it_overlaps_and_every_change_is_kept(home):
    items = {i.id: i for i in myday.programme()}
    assert not myday.load().any and myday.current(at(4, 17, 50)) is None
    myday.change([items["113"]], via="cli", words="pick anouk")
    done = myday.change([items["114"]], via="spoken", words="vesper instead", session_id="s1")
    assert ids(done.added) == ["114"] and ids(done.removed) == ["113"]
    assert done.summary() == "Picked vesper 5:40 PM Fri. Dropped Anouk Pemberton 5:40 PM Fri."
    myday.change([items["115"], items["112"]], via="cli", keep_overlaps=True)
    day = myday.load()
    assert ids(day.picks) == ["112", "114", "115"] and day.any
    assert [c["via"] for c in day.changes] == ["cli", "spoken", "cli"] and day.changes[1]["session_id"] == "s1"
    data = json.loads(myday.path().read_text())
    assert data["picks"][0]["picked"] and data["picks"][0]["starts_at"] == "2026-12-04T17:10:00-08:00"
    assert myday.change(remove=["nope"], via="cli").refused == ["nope is not picked"]
    assert myday.current(at(4, 17, 50)).id == "114" and myday.current(at(4, 19)) is None


def test_the_readers_other_seats_use(home):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["115"]], via="cli")
    myday.change([myday.own_item("Coffee with Juno", at(4, 17, 40), at(4, 18))], via="cli", keep_overlaps=True)
    assert [(i.id, i.picked) for i in myday.on_at(at(4, 17, 50))] == [
        ("own-1", True), ("113", False), ("114", False)]
    assert myday.next_after(at(4, 18)).id == "115"
    assert myday.next_after(at(4, 18, 20)).title == "Dinner"
    assert myday.next_after(at(4, 20)) is None                                   # nothing more that day
    assert myday.next_after(at(4, 20), same_day=False).id == "118"                 # Sunday's break
    assert set(myday.current(at(4, 18, 15)).as_dict()) >= {"date", "start", "end", "stage", "title", "slugs", "kind",
                                                           "starts_at", "ends_at"}


def test_finding_items_by_what_he_calls_them(home):
    items = myday.programme()
    assert ids(myday.find("115", items)) == ["115"]
    assert ids(myday.find("3 PM", items)) == [] and ids(myday.find("2:40 PM", items)) == ["133"]
    assert ids(myday.find("14:10", items)) == ["132"] and ids(myday.find("the Rosalind talk", items)) == ["132"]
    assert ids(myday.find("5:40 PM", items, "2026-12-04")) == ["113", "114"]
    assert ids(myday.find("ottilie marne", items)) == ["133"] and myday.find("nobody", items) == []


# --- his words ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, typed, words", [
    ("My day: skip the 3 PM", False, "skip the 3 PM"),
    ("My day, I'm going to the Rosalind talk instead.", False, "I'm going to the Rosalind talk instead."),
    ("Okay, my day. Rosalind instead of Dagny Ferreol.", False, "Rosalind instead of Dagny Ferreol."),
    ("Hey Familiar, my day: what is next?", False, ""),
    ("My day?", False, ""),
    ("Mayday, skip dinner.", False, "skip dinner."),
    ("The talk ended. My day: add Linus.", False, "add Linus."),
    ("day: skip the 3 PM", True, "skip the 3 PM"),
    ("my day was long", False, None),
    ("How was my day?", False, None),
    ("That was my day.", False, None),
    ("I said my day: skip lunch", False, None),
    ("day: skip the 3 PM", False, None),
    ("My day-to-day is mostly meetings.", False, None),
    ("My day? Long, thanks.", False, "Long, thanks."),
    ("My day - skip dinner", False, "skip dinner"),
])
def test_my_day_is_a_key_only_as_a_label(text, typed, words):
    key = fhelp.read(text, typed).day
    assert (None if key is None else myday.ask_words(key.words)) == words


def test_a_reply_changes_only_what_the_programme_and_his_picks_hold(home):
    items = myday.programme()
    myday.change([next(i for i in items if i.id == "131")], via="cli")
    reply = {"kind": "change", "add": ["132", "999"], "remove": ["131", "112"],
             "own": [{"title": "Lunch with Juno", "date": "2026-12-06", "start": "13:00", "end": "13:45"},
                     {"title": "", "date": "2026-12-06", "start": "13:00"}]}
    out = myday.apply_reply(reply, words="w", typed=True, at=at(6, 9), items=items, via="typed")
    assert out.kind == "change" and ids(myday.load().picks) == ["own-1", "132"]
    assert out.text == ("Picked Rosalind 2:10 PM Sun, Lunch with Juno 1 PM Sun. Dropped Dagny Ferreol 11:40 AM Sun. "
                        "Not done: 999 is not on the programme; an item of your own had no title or time; "
                        "Teodor Kask 5:10 PM Fri is not in your day.")
    assert myday.apply_reply({"kind": "none"}, words="w", typed=False, at=at(6, 9), items=items, via="x").kind == "none"
    assert myday.apply_reply({"kind": "none"}, words="w", typed=True, at=at(6, 9), items=items, via="x").kind == \
        "unclear"
    assert myday.apply_reply(None, words="w", typed=True, at=at(6, 9), items=items, via="x").kind == "failed"
    assert myday.first_object('Sure. {"kind": "answer", "text": "a {b}"} trailing') == {"kind": "answer",
                                                                                      "text": "a {b}"}


def test_the_frame_holds_the_programme_his_picks_and_his_words(home):
    items = myday.programme()
    myday.change([next(i for i in items if i.id == "115")], via="cli")
    turn = myday.request_turn('skip "Calla"', False, at(4, 15), items, myday.load().picks)
    assert "115 · Fri Dec 4, 6:10 PM–6:40 PM · Stage 1 · Calla Ruskin · PICKED" in turn
    assert "It is Friday December 4, 3 PM (Pacific)" in turn and "skip 'Calla'" in turn and '"kind": "none"' in turn
    assert '"kind": "none"' not in myday.request_turn("x", True, at(4, 15), items, [])


# --- the Threshold ------------------------------------------------------------------------------------------------

def test_the_threshold_says_what_is_left_of_the_day(home):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["112"], items["115"]], via="cli")
    card = myday.threshold_card(at(4, 14, 40))
    assert card["text"] == ("Friday afternoon at the Harbor Conference. Next: check-in 2:55 PM, opening session "
                            "4:25 PM, Teodor Kask 5:10 PM (Stage 1), Calla Ruskin 6:10 PM (Stage 1), dinner 6:40 PM.")
    assert len(card["text"].split()) < 40
    assert card["day"]["part"] == "afternoon" and card["day"]["reason"] == "threshold"
    assert [i["id"] for i in card["day"]["items"]] == ["101", "102", "112", "115", "106"]
    assert [p["id"] for p in card["day"]["picks"]] == ["112", "115"]
    now = myday.threshold_card(at(4, 18, 20))["text"]
    assert now == "Friday evening at the Harbor Conference. Now: Calla Ruskin (Stage 1), until 6:40 PM. " \
                  "Then dinner 6:40 PM."


def test_the_eve_and_a_day_with_nothing(home):
    eve = myday.threshold_card(at(3, 19))
    assert eve["day"]["part"] == "evening" and eve["day"]["eve"] and eve["text"].startswith(
        "Thursday evening. The Harbor Conference starts tomorrow. Next: check-in 2:55 PM")
    assert "Nothing picked yet." in eve["text"]
    assert myday.threshold_card(at(1, 19)) is None and myday.threshold_card(at(9, 9)) is None


def test_a_morning_star_is_carried_once(home):
    star = home / "personal" / "morning-star"
    star.mkdir(parents=True)
    (star / "2026-12-06.json").write_text(json.dumps({"for": "2026-12-06", "text": "Ask Rosalind about the door.",
                                                      "vectors": []}))
    card = myday.threshold_card(at(6, 9))
    assert card["text"].endswith("\n\nMorning star: Ask Rosalind about the door.")
    assert card["day"]["morning_star"]["text"] == "Ask Rosalind about the door."
    folder = home / "personal" / "sessions" / "2026-12-06" / "s1"
    folder.mkdir(parents=True)
    (folder / "cards.jsonl").write_text(json.dumps({"kind": "day", "emitted_at": "x", **card}) + "\n")
    assert myday.threshold_card(at(6, 13))["day"]["morning_star"] is None
    assert myday.morning_star("2026-12-05") is None


def test_at_most_one_threshold_a_part_of_the_day_and_one_every_two_hours(home, monkeypatch):
    assert myday.threshold_due(at(4, 9)) == "morning"
    folder = home / "personal" / "sessions" / "2026-12-04" / "s1"
    folder.mkdir(parents=True)

    def shown(when):
        card = myday.threshold_card(when)
        with open(folder / "cards.jsonl", "a") as f:
            f.write(json.dumps({"kind": "day", "emitted_at": "2026-12-02T22:00:00-08:00", **card}) + "\n")

    shown(at(4, 11, 30))
    assert myday.threshold_due(at(4, 11, 45)) is None                 # morning taken
    assert myday.threshold_due(at(4, 12, 30)) is None                 # afternoon, but within two hours
    assert myday.threshold_due(at(4, 13, 31)) == "afternoon"
    monkeypatch.setenv("FAMILIAR_THRESHOLD_GAP", "600")
    assert myday.threshold_due(at(4, 12, 30)) == "afternoon"
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    assert myday.threshold_due(at(4, 13, 31)) is None
    monkeypatch.delenv("FAMILIAR_THRESHOLD")
    myday.set_threshold(False)
    assert myday.threshold_due(at(4, 13, 31)) is None and not myday.load().threshold
    myday.set_threshold(True)
    assert myday.threshold_due(at(4, 13, 31)) == "afternoon"


# --- through the server -------------------------------------------------------------------------------------------

def day_cards(home):
    return [c for c in rows(home, "cards.jsonl") if c["kind"] == "day"]


def test_a_new_personal_session_opens_with_the_threshold_once(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T14:40:00-08:00")
    items = {i.id: i for i in myday.programme()}
    myday.change([items["115"]], via="cli")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list = []
            await next_of(ws, "started", seen)
            card = await next_of(ws, "card", seen, kind="day")
            assert [m["type"] for m in seen][:2] == ["started", "event"]
            assert card["text"].startswith("Friday afternoon at the Harbor Conference. Next: check-in 2:55 PM")
            assert card["day"]["reason"] == "threshold" and card["day"]["at"].startswith("2026-12-04T14:40")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            ws2 = await client.ws_connect("/ws")                  # a second Start in the same part: none
            await ws2.send_json(START)
            await next_of(ws2, "started")
            await ws2.send_json({"type": "say", "text": "My day?"})
            asked = await next_of(ws2, "card", kind="day")
            assert asked["day"]["reason"] == "asked"
            await ws2.send_json({"type": "stop"})
            await next_of(ws2, "stopped")
            ws3 = await client.ws_connect("/ws")                  # a company session: never
            await ws3.send_json({**START, "realm": "company"})
            await next_of(ws3, "started")
            await ws3.send_json({"type": "stop"})
            await next_of(ws3, "stopped")

    asyncio.run(scenario())
    threshold = [c for d in (home / "personal" / "sessions").glob("*/*")
                 for c in map(json.loads, (d / "cards.jsonl").read_text().splitlines())
                 if c["kind"] == "day" and c["day"]["reason"] == "threshold"]
    assert len(threshold) == 1
    assert not list((home / "company").glob("sessions/*/*/cards.jsonl")) or all(
        "day" not in p.read_text() for p in (home / "company").glob("sessions/*/*/cards.jsonl"))


def test_typed_my_day_changes_it_and_never_reaches_the_listener(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    myday.change([next(i for i in myday.programme() if i.id == "131")], via="cli")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "my day: Rosalind instead"})
            ev = await next_of(ws, "event", kind="say")
            assert ev["to"] == "app"
            card = await next_of(ws, "card", kind="day")
            assert card["text"].startswith("Picked Rosalind 2:10 PM Sun.") and card["day"]["reason"] == "changed"
            await ws.send_json({"type": "say", "text": "day: skip Dagny Ferreol"})
            card = await next_of(ws, "card", kind="day")
            assert card["text"].startswith("Dropped Dagny Ferreol 11:40 AM Sun.")
            await ws.send_json({"type": "say", "text": "day: something odd"})
            card = await next_of(ws, "card", kind="day")
            assert card["day"]["reason"] == "unclear"
            assert card["text"].startswith("Your day is unchanged: not a change.")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "say", "text": "my day: pick ottilie"})
            await next_of(ws, "event", kind="say")
            assert [p.id for p in myday.load().picks] == ["132"]        # off the record: not read yet
            await ws.send_json({"type": "ai_in"})
            card = await next_of(ws, "card", kind="day")
            assert card["text"].startswith("Picked Ottilie Marne 2:40 PM Sun.")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert [p.id for p in myday.load().picks] == ["132", "133"]
    assert all(r.get("trigger") != "say" for r in rows(home, "requests.jsonl"))
    assert [c["via"] for c in myday.load().changes] == ["cli", "typed", "typed", "typed"]


def test_spoken_my_day_and_the_menu(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "So, my day, honestly, was a mess.", "audio_start": 0.0, "audio_end": 2.0})
            await live.emit_line({"text": "My day: pick Calla.", "audio_start": 2.0, "audio_end": 4.0})
            card = await next_of(ws, "card", kind="day")
            assert card["text"].startswith("Picked Calla Ruskin 6:10 PM Fri.")
            menu = await client.ws_connect("/ws")                 # no session needed
            await menu.send_json({"type": "myday"})
            state = await next_of(menu, "myday")
            assert [p["id"] for p in state["picks"]] == ["115"] and state["threshold"] is False
            assert state["programme"][0]["id"] == "101" and state["at"].startswith("2026-12-04T15:00")
            await menu.send_json({"type": "myday", "pick": ["113"], "drop": ["115"], "threshold": True})
            state = await next_of(menu, "myday")
            assert [p["id"] for p in state["picks"]] == ["113"] and state["added"][0]["id"] == "113"
            await menu.send_json({"type": "myday", "pick": ["nope"]})
            assert (await next_of(menu, "error"))["code"] == "bad_message"
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert len(day_cards(home)) == 1                                   # the room's "my day, honestly" showed nothing
    assert myday.load().changes[-1]["via"] == "phone" and myday.load().threshold


# --- what the review found ------------------------------------------------------------------------------------------

def test_the_eve_keeps_one_threshold_a_part(home):
    folder = home / "personal" / "sessions" / "2026-12-03" / "s1"
    folder.mkdir(parents=True)
    card = myday.threshold_card(at(3, 8))
    assert card["day"]["part"] == "morning" and card["day"]["eve"]
    (folder / "cards.jsonl").write_text(json.dumps({"kind": "day", **card}) + "\n")
    assert myday.threshold_due(at(3, 10, 5)) is None and myday.threshold_due(at(3, 12, 5)) == "afternoon"


def test_a_reply_of_the_wrong_shape_changes_nothing(home):
    items = myday.programme()
    for bad in ({"add": "115"}, {"add": 37}, {"remove": "131"}, {"add": [True]}, {"own": {"title": "x"}}):
        out = myday.apply_reply({"kind": "change", **bad}, words="w", typed=True, at=at(6, 9), items=items, via="x")
        assert out.kind == "unclear", bad
    assert myday.load().picks == []
    myday.change([next(i for i in items if i.id == "132")], via="cli")
    again = myday.apply_reply({"kind": "change", "add": ["132"]}, words="w", typed=True, at=at(6, 9), items=items,
                              via="x")
    assert again.kind == "answer" and again.text == "Already in your day: Rosalind 2:10 PM Sun."
    long = myday.apply_reply({"kind": "answer", "text": "word " * 80}, words="w", typed=True, at=at(6, 9),
                             items=items, via="x")
    assert len(long.text.split()) == myday.REPLY_WORDS


def test_own_items_made_together_get_their_own_ids(home):
    a = myday.own_item("Coffee", at(6, 16))
    b = myday.own_item("Walk", at(6, 17))
    assert a.id == b.id == "own-1"                                   # made before either is saved
    myday.change([a], via="typed")
    myday.change([b], via="typed")
    assert ids(myday.load().picks) == ["own-1", "own-2"]


def test_two_picks_that_overlap_in_one_change_keep_the_last(home):
    items = {i.id: i for i in myday.programme()}
    done = myday.change([items["113"], items["114"]], via="cli")
    assert ids(done.added) == ["114"] and done.removed == [] and done.summary() == "Picked vesper 5:40 PM Fri."


def test_a_picked_landmark_is_named_once(home):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["106"]], via="cli")
    assert myday.threshold_card(at(4, 17, 50))["text"].count("inner 6:40 PM") == 1


def test_an_unreadable_file_is_moved_aside_never_written_over(home):
    f = myday.path()
    f.parent.mkdir(parents=True)
    f.write_text('{"picks": [ broken')
    assert myday.load().picks == []
    myday.change([next(i for i in myday.programme() if i.id == "132")], via="cli")
    aside = list(f.parent.glob("my-day.json.unreadable-*"))
    assert len(aside) == 1 and aside[0].read_text() == '{"picks": [ broken' and ids(myday.load().picks) == ["132"]


def test_a_bad_threshold_gap_is_refused(monkeypatch):
    monkeypatch.setenv("FAMILIAR_THRESHOLD_GAP", "two hours")
    with pytest.raises(ValueError):
        myday.check()


def test_said_alone_my_day_waits_for_the_next_line():
    desk = fhelp.Desk()                                   # `said` and `now` move together here
    out, mine, _ = desk.heard("My day.", "t1", "", 0.0, 0.0)
    assert out == [] and mine
    out, mine, _ = desk.heard("Skip the 3 PM.", "t2", "", 3.0, 3.0)
    assert out == [fhelp.Day("Skip the 3 PM.", False, "t2")] and mine
    assert desk.heard("My day?", "t4", "", 5.0, 5.0)[0] == [fhelp.Day("", False)]   # asked: at once
    desk.heard("My day.", "t3", "", 10.0, 10.0)
    end = 10.0 + fhelp.WAIT_S
    assert desk.due(end, heard_to=end)[0] == []           # the audio behind: a line said in time may still come
    assert desk.due(end, heard_to=end + fhelp.CATCH_UP_S)[0] == [fhelp.Day("", False)]
    assert desk.typed("My day?", "e1", "", 40.0, 40.0)[0] == [fhelp.Day("", True)]


def slow_fake(first_s: float):
    """The fake reader, its first read `first_s` seconds slow."""
    calls = []

    def read(words, typed, at, agent, items):
        import time
        calls.append(words)
        if len(calls) == 1:
            time.sleep(first_s)
        return myday.fake_reader(words, typed, at, agent, items)
    return read


async def _picks(seconds: float = 3.0) -> list:
    """His picks once a read has written them (under a loaded gate a fixed 0.6 s after `ai_out` was too short for a
    0.4 s read: train 38, Dec 3, 12:34 PM), or whatever is on disk after `seconds`."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while not (picks := myday.load().picks) and loop.time() < end:
        await asyncio.sleep(0.05)
    return picks


def test_reads_go_one_at_a_time_and_a_card_made_while_off_waits(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        hub.day_reader = slow_fake(0.4)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await ws.send_json({"type": "say", "text": "my day: skip Rosalind"})
            first = await next_of(ws, "card", kind="day")
            second = await next_of(ws, "card", kind="day")
            assert first["text"].startswith("Picked Rosalind") and second["text"].startswith("Dropped Rosalind")
            assert myday.load().picks == []
            hub.day_reader = slow_fake(0.4)
            await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "ai_out"})
            seen: list = []
            await next_of(ws, "event", seen, kind="ai_out")
            assert ids(await _picks()) == ["131"]                      # the read ends while he is off
            await ws.send_json({"type": "ai_in"})
            card = await next_of(ws, "card", seen, kind="day")
            assert card["text"].startswith("Picked Dagny Ferreol") and \
                [m.get("kind") for m in seen].index("ai_in") < seen.index(card)
            hub.day_reader = slow_fake(0.5)
            await ws.send_json({"type": "say", "text": "my day: pick Ottilie"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})                     # a read running at the stop ends first
            seen = []
            await next_of(ws, "stopped", seen)
            assert any(m["type"] == "card" and m["text"].startswith("Picked Ottilie") for m in seen)

    asyncio.run(scenario())


def test_a_said_line_with_no_reader_shows_nothing_and_the_menu_takes_only_its_shape(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))       # no reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "So, my day, honestly, was a mess.", "audio_start": 0.0, "audio_end": 2.0})
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            card = await next_of(ws, "card", kind="day")             # typed: told why
            assert card["day"]["reason"] == "unclear" and "no model to read it" in card["text"]
            menu = await client.ws_connect("/ws")
            for bad in ({"threshold": 0}, {"pick": ""}, {"pick": 0}, {"drop": {}}, {"pick": [1]}):
                await menu.send_json({"type": "myday", **bad})
                assert (await next_of(menu, "error"))["code"] == "bad_message", bad
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert len(day_cards(home)) == 1


def test_a_morning_star_shown_by_its_own_card_is_not_carried_again(home):
    star = home / "personal" / "morning-star"
    star.mkdir(parents=True)
    record = {"for": "2026-12-06", "written_at": "2026-12-06T03:00:00-08:00", "text": "Ask Rosalind.", "vectors": []}
    (star / "2026-12-06.json").write_text(json.dumps(record))
    folder = home / "personal" / "sessions" / "2026-12-06" / "s1"
    folder.mkdir(parents=True)
    other = {**record, "written_at": "2026-12-05T03:00:00-08:00"}
    (folder / "cards.jsonl").write_text(json.dumps({"kind": "morning_star", "text": "x", "morning_star": other}) + "\n")
    assert myday.threshold_card(at(6, 9))["day"]["morning_star"] is not None       # another record's card
    with open(folder / "cards.jsonl", "a") as f:
        f.write(json.dumps({"kind": "morning_star", "text": "x", "morning_star": record}) + "\n")
    card = myday.threshold_card(at(6, 13))
    assert card["day"]["morning_star"] is None and "Morning star" not in card["text"]


# --- the merge review of 29dc46d (familiar-merge, Dec 3): each failed before its repair ----------------------------

@pytest.mark.parametrize("text, typed, must_hold", [
    ("My day, I'm going to the 2:10 p.m. Rosalind talk instead of Dagny Ferreol.", False,
     ("Rosalind", "Dagny Ferreol")),
    ("my day: skip Dagny Ferreol. Pick Rosalind.", True, ("Dagny Ferreol", "Rosalind")),
    ("My day: Petra J. Brandt instead.", False, ("Brandt", "instead")),
    ("My day: coffee with Juno at 4.30.", False, ("4.30",)),
])
def test_my_day_words_are_the_whole_instruction(text, typed, must_hold):
    words = fhelp.read(text, typed).day.words
    assert all(w in words for w in must_hold), words


def test_my_day_words_end_where_the_next_key_begins():
    heard = fhelp.read("My day: skip dinner. App question: how do I end?", True)
    assert heard.day.words == "skip dinner." and heard.ask is not None


def recording(calls: list, slow: dict | None = None, live: list | None = None):
    """The fake reader, recording each read's words (and, given `live`, whether he was off or stopping at the time),
    each `slow[words]` seconds slow, with a request row of $0.01."""
    def read(words, typed, at, agent, items):
        import time
        calls.append((words, live[0].ai_out, live[0].stopping) if live else words)
        time.sleep((slow or {}).get(words, 0.0))
        reply, _ = myday.fake_reader(words, typed, at, agent, items)
        return reply, {"at": "", "model": "fake", "trigger": "day", "step": "day", "usd": 0.01, "card_id": None}
    return read


def test_said_my_day_alone_shows_his_day_when_the_room_keeps_talking(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    calls: list = []

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording(calls)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "My day?", "audio_start": 0.0, "audio_end": 1.0})
            await live.emit_line({"text": "And that is why alignment is hard.", "audio_start": 3.0, "audio_end": 6.0})
            await asyncio.sleep(0.5)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert [c["day"]["reason"] for c in day_cards(home)] == ["asked"] and calls == []


def test_a_line_my_day_waited_for_that_is_not_his_shows_his_day_and_goes_back_to_the_room(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    fed: list = []

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            put = live.lis_q.put_nowait
            live.lis_q.put_nowait = lambda item: (fed.append(item), put(item))[1]
            await live.emit_line({"text": "My day.", "audio_start": 0.0, "audio_end": 1.0})
            await live.emit_line({"text": "And that is why alignment is hard.", "audio_start": 3.0, "audio_end": 6.0})
            card = await next_of(ws, "card", kind="day")
            assert card["day"]["reason"] == "asked"
            await asyncio.sleep(0.2)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    heard = [item[1].get("text") for item in fed if isinstance(item, tuple) and item[0] == "heard"]
    assert heard == ["And that is why alignment is hard."]


def test_a_day_card_never_says_nothing_picked_while_he_has_picks(home):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["132"]], via="cli")                    # Sunday's Rosalind, picked on Friday
    asked = myday.day_card(at(4, 15))["text"]
    assert "Nothing picked yet" not in asked and "Nothing picked for today." in asked
    changed = myday.day_card(at(4, 15), reason="changed", lead="Picked Rosalind 2:10 PM Sun.")["text"]
    assert "Nothing picked" not in changed and changed.startswith("Picked Rosalind 2:10 PM Sun. Now: check-in, until")
    assert "Nothing picked for today." in myday.threshold_card(at(4, 15))["text"]


def test_the_threshold_never_says_the_programme_is_over_while_talks_remain(home, tmp_path):
    (tmp_path / "schedule.json").unlink()                     # the people file's talks: Rosalind 2:10, Ottilie 2:40
    card = myday.threshold_card(at(6, 13))
    assert "Nothing more on the programme" not in card["text"], card["text"]
    myday.change([myday.own_item(" ".join(["a"] * 40), at(6, 13, 30))], via="cli")
    card = myday.threshold_card(at(6, 13))                    # his own item, longer than the card
    assert "Nothing more on the programme" not in card["text"], card["text"]
    assert "Nothing more on the programme today." in myday.threshold_card(at(6, 16))["text"]


def test_a_start_after_midnight_is_the_evening_before_and_leaves_the_morning_its_threshold(home, monkeypatch):
    items = {i.id: i for i in myday.programme()}
    myday.change([items["131"]], via="cli")
    assert myday.part_of_day(at(6, 0, 40)) == "evening" and myday.threshold_due(at(6, 0, 40)) == "evening"

    async def one(clock: str) -> None:
        monkeypatch.setenv("FAMILIAR_CLOCK", clock)
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await asyncio.sleep(0.3)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(one("2026-12-06T00:40:00-08:00"))             # after the party
    star = home / "personal" / "morning-star"
    star.mkdir(parents=True, exist_ok=True)                   # W14 Night writes it at 3 AM
    (star / "2026-12-06.json").write_text(json.dumps({"for": "2026-12-06", "written_at": "2026-12-06T03:00:00-08:00",
                                                      "text": "Find Rosalind before the keynote."}))
    asyncio.run(one("2026-12-06T09:00:00-08:00"))
    cards = sorted((c for f in (home / "personal" / "sessions").glob("*/*/cards.jsonl")
                    for c in map(json.loads, f.read_text().splitlines()) if c["kind"] == "day"),
                   key=lambda c: c["day"]["at"])
    assert [(c["day"]["date"], c["day"]["part"]) for c in cards] == [("2026-12-05", "evening"),
                                                                       ("2026-12-06", "morning")]
    assert cards[0]["text"].startswith("Early Sunday at the Harbor Conference. Next: ")
    assert "Morning star: Find Rosalind" in cards[1]["text"]


def test_a_read_queued_while_he_goes_off_waits_for_him(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    calls: list = []
    live: list = []

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording(calls, {"pick Rosalind": 0.5}, live)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live.append(next(iter(hub.live.values())))
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await asyncio.sleep(0.8)
            assert calls == [("pick Rosalind", False, False)]       # the second waits for him
            await ws.send_json({"type": "ai_in"})
            seen: list = []
            await next_of(ws, "card", seen, kind="day")
            await next_of(ws, "card", seen, kind="day")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert calls == [("pick Rosalind", False, False), ("pick Dagny Ferreol", False, False)]
    assert sorted(ids(myday.load().picks)) == ["131", "132"]


def test_a_read_queued_at_the_stop_is_refused_before_stopped(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    calls: list = []
    live: list = []

    async def scenario() -> list:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording(calls, {"pick Rosalind": 0.5}, live)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live.append(next(iter(hub.live.values())))
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await ws.send_json({"type": "say", "text": "my day: pick Dagny Ferreol"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            seen: list = []
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    assert calls == [("pick Rosalind", False, False)]
    texts = sorted(m["text"] for m in seen if m["type"] == "card" and m["kind"] == "day")
    assert texts[0].startswith("Picked Rosalind") and "the session ended before it was read" in texts[1]
    assert ids(myday.load().picks) == ["132"]


def test_a_read_still_out_after_the_settle_changes_nothing_after_stopped(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    monkeypatch.setattr(server, "DAY_SETTLE_S", 0.2)
    calls: list = []

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording(calls, {"pick Rosalind": 1.0})
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await asyncio.sleep(1.2)                          # the read comes back after the stop

    asyncio.run(scenario())
    assert calls == ["pick Rosalind"] and myday.load().picks == []
    sess = next((home / "personal" / "sessions").glob("*/*"))
    assert not [r for r in rows(home, "requests.jsonl") if r.get("trigger") == "day"]
    assert json.loads((sess / "session.json").read_text())["spend"]["usd"] == 0


def test_my_day_typed_off_the_record_then_end_is_owed_a_notice(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await next_of(ws, "event", kind="say")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    sess = next((home / "personal" / "sessions").glob("*/*"))
    owed = json.loads((sess / "session.json").read_text()).get("notices_owed") or []
    assert [o["typed"] for o in owed] == ["my day: pick Rosalind"] and myday.load().picks == []


def test_one_rule_for_what_is_on_now(home):
    items = {i.id: i for i in myday.programme()}
    from familiar import cli
    myday.change([items["132"]], via="cli")                    # Rosalind, 2:10 to 2:40 PM Sunday
    assert cli.main(["myday", "add", "Coffee with Juno", "--day", "2026-12-06", "--at", "14:10", "--until",
                     "14:20"]) == 0
    assert [p.label for p in myday.load().picks] == ["Coffee with Juno"]   # replaces the talk it overlaps
    myday.change([items["132"]], via="cli", keep_overlaps=True)
    myday.change([myday.own_item("Coffee again", at(6, 14, 15), at(6, 14, 25))], via="cli", keep_overlaps=True)
    now = at(6, 14, 18)
    assert myday.current(now).label == "Coffee again"
    assert myday.day_card(now)["text"].startswith("Now: Coffee again, until 2:25 PM.")
    assert "Now: Coffee again, until 2:25 PM." in myday.threshold_card(now)["text"]


def test_a_said_my_day_line_raises_no_person_card(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "My day: pick Rosalind, not Dagny Ferreol.", "audio_start": 0.0,
                                  "audio_end": 2.0})
            await next_of(ws, "card", kind="day")                 # the fake reader cannot tell: an unclear card
            await live.emit_line({"text": "I think Ottilie Marne is next.", "audio_start": 3.0, "audio_end": 5.0})
            await next_of(ws, "card", kind="person")              # the room's line still cards its person
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    people = [c["person"]["slug"] for c in rows(home, "cards.jsonl") if c["kind"] == "person"]
    assert people == ["ottilie-marne"]


def test_a_partly_refused_change_says_what_it_could_not_do(home):
    items = myday.programme()
    out = myday.apply_reply({"kind": "change", "add": ["999", "133"], "remove": ["131"]}, words="w", typed=True,
                            at=at(6, 9), items=items, via="typed")
    assert out.kind == "change" and out.text.startswith("Picked Ottilie Marne 2:40 PM Sun.")
    assert "999 is not on the programme" in out.text and "Dagny Ferreol 11:40 AM Sun is not in your day" in out.text


# --- a fresh review of the repairs (Opus, Dec 3, 1:45 AM): each failed before its fix --------------------------------

@pytest.mark.parametrize("text, day, key, words", [
    ("My day: skip Dagny. How do I end? App question.", "skip Dagny.", "ask", "How do I end?"),
    ("My day: skip Dagny. The photo never loaded. That's a feedback item.", "skip Dagny.", "item",
     "The photo never loaded."),
    ("My day: skip Dagny, the cards are small, feedback item.", "skip Dagny", "item", "the cards are small"),
])
def test_my_day_leaves_a_later_key_the_words_it_looks_back_for(text, day, key, words):
    heard = fhelp.read(text)
    later = getattr(heard, key)                           # its words, or (a key ending its line, w12) its fallback
    assert heard.day.words == day and (later.words or later.fallback) == words


def test_each_read_queued_at_the_stop_is_refused_once(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    refuse = server.Live.day_refused

    async def slow_refusal(self, action):                    # the first read ends while a refusal is being sent
        await refuse(self, action)
        await asyncio.sleep(0.3)
    monkeypatch.setattr(server.Live, "day_refused", slow_refusal)

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording([], {"pick Rosalind": 0.2})
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            for words in ("pick Rosalind", "pick Dagny Ferreol", "pick Ottilie"):
                await ws.send_json({"type": "say", "text": f"my day: {words}"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    refused = [c for c in day_cards(home) if "the session ended before it was read" in c["text"]]
    assert len(refused) == 2


def test_a_typed_read_dropped_at_the_stop_is_told_so(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    monkeypatch.setattr(server, "DAY_SETTLE_S", 0.2)

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = recording([], {"pick Rosalind": 0.8})
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert ["the session ended before it was read" in c["text"] for c in day_cards(home)] == [True]


def test_a_company_session_owes_a_notice_for_my_day_typed_off_the_record(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-06T09:00:00-08:00")

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("off"))
        hub.day_reader = myday.reader("fake")
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "realm": "company"})
            await next_of(ws, "started")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "say", "text": "my day: pick Rosalind"})
            await next_of(ws, "event", kind="say")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    sess = next((home / "company" / "sessions").glob("*/*"))
    owed = json.loads((sess / "session.json").read_text()).get("notices_owed") or []
    assert [(o["typed"], o["reason"]) for o in owed] == [("my day: pick Rosalind", "personal")]


def test_after_midnight_every_card_tells_of_the_clocks_day(home):
    assert myday.threshold_card(at(3, 0, 40))["text"].startswith(
        "Early Thursday. The Harbor Conference starts tomorrow.")
    items = {i.id: i for i in myday.programme()}
    myday.change([myday.own_item("Late session", at(3, 22), at(4, 1)), items["112"]], via="cli")
    now = at(4, 0, 40)
    assert myday.current(now).label == "Late session"
    assert myday.day_card(now)["text"].startswith("Now: Late session, until 1 AM.")
    card = myday.threshold_card(now)
    assert "Now: Late session, until 1 AM." in card["text"]
    assert [p["date"] for p in card["day"]["picks"]] == ["2026-12-04"]


def test_no_nothing_picked_after_a_change_that_leaves_none(home):
    assert myday.day_card(at(6, 16), reason="changed", lead="Dropped Rosalind 2:10 PM Sun.")["text"] == \
        "Dropped Rosalind 2:10 PM Sun."


# --- the Merge Captain's verify of 55d7ebf (Dec 3, 1:55 AM): each failed before its fix ------------------------------

@pytest.mark.parametrize("text, day, mark", [
    ("My day: skip Dagny Ferreol. Pick Rosalind. Mark that.", "skip Dagny Ferreol. Pick Rosalind.", ""),
    ("Mark that: great point. My day: pick Rosalind at 2:10 p.m. instead.", "pick Rosalind at 2:10 p.m. instead.",
     "great point."),
])
def test_a_mark_after_my_day_never_cuts_its_words(text, day, mark):
    heard = fhelp.read(text)
    assert heard.day.words == day and heard.mark is not None and heard.mark.words == mark


def test_a_line_given_back_reaches_the_afterglow_in_its_place(home, monkeypatch):
    from familiar import afterglow as fafterglow
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    monkeypatch.setenv("FAMILIAR_AFTERGLOW", "on")
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_QUIET", "90")
    monkeypatch.setenv("FAMILIAR_AFTERGLOW_SETTLE", "0")
    taken = "And Anouk Pemberton said alignment is hard."
    glow: list = []

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"), afterglow_factory=fafterglow.factory("fake"))
        hub.day_reader = recording([], {taken: 0.3})              # the room goes on while the line is read
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "My day.", "audio_start": 0.0, "audio_end": 1.0})
            await live.emit_line({"text": taken, "audio_start": 3.0, "audio_end": 6.0})
            await live.emit_line({"text": "Then the panel began.", "audio_start": 7.0, "audio_end": 9.0})
            card = await next_of(ws, "card", kind="day")
            assert card["day"]["reason"] == "asked"
            await asyncio.sleep(0.2)
            glow.extend(h.text for h in live.glow_tracker.lines)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert glow == [taken, "Then the panel began."]


# --- the morning, as W14 Night's Morning Star has it: the first Start or resume from 04:00 (Merge Captain, Dec 3) ----

def test_the_shared_morning():
    from familiar import clock as fclock
    assert fclock.MORNING == dt.time(4, 0)
    assert fclock.day_of(at(6, 3, 59)) == dt.date(2026, 12, 5) and fclock.day_of(at(6, 4)) == dt.date(2026, 12, 6)
    assert fclock.morning("2026-12-06", PT) == at(6, 4) and fclock.morning(dt.date(2026, 12, 6), PT) == at(6, 4)
    assert myday.day_of(at(6, 3, 59)) == "2026-12-05" and myday.part_of_day(at(6, 4)) == "morning"


def test_a_session_left_open_overnight_gets_the_morning_threshold_at_its_first_resume_from_4_am(home, monkeypatch):
    async def resume(client, sid: str, clock: str) -> list:
        monkeypatch.setenv("FAMILIAR_CLOCK", clock)
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})
        seen: list = []
        await next_of(ws, "resumed", seen)
        await asyncio.sleep(0.3)
        while True:                                               # whatever came with the resume
            try:
                seen.append(await ws.receive_json(timeout=0.05))
            except (asyncio.TimeoutError, TypeError):
                break
        for m in seen:                                            # (w14 talks) the phone draws what it got, so a
            if m.get("type") == "card":                           # card held for it is not sent again
                await ws.send_json({"type": "rendered", "id": m["id"]})
        await ws.close()
        return [m["day"]["part"] for m in seen if m.get("type") == "card" and m.get("kind") == "day"]

    async def scenario() -> list:
        monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-05T23:30:00-08:00")
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            started = await next_of(ws, "started")
            first = await next_of(ws, "card", kind="day")         # Saturday evening's, at the Start
            await ws.send_json({"type": "rendered", "id": first["id"]})   # (w14 talks) drawn
            await ws.close()
            parts = [first["day"]["part"]]
            for clock in ("2026-12-06T03:30:00-08:00",           # before 04:00: still the evening
                          "2026-12-06T09:00:00-08:00",           # the morning's first resume
                          "2026-12-06T09:30:00-08:00",           # once a morning
                          "2026-12-06T14:30:00-08:00"):          # a resume is the morning's only
                parts.append(await resume(client, started["session_id"], clock))
            back = await client.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": started["session_id"]})
            await next_of(back, "resumed")
            await back.send_json({"type": "stop"})
            await next_of(back, "stopped")
            await hub.shutdown()
        return parts

    assert asyncio.run(scenario()) == ["evening", [], ["morning"], [], []]


def test_a_session_on_the_record_all_night_gets_the_morning_threshold_at_its_first_line_from_4_am(home, monkeypatch):
    async def heard(live, clock: str, text: str, t: float) -> None:
        monkeypatch.setenv("FAMILIAR_CLOCK", clock)
        await live.emit_line({"text": text, "audio_start": t, "audio_end": t + 1.0})
        await asyncio.sleep(0.3)

    async def scenario() -> list:
        monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-05T23:30:00-08:00")
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await next_of(ws, "card", kind="day")                 # Saturday evening's, at the Start
            live = next(iter(hub.live.values()))
            await heard(live, "2026-12-06T03:30:00-08:00", "Still up.", 1.0)          # before 04:00: nothing
            await heard(live, "2026-12-06T09:00:00-08:00", "Good morning.", 3.0)      # the morning's, once
            await heard(live, "2026-12-06T09:05:00-08:00", "Coffee first.", 5.0)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return [(c["day"]["date"], c["day"]["part"]) for c in day_cards(home)]

    assert asyncio.run(scenario()) == [("2026-12-05", "evening"), ("2026-12-06", "morning")]
