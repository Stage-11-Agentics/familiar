"""D3 Page Names: a page carries the name of the talk its transcript is (PROTOCOL.md, "D3: a page names the talk it
heard"). One model call (stood in for here) reads the page's transcript against the talk its record names and the
programme's other talks then; a page whose content is another talk is never offered under the name it contradicts.
Made-up people and talks; no network, no model."""
import asyncio
import datetime as dt
import fcntl
import json
import threading
from pathlib import Path

import pytest

from familiar import attended as fattended
from familiar import pages

Z = dt.timezone(dt.timedelta(hours=-8))
A_ID, B_ID = "2026-12-06-1030-stage-1", "2026-12-06-1030-stage-2"
INTRO = "Please welcome Ivo Strand, who will talk about lattice gardens."
HALL = "the frame decides which shoots get light"
SPEECH = ("A lattice garden grows along the frame you give it and the frame decides which shoots get light so we "
          "measured how often a shoot that started late still reached the top of the frame")


def at(h, m, s=0):
    return (dt.datetime(2026, 12, 6, h, m, tzinfo=Z) + dt.timedelta(seconds=s)).isoformat()


def slot(id_, start, end, stage, title, slug):
    return {"id": id_, "date": "2026-12-06", "start": start, "end": end, "kind": "talk", "title": title,
            "stage": stage, "slugs": [slug], "hosts": [], "url": f"https://example.test/schedule/{id_}"}


SCHEDULE = {"sessions": [slot(11, "10:30", "11:00", "Stage 1", "Tidal Memory", "orla-penhallow"),
                         slot(12, "10:30", "11:00", "Stage 2", "Lattice Gardens", "ivo-strand"),
                         slot(13, "11:00", "11:30", "Stage 2", "Slow Signals", "mira-okafor")]}
PEOPLE = {"people": [{"name": "Orla Penhallow", "slug": "orla-penhallow"},
                     {"name": "Ivo Strand", "slug": "ivo-strand"},
                     {"name": "Mira Okafor", "slug": "mira-okafor"}]}


def record(rid=A_ID, **over):
    lines = [{"start": at(10, 31, 0), "end": at(10, 31, 6), "who": "unknown", "text": INTRO, "session": "s1",
              "id": "t1"}]
    lines += [{"start": at(10, 31, 20 + i * 30), "end": at(10, 31, 45 + i * 30), "who": "unknown", "text": SPEECH,
               "session": "s1", "id": f"t{i + 2}"} for i in range(10)]
    rec = {"version": 1, "id": rid,
           "talk": {"key": f"{at(10, 30)} Stage 1", "title": "Tidal Memory", "stage": "Stage 1",
                    "starts_at": at(10, 30), "ends_at": at(11, 0), "schedule_id": "11", "track": "", "kind": "talk",
                    "speakers": [{"slug": "orla-penhallow", "name": "Orla Penhallow", "links": []}]},
           "visits": [{"id": "s1-1", "session": "s1", "session_started_at": at(10, 0), "arrived_at": at(10, 31),
                       "left_at": at(10, 37), "source": "heard", "left": "ended", "off": []}],
           "kept": None, "card_ids": ["c9"], "lines": lines, "gaps": [], "chatham": False, "no_ais": [],
           "talk_cards": [{"id": "c4", "at": at(10, 35), "question": "Ask Orla about tides.", "session": "s1",
                           "lines": [{"agent": "gregorovich", "text": "What does a tide remember?"}]}],
           "arrived_at": at(10, 31), "left_at": at(10, 37), "finished": True}
    rec.update(over)
    return rec


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "people.json").write_text(json.dumps(PEOPLE))
    (tmp_path / "schedule.json").write_text(json.dumps(SCHEDULE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    monkeypatch.setenv("FAMILIAR_EVENT", "the Harbor Conference")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(11, 10))
    monkeypatch.setenv("FAMILIAR_ROOM_TALK", "off")
    for name in ("FAMILIAR_SCHEDULE", "FAMILIAR_PAGES", "FAMILIAR_PAGES_HOST"):
        monkeypatch.delenv(name, raising=False)
    pages._SENT.clear()
    return tmp_path / "home"


class Model:
    """Stands in for both calls: the check (its verdict, or an exception) and the page (a page made from the heard
    lines alone, as `serve --stub` makes one)."""

    def __init__(self, monkeypatch, **verdict):
        self.verdict, self.checks, self.pages = verdict, [], []
        monkeypatch.setattr(pages, "ask_check", self.check, raising=False)
        monkeypatch.setattr(pages, "ask", self.page)

    def check(self, request):
        self.checks.append(request)
        if isinstance(self.verdict.get("raise"), BaseException):
            raise self.verdict["raise"]
        return json.dumps(self.verdict), {"input_tokens": 900, "output_tokens": 40}

    def page(self, request):
        self.pages.append(request)
        turn = request["messages"][0]["content"]
        talk = {**record()["talk"], "title": "Lattice Gardens", "speakers": [{"slug": "ivo-strand",
                                                                             "name": "Ivo Strand", "links": []}]} \
            if "Lattice" in turn else record()["talk"]
        rec = record(talk=talk, chatham="Chatham House" in request["system"][0]["text"])
        return json.dumps(pages.fake_doc(pages.Source(rec))), {"input_tokens": 1000, "output_tokens": 500}


def write(rec, home):
    fattended.save(rec, home)
    return rec


def test_a_page_heard_as_the_other_stages_talk_moves_its_record_and_never_offers_the_named_one(home, monkeypatch):
    model = Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="The host introduces Ivo Strand.")
    rec = write(record(), home)
    state = pages.make(rec, home)
    assert state["state"] == "skipped" and state["reason"] == "refiled" and state["refiled_to"] == B_ID, state
    assert model.pages == [] and len(model.checks) == 1                      # nothing composed under the named talk
    turn = model.checks[0]["messages"][0]["content"]
    assert "Tidal Memory" in turn.split("</named>")[0] and "id 12: Stage 2" in turn and "id 13: Stage 2" in turn
    assert "id 11" not in turn and INTRO in turn
    old, new = (fattended.load(fattended.folder(home) / f"{i}.json") for i in (A_ID, B_ID))
    assert old["kept"] is False and old["refiled_to"] == B_ID
    assert new["talk"]["title"] == "Lattice Gardens" and new["talk"]["schedule_id"] == "12"
    assert [s["name"] for s in new["talk"]["speakers"]] == ["Ivo Strand"] and new["refiled_from"] == A_ID
    assert new["lines"] == old["lines"] and new["visits"] == old["visits"] and new["talk_cards"] == []
    assert new["kept"] is None and new["kept_at"] is None and new["card_ids"] == []        # as a refile by hand
    assert "Lattice Gardens" in new["refiled_note"] and "refiled_to" not in new
    assert [r["id"] for r in pages.due(home)] == [B_ID]                      # the old record is owed nothing now
    model.verdict = {"verdict": "named", "talk": None, "line": None, "why": "Ivo Strand is introduced."}
    made = pages.make(new, home)
    assert made["state"] == "made" and made["title"] == "Lattice Gardens" and made["speakers"] == ["Ivo Strand"]
    assert "Tidal" not in pages.card_text(made) and "Orla" not in pages.card_text(made)
    rows = [json.loads(x) for x in (pages.folder(home) / "requests.jsonl").read_text().splitlines()]
    assert [r["trigger"] for r in rows] == ["page_check", "page_check", "page"]


def test_neither_the_named_talk_nor_another_is_never_offered(home, monkeypatch):
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A hallway conversation.")
    rec = write(record(), home)
    state = pages.make(rec, home)
    assert state["state"] == "skipped" and state["reason"] == "not_this_talk" and state["heard_as"] is None
    assert model.pages == [] and fattended.load(fattended.folder(home) / f"{A_ID}.json")["kept"] is None
    assert pages.read_state(A_ID, home)["state"] == "skipped" and pages.due(home) == []
    # a talk the programme does not hold near then is not one to move to: not offered, nothing moved
    model.verdict = {"verdict": "other", "talk": "99", "line": INTRO, "why": "Someone else."}
    rec2 = write(record("2026-12-06-1030-stage-x"), home)
    assert pages.make(rec2, home)["reason"] == "not_this_talk"
    assert not (fattended.folder(home) / f"{B_ID}.json").exists()


def test_a_verdict_on_words_the_transcript_does_not_hold_makes_the_page_marked_to_check(home, monkeypatch):
    model = Model(monkeypatch, verdict="other", talk="12", line="Please welcome our next speaker, Ivo",
                  why="Introduced.")
    rec = write(record(), home)
    state = pages.make(rec, home)
    assert state["state"] == "made" and state["title"] == "Tidal Memory" and len(model.pages) == 1
    assert state["heard_check"]["verdict"] == "unclear" and state["unsure"] == 2      # the fake page's one, and this
    doc = json.loads((pages.page_dir(A_ID, home) / "doc.json").read_text())
    assert doc["check"][0] == {"at": "00:00", "heard": "Tidal Memory", "why": pages.UNSURE_TALK}
    assert "2 names to check" in pages.card_text(state)
    assert not (fattended.folder(home) / f"{B_ID}.json").exists()


def test_a_talk_in_another_slot_or_one_with_a_record_is_never_moved_to(home, monkeypatch):
    nxt = "Next up, Mira Okafor on slow signals."
    Model(monkeypatch, verdict="other", talk="13", line=nxt, why="Slow Signals.")
    rec = write(record(lines=record()["lines"] + [{"start": at(10, 36, 50), "end": at(10, 36, 55), "who": "unknown",
                                                   "text": nxt, "session": "s1", "id": "t20"}]), home)
    state = pages.make(rec, home)
    assert state["reason"] == "not_this_talk" and state["heard_as"] == "13"
    assert fattended.load(fattended.folder(home) / f"{A_ID}.json")["kept"] is None
    Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="Introduced.")
    write(record(B_ID, talk={**record()["talk"], "stage": "Stage 2", "title": "Lattice Gardens",
                             "schedule_id": "12"}), home)
    rec2 = write(record("2026-12-06-1030-main-hall"), home)
    assert pages.make(rec2, home)["reason"] == "not_this_talk"               # its record is there: no merge
    assert fattended.load(fattended.folder(home) / f"{B_ID}.json")["talk"]["title"] == "Lattice Gardens"


def test_named_and_a_check_that_failed_make_the_page(home, monkeypatch):
    Model(monkeypatch, verdict="named", talk=None, line=None, why="Orla speaks.")
    state = pages.make(write(record(), home), home)
    assert state["state"] == "made" and state["heard_check"]["verdict"] == "named" and state["unsure"] == 1
    model = Model(monkeypatch, **{"raise": TimeoutError("the stream dropped")})
    rid = "2026-12-06-1030-stage-9"
    state = pages.make(write(record(rid), home), home)
    assert state["state"] == "made" and state["heard_check"]["verdict"] == "unclear" and state["unsure"] == 2
    row = [json.loads(x) for x in (pages.folder(home) / "requests.jsonl").read_text().splitlines()][-2]
    assert row["trigger"] == "page_check" and row["ok"] is False and "TimeoutError" in row["problems"][0]
    assert len(model.pages) == 1


def test_a_retry_keeps_the_first_answer(home, monkeypatch):
    model = Model(monkeypatch, verdict="named", talk=None, line=None, why="Orla speaks.")
    monkeypatch.setattr(pages, "ask", lambda request: (_ for _ in ()).throw(TimeoutError("dropped")))
    rec = write(record(), home)
    state = pages.make(rec, home)
    assert state["state"] == "waiting" and len(model.checks) == 1
    monkeypatch.setattr(pages, "ask", model.page)
    again = pages.make(rec, home, prior=pages.read_state(A_ID, home))
    assert again["state"] == "made" and len(model.checks) == 1                # asked once a page


def test_a_page_made_before_the_check_is_checked_once_and_comes_down_before_anyone_shares_it(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    model = Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="Introduced.")
    shared_id, kept_id = "2026-12-06-1030-stage-7", "2026-12-06-1030-stage-8"
    for rid in (A_ID, shared_id, kept_id):
        assert pages.make(write(record(rid), home), home)["state"] == "made"
    assert model.checks == [] and "heard_check" not in pages.read_state(A_ID, home)
    st = pages.read_state(shared_id, home)
    pages.write_state({**st, "shared_at": "2026-12-06T10:50:00-08:00", "put_at": "2026-12-06T10:50:00-08:00"}, home)
    assert pages.recheck(home) is None                                        # off: nothing
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    assert pages.recheck(home) == A_ID
    down = pages.read_state(A_ID, home)
    assert down["state"] == "down" and down["down_reason"] == "refiled" and down["refiled_to"] == B_ID
    assert fattended.load(fattended.folder(home) / f"{A_ID}.json")["refiled_to"] == B_ID
    model.verdict = {"verdict": "named", "talk": None, "line": None, "why": "Orla speaks."}
    assert pages.recheck(home) == kept_id                                     # the shared page is never asked about
    assert pages.read_state(kept_id, home)["state"] == "made"
    assert pages.read_state(kept_id, home)["heard_check"]["verdict"] == "named"
    assert pages.recheck(home) is None and len(model.checks) == 2             # each once
    assert pages.read_state(shared_id, home)["state"] == "made"


def test_the_maker_checks_new_pages_and_old_ones_in_its_pass(home, monkeypatch):
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A conversation.")
    monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
    write(record(), home)
    asyncio.run(pages.tick(None, home))
    assert pages.read_state(A_ID, home)["reason"] == "not_this_talk" and model.pages == []


def test_off_unless_on_never_under_the_chatham_house_rule_and_a_bad_value_stops_serve(home, monkeypatch):
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="x")
    monkeypatch.delenv("FAMILIAR_PAGES_CHECK")
    state = pages.make(write(record(), home), home)
    assert state["state"] == "made" and "heard_check" not in state and model.checks == []
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    rid = "2026-12-06-1030-stage-5"
    state = pages.make(write(record(rid, chatham=True), home), home)
    assert state["state"] == "made" and state["heard_check"]["verdict"] == "unchecked" and model.checks == []
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "maybe")
    with pytest.raises(ValueError):
        pages.check()


def test_a_page_made_before_the_check_that_it_cannot_confirm_opens_on_it_before_a_share(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    model = Model(monkeypatch, verdict="unclear", talk=None, line=None, why="No one is introduced.")
    before = pages.make(write(record(), home), home)
    assert before["state"] == "made" and before["unsure"] == 1
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    assert pages.recheck(home) == A_ID and pages.recheck(home) is None and len(model.checks) == 1
    after = pages.read_state(A_ID, home)
    assert after["state"] == "made" and after["unsure"] == 2 and after["token"] == before["token"]
    mine = (pages.page_dir(A_ID, home) / "private.html").read_text()
    assert pages.UNSURE_TALK in mine and pages.UNSURE_TALK not in (pages.page_dir(A_ID, home) / "page.html").read_text()


def test_a_move_on_words_that_name_neither_title_nor_speaker_is_unsure_never_a_move(home, monkeypatch):
    model = Model(monkeypatch, verdict="other", talk="12", line=HALL, why="It sounds like the other talk.")
    state = pages.make(write(record(), home), home)
    assert state["state"] == "made" and state["heard_check"]["verdict"] == "unclear" and len(model.pages) == 1
    assert not (fattended.folder(home) / f"{B_ID}.json").exists()
    assert fattended.load(fattended.folder(home) / f"{A_ID}.json")["kept"] is None


def test_a_page_the_speaker_has_seen_is_never_checked(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A conversation.")
    pages.make(write(record(), home), home)
    pages.mark_seen(A_ID, 0, home)
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    assert pages.recheck(home) is None and model.checks == []
    assert pages.read_state(A_ID, home)["state"] == "made"


# --- the -2 repair (Merge's verifier of 422a7926: Astra on 51c3fc27, items 1, 3, 4; the Captain's question 3) --------

C_ID = "2026-12-06-1100-stage-2"
ASIDE = "As Orla Penhallow said this morning, tidal memory is the frame we keep coming back to."
NAMED = {"verdict": "named", "talk": None, "line": None, "why": "Ivo Strand is introduced."}


def by_hand(home, rid, talk, to_id):
    """A refile by hand as an agent did one on Dec 5: a copy under the talk heard with `refiled_from`, the old record
    kept false with `refiled_to`."""
    old = fattended.load(fattended.folder(home) / f"{rid}.json")
    new = {**old, "id": to_id, "talk": talk, "kept": None, "kept_at": None, "refiled_from": rid}
    new.pop("refiled_to", None)
    fattended.save(new, home)
    fattended.save({**old, "kept": False, "kept_at": at(11, 5), "refiled_to": to_id}, home)


def lattice():
    return {**record()["talk"], "stage": "Stage 2", "title": "Lattice Gardens", "schedule_id": "12",
            "speakers": [{"slug": "ivo-strand", "name": "Ivo Strand", "links": []}]}


def unnamed_room(home, *after):
    """Session s1's room: no talk since 10:00, then (D3) a talk heard on reads alone naming none from 10:31 (two talks
    on, his stage unknown) to 10:37:30, for the record only; or ended at the `between` given, and the events after."""
    sdir = home / "personal" / "sessions" / "2026-12-06" / "s1"
    sdir.mkdir(parents=True)
    (sdir / "events.jsonl").write_text("".join(json.dumps({"kind": "room_talk", **e}) + "\n" for e in (
        {"state": "between", "at": at(10, 0), "by": "thanks"},
        {"state": "talk", "at": at(10, 31), "by": "read", "record_only": True},
        *(after or ({"state": "between", "at": at(10, 37, 30), "by": "read", "record_only": True},)))))


def lines_of(rid, home):
    return [ln["text"] for ln in json.loads((pages.page_dir(rid, home) / "source.json").read_text())["lines"]]


def test_a_page_skipped_on_its_check_keeps_no_source_of_a_talk_naming_none(home, monkeypatch):
    """(D3, Astra on b9094a4c, item 1; the verifier's F4) The room heard a talk naming none: until the check confirms
    the record's talk, source.json holds only what main makes the page from, so a skip on the check (`neither`, or
    `other`, the record moved) leaves none of those lines there. Here all of them are of that talk: none is left."""
    unnamed_room(home)
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A conversation.")
    rid = "2026-12-06-1030-stage-5"
    state = pages.make(write(record(rid), home), home)
    assert (state["state"], state["reason"]) == ("skipped", "not_this_talk"), state
    assert lines_of(rid, home) == []
    model.verdict = {"verdict": "other", "talk": "12", "line": INTRO, "why": "The host introduces Ivo Strand."}
    assert pages.make(write(record(), home), home)["reason"] == "refiled"
    assert lines_of(A_ID, home) == []


@pytest.mark.parametrize("marked", [True, False], ids=["in_the_server", "in_familiar_pages_make"])
def test_a_strike_after_the_check_leaves_nothing_of_the_copy_read_in_the_source(home, monkeypatch, marked):
    """(D3, Astra on b9094a4c, item 2) The room heard a talk naming none until thanks at 10:31:10, then Ivo Strand
    introduced; source.json holds the ten lines without that talk's one until the check names the talk. A strike of
    that line lands as the check comes back: `strike_page` finds no such line in source.json, so the page stays; the
    source of the copy read before the strike is never written. The page waits for the next pass, and is made from
    the record as it stands, without the line. The same when the page is made by `familiar pages make` and the
    strike by the server, which marks only its own `_STRUCK` (Astra on 430e00e4, item 1)."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(pages.fake_doc(pages.Source(json.loads(
        (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}))    # composed from what it holds
    real, struck = pages._reread, {}

    def strike_then_reread(record, home=None):
        if not struck:
            fattended.save({**record, "lines": record["lines"][1:]}, home)    # the strike, as the server makes one
            if marked:
                pages.struck_records([record["id"]])
            struck["page"] = pages.strike_page(record["id"], record["lines"][:1], [], home)
            assert lines_of(record["id"], home) == [SPEECH] * 10
            return None                                                     # read just before it landed
        return real(record, home)
    monkeypatch.setattr(pages, "_changed", lambda record, home=None: real(record, home) is not None)   # under a lock
    monkeypatch.setattr(pages, "_reread", strike_then_reread)
    state = pages.make(write(record(), home), home)
    assert struck["page"] is None and state["state"] == "waiting", state
    assert INTRO not in lines_of(A_ID, home)
    assert "line" not in state["heard_check"] and state["heard_check"]["verdict"] == "named"
    monkeypatch.setenv("FAMILIAR_CLOCK", at(11, 20))
    again = pages.make(fattended.load(fattended.folder(home) / f"{A_ID}.json"), home)
    assert again["state"] == "made" and lines_of(A_ID, home) == [SPEECH] * 10, again.get("problems")


def test_a_strike_as_the_check_comes_back_leaves_no_quote_of_the_struck_line(home, monkeypatch):
    """(D3, Astra on 430e00e4, item 2) The check names the talk, quoting Ivo Strand's introduction, a line of a talk
    the room heard naming none; a strike takes that line as its answer comes back, before the record is read again.
    `strike_page` finds no such line in source.json (only the rest, until the check confirms), so the page stays. It
    is made from the record as it now stands, and its page.json keeps the check's verdict but nothing that may quote
    the struck line."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="named", talk=None, line=INTRO, why=f"The host says: {INTRO}")
    monkeypatch.setattr(pages, "_STRUCK", set())
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(pages.fake_doc(pages.Source(json.loads(
        (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}))    # composed from what it holds
    real = pages.heard_check

    def check_then_strike(src, record, name, home=None):
        answer = real(src, record, name, home)
        fattended.save({**record, "lines": record["lines"][1:]}, home)        # the strike, as the server makes one
        pages.struck_records([record["id"]])
        assert pages.strike_page(record["id"], record["lines"][:1], [], home) is None
        return answer
    monkeypatch.setattr(pages, "heard_check", check_then_strike)
    made = pages.make(write(record(), home), home)
    assert made["state"] == "made", made
    assert made["heard_check"]["verdict"] == "named" and not {"line", "why"} & set(made["heard_check"])
    for form in ("page.json", "source.json", "page.txt", "private.html", "doc.json"):
        assert "Please welcome" not in (pages.page_dir(A_ID, home) / form).read_text(), form


def test_a_closing_cue_the_room_confirms_while_the_check_is_out_holds_for_the_page(home, monkeypatch):
    """(D3, Astra on 6c40a904, item 1) The room heard a talk naming none until 10:33:10, then Tidal Memory introduced
    at 10:33:15; on `unclear` the page is made of what is left, six lines. While the check is out the room confirms
    an earlier closing cue, thanks at 10:35:40; the record does not change. The page is made of what is left as the
    room now says it, the four lines before the cue: neither source.json nor the request holds the two after it."""
    unnamed_room(home, {"state": "between", "at": at(10, 33, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 33, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="unclear", talk=None, line=None, why="No one is introduced.")
    rec = record()
    for ln in rec["lines"][9:]:
        ln["text"] = "Coffee after this? The cart by the door has no line at all right now, and the pastries are back."
    requests = []

    def compose(request):
        requests.append(json.dumps(request))
        return json.dumps(pages.fake_doc(pages.Source(json.loads(
            (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}
    monkeypatch.setattr(pages, "ask", compose)
    real = pages.heard_check

    def check_then_cue(src, record, name, home=None):
        answer = real(src, record, name, home)
        with (home / "personal" / "sessions" / "2026-12-06" / "s1" / "events.jsonl").open("a") as fh:
            fh.write(json.dumps({"kind": "room_talk", "state": "between", "at": at(10, 35, 40), "by": "thanks"}) + "\n")
        return answer
    monkeypatch.setattr(pages, "heard_check", check_then_cue)
    made = pages.make(write(rec, home), home)
    assert made["state"] == "made", made
    starts = [ln["start"] for ln in json.loads((pages.page_dir(A_ID, home) / "source.json").read_text())["lines"]]
    assert starts == [at(10, 33, 20), at(10, 33, 50), at(10, 34, 20), at(10, 34, 50)], starts
    assert requests and not any("Coffee after this" in r for r in requests)


def test_a_strike_after_a_skip_on_the_check_leaves_no_quote_of_the_struck_line(home, monkeypatch):
    """(D3, Astra on 6c40a904, item 2) The check hears neither talk, quoting Ivo Strand's introduction, a line of a
    talk the room heard naming none: the page is skipped, its source.json only the rest. A strike of that line later
    finds no such line there, so the page stands; but its page.json keeps nothing that may quote the line."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="neither", talk=None, line=INTRO, why=f"The host says: {INTRO}")
    rec = write(record(), home)
    state = pages.make(rec, home)
    page = pages.page_dir(A_ID, home) / "page.json"
    assert (state["state"], state["reason"]) == ("skipped", "not_this_talk") and "Please welcome" in page.read_text()
    fattended.save({**rec, "lines": rec["lines"][1:]}, home)                 # the strike, as the server makes one
    assert pages.strike_page(A_ID, rec["lines"][:1], [], home) is None
    after = json.loads(page.read_text())
    assert after["state"] == "skipped" and after["heard_check"]["verdict"] == "neither"
    assert "Please welcome" not in page.read_text()


def test_a_strike_after_the_check_on_a_page_skipped_unconfirmed_leaves_no_quote(home, monkeypatch):
    """(D3, the verifier of 6c40a904, F9) All the lines are of a talk the room heard naming none, so on `unclear` too
    little is left; the check's `why` quotes the introduction. A strike of that line lands after the record was read
    again: `strike_page` finds an empty source and nothing settled yet, so the check's answer is never written with
    the quote: the page waits for the next pass, which reads the record as it stands."""
    unnamed_room(home)
    Model(monkeypatch, verdict="unclear", talk=None, line=None, why=f"It opens: {INTRO}")
    real, struck = pages._reread, {}

    def strike_then_reread(record, home=None):
        if not struck:
            fattended.save({**record, "lines": record["lines"][1:]}, home)    # the strike, as the server makes one
            struck["page"] = pages.strike_page(record["id"], record["lines"][:1], [], home)
            return None                                                     # read just before it landed
        return real(record, home)
    monkeypatch.setattr(pages, "_changed", lambda record, home=None: real(record, home) is not None)   # under a lock
    monkeypatch.setattr(pages, "_reread", strike_then_reread)
    state = pages.make(write(record(), home), home)
    assert struck["page"] is None and state["state"] == "waiting", state
    assert "Please welcome" not in (pages.page_dir(A_ID, home) / "page.json").read_text()


def test_a_strike_as_a_skip_on_the_check_settles_leaves_no_quote_of_the_struck_line(home, monkeypatch):
    """(D3, Astra on 8f83f955) The check hears neither talk, quoting Ivo Strand's introduction, a line of a talk the
    room heard naming none. A strike of that line completes after the skip is decided and before it is written:
    `strike_page` finds no such line in source.json and no answer in page.json yet, so the page is left composing;
    the skip written after it keeps the check's verdict but nothing that may quote the line."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="neither", talk=None, line=INTRO, why=f"The host says: {INTRO}")
    monkeypatch.setattr(pages, "_STRUCK", set())
    real = pages.heard_outcome

    def decide_then_strike(check, record, home=None):
        away = real(check, record, home)
        fattended.save({**record, "lines": record["lines"][1:]}, home)        # the strike, as the server makes one
        pages.struck_records([record["id"]])
        assert pages.strike_page(record["id"], record["lines"][:1], [], home) is None
        return away
    monkeypatch.setattr(pages, "heard_outcome", decide_then_strike)
    state = pages.make(write(record(), home), home)
    page = pages.page_dir(A_ID, home) / "page.json"
    assert (state["state"], state["reason"]) == ("skipped", "not_this_talk"), state
    assert json.loads(page.read_text())["heard_check"]["verdict"] == "neither"
    assert "Please welcome" not in page.read_text()


def test_a_strike_from_the_server_while_a_page_is_composed_leaves_no_quote_of_the_struck_line(home, monkeypatch):
    """(D3, the same path as Astra on 8f83f955, later) `familiar pages make` makes the page on `unclear`, without the
    talk naming none; the check's `why` quotes its line. The server strikes that line while the page is composed
    (its own `_STRUCK`, not the maker's): `strike_page` finds no such line in source.json, so the page stands; the
    reply of the copy read before the strike is never written (Astra on 2f511e10, item 3: the disk says, not
    `_STRUCK`), the page waits for the next pass, and its page.json keeps the check's verdict but nothing that may
    quote the line."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="unclear", talk=None, line=None, why=f"It opens: {INTRO}")
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec = record()

    def strike_then_compose(request):
        fattended.save({**rec, "lines": rec["lines"][1:]}, home)              # the server's strike
        assert pages.strike_page(A_ID, rec["lines"][:1], [], home) is None
        return json.dumps(pages.fake_doc(pages.Source(json.loads(
            (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}
    monkeypatch.setattr(pages, "ask", strike_then_compose)
    made = pages.make(write(rec, home), home)
    page = pages.page_dir(A_ID, home) / "page.json"
    assert made["state"] == "waiting" and json.loads(page.read_text())["heard_check"]["verdict"] == "unclear", made
    assert "Please welcome" not in page.read_text()


@pytest.mark.parametrize("what", ["a_line", "a_talk_card"])
def test_a_strike_from_the_server_while_a_page_is_composed_is_never_sent_again(home, monkeypatch, what):
    """(D3, Astra on 2f511e10, item 3) `familiar pages make` composes a page; the server strikes one of its lines (or
    its talk card) while the call is out (its own `_STRUCK`, not the maker's) and takes the page down, its source
    holding what was struck. The reply cannot be read, which would ask again with the same transcript: it is never
    asked again, and the page stays down."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests = record(), []

    def strike_then_fail(request):
        requests.append(json.dumps(request))
        if len(requests) == 1:                                                  # the server's strike
            if what == "a_line":
                fattended.save({**rec, "lines": rec["lines"][:1] + rec["lines"][2:]}, home)
                assert pages.strike_page(A_ID, rec["lines"][1:2], [], home)["state"] == "down"
            else:
                fattended.save({**rec, "talk_cards": []}, home)
                assert pages.strike_page(A_ID, [], rec["talk_cards"], home)["state"] == "down"
        return "not a page", {}
    monkeypatch.setattr(pages, "ask", strike_then_fail)
    state = pages.make(write(rec, home), home)
    assert len(requests) == 1 and state["state"] == "down", (len(requests), state["state"])


@pytest.mark.parametrize("what", ["a_line", "a_talk_card"])
def test_a_record_that_grows_while_a_page_is_composed_is_made_in_one_pass(home, monkeypatch, what):
    """(D3, Astra on 2f511e10, item 3, its bound) A line (or a talk card) added to the record while the compose call
    is out takes nothing from the copy sent: the page is made from that reply, in one call."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests = record(), []
    late = {"start": at(10, 36, 30), "end": at(10, 36, 40), "who": "unknown", "text": "One more thing, briefly.",
            "session": "s1", "id": "t99"}
    card = {"id": "c5", "at": at(10, 36), "question": "Ask about the archive.", "session": "s1", "lines": []}

    def grow_then_compose(request):
        requests.append(request)
        fattended.save({**rec, "lines": rec["lines"] + [late]} if what == "a_line"
                       else {**rec, "talk_cards": rec["talk_cards"] + [card]}, home)
        return json.dumps(pages.fake_doc(pages.Source(json.loads(
            (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}
    monkeypatch.setattr(pages, "ask", grow_then_compose)
    state = pages.make(write(rec, home), home)
    assert (state["state"], len(requests)) == ("made", 1), state


def test_the_makers_pass_never_writes_back_a_quote_a_strike_took_after_the_skip(home, monkeypatch):
    """(D3, Astra on 2f511e10, item 2) In the maker's pass the check hears neither talk, quoting a line of a talk the
    room heard naming none; the skip is written. A strike of that line lands before the pass goes on: `strike_page`
    takes the quote from page.json. The pass writes nothing of the skip again, so the quote stays gone."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="neither", talk=None, line=INTRO, why=f"The host says: {INTRO}")
    monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
    rec = write(record(), home)
    real = pages.make

    def make_then_strike(record, home=None, **kw):
        state = real(record, home, **kw)
        fattended.save({**rec, "lines": rec["lines"][1:]}, home)              # the strike, as the server makes one
        assert pages.strike_page(A_ID, rec["lines"][:1], [], home) is None
        return state
    monkeypatch.setattr(pages, "make", make_then_strike)
    asyncio.run(pages.tick(None, home))
    page = pages.page_dir(A_ID, home) / "page.json"
    assert json.loads(page.read_text())["reason"] == "not_this_talk"
    assert "Please welcome" not in page.read_text()


def test_a_waiting_page_tried_again_keeps_no_quote_of_its_first_check(home, monkeypatch):
    """(D3, Astra on 2f511e10, item 4) On `unclear` the page is made without the talk naming none, and the check's
    `why` quotes its line; the compose call fails, so the page waits. A strike of that line lands as the next pass
    reads the page: the record it is given has lost the line already, but the page's state it read still holds the
    first answer with the quote (the strike takes it from page.json just after). The page made again keeps the
    first answer's verdict and nothing that may quote the line."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, verdict="unclear", talk=None, line=None, why=f"It opens: {INTRO}")
    calls = []

    def compose(request):
        calls.append(request)
        if len(calls) == 1:
            raise TimeoutError("the stream dropped")
        return json.dumps(pages.fake_doc(pages.Source(json.loads(
            (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}
    monkeypatch.setattr(pages, "ask", compose)
    rec = write(record(), home)
    assert pages.make(rec, home)["state"] == "waiting"
    prior = pages.read_state(A_ID, home)
    assert "Please welcome" in json.dumps(prior["heard_check"])
    fresh = {**rec, "lines": rec["lines"][1:]}
    fattended.save(fresh, home)                                                 # the strike, as the server makes one
    assert pages.strike_page(A_ID, rec["lines"][:1], [], home) is None
    monkeypatch.setenv("FAMILIAR_CLOCK", at(11, 20))
    made = pages.make(fresh, home, prior=prior)
    page = pages.page_dir(A_ID, home) / "page.json"
    assert made["state"] == "made" and made["heard_check"]["verdict"] == "unclear", made
    assert "Please welcome" not in page.read_text()


def test_a_record_struck_too_short_before_the_first_write_keeps_no_source_of_the_copy_read(home, monkeypatch):
    """(D3, Astra on 2f511e10, item 1) `familiar pages make` reads the record; the server strikes most of it before
    the page's first write (no page yet, so nothing to take down; the maker's `_STRUCK` knows nothing of it). No
    source.json keeps that copy: none is written (`struck_while_reading`, Astra on 8d99d6f8, item 1), or, if one
    were, the record read again after the check leaves too little and the page skipped with its source empty."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec = write(record(), home)
    real, struck = pages.unsaid, {}

    def strike_then_unsaid(record, home=None):
        if not struck:
            struck["at"] = fattended.save({**rec, "lines": rec["lines"][:2]}, home) or True    # the server's strike
            assert pages.strike_page(A_ID, rec["lines"][2:], [], home) is None
        return real(record, home)
    monkeypatch.setattr(pages, "unsaid", strike_then_unsaid)
    state = pages.make(rec, home)
    source = pages.page_dir(A_ID, home) / "source.json"
    assert state["state"] in ("struck", "skipped"), state
    assert not source.exists() or source.read_text() == ""


def test_a_strike_before_the_first_write_with_the_check_off_leaves_no_source_of_the_copy_read(home, monkeypatch):
    """(D3, Astra on 8d99d6f8, item 1) With the check off, `familiar pages make` reads the record; the server strikes
    a line before the page's first write (no source yet, so nothing to take down; the maker's `_STRUCK` knows nothing
    of it), and no check is there to read the record again. Nothing of the copy read is written or composed; the
    next pass makes the page from the record as it stands."""
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    model = Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, gone, struck = write(record(), home), record()["lines"][3:4], []
    real = pages.unsaid

    def strike_then_unsaid(record, home=None):
        if not struck:
            struck.append(fattended.save({**rec, "lines": rec["lines"][:3] + rec["lines"][4:]}, home))
            assert pages.strike_page(A_ID, gone, [], home) is None                # the server's strike: no page yet
        return real(record, home)
    monkeypatch.setattr(pages, "unsaid", strike_then_unsaid)
    state = pages.make(rec, home)
    source = pages.page_dir(A_ID, home) / "source.json"
    assert not (source.exists() and source.read_text().strip()
                and pages.holds(json.loads(source.read_text()), gone, [])), state
    assert model.pages == [] and state["state"] == "struck", state
    again = pages.make(fattended.load(fattended.folder(home) / f"{A_ID}.json"), home)
    assert again["state"] == "made" and not pages.holds(json.loads(source.read_text()), gone, []), again


def test_a_strike_that_finishes_after_the_first_calls_check_is_never_sent_in_the_retry(home, monkeypatch):
    """(D3, Astra on 8d99d6f8, item 2) The first compose reply cannot be read, and that call's own check finds nothing
    struck; the server's strike (its own `_STRUCK`) finishes while the call is logged, taking the page down. The
    retry is never sent: the disk and the page's state are asked right before it."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests = record(), []
    monkeypatch.setattr(pages, "ask", lambda request: (requests.append(request), ("not a page", {}))[1])
    real = pages.log

    def log_then_strike(event, **fields):
        real(event, **fields)
        if event == "composed" and fields.get("attempt") == 1:                 # the server's strike, just after
            fattended.save({**rec, "lines": rec["lines"][:1] + rec["lines"][2:]}, home)
            assert pages.strike_page(A_ID, rec["lines"][1:2], [], home)["state"] == "down"
    monkeypatch.setattr(pages, "log", log_then_strike)
    state = pages.make(write(rec, home), home)
    assert len(requests) == 1 and state["state"] == "down", (len(requests), state["state"])


@pytest.mark.parametrize("what", ["lines", "talk_cards"])
def test_a_record_holding_a_null_entry_is_made_in_one_call(home, monkeypatch, what):
    """(D3, the verifier's N1 on ef1b1f0f) A record holding a null line (or talk card), which no writer makes, is not
    read as struck: the page is made in one call, as on main, never left waiting with a call at every pass."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests = record(), []
    rec = write({**rec, what: rec[what] + [None]}, home)

    def compose(request):
        requests.append(request)
        return json.dumps(pages.fake_doc(pages.Source(json.loads(
            (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}
    monkeypatch.setattr(pages, "ask", compose)
    state = pages.make(rec, home)
    assert (state["state"], len(requests)) == ("made", 1), state


@pytest.mark.parametrize("check", ["off", "on"])
def test_a_strike_between_the_first_writes_look_and_its_write_finds_the_source_written(home, monkeypatch, check):
    """(D3, Astra on ef1b1f0f, item 1) `familiar pages make` takes the page's lock and finds the record on disk as it
    read it; then the server's strike (its own `_STRUCK`, not the maker's) saves the record and runs `strike_page`,
    before the source is written. The strike looks for the source under the lock: it waits, finds the source of the
    copy read, and takes the page down. No source keeps the struck line, the check on or off."""
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", check)
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, gone, strikes = write(record(), home), record()["lines"][3:4], []
    real = pages._struck_since

    def look_then_strike(record, home=None):
        seen = real(record, home)
        if not strikes:                                                         # the server's strike, just after
            fattended.save({**rec, "lines": rec["lines"][:3] + rec["lines"][4:]}, home)
            strikes.append(threading.Thread(target=pages.strike_page, args=(A_ID, gone, [], home)))
            strikes[0].start()
            strikes[0].join(0.5)                       # done at once when it does not look under the lock
        return seen
    monkeypatch.setattr(pages, "_struck_since", look_then_strike)
    pages.make(rec, home)
    strikes[0].join(10)
    source = pages.page_dir(A_ID, home) / "source.json"
    assert not (source.exists() and source.read_text().strip()
                and pages.holds(json.loads(source.read_text()), gone, [])), source.read_text()[:200]
    assert pages.read_state(A_ID, home)["state"] == "down"


def test_a_strike_saved_while_the_retry_is_built_is_never_sent(home, monkeypatch):
    """(D3, Astra on ef1b1f0f, item 2) The first compose reply cannot be read; as the retry's request is built, the
    server's strike (its own `_STRUCK`) saves the record and runs `strike_page`. The retry is built first and the disk
    looked at after, under the page's lock: it is never sent, and the page goes down."""
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests, strikes = record(), [], []
    monkeypatch.setattr(pages, "ask", lambda request: (requests.append(request), ("not a page", {}))[1])
    real = pages.build_request

    def build_then_strike(*args, **kw):
        out = real(*args, **kw)
        again = args[4] if len(args) > 4 else kw.get("again")
        if again is not None and not strikes:                                   # the retry's: the server's strike
            fattended.save({**rec, "lines": rec["lines"][:1] + rec["lines"][2:]}, home)
            strikes.append(threading.Thread(target=pages.strike_page, args=(A_ID, rec["lines"][1:2], [], home)))
            strikes[0].start()
        return out
    monkeypatch.setattr(pages, "build_request", build_then_strike)
    pages.make(write(rec, home), home)
    strikes[0].join(10)
    assert len(requests) == 1, len(requests)
    assert pages.read_state(A_ID, home)["state"] == "down"


def test_a_call_out_when_the_server_strikes_a_copy_the_disk_cannot_vouch_for_keeps_no_problems_and_no_retry(
        home, monkeypatch):
    """(D3, Astra on 8d99d6f8, item 2) With the check off, `familiar pages make` is given a copy the record on disk
    has grown past (a line added after it was read), so the disk cannot say what a strike took from it. The server
    strikes a line of it while the first call is out and takes the page down, emptying the rows it finds there. That
    call's row, written after, keeps none of its problems, and no retry is sent: the page is down for a strike."""
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "_STRUCK", set())
    rec, requests = record(), []
    late = {"start": at(10, 36, 30), "end": at(10, 36, 40), "who": "unknown", "text": "One more thing, briefly.",
            "session": "s1", "id": "t99"}
    write({**rec, "lines": rec["lines"] + [late]}, home)

    def strike_then_fail(request):
        requests.append(request)
        fattended.save({**rec, "lines": rec["lines"][:1] + rec["lines"][2:] + [late]}, home)  # the server's strike
        assert pages.strike_page(A_ID, rec["lines"][1:2], [], home)["state"] == "down"
        return "not a page", {}
    monkeypatch.setattr(pages, "ask", strike_then_fail)
    state = pages.make(rec, home)
    rows = [json.loads(x) for x in (pages.folder(home) / "requests.jsonl").read_text().splitlines()]
    assert len(requests) == 1 and state["state"] == "down", (len(requests), state["state"])
    assert [(r["attempt"], r["problems"]) for r in rows if r.get("trigger") == "page"] == [(1, [])], rows


def test_a_chatham_page_is_checked_against_the_source_it_wrote(home, monkeypatch):
    """(D3, the verifier of b9094a4c, F3) Under the Chatham House rule a page is made from what is left without a
    talk the room heard naming none; the forms checked for the speaker are the ones written, so a link of hers said
    only in that talk's stretch never stops the page."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    Model(monkeypatch, **NAMED)
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(pages.fake_doc(pages.Source(json.loads(
        (pages.page_dir(A_ID, home) / "source.json").read_text())))), {}))
    rec = record(chatham=True)
    rec["talk"]["speakers"][0]["links"] = [{"label": "Notes", "url": "https://example.test/tide-notes"}]
    rec["lines"][0]["text"] = "Her notes are up at example.test/tide-notes for anyone who missed the start."
    made = pages.make(write(rec, home), home)
    assert made["state"] == "made", made
    assert "tide-notes" not in (pages.page_dir(A_ID, home) / "source.json").read_text()


def test_the_talk_just_after_a_talk_naming_none_keeps_its_page_without_that_talks_lines(home, monkeypatch):
    """(D3, Merge's verifier of 726fea70, L1) The room heard a talk naming none until thanks at 10:31:10, then Ivo
    Strand introduced at 10:31:15; his day's visit opened at 10:31, so the page would hold one line of the stretch.
    On `unclear` the page is made as main makes it, from the ten lines of the talk introduced, marked unsure, and its
    source.json holds none of the stretch's; on `named` it holds all eleven."""
    unnamed_room(home, {"state": "between", "at": at(10, 31, 10), "by": "thanks", "record_only": True},
                 {"state": "talk", "at": at(10, 31, 15), "by": "intro", "talk": "11"})
    model = Model(monkeypatch, verdict="unclear", talk=None, line=None, why="No one is introduced.")
    made_from = {"id": A_ID}
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(pages.fake_doc(pages.Source(json.loads(
        (pages.page_dir(made_from["id"], home) / "source.json").read_text())))), {}))    # composed from what it holds
    made = pages.make(write(record(), home), home)
    assert made["state"] == "made", made
    assert pages.UNSURE_TALK in (pages.page_dir(A_ID, home) / "private.html").read_text()
    src = json.loads((pages.page_dir(A_ID, home) / "source.json").read_text())
    assert len(src["lines"]) == 10 and INTRO not in [ln["text"] for ln in src["lines"]]
    model.verdict = NAMED
    rid = made_from["id"] = "2026-12-06-1030-stage-5"
    assert pages.make(write(record(rid), home), home)["state"] == "made"
    assert len(json.loads((pages.page_dir(rid, home) / "source.json").read_text())["lines"]) == 11


def test_a_talk_the_room_heard_naming_none_reaches_a_page_only_under_a_name_the_check_confirmed(home, monkeypatch):
    """(D3, Merge's verifier of 8586af48, B1 and B2) His day put him in Tidal Memory; the room heard a talk naming
    none (two talks on, his stage unknown). The check names Tidal Memory: its page. It cannot tell (`unclear`), its
    call fails, or no check runs: those lines are left out (`unsaid`) and too little is left: `skipped`,
    `unconfirmed`, nothing composed, and source.json keeps none of them. It hears Lattice Gardens: the record moves
    there, and that page is made of those lines. A page made before the check from such lines comes down
    (`unconfirmed`) unless the check names its talk."""
    unclear = {"verdict": "unclear", "talk": None, "line": None, "why": "No one is introduced."}
    model = Model(monkeypatch, **NAMED)
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    old = ("2026-12-06-1030-stage-3", "2026-12-06-1030-stage-4")
    for rid in old:                                                   # made before the room's word and the check
        assert pages.make(write(record(rid), home), home)["state"] == "made"
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    unnamed_room(home)
    assert pages.make(write(record("2026-12-06-1030-stage-5"), home), home)["state"] == "made"
    for rid, verdict in (("2026-12-06-1030-stage-6", unclear), ("2026-12-06-1030-stage-7", {"raise": OSError()})):
        model.verdict = verdict
        state = pages.make(write(record(rid), home), home)
        assert (state["state"], state["reason"], state["words"]) == ("skipped", "unconfirmed", 0), state
        assert state["heard_check"]["verdict"] == "unclear"
        assert json.loads((pages.page_dir(rid, home) / "source.json").read_text())["lines"] == []      # (F1)
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    state = pages.make(write(record("2026-12-06-1030-stage-8"), home), home)
    assert (state["state"], state["reason"]) == ("skipped", "unconfirmed") and len(model.pages) == 3
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    model.verdict = {"verdict": "other", "talk": "12", "line": INTRO, "why": "The host introduces Ivo Strand."}
    assert pages.make(write(record(), home), home)["reason"] == "refiled"
    model.verdict = unclear
    made = pages.make(fattended.load(fattended.folder(home) / f"{B_ID}.json"), home)
    assert made["state"] == "made" and made["title"] == "Lattice Gardens", made        # moved there: confirmed
    assert len(pages.Source(json.loads((pages.page_dir(B_ID, home) / "source.json").read_text())).lines) == 11
    assert pages.recheck(home) == old[0]
    down = pages.read_state(old[0], home)
    assert (down["state"], down["down_reason"]) == ("down", "unconfirmed")
    model.verdict = NAMED
    assert pages.recheck(home) == old[1] and pages.read_state(old[1], home)["state"] == "made"


def test_his_start_on_the_talk_a_record_moved_from_counts_for_the_talk_heard(home, monkeypatch):
    sdir = home / "personal" / "sessions" / "2026-12-06" / "s1"
    sdir.mkdir(parents=True)
    (sdir / "events.jsonl").write_text("".join(json.dumps({"kind": "room_talk", **e}) + "\n" for e in (
        {"state": "talk", "at": at(10, 31), "by": "tap", "talk": "11"},       # his START on the talk named: the
        {"state": "between", "at": at(10, 37, 30), "by": "tap"})))             # room's only word, then his END
    model = Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="The host introduces Ivo Strand.")
    rec = write(record(visits=[{**record()["visits"][0], "source": "signal"}]), home)
    assert pages.make(rec, home)["reason"] == "refiled"
    model.verdict = NAMED
    made = pages.make(fattended.load(fattended.folder(home) / f"{B_ID}.json"), home)
    assert made["state"] == "made" and made["title"] == "Lattice Gardens", made        # not too_little_heard
    assert len(pages.Source(json.loads((pages.page_dir(B_ID, home) / "source.json").read_text())).lines) == 11


def test_a_refile_by_hand_that_lands_while_the_check_moves_the_record_wins(home, monkeypatch):
    rec = write(record(), home)
    real, armed = fattended.load, {"on": False}

    def load(path):
        got = real(path)
        if armed["on"] and Path(path).name == f"{A_ID}.json":          # the check's refile has just read A
            armed["on"] = False
            by_hand(home, A_ID, {**lattice(), "starts_at": at(11, 0), "ends_at": at(11, 30), "schedule_id": "13",
                                 "title": "Slow Signals"}, C_ID)
        return got
    monkeypatch.setattr(fattended, "load", load)
    model = Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="Introduced.")
    monkeypatch.setattr(pages, "ask_check", lambda request: (armed.update(on=True), model.check(request))[1])
    assert pages.make(rec, home)["reason"] == "not_this_talk"                  # the hand's refile stands
    found = {p.stem: real(p) for p in fattended.folder(home).glob("*.json")}
    assert sorted(found) == [A_ID, C_ID] and found[A_ID]["refiled_to"] == C_ID and found[C_ID]["kept"] is None
    assert not list(fattended.folder(home).glob("*.refile"))
    assert pages.refile(found[A_ID], next(t for t in pages.heard_others(found[A_ID], 0, 4e9) if t.ref == "12"),
                        home) is None                                         # moved already: never moved again


def test_a_refile_waits_for_the_lock_a_refile_by_hand_holds(home, monkeypatch):
    rec = write(record(), home)
    to = next(t for t in pages.heard_others(rec, 0, 4e9) if t.ref == "12")
    lock = fattended.folder(home) / pages.REFILE_LOCK
    done = []
    with open(lock, "a") as fh:                                               # as `lockf` on the file holds it
        fcntl.flock(fh, fcntl.LOCK_EX)
        t = threading.Thread(target=lambda: done.append(pages.refile(rec, to, home)))
        t.start()
        t.join(0.2)
        assert done == [] and not (fattended.folder(home) / f"{B_ID}.json").exists()
        fcntl.flock(fh, fcntl.LOCK_UN)
    t.join(5)
    assert done == [B_ID]


def test_a_record_moved_once_is_made_marked_never_moved_again_nor_skipped(home, monkeypatch):
    write(record(lines=record()["lines"] + [{"start": at(10, 36, 30), "end": at(10, 36, 40), "who": "unknown",
                                             "text": ASIDE, "session": "s1", "id": "t30"}]), home)
    by_hand(home, A_ID, lattice(), B_ID)
    model = Model(monkeypatch, verdict="other", talk="11", line=ASIDE, why="Orla Penhallow's talk.")
    state = pages.make(fattended.load(fattended.folder(home) / f"{B_ID}.json"), home)
    assert state["state"] == "made" and state["title"] == "Lattice Gardens" and state["unsure"] == 2, state
    assert state["heard_check"]["verdict"] == "other" and len(model.pages) == 1
    assert fattended.load(fattended.folder(home) / f"{A_ID}.json")["refiled_to"] == B_ID     # nothing moved back
    doc = json.loads((pages.page_dir(B_ID, home) / "doc.json").read_text())
    assert doc["check"][0]["why"] == pages.UNSURE_TALK


def trim_while_checked(home, monkeypatch, model, rid):
    """His late END reaches the record while its check is out: its last three lines are trimmed away."""
    def check(request):
        rec = fattended.load(fattended.folder(home) / f"{rid}.json")
        fattended.save({**rec, "lines": rec["lines"][:-3]}, home)
        return model.check(request)
    monkeypatch.setattr(pages, "ask_check", check)


def test_a_record_changed_while_its_check_was_out_is_never_moved_on_the_stale_verdict(home, monkeypatch):
    model = Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="Introduced.")
    rec = write(record(), home)
    trim_while_checked(home, monkeypatch, model, A_ID)
    state = pages.make(rec, home)
    assert state["state"] == "made" and state["title"] == "Tidal Memory" and state["unsure"] == 2, state
    assert state["heard_check"]["verdict"] == "other" and state["heard_check"]["changed"] is True
    assert not (fattended.folder(home) / f"{B_ID}.json").exists()
    assert fattended.load(fattended.folder(home) / f"{A_ID}.json")["kept"] is None


def test_a_record_changed_while_its_check_was_out_is_never_skipped_on_the_stale_verdict(home, monkeypatch):
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A conversation.")
    rec = write(record(), home)
    trim_while_checked(home, monkeypatch, model, A_ID)
    state = pages.make(rec, home)
    assert state["state"] == "made" and state["unsure"] == 2 and state["heard_check"]["changed"] is True, state


AFTER = "we could grab coffee by the east doors once this one wraps up"


@pytest.mark.parametrize("verdict", ["other", "neither", "named"])
def test_words_a_late_end_trimmed_while_the_check_was_out_never_reach_the_page(home, monkeypatch, verdict):
    after = [{"start": at(10, 36, 20 + i * 10), "end": at(10, 36, 28 + i * 10), "who": "unknown", "text": AFTER,
              "session": "s1", "id": f"t{40 + i}"} for i in range(3)]
    rec = write(record(lines=record()["lines"] + after), home)
    model = Model(monkeypatch, verdict=verdict, talk="12" if verdict == "other" else None,
                  line=INTRO if verdict == "other" else HALL if verdict == "neither" else None, why="x")
    trim_while_checked(home, monkeypatch, model, A_ID)                       # his END: the three lines go
    state = pages.make(rec, home)
    assert state["state"] == "made" and state["title"] == "Tidal Memory", state
    assert AFTER in model.checks[0]["messages"][0]["content"]                 # the check read them, before the END
    assert AFTER not in model.pages[0]["messages"][0]["content"]              # the page's request never does
    assert AFTER not in (pages.page_dir(A_ID, home) / "source.json").read_text()
    assert state["unsure"] == (1 if verdict == "named" else 2)


def test_a_new_record_another_writer_added_to_is_never_rolled_back(home, monkeypatch):
    rec = write(record(), home)
    Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="Introduced.")
    real = pages._create

    def create(new, where):
        wrote = real(new, where)
        b = fattended.load(where / f"{B_ID}.json")                       # a late START on B, written to it now
        fattended.save({**b, "visits": b["visits"] + [{**b["visits"][0], "id": "s2-1", "session": "s2"}]}, home)
        a = fattended.load(where / f"{A_ID}.json")                       # and A changes before the re-read
        fattended.save({**a, "left_at": at(10, 38)}, home)
        return wrote
    monkeypatch.setattr(pages, "_create", create)
    state = pages.make(rec, home)
    b = fattended.load(fattended.folder(home) / f"{B_ID}.json")
    assert b is not None and [v["session"] for v in b["visits"]] == ["s1", "s2"]          # its visit kept
    a = fattended.load(fattended.folder(home) / f"{A_ID}.json")
    assert a["kept"] is None and "refiled_to" not in a                                     # nothing moved
    assert state["state"] == "made" and state["heard_check"]["changed"] is True


def test_checks_are_not_counted_by_the_hourly_ceiling(home):
    pages.folder(home).mkdir(parents=True)
    now = pages.now_local()
    (pages.folder(home) / "requests.jsonl").write_text("".join(
        json.dumps({"at": now, "trigger": t}) + "\n" for t in ["page_check"] * 12 + ["page", "page"]))
    assert pages.calls_last_hour(home) == 2


def test_a_page_shared_while_it_is_checked_stands_and_keeps_the_answer(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "off")
    model = Model(monkeypatch, verdict="neither", talk=None, line=HALL, why="A conversation.")
    pages.make(write(record(), home), home)
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")

    def check(request):
        st = pages.read_state(A_ID, home)
        pages.write_state({**st, "put_at": pages.now_local(), "shared_at": pages.now_local()}, home)   # a QR now
        return model.check(request)
    monkeypatch.setattr(pages, "ask_check", check)
    assert pages.recheck(home) == A_ID and pages.recheck(home) is None
    st = pages.read_state(A_ID, home)
    assert st["state"] == "made" and st["heard_check"]["verdict"] == "neither" and len(model.checks) == 1
