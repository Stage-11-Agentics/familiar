"""(d3) Strike follow-ups, the Captain's car of Mon Dec 7: no copy of a struck word outlives the strike in the pages'
log, in a page a stop left waiting, or in a skipped page's source. Every line is made up."""
import json

from test_d3_page_names import INTRO, SPEECH, Model, at, home, lines_of, record, write  # noqa: F401 (home: fixture)

from familiar import pages


def test_the_checks_log_line_keeps_its_verdict_and_numbers_never_its_quote(home, monkeypatch, capsys):  # noqa: F811
    # (Strike N5) serve.log is no copy a strike reaches: the `pages_checked` line keeps no word of the transcript
    Model(monkeypatch, verdict="other", talk="12", line=INTRO, why="The host introduces Ivo Strand.")
    pages.make(write(record(), home), home)
    logged = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    assert "lattice gardens" not in json.dumps(logged).lower(), "a log line keeps the transcript's words"
    [checked] = [x for x in logged if x["event"] == "pages_checked"]
    assert checked["verdict"] == "other" and checked["talk"] == "12" and checked["line_words"] == len(INTRO.split())


HALLWAY = "so the landlord says the lease renews but we keep arguing about moving back home"


def test_a_neither_skip_keeps_no_hallway_line_in_its_source(home, monkeypatch):  # noqa: F811
    # (the verifier's F7, train 108) one record, two sessions. Session s1's only room word is a talk naming none
    # (10:36 to 10:42), then the hallway; s2 said `between` at 10:00, then a talk naming none (10:51 to 10:58). With
    # that talk unsaid, s1 falls back to its whole visit, hallway included, which the full source never held: a
    # `neither` skip leaves neither the hallway nor a talk naming none in source.json
    for sid, events in (("s1", [("talk", at(10, 36), "read", True), ("between", at(10, 42), "read", True)]),
                        ("s2", [("between", at(10, 0), "thanks", False), ("talk", at(10, 51), "read", True),
                                ("between", at(10, 58), "read", True)])):
        sdir = home / "personal" / "sessions" / "2026-12-06" / sid
        sdir.mkdir(parents=True)
        sdir.joinpath("events.jsonl").write_text("".join(json.dumps(
            {"kind": "room_talk", "state": st, "at": t, "by": by, **({"record_only": True} if only else {})}) + "\n"
            for st, t, by, only in events))
    lines = []
    for sid, (h, m, s), end in (("s1", (10, 35, 0), at(10, 50)), ("s2", (10, 50, 10), at(11, 0))):
        while at(h, m, s) < end:                                    # a line every 15 s; s1's hallway from 10:42:30
            hall = sid == "s1" and at(h, m, s) >= at(10, 42, 30)
            lines.append({"start": at(h, m, s), "end": at(h, m, s + 14), "who": "unknown",
                          "text": HALLWAY if hall else SPEECH, "session": sid, "id": f"t{len(lines)}"})
            s += 15
    visits = [{"id": "s1-1", "session": "s1", "session_started_at": at(10, 30), "arrived_at": at(10, 35),
               "left_at": at(10, 50), "source": "my_day", "left": "stopped", "off": []},
              {"id": "s2-1", "session": "s2", "session_started_at": at(10, 50), "arrived_at": at(10, 50, 10),
               "left_at": at(11, 0), "source": "my_day", "left": "ended", "off": []}]
    rec = write(record(lines=lines, visits=visits, talk_cards=[], arrived_at=at(10, 35), left_at=at(11, 0)), home)
    assert any(ln["text"] == HALLWAY for ln in pages.unsaid(rec, home).lines), "the control failed: no hallway unsaid"
    Model(monkeypatch, verdict="neither", talk=None, line=" ".join(SPEECH.split()[:8]), why="Not this talk.")
    state = pages.make(rec, home)
    assert (state["state"], state["reason"]) == ("skipped", "not_this_talk"), state
    assert HALLWAY not in lines_of(rec["id"], home), "a neither skip keeps hallway lines in source.json"
