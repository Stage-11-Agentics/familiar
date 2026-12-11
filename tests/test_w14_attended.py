"""W14 Talks: the talks he attended, as records (familiar/attended.py; PROTOCOL.md "The talks he attended")."""
import argparse
import asyncio
import datetime as dt
import json
import re

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import START, next_of
from test_w14_talks import CONFIG, GREG, PEOPLE, PHOS, ByCanon, FakeDay, at, frame_of, item

from familiar import attended as fa
from familiar import clock, engines, protocol, server
from familiar import talks as ft


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def iso(when):
    return fa._iso(when.timestamp())


def setup(started, talks=None):
    talks = talks or ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)

    def lines(a, b):
        return [{"start": fa._iso(t - s), "end": fa._iso(t), "who": "unknown", "text": text, "session": "s1",
                 "id": f"t{t:.3f}"} for t, s, text in talks.heard_lines if fa.in_visit(t, a, b)]
    return talks, fa.Attendance("s1", talks, lines, started_at=started.timestamp())


def run(talks, att, ticks, out=False):
    """Ticks each second between the given times, a line heard where asked: [(at, line or None)]."""
    closed = []
    for when, line in ticks:
        if line is not None:
            talks.heard(when, 0.0, 5.0 if len(line[0]) < 20 else 40.0, line[0], line[1])
        closed += att.tick(when, talks.find(when), out)
    return closed


def test_early_to_the_end_of_a_keynote_by_the_chairs_welcome_and_never_by_inference():
    talks, att = setup(at(6, 14))
    closed = run(talks, att, [(at(6, 14, 6), ("people finding seats", [])),
                              (at(6, 14, 7), ("welcome, Odessa", ["odessa"])), (at(6, 14, 10, 30), None),
                              (at(6, 14, 29, 59), ("yes.", [])),                       # 5 s, heard first
                              (at(6, 14, 30), ("the model is a simulator", [])), (at(6, 14, 40), None)])   # 40 s
    assert len(closed) == 1
    record, visit = closed[0]
    # arrived with the chair's welcome (its line began at 2:06:55), not with the line before it
    assert (visit["left"], visit["arrived_at"], visit["left_at"]) == (
        "ended", iso(at(6, 14, 6, 55)), iso(at(6, 14, 40)))
    assert (record["early_min"], record["late_min"], record["left_early_min"], record["finished"]) == (3, 0, 0, True)
    assert [x["text"] for x in record["lines"]] == ["welcome, Odessa", "yes.", "the model is a simulator"]  # as heard
    assert record["gaps"] == [] and record["talk"]["speakers"][0]["name"] == "Odessa"
    assert fa.card_text(record, visit) == "Odessa's talk ended at 2:40 PM · there from 2:06 PM, 3 min early"
    # with no welcome before it began: there from its start, and never early
    (fa.folder() / "2026-12-06-1410-main-hall.json").unlink()
    talks, att = setup(at(6, 14))
    closed = run(talks, att, [(at(6, 14, 6), ("people finding seats", [])), (at(6, 14, 10, 40), ("hello", [])),
                              (at(6, 14, 40), None)])
    assert closed[0][1]["arrived_at"] == iso(at(6, 14, 10)) and closed[0][0]["early_min"] == 0
    assert [x["text"] for x in closed[0][0]["lines"]] == ["hello"]
    assert fa.card_fields(record, visit)["attended"]["id"] == "2026-12-06-1410-main-hall"
    assert fa.records()[0]["id"] == "2026-12-06-1410-main-hall"


def test_late_walked_out_quiet_back_and_stopped_each_said_plainly():
    talks, att = setup(at(6, 15, 18))
    hear = ("thank you, Ingram Kettering", ["ingram-kettering"])
    closed = run(talks, att, [(at(6, 15, 18, 10), hear), (at(6, 15, 18, 20), None)])
    assert att.current is not None and att.current[0].stage == "Stage 2"
    # Corliss, on the other stage, is mentioned: Ingram's talk stays found (a mention never moves him)
    talks.heard(at(6, 15, 22), 0.0, 5.0, "Corliss Hartwell is on next door", ["corliss-hartwell"])
    assert talks.find(at(6, 15, 22))[0].stage == "Stage 2"
    # which talk he is in turns unsure (his pick dropped, say): after two minutes he walked out, when it became so
    closed += [c for when in (at(6, 15, 22), at(6, 15, 23), at(6, 15, 24, 1)) for c in att.tick(when, None, False)]
    assert [(v["left"], v["left_at"]) for _, v in closed] == [("walked", iso(at(6, 15, 22)))]
    record = fa.load(fa.folder() / "2026-12-06-1510-stage-2.json")
    assert (record["late_min"], record["finished"]) == (8, False)
    assert [(g["why"], g["start"][11:16], g["end"][11:16]) for g in record["gaps"]] == [
        ("not_recorded", "15:10", "15:18"), ("not_there", "15:22", "15:40")]
    assert fa.card_text(record, closed[0][1]) == ("Left Ingram Kettering's talk at 3:22 PM · there from 3:18 PM, "
                                                  "8 min late")
    # the talk ends with him gone: finished then
    run(talks, att, [(at(6, 15, 40, 1), None)])
    assert fa.load(fa.folder() / "2026-12-06-1510-stage-2.json")["finished"] is True


def test_quiet_then_back_then_stopped():
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None),
                              (at(6, 14, 20, 11), None)])
    assert [(v["left"], v["left_at"]) for _, v in closed] == [("quiet", iso(at(6, 14, 10, 5)))]
    assert fa.card_text(*closed[0]).startswith("Left Odessa's talk at about 2:10 PM")
    closed = run(talks, att, [(at(6, 14, 22), ("back again", [])), (at(6, 14, 22, 1), None)])
    assert not closed and att.current is not None
    att.tick(at(6, 14, 23), att.talks.find(at(6, 14, 23)), True)          # off the record for a minute
    att.tick(at(6, 14, 24), att.talks.find(at(6, 14, 24)), False)
    att.stop(at(6, 14, 30))
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    assert [v["left"] for v in record["visits"]] == ["quiet", "stopped"]
    assert [(g["why"], g["start"][11:19], g["end"][11:19]) for g in record["gaps"]] == [
        ("not_there", "14:10:05", "14:20:55"), ("left_out", "14:23:00", "14:24:00"),
        ("not_recorded", "14:30:00", "14:40:00")]


def test_keep_or_not_me_and_the_cli(capsys):
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None),
                     (at(6, 14, 40), None)])
    rid = "2026-12-06-1410-main-hall"
    att.talk_card(ft.programme(PEOPLE)[0], {"id": "c9", "emitted_at": "x", "question": "Q?", "lines": [],
                                            "talk": {"n": 1, "minutes": 15.0}})
    assert [(c["id"], c["question"], c["n"]) for c in fa.load(fa.folder() / f"{rid}.json")["talk_cards"]] == [
        ("c9", "Q?", 1)]
    assert att.kept(rid, "dismiss", at(6, 14, 41)) and not att.kept(rid, "stop", at(6, 14, 41))
    args = argparse.Namespace(id=None, day=None, all=False, json=False)
    fa.attended_main(args)
    assert capsys.readouterr().out == "no talks attended\n"
    att.kept(rid, "keep", at(6, 14, 42))
    fa.attended_main(args)
    out = capsys.readouterr().out
    assert out.startswith(f"{rid}  Odessa · Main hall  ·  2:10 PM to 2:40 PM  ·  1 lines") and "kept" in out
    fa.attended_main(argparse.Namespace(id=rid, day=None, all=False, json=False))
    assert capsys.readouterr().out.splitlines()[1] == "[2:10 PM] hello Odessa"


@pytest.mark.parametrize("verdict", ["keep", "dismiss", *protocol.FEEDBACK])
def test_every_answer_the_phone_sends_sets_its_side_and_lasts(verdict, capsys):
    """The phone sends the reason, not its side (Don't like > A total miss sends `miss`): each is his answer."""
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None), (at(6, 14, 40), None)])
    rid = "2026-12-06-1410-main-hall"
    side = verdict == "keep" or verdict in protocol.LIKED
    assert att.kept(rid, verdict, at(6, 14, 41))
    assert json.loads((fa.folder() / f"{rid}.json").read_text())["kept"] is side            # on disk
    fa.attended_main(argparse.Namespace(id=None, day=None, all=False, json=False))
    assert (rid in capsys.readouterr().out) is side                                       # "not me" is not listed


def test_the_switch(monkeypatch):
    assert fa.mode() == "off"
    for value, want in (("on", "on"), ("QUIET", "quiet"), ("off", "off")):
        monkeypatch.setenv("FAMILIAR_ATTENDED", value)
        assert fa.mode() == want
    monkeypatch.setenv("FAMILIAR_ATTENDED", "yes")
    with pytest.raises(ValueError):
        fa.check()


def test_the_confirmation_reaches_the_phone_and_a_keep_reaches_the_record(home, monkeypatch):
    people = home / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    monkeypatch.setenv("FAMILIAR_CLOCK", (at(6, 14, 40) - dt.timedelta(seconds=0.6)).isoformat())   # ends in 0.6 s
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)

    async def scenario():
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await asyncio.sleep(0.1)                              # a line ends after the session began
            await hub.live[sid].emit_line({"text": "and in closing", "audio_start": 0.0, "audio_end": 3.0,
                                           "final": True})
            card = await next_of(ws, "card", kind="attended")
            assert re.match(r"Odessa's talk ended at 2:40 PM · there from 2:(39|40) PM, 30 min late$", card["text"])
            assert (card["attended"]["left"], card["attended"]["lines"]) == ("ended", 1)
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "keep"})
            await next_of(ws, "event", kind="react")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return card

    card = asyncio.run(asyncio.wait_for(scenario(), 20))
    clock.check()
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    assert (record["kept"], record["card_ids"], record["finished"]) == (True, [card["id"]], True)
    assert [x["text"] for x in record["lines"]] == ["and in closing"] and record["lines"][0]["who"] == "unknown"
    assert dt.datetime.fromisoformat(record["lines"][0]["start"]).utcoffset() == dt.timedelta(hours=-8)


def test_a_revived_session_closes_its_own_visit_and_the_record_finishes(home):
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None),
                     (at(6, 14, 20, 11), None)])                                  # quiet: closed at 14:10:05
    again = fa.Attendance("s1", talks, att.lines, started_at=at(6, 14, 9).timestamp())   # the server restarted
    assert again.left_at == at(6, 14, 10, 5).timestamp() and again.current is None
    again.tick(at(6, 14, 25), talks.find(at(6, 14, 25)), False)                  # no new line: no visit
    run(talks, again, [(at(6, 14, 26), ("back", [])), (at(6, 14, 26, 1), None)])
    again.stop(at(6, 14, 38))                                                    # stopped before its end
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    assert [(v["id"], v["left"]) for v in record["visits"]] == [("s1-1", "quiet"), ("s1-2", "stopped")]
    assert record["finished"] is False
    later = fa.Attendance("s2", talks, lambda a, b: [], started_at=at(6, 14, 50).timestamp())
    later.tick(at(6, 14, 51), None, False)                                       # the sweep finds the talk ended
    assert fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")["finished"] is True


def test_a_visit_a_lost_session_left_open_is_closed_from_its_transcript(home):
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None)])
    folder = home / "personal" / "sessions" / "2026-12-06" / "s1"
    folder.mkdir(parents=True)
    offset = clock.now().timestamp() - dt.datetime.now().timestamp()
    wall = dt.datetime.fromtimestamp(at(6, 14, 30).timestamp() - offset).astimezone().isoformat()
    (folder / "transcript.jsonl").write_text(json.dumps({"id": "t1", "text": "the last words", "final": True,
                                                         "audio_start": 0, "audio_end": 3, "emitted_at": wall}) + "\n")
    other = fa.Attendance("s2", talks, lambda a, b: [], started_at=at(6, 15, 15).timestamp())   # s1 never came back
    record = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    left = dt.datetime.fromisoformat(record["visits"][0]["left_at"]).timestamp()
    assert record["visits"][0]["left"] == "stopped" and abs(left - at(6, 14, 30).timestamp()) <= 1.0   # wall to talk
    assert [x["text"] for x in record["lines"]] == ["the last words"] and record["finished"] is True
    assert other.current is None


def test_an_unreadable_record_is_set_aside_and_off_the_record_stays_inside_the_visit(home):
    path = fa.folder() / "2026-12-06-1410-main-hall.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None)])
    assert [p.name.split(".json")[1][:12] for p in path.parent.iterdir() if "unreadable" in p.name] == [".unreadable-"]
    att.tick(at(6, 14, 12), talks.find(at(6, 14, 12)), True)                       # off the record from 14:12
    assert att.tick(at(6, 14, 18), talks.find(at(6, 14, 18)), True) == []          # never leaving while off
    att.tick(at(6, 14, 18, 1), talks.find(at(6, 14, 18, 1)), False)
    assert fa.load(path)["visits"][0]["off"] == [[iso(at(6, 14, 12)), iso(at(6, 14, 18, 1))]]
    closed = run(talks, att, [(at(6, 14, 28, 2), None)])                         # then quiet 10 minutes
    assert [v["left_at"] for _, v in closed] == [iso(at(6, 14, 18))]
    gaps = fa.load(path)["gaps"]
    assert [(g["why"], g["start"][11:19], g["end"][11:19]) for g in gaps] == [
        ("left_out", "14:12:00", "14:18:00"), ("not_there", "14:18:00", "14:40:00")]


# --- which talk, and from when: evidence, never inference (the Merge Captain's triage 1 and 6) -----------------------

def test_a_day_long_session_files_no_hallway_talk_under_the_talk_he_walked_into_late():
    talks, att = setup(at(6, 9, 10))                                    # the session has run since 9:10 AM
    step = dt.timedelta(seconds=20)
    hall = [(at(6, 15, 6) + i * step, ("hallway: a private word", [])) for i in range(48)]       # to 3:22 PM
    room = [(at(6, 15, 22, 10) + i * step, ("stage: the talk itself", [])) for i in range(50)]    # to 3:39 PM
    named = [(at(6, 15, 30, 5), ("thank you, Ingram Kettering", ["ingram-kettering"]))]
    closed = run(talks, att, sorted(hall + room + named) + [(at(6, 15, 40), None)])
    record, visit = closed[0]
    assert not [x for x in record["lines"] if x["text"].startswith("hallway")]
    assert record["early_min"] == 0 and "early" not in fa.card_text(record, visit)
    assert dt.datetime.fromisoformat(visit["arrived_at"]) >= at(6, 15, 22)


def test_the_talk_card_is_asked_from_no_line_before_he_was_found_in_the_talk():
    talks = ft.SessionTalks(60.0, ft.Day(PEOPLE, myday=object()), PEOPLE)
    step = dt.timedelta(seconds=20)
    lines = sorted([(at(6, 15, 6) + i * step, "hallway: a private word", []) for i in range(48)]
                   + [(at(6, 15, 22, 10) + i * step, "stage: the talk itself", []) for i in range(50)]
                   + [(at(6, 15, 30, 5), "thank you, Ingram Kettering", ["ingram-kettering"])])
    asks = []
    for when, text, slugs in lines:
        talks.heard(when, 0.0, 15.0, text, slugs)
        ask = talks.due(when)
        if ask is not None:
            asks.append(ask)
            talks.done(ask, {"id": "c", "question": "Q", "lines": []}, False, when)
    assert asks and all(not text.startswith("hallway") for ask in asks for _, text in ask.lines)
    assert asks[0].lines[0][1] == "thank you, Ingram Kettering"


def test_a_mention_of_the_next_talk_on_another_stage_files_nothing_under_it():
    talks, att = setup(at(6, 14, 30))
    step = dt.timedelta(seconds=30)
    perrin = [(at(6, 14, 41) + i * step, ("perrin's room", [])) for i in range(52)]                # to 3:06:30 PM
    after = [(at(6, 15, 7, 10) + i * step, ("still stage 1", [])) for i in range(16)]           # to 3:14:40 PM
    said = [(at(6, 14, 40, 20), ("welcome, Perrin Garrow", ["perrin-garrow"])),
            (at(6, 15, 7), ("Ingram Kettering is next door at ten past three", ["ingram-kettering"])),
            (at(6, 15, 11, 5), ("please welcome Corliss Hartwell", ["corliss-hartwell"]))]
    closed = run(talks, att, sorted(perrin + after + said) + [(at(6, 15, 15), None)])
    att.stop(at(6, 15, 15))
    ids = sorted(p.stem for p in fa.folder().iterdir())
    assert ids == ["2026-12-06-1440-stage-1", "2026-12-06-1510-stage-1"]                        # none for Ingram's
    assert [v["left"] for _, v in closed] == ["ended"]
    corliss = fa.load(fa.folder() / "2026-12-06-1510-stage-1.json")
    assert corliss["visits"][0]["source"] == "heard"
    assert corliss["lines"][0]["text"] == "please welcome Corliss Hartwell"


def test_he_moves_to_the_other_stage_when_its_speaker_is_named_there_again():
    talks, att = setup(at(6, 15, 5))
    step = dt.timedelta(seconds=30)
    stage1 = [(at(6, 15, 11) + i * step, ("corliss's room", [])) for i in range(18)]                # to 3:19:30 PM
    stage2 = [(at(6, 15, 20, 10) + i * step, ("ingram's room", [])) for i in range(30)]           # to 3:34:40 PM
    said = [(at(6, 15, 10, 30), ("please welcome Corliss Hartwell", ["corliss-hartwell"])),
            (at(6, 15, 20, 5), ("Ingram Kettering, thank you", ["ingram-kettering"])),
            (at(6, 15, 24, 5), ("as Ingram Kettering said", ["ingram-kettering"]))]
    closed = run(talks, att, sorted(stage1 + stage2 + said) + [(at(6, 15, 40), None)])
    assert [(r["id"], v["left"]) for r, v in closed] == [("2026-12-06-1510-stage-1", "switched"),
                                                         ("2026-12-06-1510-stage-2", "ended")]
    corliss, ingram = (fa.load(fa.folder() / f"2026-12-06-1510-stage-{n}.json") for n in (1, 2))
    assert {x["text"] for x in corliss["lines"]} == {"please welcome Corliss Hartwell", "corliss's room"}
    assert {x["text"] for x in ingram["lines"]} == {"Ingram Kettering, thank you", "ingram's room",
                                                    "as Ingram Kettering said"}
    assert corliss["visits"][0]["left_at"] == ingram["visits"][0]["arrived_at"]


# --- lines heard late: a talk's last words, and audio sent after a dropout (the Merge Captain's triage 2 and 4) -------

def late(talks, att, when, text, seconds=5.0):
    """A line heard at `when` that the transcriber delivers only now: heard by the talks and offered to the records."""
    talks.heard(when, 0.0, seconds, text, [])
    att.heard_line(fa.record_line({"id": f"t{when.timestamp():.3f}", "text": text, "audio_start": 0.0,
                                   "audio_end": seconds}, "s1", when), when.timestamp())


def test_a_talks_last_words_transcribed_after_its_end_join_it_once_and_after_a_restart(home):
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 10, 6), None), (at(6, 14, 40), None)])
    path = fa.folder() / "2026-12-06-1410-main-hall.json"
    late(talks, att, at(6, 14, 39, 58), "and that is all")               # delivered at 2:40:03
    late(talks, att, at(6, 14, 39, 58), "and that is all")               # offered twice: taken once
    late(talks, att, at(6, 14, 41), "the next talk's words")             # after its end: not its line
    assert [x["text"] for x in fa.load(path)["lines"]] == ["hello Odessa", "and that is all"]
    talks.heard(at(6, 14, 39, 59), 0.0, 1.0, "taken by no one", [])      # in the transcript; the server then stopped
    again = fa.Attendance("s1", talks, att.lines, started_at=at(6, 14, 9).timestamp())   # restarted
    # a revive never rewrites a finished record (the Merge Captain, Dec 3): it takes nothing from the transcript
    assert [x["text"] for x in fa.load(path)["lines"]] == ["hello Odessa", "and that is all"]
    late(talks, again, at(6, 14, 39, 59), "taken by no one")            # and offered again after the restart
    late(talks, again, at(6, 14, 40), "the very last")
    assert [x["text"] for x in fa.load(path)["lines"]] == ["hello Odessa", "and that is all", "taken by no one",
                                                           "the very last"]
    assert fa.load(path)["finished"] is True


def test_audio_sent_late_after_a_dropout_is_filed_under_the_talk_it_was_heard_in(home, monkeypatch):
    people = home / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    monkeypatch.setenv("FAMILIAR_TALK_EVERY", "0.5")                      # 30 s of content
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 24).isoformat())       # in Odessa's keynote (2:10 to 2:40)
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)
    backend = ByCanon({"A test voice.": GREG, "A second test voice.": PHOS})

    async def line(live, a, b, text):
        await live.emit_line({"text": text, "audio_start": float(a), "audio_end": float(b), "final": True})

    async def scenario():
        hub = server.Hub(None, engines.listener_factory("off"), talk_writer=lambda: ft.Writer(backend, CONFIG))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            live = hub.live[sid]
            await asyncio.sleep(0.1)
            await line(live, 0, 5, "hello Odessa")
            await asyncio.sleep(0.1)
            await ws.close()                                             # the phone drops at 2:24...
            monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 41).isoformat())   # ...and is back at 2:41, in Perrin's
            await asyncio.sleep(0.2)
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            await next_of(ws, "resumed")
            await line(live, 60, 70, "the backlog, one")                 # heard at 2:25:10, sent late
            await line(live, 900, 910, "the backlog, two")               # heard at 2:39:10
            await line(live, 1020, 1025, "thank you, Perrin Garrow")     # live again
            await line(live, 1025, 1060, "perrin's words")
            card = await next_of(ws, "card", kind="talk")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            return card

    card = asyncio.run(asyncio.wait_for(scenario(), 20))
    clock.check()
    assert card["talk"]["key"] == f"{at(6, 14, 40).isoformat()} Stage 1"
    assert "backlog" not in frame_of(backend.requests[-1])                # Perrin's card was asked from her talk only
    odessa = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")
    assert [x["text"] for x in odessa["lines"]] == ["hello Odessa", "the backlog, one", "the backlog, two"]
    assert odessa["finished"] and [g["why"] for g in odessa["gaps"]] == ["not_recorded"]   # only before he began
    assert dt.datetime.fromisoformat(odessa["gaps"][0]["end"]) <= at(6, 14, 24)
    perrin = fa.load(fa.folder() / "2026-12-06-1440-stage-1.json")
    assert [x["text"] for x in perrin["lines"]] == ["thank you, Perrin Garrow", "perrin's words"]


# --- the conference's rules (W15 Rules: familiar.rules, read through talks.session_rules) ----------------------------

@pytest.fixture
def rules(monkeypatch, home):
    """W15 Rules present, its reading of every session folder given here: {"no_ais": [(a, b)], "chatham": [(a, b)]}."""
    said = {"no_ais": [], "chatham": []}
    monkeypatch.setattr(ft, "frules", object())
    monkeypatch.setattr(ft, "session_rules", lambda folder: (list(said["no_ais"]), list(said["chatham"])))
    (home / "personal" / "sessions" / "2026-12-06" / "s1").mkdir(parents=True)
    return said


def test_a_no_ais_request_leaves_its_stretch_out_of_the_record_and_chatham_names_no_one(rules):
    rules["no_ais"].append((at(6, 14, 9).timestamp(), at(6, 14, 22).timestamp()))   # back to the talk's start
    rules["chatham"].append((at(6, 14, 10).timestamp(), None))
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 20), ("struck words", [])),
                              (at(6, 14, 30), ("kept words", [])), (at(6, 14, 40), None)])
    record, visit = closed[0]
    assert record["chatham"] is True and record["no_ais"] == [[iso(at(6, 14, 10)), iso(at(6, 14, 22))]]
    assert [x["text"] for x in record["lines"]] == ["kept words"]
    assert [(g["why"], g.get("reason"), g["start"][11:19], g["end"][11:19]) for g in record["gaps"]] == [
        ("no_ais", "no_ais", "14:10:00", "14:22:00")]                         # W15 Rules, Dec 3: its own why
    assert fa.card_text(record, visit) == "The talk ended at 2:40 PM · there from 2:10 PM"
    assert fa.card_fields(record, visit)["attended"]["speakers"] == []
    assert fa.card_fields(record, visit)["attended"]["title"] == ""             # a title can name someone too
    assert fa._title(record) == "Main hall · Chatham House: name no one"


def test_every_record_says_chatham_false_when_made_and_never_goes_back_from_true(rules, monkeypatch):
    """The Captain's call (Dec 3, 1:36 AM): every record carries the field; W14 writes false, W15 sets it true."""
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    assert closed[0][0]["chatham"] is False and closed[0][0]["no_ais"] == []
    (fa.folder() / "2026-12-06-1410-main-hall.json").unlink()
    monkeypatch.setattr(ft, "frules", None)
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    assert closed[0][0]["chatham"] is False                                # made by W14: false, explicitly
    record = closed[0][0]
    record["chatham"] = True                                               # W15 Rules found a Chatham House span
    fa.save(record)
    late(talks, att, at(6, 14, 39, 59), "the very last")                   # written again after: still true
    assert fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")["chatham"] is True


def test_the_talk_card_forgets_a_no_ais_stretch_and_names_no_one_under_chatham():
    s = ft.SessionTalks(60.0, ft.Day(PEOPLE, myday=object()), PEOPLE)
    s.heard(at(6, 14, 10, 5), 0.0, 5.0, "hello Odessa", ["odessa"])
    s.heard(at(6, 14, 11), 0.0, 60.0, "struck words", [])
    s.heard(at(6, 14, 12, 40), 0.0, 60.0, "kept words", [])                # 2:11:40 to 2:12:40, after the gap
    s.rules([(at(6, 14, 10, 30).timestamp(), at(6, 14, 11, 30).timestamp())], [(at(6, 14, 10).timestamp(), None)])
    s.heard(at(6, 14, 11, 20), 0.0, 10.0, "late and struck", [])           # heard in the gap: never taken
    ask = s.due(at(6, 14, 12, 50))
    assert ask is not None and ask.chatham and ask.speakers == () and ask.talk.speakers == ()
    assert ask.talk.title == "" and ask.talk.key == s.day.talks[0].key        # no title, the same talk
    assert [text for _, text in ask.lines] == ["hello Odessa", "kept words"]
    frame = ft.frame(ask, "gregorovich")
    assert ft.CHATHAM_WORDS in frame and "Odessa" not in frame.replace("hello Odessa", "")


def test_a_record_in_the_wrong_shape_is_set_aside_and_stops_no_session(home):
    path = fa.folder() / "2026-12-06-1410-main-hall.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"id": "2026-12-06-1410-main-hall", "visits": [], "talk": {}}))
    talks, att = setup(at(6, 14, 9))                                       # its sweep reads every record
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    assert closed and fa.load(path)["visits"][0]["left"] == "ended"
    assert [p.name.split(".json")[1][:12] for p in path.parent.iterdir() if "unreadable" in p.name] == [".unreadable-"]


def test_revived_while_off_the_record_the_whole_stretch_is_left_out(home):
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 11), None)])
    att.tick(at(6, 14, 15), talks.find(at(6, 14, 15)), True)                  # off the record at 2:15
    again = fa.Attendance("s1", talks, att.lines, started_at=at(6, 14, 9).timestamp(),
                          out_since=at(6, 14, 15).timestamp())                # restarted at 2:20, still off
    again.tick(at(6, 14, 20), talks.find(at(6, 14, 20)), True)
    again.tick(at(6, 14, 21), talks.find(at(6, 14, 21)), False)              # back at 2:21
    visit = fa.load(fa.folder() / "2026-12-06-1410-main-hall.json")["visits"][0]
    assert visit["off"] == [[iso(at(6, 14, 15)), iso(at(6, 14, 21))]]


def test_lines_heard_in_the_first_milliseconds_of_a_session_are_its_visits(home):
    began = at(6, 14, 39, 50).timestamp()           # a file streamed fast: its lines come milliseconds after the start
    talks, att = setup(at(6, 14, 39, 50))
    ms = [began + k / 1000 for k in (5, 7, 9)]
    closed = run(talks, att, [(dt.datetime.fromtimestamp(ms[0]).astimezone(), ("hello Odessa", ["odessa"])),
                              (dt.datetime.fromtimestamp(ms[1]).astimezone(), ("second words", [])),
                              (dt.datetime.fromtimestamp(ms[2]).astimezone(), ("third words", [])),
                              (at(6, 14, 40), None)])
    assert [x["text"] for x in closed[0][0]["lines"]] == ["hello Odessa", "second words", "third words"]


PICK = item(at(6, 15, 10), at(6, 15, 40), "Stage 2", ["ingram-kettering"], ["Ingram Kettering"])


# --- a move dates from its own evidence (the fresh review after the triage, Dec 3: findings 3 and 4) -----------------

def two_stages(talks, att, stage_one, stage_two, move_at):
    """Lines every 20 s in Stage 1 from 3:10:20, then in Stage 2 from `move_at`, each [(index, slugs named)]."""
    step, closed = dt.timedelta(seconds=20), []
    ticks = [(at(6, 15, 10, 20) + i * step, (f"stage one {i}", names)) for i, names in stage_one]
    ticks += [(move_at + i * step, (f"stage two {i}", names)) for i, names in stage_two]
    for when, (text, names) in ticks + [(at(6, 15, 40), ("", []))]:
        if text:
            talks.heard(when, 0.0, 5.0, text, names)
        closed += att.tick(when, talks.find(when), False)
    return closed


def stage_lines(stage):
    return [x["text"] for x in fa.load(fa.folder() / f"2026-12-06-1510-stage-{stage}.json")["lines"]]


def test_a_stray_mention_of_the_next_stage_does_not_date_the_real_move_back_to_it(home):
    talks, att = setup(at(6, 15))
    one = [(i, ["corliss-hartwell"] if i in (2, 14) else ["ingram-kettering"] if i == 17 else []) for i in range(45)]
    two = [(i, ["ingram-kettering"] if i in (2, 8) else []) for i in range(40)]
    two_stages(talks, att, one, two, at(6, 15, 25, 20))     # Ingram mentioned once at 3:16; he moves at 3:25:20
    assert not [x for x in stage_lines(2) if x.startswith("stage one")]
    assert [x for x in stage_lines(1) if x.startswith("stage one")] == [f"stage one {i}" for i in range(2, 45)]


def test_moving_to_his_pick_dates_from_its_speakers_names_not_from_the_talk_he_left(home):
    talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=FakeDay([PICK])), PEOPLE)
    talks, att = setup(at(6, 15), talks)
    one = [(i, ["corliss-hartwell"] if i in (2, 5) else []) for i in range(27)]
    two = [(i, ["ingram-kettering"] if i in (2, 8) else []) for i in range(30)]
    two_stages(talks, att, one, two, at(6, 15, 20, 20))     # his pick is Ingram's; he sits in Corliss's until 3:20
    assert [x for x in stage_lines(1) if x.startswith("stage one")] == [f"stage one {i}" for i in range(2, 27)]
    assert not [x for x in stage_lines(2) if x.startswith("stage one") and int(x.split()[-1]) >= 2]


def test_one_mention_of_his_picks_speaker_does_not_take_him_from_the_talk_he_is_in(home):
    talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=FakeDay([PICK])), PEOPLE)
    talks, att = setup(at(6, 15), talks)
    one = [(i, ["corliss-hartwell"] if i in (2, 5, 9) else ["ingram-kettering"] if i == 20 else []) for i in range(80)]
    two_stages(talks, att, one, [], at(6, 15, 39, 59))      # in Corliss's; "Ingram is next door" said once at 3:17
    assert [x for x in stage_lines(1) if x.startswith("stage one")] == [f"stage one {i}" for i in range(2, 80)]
    assert not (fa.folder() / "2026-12-06-1510-stage-2.json").exists() or not [
        x for x in stage_lines(2) if int(x.split()[-1]) >= 2]


# --- the rules seam holds when W15's module fails or is absent (the fresh review: findings 5, 6 and 10) ---------------

def test_a_line_that_runs_into_a_no_ais_gap_is_neither_heard_nor_kept():
    s = ft.SessionTalks(60.0, ft.Day(PEOPLE, myday=object()), PEOPLE)
    gap = [(at(6, 14, 15).timestamp(), at(6, 14, 16).timestamp())]
    s.heard(at(6, 14, 15, 40), 0.0, 60.0, "began before the gap ended", [])   # 2:14:40 to 2:15:40, before the request
    s.rules(gap, [])
    s.heard(at(6, 14, 16, 30), 0.0, 45.0, "began in the gap", ["odessa"])      # 2:15:45 to 2:16:30
    s.heard(at(6, 14, 17), 0.0, 20.0, "after it", [])
    assert [text for _, _, text in s.heard_lines] == ["after it"] and not s.namings


def test_a_records_own_no_ais_stretch_keeps_late_lines_out_without_w15(home, monkeypatch):
    monkeypatch.setattr(ft, "frules", None)
    talks, att = setup(at(6, 14, 9))
    run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    path = fa.folder() / "2026-12-06-1410-main-hall.json"
    record = fa.load(path)
    record["no_ais"] = [[iso(at(6, 14, 20)), iso(at(6, 14, 22))]]       # written while W15 Rules was there
    fa.save(record)
    late(talks, att, at(6, 14, 21), "said under the request")
    late(talks, att, at(6, 14, 22, 30), "runs into it", seconds=40.0)     # 2:21:50 to 2:22:30
    late(talks, att, at(6, 14, 30), "after it")
    assert [x["text"] for x in fa.load(path)["lines"]] == ["hello Odessa", "after it"]


def test_w15_failing_is_logged_and_neither_stops_the_talks_nor_names_anyone(home, monkeypatch, capsys):
    class Failing:
        @staticmethod
        def gaps(events):
            raise RuntimeError("w15 broke")

        @staticmethod
        def chatham_spans(events, stopped):
            return []
    monkeypatch.setattr(ft, "frules", Failing())
    folder = home / "personal" / "sessions" / "2026-12-06" / "s1"
    folder.mkdir(parents=True)
    (folder / "events.jsonl").write_text("")
    assert ft.session_rules(folder) is None                               # unknown: callers keep what they had
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    assert closed and closed[0][0]["finished"] and closed[0][0]["chatham"] is False   # as made; W15 sets true

    class Unreadable(Failing):
        @staticmethod
        def gaps(events):
            return []

        @staticmethod
        def chatham_spans(events, stopped):
            return [{"from": "not a time", "to": None}]
    monkeypatch.setattr(ft, "frules", Unreadable())
    assert ft.session_rules(folder)[1] == [(0.0, None)]                   # a span it cannot read: no one is named


def test_a_line_with_no_readable_time_never_stops_the_transcript(home):
    from familiar import capture as fc
    from familiar import server
    from familiar.store import TRANSCRIPT, Session

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)
        live.capture = fc.CaptureClock(at(6, 14, 10).timestamp(), 16000)
        await live.emit_line({"text": "a broken line", "audio_start": 0.0, "audio_end": float("nan")})
        await live.emit_line({"text": "the next line", "audio_start": 0.0, "audio_end": 2.0})
        return live

    live = asyncio.run(asyncio.wait_for(scenario(), 5))
    assert [r["text"] for r in live.session.rows(TRANSCRIPT)] == ["a broken line", "the next line"]
    assert [text for _, _, text in live.talks.heard_lines] == ["the next line"]


def test_his_words_to_the_app_are_no_talks_and_name_no_one_into_one(home):
    """W12 Help's `mine` (his words to the app) is the room's lines' complement: never a record's line, a talk card's
    content or a naming that finds a talk (the merge seam the Merge Captain named `not_room`)."""
    from familiar import capture as fc
    from familiar import server
    from familiar.store import Session

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)
        live.capture = fc.CaptureClock(at(6, 14, 10).timestamp(), 16000)
        live.people = PEOPLE
        await live.emit_line({"text": "Feedback item. Odessa's slide was cut off.", "audio_start": 0.0,
                              "audio_end": 3.0})
        await live.emit_line({"text": "the room again", "audio_start": 3.0, "audio_end": 6.0})
        return live

    live = asyncio.run(asyncio.wait_for(scenario(), 5))
    mine = [r["id"] for r in live.session.rows("transcript.jsonl") if r["text"].startswith("Feedback item")]
    assert mine and set(mine) <= live.not_room
    assert [text for _, _, text in live.talks.heard_lines] == ["the room again"] and not live.talks.namings


def test_under_chatham_a_talks_title_is_on_no_card(home, rules):
    rules["chatham"].append((at(6, 15, 10).timestamp(), None))
    s = ft.SessionTalks(60.0, ft.Day(PEOPLE, myday=object()), PEOPLE)
    s.rules([], rules["chatham"])
    s.heard(at(6, 15, 10, 5), 0.0, 5.0, "thank you, Ingram Kettering", ["ingram-kettering"])
    s.heard(at(6, 15, 11, 10), 0.0, 60.0, "his talk", [])
    ask = s.due(at(6, 15, 11, 20))
    assert ask is not None and ask.chatham and ask.talk.title == ""
    assert "Two Stage Talk" not in ft.frame(ask, "phosphor")
    talks, att = setup(at(6, 15, 9))
    closed = run(talks, att, [(at(6, 15, 10, 5), ("thank you, Ingram Kettering", ["ingram-kettering"])),
                              (at(6, 15, 40), None)])
    record, visit = closed[0]
    assert record["chatham"] is True and fa.card_fields(record, visit)["attended"]["title"] == ""
    assert "Two Stage Talk" not in fa.card_text(record, visit) and "Ingram" not in fa._title(record)


def test_chatham_is_w15s_own_call_over_each_sessions_events(rules, monkeypatch):
    """W15 Rules' line (cd31ea5): record["chatham"] = it is true already, or talk_chatham(...) over a session's events,
    with the talk's times on the wall clock."""
    asked = []

    class W15:
        @staticmethod
        def talk_chatham(events, starts_at, ends_at, *, description="", stopped_at=None):
            asked.append((starts_at, ends_at, description))
            return True
    monkeypatch.setattr(ft, "frules", W15())
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])), (at(6, 14, 40), None)])
    assert closed[0][0]["chatham"] is True and asked
    a, b, description = asked[-1]
    offset = clock.now().timestamp() - dt.datetime.now().timestamp()
    assert abs(dt.datetime.fromisoformat(a).timestamp() + offset - at(6, 14, 10).timestamp()) < 1.0
    assert abs(dt.datetime.fromisoformat(b).timestamp() + offset - at(6, 14, 40).timestamp()) < 1.0
    assert description == ""


def test_events_that_cannot_be_read_are_unknown_not_no_rules(home, monkeypatch):
    """The second review: a torn line in events.jsonl read as no Chatham House span, and chatham could go false."""
    class W15:
        @staticmethod
        def gaps(events):
            return []

        @staticmethod
        def chatham_spans(events, stopped):
            return []
    monkeypatch.setattr(ft, "frules", W15())
    folder = home / "personal" / "sessions" / "2026-12-06" / "s1"
    folder.mkdir(parents=True)
    (folder / "events.jsonl").write_text('{"kind": "started"}\n{"kind": "chath')
    assert ft.session_rules(folder) is None


def test_lines_a_later_label_claims_leave_the_talks_and_the_records(home):
    """The second review's finding 1: "How do I end?" then "App question.", or a line then "Feedback item." alone
    (claimed when its wait runs out): the claimed line was already the talk's content, its names already counted."""
    from familiar import capture as fc
    from familiar import server
    from familiar.store import Session

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)
        live.capture = fc.CaptureClock(at(6, 14, 10).timestamp(), 16000)
        live.people = PEOPLE
        lines = ["the room before", "How do I end?", "App question.", "Odessa made a great point there.",
                 "Feedback item."]
        for i, text in enumerate(lines):
            await live.emit_line({"text": text, "audio_start": 3.0 * i, "audio_end": 3.0 * i + 2.5})
        live.desk.wait_s = 0.0
        live.heard_to = lambda: 1e9
        await live.desk_tick()                    # the item said alone takes the line before it
        return live

    live = asyncio.run(asyncio.wait_for(scenario(), 5))
    ids = {r["text"]: r["id"] for r in live.session.rows("transcript.jsonl")}
    assert {ids["How do I end?"], ids["Odessa made a great point there."]} <= live.not_room
    assert [text for _, _, text in live.talks.heard_lines] == ["the room before"]
    assert not [n for n in live.talks.namings if n[2] == "odessa"]


def test_a_line_claimed_after_its_visit_closed_leaves_the_record(home):
    talks, att = setup(at(6, 14, 9))
    closed = run(talks, att, [(at(6, 14, 10, 5), ("hello Odessa", ["odessa"])),
                              (at(6, 14, 20), ("mine, it turns out", [])), (at(6, 14, 40), None)])
    rid = closed[0][0]["id"]
    gone = next(x["id"] for x in closed[0][0]["lines"] if x["text"] == "mine, it turns out")
    att.forget([gone])
    assert [x["text"] for x in fa.load(fa.folder() / f"{rid}.json")["lines"]] == ["hello Odessa"]


def test_a_restart_keeps_his_talk_found_and_its_stretch_from_his_arrival(home):
    """The second review's finding 2: revived, the stretch began at the last run of namings (talk cards stalled, the
    writers lost the talk's start), and the talk he was kept in while the names were even was lost (a wrong "Left")."""
    said = [(at(6, 15, 11), "thank you, Corliss", ["corliss-hartwell"]),
            (at(6, 15, 12), "Corliss, yes", ["corliss-hartwell"]),
            (at(6, 15, 25), "as Corliss said", ["corliss-hartwell"]),
            (at(6, 15, 26), "Corliss's point", ["corliss-hartwell"]),
            (at(6, 15, 31), "Ingram Kettering is next door", ["ingram-kettering"])]
    talks, att = setup(at(6, 15, 9))
    run(talks, att, [(when, (text, slugs)) for when, text, slugs in said] + [(at(6, 15, 32), None)])
    key = att.current[0].key
    assert talks.find(at(6, 15, 32))[0].key == key                           # live: kept in Corliss's while even
    began = talks.spans[key][-1][0]
    again = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)   # the server restarted: replayed
    for when, text, slugs in said:
        again.heard(when, 0.0, 5.0, text, slugs)
    revived = fa.Attendance("s1", again, att.lines, started_at=at(6, 15, 9).timestamp())
    found = again.find(at(6, 15, 33))
    assert found is not None and found[0].key == key
    assert revived.tick(at(6, 15, 33), found, False) == [] and revived.current[0].key == key
    assert again.spans[key][-1][0] == began


def test_a_restart_keeps_him_in_his_talk_while_the_names_are_even(home):
    said = [(at(6, 15, 11), "thank you, Corliss", ["corliss-hartwell"]),
            (at(6, 15, 12), "Corliss, yes", ["corliss-hartwell"]),
            (at(6, 15, 31), "Ingram Kettering is next door", ["ingram-kettering"])]
    talks, att = setup(at(6, 15, 9))
    run(talks, att, [(when, (text, slugs)) for when, text, slugs in said] + [(at(6, 15, 32), None)])
    key = att.current[0].key
    assert talks.find(at(6, 15, 32))[0].key == key                           # live: even, so kept in Corliss's
    again = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)
    for when, text, slugs in said:
        again.heard(when, 0.0, 5.0, text, slugs)
    fa.Attendance("s1", again, att.lines, started_at=at(6, 15, 9).timestamp())
    found = again.find(at(6, 15, 33))
    assert found is not None and found[0].key == key


def test_a_struck_stretch_from_before_the_talk_began_takes_its_early_lines_and_is_written_no_ais(rules):
    """W15 Rules (Dec 3): a speaker's no-AIs request leaves out the talk from its start (Gap.start, which may be
    before it began) to the request, sealed or struck; the record keeps no line of it (it goes to Vela, and a sealed
    span never leaves Atlas) and writes the stretch as a gap of its own, why `no_ais`."""
    rules["no_ais"].append((at(6, 14, 6, 30).timestamp(), at(6, 14, 22).timestamp()))
    talks, att = setup(at(6, 14))
    closed = run(talks, att, [(at(6, 14, 7), ("welcome, Odessa", ["odessa"])), (at(6, 14, 10, 30), None),
                              (at(6, 14, 30), ("kept words", [])), (at(6, 14, 40), None)])
    record = closed[0][0]
    assert dt.datetime.fromisoformat(record["visits"][0]["arrived_at"]) < at(6, 14, 10)     # early, by the welcome
    assert [x["text"] for x in record["lines"]] == ["kept words"]
    assert [(g["why"], g["start"][11:19], g["end"][11:19]) for g in record["gaps"] if g["why"] == "no_ais"] == [
        ("no_ais", "14:10:00", "14:22:00")]
    assert not [g for g in record["gaps"] if g["why"] == "left_out"]


def test_a_struck_talk_card_is_never_sent_to_the_writer_again():
    s = ft.SessionTalks(60.0, ft.Day(PEOPLE, myday=object()), PEOPLE)
    s.heard(at(6, 14, 10, 5), 0.0, 5.0, "hello Odessa", ["odessa"])
    s.heard(at(6, 14, 11, 10), 0.0, 60.0, "his talk", [])
    ask = s.due(at(6, 14, 11, 20))
    s.done(ask, {"question": "the struck question?", "lines": [{"agent": "phosphor", "text": "struck"}]}, False,
           at(6, 14, 11, 30))
    s.rules([(at(6, 14, 10).timestamp(), at(6, 14, 13).timestamp())], [])         # struck back to the talk's start
    for when in (at(6, 14, 15), at(6, 14, 16, 10), at(6, 14, 17, 20)):
        s.heard(when, 0.0, 60.0, "after it", ["odessa"])
    again = s.due(at(6, 14, 17, 30))
    assert again is not None and again.earlier == ()
    assert "struck" not in ft.frame(again, "gregorovich")


def test_on_ai_out_the_rules_are_read_at_once(rules, home):
    from familiar import capture as fc
    from familiar import server
    from familiar.store import Session

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=object()), PEOPLE)
        live.capture = fc.CaptureClock(at(6, 14, 10).timestamp(), 16000)
        live.talks.heard(at(6, 14, 11), 0.0, 5.0, "before the request", [])
        live.refresh_rules()                                       # read once: nothing struck yet
        rules["no_ais"].append((at(6, 14, 10).timestamp(), None))      # the request: W15 writes its ai_out
        await live.go_out()
        return live

    live = asyncio.run(asyncio.wait_for(scenario(), 5))
    assert list(live.talks.heard_lines) == []


def test_a_hallway_mention_of_the_speaker_never_makes_him_early():
    """The Merge Captain's call (Dec 3): "early" needs a welcome, the speaker's name with welcome words in the same
    sentence; "Going to Ingram Kettering's?" in the hallway at 3:06 is a mention, so he is there from the talk's
    start."""
    talks, att = setup(at(6, 9, 10))
    step = dt.timedelta(seconds=10)
    hall = [(at(6, 15) + i * step, ("hallway: a private word", [])) for i in range(56)]      # to 3:09:10
    room = [(at(6, 15, 9, 35) + i * step, ("stage: the talk itself", [])) for i in range(150)]
    said = [(at(6, 15, 6, 2), ("hallway: going to Ingram Kettering's?", ["ingram-kettering"])),
            (at(6, 15, 10, 22), ("please welcome Ingram Kettering", ["ingram-kettering"]))]
    closed = run(talks, att, sorted(hall + room + said) + [(at(6, 15, 40), None)])
    record, visit = closed[0]
    assert not [x["text"] for x in record["lines"] if x["text"].startswith("hallway")]
    assert record["early_min"] == 0 and dt.datetime.fromisoformat(visit["arrived_at"]) >= at(6, 15, 10)


def test_the_chairs_welcome_before_the_start_still_makes_him_early():
    talks, att = setup(at(6, 9, 10))
    closed = run(talks, att, [(at(6, 15, 7), ("Please join me in welcoming Ingram Kettering.", ["ingram-kettering"])),
                              (at(6, 15, 15), ("the talk", [])), (at(6, 15, 40), None)])
    record, visit = closed[0]
    assert dt.datetime.fromisoformat(visit["arrived_at"]) < at(6, 15, 7)


# --- the Merge Captain's round 2 on db2246b (Dec 3): a welcome is the name right after a welcome phrase --------

def hall_run(said):
    talks, att = setup(at(6, 9, 10))
    step = dt.timedelta(seconds=10)
    hall = [(at(6, 15) + i * step, ("hallway: a private word", [])) for i in range(56)]      # to 3:09:10
    room = [(at(6, 15, 9, 35) + i * step, ("stage: the talk itself", [])) for i in range(150)]
    closed = run(talks, att, sorted(hall + room + said) + [(at(6, 15, 40), None)])
    record, visit = closed[0]
    return record, visit, [x["text"] for x in record["lines"] if x["text"].startswith("hallway")]


def test_welcome_words_in_an_ordinary_hallway_sentence_do_not_make_him_early():
    record, visit, hallway = hall_run([
        (at(6, 15, 6, 2), ("hallway: welcome back, are you going to Ingram Kettering's talk?", ["ingram-kettering"])),
        (at(6, 15, 10, 22), ("please welcome Ingram Kettering", ["ingram-kettering"]))])
    print("arrived", visit["arrived_at"], "early", record["early_min"], "hallway lines", len(hallway))
    assert record["early_min"] == 0 and not hallway


def test_a_real_chairs_welcome_before_and_after_the_start():
    record, visit, hallway = hall_run([(at(6, 15, 6, 2), ("please welcome Ingram Kettering", ["ingram-kettering"]))])
    assert record["early_min"] == 4                                            # before: early
    for old in fa.folder().glob("*.json"):
        old.unlink()
    record, visit, hallway = hall_run([(at(6, 15, 10, 22), ("Please join me in welcoming Ingram Kettering.",
                                                           ["ingram-kettering"]))])
    assert record["early_min"] == 0 and not hallway and visit["arrived_at"] >= "2026-12-06T15:10"


@pytest.mark.parametrize("words", [
    "please welcome Ingram Kettering", "Please join me in welcoming Ingram Kettering.",
    "our next speaker, Ingram Kettering",
    "give it up for Ingram Kettering", "please welcome to the stage Ingram Kettering",
    "Welcome to the stage, Ingram Kettering.", "Please give a warm welcome to Ingram Kettering.",
    "Let's welcome our next speaker, Ingram Kettering"])
def test_a_real_chairs_welcome_before_the_start_is_early(words):
    """The Merge Captain's round 3 on 2a6fcea: "to the stage" and "a warm welcome to" may come between."""
    record, visit, hallway = hall_run([(at(6, 15, 6, 2), (words, ["ingram-kettering"]))])
    assert record["early_min"] == 4
