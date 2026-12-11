"""W14 Talks: in a talk, after every FAMILIAR_TALK_EVERY minutes of its content, one card with a question for its Q&A
and a line each from GregorOvich and Phosphor, each voice written on its own canon (Phosphor's ideas 4 and 5)."""
import asyncio
import datetime as dt
import hashlib
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import START, next_of, rows

from familiar import canon as fcanon
from familiar import clock, engines, server
from familiar import listener as fl
from familiar import people as fpeople
from familiar import talks as ft

PT = fpeople.TALK_ZONE
PHOSPHOR = ("---\ncanon: 1\nupdated: 2026-11-23\n---\n\n# I · the voice\n\nA second test voice.\n\n"
            "# II · the covenant\n\nA test covenant.\n\n# III · the knowing\n\nA test page.\n")
USAGE = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
CONFIG = fcanon.ListenerConfig("claude-opus-5-5", "medium", 1000)


def at(day: int, hour: int, minute: int = 0, second: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, minute, second, tzinfo=PT)


def person(slug, name, talks=(), **kw):
    return {"slug": slug, "name": name, "talks": list(talks), **kw}


def talk(day, start, end, stage, title=""):
    return {"date": f"2026-12-0{day}", "start": start, "end": end, "stage": stage, "title": title}


PEOPLE = fpeople.People([
    person("odessa", "Odessa", [talk(6, "14:10", "14:40", "Main hall")], one_line="Studies model minds."),
    person("perrin-garrow", "Perrin Garrow", [talk(6, "14:40", "15:10", "Stage 1")]),
    person("corliss-hartwell", "Corliss Hartwell", [talk(6, "15:10", "15:40", "Stage 1")]),
    person("ingram-kettering", "Ingram Kettering", [talk(6, "15:10", "15:40", "Stage 2", "Two Stage Talk")]),
    person("perrin", "Perrin Brannock", kind="attendee"),
])


@pytest.fixture(autouse=True)
def phosphor_canon(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.getbasetemp() / "synthetic-phosphor.md"
    if not path.exists():
        path.write_text(PHOSPHOR)
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(path))
    for name in ("FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK", "FAMILIAR_DOSSIERS", "FAMILIAR_TALK_MODEL",
                 "FAMILIAR_TALK_EFFORT"):
        monkeypatch.delenv(name, raising=False)
    return path


class FakeDay:
    """`familiar.myday` as W14 Day exposes it: his pick running at a time, and the programme's items."""

    def __init__(self, picks=(), items=None):
        self.picks, self.items = list(picks), items

    def current(self, when):
        return next((p for p in self.picks if p["starts_at"] <= when < p["ends_at"]), None)

    def on_at(self, when):
        if self.items is None:
            return None                              # no programme: the people file's talks
        return [i for i in self.items if i["starts_at"] <= when < i["ends_at"]]


def item(start, end, stage, slugs, names, kind="talk", title=""):
    return {"starts_at": start, "ends_at": end, "stage": stage, "slugs": slugs, "names": names, "kind": kind,
            "title": title}


def never(talk):
    return 0.0, 0


def weighs(namings, when, stage=None):
    """The evidence of these namings ({slug: time}), as a session weighs them at `when`."""
    s = ft.SessionTalks(None, ft.Day(PEOPLE, myday=FakeDay()), PEOPLE)
    for slug, named_at in namings.items():
        s.namings.append((named_at.timestamp(), 5.0, slug, stage))
    return lambda talk: s.evidence(talk, when)


# --- which talk he is in ------------------------------------------------------------------------------------------

def test_the_programme_comes_from_the_people_file_one_talk_per_start_and_stage():
    talks = ft.programme(PEOPLE)
    assert [(t.starts_at.hour, t.stage, t.label) for t in talks] == [
        (14, "Main hall", "Odessa"), (14, "Stage 1", "Perrin Garrow"), (15, "Stage 1", "Corliss Hartwell"),
        (15, "Stage 2", "Ingram Kettering")]
    assert talks[1].starts_at.minute == 40 and talks[1].ends_at == at(6, 15, 10)


def test_the_only_talk_in_the_whole_venue_is_his_talk_with_nothing_heard():
    found = ft.which(at(6, 14, 20), ft.Day(PEOPLE, myday=FakeDay()), never)
    assert found is not None and (found[0].label, found[1]) == ("Odessa", "whole_venue")


def test_one_talk_on_a_stage_with_nothing_heard_is_unsure():
    assert ft.which(at(6, 14, 50), ft.Day(PEOPLE, myday=FakeDay()), never) is None


def test_two_talks_on_his_is_the_one_whose_speaker_was_named_since_just_before_it():
    day = ft.Day(PEOPLE, myday=FakeDay())
    assert ft.which(at(6, 15, 20), day, never) is None                        # two stages, nothing named: unsure
    heard = {"ingram-kettering": at(6, 15, 7)}                                   # the chair's welcome, 3 min early
    found = ft.which(at(6, 15, 20), day, weighs(heard, at(6, 15, 20)))
    assert found is not None and (found[0].label, found[1]) == ("Ingram Kettering", "heard")
    assert ft.which(at(6, 15, 20), day, weighs(heard, at(6, 15, 20), stage="Stage 1")) is None   # said next door
    old = {"ingram-kettering": at(6, 15)}                                     # named 10 min before: another talk
    assert ft.which(at(6, 15, 20), day, weighs(old, at(6, 15, 20))) is None
    both = {"ingram-kettering": at(6, 15, 11), "corliss-hartwell": at(6, 15, 12)}       # even: unsure
    assert ft.which(at(6, 15, 20), day, weighs(both, at(6, 15, 20))) is None
    again = {"ingram-kettering": at(6, 15, 11), "corliss-hartwell": at(6, 15, 6)}  # in his slot vs the lead window
    found = ft.which(at(6, 15, 20), day, weighs(again, at(6, 15, 20)))
    assert found is not None and found[0].label == "Ingram Kettering"


def test_his_pick_is_his_talk_unless_the_room_says_he_went_to_the_other():
    hartwell = item(at(6, 15, 10), at(6, 15, 40), "Stage 1", ["corliss-hartwell"], ["Corliss Hartwell"])
    day = ft.Day(PEOPLE, myday=FakeDay([hartwell]))
    found = ft.which(at(6, 15, 20), day, never)
    assert found is not None and (found[0].label, found[1]) == ("Corliss Hartwell", "my_day")
    kettering = {"ingram-kettering": at(6, 15, 11)}
    found = ft.which(at(6, 15, 20), day, weighs(kettering, at(6, 15, 20)))
    assert found is not None and (found[0].label, found[1]) == ("Ingram Kettering", "heard")
    named = {"ingram-kettering": at(6, 15, 11), "corliss-hartwell": at(6, 15, 13)}
    found = ft.which(at(6, 15, 20), day, weighs(named, at(6, 15, 20)))
    assert found is not None and (found[0].label, found[1]) == ("Corliss Hartwell", "my_day")


def test_my_days_programme_is_read_when_it_answers_and_a_meal_is_no_talk():
    panel = item(at(5, 19), at(5, 20, 30), "Main hall", [], [], "plenary", "Evening plenary")
    dinner = item(at(5, 18), at(5, 19), "Main hall", [], [], "meal", "Dinner")
    day = ft.Day(PEOPLE, myday=FakeDay(items=[dinner, panel]))
    assert ft.which(at(5, 18, 30), day, never) is None
    found = ft.which(at(5, 19, 30), day, never)
    assert found is not None and (found[0].title, found[1]) == ("Evening plenary", "whole_venue")
    assert found[0].key == f"{at(5, 19).isoformat()} Main hall"


def test_a_broken_my_day_costs_only_its_answer():
    class Broken:
        def current(self, when):
            raise RuntimeError("bad file")

        def on_at(self, when):
            raise RuntimeError("bad file")
    day = ft.Day(PEOPLE, myday=Broken())
    found = ft.which(at(6, 14, 20), day, never)
    assert found is not None and found[0].label == "Odessa"


# --- when a card is due ---------------------------------------------------------------------------------------------

def session(every_min=15.0, myday=None):
    return ft.SessionTalks(every_min * 60, ft.Day(PEOPLE, myday=myday or FakeDay()), PEOPLE)


def hear(s, when, seconds, text="words", slugs=()):
    s.heard(when, 0.0, seconds, text, slugs)


def test_a_card_after_every_interval_of_content_and_the_next_one_at_the_next_multiple():
    s = session()
    for minute in range(0, 16):                    # 50 s of speech in each minute of Odessa's keynote
        hear(s, at(6, 14, 10 + minute, 5), 50.0, f"line {minute}", ["odessa"] if minute == 0 else [])
    assert s.due(at(6, 14, 26)) is None            # 13.3 minutes of speech: not yet
    for minute in range(16, 19):
        hear(s, at(6, 14, 10 + minute, 5), 50.0)
    ask = s.due(at(6, 14, 29))
    assert ask is not None and (ask.n, ask.source, ask.talk.label) == (1, "heard", "Odessa")
    assert ask.minutes == 15.8 and ask.lines[0] == (5.0, "line 0") and ask.speakers[0]["slug"] == "odessa"
    card = {"question": "Q1?", "lines": [{"agent": "gregorovich", "text": "G1."}]}
    s.done(ask, card, False, at(6, 14, 29, 30))
    assert s.due(at(6, 14, 30)) is None            # the second needs 30 minutes of content
    for minute in range(19, 30):
        hear(s, at(6, 14, 10 + minute, 5), 59.0)
    assert s.due(at(6, 14, 39, 59)) is None        # 26.6 minutes; the slot ends at 2:40 PM
    assert s.due(at(6, 14, 40, 1)) is None         # Perrin's slot: nothing named, nothing due


def test_content_before_the_talk_began_does_not_count_and_a_later_card_says_what_came_before():
    s = session(every_min=1.0)
    hear(s, at(6, 14, 8), 55.0, "the chair: please welcome Odessa", ["odessa"])
    assert s.due(at(6, 14, 10, 30)) is None
    hear(s, at(6, 14, 10, 20), 30.0, "talk")
    hear(s, at(6, 14, 10, 50), 31.0, "talk")
    ask = s.due(at(6, 14, 11))
    assert ask is not None and ask.lines[0] == (-120.0, "the chair: please welcome Odessa")
    s.done(ask, {"question": "Q1?", "lines": [{"agent": "phosphor", "text": "P1."}]}, False, at(6, 14, 11))
    hear(s, at(6, 14, 11, 50), 60.0)
    nxt = s.due(at(6, 14, 12))
    assert nxt is not None and nxt.n == 2 and nxt.earlier[0]["question"] == "Q1?"
    assert "- question: Q1?" in ft.frame(nxt, "gregorovich") and "- Phosphor: P1." in ft.frame(nxt, "phosphor")


def test_a_talk_found_late_counts_only_from_when_he_was_found():
    s = session(every_min=1.0)
    for k in range(4):                             # four minutes of speech on Stage 1, nothing named: the hallway?
        hear(s, at(6, 14, 41 + k), 60.0)
    assert s.due(at(6, 14, 45)) is None            # Perrin's slot, unsure
    hear(s, at(6, 14, 45, 10), 10.0, "thank you Perrin", ["perrin-garrow"])
    assert s.due(at(6, 14, 45, 20)) is None        # found: 10 s of her talk heard, never the four minutes before
    hear(s, at(6, 14, 46), 30.0)
    hear(s, at(6, 14, 46, 30), 30.0)
    first = s.due(at(6, 14, 46, 40))
    assert first is not None and (first.n, first.minutes) == (1, 1.2)
    assert [text for _, text in first.lines] == ["thank you Perrin", "words", "words"]
    s.done(first, {"question": "Q?", "lines": []}, False, at(6, 14, 46, 40))
    hear(s, at(6, 14, 47, 10), 50.0)
    assert s.due(at(6, 14, 47, 20)) is None        # 2.0 minutes: one interval past the first card needs 2.2
    hear(s, at(6, 14, 47, 30), 20.0)
    second = s.due(at(6, 14, 47, 40))
    assert second is not None and (second.n, second.minutes) == (2, 2.3)


def test_a_failed_card_is_asked_once_more_a_minute_later_and_nothing_passes_to_the_next():
    s = session(every_min=1.0)
    hear(s, at(6, 14, 10, 30), 61.0)
    ask = s.due(at(6, 14, 11))
    s.done(ask, None, True, at(6, 14, 11))
    assert s.due(at(6, 14, 11, 30)) is None
    again = s.due(at(6, 14, 12, 1))
    assert again is not None and again.n == 1
    s.done(again, None, True, at(6, 14, 12, 1))     # failed twice: given up; the next interval's card is still 1
    assert s.due(at(6, 14, 14)) is None             # 61 s heard: the next interval needs 122
    hear(s, at(6, 14, 14), 61.0)
    passed = s.due(at(6, 14, 14, 30))
    assert passed is not None and passed.n == 1
    s.done(passed, None, False, at(6, 14, 14, 30))  # NOTHING: not this talk
    hear(s, at(6, 14, 15), 60.0)
    third = s.due(at(6, 14, 15, 30))
    assert third is not None and third.n == 1 and third.earlier == ()
    s.done(third, {"question": "Q?", "lines": []}, False, at(6, 14, 15, 30))
    hear(s, at(6, 14, 16), 60.0)
    fourth = s.due(at(6, 14, 16, 30))
    assert fourth is not None and fourth.n == 2 and [c["question"] for c in fourth.earlier] == ["Q?"]


def test_restored_cards_and_lines_after_a_restart(monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 30).isoformat())
    clock.check()
    s = session(every_min=1.0)
    key = f"{at(6, 14, 10).isoformat()} Main hall"
    s.restore([{"kind": "talk", "talk": {"key": key, "n": 1, "minutes": 1.0}, "question": "Q?", "lines": []},
               {"kind": "person"}],
              [{"trigger": "talk", "agent": "gregorovich", "reason": "nothing", "talk": {"key": key, "n": 2,
                                                                                       "minutes": 2.0}},
               {"trigger": "pause", "reason": "nothing"}])
    offset = clock.now().timestamp() - dt.datetime.now().timestamp()
    wall = dt.datetime.fromtimestamp(at(6, 14, 20).timestamp() - offset).astimezone().isoformat()
    s.replay([{"text": "I'm Odessa.", "audio_start": 0.0, "audio_end": 70.0, "final": True, "emitted_at": wall},
              {"text": "partial", "audio_start": 0, "audio_end": 99, "final": False, "emitted_at": wall}])
    assert [slug for _, _, slug, _ in s.namings] == ["odessa"]
    assert s.find(at(6, 14, 30)) is not None and s.content(s.day.talks[0], at(6, 14, 30)) == 60.0
    assert s.due(at(6, 14, 30)) is None            # card 1 shown at 1 minute, the next interval passed at 2
    hear(s, at(6, 14, 30, 10), 60.0)
    hear(s, at(6, 14, 30, 40), 59.0)
    assert s.due(at(6, 14, 30, 50)) is None        # 179 s: the next needs 180
    hear(s, at(6, 14, 31), 1.0)
    nxt = s.due(at(6, 14, 31, 5))
    assert nxt is not None and nxt.n == 2 and [c["question"] for c in nxt.earlier] == ["Q?"]


def test_settings(monkeypatch):
    assert ft.every_s() is None and ft.for_session("personal", PEOPLE) is None
    monkeypatch.setenv("FAMILIAR_TALK_EVERY", "15")
    assert ft.every_s() == 900.0 and ft.for_session("company", PEOPLE) is None
    assert ft.for_session("personal", PEOPLE) is not None
    for bad in ("soon", "-1", "241"):
        monkeypatch.setenv("FAMILIAR_TALK_EVERY", bad)
        with pytest.raises(ValueError):
            ft.check()
    monkeypatch.setenv("FAMILIAR_TALK_EVERY", "off")
    assert ft.every_s() is None and ft.writer_factory("live") is None
    monkeypatch.setenv("FAMILIAR_TALK_EVERY", "15")
    monkeypatch.setenv("FAMILIAR_TALK_EFFORT", "loud")
    with pytest.raises(ValueError):
        ft.check()
    monkeypatch.delenv("FAMILIAR_TALK_EFFORT")
    assert ft.model_config().model == "claude-opus-5-5" and ft.writer_factory("off") is None


# --- writing it -----------------------------------------------------------------------------------------------------

class ByCanon:
    """A backend answering by the canon its request carries: `replies` maps a canon's voice line to a reply."""

    model = "claude-opus-5-5"

    def __init__(self, replies):
        self.replies, self.requests, self.delay = replies, [], 0.0

    def call(self, request):
        self.requests.append(request)
        time.sleep(self.delay)
        system = "".join(b.get("text", "") for b in request["system"])
        reply = next((r for k, r in self.replies.items() if k in system), "NOTHING")
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, fl.Answer):
            return reply
        return fl.Answer(True, text=reply, content=[{"type": "text", "text": reply}], usage=dict(USAGE))


GREG = json.dumps({"question": "What would change your mind about the substrate claim?",
                   "line": "It is one step from a theory of character drift."})
PHOS = json.dumps({"line": "one move from naming what persists"})


def an_ask(n=1, earlier=()):
    odessa = ft.programme(PEOPLE)[0]
    return ft.Ask(odessa, n, "my_day", 15.2, ((-30.0, "please welcome Odessa"), (12.0, "the model is a simulator")),
                  (PEOPLE.by_slug["odessa"],), tuple(earlier))


def test_each_voice_is_written_on_its_own_canon_at_once(synthetic_canon, phosphor_canon):
    backend = ByCanon({"A test voice.": GREG, "A second test voice.": PHOS})
    written = asyncio.run(ft.Writer(backend, CONFIG, "the Harbor Conference").write(an_ask(), 15))
    assert written.question == "What would change your mind about the substrate claim?"
    assert written.lines == {"gregorovich": "It is one step from a theory of character drift.",
                             "phosphor": "one move from naming what persists"}
    shas = {r["agent"]: r["system_sha256"] for r in written.rows}
    assert shas == {"gregorovich": hashlib.sha256(synthetic_canon.read_bytes()).hexdigest(),
                    "phosphor": hashlib.sha256(phosphor_canon.read_bytes()).hexdigest()}
    assert all((r["trigger"], r["step"], r["ok"]) == ("talk", "talk", True) for r in written.rows)
    for request in backend.requests:              # the canon is the system prompt verbatim; the frame is the user's
        system = "".join(b["text"] for b in request["system"])
        assert system in (synthetic_canon.read_text(), phosphor_canon.read_text())
        frame = request["messages"][0]["content"]
        frame = frame if isinstance(frame, str) else "".join(b.get("text", "") for b in frame)
        assert '"Odessa"' not in system and "the model is a simulator" in frame and "[+0:12]" in frame
        assert ('{"question"' in frame) == (system == synthetic_canon.read_text())
        assert all(b.get("cache_control", {}).get("ttl") == "1h" for b in request["system"][-1:])
        assert "cache_control" not in json.dumps(request["messages"])    # the frame is never sent twice
    card = ft.card_fields(an_ask(), written)
    assert card["text"] == ("FOR THE Q&A: What would change your mind about the substrate claim?\n"
                            "GregorOvich: It is one step from a theory of character drift.\n"
                            "Phosphor: one move from naming what persists")
    assert card["talk"]["n"] == 1 and card["talk"]["source"] == "my_day" and card["talk"]["speakers"] == [
        {"slug": "odessa", "name": "Odessa"}]


def test_no_question_no_card_and_each_reply_that_did_not_show_is_kept():
    backend = ByCanon({"A test voice.": "NOTHING", "A second test voice.": PHOS})
    written = asyncio.run(ft.Writer(backend, CONFIG).write(an_ask(), 15))
    assert (written.question, written.lines, written.reason, written.failed) == (None, {}, "nothing", False)
    assert sorted((m["agent"], m["reason"]) for m in written.unshown) == [("gregorovich", "nothing"),
                                                                         ("phosphor", "no_question")]
    failing = ByCanon({"A test voice.": fl.Answer(False, reason="network"), "A second test voice.": PHOS})
    written = asyncio.run(ft.Writer(failing, CONFIG).write(an_ask(), 15))
    assert (written.reason, written.failed) == ("error", True) and len(written.rows) == 1
    out = ByCanon({"A test voice.": fl.Answer(False, reason="ai_out"), "A second test voice.": PHOS})
    written = asyncio.run(ft.Writer(out, CONFIG).write(an_ask(), 15))
    assert (written.reason, written.failed) == ("off_record", False)      # held, never asked again as a failure
    crashing = ByCanon({"A test voice.": GREG, "A second test voice.": UnicodeEncodeError("utf-8", "x", 0, 1, "y")})
    written = asyncio.run(ft.Writer(crashing, CONFIG).write(an_ask(), 15))
    assert written.question and list(written.lines) == ["gregorovich"] and len(written.rows) == 1
    assert [(m["agent"], m["reason"], m["error"]) for m in written.unshown] == [("phosphor", "error",
                                                                                 "UnicodeEncodeError")]
    said = ByCanon({"A test voice.": json.dumps({"question": "NOTHING.", "line": "x"})})
    assert asyncio.run(ft.Writer(said, CONFIG).write(an_ask(), 15)).reason == "nothing"


def test_a_missing_phosphor_line_leaves_the_question_and_gregorovichs(monkeypatch, tmp_path):
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(tmp_path / "gone.md"))
    written = asyncio.run(ft.Writer(ByCanon({"A test voice.": GREG}), CONFIG).write(an_ask(), 15))
    assert written.question and list(written.lines) == ["gregorovich"]
    assert [(m["agent"], m["reason"]) for m in written.unshown] == [("phosphor", "error")]
    assert ft.card_fields(an_ask(), written)["text"].count("\n") == 1


def test_the_hard_ceiling_holds_whatever_the_interval():
    s = session(every_min=0.05)                    # 3 s of content: far more often than the ceiling allows
    asked = 0
    for k in range(40):
        hear(s, at(6, 14, 11, k), 3.0, "Odessa here", ["odessa"])
        ask = s.due(at(6, 14, 11, k))
        if ask is not None:
            asked += 1
            s.done(ask, None, False, at(6, 14, 11, k))
    assert asked == ft.MAX_ASKS_PER_HOUR == 8


def test_a_speakers_name_is_the_people_files_for_their_slug():
    item = {"starts_at": at(6, 15, 10).isoformat(), "ends_at": at(6, 15, 40).isoformat(), "stage": "Stage 2",
            "title": "T", "kind": "talk", "slugs": ["someone-unknown", "ingram-kettering"],
            "names": ["Ingram Kettering"]}
    talk = ft.from_item(item, PEOPLE)
    assert talk is not None and talk.speakers == (("someone-unknown", ""), ("ingram-kettering", "Ingram Kettering"))
    assert ft.from_item({**item, "slugs": [], "names": ["A Guest"]}).speakers == (("", "A Guest"),)


def test_reading_and_fitting_a_reply():
    assert ft.read('Here: {"question": "Why?", "line": "Because."}', ("question", "line")) == (
        {"question": "Why?", "line": "Because."}, None)
    assert ft.read('{"line": "x"}', ("question", "line")) == (None, "not_json")
    assert ft.read('{"question": "", "line": "x"}', ("question", "line")) == (None, "no_text")
    assert ft.read("NOTHING.", ("line",)) == (None, "nothing") and ft.read("", ("line",)) == (None, "empty")
    long = "One short sentence here. " + " ".join(["word"] * 40) + "."
    assert ft.fit(long, 30) == "One short sentence here."
    assert ft.unsigned("Shared history is the channel. —Phosphor") == "Shared history is the channel."
    assert ft.unsigned("GregorOvich: one step from drift - gregorovich.") == "one step from drift"
    assert ft.unsigned("A phosphor glow, not a name.") == "A phosphor glow, not a name."
    assert ft.fit(" ".join(["word"] * 40), 30).endswith("…") and len(ft.fit(" ".join(["w"] * 40), 30).split()) == 29


def test_the_frame_carries_the_talk_the_dossier_and_the_newest_transcript(tmp_path):
    (tmp_path / "odessa.md").write_text("---\nname: Odessa\n---\n# Odessa\n\nAuthor of Tide Clocks.\n")
    lines = tuple((float(i), "x" * 1000) for i in range(80))
    ask = ft.Ask(ft.programme(PEOPLE)[0], 1, "heard", 15.0, lines, (PEOPLE.by_slug["odessa"],), ())
    text = ft.frame(ask, "phosphor", "the Harbor Conference", tmp_path)
    assert "Sun Dec 6, 2:10 PM to 2:40 PM" in text and "Author of Tide Clocks." in text
    assert "Studies model minds." in text and "named in the room" in text and "the Harbor Conference" in text
    assert text.count("x" * 1000) == 59 and "[...]" in text and '{"line": "..."}' in text


# --- in the server --------------------------------------------------------------------------------------------------

def test_a_talk_card_reaches_the_phone_with_its_rows_and_never_while_off_the_record(tmp_path, monkeypatch):
    people = tmp_path / "people.json"
    people.write_text(json.dumps({"people": [p for p in PEOPLE.people]}))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_TALK_EVERY", "0.05")               # 3 s of content
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 14, 15).isoformat())
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)                 # ticks fifty times a second: no real waits
    backend = ByCanon({"A test voice.": GREG, "A second test voice.": PHOS})

    async def scenario():
        hub = server.Hub(None, engines.listener_factory("off"), talk_writer=lambda: ft.Writer(backend, CONFIG))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            live = hub.live[sid]
            await live.emit_line({"text": "Thank you, Odessa.", "audio_start": 0.0, "audio_end": 2.0, "final": True})
            seen = []                                                 # (d1) the speaker is on stage: no card
            await live.emit_line({"text": "a simulator", "audio_start": 2.0, "audio_end": 4.0, "final": True})
            card = await next_of(ws, "card", seen, kind="talk")
            done = await next_of(ws, "listener", seen, state="done")
            thinking = next(m for m in seen if m["type"] == "listener" and m["state"] == "thinking")
            assert (thinking["trigger"], done["id"], done["outcome"], done["card_id"]) == (
                "talk", thinking["id"], "card", card["id"])
            assert card["question"].startswith("What would change") and len(card["lines"]) == 2
            assert (card["talk"]["source"], card["talk"]["n"]) == ("heard", 1)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await live.emit_line({"text": "held", "audio_start": 4.0, "audio_end": 7.0, "final": True})
            await asyncio.sleep(0.2)                                  # ten ticks
            assert not [m for m in await drain(ws, 0.05) if m.get("type") == "card"]
            await ws.send_json({"type": "ai_in"})
            second = await next_of(ws, "card", kind="talk")
            assert second["talk"]["n"] == 2 and "- question: What would change" in frame_of(backend.requests[-1])
            await next_of(ws, "listener", state="done")
            backend.delay = 0.2                                       # off and back on while the third is written
            await live.emit_line({"text": "third", "audio_start": 7.0, "audio_end": 10.0, "final": True})
            seen = []
            thinking = await next_of(ws, "listener", seen, state="thinking")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", seen, kind="ai_out")
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", seen, kind="ai_in")
            done = await next_of(ws, "listener", seen, state="done")
            assert (done["id"], done["outcome"], done["held"], done["card_id"]) == (
                thinking["id"], "held", "off_record", None)
            backend.delay = 0.0
            real_publish, failed = live.publish, []

            async def publish(msg):                                   # the phone gone mid-card: settled once
                if msg.get("kind") == "talk" and not failed:
                    failed.append(msg["id"])
                    raise ConnectionResetError
                await real_publish(msg)
            live.publish = publish
            await live.emit_line({"text": "fourth", "audio_start": 10.0, "audio_end": 13.0, "final": True})
            done = await next_of(ws, "listener", state="done")
            assert (done["outcome"], done["reason"]) == ("error", "error") and failed
            sent = len(backend.requests)
            await asyncio.sleep(0.2)
            assert len(backend.requests) == sent                     # never asked again at once (ten ticks)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(asyncio.wait_for(scenario(), 30))
    clock.check()
    reqs = rows(tmp_path, "requests.jsonl")
    assert [(r["agent"], r["trigger"], bool(r["card_id"])) for r in reqs] == [
        ("gregorovich", "talk", True), ("phosphor", "talk", True)] * 2 + [
        ("gregorovich", "talk", False), ("phosphor", "talk", False)] + [
        ("gregorovich", "talk", True), ("phosphor", "talk", True)]
    kinds = [c["kind"] for c in rows(tmp_path, "cards.jsonl") if c["kind"] in ("person", "talk")]   # others' aside
    assert kinds == ["talk", "talk", "talk"]                # (d1) no person card (the speaker, on stage); the fourth
    #                                                         kept, though the phone missed it
    held = [(u["agent"], u["reason"], u["talk"]["n"]) for u in rows(tmp_path, "unshown.jsonl")
            if u.get("trigger") == "talk"]
    assert held == [("gregorovich", "off_record", 3), ("phosphor", "off_record", 3)]


async def drain(ws, seconds=0.3):
    out = []
    while True:
        try:
            out.append(await asyncio.wait_for(ws.receive_json(), seconds))
        except asyncio.TimeoutError:
            return out


def frame_of(request):
    content = request["messages"][0]["content"]
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


def test_his_pick_through_my_day_when_it_is_there(tmp_path, monkeypatch):
    """W14 Day's seam: his picks and the programme, read through `familiar.myday` (skipped before it merges)."""
    myday = pytest.importorskip("familiar.myday")
    people = tmp_path / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_SCHEDULE", str(tmp_path / "no-schedule.json"))
    day = ft.Day(fpeople.load(people))
    assert day.myday is myday
    assert sorted(t.label for t in day.on(at(6, 15, 20))) == ["Corliss Hartwell", "Ingram Kettering"]
    assert ft.which(at(6, 15, 20), day, never) is None                     # two stages, no pick, nothing named
    hartwell = next(i for i in myday.programme() if "corliss-hartwell" in i.slugs)
    myday.change(add=[hartwell], via="test")
    found = ft.which(at(6, 15, 20), day, never)
    assert found is not None and (found[0].label, found[0].stage, found[1]) == ("Corliss Hartwell", "Stage 1", "my_day")
    assert found[0].key == ft.programme(PEOPLE)[2].key                     # the same key from either source


def test_a_restart_weighs_a_mention_of_the_next_stage_as_the_live_session_did(monkeypatch):
    """The fresh review's finding 8: replayed namings had no stage, so "Ingram is next door at ten past three", said in
    Perrin's talk on Stage 1, counted for Ingram's Stage 2 talk after a restart, where live it counted nothing."""
    monkeypatch.setenv("FAMILIAR_CLOCK", at(6, 15, 8).isoformat())
    clock.check()
    offset = clock.now().timestamp() - dt.datetime.now().timestamp()

    def row(when, text):
        wall = dt.datetime.fromtimestamp(when.timestamp() - offset).astimezone().isoformat()
        return {"text": text, "audio_start": 0.0, "audio_end": 4.0, "final": True, "emitted_at": wall}
    rows = [row(at(6, 14, 50), "thank you, Perrin Garrow"),
            row(at(6, 15, 6), "Ingram Kettering is next door at ten past three")]
    live = session()
    for r in rows:
        when = ft.line_time(r, None)
        live.find(when)
        live.heard(when, 0.0, 4.0, r["text"], ft.named_slugs(PEOPLE, r["text"]))
    revived = session()
    revived.replay(rows)
    ingram = next(t for t in ft.Day(PEOPLE, myday=FakeDay()).on(at(6, 15, 11)) if t.stage == "Stage 2")
    assert live.evidence(ingram, at(6, 15, 11)) == (0.0, 0)
    assert revived.evidence(ingram, at(6, 15, 11)) == (0.0, 0)


def test_a_line_filed_late_weighs_its_names_by_where_he_was_when_it_was_heard():
    """The second review: a line held while the capture clock watched took its naming's stage when it was filed."""
    s = session()
    s.heard(at(6, 14, 50), 0.0, 4.0, "thank you, Perrin Garrow", ["perrin-garrow"])
    assert s.find(at(6, 15, 6)) is not None                                      # in Perrin's, Stage 1
    for t in (at(6, 15, 10, 30), at(6, 15, 11)):
        s.heard(t, 0.0, 4.0, "Ingram Kettering", ["ingram-kettering"])
    assert s.find(at(6, 15, 11, 5))[0].stage == "Stage 2"                            # he went next door
    s.heard(at(6, 15, 6), 0.0, 4.0, "Ingram Kettering is next door at ten past three",
            ["ingram-kettering"])                                               # filed late
    ingram = next(t for t in ft.Day(PEOPLE, myday=FakeDay()).on(at(6, 15, 11)) if t.stage == "Stage 2")
    assert s.evidence(ingram, at(6, 15, 11, 5))[1] == 2                             # said on Stage 1: counts nothing
