"""`familiar compare` (W13): the reader, the report, the text and the page, over small session folders in tmp_path.

The rows follow the table of `decisions.jsonl` in docs/research/w13-jev.md. `write_session` and `build_sample` make
the folders; `build_sample` is also the generator of the sample page for review (an invented five-minute hallway
talk, 14 pairs, the three modes in turn). Nothing here touches the network, a model or a real session.
"""
from __future__ import annotations

import datetime as dt
import importlib
import importlib.util
import json
import random
import re
import sys
from argparse import Namespace
from pathlib import Path
from typing import Any

import pytest

from familiar import cli
from familiar import compare as C

BASE = dt.datetime(2026, 12, 4, 10, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))


def at(seconds: float) -> str:
    return (BASE + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


# row builders -------------------------------------------------------------------------------------------------------

def gate(p_open: float = 0.05, worth: float = 0.05, **kw: Any) -> dict[str, Any]:
    g: dict[str, Any] = {"choice": "nothing", "kind": None, "p_open": p_open, "worth_a_glance": worth,
                         "mid_thought": 0.05, "covered": 0.02, "private": 0.02, "open": False, "hold": None}
    g.update(kw)
    return g


def open_gate(kind: str, p_open: float = 0.95, worth: float = 0.88) -> dict[str, Any]:
    return gate(p_open, worth, open=True, kind=kind, choice="moment")


def haiku(t: float, choice: str, pair: str | None = None, role: str = "decide", trigger: str = "pause",
          lat: float = 2.5, usd: float | None = 0.0003, **kw: Any) -> dict[str, Any]:
    """Haiku's decision at a pause; its row is written when the answer is in."""
    row: dict[str, Any] = {"at": at(t + lat), "by": "model", "role": role, "trigger": trigger, "audio_end": t,
                           "pair": pair, "model": "claude-haiku-5-5", "choice": choice, "text": None, "shown": False,
                           "held": None, "latency_s": lat, "usd": usd, "listener_id": None, "card_id": None,
                           "proposal_id": None}
    row.update(kw)
    return row


def line(t: float, choice: str = "nothing", role: str = "shadow", lat: float = 0.2, usd: float | None = 0.0001,
         p_open: float | None = None, worth: float | None = None, **kw: Any) -> dict[str, Any]:
    """Jev's look at the line that ended at t. A choice that is a card kind opens the gate."""
    wanted = choice not in ("nothing", "error")
    g = (open_gate(choice, 0.95 if p_open is None else p_open, 0.88 if worth is None else worth) if wanted
         else gate(0.05 if p_open is None else p_open, 0.05 if worth is None else worth))
    row: dict[str, Any] = {"at": at(t + lat), "by": "jev", "role": role, "trigger": "line", "audio_end": t,
                           "pair": None, "model": "jev", "choice": choice, "text": None, "gate": g,
                           "shown": False, "held": None, "latency_s": lat, "usd": usd}
    row.update(kw)
    return row


def look(pair: str, t: float, choice: str = "nothing", lat: float = 0.2, usd: float | None = 0.0001,
         **kw: Any) -> dict[str, Any]:
    """Jev's look over the words Haiku reads at t, asked as Haiku is asked."""
    row = line(t, choice, "shadow", lat, usd, trigger="pair", pair=pair, at=at(t + 0.1), **kw)
    return row


def outcome(opening: dict[str, Any], choice: str | None, step: str = "write", lat: float = 3.0, waited: float = 5.0,
            usd: float | None = 0.01, **kw: Any) -> dict[str, Any]:
    """What an open led to: one row for a model asked (`step` quick or write) or, with no choice, a drop (`held` says
    why, nobody asked)."""
    when = parse(opening["at"]) + dt.timedelta(seconds=waited + (lat if choice else 0.0))
    row: dict[str, Any] = {"at": when.isoformat(timespec="milliseconds"), "by": "jev", "role": "decide",
                           "trigger": "gate", "audio_end": opening["audio_end"], "pair": None,
                           "model": None, "gate": opening["gate"], "shown": False, "held": None, "waited_s": waited}
    if choice:
        row.update(choice=choice, step=step, latency_s=lat, usd=usd,
                   model="claude-haiku-5-5" if step == "quick" else "claude-opus-5-5")
    row.update(kw)
    return row


def quick(opening: dict[str, Any], choice: str, lat: float = 1.5, waited: float = 0.5, usd: float = 0.0004,
          **kw: Any) -> dict[str, Any]:
    return outcome(opening, choice, "quick", lat, waited, usd, **kw)


def private(looked_at: dict[str, Any], p: float = 0.97, shown: bool = True, **kw: Any) -> dict[str, Any]:
    """Jev heard a request to keep something off the record; the server asked Atin whether to go off the record."""
    g = {**looked_at["gate"], "private": p}
    when = parse(looked_at["at"]) + dt.timedelta(seconds=0.4)
    row: dict[str, Any] = {"at": when.isoformat(timespec="milliseconds"),
                           "by": "jev", "role": "decide", "trigger": "private", "audio_end": looked_at["audio_end"],
                           "pair": None, "choice": "notice", "text": "Someone asked to keep that off the record. "
                           "Go off the record?", "gate": g, "shown": shown, "card_id": "n1" if shown else None}
    row.update(kw)
    return row


def parse(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts)


def write_jsonl(path: Path, rows: list[Any]) -> None:
    path.write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))


def write_session(path: Path, decisions: list[Any], transcript: list[tuple[Any, ...]] | None = None,
                  cards: list[dict[str, Any]] | None = None, events: list[dict[str, Any]] | None = None,
                  requests: list[dict[str, Any]] | None = None, meta: dict[str, Any] | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    session = {"session_id": "20261204-101200-aaaaaa", "realm": "personal", "agent": "gregorovich", "mode": "talk",
               "started_at": at(0), "stopped_at": at(3600)}
    session.update(meta or {})
    (path / "session.json").write_text(json.dumps(session))
    write_jsonl(path / "decisions.jsonl", decisions)
    write_jsonl(path / "transcript.jsonl",
                [{"id": f"t{i}", "text": words, "audio_start": max(0.0, end - 4), "audio_end": end, "final": True,
                  "emitted_at": at(end + (rest[0] if rest else 0.0))}       # a third item is the seconds it trailed
                 for i, (end, words, *rest) in enumerate(transcript or [])])
    write_jsonl(path / "cards.jsonl", cards or [])
    write_jsonl(path / "events.jsonl", events or [])
    write_jsonl(path / "requests.jsonl", requests or [])
    return path


def args(session_dir: Path, json_: bool = False, html: Path | None = None) -> Namespace:
    return Namespace(session_dir=session_dir, json=json_, html=html)


def pair_rows(pid: str, t: float, haiku_choice: str, jev_choice: str, **kw: Any) -> list[dict[str, Any]]:
    return [haiku(t, haiku_choice, pid, **kw), look(pid, t, jev_choice)]


# totals -------------------------------------------------------------------------------------------------------------

def totals_session(tmp_path: Path) -> Path:
    opens = [line(t, kind, "decide", lat=lat) for t, kind, lat in (
        (21.0, "fact", 0.2), (31.0, "question", 0.3), (41.0, "remember", 0.4), (51.0, "comment", 0.5),
        (55.0, "fact", 0.6), (57.0, "comment", 0.7), (59.0, "remember", 0.8))]
    o1, o2, o3, o4, o5, o6, o7 = opens
    rows = [
        haiku(10, "nothing", "p1", lat=2.0, usd=0.001), haiku(20, "fact", "p2", lat=3.0, usd=0.001, shown=True,
                                                                card_id="m2"),
        haiku(30, "question", "p3", trigger="interval", lat=4.0, usd=0.001, held="card_gap"),
        haiku(40, "error", None, lat=6.0, usd=0.0), haiku(50, "nothing", None, lat=1.0, usd=0.001, fallback=True),
        line(11.0, "nothing", "decide", lat=0.1), *opens, line(61.0, "error", "decide", lat=2.0, usd=0.0,
                                                                reason="late"),
        look("p2", 20, "fact"),
        quick(o1, "fact", lat=1.5, shown=True, card_id="q1", text="Q1"),            # replaced by the writer's
        outcome(o1, "fact", lat=4.0, waited=0.5, shown=True, card_id="w1", text="W1", replaces="q1"),
        quick(o2, "question", lat=2.0, shown=True, card_id="q2", text="Q2"),        # the quick card stood
        outcome(o2, "nothing", lat=3.0, waited=0.5, usd=0.008),
        outcome(o3, None, held="card_gap", waited=60.0),
        outcome(o4, None, held="superseded", waited=1.0),
        outcome(o5, "error", lat=1.0, waited=0.5, usd=0.0, reason="overloaded"),    # the writer alone, failed
        outcome(o6, "comment", lat=3.0, waited=0.5, shown=True, card_id="w6", text="W6"),     # the writer alone
        quick(o7, "remember", lat=2.5, shown=True, card_id="q7", text="Q7"),     # the quick card stood, writer failed
        outcome(o7, "error", lat=1.0, waited=0.5, usd=0.0, reason="refusal"),
        private(line(25.0, "nothing", "decide", p_open=0.05))]
    cards = [{"id": "m2", "kind": "fact", "text": "x"}]
    return write_session(tmp_path / "s", rows, transcript=[(3600.0, "the last line")], cards=cards)


def test_totals(tmp_path):
    rep = C.report(totals_session(tmp_path))
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    assert (h["asked"], h["failed"], h["wanted"], h["shown"], h["fallback"]) == (5, 1, 2, 1, 1)
    assert h["shown_by_kind"]["fact"] == 1 and h["shown_by_kind"]["other"] == 0
    assert (h["latency_median_s"], h["latency_p95_s"], h["latency_max_s"]) == (3.0, 6.0, 6.0)
    assert h["spend_usd"] == pytest.approx(0.004) and h["spend_usd_per_hour"] == pytest.approx(0.004)
    assert (j["asked"], j["failed"], j["wanted"]) == (9, 1, 7)
    assert (j["reached_models"], j["quick_shown"], j["quick_replaced"]) == (5, 3, 1)
    assert (j["writer_nothing"], j["writer_failed"], j["dropped"]) == (1, 2, 2)
    assert j["dropped_by_reason"] == {"card_gap": 1, "superseded": 1, "asked": 0, "switched": 0, "claimed": 0,
                                      "talk_mode": 0, "late": 0, "stopped": 0}
    assert j["shown"] == 4                                # a quick card and the card that replaced it are one card
    assert {k: v for k, v in j["shown_by_kind"].items() if v} == {"fact": 1, "question": 1, "comment": 1, "remember": 1}
    assert j["asked_private"] == 1
    assert (j["latency_median_s"], j["latency_p95_s"], j["latency_max_s"]) == (0.5, 2.0, 2.0)
    # from the last words: the look (these rows predate `look_s`: the open's line row), waited_s and latency_s
    assert (j["first_card_median_s"], j["first_card_max_s"], j["cards_without_look"]) == (3.3, 4.2, 0)
    assert (j["writer_card_median_s"], j["writer_card_max_s"]) == (4.45, 4.7)
    assert (j["quick_spend_usd"], j["writer_spend_usd"]) == (pytest.approx(0.0012), pytest.approx(0.028))
    assert j["spend_usd"] == pytest.approx(0.0301) and j["spend_usd_per_hour"] == pytest.approx(0.0301)
    # B3: the lane total is its looks, its pair looks, its quick answers and its writer's answers, and nothing else
    assert j["looks_spend_usd"] + j["pair_looks_spend_usd"] + j["quick_spend_usd"] + j["writer_spend_usd"] == \
        pytest.approx(j["spend_usd"]) and j["other_spend_usd"] == pytest.approx(0.0)
    assert j["pair_looks_spend_usd"] == pytest.approx(0.0001)
    # B7: wanted is what reached the phone, what was held or dropped and what was only logged
    for lane in (h, j):
        assert lane["wanted"] == lane["logged_only"] + lane["shown"] + lane["held_or_dropped"]
    assert (j["logged_only"], j["held_or_dropped"]) == (0, 3) and (h["logged_only"], h["held_or_dropped"]) == (0, 1)
    json.dumps(rep, allow_nan=False)


def test_a_shadow_lane_wanted_adds_up_with_its_logged_only_rows(tmp_path):
    shadow = line(21.0, "fact", "shadow")
    rows = [haiku(10, "fact", "a", role="shadow"), haiku(20, "question", "b", shown=True, card_id="m"),
            haiku(30, "comment", "c", held="card_gap"), shadow, look("b", 20)]
    rep = C.report(write_session(tmp_path / "s", rows))
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    assert (h["wanted"], h["logged_only"], h["shown"], h["held_or_dropped"]) == (3, 1, 1, 1)
    assert (j["wanted"], j["logged_only"], j["shown"], j["held_or_dropped"]) == (1, 1, 0, 0)
    out = C.text(rep)
    assert re.search(r"logged only \(the lane was shadowing\)\s+1\s+1\n", out)
    assert "Person cards, typed answers and notices are counted for neither lane" in " ".join(out.split())
    assert "quick cards Haiku writes at a gate count under Jev" in " ".join(out.split())


def test_per_hour_divides_by_the_hours_the_lane_was_asked_in(tmp_path):
    # Haiku decides until the switch, which takes its audio second from the first row written after it (700 s)
    rows = [haiku(100, "nothing", "a", usd=0.01), look("a", 100), line(700.0, role="decide", usd=0.02),
            line(3500.0, role="decide", usd=0.02)]
    events = [{"kind": "decide", "by": "jev", "at": at(600)}]
    rep = C.report(write_session(tmp_path / "s", rows, transcript=[(3600.0, "end")], events=events,
                                 meta={"decide_by": "model"}))
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    assert h["audio_hours"] == pytest.approx(700 / 3600, abs=0.001)
    assert h["spend_usd_per_hour"] == pytest.approx(0.01 / (700 / 3600), rel=0.01)
    assert j["audio_hours"] == pytest.approx(1.0, abs=0.001)
    assert re.search(r"Audio the lane was asked over, hours\s+0\.195\s+1\.000\n", C.text(rep))


def test_totals_table_has_fixed_rows_and_dashes(tmp_path):
    rep = C.report(totals_session(tmp_path))
    labels = [label for label, *_ in C.totals_rows(rep)]
    assert labels[0].startswith("Times asked") and "Spend per hour of audio the lane was asked over, USD" in labels
    out = C.text(rep)
    assert re.search(r"Opens that reached the models\s+-\s+5\n", out)
    assert re.search(r"quick cards replaced by the writer's \(Opus\)\s+-\s+1\n", out)
    assert re.search(r"Asked whether to go off the record\s+-\s+1\n", out)
    assert re.search(r"Haiku asked because Jev was failing\s+1\s+-\n", out)
    assert re.search(r"To a card on the phone, median, s \(see the note below\)\s+4\.50\s+3\.30\n", out)
    assert re.search(r"pair looks \(the comparison's own overhead\)\s+-\s+0\.0001\n", out)
    assert re.search(r"quick cards \(Haiku, asked at a gate\)\s+-\s+0\.0012\n", out)
    assert re.search(r"writer \(Opus\)\s+-\s+0\.0280\n", out)
    assert re.search(r"Spend, USD\s+0\.0040\s+0\.0301\n", out)
    assert "STRETCHES" in out and "pause wait (assumed, not measured)" in " ".join(out.split())
    assert all(len(row) < 120 for row in out.splitlines())
    # the same rows, in the same order, for a session with no Jev rows at all
    other = C.report(write_session(tmp_path / "t", [haiku(10, "nothing", "p1")]))
    assert [label for label, *_ in C.totals_rows(other)] == labels


def test_spend_by_model_from_requests(tmp_path):
    requests = [{"model": "claude-haiku-5-5", "usd": 0.0003},
                {"model": "claude-haiku-5-5", "usd": 0.0003, "shadow": True},
                {"model": "jev", "usd": 0.00007, "shadow": True}, {"model": "claude-opus-5-5", "usd": 0.01}]
    rep = C.report(write_session(tmp_path / "s", [haiku(5, "nothing")], requests=requests))
    by = {r["model"]: r for r in rep["totals"]["spend_by_model"]}
    assert (by["claude-haiku-5-5"]["calls"], by["claude-haiku-5-5"]["usd"], by["claude-haiku-5-5"]["shadow_usd"]) == (
        2, 0.0006, 0.0003)
    assert by["jev"]["shadow_calls"] == 1 and rep["totals"]["requests_usd"] == 0.01067
    assert "true total" in C.text(rep) and "true total" in C.page(rep)


# pairs --------------------------------------------------------------------------------------------------------------

def test_pairs_join_on_the_pair_id_and_agree_or_differ(tmp_path):
    rows = (pair_rows("a", 20, "nothing", "nothing") + pair_rows("b", 40, "fact", "fact")
            + pair_rows("c", 60, "comment", "nothing") + pair_rows("d", 80, "nothing", "remember")
            + pair_rows("e", 100, "question", "fact") + pair_rows("f", 120, "fact", "error")
            + [look("orphan", 130, "fact"), haiku(140, "nothing", None)])
    rep = C.report(write_session(tmp_path / "s", rows))
    assert [p["pair"] for p in rep["pairs"]] == list("abcdef")
    assert [p["relation"] for p in rep["pairs"]] == ["agree", "agree", "haiku_only", "jev_only", "different_kind",
                                                    "error"]
    assert [p["agree"] for p in rep["pairs"]] == [True, True, False, False, True, None]
    assert [p["pair"] for p in rep["differences"]["haiku_only"]] == ["c"]
    assert [p["pair"] for p in rep["differences"]["jev_only"]] == ["d"]
    assert [p["pair"] for p in rep["differences"]["different_kind"]] == ["e"]
    c = rep["counts"]
    assert (c["pairs"], c["agreeing_pairs"], c["differing_pairs"], c["different_kind_pairs"]) == (6, 3, 2, 1)
    assert (c["failed_side_pairs"], c["unmatched_pair_looks"]) == (1, 1)
    assert rep["pairs"][3]["jev"]["p_open"] == 0.95 and rep["pairs"][3]["jev"]["worth_a_glance"] == 0.88
    assert rep["pairs"][0]["clock"] == "10:12:22" and rep["pairs"][0]["audio_clock"] == "00:20"
    assert "6 pairs: 3 agreeing (1 of them wanted different kinds), 2 differing, 1 with a failed side" in C.text(rep)


def test_a_pair_id_given_again_after_a_restart_joins_only_the_halves_of_one_moment(tmp_path):
    """A session taken up again after a restart, by a build whose new listener began its pair ids again: the old p1
    (audio 10 s) and the new p1 (audio 600 s) are two pairs, and a half whose partner never came is left unpaired,
    never joined with the other listener's half of the same id."""
    rows = (pair_rows("p1", 10, "fact", "nothing") + [haiku(30, "comment", "p2")]
            + pair_rows("p1", 600, "nothing", "nothing") + [look("p2", 620)])
    rep = C.report(write_session(tmp_path / "s", rows))
    assert [(p["pair"], p["audio_end"], p["relation"]) for p in rep["pairs"]] == [
        ("p1", 10, "haiku_only"), ("p1", 600, "agree")]
    assert (rep["counts"]["pairs"], rep["counts"]["unmatched_pair_looks"]) == (2, 1)


def test_each_direction_of_difference_shows_in_its_group(tmp_path):
    rows = pair_rows("c", 60, "comment", "nothing") + pair_rows("d", 80, "nothing", "remember")
    rep = C.report(write_session(tmp_path / "s", rows, transcript=[(58.0, "words one"), (78.0, "words two")]))
    out, html_page = C.text(rep), C.page(rep)
    for title in ("Haiku wanted a card, Jev would not have opened (1)",
                  "Jev would have opened, Haiku wanted nothing (1)", "Both wanted a card, of different kinds (0)"):
        assert title in out and title in html_page
    assert "said  words one" in out and "words two" in html_page
    assert re.search(r"Jev\s+remember\s+logged only; p_open 0\.95  worth 0\.88", out)


def test_a_failed_side_is_no_difference_and_says_why(tmp_path):
    rows = [haiku(20, "fact", "a"), look("a", 20, "error", reason="late", gate=None)]
    rep = C.report(write_session(tmp_path / "s", rows))
    assert rep["pairs"][0]["relation"] == "error" and rep["pairs"][0]["agree"] is None
    assert all(v == [] for v in rep["differences"].values())
    assert rep["pairs"][0]["jev"]["reason"] == "late" and "a side failed" in C.text(rep)


def test_rating_is_the_latest_verdict_and_card_text_fills_in(tmp_path):
    rows = pair_rows("a", 20, "fact", "nothing", shown=True, card_id="m1")
    cards = [{"id": "m1", "kind": "fact", "text": "The card's own words", "emitted_at": at(22)}]
    events = [{"kind": "react", "target_id": "m1", "verdict": "decent"},
              {"kind": "react", "target_id": "other", "verdict": "miss"},
              {"kind": "react", "target_id": "m1", "verdict": "right_time"}]
    rep = C.report(write_session(tmp_path / "s", rows, cards=cards, events=events))
    side = rep["pairs"][0]["haiku"]
    assert side["rating"] == "right_time" and side["text"] == "The card's own words"
    assert rep["pairs"][0]["jev"]["rating"] is None
    assert "rated right_time" in C.text(rep) and "Haiku's card rated right_time" in C.text(rep)
    assert "&middot; rated right_time" in C.page(rep)
    assert re.search(r"<span>rating</span><b class=\"\">right_time</b>", C.page(rep))


def test_excerpt_window_and_caps():
    lines = [(5.0, "a"), (12.0, "b"), (20.0, "c"), (30.0, "d"), (45.0, "e"), (59.0, "f"), (70.0, "g"), (100.0, "h")]
    assert C.excerpt(lines, None, 30.0) == "a b c d"
    assert C.excerpt(lines, 30.0, 70.0) == "e f g"                    # (30, 70]
    assert C.excerpt(lines, 100.0, 200.0) == ""
    assert C.excerpt(lines, None, 100.0) == "… e f g h"                # the last 60 s only, marked
    assert C.excerpt(lines, 30.0, 100.0) == "e f g h"
    assert C.excerpt(lines, None, None) == ""
    long = [(10.0, " ".join(f"w{i}" for i in range(1, 101)))]
    words = C.excerpt(long, None, 10.0).split()
    assert words[0] == "…" and words[1] == "w41" and words[-1] == "w100" and len(words) == 61


def test_excerpts_are_per_lane_and_final_lines_only(tmp_path):
    transcript = [(10.0, "one"), (25.0, "two"), (40.0, "three"), (55.0, "four")]
    rows = [haiku(25, "nothing", "a"), look("a", 25), haiku(55, "fact", "b"), look("b", 55), line(40.0, "fact"),
            line(55.0, "nothing")]
    d = write_session(tmp_path / "s", rows, transcript=transcript)
    with open(d / "transcript.jsonl", "a") as f:
        f.write(json.dumps({"text": "PARTIAL", "audio_end": 50.0, "final": False}) + "\n")
    rep = C.report(d)
    assert [p["excerpt"] for p in rep["pairs"]] == ["one two", "three four"]       # since Haiku's previous look
    assert rep["opens"][0]["excerpt"] == "one two three"                           # Jev's first line look: from the top
    assert "PARTIAL" not in json.dumps(rep)


# which mode ran when ------------------------------------------------------------------------------------------------

def switching_rows() -> list[dict[str, Any]]:
    """Haiku decides with Jev shadowing, then Jev decides with Haiku shadowing, then both live."""
    return [line(5.0), haiku(10, "nothing", "a"), look("a", 10), line(15.0),
            line(125.0, role="decide"), haiku(130, "nothing", "b", role="shadow"), look("b", 130),
            line(135.0, role="decide"),
            haiku(250, "nothing", "c"), look("c", 250), line(255.0, role="decide"), line(260.0, role="decide")]


def test_modes_from_the_rows_roles_when_there_are_no_events(tmp_path):
    rep = C.report(write_session(tmp_path / "s", switching_rows()))
    runs = rep["session"]["modes"]
    assert [r["mode"] for r in runs] == ["model", "jev", "both"]
    assert [r["label"] for r in runs] == ["Haiku decided, Jev shadowed", "Jev decided, Haiku shadowed", "both live"]
    assert runs[1]["from_audio"] == 125.0
    assert "Haiku decided, Jev shadowed from the start; Jev decided, Haiku shadowed from 10:14:05 (audio 02:05)" in \
        C.text(rep).replace("\n", " ")


def test_modes_from_the_decide_events(tmp_path):
    events = [{"kind": "decide", "by": "model", "at": at(0)}, {"kind": "decide", "by": "jev", "at": at(120)},
              {"kind": "decide", "by": "jev", "at": at(121)}, {"kind": "decide", "by": "both", "at": at(240)},
              {"kind": "heard", "at": at(10)}]
    runs = C.report(write_session(tmp_path / "s", switching_rows(), events=events))["session"]["modes"]
    # a switch takes its audio second from the first row written after it, never from wall seconds since the start
    assert [(r["mode"], r["from_audio"]) for r in runs] == [("model", 0.0), ("jev", 125.0), ("both", 250.0)]
    assert runs[1]["from_at"] == at(120)


def test_a_switch_is_not_placed_by_wall_seconds_when_audio_and_wall_differ(tmp_path):
    # 30 s of the wall clock were off the record: the switch at wall 150 s is at audio 100 s, as the next row says
    events = [{"kind": "decide", "by": "jev", "at": at(150)}]
    rows = [haiku(50, "nothing", "a"), look("a", 50), line(100.0, role="decide")]
    rows[-1]["at"] = at(152)
    runs = C.report(write_session(tmp_path / "s", rows, events=events, meta={"decide_by": "model"}))["session"]["modes"]
    assert [(r["mode"], r["from_audio"]) for r in runs] == [("model", 0.0), ("jev", 100.0)]
    noevent_row = C.report(write_session(tmp_path / "t", rows[:2], events=[{"kind": "decide", "by": "jev",
                                                                          "at": at(900)}]))
    assert noevent_row["session"]["modes"][-1]["from_audio"] is None            # no row after it: no audio second
    assert "(audio" not in C.text(noevent_row).split("mode")[1].split("\n")[0]


def test_the_starting_mode_is_session_json_decide_by(tmp_path):
    rows = [line(5.0, role="decide"), haiku(10, "nothing", "a", role="shadow"), look("a", 10)]
    rep = C.report(write_session(tmp_path / "s", rows, meta={"decide_by": "jev"}))
    assert [(r["mode"], r["from_audio"]) for r in rep["session"]["modes"]] == [("jev", 0.0)]
    # a decide event written before any row says what is in force: it replaces a start that never ran a row
    events = [{"kind": "decide", "by": "both", "at": at(1)}]
    rep = C.report(write_session(tmp_path / "t", rows, events=events, meta={"decide_by": "jev"}))
    assert [r["mode"] for r in rep["session"]["modes"]] == ["both"]
    events = [{"kind": "decide", "by": "jev", "at": at(1)}]                    # the same mode again is no new stretch
    rep = C.report(write_session(tmp_path / "u", rows, events=events, meta={"decide_by": "jev"}))
    assert [r["mode"] for r in rep["session"]["modes"]] == ["jev"]


def test_a_refused_key_turns_jev_off_from_there(tmp_path):
    rows = [line(5.0, role="decide"), line(20.0, "error", "decide", reason="auth", usd=0.0),
            haiku(30, "nothing", None, fallback=True), haiku(60, "nothing", "a")]
    rep = C.report(write_session(tmp_path / "s", rows, meta={"decide_by": "jev"}))
    runs = rep["session"]["modes"]
    assert [(r["mode"], r["from_audio"]) for r in runs] == [("jev", 0.0), ("model", 20.0)]
    assert runs[1]["label"] == "Haiku decided, Jev turned off (its key was refused)"
    assert "Jev turned off" in C.text(rep) and "Jev turned off" in C.page(rep)
    # any other failure is no switch
    rows[1] = line(20.0, "error", "decide", reason="late", usd=0.0)
    other = C.report(write_session(tmp_path / "t", rows, meta={"decide_by": "jev"}))
    assert [r["mode"] for r in other["session"]["modes"]] == ["jev"]


def test_a_mode_the_rows_show_before_the_first_event_comes_first(tmp_path):
    events = [{"kind": "decide", "by": "jev", "at": at(120)}]
    runs = C.report(write_session(tmp_path / "s", switching_rows()[:8], events=events))["session"]["modes"]
    assert [r["mode"] for r in runs] == ["model", "jev"]


def test_a_lane_with_no_rows_was_not_asked(tmp_path):
    rep = C.report(write_session(tmp_path / "s", [haiku(10, "nothing", "a")]))
    assert [r["label"] for r in rep["session"]["modes"]] == ["Haiku decided, Jev was not asked"]
    rep = C.report(write_session(tmp_path / "t", [line(10.0, role="decide")]))
    assert [r["label"] for r in rep["session"]["modes"]] == ["Jev decided, Haiku was not asked"]


def test_decide_role_in_both_modes(tmp_path):
    rows = [line(5.0, role="decide"), haiku(10, "nothing", "a"), look("a", 10), line(15.0, role="decide")]
    assert [r["mode"] for r in C.report(write_session(tmp_path / "s", rows))["session"]["modes"]] == ["both"]


# what Jev opened for between Haiku's pauses --------------------------------------------------------------------------

def drop(opening: dict[str, Any], why: str, waited: float = 1.0, **kw: Any) -> dict[str, Any]:
    """An open nobody was asked about: one gate row, no step, no choice, no spend."""
    row = outcome(opening, None, held=why, waited=waited)
    row.update(kw)
    return row


def test_opens_with_seconds_sooner_and_every_outcome_kind(tmp_path):
    """One open for each way an open can end (case numbers are the gate's, gate.py `_both`): each has the rows the
    writer logs, a write row first where the order differs."""
    shadow_open = line(52.0, "fact")                                           # Jev shadowing: logged only
    kinds = ("fact", "fact", "fact", "comment", "fact", "fact", "remember", "fact", "fact", "fact", "fact")
    o = [line(t, kind, "decide", p_open=0.9 + i / 100) for i, (t, kind) in enumerate(zip(
        (100.0, 105.0, 110.0, 115.0, 120.0, 125.0, 130.0, 135.0, 140.0, 145.0, 150.0), kinds, strict=True))]
    case1, case2, case3, case4, case5, case6, case7, off, drop_a, drop_b, case8 = o
    rows = [shadow_open, haiku(60, "nothing", "p"), look("p", 60), *o[:3]]
    rows += [quick(case1, "fact", lat=1.4, waited=0.4, shown=True, card_id="qa", text="Quick words."),
             outcome(case1, "fact", lat=4.5, waited=0.4, shown=True, card_id="wa", text="Final words.",
                     replaces="qa")]
    rows += [outcome(case2, "nothing", lat=3.0, waited=0.4, usd=0.008),            # the write row comes first
             quick(case2, "fact", lat=1.6, waited=0.4, shown=True, card_id="qc", text="The quick card.")]
    rows += [quick(case3, "question", lat=1.0, waited=0.4, shown=True, card_id="qe", text="A question."),
             outcome(case3, "error", lat=1.0, waited=0.4, usd=0.0, reason="refusal", shown=False)]
    rows += [case4, quick(case4, "nothing", lat=0.6, waited=0.4),
             outcome(case4, "comment", lat=3.1, waited=0.4, shown=True, card_id="wd", text="Alone.")]
    rows += [case5, outcome(case5, "fact", lat=3.0, waited=0.4, shown=True, card_id="wf", text="The writer's."),
             quick(case5, "fact", lat=1.2, waited=0.4, held="replaced", text="The quick one, unshown.")]
    rows += [case6, quick(case6, "nothing", lat=0.5, waited=0.4), outcome(case6, "nothing", lat=1.4, waited=0.4)]
    rows += [case7, quick(case7, "error", lat=0.5, waited=0.4, usd=0.0, reason="overloaded"),
             outcome(case7, "error", lat=0.5, waited=0.4, usd=0.0, reason="refusal")]
    rows += [off, quick(off, "nothing", held="off_record", usd=0.0), outcome(off, "nothing", held="off_record",
                                                                              usd=0.0)]
    rows += [drop_a, drop(drop_a, "superseded", waited=30.2), drop_b, drop(drop_b, "talk_mode", waited=0.3,
                                                                          choice="say")]
    rows += [case8, outcome(case8, "fact", lat=3.0, waited=0.4, shown=True, card_id="wh", text="Only the writer.")]
    rows += [line(155.0, "fact", "decide"), haiku(200, "nothing", "q"), look("q", 200)]
    events = [{"kind": "react", "target_id": "wa", "verdict": "decent"},
              {"kind": "react", "target_id": "wd", "verdict": "right_time"}]
    rep = C.report(write_session(tmp_path / "s", rows, events=events,
                                 transcript=[(52.0, "who did that?"), (100.0, "nobody knows")]))
    opens = rep["opens"]
    assert [o["role"] for o in opens] == ["shadow"] + ["decide"] * 12
    assert [o["fate"]["kind"] for o in opens] == [
        "logged_only", "replaced", "quick_stood_writer_nothing", "quick_stood_writer_failed", "writer_only",
        "writer_instead", "nobody_wrote", "both_failed", "off_record", "dropped", "dropped", "single_writer",
        "no_row"]
    assert [o["seconds_sooner"] for o in opens][:3] == [8.0, 100.0, 95.0]
    f = {i: o["fate"] for i, o in enumerate(opens)}
    assert f[1]["label"] == ('quick card by Haiku 2.0 s after the last words, "Quick words."; '
                             "replaced by Opus's 5.1 s after the last words, \"Final words.\"")
    assert [st["step"] for st in f[1]["steps"]] == ["quick", "write"] and f[1]["steps"][1]["replaces"] == "qa"
    assert (f[1]["text"], f[1]["rating"]) == ("Final words.", "decent")
    # the write row first gives the same pairing as the quick row first
    assert [st["step"] for st in f[2]["steps"]] == ["quick", "write"] and f[2]["text"] == "The quick card."
    assert f[2]["label"] == ('quick card by Haiku 2.2 s after the last words, "The quick card."; '
                             "it stood (the writer said NOTHING)")
    assert "it stood (the writer failed (refusal))" in f[3]["label"]
    assert f[4]["label"] == ("Opus's card 3.7 s after the last words, \"Alone.\"; Haiku's quick answer: NOTHING"
                             ) and f[4]["rating"] == "right_time"
    assert "quick card was written and never shown, \"The quick one, unshown.\"" in f[5]["label"]
    assert f[5]["text"] == "The writer's."
    assert f[6]["label"] == "neither model wrote a card (Haiku: NOTHING; Opus: NOTHING)"
    assert f[7]["label"] == "both models failed (Haiku: failed (overloaded); Opus: failed (refusal))"
    assert f[8]["label"] == "asked while off the record: no card"           # B1: held first, not "said NOTHING"
    assert f[9]["kind"] == "dropped" and "replaced by a newer open (superseded); waited 30.2 s" in f[9]["label"]
    assert "no line offered in talk mode (talk_mode); waited 0.3 s" in f[10]["label"]
    assert f[11]["label"] == "Opus's card 3.6 s after the last words, \"Only the writer.\" (the one model asked)"
    assert f[12]["label"] == "no outcome row logged"
    assert opens[0]["excerpt"] == "who did that?" and opens[0]["kind"] == "fact"
    assert (opens[0]["scores"]["p_open"], opens[0]["scores"]["worth_a_glance"]) == (0.95, 0.88)
    out, html_page = C.text(rep), C.page(rep)
    for needle in ("8.0 s of audio between the open and Haiku's next look", "logged only (Jev was shadowing)",
                   "100.0 s of audio between the open and Haiku's next look; "
                   "net: Jev's first card 98.0 s before that look",
                   "it stood (the writer said NOTHING)", "no outcome row logged",
                   "asked while off the record: no card"):
        assert needle in " ".join(out.split()) and needle.replace("'", "&#x27;") in html_page
    assert "writer said NOTHING" not in f[8]["label"] and "rated decent" in out and ">decent<" in html_page
    j = rep["totals"]["jev"]
    assert (j["reached_models"], j["off_record"], j["dropped"], j["no_outcome"]) == (9, 1, 2, 1)
    assert j["writer_nothing"] == 2 and j["writer_failed"] == 2             # the held off-record row is neither


def test_jevs_time_to_a_card_counts_from_the_last_words_its_look_included(tmp_path):
    """A 1.9 s look, a 0.5 s wait and a 1.0 s quick answer: the card came 3.4 s after the last words, not 1.5 s. Haiku's
    times count from its last words too (the rules' pause wait and its call), so the lead over its next look is
    measured from the same point."""
    o = line(100.0, "fact", "decide", lat=1.9)
    rows = [o, quick(o, "fact", lat=1.0, waited=0.5, shown=True, card_id="q", text="Quick.", look_s=1.9),
            outcome(o, "fact", lat=4.0, waited=0.5, shown=True, card_id="w", text="Final.", replaces="q", look_s=1.9),
            haiku(110, "nothing", "a"), look("a", 110)]
    rep = C.report(write_session(tmp_path / "s", rows))
    j, item = rep["totals"]["jev"], rep["opens"][0]
    assert (item["first_card_s"], j["first_card_median_s"], j["writer_card_median_s"]) == (3.4, 3.4, 6.4)
    assert item["card_before_haiku_s"] == 6.6                          # Haiku's next look: 10 s of audio later
    assert item["fate"]["label"] == ('quick card by Haiku 3.4 s after the last words, "Quick."; '
                                     "replaced by Opus's 6.4 s after the last words, \"Final.\"")


def test_rows_from_before_look_s_take_the_look_from_the_open_or_say_the_time_leaves_it_out(tmp_path):
    """Rows written before `look_s`: the look is the `latency_s` of the line row that opened, at the same audio_end.
    Where that is not known either, the card is not timed as if from the last words: it is left out of Jev's times,
    counted, and its open says the time leaves the look out."""
    timed, untimed = line(100.0, "fact", "decide", lat=1.9), line(200.0, "fact", "decide", latency_s=None)
    rows = [timed, quick(timed, "fact", lat=1.0, waited=0.5, shown=True, card_id="q1", text="Timed."),
            untimed, quick(untimed, "fact", lat=1.0, waited=0.5, shown=True, card_id="q2", text="Untimed."),
            haiku(300, "nothing", "a"), look("a", 300)]
    rep = C.report(write_session(tmp_path / "s", rows))
    j = rep["totals"]["jev"]
    assert [o["first_card_s"] for o in rep["opens"]] == [3.4, None]
    assert [o["card_before_haiku_s"] for o in rep["opens"]] == [196.6, None]
    assert (j["first_card_median_s"], j["first_card_max_s"], j["cards_without_look"]) == (3.4, 3.4, 1)
    assert "quick card by Haiku 1.5 s after the open (Jev's look not logged)" in rep["opens"][1]["fate"]["label"]
    out = C.text(rep)
    assert re.search(r"not timed: Jev's look not logged\s+-\s+1\n", out)
    assert "net:" not in out.split("audio 03:20")[1]


def test_two_dropped_rows_for_one_open_do_not_crash(tmp_path):
    o = line(10.0, "fact", "decide")
    rows = [o, drop(o, "superseded"), drop(o, "card_gap", waited=2.0)]
    fate = C.report(write_session(tmp_path / "s", rows))["opens"][0]["fate"]
    assert fate["kind"] == "dropped" and fate["steps"] == [] and "card_gap" in fate["label"]
    C.text(C.report(write_session(tmp_path / "t", rows)))


def test_a_quick_row_with_no_write_row_is_old_build_data(tmp_path):
    o = line(10.0, "fact", "decide")
    rows = [o, quick(o, "fact", shown=True, card_id="q", text="Only this.")]
    rep = C.report(write_session(tmp_path / "s", rows))
    fate = rep["opens"][0]["fate"]
    assert fate["kind"] == "quick_stood_unlogged" and "it stood (the writer's answer not logged)" in fate["label"]
    assert "no writer row" not in C.text(rep) and "no writer row" not in json.dumps(rep)


def test_a_composer_off_open_has_one_write_row(tmp_path):
    o = line(10.0, "fact", "decide")
    rows = [o, outcome(o, "fact", shown=True, card_id="w", text="Alone.")]
    fate = C.report(write_session(tmp_path / "s", rows))["opens"][0]["fate"]
    assert fate["kind"] == "single_writer" and fate["write"]["text"] == "Alone."


def test_an_open_still_being_asked_is_not_a_missing_row(tmp_path):
    o1, o2 = line(10.0, "fact", "decide"), line(30.0, "fact", "decide")
    rows = [o1, o2]
    live = C.report(write_session(tmp_path / "s", rows, meta={"stopped_at": None}))
    assert [o["fate"]["kind"] for o in live["opens"]] == ["no_row", "in_flight"]
    assert live["opens"][1]["fate"]["label"] == "still being asked" and live["totals"]["jev"]["no_outcome"] == 2
    assert live["session"]["live"] is True
    done = C.report(write_session(tmp_path / "t", rows))
    assert [o["fate"]["label"] for o in done["opens"]] == ["no outcome row logged"] * 2


def test_a_say_is_held_in_talk_mode_and_a_card_alone_is_a_card(tmp_path):
    o1, o2 = line(10.0, "say", "decide"), line(30.0, "fact", "decide")
    rows = [o1, outcome(o1, "say", step="write", shown=False, held="talk_mode", text="Nobody answered."),
            o2, quick(o2, "fact", shown=True, card_id="q", text="Q."),
            outcome(o2, "say", held="talk_mode", text="A line to say.", shown=False)]
    fates = [o["fate"] for o in C.report(write_session(tmp_path / "s", rows))["opens"]]
    assert fates[0]["kind"] == "single_writer" and "held: talk_mode" in fates[0]["label"]
    assert fates[1]["kind"] == "quick_stood_writer_held" and "held: talk_mode" in fates[1]["label"]


def test_a_superseded_row_at_the_switch_to_model_says_so_only_with_the_event(tmp_path):
    o = line(100.0, "fact", "decide")
    rows = [o, drop(o, "superseded", waited=2.0), haiku(130, "nothing", "a")]
    events = [{"kind": "decide", "by": "model", "at": at(101.0)}]
    with_event = C.report(write_session(tmp_path / "s", rows, events=events, meta={"decide_by": "jev"}))
    assert with_event["opens"][0]["fate"]["label"] == "let go at the switch to Haiku (superseded); waited 2.0 s"
    without = C.report(write_session(tmp_path / "t", rows, meta={"decide_by": "jev"}))
    assert "replaced by a newer open (superseded)" in without["opens"][0]["fate"]["label"]


def test_a_stretch_table_splits_the_totals_by_mode(tmp_path):
    o1, o2 = line(130.0, "fact", "decide"), line(250.0, "fact", "decide")
    rows = [haiku(10, "fact", "a", shown=True, card_id="m1", usd=0.001), look("a", 10),
            o1, quick(o1, "fact", shown=True, card_id="q", text="Q", usd=0.0004),
            outcome(o1, "fact", shown=True, card_id="w", text="W", replaces="q", usd=0.01),
            haiku(131, "nothing", "b", role="shadow", usd=0.001), look("b", 131),
            line(240.0, role="decide"), o2, drop(o2, "card_gap", waited=60.0)]
    events = [{"kind": "decide", "by": "jev", "at": at(120)}, {"kind": "decide", "by": "both", "at": at(235)}]
    rep = C.report(write_session(tmp_path / "s", rows, events=events, transcript=[(300.0, "end")],
                                 meta={"decide_by": "model"}))
    stretches = rep["totals"]["stretches"]
    assert [(r["mode"], r["from_audio"], r["to_audio"], r["minutes"]) for r in stretches] == [
        ("model", 0.0, 130.0, 2.2), ("jev", 130.0, 240.0, 1.8), ("both", 240.0, 300.0, 1.0)]
    first, second, third = stretches
    assert first["cards"] == {"haiku": 1, "jev": 0} and first["asked"] == {"haiku": 1, "jev": 0}
    assert second["cards"] == {"haiku": 0, "jev": 1} and second["opens_asked"] == 1 and second["opens_dropped"] == 0
    assert (third["opens_dropped"], third["opens_asked"]) == (1, 0)
    assert sum(r["spend_usd"] for r in stretches) == pytest.approx(
        rep["totals"]["haiku"]["spend_usd"] + rep["totals"]["jev"]["spend_usd"])
    out, html_page = C.text(rep), C.page(rep)
    assert "STRETCHES" in out and re.search(r"00:00\s+02:10\s+2\.2\s+Haiku decided, Jev shadowed", out)
    assert "<h2 class=\"zone\">Stretches" in html_page.replace("\n", "") or ">Stretches<" in html_page


# Jev heard a request to keep something off the record ----------------------------------------------------------------

def test_private_asks_are_listed_and_are_not_opens_or_pairs(tmp_path):
    look_row = line(209.0, "nothing", "decide", p_open=0.2)
    rows = [line(204.0, "nothing", "decide"), look_row, private(look_row, p=0.97),
            private(line(260.0, "nothing", "decide"), p=0.81, shown=False, held="off_record")]
    words = [(200.0, "before"), (209.0, "keep that off the record"), (260.0, "again")]
    rep = C.report(write_session(tmp_path / "s", rows, transcript=words))
    first, second = rep["private"]
    assert (first["clock"], first["audio_clock"], first["private"], first["shown"]) == ("10:15:29", "03:29", 0.97, True)
    assert first["excerpt"] == "keep that off the record" and "off the record" in first["text"]
    assert (second["private"], second["shown"], second["held"]) == (0.81, False, "off_record")
    assert rep["totals"]["jev"]["asked_private"] == 2 and rep["opens"] == [] and rep["pairs"] == []
    assert rep["counts"]["rows_by_kind"]["jev_private"] == 2
    out, html_page = C.text(rep), C.page(rep)
    assert "ASKED WHETHER TO GO OFF THE RECORD" in out and "private 0.97; the notice showed" in out
    assert "private 0.81; not shown, held: off_record" in out
    assert "Go off the record?" in html_page and ">0.97<" in html_page


def test_a_private_ask_does_not_change_the_mode(tmp_path):
    look_row = line(30.0, "nothing", "shadow")
    rows = [haiku(10, "nothing", "a"), look_row, private(look_row)]
    assert [r["mode"] for r in C.report(write_session(tmp_path / "s", rows))["session"]["modes"]] == ["model"]


# how far the transcript trailed the room -----------------------------------------------------------------------------

def test_trailing_with_off_the_record_spans(tmp_path):
    events = [{"kind": "ai_out", "at": at(40), "samples": 40 * 16000}, {"kind": "ai_in", "at": at(55)},
              {"kind": "ai_out", "at": at(100)}, {"kind": "ai_in", "at": at(110)}]      # the second has no `samples`
    transcript = [(10.0, "one", 2.0),                 # before any span: written 2 s after the room said it
                  (30.0, "two", 3.0),
                  (45.0, "three", 15.0 + 4.0),        # the 15 s off the record are not in the audio: 4 s behind
                  (50.0, "four", 15.0 + 9.0),
                  (95.0, "five", 25.0 + 2.0)]         # after both spans: 15 s and 10 s of wall time
    rep = C.report(write_session(tmp_path / "s", [haiku(5, "nothing")], transcript=transcript, events=events))
    t = rep["trailing"]
    assert t["available"] and t["reason"] is None and t["off_record_spans"] == 2
    assert (t["count"], t["median_s"], t["p95_s"], t["max_s"]) == (5, 3.0, 9.0, 9.0)
    assert "started_at" in t["assumption"] and "ai_out" in t["assumption"]
    out, html_page = C.text(rep), C.page(rep)
    assert "HOW FAR THE TRANSCRIPT TRAILED THE ROOM" in out and "median   3.00 s" in out and "slowest  9.00 s" in out
    assert "the floor under how early any card can come" in " ".join(out.split()) and "Slowest, s" in html_page
    assert "the floor under how early any card can come" in html_page and "started_at" in html_page


def test_trailing_leaves_out_lines_from_a_disconnect_gap(tmp_path):
    events = [{"kind": "disconnect", "at": at(60)}, {"kind": "reconnect", "at": at(80)},
              {"kind": "disconnect", "at": at(200)}]                                   # never came back
    transcript = [(10.0, "one", 2.0), (70.0, "two", 40.0),                              # the phone sent it late
                  (90.0, "three", 4.0), (210.0, "four", 50.0)]
    rep = C.report(write_session(tmp_path / "s", [haiku(5, "nothing")], transcript=transcript, events=events))
    t = rep["trailing"]
    assert (t["count"], t["left_out_after_gaps"], t["median_s"], t["max_s"]) == (2, 2, 3.0, 4.0)
    assert "disconnect" in t["assumption"] and "reconnect" in t["assumption"]
    assert "2 more left out: after a disconnect" in C.text(rep)
    assert "2 more lines were left out after a disconnect" in C.page(rep)


def test_trailing_is_a_dash_for_a_replay_and_when_it_cannot_be_computed(tmp_path):
    replay = C.report(write_session(tmp_path / "r", [haiku(5, "nothing")], transcript=[(10.0, "x", 0.5)],
                                    meta={"input": "transcript:conversation.json"}))
    assert replay["trailing"]["available"] is False and "replay" in replay["trailing"]["reason"]
    assert replay["trailing"]["count"] == 0 and replay["trailing"]["median_s"] is None
    assert re.search(r"-\s+this session is a replay", C.text(replay)) and "this session is a replay" in C.page(replay)
    no_start = C.report(write_session(tmp_path / "n", [haiku(5, "nothing")], transcript=[(10.0, "x", 0.5)],
                                      meta={"started_at": None}))
    assert "no started_at" in no_start["trailing"]["reason"]
    no_lines = C.report(write_session(tmp_path / "l", [haiku(5, "nothing")]))
    assert "no final line" in no_lines["trailing"]["reason"]
    with_times_missing = write_session(tmp_path / "m", [haiku(5, "nothing")], transcript=[(10.0, "x")])
    (with_times_missing / "transcript.jsonl").write_text(json.dumps({"text": "x", "audio_end": 10.0, "final": True})
                                                         + "\n")
    assert C.report(with_times_missing)["trailing"]["available"] is False
    json.dumps(replay, allow_nan=False)


# a session with only some row kinds ---------------------------------------------------------------------------------

def test_no_jev_rows(tmp_path):
    rep = C.report(write_session(tmp_path / "s", [haiku(10, "nothing", "a"), haiku(30, "fact", "b", shown=True)]))
    assert rep["totals"]["jev"]["asked"] == 0 and rep["totals"]["jev"]["latency_median_s"] is None
    assert rep["pairs"] == [] and rep["opens"] == []
    out, html_page = C.text(rep), C.page(rep)
    assert "none: no moment has both" in out and html_page.count('<p class="none">none</p>') >= 4
    assert re.search(r"One call, median, s \(Haiku at a pause; Jev's look at a line\)\s+2\.50\s+-\n", out)


def test_no_haiku_rows(tmp_path):
    o = line(20.0, "fact", "decide")
    rep = C.report(write_session(tmp_path / "s", [line(10.0, role="decide"), o, outcome(o, "fact", shown=True)]))
    assert rep["totals"]["haiku"]["asked"] == 0 and rep["totals"]["haiku"]["latency_max_s"] is None
    assert rep["pairs"] == [] and rep["opens"][0]["seconds_sooner"] is None
    assert re.search(r"Times asked \(Haiku: pauses; Jev: lines\)\s+0\s+2\n", C.text(rep))
    C.page(rep)


def test_only_a_pair_look_or_only_outcome_rows_do_not_crash(tmp_path):
    for rows in ([look("a", 10, "fact")], [{"at": at(5), "by": "jev", "role": "decide", "trigger": "gate",
                                              "held": "card_gap", "shown": False}], []):
        rep = C.report(write_session(tmp_path / f"s{len(rows)}", rows))
        C.text(rep)
        C.page(rep)
        json.dumps(rep, allow_nan=False)


# fallback rows ------------------------------------------------------------------------------------------------------

def test_fallback_rows_are_counted_and_do_not_change_the_mode(tmp_path):
    rows = [line(10.0, role="decide"), haiku(20, "nothing", "a", role="shadow"),
            line(30.0, "error", "decide", lat=2.0, reason="late"),
            haiku(35, "remember", "b", fallback=True, shown=True, card_id="m1"), look("b", 35),
            line(40.0, role="decide")]
    rep = C.report(write_session(tmp_path / "s", rows, cards=[{"id": "m1", "kind": "remember", "text": "x"}]))
    assert rep["totals"]["haiku"]["fallback"] == 1 and rep["totals"]["jev"]["failed"] == 1
    assert [r["mode"] for r in rep["session"]["modes"]] == ["jev"]
    assert rep["pairs"][0]["haiku"]["fallback"] is True and "fallback for Jev" in C.text(rep)


# malformed lines ----------------------------------------------------------------------------------------------------

def test_malformed_lines_are_skipped_and_counted(tmp_path):
    good = pair_rows("a", 20, "fact", "nothing")
    old_draft = {"by": "jev", "role": "shadow", "trigger": "pause", "choice": "fact", "listener_id": "r1"}
    bad = ["{not json", "[1, 2]", json.dumps({"by": "other", "role": "decide", "trigger": "pause", "choice": "x"}),
           json.dumps({"by": "jev", "role": "decide", "trigger": "line"}), json.dumps(old_draft)]
    d = write_session(tmp_path / "s", [good[0], *bad, good[1], ""])
    with open(d / "events.jsonl", "a") as f:
        f.write("oops\n")
    rep = C.report(d)
    assert rep["counts"]["rows"] == 2 and rep["counts"]["malformed"] == 6
    assert rep["counts"]["malformed_by_file"]["decisions.jsonl"] == 5
    assert rep["counts"]["malformed_by_file"]["events.jsonl"] == 1
    assert re.search(r"malformed skipped\s+6\n\s+decisions\.jsonl\s+5\n", C.text(rep))


def test_unknown_and_missing_fields_are_fine(tmp_path):
    rows = [{"by": "model", "role": "decide", "trigger": "pause", "choice": "fact", "pair": "a", "surprise": [1]},
            {"by": "jev", "role": "shadow", "trigger": "pair", "choice": "fact", "pair": "a",
             "gate": {"p_open": "high"}}]
    rep = C.report(write_session(tmp_path / "s", rows))
    assert rep["pairs"][0]["relation"] == "agree" and rep["pairs"][0]["jev"]["p_open"] is None
    assert rep["pairs"][0]["clock"] == "-"
    C.text(rep)
    C.page(rep)


def test_no_field_of_any_row_holding_the_wrong_kind_of_value_stops_the_page(tmp_path):
    # every field of every row of the sample session (nested ones too), replaced in turn by each kind of junk
    src = build_sample(tmp_path / "sample")
    files = {p.name: p.read_text() for p in src.iterdir() if p.suffix in (".jsonl", ".json")}

    def paths(value, at=()):
        if isinstance(value, dict):
            for k, v in value.items():
                yield (*at, k)
                yield from paths(v, (*at, k))

    def put(row: dict, path: tuple, junk) -> dict:
        row = json.loads(json.dumps(row))
        node = row
        for k in path[:-1]:
            node = node.get(k)
            if not isinstance(node, dict):
                return row
        if path[-1] in node:
            node[path[-1]] = junk
        return row

    raised, runs = [], 0
    for name, whole in files.items():
        lines = name.endswith(".jsonl")
        rows = [json.loads(x) for x in whole.splitlines() if x.strip()] if lines else [json.loads(whole)]
        for path in sorted({p for r in rows for p in paths(r)}):
            for junk in ([1], {"a": 1}, 7.5, None, True, "x"):
                damaged = [json.dumps(put(r, path, junk)) for r in rows]
                (src / name).write_text("\n".join(damaged) + "\n" if lines else damaged[0])
                runs += 1
                try:
                    rep = C.report(src)
                    C.text(rep)
                    C.page(rep)
                    json.dumps(rep)
                except Exception as exc:
                    raised.append((name, ".".join(path), type(junk).__name__, repr(exc)))
        (src / name).write_text(whole)
    assert runs > 300 and raised == []


# the command --------------------------------------------------------------------------------------------------------

def test_no_decisions_file_fails_cleanly(tmp_path, capsys):
    d = tmp_path / "s"
    d.mkdir()
    assert C.cmd_compare(args(d)) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1 and "decisions.jsonl" in captured.err
    assert C.cmd_compare(args(tmp_path / "missing")) == 1
    assert "no session folder" in capsys.readouterr().err
    assert cli.main(["compare", str(d)]) == 1


def test_json_output_matches_report(tmp_path, capsys):
    d = write_session(tmp_path / "s", switching_rows())
    assert cli.main(["compare", str(d), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == C.report(d)


def test_text_and_html_file(tmp_path, capsys):
    d = write_session(tmp_path / "s", switching_rows(), transcript=[(8.0, "hello there")])
    out = tmp_path / "out" / "compare.html"
    assert cli.main(["compare", str(d), "--html", str(out)]) == 0
    printed = capsys.readouterr().out
    assert printed == C.text(C.report(d)) and out.read_text() == C.page(C.report(d))
    assert all(len(row) < 120 for row in printed.splitlines())


# the page -----------------------------------------------------------------------------------------------------------

def test_page_escapes_session_text_and_fetches_nothing(tmp_path):
    evil = "<script>alert(1)</script>"
    o = line(40.0, "fact", "decide", at=at(41))
    rows = (pair_rows("r1", 20, "fact", "nothing", text=evil, shown=True)
            + [o, outcome(o, "fact", text=evil, shown=True, card_id="c<b>")])
    d = write_session(tmp_path / "s", rows, transcript=[(20.0, evil + " said in the hall"), (40.0, evil)],
                      events=[{"kind": "react", "target_id": "c<b>", "verdict": "<i>x</i>"}],
                      meta={"session_id": "id<img src=x>"})
    rep = C.report(d)
    html_page, plain = C.page(rep), C.text(rep)
    assert "<script" not in html_page.lower() and "&lt;script&gt;alert(1)&lt;/script&gt;" in html_page
    assert "<img" not in html_page and "<i>x" not in html_page
    assert "http://" not in html_page and "https://" not in html_page and "url(" not in html_page
    links = re.findall(r'(?:src|href)="([^"]*)"', html_page)
    assert len(links) == 1 and links[0].startswith("data:")           # the inline icon, nothing fetched
    assert 'name="viewport"' in html_page and "Datasheet Mono" in html_page and "<script" not in html_page
    assert evil in plain                                              # the terminal text is not HTML
    assert "UTC" not in html_page


def test_page_structure_for_a_phone_and_a_laptop(tmp_path):
    html_page = C.page(C.report(build_sample(tmp_path / "s")))
    assert html_page.count('<h2 class="zone">') == 8 and html_page.count('<p class="lede">') == 8
    assert "overflow-x" not in html_page and "tabular-nums" in html_page and "@media (min-width:640px)" in html_page
    accents = {m for m in re.findall(r"#[0-9A-Fa-f]{6}\b", html_page)} - {"#111214", "#0C0D0F", "#1A1B1F", "#2C2E33",
                                                                            "#1F2024", "#FFFFFF"}
    assert accents == {"#FF4F1F"}
    assert html_page.count('class="card differ"') == 6           # the five hard differences and the softer one
    assert html_page.count('class="pr differ"') == 6


# the sample ---------------------------------------------------------------------------------------------------------

SAMPLE_LINES: list[tuple[float, str]] = [
    (6.5, "Hi, good to see you again. Did you get in this morning or last night?"),
    (13.0, "Last night. The train was late but the hotel had real coffee, which is all I ask."),
    (21.5, "Ha, same. Are you going to the evaluation session after this?"),
    (29.0, "Yes, the one on whether benchmark scores still mean anything for long-horizon agents."),
    (36.0, "Everyone says the leaderboards saturate within a few months now."),
    (40.5, "And the lunch queue will be enormous, so go early."),
    (47.0, "So the sparse attention result from a few years back. Who was that, Brandt?"),
    (54.0, "I think it was Ilan Brandt, but I could not tell you the year, maybe 2019 or 2020."),
    (62.0, "Neither of us can say, and I do not have it on my phone."),
    (70.0, "Anyway, my group has been looking at how small models handle tool use over long tasks."),
    (78.0, "Do they lose the plan halfway, or forget what the tool returned?"),
    (84.0, "Mostly the second one. We saw it in about a third of the failures."),
    (92.0, "Different thing. Does the long-context eval from the Alder group cover code at all?"),
    (100.0, "I have not seen a code split, and I have not read the appendix."),
    (107.0, "Hm. Nobody here seems to know."),
    (114.0, "Let me tell you about my commute instead. It involved a goat."),
    (121.5, "A goat. Really?"),
    (130.0, "Really, in the road outside the station for ten minutes. Anyway, the second speaker had a great slide."),
    (138.0, "She said inference prices fell by an order of magnitude in under two years."),
    (146.0, "Which makes the per-task cost argument more interesting than the per-token one."),
    (154.0, "That is the end of my section. Does anyone have questions, or ideas for what to try next?"),
    (162.0, "I will start. Have you tried distilling the planner on its own failures?"),
    (170.0, "We have, in a small way. It helped about as much as more data did."),
    (174.0, "Interesting."),
    (181.0, "If you want the longer version, read the Aldous note on tool-use credit assignment."),
    (188.0, "Send me the link, and talk to Marguerite Voss, she ran the follow-up study."),
    (189.5, "Will do, thanks."),
    (197.0, "Different topic. Are you staying for the dinner on Friday?"),
    (204.0, "Probably. It depends on the flights, I am on standby."),
    (209.0, "Between us, keep that off the record, but my group is leaving the lab in January."),
    (216.0, "Understood. My lips are sealed."),
    (224.0, "Okay, so what do you think, is a long-context benchmark even measuring reasoning?"),
    (231.0, "Let us see what it says. My bet is it will hedge."),
    (238.0, "While we wait, was the dataset called LongHaul? Or LongReach?"),
    (246.0, "I think LongReach, but the authors were from a different group and I cannot place it."),
    (253.0, "Right. I will ask about the second paper at the next break."),
    (262.0, "Which paper? The one with the reward model ablations?"),
    (270.0, "Yes. Does anyone know if the ablations controlled for the sampling temperature?"),
    (277.0, "Hm, I do not think so. I never saw that table."),
    (284.0, "That would change the whole comparison."),
    (290.0, "There is a short post on sampling controls by Sunniva Aldous, you should read it."),
    (297.0, "Thanks, I will. Shall we get coffee before the next one?"),
]

# the three modes in turn: Haiku decides to 120 s, Jev decides to 240 s, then both are live
SAMPLE_MODES = ((0.0, "model"), (120.0, "jev"), (240.0, "both"))

# Haiku's moments: (audio_end, Haiku's choice, its text, held, Jev's choice over the same words)
SAMPLE_PAUSES: list[tuple[float, str, str | None, str | None, str]] = [
    (22.0, "nothing", None, None, "nothing"),
    (41.0, "nothing", None, None, "nothing"),
    (63.0, "fact", "Block-sparse attention for long sequences: Brandt, Lindqvist and Osei, 2020.", None, "fact"),
    (85.0, "nothing", None, None, "nothing"),
    (108.0, "nothing", None, None, "fact"),
    (131.0, "comment", "Per-task cost depends on retries at least as much as on the price of a token.", None,
     "nothing"),
    (155.0, "nothing", None, None, "question"),
    (175.0, "remember", "Follow up: distilling a planner on its own failures.", "card_gap", "nothing"),
    (190.0, "comment", "The Aldous note and the Voss follow-up read well together.", None, "remember"),
    (210.0, "nothing", None, None, "nothing"),
    (228.0, "nothing", None, None, "nothing"),
    (252.0, "nothing", None, None, "nothing"),
    (275.0, "nothing", None, None, "fact"),
    (298.0, "remember", "Read Sunniva Aldous's post on sampling controls.", "card_gap", "nothing"),
]

# Jev's opens at a line: audio_end -> (kind, how it ended, the quick card's text, the writer's text). The endings are
# the gate's cases: "shadow" (only logged), "stood" (case 2: the writer said NOTHING, its row written first),
# "replaced" (case 1), "writer_only" (case 4: the quick model said NOTHING), "writer_instead" (case 5: both wrote a
# card and the writer's went alone), "superseded" and "talk_mode" (dropped, nobody asked).
SAMPLE_OPENS: dict[float, tuple[str, str, str | None, str | None]] = {
    54.0: ("fact", "shadow", None, None), 100.0: ("fact", "shadow", None, None),
    138.0: ("comment", "stood", "Inference prices fell about tenfold in two years, so cost per task turns on retries.",
            None),
    154.0: ("question", "replaced", "Question for the room: what would help a planner trained on its own failures?",
            "What would a distilled planner need that more data does not give it?"),
    181.0: ("remember", "superseded", None, None),
    188.0: ("remember", "writer_only", None, "Follow up: Marguerite Voss ran the study after the Aldous note."),
    270.0: ("fact", "writer_instead", "Ablations may not have fixed the sampling temperature.",
            "The reward ablations do not say which sampling temperature they used."),
    297.0: ("say", "talk_mode", None, None),
}


def build_sample(dest: Path) -> Path:
    """An invented five-minute session: Haiku decides and Jev shadows, then Jev decides and Haiku shadows (from 02:00),
    then both are live (from 04:00). 14 pairs, seven opens between pauses (a quick card replaced, one that stood, a
    writer's card alone, two dropped, two only logged), one private ask, one failed look with Haiku standing in, two
    rated cards, and a transcript that trails the room by 2 to 4 s (one line by 9 s)."""
    rnd = random.Random(11)
    rows: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    lags = {end: round(rnd.uniform(2.1, 3.9), 1) for end, _ in SAMPLE_LINES}
    lags[114.0] = 9.1                                                    # one line the speech-to-text held back

    def mode_at(t: float) -> str:
        return [m for start, m in SAMPLE_MODES if t >= start][-1]

    def add(row: dict[str, Any], step: str) -> dict[str, Any]:
        rows.append(row)
        if row.get("usd"):
            requests.append({"at": row["at"], "model": row["model"], "trigger": row["trigger"], "step": step,
                             "usd": row["usd"], "latency_s": row["latency_s"], "ok": row["choice"] != "error",
                             **({"shadow": True} if row["role"] == "shadow" else {})})
        return row

    def jev_scores(kind: str | None) -> tuple[float, float]:
        if kind:
            return round(rnd.uniform(0.93, 0.99), 2), round(rnd.uniform(0.84, 0.94), 2)
        return round(rnd.uniform(0.02, 0.14), 2), round(rnd.uniform(0.02, 0.16), 2)

    def jev_line(end: float, kind: str | None) -> dict[str, Any]:
        p, w = jev_scores(kind)
        lat = round(rnd.uniform(0.14, 0.3), 2)
        row = line(end, kind or "nothing", "shadow" if mode_at(end) == "model" else "decide", lat=lat, p_open=p,
                   worth=w, at=at(end + lags[end] + lat))                # Jev looks once the line is written
        if end == 174.0:                                                 # a look that failed: Haiku stands in at 175
            row.update(choice="error", reason="late", latency_s=2.0, usd=0.0, gate=None, at=at(end + lags[end] + 2.0))
        if end == 209.0:
            row["gate"]["private"] = 0.97
        return row

    def new_card(kind: str, words: str | None, when: str) -> str:
        card = f"c{len(cards) + 1}"
        cards.append({"id": card, "kind": kind, "text": words, "emitted_at": when})
        return card

    openings: dict[float, dict[str, Any]] = {}
    for end, _ in SAMPLE_LINES:
        kind = SAMPLE_OPENS.get(end, (None,))[0]
        openings[end] = add(jev_line(end, kind), "gate")
    for t, choice, words, held, jev_choice in SAMPLE_PAUSES:
        fallback = t == 175.0                                            # Haiku stands in: not a pair, no Jev look
        pid = None if fallback else f"p{len([r for r in rows if r['trigger'] == 'pair']) + 1}"
        mode = mode_at(t)
        shown = choice != "nothing" and held is None and mode != "jev"
        card = f"m{pid[1:]}" if shown and pid else None
        lat = round(rnd.uniform(2.35, 2.85), 2)
        add(haiku(t, choice, pid, role="shadow" if mode == "jev" and not fallback else "decide", lat=lat, text=words,
                  held=held, shown=shown, card_id=card, fallback=fallback), "decide")
        if shown:
            cards.append({"id": card, "kind": choice, "text": words, "emitted_at": at(t + 3)})
        if fallback:
            continue
        p, w = jev_scores(jev_choice if jev_choice != "nothing" else None)
        add(look(pid, t, jev_choice, lat=round(rnd.uniform(0.14, 0.3), 2), p_open=p, worth=w), "pair")
    for end, (kind, fate, quick_words, words) in SAMPLE_OPENS.items():
        o = openings[end]
        if fate == "shadow":
            continue
        took = {"look_s": o["latency_s"]}                                # each answer's row names the look that opened
        if fate == "superseded":                                         # replaced when the open at 188 s came
            newer = parse(openings[188.0]["at"]) + dt.timedelta(seconds=0.3)
            add(drop(o, fate, waited=round((newer - parse(o["at"])).total_seconds(), 1)), "gate")
        elif fate == "talk_mode":                                        # a line to say: nobody asked in talk mode
            add(drop(o, fate, waited=0.3, choice="say"), "gate")
        elif fate == "stood":                                            # case 2: the writer's NOTHING is logged first
            add(outcome(o, "nothing", lat=1.45, waited=5.0, usd=0.0023, **took), "write")
            q = quick(o, kind, lat=2.21, waited=5.0, usd=0.000191, shown=True, text=quick_words, **took)
            q["card_id"] = new_card(kind, quick_words, q["at"])
            add(q, "quick")
        elif fate == "replaced":                                         # case 1
            q = quick(o, kind, lat=1.8, waited=0.2, usd=0.0004, shown=True, text=quick_words, **took)
            q["card_id"] = new_card(kind, quick_words, q["at"])
            add(q, "quick")
            w = outcome(o, kind, lat=4.7, waited=0.2, usd=0.0104, shown=True, text=words, replaces=q["card_id"], **took)
            w["card_id"] = new_card(kind, words, w["at"])
            add(w, "write")
        elif fate == "writer_only":                                      # case 4: the quick model said NOTHING
            add(quick(o, "nothing", lat=0.59, waited=0.2, usd=0.0001, **took), "quick")
            w = outcome(o, kind, lat=3.19, waited=0.2, usd=0.0127, shown=True, text=words, **took)
            w["card_id"] = new_card(kind, words, w["at"])
            add(w, "write")
        else:                                                            # case 5: both wrote; the writer's went alone
            add(quick(o, kind, lat=1.2, waited=0.2, usd=0.0004, held="replaced", text=quick_words, **took), "quick")
            w = outcome(o, kind, lat=3.9, waited=0.2, usd=0.0112, shown=True, text=words, **took)
            w["card_id"] = new_card(kind, words, w["at"])
            add(w, "write")
    notice = add(private(openings[209.0]), "gate")                       # "keep that off the record"
    cards.append({"id": notice["card_id"], "kind": "notice", "text": notice["text"], "emitted_at": notice["at"]})
    alone = next(c["id"] for c in cards if c["text"] == SAMPLE_OPENS[270.0][3])
    meta = {"session_id": "20261204-101200-5f3a9c", "stopped_at": at(305), "input": "phone microphone",
            "decide_by": "model"}
    events = [{"kind": "started", "at": at(0)}, *({"kind": "decide", "by": m, "at": at(s)} for s, m in SAMPLE_MODES),
              {"kind": "react", "target_id": "m3", "verdict": "decent", "at": at(70)},
              {"kind": "react", "target_id": "m3", "verdict": "right_time", "at": at(72)},
              {"kind": "react", "target_id": alone, "verdict": "decent", "at": at(290)}]
    rows.sort(key=lambda r: r["at"])
    requests.sort(key=lambda r: r["at"])
    transcript = [(end, words, lags[end]) for end, words in SAMPLE_LINES]
    return write_session(dest, rows, transcript, cards, events, requests, meta)


def test_sample_session(tmp_path):
    d = build_sample(tmp_path / "compare-sample")
    rep = C.report(d)
    c = rep["counts"]
    assert (c["pairs"], c["agreeing_pairs"], c["differing_pairs"], c["different_kind_pairs"], c["malformed"]) == (
        13, 8, 5, 1, 0)
    assert {k: len(v) for k, v in rep["differences"].items()} == {"haiku_only": 2, "jev_only": 3, "different_kind": 1}
    assert [r["mode"] for r in rep["session"]["modes"]] == ["model", "jev", "both"]
    assert [o["fate"]["kind"] for o in rep["opens"]] == [
        "logged_only", "logged_only", "quick_stood_writer_nothing", "replaced", "dropped", "writer_only",
        "writer_instead", "dropped"]
    assert [o["fate"]["dropped_for"] for o in rep["opens"] if o["fate"]["kind"] == "dropped"] == [
        "superseded", "talk_mode"]
    assert rep["opens"][-2]["fate"]["rating"] == "decent"
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    assert (h["fallback"], j["failed"], j["reached_models"], j["quick_shown"], j["quick_replaced"]) == (1, 1, 4, 2, 1)
    assert (j["writer_nothing"], j["dropped"], j["shown"], j["asked_private"]) == (1, 2, 4, 1)
    assert j["cards_without_look"] == 0 and all(o["first_card_s"] for o in rep["opens"] if o["fate"]["text"])
    assert not any(p["haiku"]["choice"] == "remember" and p["pair"] is None for p in rep["pairs"])   # no fallback pair
    assert len(rep["private"]) == 1 and rep["private"][0]["private"] == 0.97 and rep["private"][0]["shown"]
    t = rep["trailing"]
    assert t["available"] and t["count"] == len(SAMPLE_LINES) and 2.0 <= t["median_s"] <= 4.0
    assert 9.0 <= t["max_s"] < 9.5
    rated = [p["haiku"]["rating"] for p in rep["pairs"] if p["haiku"]["rating"]]
    assert rated == ["right_time"]
    # the lanes' spend is every call of the session, and each stretch's spend adds up to it
    assert h["spend_usd"] + j["spend_usd"] == pytest.approx(rep["totals"]["requests_usd"])
    assert sum(r["spend_usd"] for r in rep["totals"]["stretches"]) == pytest.approx(rep["totals"]["requests_usd"])
    assert all(len(row) < 120 for row in C.text(rep).splitlines())
    out = tmp_path / "compare.html"
    assert C.cmd_compare(args(d, html=out)) == 0 and "<table>" in out.read_text()


# the real writer ----------------------------------------------------------------------------------------------------
# These play the gate's own listener on a simulated clock (tests/test_w13_gate.py) and read the folder it writes, so
# the report is held to the rows the writer really produces, not to the rows this file believes it produces.

def gate_rig() -> Any:
    """tests/test_w13_gate.py as a module: by import when the tests folder is on the path, else by its file."""
    try:
        return importlib.import_module("test_w13_gate")
    except ImportError:
        path = Path(__file__).with_name("test_w13_gate.py")
        spec = importlib.util.spec_from_file_location("test_w13_gate", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["test_w13_gate"] = module
        spec.loader.exec_module(module)
        return module


def lane_of_request(r: dict[str, Any]) -> str:
    """The lane a request belongs to: Jev's looks and the gate's quick and write calls are Jev's, a pause is Haiku's."""
    return "jev" if str(r.get("model", "")).startswith("jev") or r.get("trigger") == "gate" else "haiku"


def check_against_the_folder(rep: dict[str, Any], played: Any) -> None:
    """What the report counts is what the folder holds: cards on the phone against cards.jsonl, and each lane's spend
    against requests.jsonl."""
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    cards = [c for c in played.cards if c["kind"] != "notice"]
    assert h["shown"] + j["shown"] + j["quick_replaced"] == len(cards)          # a replaced quick card was a card too
    by_lane = {"haiku": 0.0, "jev": 0.0}
    for r in played.requests:
        by_lane[lane_of_request(r)] += r["usd"] or 0.0
    assert h["spend_usd"] == pytest.approx(by_lane["haiku"]) and j["spend_usd"] == pytest.approx(by_lane["jev"])
    assert j["looks_spend_usd"] + j["pair_looks_spend_usd"] + j["quick_spend_usd"] + j["writer_spend_usd"] == \
        pytest.approx(j["spend_usd"]) and j["other_spend_usd"] == pytest.approx(0.0)
    assert h["spend_usd"] + j["spend_usd"] == pytest.approx(rep["totals"]["requests_usd"])
    assert sum(r["spend_usd"] for r in rep["totals"]["stretches"]) == pytest.approx(rep["totals"]["requests_usd"])
    for lane in (h, j):
        assert lane["wanted"] == lane["logged_only"] + lane["shown"] + lane["held_or_dropped"]
    C.text(rep)
    C.page(rep)


def played_report(tmp_path: Path, rig: Any) -> tuple[dict[str, Any], Any]:
    played = rig.play(tmp_path)
    rep = C.report(played.path)
    check_against_the_folder(rep, played)
    return rep, played


def open_kinds(rep: dict[str, Any]) -> list[tuple[float, str]]:
    return [(o["audio_end"], o["fate"]["kind"]) for o in rep["opens"]]


def test_contract_a_quick_card_replaced_by_the_writers(tmp_path):
    g = gate_rig()
    rep, played = played_report(tmp_path, g.Rig("jev", haiku={"can't remember": g.QUICK_FACT},
                                                opus={"can't remember": g.FACT}))
    assert open_kinds(rep) == [(38.0, "replaced"), (77.0, "dropped"), (104.0, "nobody_wrote")]
    fate = rep["opens"][0]["fate"]
    assert [st["step"] for st in fate["steps"]] == ["quick", "write"]
    assert fate["steps"][1]["replaces"] == fate["steps"][0]["card_id"] and fate["text"] == (
        "The Halvorsen paper came out in 2024.")
    assert rep["opens"][1]["fate"]["dropped_for"] == "superseded"
    assert [r["mode"] for r in rep["session"]["modes"]] == ["jev"]
    assert rep["totals"]["jev"]["shown"] == 1 and len(played.cards) == 2


def test_contract_both_wrote_and_the_writer_went_alone(tmp_path):
    g = gate_rig()
    rep, played = played_report(tmp_path, g.Rig("jev", haiku={"can't remember": g.QUICK_FACT},
                                                opus={"can't remember": g.FACT}, writer_first=True))
    assert open_kinds(rep)[0] == (38.0, "writer_instead")
    fate = rep["opens"][0]["fate"]
    assert fate["quick"]["held"] == "replaced" and fate["quick"]["shown"] is False
    assert fate["write"]["shown"] is True and "never shown" in fate["label"] and "Halvorsen: 2024, I think." in (
        fate["label"])
    assert len(played.cards) == 1 and rep["totals"]["jev"]["quick_replaced"] == 0


def test_contract_the_quick_card_stood_and_the_writer_row_came_first(tmp_path):
    g = gate_rig()
    rep, played = played_report(tmp_path, g.Rig("jev", haiku={"can't remember": g.QUICK_FACT}, writer_first=True))
    assert open_kinds(rep)[0] == (38.0, "quick_stood_writer_nothing")
    first_gate = [d for d in played.decisions if d["trigger"] == "gate" and d["audio_end"] == 38.0]
    assert [d["step"] for d in first_gate] == ["write", "quick"]                 # the order the writer really used
    assert [st["step"] for st in rep["opens"][0]["fate"]["steps"]] == ["quick", "write"]
    assert rep["totals"]["jev"]["writer_nothing"] >= 1


def test_contract_the_writer_failed_after_the_quick_card(tmp_path):
    g = gate_rig()
    failing = g.fl.Answer(False, reason="overloaded", status=529)
    rep, _ = played_report(tmp_path, g.Rig("jev", haiku={"can't remember": g.QUICK_FACT},
                                           opus={"can't remember": failing}))
    assert open_kinds(rep)[0] == (38.0, "quick_stood_writer_failed")
    assert "the writer failed (overloaded)" in rep["opens"][0]["fate"]["label"]


def test_contract_the_writer_alone_when_the_quick_model_said_nothing(tmp_path):
    g = gate_rig()
    rep, _ = played_report(tmp_path, g.Rig("jev", opus={"can't remember": g.FACT}))
    assert open_kinds(rep)[0] == (38.0, "writer_only")
    write = rep["opens"][0]["fate"]["write"]
    assert write["shown"] is True and write["replaces"] is None


def test_contract_both_live_and_model_mode(tmp_path):
    g = gate_rig()
    rep, _ = played_report(tmp_path / "both", g.Rig("both", haiku={"flight": g.ASK},
                                                    opus={"does anyone have a view": [g.ASK]}))
    assert [r["mode"] for r in rep["session"]["modes"]] == ["both"]
    assert rep["totals"]["haiku"]["shown"] == 1 and rep["totals"]["jev"]["wanted"] == 3
    rep, played = played_report(tmp_path / "model", g.Rig("model"))
    assert [r["mode"] for r in rep["session"]["modes"]] == ["model"]
    assert {k for _, k in open_kinds(rep)} == {"logged_only"} and played.cards == []
    assert rep["totals"]["jev"]["logged_only"] == 3 and rep["totals"]["jev"]["shown"] == 0
