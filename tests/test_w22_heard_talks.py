"""(w22 T1b) Records, pages and talk cards follow the talks the room heard, never his conversation (familiar/talks.py,
attended.py, pages.py; PROTOCOL.md, Day 2, T1b). Every name, talk and line here is made up."""
import datetime as dt
import json

import pytest

from familiar import attended as fa
from familiar import pages
from familiar import people as fpeople
from familiar import talks as ft

PT = fpeople.TALK_ZONE


def at(hour: int, minute: int = 0, second: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, 6, hour, minute, second, tzinfo=PT)


def person(slug, name, start, end, title):
    return {"slug": slug, "name": name,
            "talks": [{"date": "2026-12-06", "start": start, "end": end, "stage": "Stage 1", "title": title}]}


PEOPLE = fpeople.People([
    person("dana-reyes", "Dana Reyes", "14:00", "14:30", "Gradient Weather"),
    person("tove-ito", "Tove Ito", "14:30", "15:00", "Small Rooms"),
    person("ola-brant", "Ola Brant", "19:30", "20:30", "The Long Table"),
])


def item(ident, start, end, slug, name, title):
    return {"id": ident, "starts_at": start, "ends_at": end, "stage": "Stage 1", "slugs": [slug], "names": [name],
            "kind": "talk", "title": title}


DANA = item("s-dana", at(14), at(14, 30), "dana-reyes", "Dana Reyes", "Gradient Weather")
TOVE = item("s-tove", at(14, 30), at(15), "tove-ito", "Tove Ito", "Small Rooms")
PANEL = item("s-panel", at(19, 30), at(20, 30), "ola-brant", "Ola Brant", "The Long Table")
PROGRAMME = (DANA, TOVE, PANEL)
WORDS = "the gradient weather model keeps its forecast honest when the data runs thin"


class MyDay:
    """`familiar.myday` as the talks read it: his picks, what is on, and the whole programme."""

    def __init__(self, picks=()):
        self.picks = list(picks)

    def current(self, when):
        return next((p for p in self.picks if p["starts_at"] <= when < p["ends_at"]), None)

    def on_at(self, when):
        return [i for i in PROGRAMME if i["starts_at"] <= when < i["ends_at"]]

    def programme(self):
        return list(PROGRAMME)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK", "FAMILIAR_PAGES"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def said(state, when, by, talk=None):
    """A `room_talk` event as the server writes it (T1)."""
    return {"type": "event", "kind": "room_talk", "state": state, "by": by,
            "at": when.isoformat() if isinstance(when, dt.datetime) else when,
            **({"talk": talk} if talk else {})}


def iso(when):
    return fa._iso(when.timestamp())


class Afternoon:
    """One session's talks and records over a scripted stretch: a line every 30 s (30 s of speech, its words saying
    where it was heard; none when they are None), the room's words given to the talks when the room confirmed them
    and written to the session's events file, a tick every 10 s."""

    def __init__(self, picks=(), every=None, started=None, sid="s1"):
        self.sid, self.picks, self.every, self.started = sid, picks, every, (started or at(13, 50)).timestamp()
        self.talks = ft.SessionTalks(every, ft.Day(PEOPLE, myday=MyDay(picks)), PEOPLE)
        self.att = fa.Attendance(sid, self.talks, self.lines, started_at=self.started)
        self.closed, self.asks, self.found, self.cards = [], [], [], []
        self.hold, self.writing = {}, None      # asked at -> seconds its card is written in (none asked meanwhile)
        self.events = fa.realm_root("personal") / "sessions" / "2026-12-06" / sid / "events.jsonl"
        self.events.parent.mkdir(parents=True, exist_ok=True)

    def lines(self, a, b):
        return [{"start": fa._iso(t - s), "end": fa._iso(t), "who": "unknown", "text": text, "session": self.sid,
                 "id": f"t{t:.3f}"} for t, s, text in self.talks.heard_lines if fa.in_visit(t, a, b)]

    def said(self, event):
        self.talks.room_event(event)
        with self.events.open("a") as f:
            f.write(json.dumps(event) + "\n")

    def page(self, record):
        """The page's source as `pages.make` reads it: each session's own word on where a talk was on."""
        return pages.Source(record, None, pages.heard_by_session(record))

    def revive(self, when, crash=False):
        """A restart at `when`, as the server revives a session: the visit open stops (not in a crash), the cards
        shown are read back, the lines heard are given again, then the room's events from its file, then the
        records."""
        if not crash:
            self.att.stop(when)
        heard = list(self.talks.heard_lines)
        self.talks = ft.SessionTalks(self.every, ft.Day(PEOPLE, myday=MyDay(self.picks)), PEOPLE)
        self.talks.restore(self.cards)
        for t, s, text in heard:
            self.talks.heard(dt.datetime.fromtimestamp(t, PT), 0.0, s, text, self.slugs(text))
        self.talks.room_restore(json.loads(x) for x in self.events.read_text().splitlines() if x.strip())
        self.att = fa.Attendance(self.sid, self.talks, self.lines, started_at=self.started)
        self.att.restore()

    def slugs(self, text):
        return [slug for words, slug in (("dana-named", "dana-reyes"), ("tove-named", "tove-ito"))
                if text.startswith(words)]

    def run(self, start, end, where, room=()):
        """`where(when)`: the words a line heard then begins with; `room`: [(confirmed at, event)]."""
        waiting = sorted(room, key=lambda x: x[0])
        when = start
        while when <= end:
            while waiting and waiting[0][0] <= when:
                self.said(waiting.pop(0)[1])
            if when.second % 30 == 0 and where(when) is not None:
                text = f"{where(when)} {when:%H:%M:%S}"
                self.talks.heard(when, 0.0, 30.0, text, self.slugs(text))
            found = self.talks.find(when)
            self.found.append((when, found))
            self.closed += self.att.tick(when, found, False)
            if self.writing is not None and self.writing[0] <= when:
                self.write(self.writing[1], when)
            ask = self.talks.due(when, found) if self.writing is None else None   # one card written at a time
            if ask is not None:
                self.asks.append((when, ask))
                self.writing = (when + dt.timedelta(seconds=self.hold.get(when, 0)), ask)
                if self.writing[0] <= when:
                    self.write(ask, when)
            when += dt.timedelta(seconds=10)

    def write(self, ask, when):
        """A card written for `ask` and shown at `when`, as the server's writer does."""
        card = {"id": f"c{len(self.asks)}", "kind": ft.KIND, "emitted_at": when.isoformat(),
                "question": f"q {when:%H:%M}",
                "lines": [{"agent": "gregorovich", "text": " | ".join(text for _, text in ask.lines)}],
                "talk": {"key": ask.talk.key, "n": ask.n, "minutes": ask.minutes}}
        self.writing = None
        self.cards.append(card)
        self.talks.done(ask, card, False, when)
        self.att.talk_card(ask.talk, card)             # the talk's record keeps its cards, as the server does

    def record(self, talk):
        return fa.load(fa.folder() / f"{fa.record_id(ft.from_item(talk, PEOPLE))}.json")


def between(a, b):
    return lambda when: "talk" if a < when <= b else "hall"


# --- the room's stretches ------------------------------------------------------------------------------------------

def test_the_rooms_stretches_from_its_events():
    events = [said("talk", at(14, 5), "intro", "s-dana"), {"kind": "mode", "mode": "talk"},
              said("qa", at(14, 25), "read", "s-dana"), said("between", at(14, 40), "applause"),
              said("between", at(14, 44), "read"),                       # the first word of no talk stands
              said("talk", at(15), "tap", "s-tove"), said("between", at(15, 10), "tap"),
              said("talk", "not a time", "intro"), said("talk", at(15, 20), "read")]
    got = ft.room_segments(events)
    assert [(s.kind, s.start, s.end, s.talk, s.by) for s in got] == [
        ("talk", at(14, 5).timestamp(), at(14, 40).timestamp(), "s-dana", "intro"),
        ("between", at(14, 40).timestamp(), at(15).timestamp(), None, "applause"),
        ("tap", at(15).timestamp(), at(15, 10).timestamp(), "s-tove", "tap"),
        ("between", at(15, 10).timestamp(), at(15, 20).timestamp(), None, "tap"),
        ("talk", at(15, 20).timestamp(), None, None, "read")]


# --- records and pages ------------------------------------------------------------------------------------------

def test_a_talk_the_room_heard_is_a_record_and_a_page_from_its_heard_start_to_its_heard_end():
    """His pick and the clock put him in it from 2:00; the room heard it begin at 2:07 and end at 2:41 (Dec 4's
    "there from 5:30 PM" for a talk he walked into at 5:51, and a page that was mostly the talk before)."""
    day = Afternoon(picks=[DANA])
    day.run(at(13, 55), at(14, 55), between(at(14, 7), at(14, 41)),
            room=[(at(14, 9), said("talk", at(14, 7), "intro", "s-dana")),
                  (at(14, 44), said("between", at(14, 41), "applause"))])
    record = day.record(DANA)
    picked, heard = record["visits"]
    assert (picked["source"], picked["arrived_at"], picked["left_at"], picked["left"]) == (
        "my_day", iso(at(14)), iso(at(14, 7)), "heard")
    assert (heard["source"], heard["arrived_at"], heard["left_at"], heard["left"]) == (
        "room", iso(at(14, 7)), iso(at(14, 41)), "ended")      # past nothing: the room heard it end at 2:41
    # one confirmation, when the talk the room heard ended; none for the visit it began from
    assert [v["source"] for _, v in day.closed] == ["room"]
    assert fa.card_text(*day.closed[0]) == "Dana Reyes's talk ended at 2:41 PM · there from 2:07 PM"
    assert (record["late_min"], record["early_min"], record["left_early_min"], record["finished"]) == (0, 7, 0, True)
    # nothing is found while the room says no talk, his pick still on or not
    assert all(f is None for when, f in day.found if when >= at(14, 44))

    src = day.page(record)
    assert (src.t0, src.t1, src.heard()) == (at(14, 7).timestamp(), at(14, 41).timestamp(), "2:07–2:41 PM")
    assert src.lines and all(ln["text"].startswith("talk") for ln in src.lines)
    assert [ln["text"] for ln in src.lines][0] == "talk 14:07:30" and src.lines[-1]["text"] == "talk 14:41:00"
    assert not src.late and src.gaps == []
    # as source.json keeps it, read again for a render
    again = pages.Source(json.loads(json.dumps(src.kept())))
    assert (again.t0, again.t1, [x["text"] for x in again.lines], again.gaps) == (
        src.t0, src.t1, [x["text"] for x in src.lines], src.gaps)


def test_a_talk_heard_past_its_slot_never_takes_the_dinner_before_it():
    """His pick is the 7:30 panel; the room said no talk from 6:31 (dinner) until it heard the talk begin at 8:05,
    and it ran to 8:39 (Dec 4: the panel page held his dinner conversation as the panel's claims, and missed the last
    nine minutes; a talk card from dinner at 7:47)."""
    day = Afternoon(picks=[PANEL], every=15 * 60.0, started=at(18))
    where = lambda when: "talk" if at(20, 5) < when <= at(20, 39) else "dinner"   # noqa: E731
    day.run(at(19), at(20, 55), where,
            room=[(at(19), said("between", at(18, 31), "applause")),
                  (at(20, 7), said("talk", at(20, 5), "intro", "s-panel")),
                  (at(20, 42), said("between", at(20, 39), "thanks"))])
    record = day.record(PANEL)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("room", iso(at(20, 5)), iso(at(20, 39)), "ended")]
    assert all(ln["text"].startswith("talk") for ln in record["lines"])
    # while the room said no talk his pick kept the record (Merge's verifier, item 5); the room heard the panel begin,
    # so that visit was never his, and went (no card)
    assert all(f is None or f[1] == "my_day" for when, f in day.found if when < at(20, 7))
    assert day.closed and all(v["source"] == "room" for _, v in day.closed)
    # the talk card: asked once fifteen minutes of the talk were heard, from the talk alone
    assert [when for when, _ in day.asks] == [at(20, 20), at(20, 35)]
    ask = day.asks[0][1]
    assert ask.source == "room" and all(text.startswith("talk") for _, ask in day.asks for _, text in ask.lines)
    assert "The room heard this talk begin" in ft.frame(ask, "gregorovich")
    src = day.page(record)
    assert (src.t0, src.t1) == (at(20, 5).timestamp(), at(20, 39).timestamp())
    assert src.lines and all(ln["text"].startswith("talk") for ln in src.lines)
    assert src.lines[-1]["text"] == "talk 20:39:00"                    # its last nine minutes, past the slot


def test_the_next_talk_the_room_heard_begin_moves_him_there():
    day = Afternoon()
    day.run(at(14), at(15, 15), lambda when: "talk",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 35), said("talk", at(14, 33), "applause", "s-tove")),
                  (at(15, 4), said("between", at(15, 1), "applause"))])
    dana, tove = day.record(DANA), day.record(TOVE)
    assert [(v["arrived_at"], v["left_at"], v["left"]) for v in dana["visits"]] == [
        (iso(at(14, 2)), iso(at(14, 33)), "switched")]
    assert [(v["arrived_at"], v["left_at"], v["left"]) for v in tove["visits"]] == [
        (iso(at(14, 33)), iso(at(15, 1)), "ended")]
    assert day.page(dana).heard() == "2:02–2:33 PM" and day.page(tove).heard() == "2:33–3:01 PM"


def test_a_talk_heard_begin_in_its_slot_is_his_pick_though_the_rooms_word_came_after_the_slot():
    day = Afternoon(picks=[PANEL], started=at(19))
    where = lambda when: "talk" if at(20, 25) < when <= at(20, 45) else "dinner"   # noqa: E731
    day.run(at(19), at(21), where,
            room=[(at(19), said("between", at(18, 31), "applause")),
                  (at(20, 32), said("talk", at(20, 25), "intro")),
                  (at(20, 48), said("between", at(20, 45), "thanks"))])
    record = day.record(PANEL)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("room", iso(at(20, 25)), iso(at(20, 45)), "ended")]
    assert all(ln["text"].startswith("talk") for ln in day.page(record).lines)


def test_his_start_and_a_talk_heard_past_the_slot_are_one_visit_to_the_rooms_end():
    """Dec 4: his START held to the slot's end, the room still heard the talk (an introduction mid-talk), and a second
    visit of the same talk opened over the first."""
    day = Afternoon(picks=[DANA])
    dana = ft.from_item(DANA, PEOPLE)
    day.talks.signal(dana, at(14).timestamp())
    day.run(at(14), at(14, 55), lambda when: "talk" if when <= at(14, 40) else "hall",
            room=[(at(14), said("talk", at(14), "tap", "s-dana")),
                  (at(14, 13), said("talk", at(14, 10), "intro")),
                  (at(14, 43), said("between", at(14, 40), "applause"))])
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("signal", iso(at(14)), iso(at(14, 40)), "ended")]
    src = day.page(record)
    assert (src.t0, src.t1) == (at(14).timestamp(), at(14, 40).timestamp())
    assert all(ln["text"].startswith("talk") for ln in src.lines)


def test_the_rooms_word_after_the_slot_closed_his_picks_visit_moves_its_end_to_the_heard_start():
    day = Afternoon(picks=[DANA])
    day.run(at(14), at(15), lambda when: "talk" if at(14, 27) < when <= at(14, 45) else "hall",
            room=[(at(14, 33), said("talk", at(14, 27), "intro")),
                  (at(14, 48), said("between", at(14, 45), "thanks"))])
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("my_day", iso(at(14)), iso(at(14, 27)), "heard"), ("room", iso(at(14, 27)), iso(at(14, 45)), "ended")]
    src = day.page(record)
    assert (src.t0, src.t1) == (at(14, 27).timestamp(), at(14, 45).timestamp())
    assert src.lines and all(ln["text"].startswith("talk") for ln in src.lines)


def test_a_talk_the_room_closed_on_applause_and_then_resumed_is_one_visit_and_one_card():
    """T1's `resumed`: mid-talk applause closed it at 2:15, the talk went on, and the room reopened it at 2:21 (its
    `at` the talk's own start). One visit, one card, one page with no gap; a close that stands waits its window."""
    day = Afternoon()
    day.run(at(14), at(14, 45), lambda when: "talk" if when <= at(14, 28) else "hall",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 17), said("between", at(14, 15), "applause")),
                  (at(14, 21), said("talk", at(14, 2), "resumed", "s-dana")),
                  (at(14, 31), said("between", at(14, 28), "thanks"))])
    assert [(s.kind, s.start, s.end) for s in day.talks.room] == [
        ("talk", at(14, 2).timestamp(), at(14, 28).timestamp()), ("between", at(14, 28).timestamp(), None)]
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("room", iso(at(14, 2)), iso(at(14, 28)), "ended")]
    # one card, sent at her slot's end (a reopened talk ends there at the latest); the room's word of its end at 2:28
    # came after it and moved the record's end back
    assert [fa.card_text(*c) for c in day.closed] == ["Dana Reyes's talk ended at 2:30 PM · there from 2:02 PM"]
    src = day.page(record)
    assert (src.t0, src.t1, src.gaps) == (at(14, 2).timestamp(), at(14, 28).timestamp(), [])
    assert all(ln["text"].startswith("talk") for ln in src.lines)
    # the close that stood: its visit ended at the room's word, though its card waited for the window
    assert all(f is None for when, f in day.found if when >= at(14, 31))


def test_a_reopened_talk_ends_at_its_slots_end_where_the_next_may_have_begun_unannounced():
    """The verifier of d6991621 (a1, b1): the room reopened Dana's talk in its slot, and Tove's began at 2:30 with no
    introduction. Dana's record, page and card content stop at her slot's end."""
    day = Afternoon(every=10 * 60.0)
    day.run(at(14), at(14, 50), lambda when: "dana" if when <= at(14, 30) else "tove",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 22), said("between", at(14, 20), "applause")),
                  (at(14, 26), said("talk", at(14, 2), "resumed", "s-dana"))])
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("room", iso(at(14, 2)), iso(at(14, 30)), "ended")]
    assert all(ln["text"].startswith("dana") for ln in day.page(record).lines)
    assert all(text.startswith("dana") for _, ask in day.asks for _, text in ask.lines)
    assert day.talks.room[-1].resumed and day.talks.room_until(ft.from_item(DANA, PEOPLE)) == at(14, 30).timestamp()


def test_t1s_bound_on_a_reopened_talk_is_an_ordinary_end():
    """T1-14: the room ends a reopened talk itself when the next slot begins (`between` at its start, by the cue
    that first closed it). Record, page and card content stop there; Tove's talk after it is found by his day."""
    day = Afternoon(picks=[DANA, TOVE], every=10 * 60.0)
    day.run(at(14), at(15, 5), lambda when: "dana" if when <= at(14, 30) else "tove",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 22), said("between", at(14, 20), "applause")),
                  (at(14, 26), said("talk", at(14, 2), "resumed", "s-dana")),
                  (at(14, 30, 10), said("between", at(14, 30), "applause"))])
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("my_day", iso(at(14)), iso(at(14, 2)), "heard"), ("room", iso(at(14, 2)), iso(at(14, 30)), "ended")]
    src = day.page(record)
    assert src.t1 == at(14, 30).timestamp() and all(ln["text"].startswith("dana") for ln in src.lines)
    assert all(text.startswith("dana") for _, ask in day.asks if ask.talk.ref == "s-dana" for _, text in ask.lines)
    # the bound falls where his day moves him: it ends Dana's talk, never Tove's visit begun at that moment
    assert [(v["source"], v["arrived_at"], v["left_at"]) for v in day.record(TOVE)["visits"]] == [
        ("my_day", iso(at(14, 30)), iso(at(15)))]
    assert [fa.card_text(*c) for c in day.closed] == ["Dana Reyes's talk ended at 2:30 PM · there from 2:02 PM",
                                                      "Tove Ito's talk ended at 3:00 PM · there from 2:30 PM"]


@pytest.mark.parametrize("picks,tove", [([DANA, TOVE], "tove"), ([], "tove-named")])
def test_t1s_bound_after_an_unannounced_next_talk_leaves_it_to_his_day_and_the_names(picks, tove):
    """Merge on d54bbf0b (T1_14_unannounced_next_1427): Dana's talk is applauded at 2:24, Tove's begins unannounced
    at 2:27:30 inside Dana's slot, T1 reopens Dana's on it and its bound ends it at 2:30. The bound is the programme's
    clock taking over, not a word of no talk: Tove's talk keeps its record, page and cards, as on main."""
    day = Afternoon(picks=picks, every=8 * 60.0)
    where = lambda when: "dana" if when <= at(14, 24) else tove if when > at(14, 27, 30) else None   # noqa: E731
    day.run(at(14), at(15, 5), where,
            room=[(at(14, 4, 30), said("talk", at(14, 2, 30), "intro", "s-dana")),
                  (at(14, 26), said("between", at(14, 24), "applause")),
                  (at(14, 29), said("talk", at(14, 2, 30), "resumed", "s-dana")),
                  (at(14, 30, 10), {**said("between", at(14, 30), "applause"), ft.ROOM_BOUND: True})])
    dana, record = day.record(DANA), day.record(TOVE)
    assert [(v["source"], v["left_at"], v["left"]) for v in dana["visits"] if v["source"] == "room"] == [
        ("room", iso(at(14, 30)), "ended")]
    # (by names, the room's stretch of Dana's reopened talk moved on to Tove's once Dana's slot was over: `room`)
    assert len(record["visits"]) == 1 and record["visits"][0]["source"] == ("my_day" if picks else "room")
    assert record["visits"][0]["arrived_at"] <= iso(at(14, 31)) and record["visits"][0]["left_at"] == iso(at(15))
    src = day.page(record)
    assert src.t0 <= at(14, 31).timestamp() and src.t1 == at(15).timestamp()
    assert len(src.lines) >= 55 and all(ln["text"].startswith(tove) for ln in src.lines)
    asked = [ask for _, ask in day.asks if ask.talk.ref == "s-tove"]
    assert asked and all(ask.lines and all(text.startswith(tove) for _, text in ask.lines) for ask in asked)
    cards = [fa.card_text(*c) for c in day.closed if c[0]["id"] == record["id"]]
    assert len(cards) == 1 and cards[0].startswith("Tove Ito's talk ended at 3:00 PM · there from 2:3")


def test_a_card_that_read_what_came_before_the_rooms_heard_start_stays_off_the_page():
    """Astra on 57ec077c, item 1: his day has Dana's talk from 2:00, conversation until it begins late at 2:15; cards
    asked before the room's word (2:15, said at 2:17) read that conversation. Her page keeps its lines from 2:15 and
    only the cards whose content began there."""
    day = Afternoon(picks=[DANA], every=5 * 60.0)
    day.run(at(14), at(14, 52), lambda when: "hall" if when <= at(14, 15) or when > at(14, 40) else "dana",
            room=[(at(14, 17), said("talk", at(14, 15), "intro", "s-dana")),
                  (at(14, 42), said("between", at(14, 40), "applause"))])
    record = day.record(DANA)
    early = [c for c in record["talk_cards"] if "hall" in c["lines"][0]["text"]]
    assert early and all(fa._epoch(c["heard_from"]) < at(14, 15).timestamp() for c in early)
    src = day.page(record)
    assert src.lines and all(ln["text"].startswith("dana") for ln in src.lines)
    assert src.talk_cards and all("hall" not in c["lines"][0]["text"] for c in src.talk_cards)


def test_the_rooms_word_at_a_slots_start_never_trims_the_talk_his_day_found_for_that_slot():
    """Astra on 57ec077c, item 3: the names find Tove's talk from 2:28 (her speaker welcomed early), the room's word of
    no talk dated 2:30 comes at 2:33, and Tove goes on to 3:00, never a word of her talk. The word ended the talk
    before Tove's: her visit, record and card agree on 3:00, and the page keeps nothing from where the room said no
    talk was on."""
    day = Afternoon()
    words = lambda when: "tove-named please welcome Tove Ito" if at(14, 28) < when <= at(14, 29) \
        else "tove-named" if when > at(14, 28) else None   # noqa: E731
    day.run(at(14, 20), at(15, 5), words, room=[(at(14, 33), said("between", at(14, 30), "applause"))])
    record = day.record(TOVE)
    assert [(v["arrived_at"] <= iso(at(14, 30)), v["left_at"], v["left"]) for v in record["visits"]] == [
        (True, iso(at(15)), "ended")]
    assert max(ln["end"] for ln in record["lines"]) >= iso(at(14, 59))
    assert [fa.card_text(*c)[:32] for c in day.closed] == ["Tove Ito's talk ended at 3:00 PM"]
    assert all(ln["end"] <= 30 * 60 + 1 - (day.page(record).t0 - at(14).timestamp()) for ln in day.page(record).lines)


def test_a_revive_in_the_rooms_between_keeps_the_talk_his_day_found_after_its_word():
    """Astra on 57ec077c, item 2: Dana's talk thanked at 2:20, his day has Tove's, unannounced, from 2:30, and a
    restart at 2:36. Tove's record goes on after it, as with no restart (the revive marks ended only a visit open at
    the room's word)."""
    day = Afternoon(picks=[DANA, TOVE])
    where = lambda when: "dana" if when <= at(14, 20) else "tove" if when > at(14, 30) else None   # noqa: E731
    day.run(at(14), at(14, 36), where, room=[(at(14, 4, 30), said("talk", at(14, 2, 30), "intro", "s-dana")),
                                             (at(14, 23), said("between", at(14, 20), "thanks"))])
    day.revive(at(14, 36))
    day.run(at(14, 36, 10), at(15, 5), where)
    assert [(v["left_at"], v["left"]) for v in day.record(TOVE)["visits"]] == [
        (iso(at(14, 36)), "stopped"), (iso(at(15)), "ended")]


def test_a_talk_thanked_past_the_next_slots_start_leaves_the_next_talk_its_whole_visit():
    """Merge's verifier of 57ec077c, item 4 (T1_AS57_3f): Dana's talk runs a minute into Tove's slot and is thanked at
    2:31, talk in the room until Tove's begins at 2:35, never announced, and his day has it. The word ended Dana's
    talk, never Tove's visit begun there: one visit from 2:31 to 3:00 with its lines and its card, never one of no
    length."""
    day = Afternoon(picks=[DANA, TOVE])
    where = lambda when: "dana" if when <= at(14, 31) else "tove" if when > at(14, 35) else "hall"   # noqa: E731
    day.run(at(14), at(15, 5), where, room=[(at(14, 4, 30), said("talk", at(14, 2, 30), "intro", "s-dana")),
                                            (at(14, 33), said("between", at(14, 31), "thanks"))])
    record = day.record(TOVE)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("my_day", iso(at(14, 31)), iso(at(15)), "ended")]
    assert sum(ln["text"].startswith("tove") for ln in record["lines"]) >= 45
    assert [fa.card_text(*c)[:32] for c in day.closed if c[0]["id"] == record["id"]] == [
        "Tove Ito's talk ended at 3:00 PM"]


def test_a_card_asked_under_his_start_reads_nothing_from_before_it_and_stays_on_the_page():
    """Astra on 57ec077c, item 1, once the room has spoken: his day has Dana's talk from 2:00 and his START comes at
    2:01 after a minute of conversation. Her page begins at his START, and her cards read only what it holds, so each
    one stays on it."""
    day = Afternoon(picks=[DANA], every=8 * 60.0)
    day.run(at(14), at(14, 0, 50), lambda when: "hall")
    day.talks.signal(ft.from_item(DANA, PEOPLE), at(14, 1).timestamp())
    day.run(at(14, 1), at(14, 35), lambda when: "hall" if when <= at(14, 1) else "talk",
            room=[(at(14, 1), said("talk", at(14, 1), "tap", "s-dana"))])
    asked = [ask for _, ask in day.asks if ask.talk.ref == "s-dana"]
    assert len(asked) >= 2 and all(text.startswith("talk") for ask in asked for _, text in ask.lines)
    src = day.page(day.record(DANA))
    assert src.t0 == at(14, 1).timestamp() and all(ln["text"].startswith("talk") for ln in src.lines)
    assert len(src.talk_cards) == len(asked)


def test_with_no_word_from_the_room_a_card_whose_first_line_began_before_his_arrival_stays_on_the_page():
    """A session whose room said nothing is as before: the first line of a card's content may begin a few seconds
    before his visit (a line across the slot's start), and the card stays on the page (the Dec 4 replay: all six)."""
    day = Afternoon(picks=[DANA], every=5 * 60.0)
    day.run(at(14), at(14), lambda when: "hall")
    day.talks.heard(at(14, 0, 10), 0.0, 30.0, "talk across the start", [])
    day.run(at(14, 0, 10), at(14, 20), lambda when: "talk")
    asked = [ask for _, ask in day.asks if ask.talk.ref == "s-dana"]
    assert asked and asked[0].lines[0] == (10.0, "talk across the start")   # (its end; it began at 1:59:40)
    assert len(day.page(day.record(DANA)).talk_cards) == len(asked)


@pytest.mark.parametrize("hold", [0, 150])
@pytest.mark.parametrize("picks", [[DANA, TOVE], []])
def test_a_talk_the_room_moved_him_on_to_begins_where_it_later_heard_it_begin(picks, hold):
    """Merge's verifier of 92133374, item 1 (AS82_1): the room heard Dana's talk begin and never end, the hallway from
    2:28, Tove's talk introduced at 2:45 (said at 2:47). His visit to Tove's, its record, cards and page begin at 2:45:
    nothing of the hallway before it, though the room's stretch had moved him on to Tove's at her slot's start. So
    too when her 2:45 card, of the hallway, is still being written as the word comes (Merge's verifier of edecd034,
    Astra 3 and 4): it stays off her page, and her card clock counts from 2:45."""
    day = Afternoon(picks=picks, every=15 * 60.0)
    day.hold = {at(14, 45): hold, at(14, 45, 30): hold}
    words = lambda when: "dana-named" if when <= at(14, 28) else "hall" if when <= at(14, 45) \
        else "tove-named please welcome Tove Ito" if when <= at(14, 46) else "tove-named"   # noqa: E731
    day.run(at(14), at(15, 25), words, room=[(at(14, 4, 30), said("talk", at(14, 2, 15), "intro", "s-dana")),
                                             (at(14, 47), said("talk", at(14, 45), "intro", "s-tove")),
                                             (at(15, 15), said("between", at(15, 12), "applause"))])
    record = day.record(TOVE)
    assert [v["arrived_at"] for v in record["visits"]] == [iso(at(14, 45))]
    first = next((when, ask.lines[0][1][:4]) for when, ask in day.asks if ask.talk.ref == "s-tove")
    assert first[0] < at(14, 47) and first[1] == "hall"   # (the card the word came after, made of the hallway)
    assert record["lines"] and all(ln["text"].startswith("tove") for ln in record["lines"])
    src = day.page(record)
    assert src.t0 == at(14, 45).timestamp() and all(ln["text"].startswith("tove") for ln in src.lines)
    assert src.talk_cards and all("hall" not in c["lines"][0]["text"] for c in src.talk_cards)


def test_a_card_never_reads_past_the_slot_of_a_talk_the_room_never_heard_end():
    """Merge's verifier of 92133374, item 4 (AS82_4): the room heard Dana's talk begin and never end, and the room
    talks on after her slot. No card request reads a line from after 2:30, as her page stops there."""
    day = Afternoon(picks=[DANA], every=10 * 60.0)
    day.run(at(14), at(15, 5), lambda when: "dana" if when <= at(14, 30) else "hall",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana"))])
    asked = [ask for _, ask in day.asks if ask.talk.ref == "s-dana"]
    assert len(asked) >= 3 and all(text.startswith("dana") for ask in asked for _, text in ask.lines)


@pytest.mark.parametrize("word,until,cards", [("between", at(14, 15), 1), ("qa", at(14, 20), 1),
                                              ("between", at(14, 9), 0)])
def test_a_talk_heard_under_one_interval_gets_one_card_at_its_end_or_question_time(word, until, cards):
    """Merge's verifier of 92133374, items 8a and B5: Dana's talk is heard from 2:05, under one 15-minute interval of
    speech. When the room hears it end, or its question time begin, it gets one card, read from the talk alone, and
    the card is on her page; heard under 5 minutes, none."""
    day = Afternoon(picks=[DANA], every=15 * 60.0)
    said_at = until if word == "between" else at(14, 15)
    event = said("between", said_at, "applause") if word == "between" else said("qa", said_at, "read", "s-dana")
    day.run(at(14), at(14, 40), lambda when: "dana" if at(14, 5) < when <= until else "hall",
            room=[(at(14, 7), said("talk", at(14, 5), "intro", "s-dana")), (said_at + dt.timedelta(minutes=2), event),
                  *([(at(14, 22), said("between", at(14, 20), "applause"))] if word == "qa" else [])])
    asked = [(when, ask) for when, ask in day.asks if ask.talk.ref == "s-dana"]
    assert [(when, ask.final) for when, ask in asked] == [(said_at + dt.timedelta(minutes=2), True)] * cards
    assert all(text.startswith("dana") for _, ask in asked for _, text in ask.lines)
    assert len(day.page(day.record(DANA)).talk_cards) == cards


@pytest.mark.parametrize("ends,cards", [(at(14, 12), [at(14, 15)]), (at(14, 27), [at(14, 17)])])
def test_a_crash_inside_a_heard_talk_keeps_its_end_card_and_never_gives_a_second(ends, cards):
    """Merge's verifier of edecd034, Astra 5: the room heard Dana's talk begin at 2:02, and the server crashed at
    2:08. A 10-minute talk still gets its one card when the room hears it end (said 3 minutes later); a 25-minute
    one that had its card at 2:17 gets no second at its end."""
    day = Afternoon(picks=[DANA], every=15 * 60.0)
    words = lambda when: "dana" if at(14, 2) < when <= ends else "hall"   # noqa: E731
    crash = at(14, 8) if ends < at(14, 20) else at(14, 20)
    day.run(at(14), crash, words, room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana"))])
    day.revive(crash, crash=True)
    day.run(crash + dt.timedelta(seconds=10), at(14, 40), words,
            room=[(ends + dt.timedelta(minutes=3), said("between", ends, "applause"))])
    assert [when for when, ask in day.asks] == cards
    assert all(text.startswith("dana") for _, ask in day.asks for _, text in ask.lines)
    assert len(day.page(day.record(DANA)).talk_cards) == 1


def test_a_card_the_rooms_later_end_leaves_off_the_page_is_followed_by_its_end_card():
    """Merge's verifier of edecd034, follow-up 2: the room heard Dana's talk begin at 2:02; her talk stops at 2:14 and
    the room chats on; her card at 2:17 read the chat; at 2:20 the room says her talk ended at 2:14 (where its talk
    reads stopped, as T1 says it when the next talk is introduced). That card is off her page and counts no more:
    her end card follows, read to 2:14 alone and on her page, and the chat card is not among its earlier cards."""
    day = Afternoon(picks=[DANA], every=15 * 60.0)
    day.run(at(14), at(14, 30), lambda when: "dana" if at(14, 2) < when <= at(14, 14) else "hall",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 20), {**said("between", at(14, 14), "read"), "record_only": True})])
    assert [(when, ask.final) for when, ask in day.asks] == [(at(14, 17), False), (at(14, 20), True)]
    end = day.asks[-1][1]
    assert all(text.startswith("dana") for _, text in end.lines) and end.earlier == ()
    cards = day.page(day.record(DANA)).talk_cards
    assert [c["at"] for c in cards] == [at(14, 20).isoformat()]


def test_cards_of_a_talk_heard_begin_under_his_start_on_the_one_before_stay_on_its_page():
    """Battery 3, AS4, against the verifier's repair of edecd034's Astra 3 by distance: his START on Dana's talk holds
    to her slot's end; the room heard Tove introduced at 2:28 (said at 2:32), so her cards read her talk from 2:28,
    two minutes before his visit to it begins at 2:30. Those lines are of her talk (on Dana's page); her cards stay
    on her page."""
    day = Afternoon(picks=[DANA, TOVE], every=15 * 60.0)
    day.talks.signal(ft.from_item(DANA, PEOPLE), at(14).timestamp())
    day.run(at(14), at(15, 10), lambda when: "dana" if when <= at(14, 28) else "tove" if when <= at(14, 58) else None,
            room=[(at(14), said("talk", at(14), "tap", "s-dana")),
                  (at(14, 32), said("talk", at(14, 28), "intro", "s-tove")),
                  (at(15, 1), said("between", at(14, 58), "applause"))])
    record = day.record(TOVE)
    asked = [ask for _, ask in day.asks if ask.talk.ref == "s-tove"]
    assert asked and [v["arrived_at"] for v in record["visits"] if v["source"] == "room"] == [iso(at(14, 30))]
    assert fa._epoch(record["talk_cards"][0]["heard_from"]) == at(14, 30).timestamp()
    assert len(day.page(record).talk_cards) == len(asked)


@pytest.mark.parametrize("hold", [0, 150])
def test_a_talk_the_room_heard_begin_counts_its_cards_from_there(hold):
    """Merge's verifier of 92133374, B5 (AS82_5): his day has Dana's talk from 2:00, conversation until the room hears
    it begin at 2:15, and the 2:15 card was made of that conversation. Her card clock starts again at 2:15: a card of
    the talk itself before it ends at 2:40, on her page, and the conversation card off it. So too when that card is
    still being written as the room's word comes (Merge's verifier of edecd034, Astra 4: it was counted on her card
    clock, and she got none)."""
    day = Afternoon(picks=[DANA], every=15 * 60.0)
    day.hold = {at(14, 15): hold}
    day.run(at(14), at(14, 50), lambda when: "hall" if when <= at(14, 15) or when > at(14, 40) else "dana",
            room=[(at(14, 17), said("talk", at(14, 15), "intro", "s-dana")),
                  (at(14, 43), said("between", at(14, 40), "applause"))])
    later = [ask for when, ask in day.asks if when > at(14, 17)]
    assert later and all(text.startswith("dana") for ask in later for _, text in ask.lines)
    assert all("hall" not in c["lines"][0]["text"] for ask in later for c in ask.earlier)   # (B2)
    cards = day.page(day.record(DANA)).talk_cards
    assert cards and all("hall" not in c["lines"][0]["text"] for c in cards)


def test_an_introduction_that_cancels_a_reopen_is_no_word_of_the_rooms():
    """T1-17: an introduction cancelling a closed talk's reopen writes a `between` by intro while no talk is on, after
    T1-14's bound too. It changes no stretch, so the talk introduced begins where the room heard it begin."""
    dana, tove = said("talk", at(14, 2), "intro", "s-dana"), said("talk", at(14, 31), "intro", "s-tove")
    cancel = {**said("between", at(14, 31), "intro"), "record_only": True}
    bound = {**said("between", at(14, 30), "applause"), ft.ROOM_BOUND: True}
    for end in (said("between", at(14, 26), "applause"), bound):
        got = ft.room_segments([dana, end, cancel, tove])
        assert got == ft.room_segments([dana, end, tove])
        assert [(s.kind, s.start) for s in got[1:]] == [(ft.CLOCK if end.get(ft.ROOM_BOUND) else "between",
                                                          fa._epoch(end["at"])), ("talk", at(14, 31).timestamp())]


def test_a_reopened_talk_stops_where_the_next_talk_on_its_stage_begins_when_that_is_sooner(monkeypatch):
    early = item("s-early", at(14, 25), at(14, 55), "tove-ito", "Tove Ito", "Small Rooms")
    monkeypatch.setattr(MyDay, "programme", lambda self: [DANA, early, PANEL])
    talks = ft.SessionTalks(None, ft.Day(PEOPLE, myday=MyDay()), PEOPLE)
    dana = ft.from_item(DANA, PEOPLE)
    talks.room_event(said("talk", at(14, 2), "intro", "s-dana"))
    assert talks.room_until(dana, at(14, 2).timestamp()) == at(15, 2).timestamp()   # 30 min from 2:02, and 30 more
    talks.room_event(said("between", at(14, 20), "applause"))
    talks.room_event(said("talk", at(14, 2), "resumed", "s-dana"))
    assert talks.room_until(dana, at(14, 2).timestamp()) == at(14, 25).timestamp()


def test_two_heard_visits_from_one_start_one_still_open_sort_without_error():
    """Astra on 14220ae8, item 3: a reopened visit from the same heard start as a closed one."""
    t0, t1 = at(14, 2).isoformat(), at(14, 20).isoformat()
    record = {"talk": {"starts_at": at(14).isoformat(), "ends_at": at(14, 30).isoformat()},
              "visits": [{"source": "room", "arrived_at": t0, "left_at": None},
                         {"source": "room", "arrived_at": t0, "left_at": t1}]}
    assert fa.heard_spans(record) == [(at(14, 2).timestamp(), at(14, 20).timestamp()), (at(14, 2).timestamp(), None)]
    assert fa.span(record) == (at(14).timestamp(), at(14, 30).timestamp())


def test_a_talk_heard_begin_that_the_programme_cannot_name_ends_the_one_before_there():
    """Dec 4: an introduction the programme knows nothing of (a dinner speech) ran on in the talk before's record
    until its ceiling."""
    day = Afternoon()
    day.run(at(14), at(14, 40), lambda when: "talk" if when <= at(14, 20) else "toast",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 23), said("talk", at(14, 20), "intro"))])
    dana = day.record(DANA)
    assert [(v["arrived_at"], v["left_at"], v["left"]) for v in dana["visits"]] == [
        (iso(at(14, 2)), iso(at(14, 20)), "ended")]
    src = day.page(dana)
    assert src.t1 == at(14, 20).timestamp() and src.lines
    assert all(ln["text"].startswith("talk") for ln in src.lines)
    assert all(f is None for when, f in day.found if when >= at(14, 23))


def test_his_start_holds_against_the_rooms_end_in_its_slot_for_record_card_and_page():
    """Merge's verifier of 14220ae8, item 3 and repair (c): mid-talk applause the room took for the end never ends his
    START's talk, until his END or the room's next heard talk: the visit, the talk cards and the page run to the slot's
    end. The talk after it (his day) takes nothing of Dana's tap stretch or of the word her START held against."""
    day = Afternoon(picks=[DANA, TOVE], every=8 * 60.0)
    dana = ft.from_item(DANA, PEOPLE)
    day.talks.signal(dana, at(14).timestamp())
    day.run(at(14), at(15, 5), lambda when: "talk" if when <= at(14, 30) else "hall",
            room=[(at(14), said("talk", at(14), "tap", "s-dana")),
                  (at(14, 23), said("between", at(14, 20), "applause"))])
    record = day.record(DANA)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in record["visits"]] == [
        ("signal", iso(at(14)), iso(at(14, 30)), "ended")]
    assert all(f == (dana, "signal") for when, f in day.found if at(14, 23) <= when < at(14, 30))
    assert [when for when, ask in day.asks if ask.talk.ref == "s-dana"] == [at(14, 8), at(14, 16), at(14, 24)]
    src = day.page(record)
    assert (src.t0, src.t1) == (at(14).timestamp(), at(14, 30).timestamp())
    assert len(src.lines) == 60 and all(ln["text"].startswith("talk") for ln in src.lines)
    tove = day.record(TOVE)
    assert [v["source"] for v in tove["visits"]] == ["my_day"] and day.page(tove).blank
    assert all(ask.talk.ref == "s-dana" for _, ask in day.asks)
    # once T1 says the talk went on (`resumed`, his tap's talk), the stretch is the talk's again: one stretch
    day.said(said("talk", at(14), "resumed", "s-dana"))
    assert [(s.kind, s.end) for s in day.talks.room] == [("tap", None)]


@pytest.mark.parametrize("picks,words,talk,end,revived", [
    ([DANA], "talk", "s-dana", said("between", at(14, 12, 30), "read"), at(14, 26)),   # a drift end, said late
    ([DANA], "talk", "s-dana", said("between", at(14, 20), "thanks"), at(14, 25)),      # a thanked end
    ([], "dana-named", None, said("between", at(14, 20), "thanks"), at(14, 25)),        # names only, unnamed talk
])
def test_a_revived_session_never_opens_again_the_talk_the_room_ended(picks, words, talk, end, revived):
    """Merge's verifier of 2cb75b3c, item 1: a restart after the room's end read the events before the records, so
    nothing marked the talk it ended; his day or the names found it again in its slot, and a zero-length visit (and a
    card) came every tick."""
    day = Afternoon(picks=picks)
    over = dt.datetime.fromisoformat(end["at"])
    where = lambda when: words if when <= over else "hall"   # noqa: E731
    room = [(at(14, 4, 30), said("talk", at(14, 2, 30), "intro", talk)), (over + dt.timedelta(minutes=3), end)]
    day.run(at(14), revived, where, room=room)
    day.revive(revived)
    day.run(revived + dt.timedelta(seconds=10), at(14, 45), where)
    visits = day.record(DANA)["visits"]
    assert [v for v in visits if v["arrived_at"] == v["left_at"]] == [] and len(visits) <= 2
    assert all(f is None for when, f in day.found if when > revived)
    assert len([c for c in day.closed if c[1]["source"] != "heard"]) <= 1


def test_a_talk_the_room_never_heard_end_reaches_its_page_no_further_than_its_slot():
    """Merge's verifier of 2cb75b3c, item 2: no cue, so the room would close it only on a drift some minutes on; he
    ended the session first, and the page kept his conversation to his End. The next talk heard begin bounds an
    overrun, as an end it heard does."""
    day = Afternoon(picks=[DANA])
    day.run(at(14), at(14, 36), lambda when: "talk" if when <= at(14, 28) else "hall",
            room=[(at(14, 4, 30), said("talk", at(14, 2, 30), "intro", "s-dana"))])
    day.att.stop(at(14, 36))
    record = day.record(DANA)
    assert [(v["source"], v["left_at"], v["left"]) for v in record["visits"] if v["source"] == "room"] == [
        ("room", iso(at(14, 36)), "stopped")]
    src = day.page(record)
    assert src.t1 == at(14, 30).timestamp() and sum(ln["text"].startswith("hall") for ln in src.lines) <= 4
    # an overrun the room heard end, or heard the next talk begin after, is the talk's
    for word in (said("between", at(14, 34), "thanks"), said("talk", at(14, 34), "intro", "s-tove")):
        stretches = ft.room_segments([said("talk", at(14, 2, 30), "intro", "s-dana"), word])
        assert ft.room_on(stretches, "s-dana", at(14, 30).timestamp(), at(14).timestamp())[0] == (
            at(14, 2, 30).timestamp(), at(14, 34).timestamp())
    # one it heard begin after its slot runs its slot's length from there
    stretches = ft.room_segments([said("talk", at(14, 40), "intro", "s-dana")])
    assert ft.room_on(stretches, "s-dana", at(14, 30).timestamp(), at(14).timestamp()) == [
        (at(14, 40).timestamp(), at(15, 10).timestamp())]


def test_applause_in_the_last_minutes_of_his_starts_slot_ends_its_page_though_the_visit_holds():
    """What he says after the talk's real end is his own, START or no END."""
    day = Afternoon(picks=[DANA], sid="s2")
    dana = ft.from_item(DANA, PEOPLE)
    day.talks.signal(dana, at(14).timestamp())
    day.run(at(14), at(14, 40), lambda when: "talk" if when <= at(14, 27) else "hall",
            room=[(at(14), said("talk", at(14), "tap", "s-dana")),
                  (at(14, 30), said("between", at(14, 27), "applause"))])
    record = day.record(DANA)
    assert [v["left_at"] for v in record["visits"] if v["session"] == "s2"] == [iso(at(14, 30))]
    src = day.page(record)
    assert src.t1 == at(14, 27).timestamp() and all(ln["text"].startswith("talk") for ln in src.lines)


def test_his_end_in_a_talk_only_the_room_found_is_its_end_and_his_day_never_reopens_it():
    """The Dec 4 replay at 0657294: no START, so his END reached the talks only as the room's word; his day found the
    talk again in its slot, and its visit opened and closed at the word every tick."""
    day = Afternoon(picks=[DANA])
    day.run(at(14), at(14, 40), lambda when: "talk" if when <= at(14, 20) else "hall",
            room=[(at(14, 4), said("talk", at(14, 2), "applause")),
                  (at(14, 20), said("between", at(14, 20), "tap"))])
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in day.record(DANA)["visits"]] == [
        ("my_day", iso(at(14)), iso(at(14, 2)), "heard"), ("room", iso(at(14, 2)), iso(at(14, 20)), "signal")]
    assert all(f is None for when, f in day.found if when > at(14, 20))
    # the room's applause after a talk found by his day ends it for his day too, without a loop
    day = Afternoon(picks=[DANA, TOVE], started=at(14, 25))
    dana = ft.from_item(DANA, PEOPLE)
    day.talks.signal(dana, at(14).timestamp())
    day.run(at(14), at(15, 20), lambda when: "talk",
            room=[(at(14), said("talk", at(14), "tap", "s-dana")),
                  (at(14, 58), said("between", at(14, 55), "applause"))])
    tove = day.record(TOVE)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in tove["visits"]] == [
        ("my_day", iso(at(14, 30)), iso(at(14, 55)), "ended")]


def test_a_talk_the_room_heard_naming_none_of_the_programme_is_his_pick_from_its_heard_start():
    day = Afternoon(picks=[DANA])
    day.run(at(13, 59), at(14, 45), between(at(14, 10), at(14, 40)),
            room=[(at(14, 12), said("talk", at(14, 10), "applause")),
                  (at(14, 43), said("between", at(14, 40), "read"))])
    heard = [v for v in day.record(DANA)["visits"] if v["source"] == "room"]
    assert [(v["arrived_at"], v["left_at"]) for v in heard] == [(iso(at(14, 10)), iso(at(14, 40)))]
    assert all(ln["text"].startswith("talk") for ln in day.page(day.record(DANA)).lines)


def test_with_nothing_said_by_the_room_his_talks_are_found_as_before():
    day = Afternoon(picks=[DANA])
    day.run(at(13, 59), at(14, 31), lambda when: "talk")
    assert day.talks.room_now() is None
    assert [(v["source"], v["left"]) for v in day.record(DANA)["visits"]] == [("my_day", "ended")]


def test_a_page_never_holds_a_stretch_the_room_said_was_no_talk(home):
    """A record from before the room's word reached it (or from any other path) still keeps to it in its page: the
    sessions' events are read when the page is made."""
    lines = [{"start": (at(14, 0, 30) + dt.timedelta(minutes=m)).isoformat(),
              "end": (at(14, 0, 55) + dt.timedelta(minutes=m)).isoformat(), "who": "stage",
              "text": f"{'hall' if 10 <= m < 20 else 'talk'} {m} {WORDS}"} for m in range(30)]
    record = {"id": "2026-12-06-1400-stage-1",
              "talk": {"title": "Gradient Weather", "stage": "Stage 1", "starts_at": at(14).isoformat(),
                       "ends_at": at(14, 30).isoformat(), "speakers": [{"slug": "dana-reyes", "name": "Dana Reyes"}]},
              "visits": [{"id": "s9-1", "session": "s9", "arrived_at": at(14).isoformat(),
                          "left_at": at(14, 30).isoformat(), "source": "my_day", "left": "ended"}],
              "arrived_at": at(14).isoformat(), "left_at": at(14, 30).isoformat(), "finished": True,
              "lines": lines, "gaps": [], "chatham": False}
    events(home, "s9", said("talk", at(13, 55), "intro", "s-dana"), said("between", at(14, 10), "thanks"),
           said("talk", at(14, 20), "tap", "s-dana"))
    heard = pages.heard_by_session(record, home)
    assert heard == {"s9": [(at(13, 55).timestamp(), at(14, 10).timestamp()), (at(14, 20).timestamp(), float("inf"))]}
    src = pages.Source(record, None, heard)
    assert [ln["text"].split()[:2] for ln in src.lines] == [["talk", str(m)] for m in range(30) if not 10 <= m < 20]
    assert [(g["start"], g["end"], g["why"]) for g in src.gaps] == [(600.0, 1200.0, "no_talk")]
    assert "no talk was under way" in pages.user_turn(src, None)
    # made as the server makes it: the events read, the stretch of no talk kept out of what the page is made from
    made = pages.make(record, home, model_name="fake")
    kept = json.loads((pages.page_dir(record["id"], home) / "source.json").read_text())
    assert made["state"] in ("made", "failed") and len(kept["lines"]) == 20
    assert not any(x["text"].startswith("hall") for x in kept["lines"])
    assert [g["why"] for g in kept["gaps"]] == ["no_talk"]
    again = pages.Source(kept)                                 # a render reads it back alike
    assert [x["text"] for x in again.lines] == [x["text"] for x in src.lines] and again.gaps == src.gaps
    # the room said no talk from the start: no line reaches it, and no page is made
    src = pages.Source(record, None, {"s9": []})
    assert src.lines == [] and src.words == 0
    # a session id that is no plain name is never a path to read: nothing of it is used
    assert pages.heard_by_session({"visits": [{"session": "../s9"}, {"session": "*"}]}, home) == {
        "../s9": [], "*": []}


def events(home, sid, *rows):
    folder = home / "personal" / "sessions" / "2026-12-06" / sid
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "events.jsonl").open("a") as f:
        f.write("".join(json.dumps(e) + "\n" for e in rows))


def test_each_sessions_word_cuts_its_own_lines_only(home):
    """Astra and Merge's verifier of 14220ae8, items 1, 6, 7: a page spans every visit; a line of a session the room
    spoke in reaches it only from a stretch that session's room said a talk was on (never before its first word: his
    pick's hallway); one session's word never cuts another's; a session it said nothing in keeps its visits."""
    def line(sid, m, word):
        return {"start": (at(14, m) - dt.timedelta(seconds=25)).isoformat(), "end": at(14, m).isoformat(),
                "who": "unknown", "text": f"{word} {sid} {m} {WORDS}", "session": sid, "id": f"{sid}-{m}"}

    record = {"id": "2026-12-06-1400-stage-1",
              "talk": {"title": "Gradient Weather", "stage": "Stage 1", "starts_at": at(14).isoformat(),
                       "ends_at": at(14, 30).isoformat(), "speakers": []},
              "visits": [{"id": "s1-1", "session": "s1", "arrived_at": at(14).isoformat(),
                          "left_at": at(14, 10).isoformat(), "source": "my_day", "left": "signal"},
                         {"id": "s2-1", "session": "s2", "arrived_at": at(14, 12).isoformat(),
                          "left_at": at(14, 20).isoformat(), "source": "my_day", "left": "stopped"},
                         {"id": "s3-1", "session": "s3", "arrived_at": at(14, 21).isoformat(),
                          "left_at": at(14, 30).isoformat(), "source": "my_day", "left": "ended"}],
              "arrived_at": at(14).isoformat(), "left_at": at(14, 30).isoformat(), "finished": True, "gaps": [],
              "lines": [line("s1", m, "hall" if m <= 3 else "talk" if m <= 9 else "after") for m in range(1, 11)]
              + [line("s2", m, "talk" if m <= 18 else "after") for m in range(13, 21)]
              + [line("s3", m, "talk") for m in range(22, 30)],
              "talk_cards": [{"id": "c1", "at": at(14, 6).isoformat(), "session": "s1", "lines": []},
                             {"id": "c4", "at": at(14, 8).isoformat(), "session": "s1", "lines": [],
                              "heard_from": at(14, 3, 10).isoformat(), "heard_to": at(14, 8).isoformat()},
                             {"id": "c2", "at": at(14, 19, 30).isoformat(), "lines": []},   # s2's, by its visit
                             {"id": "c3", "at": at(14, 25).isoformat(), "lines": []}], "chatham": False}
    events(home, "s1", said("talk", at(14, 3), "intro", "s-dana"), said("between", at(14, 9), "tap"))
    events(home, "s2", said("between", at(14, 18), "applause"))   # it never heard her begin: on until it heard the end
    heard = pages.heard_by_session(record, home)                  # (s3: the room off, nothing said)
    assert heard == {"s1": [(at(14, 3).timestamp(), at(14, 9).timestamp())],
                     "s2": [(float("-inf"), at(14, 18).timestamp())], "s3": None}
    src = pages.Source(record, None, heard)
    assert [ln["text"].split()[:3] for ln in src.lines] == (
        [["talk", "s1", str(m)] for m in range(4, 10)] + [["talk", "s2", str(m)] for m in range(13, 19)]
        + [["talk", "s3", str(m)] for m in range(22, 30)])
    assert (src.t0, src.t1) == (at(14, 3).timestamp(), at(14, 30).timestamp())
    assert [(src.clock(g["start"]), src.clock(g["end"]), g["why"]) for g in src.gaps] == [
        ("2:09 PM", "2:12 PM", "no_talk"), ("2:18 PM", "2:21 PM", "no_talk")]
    # a card that says what it read stands on that; one that does not (kept before T1b said) counts from its visit's
    # arrival, here before s1's room heard the talk begin (Merge's verifier of 92133374, Astra 3)
    assert [c["at"] for c in src.talk_cards] == [at(14, 8).isoformat(), at(14, 25).isoformat()]
    assert pages.Source(json.loads(json.dumps(src.kept()))).lines == src.lines


def test_while_the_room_says_no_talk_his_day_keeps_the_record_and_nothing_of_it_reaches_a_card_or_page():
    """Merge's verifier of 14220ae8, item 5 (K3): Dana's talk ended on applause; Tove's began unintroduced. His pick
    keeps Tove's record as before; no talk card and no page line come from the stretch the room said was no talk."""
    day = Afternoon(picks=[DANA, TOVE], every=5 * 60.0)
    day.run(at(14), at(15, 5), lambda when: "dana" if when <= at(14, 28) else "tove",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 31), said("between", at(14, 28), "applause"))])
    tove = day.record(TOVE)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in tove["visits"]] == [
        ("my_day", iso(at(14, 30)), iso(at(15)), "ended")]
    assert all(ask.talk.ref == "s-dana" for _, ask in day.asks)
    assert day.page(tove).lines == [] and day.page(tove).blank
    assert all(f is not None and f[0].ref == "s-tove" for when, f in day.found if at(14, 31) <= when < at(15))


def test_a_talk_begun_on_reads_alone_naming_none_reaches_the_page_and_never_a_card():
    """(D3, Dec 6, 11:00) As above, then the room's reads begin a talk naming none at 2:34 (parallel talks on, his
    stage unknown: he walked into one of them late) and it ends on thanks at 2:57, record only. His pick keeps the
    record and no talk card comes of it, as with no word: the talk his day found may not be the one heard. The page
    holds that stretch's lines and no others (the page's check then says which talk they were)."""
    day = Afternoon(picks=[DANA, TOVE], every=5 * 60.0)
    day.run(at(14), at(15, 5), lambda when: "dana" if when <= at(14, 28) else "tove",
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(14, 31), said("between", at(14, 28), "applause")),
                  (at(14, 40), {**said("talk", at(14, 34), "read"), "record_only": True}),
                  (at(14, 59), {**said("between", at(14, 57), "thanks"), "record_only": True})])
    tove = day.record(TOVE)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in tove["visits"]] == [
        ("my_day", iso(at(14, 30)), iso(at(15)), "ended")]
    assert all(ask.talk.ref == "s-dana" for _, ask in day.asks)
    assert not day.talks.unnamed                           # its end passed over too
    src = day.page(tove)
    assert [ln["text"] for ln in src.lines][0] == "tove 14:34:30" and src.lines[-1]["text"] == "tove 14:57:00"


def test_a_missed_introduction_moves_the_rooms_talk_on_at_the_slots_end():
    """Merge's verifier of 14220ae8, item 5 (A5): the room named Dana's talk and never heard it end; Tove's began
    unintroduced after a short changeover. Once Dana's slot has been over 8 minutes, the stretch is Tove's from
    Dana's slot's end, and Dana's page never holds Tove's talk."""
    day = Afternoon(picks=[DANA, TOVE])
    day.run(at(14), at(15, 10), lambda when: "dana" if when <= at(14, 30) else "tove" if when <= at(14, 58) else None,
            room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana")),
                  (at(15, 1), said("between", at(14, 58), "applause"))])
    dana, tove = day.record(DANA), day.record(TOVE)
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in dana["visits"]] == [
        ("my_day", iso(at(14)), iso(at(14, 2)), "heard"), ("room", iso(at(14, 2)), iso(at(14, 30)), "switched")]
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in tove["visits"]] == [
        ("room", iso(at(14, 30)), iso(at(14, 58)), "ended")]
    assert all(ln["text"].startswith("dana") for ln in day.page(dana).lines)
    assert all(ln["text"].startswith("tove") for ln in day.page(tove).lines)


def test_a_visit_closed_quiet_while_the_room_says_its_talk_is_on_opens_again_only_at_a_line():
    """Merge's verifier of 14220ae8, item 1 (K5): ten minutes with no line close a room visit; it opens again at the
    next line heard in the slot, never at once and never empty, and not at all once the slot is over."""
    day = Afternoon(picks=[DANA])
    day.run(at(14), at(14, 50), lambda when: "talk" if when <= at(14, 8) or at(14, 21) <= when <= at(14, 24)
            else None, room=[(at(14, 4), said("talk", at(14, 2), "intro", "s-dana"))])
    assert [(v["source"], v["arrived_at"], v["left_at"], v["left"]) for v in day.record(DANA)["visits"]] == [
        ("my_day", iso(at(14)), iso(at(14, 2)), "heard"), ("room", iso(at(14, 2)), iso(at(14, 8)), "quiet"),
        ("room", iso(at(14, 19, 30)), iso(at(14, 24)), "quiet")]


def test_a_page_waits_for_the_rooms_word_while_the_room_may_speak(home, monkeypatch):
    """Astra on 14220ae8, item 2: the room's word comes minutes after the moment it names, and may move the record."""
    from familiar import room_talk as rt
    record = {"version": 1, "id": "2026-12-06-1400-stage-1", "finished": True, "kept": None,
              "talk": {"title": "Gradient Weather", "starts_at": at(14).isoformat(), "ends_at": at(14, 30).isoformat()},
              "visits": [{"id": "s1-1", "session": "s1", "arrived_at": at(14).isoformat(),
                          "left_at": at(14, 31).isoformat()}]}
    fa.save(record)
    monkeypatch.setenv(rt.SWITCH, "on")
    assert pages.due(now=at(14, 38).timestamp()) == []
    assert [r["id"] for r in pages.due(now=at(14, 39).timestamp())] == [record["id"]]
    monkeypatch.delenv(rt.SWITCH)
    assert [r["id"] for r in pages.due(now=at(14, 31).timestamp())] == [record["id"]]


# --- the server --------------------------------------------------------------------------------------------------

def test_the_rooms_word_reaches_the_sessions_talks_live_and_as_written(tmp_path, monkeypatch):
    """`room_act` writes the `room_talk` event and gives the session's talks the same row; a revived session's talks
    read the same stretches back from its events file."""
    import asyncio

    from test_w8_answers import open_session, run

    from familiar import engines, server
    from familiar import room_talk as rt

    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]

        async def quiet(change) -> None:
            return None

        live.room_offer = quiet                            # what the session does about it is T1's, not this test's
        await live.room_act(rt.Change("talk", 20.0, at(14, 5), "intro", "between", talk="s-dana"))
        await live.room_act(rt.Change("between", 1900.0, at(14, 37), "applause", "talk"))
        got["live"] = list(live.talks.room)
        got["written"] = ft.room_segments(live.session.rows(server.EVENTS))
        revived = ft.SessionTalks(None, ft.Day(PEOPLE, myday=MyDay()), PEOPLE)
        revived.room_restore(live.session.rows(server.EVENTS))
        got["revived"] = revived.room
        await phone.send_json({"type": "stop"})
        await asyncio.sleep(0)

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert [(s.kind, s.start, s.end, s.talk) for s in got["live"]] == [
        ("talk", at(14, 5).timestamp(), at(14, 37).timestamp(), "s-dana"),
        ("between", at(14, 37).timestamp(), None, None)]
    assert got["written"] == got["live"] == got["revived"]
