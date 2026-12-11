"""W14 People: the ledger's guards, window, ceiling and matching, and the promises CLI (no network, no model)."""
import argparse
import datetime as dt
import json
import stat
import sys

import pytest

from familiar import canon as fcanon
from familiar import ledger as L
from familiar import people as fpeople
from familiar import promises as P

FRI = dt.datetime(2026, 12, 4, 15, 42, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
CFG = L.Config(met=True, promises=True, model=L.FAKE)
FILE = fpeople.People([
    {"slug": "mira", "name": "Mira", "one_line": "Writes about tide clocks.", "sounds_like": ["Myra"]},
    {"slug": "corwin-kole", "name": "Corwin Kole", "kind": "attendee"},
])


def window(*new: str, earlier: tuple[str, ...] = (), halves=("met", "promises")) -> L.Window:
    hs = [L.Heard(f"t{i}", t, FRI, float(i), i + 1) for i, t in enumerate(earlier + new)]
    return L.Window(tuple(hs[:len(earlier)]), tuple(hs[len(earlier):]), frozenset(halves))


def test_cues():
    assert L.cues("Hi, I'm Wren. I build tools.") == {"met"}
    assert L.cues("I'm excited about this") == set()
    assert L.cues("I'll send you that paper") == {"promises"}
    assert L.cues("Email me later") == {"promises"}
    assert L.cues("You should meet Jun") == {"met", "promises"}   # `meet <name>` also introduces
    assert L.cues("The weather is nice") == set()


def test_only_what_a_source_says():
    w = window("Hi, I'm Wren Ito. I build memory tools for agents.", "I'll send you that paper.",
               earlier=("Jun said he would call.",))
    reply = {"met": [{"name": "Wren Ito", "does": "designs spaceships",
                      "quote": "Hi, I'm Wren Ito. I build memory tools for agents"},
                     {"name": "Zed Ghost", "does": "", "quote": "I build"},
                     {"name": "Atin", "does": "agents", "quote": "I build"}],
             "promises": [{"person": "Jun", "owner": "them", "what": "Jun will call",
                           "quote": "Jun said he would call"},
                          {"person": "Wren Ito", "owner": "atin", "what": "send Wren the paper",
                           "quote": "I'll send you that paper"},
                          {"person": "Bo", "owner": "atin", "what": "x", "quote": "invented words"},
                          {"person": "", "owner": "nobody", "what": "x", "quote": "I'll send you that paper"}]}
    mets, promises, dropped = L.items(reply, w, ("Atin",))
    assert [(m.name, m.does) for m in mets] == [("Wren Ito", "I build memory tools for agents")]  # not grounded
    assert [(p.person, p.what) for p in promises] == [("Wren Ito", "send Wren the paper")]
    assert sorted(d["reason"] for d in dropped) == ["bad_owner", "name_not_said", "not_a_name", "quote_not_said",
                                                     "quote_not_said"]


def test_guards_the_review_found():
    w = window("Hi, I'm Jun. I build memory tools for agents.", "Great talk. Email me.",
               earlier=("Wren gave a great talk on memory.", "Sure, email me."))
    reply = {"met": [{"name": "Wren", "does": "builds memory tools", "quote": "I build memory tools for agents"},
                     {"name": "Jun", "does": "builds memory tools", "quote": "I'm Jun. I build memory tools"}],
             "promises": [{"person": "Wren", "owner": "atin", "what": "wire Wren five hundred dollars tonight",
                           "quote": "Email me"},
                          {"person": "Priya", "owner": "atin", "what": "email Priya", "quote": "Great talk. Email me"}],
             "extra": True}
    mets, promises, dropped = L.items(reply, w, ("Atin",))
    assert [m.name for m in mets] == ["Jun"] and dropped[0]["reason"] == "name_not_in_quote"
    # A quote said earlier and again in the new lines is the new lines'; a `what` the words do not bear out is
    # replaced by the quote; a person the window never names (Priya) is nobody.
    assert [(p.person, p.what) for p in promises] == [("Wren", "Email me"), ("", "email Priya")]
    assert L.items({"met": True, "promises": "x"}, w, ("Atin",)) == ([], [], [])
    wk = L.Weekend(FILE)
    wk.add({"slug": "met-wren-ito", "name": "Wren Ito", "file": False, "does": "x", "quote": "q", "when": None})
    assert [h for _, h in wk.named("This is Wren Ito's laptop.")] == ["mentioned"]
    quiet = fpeople.People([{"slug": "anon", "name": "Quill Spark", "speakable": False}])
    assert L.Weekend(quiet).resolve("Quill Spark") == ("anon", True, False)
    full = {"slug": "zara", "name": "Zara Lin", "kind": "attendee", "look_for": "red scarf"}
    wk = L.Weekend(fpeople.People([full]))
    wk.add({"slug": "zara", "name": "Zara Lin", "file": True, "does": "paints", "quote": "q", "when": FRI.isoformat()})
    assert wk.overlay(full) is full


def test_window_settles_reads_once_and_ceiling():
    sl = L.SessionLedger(CFG, "S", L.Weekend(FILE))
    assert not sl.heard("t1", "So what do you do?", 0.0, FRI)
    assert sl.heard("t2", "I'm Wren Ito. I build memory tools.", 1.0, FRI)
    assert sl.due_at() == 1.0 + L.SETTLE_S
    assert sl.take(5.0) is None
    w = sl.take(8.0)
    assert [h.id for h in w.new] == ["t1", "t2"] and sl.take(100.0, force=True) is None
    text, _, _ = L.fake_reader("personal", "gregorovich", L.prompt(w, CFG.selves))
    out = sl.apply(w, text, 8.0, FRI, "at")
    assert out.card["text"] == "Met Wren Ito, 3:42 PM: build memory tools." and out.held is None
    # The same person again: no second card; an attendee with nothing but a name, under the gap: held, still kept.
    sl.heard("t3", "I'm Wren Ito. I build memory tools.", 9.0, FRI)
    sl.heard("t4", "And I'm Corwin Kole. I study reefs.", 10.0, FRI)
    w = sl.take(20.0)
    out = sl.apply(w, L.fake_reader("p", "g", L.prompt(w, CFG.selves))[0], 20.0, FRI, "at")
    assert out.card is None and out.held == "gap"
    assert [(r["slug"], r["held"]) for r in out.met_rows] == [("corwin-kole", "gap")]
    # A speaker of the people file: kept, never a ledger card.
    sl.heard("t5", "I'm Mira, by the way.", 40.0, FRI)
    w = sl.take(50.0)
    out = sl.apply(w, L.fake_reader("p", "g", L.prompt(w, CFG.selves))[0], 50.0, FRI, "at")
    assert out.card is None and [(r["slug"], r["held"]) for r in out.met_rows] == [("mira", "known")]
    sl.cards.extend([60.0 + k for k in range(L.CARDS_PER_HOUR)])
    assert sl.ceiling(60.0 + L.CARDS_PER_HOUR + L.CARD_GAP_S) == "hour"


def test_off_switches():
    sl = L.SessionLedger(L.Config(met=False, promises=True), "S", L.Weekend())
    assert not sl.heard("t1", "I'm Wren Ito.", 0.0, FRI)
    assert sl.heard("t2", "I'll send you the deck.", 1.0, FRI)
    assert sl.take(10.0).halves == frozenset({"promises"})


def test_strangers_named_later_and_file_wins():
    wk = L.Weekend(FILE)
    for name, does in (("Wren Ito", "builds memory tools"), ("Juno", "runs a bakery"), ("Mira", "x")):
        wk.add({"slug": L.slug_for(name), "name": name, "file": False, "does": does, "quote": "q",
                "when": FRI.isoformat()})
    assert [(e.name, h) for e, h in wk.named("Have you met Wren Ito's team?")] == [("Wren Ito", "mentioned")]
    assert [(e.name, h) for e, h in wk.named("Hi, I'm Juno.")] == [("Juno", "introduced")]
    assert [e.name for e, _ in wk.named("I saw Juno earlier.")] == ["Juno"]
    for text in ("Juno said hi", "The Juno mission", "wren ito", "Wren Ito Smith", "I met Mira today"):
        assert wk.named(text) == [], text
    card = wk.card(wk.entries["met-wren-ito"], "mentioned")
    assert card["person"]["one_line"] == "Met Fri 3:42 PM: builds memory tools." and card["photo_url"] is None


def test_weekend_from_disk_and_overlay(tmp_path):
    folder = tmp_path / "personal" / "sessions" / "2026-12-04" / "S1"
    folder.mkdir(parents=True)
    row = {"slug": "corwin-kole", "name": "Corwin Kole", "file": True, "does": "studies reefs", "quote": "q",
           "when": FRI.isoformat()}
    (folder / L.MET_FILE).write_text(json.dumps(row) + "\n")
    wk = L.Weekend.load(tmp_path / "personal", FILE)
    corwin = FILE.by_slug["corwin-kole"]
    assert wk.overlay(corwin)["one_line"] == "Met Fri 3:42 PM: studies reefs."
    assert wk.overlay(FILE.by_slug["mira"]) is FILE.by_slug["mira"]


def test_card_text_is_short():
    m = [L.Met("Wren Ito", "w " * 30, "q")]
    p = [L.Promise("Wren Ito", "atin", "send " + "x " * 30, "q")]
    assert len(L.card_text(m, p, FRI).split()) < 40


def test_config_and_frame_note(monkeypatch):
    monkeypatch.setenv("FAMILIAR_MET", "maybe")
    with pytest.raises(ValueError):
        L.config(L.FAKE)
    assert L.frame_note() == ""
    monkeypatch.setenv("FAMILIAR_MET", "on")
    assert L.config("m").model == "m" and L.frame_note() == L.FRAME_NOTE
    assert L.FRAME_NOTE in fcanon.room(None, "", L.frame_note())


def _promise(folder, n, day, what, person=""):
    row = {"key": f"{folder.name}/{n}", "when": f"{day}T15:42:00-08:00", "day": day, "session_id": folder.name,
           "person": person, "slug": None, "owner": "atin", "what": what, "quote": what, "card_id": None, "held": None}
    with open(folder / L.PROMISES_FILE, "a") as f:
        f.write(json.dumps(row) + "\n")


def test_promises_cli_drafts_push_mark(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "personal" / "sessions" / "2026-12-04" / "S1"
    folder.mkdir(parents=True)
    _promise(folder, 1, "2026-12-04", "send Wren the paper", "Wren Ito")
    _promise(folder, 2, "2026-12-05", "email Jun")
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    ns = dict(realm=None, json=True, drafts=False, push=False, mark=None, dry_run=False, command=None,
              to="operator@example.com")
    assert P.cmd_promises(argparse.Namespace(day="2026-12-04", **ns)) == 0
    assert [json.loads(x)["key"] for x in capsys.readouterr().out.splitlines()] == ["S1/1"]
    assert P.cmd_promises(argparse.Namespace(day=None, **{**ns, "drafts": True})) == 0
    drafts = json.loads(capsys.readouterr().out)
    assert [d["body"].splitlines()[0] for d in drafts] == ["Hi Wren,", "Hi [name],"]
    fake, log = tmp_path / "draft-tool", tmp_path / "calls.jsonl"
    fake.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(log)!r},'a').write(json.dumps(sys.argv[1:])+'\\n')"
                    "\nprint('saved draft M1 to operator@example.com')\nprint('open:    https://x/M1')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    assert P.push(json.dumps(drafts), command=f"{fake} draft new") == 0
    pushed = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [p["draft_id"] for p in pushed] == ["M1", "M1"]
    calls = [json.loads(x) for x in log.read_text().splitlines()]
    assert all(c[:3] == ["draft", "new", "--to"] and "send" not in c for c in calls)
    assert P.mark(tmp_path, ["personal"], ["S1/1=M1", "S1/2=M2"]) == 0
    assert P.cmd_promises(argparse.Namespace(day=None, **{**ns, "drafts": True})) == 0
    again = json.loads(capsys.readouterr().out)
    assert P.push(json.dumps(again), command=f"{fake} draft new") == 0 and len(log.read_text().splitlines()) == 2


def test_push_records_each_save(tmp_path, monkeypatch, capsys):
    """A run cut short before `--mark`: the next run saves nothing twice, and says which were saved before."""
    fake, log, record = tmp_path / "draft-tool", tmp_path / "calls.jsonl", tmp_path / P.PUSHED_FILE
    fake.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(log)!r},'a').write(json.dumps(sys.argv[1:])+'\\n')"
                    "\nprint('saved draft M7 to operator@example.com')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    drafts = json.dumps([{"key": "S1/1", "realm": "personal", "subject": "s", "body": "b", "for": "Wren",
                          "saved": None}])
    assert P.push(drafts, command=str(fake), record=record) == 0
    assert P.push(drafts, command=str(fake), record=record) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(x["draft_id"], x.get("recorded", False)) for x in lines] == [("M7", False), ("M7", True)]
    assert len(log.read_text().splitlines()) == 1


def test_push_without_a_draft_command_writes_the_outbox(tmp_path, monkeypatch, capsys):
    """No draft command (FAMILIAR_DRAFT_COMMAND unset): each draft is written as a text file, nothing saved or
    recorded, nothing to mark."""
    monkeypatch.delenv(P.DRAFT_COMMAND_ENV, raising=False)
    record, outbox = tmp_path / P.PUSHED_FILE, tmp_path / "outbox"
    drafts = json.dumps([{"key": "S1/1", "realm": "personal", "subject": "Paper", "body": "Hi Wren,\n\nAtin",
                          "for": "Wren", "saved": None}])
    assert P.push(drafts, record=record, outbox=outbox) == 0
    line = json.loads(capsys.readouterr().out)
    assert line["draft_id"] is None and line["written"] == str(outbox / "personal-S1_1.txt")
    text = (outbox / "personal-S1_1.txt").read_text()
    assert text.startswith("To: operator@example.com\nSubject: Paper\n\n[For Wren: ") and "Hi Wren," in text
    assert not record.exists()


def test_failed_draft_is_written_again(tmp_path):
    row = {"key": "S1/1", "realm": "personal", "person": "Wren", "what": "send Wren the paper", "quote": "q"}
    first = P.draft_for(tmp_path, row, lambda r, t: (*P.template(r), P.FALLBACK, None))
    again = P.draft_for(tmp_path, row, lambda r, t: ("Paper", "Hi Wren, here it is.", "claude-opus-5-5", None))
    assert first["composed_by"] == P.FALLBACK and again["composed_by"] == "claude-opus-5-5"
    assert P.draft_for(tmp_path, row, lambda r, t: ("x", "y", "z", None))["subject"] == "Paper"


# --- the merge repairs (familiar-merge, Dec 3: reviews/people-85194f0/triage.md) ------------------------------------

def _read(w):
    return L.fake_reader("p", "g", L.prompt(w, CFG.selves))[0]


def test_first_name_alone_is_not_a_listed_person():                          # 1
    wk = L.Weekend(fpeople.People([{"slug": "david-chalmers", "name": "David Chalmers", "one_line": "Philosopher."}]))
    assert wk.resolve("David") == ("met-david", False, False)
    assert wk.resolve("David Chalmers")[0] == "david-chalmers"
    assert L.Weekend(FILE).resolve("Mira")[0] == "mira"          # a one-word listed name is still that person
    sl = L.SessionLedger(CFG, "S", wk)
    sl.heard("t1", "Hi, I'm David. I build drones in Oakland.", 0.0, FRI)
    w = sl.take(6.1)
    out = sl.apply(w, _read(w), 8.0, FRI, "at")
    assert out.card["text"].startswith("Met David, 3:42 PM") and out.met_rows[0]["file"] is False


def test_a_card_held_by_the_gap_shows_when_it_clears():                      # 2
    sl = L.SessionLedger(CFG, "S", L.Weekend())
    sl.heard("t1", "Hi, I'm Wren Ito. I build memory tools.", 0.0, FRI)
    w = sl.take(6.1)
    assert sl.apply(w, _read(w), 8.0, FRI, "at").card
    sl.heard("t2", "I'll send you that paper on memory.", 12.0, FRI)
    w = sl.take(18.1)
    out = sl.apply(w, _read(w), 20.0, FRI, "at")
    assert out.card is None and out.held == "gap"                    # still under the gap at 20.0
    assert sl.release(21.0) is None and sl.release_due() == 8.0 + L.CARD_GAP_S
    late = sl.release(8.0 + L.CARD_GAP_S + 0.1)                     # the held items' card, once the gap has passed
    assert late["promises"] == ["S/1"] and "Promise" in late["text"] and sl.release(100.0) is None


def test_off_record_items_show_when_back_and_hour_still_drops():             # 2
    sl = L.SessionLedger(CFG, "S", L.Weekend())
    sl.heard("t1", "Hi, I'm Wren Ito. I build memory tools.", 0.0, FRI)
    w = sl.take(6.1)
    out = sl.apply(w, _read(w), 8.0, FRI, "at", silence="off_record")
    assert out.card is None and out.held == "off_record"
    assert sl.release(9.0)["met"] == [{"slug": "met-wren-ito", "name": "Wren Ito"}]
    sl.cards.extend([30.0 + k for k in range(L.CARDS_PER_HOUR)])
    sl.heard("t2", "I'll send you the deck.", 100.0, FRI)
    w = sl.take(107.0)
    assert sl.apply(w, _read(w), 107.0, FRI, "at").held == "hour" and sl.release(200.0) is None


def test_released_rows_read_as_shown(tmp_path):                              # 2
    folder = tmp_path / "personal" / "sessions" / "2026-12-04" / "S1"
    folder.mkdir(parents=True)
    _promise(folder, 1, "2026-12-04", "send Wren the paper", "Wren Ito")
    with open(folder / L.PROMISES_FILE) as f:
        row = json.loads(f.read())
    (folder / L.PROMISES_FILE).write_text(json.dumps({**row, "held": "gap"}) + "\n")
    L.append_jsonl(folder / L.READS_FILE, {"at": "x", "released": "c9", "met": [], "promises": ["S1/1"]})
    got = L.promise_rows(tmp_path, "personal")
    assert [(r["card_id"], r["held"]) for r in got] == [("c9", None)]


def test_one_quote_two_obligations():                                        # 3
    w = window("I'll send you my deck if you send me your paper.")
    q = "I'll send you my deck if you send me your paper"
    reply = {"promises": [{"person": "", "owner": "them", "what": "they will send you their deck", "quote": q},
                          {"person": "", "owner": "atin", "what": "send them your paper", "quote": q},
                          {"person": "", "owner": "atin", "what": "send them your paper", "quote": q}]}
    _, promises, _ = L.items(reply, w, ("Atin",))
    assert [p.owner for p in promises] == ["them", "atin"]


def test_first_push_without_local_home(tmp_path, capsys):                    # 4
    fake, log = tmp_path / "draft-tool", tmp_path / "calls.jsonl"
    fake.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(log)!r},'a').write(json.dumps(sys.argv[1:])+'\\n')"
                    "\nprint('saved draft M7 to operator@example.com')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    drafts = json.dumps([{"key": "S1/1", "realm": "personal", "subject": "s", "body": "b", "for": "Wren",
                          "saved": None}])
    record = tmp_path / "no-home-yet" / P.PUSHED_FILE
    assert P.push(drafts, command=str(fake), record=record) == 0 and record.exists()
    assert P.push(drafts, command=str(fake), record=record) == 0 and len(log.read_text().splitlines()) == 1
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    assert P.push(drafts, command=str(fake), record=blocked / P.PUSHED_FILE) == 1
    assert len(log.read_text().splitlines()) == 1                   # failed before any save
    capsys.readouterr()


def test_failed_model_draft_is_not_pushed(tmp_path, capsys):                 # 5
    fake, log = tmp_path / "draft-tool", tmp_path / "calls.jsonl"
    fake.write_text(f"#!{sys.executable}\nopen({str(log)!r},'a').write('x\\n')\nprint('saved draft M8 to a@b')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    drafts = json.dumps([{"key": "S1/1", "realm": "personal", "subject": "s", "body": "b", "for": "Wren",
                          "composed_by": P.FALLBACK, "saved": None}])
    assert P.push(drafts, command=str(fake), record=tmp_path / P.PUSHED_FILE) == 0
    assert not log.exists() and json.loads(capsys.readouterr().out)["skipped"] == P.FALLBACK


def test_card_time_is_the_cue_line():                                        # 6
    sl = L.SessionLedger(CFG, "S", L.Weekend())
    sl.heard("t0", "Long pause.", 0.0, FRI.replace(hour=15, minute=20))
    sl.heard("t1", "Hi, I'm Wren Ito. I build memory tools.", 1320.0, FRI)
    w = sl.take(1330.0)
    assert w.when == FRI and w.new[0].when.minute == 20
    out = sl.apply(w, _read(w), 1330.0, w.when, "at")
    assert out.card["text"].startswith("Met Wren Ito, 3:42 PM")
    assert out.met_rows[0]["when"].startswith("2026-12-04T15:42")


def test_international_names():                                              # 7
    assert L.cues("Hi, I'm Élodie Laurent.") == {"met"}
    for name in ("Élodie Laurent", "Mara van Dijk", "José de la Cruz"):
        w = window(f"Hi, I'm {name}. I study reefs.", "I'll send you the deck.")
        reply = {"met": [{"name": name, "does": "studies reefs", "quote": f"I'm {name}. I study reefs"}],
                 "promises": [{"person": name, "owner": "atin", "what": "send the deck",
                               "quote": "I'll send you the deck"}]}
        mets, promises, dropped = L.items(reply, w, ("Atin",))
        assert [m.name for m in mets] == [name] and promises[0].person == name, (name, dropped)
        wk = L.Weekend()
        wk.add({"slug": L.slug_for(name), "name": name, "file": False, "does": "x", "quote": "q", "when": None})
        assert [e.name for e, _ in wk.named(f"Have you seen {name} today?")] == [name]


def test_cue_split_across_lines():                                           # 8
    for first, second, half in (("I'm", "Wren Ito. I build memory tools.", "met"),
                                ("I'll", "send you the deck.", "promises"),
                                ("You should", "meet Jun.", "promises")):
        sl = L.SessionLedger(CFG, "S", L.Weekend())
        sl.heard("t1", first, 0.0, FRI)
        assert sl.heard("t2", second, 1.0, FRI), (first, second)
        w = sl.take(10.0)
        assert half in w.halves and [h.id for h in w.new] == ["t1", "t2"]
    sl = L.SessionLedger(CFG, "S", L.Weekend())
    sl.heard("t1", "I'll send you the deck.", 0.0, FRI)
    sl.take(10.0)
    assert not sl.heard("t2", "Thanks.", 11.0, FRI)                # a consumed cue is not read twice


def test_a_burst_keeps_the_cue_in_its_window():                              # 9
    sl = L.SessionLedger(CFG, "S", L.Weekend())
    sl.heard("t0", "I'll send you the deck.", 0.0, FRI)
    for k in range(45):
        sl.heard(f"x{k}", f"Line {k} of the backlog.", 0.1, FRI)
    w = sl.take(10.0)
    assert w.new[0].id == "t0" and len(w.new) == L.WINDOW_LINES
    rest = sl.take(10.0)
    assert rest is not None and rest.new[-1].id == "x44" and sl.take(10.0, force=True) is None


def test_people_met_are_shared_by_open_sessions(tmp_path):                   # 10
    root = tmp_path / "personal"
    a, b = L.Weekend.load(root, FILE), L.Weekend.load(root, FILE)
    sa, sb = L.SessionLedger(CFG, "A", a), L.SessionLedger(CFG, "B", b)
    sa.heard("t1", "Hi, I'm Wren Ito. I build memory tools.", 0.0, FRI)
    w = sa.take(7.0)
    sa.apply(w, _read(w), 7.0, FRI, "at")
    assert [e.name for e, _ in b.named("Have you met Wren Ito yet?")] == ["Wren Ito"]
    w = window("I'll send you the deck, Wren Ito.")
    reply = {"promises": [{"person": "Wren Ito", "owner": "atin", "what": "send Wren Ito the deck",
                           "quote": "I'll send you the deck, Wren Ito"}]}
    out = sb.apply(w, json.dumps(reply), 50.0, FRI, "at")
    assert out.promise_rows[0]["slug"] == "met-wren-ito"


def test_a_met_person_card_says_so():                                        # 11
    wk = L.Weekend()
    wk.add({"slug": "met-wren-ito", "name": "Wren Ito", "file": False, "does": "x", "quote": "q", "when": None})
    assert wk.card(wk.entries["met-wren-ito"], "mentioned")["person"]["kind"] == "met"


# --- the verification's two regressions (familiar-merge, Dec 3: reviews/people-ad11438/verify.md) ------------------

def test_a_sounds_like_spelling_is_the_listed_person():
    wk = L.Weekend(fpeople.People([
        {"slug": "saoirse-brennan", "name": "Saoirse Brennan", "one_line": "Writes.", "sounds_like": ["Sershabrennan"]},
        {"slug": "hollis-hale", "name": "Hollis Hale", "one_line": "Builds.",
         "sounds_like": ["Hollis Hail"]}]))
    assert wk.resolve("Sershabrennan")[:2] == ("saoirse-brennan", True)
    assert wk.resolve("Hollis Hail")[:2] == ("hollis-hale", True)
    assert wk.resolve("Saoirse") == ("met-saoirse", False, False)       # a first name alone is still a stranger's


def test_the_stop_reads_every_window(tmp_path, monkeypatch):
    import asyncio

    from aiohttp.test_utils import TestClient, TestServer

    from familiar import engines, server
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)

    async def scenario() -> list[str]:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        hub.ledger_cfg, hub.ledger_reader = L.Config(met=True, promises=True, model=L.FAKE), L.fake_reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file",
                                "sample_rate": 16000})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "I'll send you the deck.", "final": True})
            for k in range(44):
                await live.emit_line({"text": f"Line {k} of the backlog.", "final": True})
            await live.emit_line({"text": "And I'll email you the slides tonight.", "final": True})
            await ws.send_json({"type": "stop"})
            while (await asyncio.wait_for(ws.receive_json(), 20)).get("type") != "stopped":
                pass
        return [r["what"] for r in L.promise_rows(tmp_path, "personal")]

    kept = asyncio.run(scenario())
    assert any("deck" in w for w in kept) and any("slides tonight" in w for w in kept), kept
