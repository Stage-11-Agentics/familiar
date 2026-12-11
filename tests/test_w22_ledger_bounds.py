"""W22 P1: the ledger reads each conversation whole at its boundary, handles swapped count as promises and greetings
by name as meetings, and nothing is kept twice (no network, no model). Every person and line here is made up."""
import asyncio
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from familiar import ledger as L

FRI = dt.datetime(2026, 12, 4, 15, 42, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
CFG = L.Config(met=True, promises=True, model=L.FAKE)
FILLER = "We were saying how the old orchard keeps its records on paper and nobody has copied a single page of them."


def ledger(**kw) -> L.SessionLedger:
    return L.SessionLedger(CFG, "S", L.Weekend(), quiet=90.0, settle=1.0, **kw)


def say(sl: L.SessionLedger, lid: str, text: str, at: float, minute: int = 42) -> bool:
    return sl.heard(lid, text, at, FRI.replace(minute=minute), (at, at + 2.0))


def reply(*promises: tuple[str, str, str], met: tuple[tuple[str, str], ...] = ()) -> str:
    return json.dumps({"promises": [{"person": p, "owner": "atin", "what": w, "quote": q} for p, w, q in promises],
                       "met": [{"name": n, "does": "", "quote": q} for n, q in met]})


def test_handles_swapped_and_greetings_open_a_window():
    for text in ("Add me on Signal.", "I'm on X as juno_makes.", "What's your handle?", "I just sent you the photo.",
                 "Can you send me that picture?", "Here's my number.", "I followed you."):
        assert "promises" in L.cues(text), text
    for text in ("Hi, Juno.", "Hey Wren, over here.", "Nice to meet you, Dana."):
        assert "met" in L.cues(text), text
    for text in ("Hi everyone.", "Hi, So what happened?", "Hey, I think so.", "Hi, I'm good.", "Hey Phosphor.",
                 "Say hi to them.", "The signal is weak here.", "He sent a letter."):
        assert not L.cues(text), text


def test_a_quiet_gap_closes_the_conversation_and_one_read_replaces_the_short_window():
    sl = ledger()
    say(sl, "t1", FILLER, 0.0)
    assert say(sl, "t2", "I'll send you the paper on Signal.", 3.0)
    assert sl.tick(60.0, 60.0, True, 0) is False                    # not quiet yet
    assert sl.tick(96.0, 96.0, False, 0) is False                   # the speech-to-text still behind
    assert sl.tick(96.0, 96.0, True, 0) is True
    window = sl.take(96.0)
    assert window.boundary == "quiet" and [h.id for h in window.new] == ["t1", "t2"]
    assert L.BOUND_NOTE in L.prompt(window, CFG.selves)
    out = sl.apply(window, reply(("", "send the paper on Signal", "I'll send you the paper on Signal")), 96.0, FRI,
                   "at")
    assert [r["line_ids"] for r in out.promise_rows] == [["t2"]] and out.card["promises"] == ["S/1"]
    assert sl.take(200.0, force=True) is None                       # the short window was read by this one


def test_a_conversation_with_no_cue_is_read_and_a_scrap_is_not():
    sl = ledger()
    assert not say(sl, "t1", FILLER, 0.0)
    assert not say(sl, "t2", "The memory paper will be in your inbox tonight.", 3.0)
    assert say(sl, "t3", "Right.", 200.0)                            # the gap closes it
    window = sl.take(200.0)
    assert [h.id for h in window.new] == ["t1", "t2"] and window.halves == {"met", "promises"}
    assert sl.close("end") is False and sl.take(300.0, force=True) is None


def test_what_a_short_window_kept_is_never_kept_twice():
    sl = ledger()
    say(sl, "t1", "Hi, Wren. " + FILLER, 0.0, 10)
    say(sl, "t2", "I'll send you the paper on agent memory.", 3.0, 11)
    window = sl.take(20.0)
    first = sl.apply(window, reply(("Wren", "send Wren the paper on agent memory",
                                    "I'll send you the paper on agent memory"), met=(("Wren", "Hi, Wren"),)),
                     20.0, FRI, "at")
    assert len(first.promise_rows) == 1 and len(first.met_rows) == 1
    say(sl, "t3", "So yes, that agent memory paper goes to you tonight, and I owe you the orchard map.", 30.0, 30)
    assert sl.close("end")
    window = sl.take(31.0, force=True)
    assert window.kept == ("Atin owes: send Wren the paper on agent memory",)
    assert "<already_kept>" in L.prompt(window, CFG.selves)
    out = sl.apply(window, reply(("Wren", "send Wren the paper on agent memory",
                                  "I'll send you the paper on agent memory"),
                                 ("", "email that agent memory paper tonight", "that agent memory paper goes to you"),
                                 ("Wren", "send Wren the orchard map", "I owe you the orchard map"),
                                 met=(("Wren", "Hi, Wren"),)), 60.0, FRI, "at")
    assert [r["what"] for r in out.promise_rows] == ["send Wren the orchard map"]
    assert [d["reason"] for d in out.dropped] == ["kept_already", "kept_already"] and out.met_rows == []
    assert out.promise_rows[0]["when"].startswith("2026-12-04T15:30")     # its own words' time, not the first line's
    assert out.card["text"].startswith("Promise, 3:30 PM")


def test_one_short_window_that_held_it_all_is_not_read_again():
    sl = ledger()
    say(sl, "t1", "Hi, Juno.", 0.0)
    say(sl, "t2", "I'll send you the deck.", 3.0)
    assert sl.take(20.0).boundary == ""
    assert sl.close("end") is False
    sl = ledger()                                    # lines that went only as context were never read for items
    say(sl, "t1", FILLER, 0.0)
    say(sl, "t2", "Quite so.", 3.0)
    say(sl, "t3", "I'll send you the deck.", 6.0)
    assert [h.id for h in sl.take(20.0).earlier] == ["t1"]
    assert sl.close("end")


def test_a_boundary_past_the_hours_reads_waits_and_goes_with_the_next_one():
    sl = ledger()
    for i in range(L.BOUND_PER_HOUR + 1):                         # one conversation every 200 s
        say(sl, f"t{i}", FILLER, i * 200.0)
    for _ in range(L.BOUND_PER_HOUR):
        assert sl.take(1400.0).boundary == "quiet"
    assert sl.take(1400.0) is None                                # the seventh closes nothing
    assert say(sl, "c", "I'll send you the paper on agent memory.", 1600.0)       # its quick read still runs
    short = sl.take(1620.0)
    assert not short.boundary and "c" in [h.id for h in short.new]
    assert not sl.tick(1900.0, 1900.0, True, 0)                   # quiet again, the hour still full
    assert sl.tick(4000.0, 4000.0, True, 0)                       # a slot opens: all of it in one read
    assert [h.id for h in sl.take(4000.0).new] == [f"t{L.BOUND_PER_HOUR}", "c"]


def test_end_reads_everything_held_back_a_read_at_a_time():
    sl = ledger()
    sl.bound_reads.extend([0.0] * L.BOUND_PER_HOUR)
    total = L.BOUND_LINES + 20
    for i in range(total):
        say(sl, f"t{i}", FILLER, i * 3.0)
    assert not sl.bound
    assert sl.close("end")
    windows = [sl.take(900.0, force=True) for _ in range(2)]
    assert [(w.boundary, len(w.new)) for w in windows] == [("long", L.BOUND_LINES), ("end", 20)]
    assert not sl.talk and not sl.bound


PAPER = ("I'll send you the paper on agent memory", "send Juno the paper on agent memory")


@pytest.mark.parametrize("quote, what", [
    ("I'll send you the slides on agent memory", "send Juno the slides on agent memory"),
    ("I'll send you the agent memory benchmark", "send Juno the agent memory benchmark"),
    ("I'll email you the budget for agent memory", "email Juno the agent memory budget"),
])
def test_a_second_thing_owed_on_the_same_topic_is_kept(quote, what):
    sl = ledger()
    say(sl, "t1", "Hi, Juno. " + FILLER, 0.0)
    say(sl, "t2", PAPER[0] + ".", 3.0)
    sl.apply(sl.take(20.0), reply(("Juno", PAPER[1], PAPER[0])), 20.0, FRI, "at")
    say(sl, "t3", FILLER, 40.0)
    say(sl, "t4", f"And {quote} too.", 43.0)                      # its own short window opens
    assert sl.close("end")                                        # End comes first: the boundary reads it instead
    out = sl.apply(sl.take(46.0, force=True), reply(("Juno", what, quote)), 46.0, FRI, "at")
    assert [r["what"] for r in out.promise_rows] == [what] and sl.take(50.0, force=True) is None


@pytest.mark.parametrize("first, second", [
    ("the paper on long term memory", "the slides on long term memory"),
    ("the paper on long term agent memory research", "the slides on long term agent memory research"),
    ("the long term memory paper", "the long term memory paper review notes"),
    ("the eval deck", "the v2 eval deck"),
    ("the memory paper", "the memory working paper"),
])
def test_a_long_shared_topic_never_makes_two_things_one(first, second):
    sl = ledger()
    say(sl, "t1", "Hi, Juno. " + FILLER, 0.0)
    say(sl, "t2", f"I'll send you {first}.", 3.0)
    sl.apply(sl.take(20.0), reply(("Juno", f"send Juno {first}", f"I'll send you {first}")), 20.0, FRI, "at")
    say(sl, "t3", FILLER, 40.0)
    say(sl, "t4", f"And I'll send you {second}.", 43.0)
    assert sl.close("end")
    out = sl.apply(sl.take(46.0, force=True), reply(("Juno", f"send Juno {second}", f"I'll send you {second}")),
                   46.0, FRI, "at")
    assert [r["what"] for r in out.promise_rows] == [f"send Juno {second}"]


@pytest.mark.parametrize("first, second, kept", [
    ("Juno Quillfeather", "Juno Vantablum", 1),
    ("Juno Quillfeather", "Juno", 0),
    ("Juno", "Juno Vantablum", 0),
])
def test_one_thing_owed_to_two_people_of_a_first_name_is_two_promises(first, second, kept):
    sl = ledger()
    say(sl, "t1", f"{first}, I'll send you the deck.", 0.0)
    sl.apply(sl.take(20.0), reply((first, f"send {first} the deck", "I'll send you the deck")), 20.0, FRI, "at")
    say(sl, "t2", FILLER, 40.0)
    say(sl, "t3", f"{second}, you get the deck from me too.", 43.0)
    assert sl.close("end")
    out = sl.apply(sl.take(46.0, force=True), reply((second, f"send {second} the deck", "you get the deck from me")),
                   46.0, FRI, "at")
    assert len(out.promise_rows) == kept


def test_two_things_said_in_the_same_words_are_two_promises():
    sl = ledger()
    quote = "I'll send it to you"
    say(sl, "t1", f"The memory paper? {quote}.", 0.0)
    sl.apply(sl.take(20.0), reply(("", "send them the memory paper", quote)), 20.0, FRI, "at")
    say(sl, "t2", FILLER, 40.0)
    say(sl, "t3", f"The memory slides? {quote}.", 43.0)
    assert sl.close("end")
    out = sl.apply(sl.take(46.0, force=True), reply(("", "send them the memory paper", quote),
                                                    ("", "send them the memory slides", quote)), 46.0, FRI, "at")
    assert [r["what"] for r in out.promise_rows] == ["send them the memory slides"]


def test_a_second_thing_in_one_sentence_survives_the_short_quote_inside_it():
    sl = ledger()
    whole = "I'll send you the deck and the notes"
    say(sl, "t1", whole + ".", 0.0)
    sl.apply(sl.take(20.0), reply(("", "send them the deck", "I'll send you the deck")), 20.0, FRI, "at")
    say(sl, "t2", FILLER, 30.0)
    assert sl.close("end")
    out = sl.apply(sl.take(31.0, force=True), reply(("", "send them the deck on Signal", whole),
                                                    ("", "send them the notes", whole)), 31.0, FRI, "at")
    assert [r["what"] for r in out.promise_rows] == ["send them the notes"]


def test_this_and_the_name_the_same_thing():
    assert L.same_thing("send Juno this paper", "email Juno the paper", ("juno",))


def test_a_time_only_one_wording_gives_is_not_a_second_thing():
    assert L.same_thing("email the memory paper tonight", "send the memory paper")
    assert not L.same_thing("get lunch today", "get lunch tomorrow")
    assert not L.same_thing("email them", "message them")             # nothing named: nothing to call the same


def test_a_longer_quote_is_the_same_promise_only_where_it_was_said():
    lines = (L.Heard("t1", "I'll send you the deck.", FRI, 0.0, 1),
             L.Heard("t2", "Oh, and I'll send you the deck notes.", FRI, 1.0, 2))
    window = L.Window((), lines, frozenset({"promises"}), boundary="end")
    row = {"owner": "atin", "person": "", "what": "send them the deck", "quote": "I'll send you the deck",
           "line_ids": ["t1", "t2"]}                              # a short window's row holds all its lines
    notes = L.Promise("", "atin", "send them the deck notes", "I'll send you the deck notes")
    assert not L.repeats(notes, row, window)
    signal = L.Promise("", "atin", "message them on Signal", "send you the deck")
    assert L.repeats(signal, row, window)


def test_a_boundary_moves_the_short_windows_past_its_lines():
    sl = ledger()
    say(sl, "t1", FILLER, 0.0)
    say(sl, "t2", "Talk soon, the orchard map will be in your inbox tonight.", 3.0)      # no cue
    assert say(sl, "t3", "I'll email you about the cider tour.", 200.0)                  # the next talk, a cue
    assert sl.take(200.0).boundary == "quiet"
    assert [h.id for h in sl.take(220.0).new] == ["t3"]


def test_a_line_two_reads_took_keeps_its_promise_once_and_one_said_again_is_kept():
    sl = ledger()
    quote = "I'll send you the deck"
    first = L.Window((), (L.Heard("t1", quote + ".", FRI, 0.0, 1),), frozenset({"promises"}))
    answer = reply(("", "send them the deck", quote))
    assert len(sl.apply(first, answer, 0.0, FRI, "at").promise_rows) == 1
    assert sl.apply(first, answer, 20.0, FRI, "at").promise_rows == []
    later = L.Window((), (L.Heard("t9", quote + ".", FRI, 900.0, 9),), frozenset({"promises"}))
    assert len(sl.apply(later, answer, 900.0, FRI, "at").promise_rows) == 1


def test_the_live_read_caches_the_canon_alone_and_says_a_stage_promises_nothing(monkeypatch):
    from familiar import listener as flistener
    monkeypatch.setenv("FAMILIAR_CANON_PRIVATE", str(Path(__file__).parent.parent / "checks/fixtures/canon.md"))
    sent: list[dict] = []

    class Backend:
        def __init__(self, client, model):
            self.out = None

        def call(self, request, within):
            sent.append(request)
            return SimpleNamespace(ok=True, text="{}", usage={}, reason=None)

    monkeypatch.setattr(flistener, "_client", lambda: None)
    monkeypatch.setattr(flistener, "LiveBackend", Backend)
    short = L.Window((), (L.Heard("t1", "Follow me on X.", FRI, 0.0, 1),), frozenset({"promises"}))
    L.live_reader(L.Config(promises=True, model="claude-opus-5-5"))("personal", "gregorovich",
                                                                  L.prompt(short, ("Atin",)))
    assert sent[0]["system"][-1]["cache_control"]["ttl"] == "1h"
    content = sent[0]["messages"][-1]["content"]
    assert not any("cache_control" in block for block in content)
    assert "Nothing a speaker says from a stage" in content[0]["text"]


def test_a_few_words_left_by_the_short_windows_are_not_read_again():
    sl = ledger()
    say(sl, "t1", "Hi, Juno. " + FILLER, 0.0)
    say(sl, "t2", "I'll send you the deck.", 3.0)
    assert sl.take(20.0).halves == {"met", "promises"}
    say(sl, "t3", "Let's stay in touch.", 30.0)
    assert sl.take(40.0).halves == {"promises"}             # four words never read for meetings
    assert sl.close("end") is False
    say(sl, "t4", FILLER, 200.0)
    say(sl, "t5", "I'll send you the map.", 203.0)
    assert sl.take(220.0).halves == {"promises"}            # but a stretch never read for meetings is read
    assert sl.close("end")


def test_a_long_conversation_is_read_in_parts():
    sl = ledger()
    queued = [say(sl, f"t{k}", f"Line {k} about the orchard.", 3.0 * k) for k in range(L.BOUND_LINES + 5)]
    assert queued.count(True) == 1
    part = sl.take(700.0)
    assert part.boundary == "long" and len(part.new) == L.BOUND_LINES and part.earlier == ()
    assert sl.close("end")
    rest = sl.take(800.0)
    assert len(rest.new) == 5 and len(rest.earlier) == L.BOUND_CONTEXT


def test_off_the_record_is_a_boundary_once_the_words_before_it_are_out():
    sl = ledger()
    say(sl, "t1", FILLER, 0.0)
    sl.pause(10.0, 1)
    say(sl, "t2", "And one more thing about the paper copies before we stop.", 6.0)   # held at the pause, out late
    say(sl, "t3", "Back again.", 10.0)
    assert sl.tick(12.0, 100.0, True, 0) is False                   # the cut is not done
    assert sl.tick(12.0, 101.0, True, 1) is True
    window = sl.take(101.0)
    assert window.boundary == "off_record" and [h.id for h in window.new] == ["t1", "t2"]
    assert [h.id for h in sl.talk] == ["t3"]


def test_a_revived_session_reads_what_no_boundary_reached():
    sl = ledger(upto=5.0)
    sl.recall("t0", "Read before.", FRI, (0.0, 4.0))
    sl.recall("t1", FILLER, FRI, (6.0, 8.0))
    sl.recall("t2", "That page is the one I most wanted copied.", FRI, (9.0, 11.0))
    assert sl.close("end")
    assert [h.id for h in sl.take(0.0).new] == ["t1", "t2"]


def test_claimed_lines_leave_a_boundary_read():
    sl = ledger()
    say(sl, "t1", FILLER, 0.0)
    say(sl, "t2", "Log that as a thought for later please.", 3.0)
    sl.close("end")
    window = sl.take(0.0)
    assert [h.id for h in L.without(window, {"t2"}).new] == ["t1"]
    assert L.without(window, {"t1", "t2"}) is None


def test_the_server_reads_a_conversation_at_end_and_keeps_where_it_got_to(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    from familiar import engines, server
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    asked: list[str] = []

    def reader(realm, agent, text, out=None):
        asked.append(text)
        return reply(("", "send the paper on Signal", "I'll send you the paper on Signal")), None, None

    async def scenario() -> dict:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        hub.ledger_cfg, hub.ledger_reader = CFG, reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file",
                                "sample_rate": 16000})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            live = next(iter(hub.live.values()))
            for k, text in enumerate((FILLER, "I'll send you the paper on Signal.")):
                await live.emit_line({"text": text, "final": True, "audio_start": 3.0 * k, "audio_end": 3.0 * k + 2})
            await ws.send_json({"type": "stop"})
            while (await asyncio.wait_for(ws.receive_json(), 20)).get("type") != "stopped":
                pass
            return live.meta

    meta = asyncio.run(scenario())
    assert len(asked) == 1 and L.BOUND_NOTE in asked[0]
    assert [r["what"] for r in L.promise_rows(tmp_path, "personal")] == ["send the paper on Signal"]
    assert meta[L.UPTO] == 5.0
