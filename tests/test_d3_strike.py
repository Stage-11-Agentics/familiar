"""(d3) Strike the last minute: the ask, the span, and what each file of the session loses (familiar.strike). Every
line is made up."""
import datetime as dt
import json
import os
import threading
import time
from pathlib import Path

import pytest

from familiar import store
from familiar import strike as s

T0 = dt.datetime(2026, 12, 6, 13, 0, 0).astimezone()


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


@pytest.mark.parametrize("text,seconds", [
    ("Hey Familiar, delete that.", 60.0),
    ("Hey familiar delete that", 60.0),
    ("Familiar, strike the last minute.", 60.0),
    ("Delete that, Familiar.", 60.0),
    ("Okay hey Phosphor, cut that from the record please.", 60.0),
    ("Hey GregorOvich, can you please delete the last two minutes?", 120.0),
    ("Could you, Phosphor, go ahead and erase the last 45 seconds of the recording.", 45.0),
    ("So I wonder, Gregorovitch, whether you could scrub the last 50 seconds from the record.", 50.0),
    ("Hey Familiar, erase the last 90 seconds.", 90.0),
])
def test_an_ask_said_to_an_agent_by_name_is_heard(text, seconds):
    assert s.spoken(text) == s.Ask(seconds, "spoken")


@pytest.mark.parametrize("text", [
    "I said hey Familiar, delete that.",
    "We should delete that slide, Familiar.",
    "Hey Familiar, delete that slide.",
    "Familiar, don't delete the last minute.",
    "You can delete that later.",
    "Delete the last minute.",                            # no agent named: the room's words
    "Hey Familiar, how do I delete that?",
    "I'm familiar with it, delete that.",
    "Hey Gregorovich, what do you think?",
    "She said Familiar can delete the last minute.",
    "And then she goes, Familiar, delete the last minute.",
    "Hey Familiar, how do I delete the last minute?",              # (Merge, train 91, item 2) a question
    "Phosphor, is there a way to erase the last 30 seconds?",
    "Can I delete the last two minutes, Familiar, or only you?",
])
def test_talk_about_deleting_is_no_ask(text):
    assert s.spoken(text) is None


def test_a_typed_ask_is_the_whole_line():
    assert s.typed("delete that") == s.Ask(60.0, "typed")
    assert s.typed("Please strike the last 2 minutes.") == s.Ask(120.0, "typed")
    assert s.typed("can you delete that?") == s.Ask(60.0, "typed")
    assert s.typed("delete that and tell me about the orchard") is None
    assert s.typed("delete") is None
    assert s.typed("erase the last ten minutes").taken == s.MAX_S


def test_the_span_reaches_back_and_takes_a_line_it_cuts_whole():
    lines = [{"audio_start": 10.0, "audio_end": 20.0}, {"audio_start": 30.0, "audio_end": 41.0}]
    assert s.span(lines, 95.0, 97.5, 60.0) == (30.0, 97.5)    # 35 s falls inside the second line
    assert s.span(lines, 50.0, 52.0, 60.0) == (0.0, 52.0)
    assert s.within([(30.0, 97.5)], 97.0, 99.0) and not s.within([(30.0, 97.5)], 97.5, 99.0)


def test_audio_is_silenced_in_place_and_late_audio_too(tmp_path: Path):
    path = tmp_path / "audio.pcm"
    path.write_bytes(b"\x01\x02" * 16000 * 4)                 # 4 s
    assert s.zero_audio(path, 1.0, 2.5) == 1.5
    data = path.read_bytes()
    assert len(data) == 16000 * 4 * 2
    assert data[:32000] == b"\x01\x02" * 16000 and data[32000:80000] == bytes(48000)
    assert data[80000:80002] == b"\x01\x02"
    late = b"\x05\x06" * 16000                               # one second from sample 16000 (1.0 s)
    out = s.zero_new(late, 16000, [(1.5, 2.5)])
    assert out[:16000] == b"\x05\x06" * 8000 and out[16000:] == bytes(16000)
    assert s.zero_new(late, 16000, [(5.0, 6.0)]) is late


def test_it_began_when_its_first_audio_came_however_fast_it_came():
    arrivals = [(1000.0, 8000), (1000.1, 16000), (1000.2, 24000), (1050.0, 32000)]
    assert s.began(arrivals, 1.2, 16000, 2.0, []).timestamp() == 1000.2
    assert s.began(arrivals, 0.0, 16000, 2.0, []).timestamp() == 0.0     # from the first second: all of it
    now = T0 + dt.timedelta(seconds=100)
    lines = [{"audio_start": 50.0, "audio_end": 60.0, "emitted_at": at(55.0)}]
    assert s.began([(9.0, 990_000)], 40.0, 16000, 100.0, lines, now) == T0 + dt.timedelta(seconds=35)


def test_it_ended_when_audio_past_its_end_first_came():
    # (Astra on 69f400eb, item 4) a line typed before that was typed inside the span; one after it, after the span
    arrivals = [(1000.0, 8000), (1000.1, 16000), (1000.2, 24000), (1050.0, 32000)]
    now = T0 + dt.timedelta(seconds=100)
    assert s.ended(arrivals, 1.2, 16000, 2.0, now).timestamp() == 1000.2
    assert s.ended(arrivals, 1.5, 16000, 2.0, now).timestamp() == 1050.0
    assert s.ended(arrivals, 2.0, 16000, 2.0, now) == now                # nothing recorded since: all typed so far
    assert s.ended([(9.0, 990_000)], 40.0, 16000, 100.0, now) == T0 + dt.timedelta(seconds=40)   # not kept


def test_a_line_he_typed_after_the_span_stays(tmp_path: Path):
    # (Astra on 69f400eb, item 4) an offer of 44 to 60 s tapped later: his question typed at 75 s is not in it
    write(tmp_path, "events.jsonl", [
        {"type": "event", "id": "e1", "kind": "say", "at": at(3), "text": "ferry?"},
        {"type": "event", "id": "e2", "kind": "say", "at": at(52), "text": "the lamp?", "ref": "q1"},
        {"type": "event", "id": "e5", "kind": "say", "at": at(75), "text": "Which pier tomorrow?", "ref": "q2"}])
    got = s.strike_folder(tmp_path, 44.0, 60.0, T0 + dt.timedelta(seconds=44.5), until=T0 + dt.timedelta(seconds=61))
    assert got.says == ["e2"] and got.refs == ["q1"]
    assert [r["id"] for r in read(tmp_path, "events.jsonl")] == ["e1", "e5"]


def test_a_guests_turn_after_the_span_stays_and_the_models_answers_since_it_began_go(tmp_path: Path):
    # (the stack verifier, N1) an offer of 44 to 60 s tapped later: a guest's turn typed at 75 s is not in it; the
    # model's answers since the span began go, as its cards do
    write(tmp_path, "converse.jsonl", [
        {"at": at(3), "converse": "v1", "what": "open", "agent": "gregorovich"},
        {"at": at(52), "converse": "v1", "what": "turn", "who": "guest", "text": "Where did the lamp go?"},
        {"at": at(53), "converse": "v1", "what": "answer", "who": "gregorovich", "text": "Across the river."},
        {"at": at(75), "converse": "v1", "what": "turn", "who": "guest", "text": "When is the next ferry?"},
        {"at": at(76), "converse": "v1", "what": "answer", "who": "gregorovich", "text": "At four, by the pier."}])
    s.strike_folder(tmp_path, 44.0, 60.0, T0 + dt.timedelta(seconds=44.5), until=T0 + dt.timedelta(seconds=61))
    assert [(r["what"], r["at"]) for r in read(tmp_path, "converse.jsonl")] == [("open", at(3)), ("turn", at(75))]


def write(folder: Path, name: str, rows: list) -> None:
    (folder / name).write_text("".join(json.dumps(r) + "\n" for r in rows))


def read(folder: Path, name: str) -> list:
    return [json.loads(x) for x in (folder / name).read_text().splitlines() if x.strip()]


def test_a_session_folder_loses_the_span_and_what_was_drawn_from_it(tmp_path: Path):
    f = tmp_path
    (f / "audio.pcm").write_bytes(b"\x07\x00" * 16000 * 100)
    write(f, "transcript.jsonl", [
        {"type": "transcript", "id": "t1", "text": "The ferry timetable changed.", "audio_start": 1.0,
         "audio_end": 4.0, "final": True, "emitted_at": at(5)},
        {"type": "transcript", "id": "t2", "text": "My cousin smuggled a lamp.", "audio_start": 45.0,
         "audio_end": 50.0, "final": True, "emitted_at": at(51)},
        {"type": "transcript", "id": "t3", "text": "Nobody asked about the lamp.", "audio_start": 51.0,
         "audio_end": 55.0, "final": True, "emitted_at": at(56)}])
    write(f, "words.jsonl", [{"row": "words", "id": "w1", "text": "the ferry", "audio_start": 1.0, "audio_end": 4.0},
                             {"row": "words", "id": "w2", "text": "a lamp", "audio_start": 45.2, "audio_end": 49.0},
                             {"row": "seen", "line": "t2", "words": ["w2"]}])
    write(f, "decisions.jsonl", [{"audio_end": 4.0, "card_id": "c1", "text": "Ask which spring."},
                                 {"audio_end": 50.0, "card_id": "c2", "text": "Lamps fetch a lot."}])
    write(f, "cards.jsonl", [
        {"type": "card", "id": "c1", "kind": "comment", "text": "Ask which spring.", "emitted_at": at(6)},
        {"type": "card", "id": "c2", "kind": "fact", "text": "Lamps fetch a lot.", "emitted_at": at(52)},
        {"type": "card", "id": "c3", "kind": "person", "text": "A cousin card.", "emitted_at": at(53)},
        {"type": "card", "id": "c4", "kind": "day", "text": "Your day.", "emitted_at": at(54)}])
    write(f, "more.jsonl", [{"at": at(7), "id": "c1", "text": "More on spring."},
                            {"at": at(57), "id": "c2", "text": "More on the lamp."}])
    write(f, "events.jsonl", [{"type": "event", "id": "e1", "kind": "say", "at": at(3), "text": "ferry?"},
                              {"type": "event", "id": "e2", "kind": "say", "at": at(52), "text": "the lamp?",
                               "ref": "q1"},
                              {"type": "event", "id": "e3", "kind": "react", "at": at(53), "target_id": "c2"},
                              {"type": "event", "id": "e4", "kind": "ai_out", "at": at(56), "heard": "lamp"}])
    write(f, "marks.jsonl", [{"audio": 52.0, "line": {"id": "t3"}}, {"audio": 4.0, "line": {"id": "t1"},
                                                                     "lines": [{"id": "t1"}]}])
    write(f, "met.jsonl", [{"line_ids": ["t2"], "quote": "my cousin"}, {"line_ids": ["t1"], "quote": "ferry"}])
    write(f, "feedback.jsonl", [{"at": at(58), "source": "key", "text": "wrong card", "lines": [], "before": [],
                                 "about": {"id": "c2", "kind": "fact", "text": "Lamps fetch a lot."}}])
    write(f, "ledger.jsonl", [{"line_ids": ["t1"], "earlier_ids": ["t2"], "reply": "lamp"}])
    write(f, "unshown.jsonl", [{"at": at(6), "text": "spring"}, {"at": at(52), "text": "lamp"}])
    write(f, "requests.jsonl", [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search", "query": "lamp"}]}])
    write(f, "energy.jsonl", [{"id": "en1", "at": at(6), "level": 3, "text": "calm, the ferry"},
                              {"id": "en2", "at": at(55), "level": 4, "text": "lively, the lamp"}])
    since = T0 + dt.timedelta(seconds=44.5)
    got = s.strike_folder(f, 44.0, 60.0, since)
    assert got.lines == ["t2", "t3"] and got.words == ["w2"] and got.cards == ["c2", "c3"]
    assert got.says == ["e2"] and got.refs == ["q1"] and got.ids == {"t": 2, "w": 1, "c": 2, "p": 0, "e": 2}
    assert [r["id"] for r in read(f, "transcript.jsonl")] == ["t1"]
    assert read(f, "words.jsonl") == [{"row": "words", "id": "w1", "text": "the ferry", "audio_start": 1.0,
                                       "audio_end": 4.0}]
    assert [r["id"] for r in read(f, "cards.jsonl")] == ["c1", "c4"]
    assert [r["id"] for r in read(f, "more.jsonl")] == ["c1"]
    assert [r["card_id"] for r in read(f, "decisions.jsonl")] == ["c1"]
    assert [r["id"] for r in read(f, "events.jsonl")] == ["e1", "e4"] and "heard" not in read(f, "events.jsonl")[1]
    assert [r["line"]["id"] for r in read(f, "marks.jsonl")] == ["t1"]
    assert [r["quote"] for r in read(f, "met.jsonl")] == ["ferry"] and read(f, "ledger.jsonl") == []
    assert read(f, "feedback.jsonl") == [{"at": at(58), "source": "key", "text": "wrong card", "lines": [],
                                          "before": [], "about": {"id": "c2", "kind": "fact", "struck": True}}]
    assert [r["text"] for r in read(f, "unshown.jsonl")] == ["spring"]
    assert read(f, "requests.jsonl") == [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search"}]}]
    assert read(f, "energy.jsonl") == [{"id": "en1", "at": at(6), "level": 3, "text": "calm, the ferry"},
                                       {"id": "en2", "at": at(55), "level": 4}]
    audio = (f / "audio.pcm").read_bytes()
    assert len(audio) == 16000 * 100 * 2 and audio[44 * 32000:60 * 32000] == bytes(16 * 32000)
    assert audio[:44 * 32000] == b"\x07\x00" * 16000 * 44 and audio[60 * 32000:] == b"\x07\x00" * 16000 * 40
    for p in f.iterdir():
        assert b"lamp" not in p.read_bytes() and b"cousin" not in p.read_bytes(), p.name
    assert s.answer(got, lambda x: f"1:00:{int(x):02d} PM") == "Struck 1:00:44 PM to 1:00:60 PM: 2 lines, 16 s of " \
        "audio, 2 cards. What a model was sent before your tap is beyond reach."   # (the verifier at a1ea8994, D)


def test_a_folder_with_nothing_in_the_span_is_left_as_it_was(tmp_path: Path):
    write(tmp_path, "transcript.jsonl", [{"type": "transcript", "id": "t1", "text": "x", "audio_start": 1.0,
                                          "audio_end": 2.0, "emitted_at": at(3)}])
    before = (tmp_path / "transcript.jsonl").stat().st_mtime_ns
    got = s.strike_folder(tmp_path, 10.0, 20.0, T0 + dt.timedelta(seconds=10))
    assert got.lines == [] and got.files == {} and (tmp_path / "transcript.jsonl").stat().st_mtime_ns == before


def test_a_row_appended_while_a_file_is_rewritten_is_kept_and_takes_the_same_rule(tmp_path: Path):
    # (Merge's verifier, train 91, item 7) the digest's clock appends its request's row on its own thread while the
    # strike rewrites requests.jsonl: the row stays, and one the rule would take is taken
    write(tmp_path, "requests.jsonl", [{"n": 1, "tools": []}, {"n": 2, "tools": [{"query": "the lamp"}]}])
    appended = []

    def edit(r: dict) -> dict:
        if not appended:                                  # between the strike's read and its rename
            appended.append(True)
            with open(tmp_path / "requests.jsonl", "a") as f:
                f.write(json.dumps({"n": 3, "usd": 0.03}) + "\n" + json.dumps({"n": 4, "tools": [{"query": "a pier"}]})
                        + "\n")
        return s.no_queries(r)
    assert s.rewrite(tmp_path / "requests.jsonl", edit) == 2
    assert read(tmp_path, "requests.jsonl") == [{"n": 1, "tools": []}, {"n": 2, "tools": [{}]}, {"n": 3, "usd": 0.03},
                                                 {"n": 4, "tools": [{}]}]


def test_a_last_row_torn_without_its_line_break_is_kept_as_it_was(tmp_path: Path):
    (tmp_path / "unshown.jsonl").write_text(json.dumps({"n": 1, "at": at(50)}) + "\n" + '{"n": 2, "at": "x"')
    assert s.rewrite(tmp_path / "unshown.jsonl", lambda r: None if r.get("n") == 1 else r) == 1
    assert (tmp_path / "unshown.jsonl").read_text() == '{"n": 2, "at": "x"\n'


def test_an_afterglow_card_struck_leaves_his_keeps_of_the_day(tmp_path: Path):
    path = tmp_path / "kept.jsonl"
    write(tmp_path, "kept.jsonl", [{"id": "c7", "session_id": "s1", "kept": True, "glow": "the lamp"},
                                   {"id": "c7", "session_id": "s2", "kept": True, "glow": "a harbour"},
                                   {"id": "c2", "session_id": "s1", "kept": True, "glow": "the ferry"}])
    assert s.strike_kept(path, "s1", ["c7"]) == 1
    assert [(r["id"], r["session_id"]) for r in read(tmp_path, "kept.jsonl")] == [("c7", "s2"), ("c2", "s1")]
    assert s.strike_kept(tmp_path / "none.jsonl", "s1", ["c7"]) == 0


def test_no_talk_page_can_hold_a_line_one_ask_strikes():
    """A talk's page is made no sooner than ROOM_RESUME_S after its talk's last line (the deploy runs
    FAMILIAR_ROOM_TALK=offer), so a page already made never holds a line of the span; one made later reads the struck
    files."""
    from familiar import talks
    assert talks.ROOM_RESUME_S > s.MAX_S


def test_a_digest_holding_a_highlight_struck_keeps_its_highlights_as_read_again(tmp_path: Path, monkeypatch):
    """(Merge, train 91, item 11) The digest's own reader (`views`, stubbed here) reads the highlights again from
    the marks and lines left; a digest whose only tie to the span is a highlight is rewritten too."""
    from familiar import conversations as fconv
    write(tmp_path, "digest.jsonl", [
        {"row": "digest", "n": 1, "read": [at(5)], "conversations": [], "card_id": "c9",
         "highlights": [{"at": at(47), "id": "m1", "words": "smuggled a brass lamp"}]},
        {"row": "digest", "n": 2, "read": [at(5)], "conversations": [], "highlights": []}])
    monkeypatch.setattr(fconv, "views", lambda folder: [{"row": "digest", "n": 1, "highlights": []}])
    monkeypatch.setattr(fconv, "write_markdown", lambda folder: None)
    assert s.strike_digest(tmp_path, set(), {at(47)}) == 1
    rows = read(tmp_path, "digest.jsonl")
    assert rows[0]["highlights"] == [] and rows[0]["strike"] is True and rows[1] == {
        "row": "digest", "n": 2, "read": [at(5)], "conversations": [], "highlights": []}
    assert b"lamp" not in (tmp_path / "digest.jsonl").read_bytes()


def test_an_ask_offers_its_span_by_the_clock():
    """(d3; the Captain, Sun Dec 6) An ask puts up one line naming the span; only his tap strikes it."""
    def at(audio: float) -> str:
        return f"{audio:.0f}s"
    # (Astra on 9ea22921, item 3; Merge's ruling) nothing goes before his tap, and a line running past either end goes
    # whole: the offer says both
    tail = " Nothing goes until you tap STRIKE. A line running past either end goes whole, and so does every card shown"
    assert s.offer(10.0, 70.0, at) == "Strike 10s to 70s?" + tail + " since 10s."
    assert s.offer(0.0, 300.0, at, 600.0) == ("Strike 0s to 300s? 5 minutes is the most one ask strikes." + tail
                                              + " since 0s.")


def test_the_spans_struck_are_read_back_from_session_json():
    meta = {"strikes": [{"from": 1.5, "to": 61.5, "ref": None}, {"from": "x"}]}
    assert s.spans_of(meta) == [(1.5, 61.5)] and s.spans_of({}) == []


def test_a_request_under_way_when_the_minute_is_struck_writes_none_of_it_back():
    """(Merge's verifier, train 91, item 3) A request carrying a line of the span is with the model when the strike
    lands: its turn and its reply never join the conversation (which the strike dropped), and one that fails
    requeues none of the span's lines; a line before the span is requeued as before."""
    from test_w13_chatham import EARLIER, under_way

    from familiar import listener as flistener
    e, _ = under_way("CARD\nSessions end with End.", lambda e: e.strike(5.0, 65.0), EARLIER)
    assert e.messages == [] and e.tainted is False                        # the next request begins untainted
    failed = flistener.Answer(False, reason="network", status=503)
    e, _ = under_way(failed, lambda e: e.strike(5.0, 65.0))
    assert e.lines == [] and e.struck == [(5.0, 65.0)]
    e, _ = under_way(failed, lambda e: e.strike(20.0, 80.0))             # the span begins after the line
    assert [t for t, _ in e.lines] == [9.0]


def test_a_line_he_typed_is_struck_by_its_place_in_the_recording_when_the_phone_gave_it(tmp_path: Path):
    # (Astra on 9ea22921, item 2) the phone's place (`sample`) is the span's own measure: typed inside it goes, before
    # or past it stays, however the times fall; one at its very end (paused there) or without a place, by time: before
    # `until` (at most the offer) it goes, after it stays
    write(tmp_path, "events.jsonl", [
        {"type": "event", "id": "e1", "kind": "say", "at": at(50), "text": "inside", "sample": 30 * 16000},
        {"type": "event", "id": "e2", "kind": "say", "at": at(46), "text": "paused, after the offer",
         "sample": 55 * 16000},
        {"type": "event", "id": "e3", "kind": "say", "at": at(41), "text": "before it", "sample": 2 * 16000},
        {"type": "event", "id": "e4", "kind": "say", "at": at(42), "text": "no place"},
        {"type": "event", "id": "e5", "kind": "say", "at": at(43), "text": "paused, before the offer",
         "sample": 55 * 16000},
        {"type": "event", "id": "e6", "kind": "say", "at": at(44), "text": "past it", "sample": 58 * 16000}])
    got = s.strike_folder(tmp_path, 10.0, 55.0, T0, until=T0 + dt.timedelta(seconds=45))
    assert got.says == ["e1", "e4", "e5"] and [r["id"] for r in read(tmp_path, "events.jsonl")] == ["e2", "e3", "e6"]


def test_a_row_a_thread_appends_as_the_rewritten_file_takes_the_old_ones_place_is_kept(tmp_path: Path, monkeypatch):
    # (Astra on 9ea22921, item 10) the digest's clock appends its request row on its own thread just after the
    # strike's last look at requests.jsonl and before the rename: it waits for the new file
    path = tmp_path / "requests.jsonl"
    write(tmp_path, "requests.jsonl", [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search", "query": "lamp"}]}])
    real, threads = os.replace, []

    def racing(src, dst):
        if Path(dst) == path and not threads:
            threads.append(threading.Thread(target=store.append_jsonl, args=(path, {"at": at(90), "usd": 0.02})))
            threads[0].start()
            threads[0].join(0.2)                          # appended now, unless it waits for the rename
        return real(src, dst)
    monkeypatch.setattr(os, "replace", racing)
    assert s.rewrite(path, s.no_queries) == 1
    threads[0].join(5)
    assert read(tmp_path, "requests.jsonl") == [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search"}]},
                                                {"at": at(90), "usd": 0.02}]


def test_a_row_a_writer_is_midway_through_is_copied_whole_never_as_a_fragment(tmp_path: Path):
    # (Astra on 1a756d96, item 11) an append paused midway through its row (holding the file's lock, as every append in
    # this process does) is read once it is whole: never half of it, with the rest a second, broken line
    path = tmp_path / "requests.jsonl"
    write(tmp_path, "requests.jsonl", [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search", "query": "lamp"}]}])
    row = (json.dumps({"at": at(90), "usd": 0.02, "note": "x" * 40}) + "\n").encode()
    half = threading.Event()

    def slow_append() -> None:
        with store.rows_lock(path), open(path, "ab", buffering=0) as f:
            f.write(row[:30])
            half.set()
            time.sleep(0.3)
            f.write(row[30:])
    writer = threading.Thread(target=slow_append)
    writer.start()
    half.wait(5)
    assert s.rewrite(path, s.no_queries) == 1
    writer.join(5)
    assert read(tmp_path, "requests.jsonl") == [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search"}]},
                                                {"at": at(90), "usd": 0.02, "note": "x" * 40}]


def test_a_row_another_process_appends_at_the_rename_goes_into_the_new_file(tmp_path: Path, monkeypatch):
    # (Astra on 1a756d96, item 11) a hand-run `familiar conversations --write` is another process: its row, appended
    # between the strike's last look at requests.jsonl and the rename, waits for the new file
    import subprocess
    import sys
    path = tmp_path / "requests.jsonl"
    write(tmp_path, "requests.jsonl", [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search", "query": "lamp"}]}])
    code = ("import sys; from pathlib import Path; from familiar import store; print('ready', flush=True); "
            "sys.stdin.readline(); store.append_jsonl(Path(sys.argv[1]), {'at': sys.argv[2], 'usd': 0.02})")
    real, procs = os.replace, []

    def racing(src, dst):
        if Path(dst) == path and not procs:
            procs.append(subprocess.Popen([sys.executable, "-c", code, str(path), at(90)], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, text=True))
            assert procs[0].stdout.readline().strip() == "ready"
            procs[0].stdin.write("go\n")
            procs[0].stdin.flush()
            time.sleep(0.5)                               # appended now, unless it waits for the rename
        return real(src, dst)
    monkeypatch.setattr(os, "replace", racing)
    assert s.rewrite(path, s.no_queries) == 1
    assert procs[0].wait(10) == 0
    assert read(tmp_path, "requests.jsonl") == [{"at": at(52), "usd": 0.01, "tools": [{"name": "web_search"}]},
                                                {"at": at(90), "usd": 0.02}]


def test_a_notes_file_held_elsewhere_holds_a_strike_a_second_at_most_and_fails_it_to_its_retry(tmp_path: Path):
    # (Astra on 1a756d96, item 12) the notes' strike runs on the server's loop under the session's lock: a writer
    # stalled holding notes.jsonl's lock would stop every session's audio; it waits a second, then OSError
    import fcntl

    from familiar import notes as N
    path = tmp_path / "notes.jsonl"
    path.write_text(json.dumps({"id": "n1", "session_id": "s1", "source": "chat", "say_id": "e3", "text": "x"}) + "\n")
    fd = os.open(path, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    got: list[object] = []

    def strike() -> None:
        try:
            got.append(N.Store(path).strike("s1", {"e3"}))
        except OSError as e:
            got.append(e)
    t0 = time.monotonic()
    worker = threading.Thread(target=strike, daemon=True)
    worker.start()
    worker.join(4)
    took = time.monotonic() - t0
    os.close(fd)                                          # let a blocked one go
    worker.join(5)
    assert took < 3 and len(got) == 1 and isinstance(got[0], OSError), (took, got)


def test_a_digest_lock_held_elsewhere_holds_a_strike_a_second_at_most_and_fails_it_to_its_retry(tmp_path: Path):
    # (Astra on 9ea22921, item 12) the strike runs on the server's loop: a hand-run digest holding digest.jsonl's lock
    # would stall every session's audio for its 30 s; it waits `DIGEST_WAIT_S`, and the strike is tried again
    from familiar import conversations as fconv
    write(tmp_path, "digest.jsonl", [{"row": "digest", "n": 1, "read": [at(51)], "conversations": []}])
    held, done = threading.Event(), threading.Event()

    def holder() -> None:
        with fconv._locked(tmp_path):
            held.set()
            done.wait(10)
    t = threading.Thread(target=holder)
    t.start()
    held.wait(5)
    began = time.monotonic()
    try:
        with pytest.raises(OSError):
            s.strike_digest(tmp_path, {at(51)}, set())
        assert time.monotonic() - began < s.DIGEST_WAIT_S + 1.0
    finally:
        done.set()
        t.join(5)


def test_the_done_notice_names_what_it_did_not_reach_and_what_vela_takes_tonight():
    # (Astra on 1a756d96, items 9 and 13)
    assert s.told("Struck 1s to 2s: 1 line.", [], []) == "Struck 1s to 2s: 1 line."
    assert s.told("Struck.", ["your notes", "the day's digest"], ["your attended talks and their pages"]) == (
        "Struck. Not reached, so still kept: your notes and the day's digest. Vela's copy of your attended talks and "
        "their pages takes it at tonight's copy.")
