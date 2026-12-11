"""(w13) Under the Chatham House rule no model reads who spoke. A line heard in a Chatham House span (W15 Rules', read
through `talks.session_rules`), or in a talk whose attended record is under the rule as the pages read it, reaches the
room's listener, the gate's models, the digest and the night cards with no speaker and no note about a voice; when the
rules cannot be read, no line does. The transcript and his own screens keep who spoke: he is in the room."""
import asyncio
import datetime as dt
import json
import threading
import time
import types

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, DECIDE, USAGE, Script
from test_w13_diarize import PEOPLE, START, Heard, next_of
from test_w13_gate import TALK as GATE_TALK
from test_w13_gate import Rig

from familiar import attended as fa
from familiar import digest, engines, night, server, speakers
from familiar import listener as flistener
from familiar import talks as ft
from familiar.protocol import pack_frame
from hearth import canon as hcanon

DAY = "2026-12-05"
SID = "20261205-100000-abcdef"


def at(minute: int, second: int = 0) -> str:
    return f"{DAY}T10:{minute:02d}:{second:02d}.000-08:00"


def epoch(minute: int) -> float:
    return dt.datetime.fromisoformat(at(minute)).timestamp()


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "home"


@pytest.fixture
def rules(monkeypatch):
    """W15 Rules present, its reading of every session folder given here; "chatham": None is a reading that failed."""
    said = {"chatham": [], "asked": 0}

    def session_rules(folder):
        said["asked"] += 1
        return None if said["chatham"] is None else ([], list(said["chatham"]))
    monkeypatch.setattr(ft, "frules", object())
    monkeypatch.setattr(ft, "session_rules", session_rules)
    return said


def session(home, rows=None, events=None, realm="personal"):
    """A session of one hour from 10:00: Marlow Prentice (s2) gives his name at 10:01 and speaks at 10:02, 10:20, 10:40;
    Atin answers at 10:21."""
    d = home / realm / "sessions" / DAY / SID
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({
        "session_id": SID, "realm": realm, "agent": "gregorovich", "canon": "private", "mode": "talk",
        "input": "phone", "sample_rate": 16000, "started_at": at(0), "stopped_at": f"{DAY}T11:00:00-08:00"}))

    def row(n, minute, text, voice, name):
        return {"type": "transcript", "id": f"t{n}", "text": text, "audio_start": minute * 60.0 - 4,
                "audio_end": minute * 60.0, "final": True, "emitted_at": at(minute),
                **({"speaker": voice, "speaker_name": name} if voice else {})}
    rows = rows or [row(1, 1, "Hi everyone, I'm Marlow Prentice.", "s2", "Marlow Prentice"),
                    row(2, 2, "Our lab's result is not public yet.", "s2", "Marlow Prentice"),
                    row(3, 20, "So that is the open question.", "s2", "Marlow Prentice"),
                    row(4, 21, "Thank you for that.", "atin", "Atin"),
                    row(5, 40, "See you all at lunch.", "s2", "Marlow Prentice"),
                    row(6, 41, "Someone coughs.", None, None)]
    events = events if events is not None else [
        {"type": "event", "id": "e1", "kind": "speakers", "at": at(1), "why": "introduced", "speaker": "s2",
         "person": "marlow-prentice", "names": {"s2": "Marlow Prentice", "atin": "Atin"}, "lines": {}}]
    (d / "transcript.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return d


def named(rows: list[str]) -> list[str]:
    """Which of the digest's lines say who spoke."""
    return [r.split("] ", 1)[1] for r in rows if "Marlow Prentice: " in r or "Atin: " in r or "Speaker" in r]


ALL = ["Marlow Prentice: Hi everyone, I'm Marlow Prentice.", "Marlow Prentice: Our lab's result is not public yet.",
       "Marlow Prentice: So that is the open question.", "Atin: Thank you for that.",
       "Marlow Prentice: See you all at lunch."]


# --- the digest ------------------------------------------------------------------------------------------------------

def test_a_line_heard_in_a_chatham_span_reaches_the_digest_with_no_speaker(home, rules):
    d = session(home)
    assert named(digest.session_rows(d)) == ALL                           # no span: every told line says who
    rules["chatham"] = [(epoch(0), epoch(30))]                            # the first half hour is under the rule
    rows = digest.session_rows(d)
    assert named(rows) == ["Marlow Prentice: See you all at lunch."]        # only what was heard after it
    assert "[10:02:00] Our lab's result is not public yet." in rows       # the words stay, with no one's name
    assert "[10:21:00] Thank you for that." in rows                       # his own too: no line in it says who
    rules["chatham"] = [(epoch(30), None)]                                # a span still open covers all that follows
    assert named(digest.session_rows(d)) == ALL[:4]
    rules["chatham"] = [(0.0, None)]                                      # a span W15 could not time: all of it
    assert named(digest.session_rows(d)) == []


def test_a_line_that_only_begins_or_ends_in_a_span_has_no_speaker_either(home, rules):
    d = session(home)
    rules["chatham"] = [(epoch(2) - 2, epoch(2) - 1)]                     # a second inside the 10:02 line
    assert ALL[1] not in named(digest.session_rows(d)) and len(named(digest.session_rows(d))) == 4
    rules["chatham"] = [(epoch(2) - 0.5, epoch(3))]                       # it begins on the line's last word
    assert ALL[1] not in named(digest.session_rows(d))
    rules["chatham"] = [(epoch(1) + 30, epoch(2) - 3.5)]                  # it ends on the line's first
    assert ALL[1] not in named(digest.session_rows(d))
    rules["chatham"] = [(epoch(2) + 1, epoch(3))]                         # a second after: not in it
    assert named(digest.session_rows(d)) == ALL


def test_rules_that_cannot_be_read_name_no_one_and_a_session_with_no_voices_never_asks(home, rules):
    d = session(home)
    rules["chatham"] = None                                               # W15 Rules failed: not known
    assert named(digest.session_rows(d)) == []
    plain = [{"type": "transcript", "id": "t1", "text": "No voice was told.", "audio_start": 0.0, "audio_end": 2.0,
              "final": True, "emitted_at": at(1)}]
    (d / "transcript.jsonl").write_text(json.dumps(plain[0]) + "\n")
    (d / "events.jsonl").write_text("")
    asked = rules["asked"]
    assert digest.session_rows(d) == ["[10:01:00] No voice was told."]
    assert rules["asked"] == asked                                        # voices off: read as on main, no rules read


def test_a_line_that_cannot_be_timed_has_no_speaker_once_any_span_is_known(home, rules):
    d = session(home)
    rows = [json.loads(x) for x in (d / "transcript.jsonl").read_text().splitlines()]
    rows[4]["audio_end"] = float("nan")                                   # "See you all at lunch."
    (d / "transcript.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert ALL[4] in named(digest.session_rows(d))                        # no span anywhere: nothing to hide
    rules["chatham"] = [(epoch(0), epoch(1))]
    assert named(digest.session_rows(d)) == ALL[1:4]                      # the 10:01 line, and the one with no time


def record(home, chatham="unset", session_id=SID, start=15, end=30, arrived=14, left=31):
    rec = {"id": "2026-12-05-1015-stage-1", "talk": {"starts_at": at(start), "ends_at": at(end), "stage": "Stage 1"},
           "visits": [{"id": "v1", "session": session_id, "arrived_at": at(arrived),
                       "left_at": at(left) if left else None}],
           "lines": [], **({} if chatham == "unset" else {"chatham": chatham})}
    return fa.save(rec, home)


def test_a_talk_whose_record_is_under_the_rule_names_no_one_as_the_pages_read_it(home):
    """No W15 Rules at all: the attended record's own `chatham` decides, and anything but false is the rule."""
    d = session(home)
    record(home, chatham=False)
    assert named(digest.session_rows(d)) == ALL                           # explicitly not: named
    for value in (True, "unset", None, "yes"):
        record(home, chatham=value)
        assert named(digest.session_rows(d)) == [ALL[0], ALL[1], ALL[4]], value   # 10:20 and 10:21 are in the talk
    assert fa.chatham_talks(SID, home) == [(epoch(14), epoch(31))]        # from his arrival to his leaving
    record(home, chatham=True, left=None)                                 # still in it: no end yet
    assert fa.chatham_talks(SID, home) == [(epoch(14), None)]
    assert named(digest.session_rows(d)) == ALL[:2]
    record(home, chatham=True, session_id="another-session")              # another session's talk says nothing here
    assert named(digest.session_rows(d)) == ALL


def test_a_record_of_the_session_that_cannot_be_read_covers_all_of_it(home):
    d = session(home)
    path = record(home, chatham=False)
    path.write_text(path.read_text()[:-40])                               # cut short: not a record, and it names us
    assert fa.load(path) is None and fa.chatham_talks(SID, home) == [(0.0, None)]
    assert named(digest.session_rows(d)) == []
    path.write_text('{"visits": [{"session": "another-session"}')        # unreadable, and not about this session
    assert named(digest.session_rows(d)) == ALL


def test_a_record_is_read_again_only_when_its_file_changed(home, monkeypatch):
    record(home, chatham=True)
    seen: dict = {}
    assert fa.chatham_talks(SID, home, only=["2026-12-05-1015-stage-1", "not-written-yet"], seen=seen)
    monkeypatch.setattr(fa, "load", lambda path: pytest.fail("read again with no change"))
    assert fa.chatham_talks(SID, home, only=["2026-12-05-1015-stage-1"], seen=seen) == [(epoch(14), epoch(31))]


def test_a_company_session_reads_no_record_of_his(home, monkeypatch):
    d = session(home, realm="company")
    monkeypatch.setattr(fa, "chatham_talks", lambda *a, **k: pytest.fail("a company digest read his records"))
    assert named(digest.session_rows(d)) == ALL


# --- the night cards -------------------------------------------------------------------------------------------------

def test_the_night_cards_read_a_chatham_talk_with_no_speaker(home, rules, tmp_path):
    """Night gives the digest's renderer a day's view of each session. The view keeps neither the whole session's
    events nor its clock, so who spoke is settled from the session itself and the view carries the outcome."""
    d = session(home)
    rules["chatham"] = [(epoch(0), epoch(30))]
    into = tmp_path / "views"
    into.mkdir()
    views = night._day_view(DAY, into)
    assert [v.name for v in views] == [d.name]
    rules["chatham"] = []                                                 # whatever the view's own events would say
    rows = digest.session_rows(views[0])
    assert named(rows) == ["Marlow Prentice: See you all at lunch."]
    kept = [json.loads(x) for x in (views[0] / "transcript.jsonl").read_text().splitlines()]
    assert [("speaker" in r, "speaker_name" in r) for r in kept] == [(False, False)] * 4 + [(True, True),
                                                                                             (False, False)]
    assert "speakers" not in {e.get("kind") for e in map(json.loads, (views[0] / "events.jsonl").read_text()
                                                         .splitlines())}
    block = digest.sessions_block(views)
    assert "Marlow Prentice: See you all at lunch." in block and "Marlow Prentice: Our lab" not in block


def test_a_transcript_row_that_is_no_object_costs_no_night_card(home, rules, tmp_path):
    """Night's own reader skips a line of the transcript that is JSON but no object; the reading of who spoke does
    not, and it must not cost the day its view: the session is read with no one named."""
    d = session(home)
    with open(d / "transcript.jsonl", "a") as f:
        f.write("1\n")
    into = tmp_path / "views"
    into.mkdir()
    views = night._day_view(DAY, into)
    assert [v.name for v in views] == [d.name]
    assert named(digest.session_rows(views[0])) == []


def test_a_session_with_no_clock_names_no_one_once_any_span_is_known(home, rules):
    """When a line was heard is read from the session's clock. With none (its start unreadable), a line would be
    placed by when it was emitted, after the span it was heard in: no one is named instead."""
    d = session(home)
    meta = json.loads((d / "session.json").read_text())
    (d / "session.json").write_text(json.dumps({k: v for k, v in meta.items() if k != "started_at"}))
    assert named(digest.session_rows(d)) == ALL                           # no span: nothing to place
    rules["chatham"] = [(epoch(50), epoch(55))]                           # a span no line was heard in
    assert named(digest.session_rows(d)) == []


def test_a_session_begun_offline_places_a_line_where_the_phone_recorded_it(home, rules):
    """Start pressed with no network: the phone records, and the server first knows of the session when it connects
    (`started_at`), 45 minutes after the phone's own Start (`began_at`). The session's clock places that audio 45
    minutes late, after a talk under the rule that it was recorded in. A line counts from where the phone's Start
    places it."""
    d = session(home)
    meta = json.loads((d / "session.json").read_text())
    (d / "session.json").write_text(json.dumps(meta | {"began_at": f"{DAY}T09:15:00.000-08:00"}))
    assert ft.began_early(meta | {"began_at": f"{DAY}T09:15:00.000-08:00"}) == pytest.approx(2700.0, abs=0.01)
    assert ft.began_early(meta) == 0.0 and ft.began_early(meta | {"began_at": at(5)}) == 0.0
    rules["chatham"] = [(epoch(0) - 3000, epoch(0) - 1800)]               # a talk from 9:10 to 9:30
    # the lines 1 and 2 minutes into the audio were recorded at 9:16 and 9:17; the one 20 minutes in, at 9:35
    assert named(digest.session_rows(d)) == ALL[2:]
    clock = digest.fcapture.CaptureClock.of_session(d)
    row = {"audio_start": 56.0, "audio_end": 60.0, "emitted_at": at(1)}
    for watched in (False, True):                                         # live: with talks and with none
        room = types.SimpleNamespace(heard_clock=lambda w=watched: (clock, w), meta=meta)
        assert server.Live.in_nameless(room, rules["chatham"], row) is False   # the server's clock alone
        room.meta = meta | {"began_at": f"{DAY}T09:15:00.000-08:00"}
        assert server.Live.in_nameless(room, rules["chatham"], row) is True


# --- live: the room's listener and the gate's models -----------------------------------------------------------------

TURNS = [
    {"start": 0.0, "end": 0.4, "text": "So the phone listens.", "voice": "atin", "voice_name": "Atin"},
    {"start": 0.4, "end": 0.8, "text": "Good to meet you all.", "voice": "s2", "voice_name": "Speaker 2"},
    {"start": 0.8, "end": 1.2, "text": "I'm Mara Quillfeather.", "voice": "s2", "voice_name": "Speaker 2"},
    {"start": 1.2, "end": 1.6, "text": "This talk is under the Chatham House rule.", "voice": "s2",
     "voice_name": "Speaker 2"},
    {"start": 1.6, "end": 2.0, "text": "Our result is not public yet.", "voice": "s2", "voice_name": "Speaker 2"},
]


class Told(Heard):
    """A listener that keeps what it is handed, what it is told to hold without a name, and in what order it was
    asked: each tick, each unname, each reaction (with what it is about)."""

    unnamed: list = []
    order: list = []

    async def tick(self, now):
        Told.order.append("tick")
        return []

    def unname(self, lines):
        Told.unnamed.append(list(lines))
        Told.order.append("unname")

    async def react(self, target, verdict, via, now, about=None):
        Told.order.append(("react", about))
        return []


def live(tmp_path, monkeypatch, steps, started=None, before=0.0, quiet=0.0):
    """The scripted talk through a real server; `steps`: (seconds of audio to send, the line to wait for, what to do
    once it is out). `started` runs once the session has begun, the audio waits `before` seconds, and the room is
    `quiet` that long before the stop. Returns every message the phone saw."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": TURNS}))
    Heard.lines, Told.unnamed, Told.order = [], [], []

    async def scenario() -> list[dict]:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Told)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await next_of(ws, "started", seen)
            if started is not None:
                started()
            await asyncio.sleep(before)
            sent = 0
            for seconds, line, then in steps:
                await ws.send_bytes(pack_frame(sent, b"\0\0" * int(seconds * 16000)))
                sent += int(seconds * 16000)
                await next_of(ws, "transcript", seen, id=line)
                await asyncio.sleep(0.2)
                then()
            await asyncio.sleep(quiet)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen
    return asyncio.run(scenario())


def fed() -> list[tuple]:
    return [(h.get("text"), h.get("speaker_name"), tuple(h.get("voices") or ())) for h in Heard.lines]


NOTE = "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)"


def test_with_no_span_the_models_read_who_spoke_as_before(tmp_path, monkeypatch, rules):
    live(tmp_path, monkeypatch, [(2.2, "t5", lambda: None)])
    assert fed() == [("So the phone listens.", "Atin", ()), ("Good to meet you all.", "Speaker 2", ()),
                     ("I'm Mara Quillfeather.", "Mara Quillfeather", (NOTE,)),
                     ("This talk is under the Chatham House rule.", "Mara Quillfeather", ()),
                     ("Our result is not public yet.", "Mara Quillfeather", ())]
    assert Told.unnamed == []


def test_a_line_heard_in_a_span_goes_to_the_models_with_no_speaker_and_the_phone_keeps_it(tmp_path, monkeypatch,
                                                                                         rules):
    rules["chatham"] = [(0.0, None)]
    seen = live(tmp_path, monkeypatch, [(2.2, "t5", lambda: None)])
    assert fed() == [(t["text"], None, ()) for t in TURNS]                # no name, and no note about a voice
    assert all("speaker" not in h and "voices" not in h for h in Heard.lines)
    phone = [(m["id"], m.get("speaker_name")) for m in seen if m["type"] == "transcript"]
    assert phone == [("t1", "Atin"), ("t2", "Speaker 2"), ("t3", "Mara Quillfeather"), ("t4", "Mara Quillfeather"),
                     ("t5", "Mara Quillfeather")]                         # his own screen: he is in the room
    assert [m["why"] for m in seen if m.get("kind") == "speakers"] == ["introduced"]
    assert Told.unnamed == []                                             # nothing went out under a name


def test_rules_that_cannot_be_read_send_no_speaker_to_the_models(tmp_path, monkeypatch, rules):
    rules["chatham"] = None
    live(tmp_path, monkeypatch, [(2.2, "t5", lambda: None)])
    assert fed() == [(t["text"], None, ()) for t in TURNS]


def test_a_span_that_reaches_back_takes_the_names_out_of_what_the_listener_holds(tmp_path, monkeypatch, rules):
    """W15's span runs from the talk's start, and is known only once the rule is said: the lines before it went out
    under their speakers' names. From then on the listener holds them without, and the note about the voice goes."""
    def said() -> None:                                                   # W15's event, and its reading of it
        events = next((tmp_path / "home" / "personal" / "sessions").glob("*/*/events.jsonl"))
        with open(events, "a") as f:
            f.write(json.dumps({"type": "event", "id": "e9", "kind": "chatham", "at": "x"}) + "\n")
        rules["chatham"] = [(time.time() - 600, None)]
    live(tmp_path, monkeypatch, [(1.7, "t4", said), (0.5, "t5", lambda: None)])
    assert fed()[:4] == [("So the phone listens.", "Atin", ()), ("Good to meet you all.", "Speaker 2", ()),
                         ("I'm Mara Quillfeather.", "Mara Quillfeather", (NOTE,)),
                         ("This talk is under the Chatham House rule.", "Mara Quillfeather", ())]
    assert fed()[4] == ("Our result is not public yet.", None, ())
    assert len(Told.unnamed) == 1
    assert sorted(Told.unnamed[0]) == sorted([
        (0.0, "Atin: So the phone listens.", "So the phone listens."),
        (0.4, "Speaker 2: Good to meet you all.", "Good to meet you all."),
        (0.8, NOTE, ""),
        (0.8, "Mara Quillfeather: I'm Mara Quillfeather.", "I'm Mara Quillfeather."),
        (1.2, "Mara Quillfeather: This talk is under the Chatham House rule.",
         "This talk is under the Chatham House rule.")])


def test_a_span_known_while_the_room_is_quiet_reaches_the_listener_ahead_of_its_tick(tmp_path, monkeypatch, rules):
    """No talk cards and no attendance, so no talk ticker (a company session never has one): the listener's own
    ticker reads the spans, and queues the unname ahead of the tick it then queues. The rule is said, the room goes
    quiet, and the names are out with no further line to bring the news: at most the one tick already on its way
    comes between."""
    def said() -> None:
        events = next((tmp_path / "home" / "personal" / "sessions").glob("*/*/events.jsonl"))
        with open(events, "a") as f:
            f.write(json.dumps({"type": "event", "id": "e9", "kind": "chatham", "at": "x"}) + "\n")
        rules["chatham"] = [(time.time() - 600, None)]
        Told.order.append("said")
    live(tmp_path, monkeypatch, [(1.7, "t4", said)], quiet=2.5)
    assert len(Heard.lines) == 4 and len(Told.unnamed) == 1
    assert sorted(x[0] for x in Told.unnamed[0]) == [0.0, 0.4, 0.8, 0.8, 1.2]
    order = Told.order
    assert order[order.index("said"):order.index("unname")].count("tick") <= 1
    assert "tick" in order[order.index("unname"):]


def test_a_line_heard_in_a_span_and_emitted_after_it_has_no_speaker_in_a_session_with_no_talks(tmp_path,
                                                                                               monkeypatch, rules):
    """With no talks the session keeps no capture clock, and a line was timed by when it was emitted: one heard in
    the last seconds of a span and transcribed after it went out under its name. It is timed from the session's
    files now, from when it was heard to when it was emitted."""
    def started() -> None:                                                # the span ends 0.6 s into the audio
        rules["chatham"] = [(time.time() - 600, time.time() + 0.6)]
    live(tmp_path, monkeypatch, [(2.2, "t5", lambda: None)], started=started, before=1.5)
    assert fed()[:2] == [("So the phone listens.", None, ()), ("Good to meet you all.", None, ())]
    assert fed()[-1] == ("Our result is not public yet.", "Mara Quillfeather", ())    # heard after it: named


def engine(backend) -> flistener.Engine:
    return flistener.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private",
                            agent="gregorovich", config=DECIDE, backend=backend)


NOTE9 = "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)"


def test_the_real_listener_holds_a_line_not_yet_sent_without_its_speakers_name():
    """The engine itself: lines not yet sent lose the name, a note about a voice goes whole, a line that only
    begins the same stays, the conversation (which never held them) is kept, and a label that claims the line
    afterwards finds it under either form."""
    e = engine(Script("claude-haiku-5-5", []))
    e.messages = kept = [{"role": "user", "content": "<transcript>\n[00:05] Speaker 2: Good morning.\n</transcript>"},
                         {"role": "assistant", "content": "NOTHING"}]
    e.note(12.0, NOTE9)
    e.heard(12.0, 14.0, speakers.labeled("And it will not be.", "Mara Quillfeather"), 0.0)
    e.heard(12.0, 14.0, speakers.labeled("And it will not be. Truly.", "Mara Quillfeather"), 0.0)
    e.heard(15.0, 17.0, speakers.labeled("Thank you.", "Atin"), 0.0)
    e.heard(18.0, 19.0, speakers.labeled("How do I end a session?", "Atin"), 0.0)
    e.unname([(12.0, NOTE9, ""), (12.0, "Mara Quillfeather: And it will not be.", "And it will not be."),
              (18.0, "Atin: How do I end a session?", "How do I end a session?")])
    assert e.lines == [(12.0, "And it will not be."), (12.0, "Mara Quillfeather: And it will not be. Truly."),
                       (15.0, "Atin: Thank you."), (18.0, "How do I end a session?")]
    assert e.messages is kept
    e.forget([(12.0, "And it will not be."),                              # as the server keeps it by now,
              (18.0, "Atin: How do I end a session?")])                   # and as it was first fed
    assert e.lines == [(12.0, "Mara Quillfeather: And it will not be. Truly."), (15.0, "Atin: Thank you.")]
    e.unname([(15.0, "Atin: Thank you.", "Thank you.")])                  # a request that fails is requeued without
    assert flistener._plain([(15.0, "Atin: Thank you."), (16.0, "Atin: Thank you.")], e.unnamed) == [
        (15.0, "Thank you."), (16.0, "Atin: Thank you.")]


def test_a_name_already_in_the_conversation_drops_the_conversation_whole():
    """A line sent under a name stands in the conversation, and so may the name in what the model wrote after
    reading it (its reply, its thinking), which no rewriting of lines reaches. The conversation is dropped: no later
    request carries the name anywhere."""
    backend = Script("claude-haiku-5-5", [])
    e = engine(backend)
    e.messages = [{"role": "user", "content": [{"type": "text", "text":
                   f"<transcript>\n[00:09] {NOTE9}\n[00:09] Mara Quillfeather: Our result is not public yet.\n"
                   "</transcript>"}]},
                  {"role": "assistant", "content": [
                      {"type": "thinking", "thinking": "Mara Quillfeather says the result is embargoed.",
                       "signature": "sig"},
                      {"type": "text", "text": "NOTHING"}]}]
    e.heard(15.0, 17.0, "Thank you.", 0.0)
    e.unname([(1.0, "Mara Quillfeather: Something never sent.", "Something never sent.")])
    assert len(e.messages) == 2                                           # nothing it holds changed: kept
    e.unname([(9.0, NOTE9, ""), (9.0, "Mara Quillfeather: Our result is not public yet.",
                                 "Our result is not public yet.")])
    assert e.messages == []

    async def go() -> None:
        e.speech = 999.0
        await e.poll(1000.0)
    asyncio.run(go())
    assert backend.requests and "Quillfeather" not in json.dumps(backend.requests[-1]["messages"])


class Held:
    """A backend whose first call waits to be let go, then answers as told; later calls answer NOTHING."""

    model, guarded = "claude-haiku-5-5", False

    def __init__(self, first: flistener.Answer | str):
        self.go, self.first, self.requests = threading.Event(), first, []

    def call(self, request):
        self.requests.append(json.dumps(request))
        text = "NOTHING"
        if len(self.requests) == 1:
            self.go.wait(5)
            if isinstance(self.first, flistener.Answer):
                return self.first
            text = self.first
        return flistener.Answer(True, text=text, content=[{"type": "text", "text": text}], usage=dict(USAGE))


def under_way(first, then, before=()) -> tuple[flistener.Engine, Held]:
    """A request under way that carries `Mara Quillfeather: How do I end a session?` (heard at 0:09); `then` runs
    on the engine while the model has it, and the model then answers `first`."""
    backend = Held(first)
    e = engine(backend)
    e.messages = list(before)
    e.heard(9.0, 11.0, "Mara Quillfeather: How do I end a session?", 0.0)

    async def go() -> None:
        task = asyncio.ensure_future(e._request("pause", 100.0, 1))
        await asyncio.sleep(0.1)
        then(e)
        backend.go.set()
        await task
    asyncio.run(go())
    return e, backend


CLAIM = (9.0, "Mara Quillfeather: How do I end a session?")
UNNAME = (9.0, "Mara Quillfeather: How do I end a session?", "How do I end a session?")
SAYS_HER_NAME = "CARD\nMara Quillfeather is asking how sessions end."
EARLIER = [{"role": "user", "content": "<transcript>\n[00:02] Good morning.\n</transcript>"},
           {"role": "assistant", "content": "NOTHING"}]


def test_a_request_under_way_that_read_the_name_leaves_nothing_of_itself_in_the_conversation():
    """The span becomes known while a request carrying the named line is with the model: its reply may say the
    name, so neither its turn nor its reply joins the conversation, which stays as it stood."""
    e, _ = under_way(SAYS_HER_NAME, lambda e: None, EARLIER)
    assert "Mara Quillfeather" in json.dumps(e.messages) and len(e.messages) == 4   # as before, with no span
    e, backend = under_way(SAYS_HER_NAME, lambda e: e.unname([UNNAME]), EARLIER)
    assert e.messages == EARLIER and e.tainted is False
    e.heard(20.0, 21.0, "Thank you.", 0.0)

    async def go() -> None:
        e.speech = 999.0
        await e.poll(1000.0)
    asyncio.run(go())
    assert "Quillfeather" not in backend.requests[-1] and len(e.messages) == 4   # the next one keeps its turn


def test_a_request_under_way_makes_its_further_calls_with_the_lines_unnamed():
    e = engine(Script("claude-haiku-5-5", []))
    turn = [{"role": "user", "content": "<transcript>\n[00:09] Mara Quillfeather: How do I end a session?\n"
                                        "</transcript>"}]
    assert "Mara Quillfeather" in json.dumps(e._build(turn, DECIDE, "decide")["messages"])
    e.unname([UNNAME])                                                    # while it is under way
    assert e.tainted
    built = json.dumps(e._build(turn, DECIDE, "decide")["messages"])
    assert "Quillfeather" not in built and "[00:09] How do I end a session?" in built


def test_words_his_label_claimed_stay_out_when_their_speakers_name_is_taken_back_after():
    """`App question.` claims the line the room heard before it, and in the same breath a span is found to reach
    back over it: the claim comes first, under the name the line was fed with, then the unname. The claim then
    holds for the line's words alone too, so a request that carried it and failed requeues without it: his words to
    the app never go back to a model as plain words."""
    def both(e) -> None:
        e.forget([CLAIM])
        e.unname([UNNAME])
    failed = flistener.Answer(False, reason="network", status=503)
    e, backend = under_way(failed, both)
    assert e.lines == []                                                  # requeued without it
    assert (9.0, "How do I end a session?") in e.forgotten                # claimed as its words alone, too

    async def go() -> None:
        e.retry_at, e.speech = 0, 999.0
        e.heard(20.0, 21.0, "Thank you.", 0.0)
        await e.poll(1000.0)
    asyncio.run(go())
    assert len(backend.requests) == 2 and "How do I end a session?" not in backend.requests[-1]
    # the other order, the claim still under the name: the unname first, with the request under way
    e, _ = under_way(failed, lambda e: (e.unname([UNNAME]), e.forget([CLAIM])))
    assert e.lines == [] and (9.0, "How do I end a session?") in e.forgotten
    # and at rest, in either order: the line as the conversation holds it
    for first in (lambda e: e.forget([CLAIM]), lambda e: e.unname([UNNAME])):
        e = engine(Script("claude-haiku-5-5", []))
        e.messages = [{"role": "user", "content": "<transcript>\n[00:09] Mara Quillfeather: How do I end a session?"
                                                  "\n</transcript>"}, {"role": "assistant", "content": "NOTHING"}]
        e.heard(9.0, 11.0, CLAIM[1], 0.0)
        first(e)
        e.forget([CLAIM])
        e.unname([UNNAME])
        assert e.lines == [] and "How do I end a session?" not in json.dumps(e.messages)


def test_a_request_the_model_rejects_after_its_conversation_was_dropped_still_requeues_its_lines():
    """A request that carried a conversation and comes back 400 is asked again at once in a fresh one. An unname
    may have dropped the conversation while it ran: it is still a request that carried one, so its lines are not
    dropped as a first request's are, and they go back without the name."""
    rejected = flistener.Answer(False, reason="error: too long", status=400)
    e, _ = under_way(rejected, lambda e: None, EARLIER)
    assert e.lines == [CLAIM] and e.messages == []                        # as before, with no span
    e, _ = under_way(rejected, lambda e: e.unname([UNNAME, (2.0, "Good morning.", "Good morning!")]), EARLIER)
    assert e.lines == [(9.0, "How do I end a session?")] and e.messages == []
    e, _ = under_way(rejected, lambda e: None)                            # a first request: dropped, as before
    assert e.lines == []


CARD_SAYS = "Mara Quillfeather says her lab's result is not public yet."


def test_his_reaction_to_a_card_no_longer_quotes_it_once_names_are_taken_back():
    """A card the model wrote from a named line may say the name, and his reaction to a card quotes its text into
    the next request. Reactions not yet sent lose the quote at the unname, and so does one a failed request
    requeues; the reaction itself still goes."""
    e = engine(Script("claude-haiku-5-5", []))
    e.react("c1", "dismissed", about={"kind": "fact", "text": CARD_SAYS})
    assert "Mara Quillfeather" in e.reacts[0]
    e.unname([UNNAME])
    assert e.reacts == ['<atin_reacted id="c1" kind="fact" verdict="dismissed"/>']
    e.react("c2", "like", about={"kind": "fact", "text": "The result is embargoed."})   # the server sends no quote
    assert "embargoed" in e.reacts[1]                                                   # for an older card: its part

    def with_reaction(then):
        backend = Held(flistener.Answer(False, reason="network", status=503))
        e = engine(backend)
        e.heard(9.0, 11.0, CLAIM[1], 0.0)
        e.react("c1", "like", about={"kind": "fact", "text": CARD_SAYS})

        async def go() -> None:
            task = asyncio.ensure_future(e._request("pause", 100.0, 1))
            await asyncio.sleep(0.1)
            then(e)
            backend.go.set()
            await task
        asyncio.run(go())
        return e
    assert "Mara Quillfeather" in with_reaction(lambda e: None).reacts[0]
    requeued = with_reaction(lambda e: e.unname([UNNAME])).reacts
    assert len(requeued) == 1 and "Quillfeather" not in requeued[0] and 'id="c1"' in requeued[0]


class Carded(Told):
    """A listener that shows a card naming the speaker when she gives her name."""

    async def heard(self, line, now):
        await super().heard(line, now)
        if line.get("text") == "I'm Mara Quillfeather.":
            return [engines.Reply(None, card={"kind": "fact", "text": CARD_SAYS})]
        return []


def test_the_server_stops_quoting_cards_written_before_names_were_taken_back(tmp_path, monkeypatch, rules):
    """The same through the server, which is where a reaction's quote is made: he rates the card before the rule
    is said (quoted), the span reaches back, and he rates it again (no quote)."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": TURNS}))
    Heard.lines, Told.unnamed, Told.order = [], [], []

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Carded)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await next_of(ws, "started", seen)
            await ws.send_bytes(pack_frame(0, b"\0\0" * int(1.7 * 16000)))
            await next_of(ws, "transcript", seen, id="t4")
            card = next((m for m in seen if m["type"] == "card" and m.get("text") == CARD_SAYS), None) \
                or await next_of(ws, "card", seen, text=CARD_SAYS)
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "like"})
            await asyncio.sleep(0.3)
            events = next((tmp_path / "home" / "personal" / "sessions").glob("*/*/events.jsonl"))
            with open(events, "a") as f:
                f.write(json.dumps({"type": "event", "id": "e9", "kind": "chatham", "at": "x"}) + "\n")
            rules["chatham"] = [(time.time() - 600, None)]
            await asyncio.sleep(1.6)                                      # the ticker reads the span
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "dislike"})
            await asyncio.sleep(0.3)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
    asyncio.run(scenario())
    reacted = [x[1] for x in Told.order if isinstance(x, tuple)]
    assert reacted == [{"kind": "fact", "text": CARD_SAYS}, {"kind": "fact"}], reacted
    assert Told.order.index("unname") < Told.order.index(("react", {"kind": "fact"}))


def test_a_line_with_no_time_never_stops_the_listener():
    """An untimed line (a start that is no number) cannot be placed in what the listener holds: it is left out of an
    unname and of a claim, and neither fails for it then or after."""
    e = engine(Script("claude-haiku-5-5", []))
    e.messages = list(EARLIER)
    e.unname([(float("nan"), NOTE9, ""), (float("inf"), "Mara Quillfeather: x", "x")])
    e.forget([(float("nan"), "x")])
    assert e.unnamed == [] and e.forgotten == []
    e.forget([(2.0, "Good morning.")])
    assert flistener.FORGOTTEN in json.dumps(e.messages)


def test_a_line_fed_twice_keeps_the_notes_of_both_feeds():
    """A line taken as his (`My day.`) sends its notes about voices alone; given back, it is fed whole. What the
    room remembers of it for a span that reaches back holds both, so the note goes too."""
    kept = types.SimpleNamespace(named_fed={}, names_now=lambda: [], in_nameless=lambda spans, row: False)
    msg = {"id": "t7", "text": "My day.", "audio_start": 30.0, "audio_end": 31.0, "emitted_at": at(1)}
    server.Live.without_names(kept, msg, server.voice_notes(30.0, [NOTE9]))
    assert kept.named_fed["t7"][1:] == ("", "", (NOTE9,))
    server.Live.without_names(kept, msg, {"final": True, "text": "My day.", "speaker": "s2",
                                          "speaker_name": "Mara Quillfeather"})
    assert kept.named_fed["t7"][1:] == ("Mara Quillfeather: My day.", "My day.", (NOTE9,))


def test_the_gated_listener_takes_the_names_out_for_its_shadow_too():
    rig = Rig("jev")
    listener = rig.listener
    listener.set_mode("talk")
    told = []

    async def go() -> None:
        for start, end, text in GATE_TALK[:3]:
            await listener.heard({"text": text, "audio_start": start, "audio_end": end, "final": True,
                                  "speaker": "s2", "speaker_name": "Mara Quillfeather"}, end)
            told.append((start, speakers.labeled(text, "Mara Quillfeather"), text))
        listener.unname(told)
        await listener.settle()
        await listener.finish()

    asyncio.run(go())
    engines_ = [e for e in (rig.engine, listener.shadow, *listener.retired) if e is not None]
    assert len(engines_) >= 2 and all(len(e.unnamed) == 3 for e in engines_)   # the deciding model and its shadow
    held = [text for e in engines_ for _, text in e.lines]
    kept = json.dumps([e.messages for e in engines_])
    assert "Mara Quillfeather: " not in json.dumps(held) and "Mara Quillfeather: " not in kept
