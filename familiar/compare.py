"""The comparison of the two lanes: `familiar compare <session_dir> [--json] [--html FILE]`.

A session can have two lanes that decide when a card is worth showing: Haiku (`by: model`), asked at each pause, and
Jev (`by: jev`), which looks at every transcript line and, when its gate opens, has a writer model write the card. The
server writes every look and decision of either to `decisions.jsonl` in the session folder; the table of its rows is in
`docs/research/w13-jev.md`. This module reads that file, with the transcript, cards, events, requests and session.json
beside it, and reports what each lane was asked, wanted, showed, how fast it was and what it cost; where the two gave
different answers over the same words; and what Jev opened for between Haiku's pauses. The result is plain data
(`report`), fixed-width text (`text`) and one self-contained HTML page (`page`).

Row kinds, told apart by `by` and `trigger`:
  Haiku's decision   by model, trigger pause|interval, pair (a string) shared with a Jev pair look
  Jev's look         by jev, trigger line (the gate's scores; `gate.open` when it opened)
  Jev's pair look    by jev, trigger pair, over exactly the words Haiku read at that moment
  an open's outcome  by jev, trigger gate: one row per model asked at the open (`step` quick: Haiku's quick card, which
                     shows first; `step` write: the writer's card, which replaces it), or, with no `step`, a drop
                     (held card_gap, superseded, talk_mode, late or stopped; nobody was asked)
  a private ask      by jev, trigger private: Jev heard a request to keep something off the record and the server
                     asked Atin whether to go off the record (choice notice)

Rows are read tolerantly: unknown fields are ignored, optional fields may be missing, and a line that is not a JSON
object, or is not one of the kinds above, is skipped and counted. Times are local, as written in the files.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import math
import os
import statistics
import sys
import textwrap
from pathlib import Path
from typing import Any

from familiar.protocol import EXIT_FAILED, EXIT_OK
from familiar.store import CARDS, EVENTS, REQUESTS, SESSION_JSON, TRANSCRIPT

DECISIONS = "decisions.jsonl"
LANES = ("haiku", "jev")
LANE_NAME = {"haiku": "Haiku", "jev": "Jev"}
BY_LANE = {"model": "haiku", "jev": "jev"}                       # the file's `by` to the lane
TRIGGERS = {"model": ("pause", "interval"), "jev": ("line", "pair", "gate", "private")}
STEPS = ("quick", "write")
ROLES = ("decide", "shadow")
KINDS = ("fact", "question", "remember", "comment", "answer", "say")
NO_CARD = ("nothing", "error")                                   # a choice that wants no card
# why an open is dropped, nobody asked
DROPS = ("card_gap", "superseded", "asked", "switched", "claimed", "talk_mode", "late", "stopped")
DROP_LABEL = {"card_gap": "held past the card spacing (card_gap)",
              "superseded": "replaced by a newer open (superseded)",
              "asked": "the models had already read those words (asked)",
              "switched": "let go at the switch to Haiku (switched)",
              "claimed": "his words to the app, not the room's (claimed)",
              "talk_mode": "no line offered in talk mode (talk_mode)", "late": "too late to show (late)",
              "stopped": "the session stopped (stopped)"}
MODES = ("model", "jev", "both")
PAUSE_WAIT_S = 1.5                                               # the rules' quiet before Haiku is asked
EXCERPT_SECONDS = 60.0
EXCERPT_WORDS = 60
DASH = "-"
ELLIPSIS = "…"
TEXT_WIDTH = 118
SCORES = ("p_open", "worth_a_glance", "mid_thought", "covered", "private")

RELATION_LABEL = {"agree": "agree", "different_kind": "different kind", "haiku_only": "Haiku only",
                  "jev_only": "Jev only", "error": "a side failed"}
GROUPS = (("haiku_only", "Haiku wanted a card, Jev would not have opened"),
          ("jev_only", "Jev would have opened, Haiku wanted nothing"),
          ("different_kind", "Both wanted a card, of different kinds"))


# reading ----------------------------------------------------------------------------------------------------------

def read_rows(path: Path) -> tuple[list[dict[str, Any]], int]:
    """The JSON objects of a JSONL file and the count of lines skipped. A missing file is no rows."""
    if not path.is_file():
        return [], 0
    rows: list[dict[str, Any]] = []
    bad = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def num(value: Any) -> float | None:
    """A finite number, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def string(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def parse_at(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        parsed = dt.datetime.fromisoformat(ts)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.astimezone()


def clock(ts: str | None) -> str:
    """The local wall clock of a timestamp as written in the file: HH:MM:SS."""
    parsed = parse_at(ts)
    return parsed.strftime("%H:%M:%S") if parsed else DASH


def stamp(ts: str | None) -> str:
    """Local date, time and offset as written in the file: 2026-12-04 10:15:02-08:00."""
    parsed = parse_at(ts)
    return parsed.isoformat(sep=" ", timespec="seconds") if parsed else DASH


def mmss(seconds: float | None) -> str:
    if seconds is None:
        return DASH
    whole = max(0, int(seconds))
    return f"{whole // 60:02d}:{whole % 60:02d}"


def clean_gate(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    gate: dict[str, Any] = {key: num(raw.get(key)) for key in SCORES}
    gate["choice"] = string(raw.get("choice"))
    gate["kind"] = string(raw.get("kind"))
    gate["open"] = raw["open"] if isinstance(raw.get("open"), bool) else None
    gate["hold"] = string(raw.get("hold"))
    return gate


def clean_decision(raw: dict[str, Any], n: int) -> dict[str, Any] | None:
    """One decision row with known fields only, or None when it is not one of the row kinds. A `gate` row may lack
    `choice` (an open dropped, nobody asked): it reads as `nothing`; a `private` row reads as `notice`."""
    by, role, trigger = string(raw.get("by")), string(raw.get("role")), string(raw.get("trigger"))
    if by not in TRIGGERS or role not in ROLES or trigger not in TRIGGERS[by]:    # a list or a dict is no name
        return None
    choice = string(raw.get("choice")) or {"gate": "nothing", "private": "notice"}.get(trigger)
    if choice is None:
        return None
    return {"n": n, "at": string(raw.get("at")), "audio_end": num(raw.get("audio_end")), "lane": BY_LANE[by],
            "by": by, "role": role, "trigger": trigger, "pair": string(raw.get("pair")),
            "model": string(raw.get("model")), "choice": choice, "text": string(raw.get("text")),
            "gate": clean_gate(raw.get("gate")), "shown": raw.get("shown") is True, "held": string(raw.get("held")),
            "reason": string(raw.get("reason")), "latency_s": num(raw.get("latency_s")), "usd": num(raw.get("usd")),
            "waited_s": num(raw.get("waited_s")), "look_s": num(raw.get("look_s")),
            "card_id": string(raw.get("card_id")), "proposal_id": string(raw.get("proposal_id")),
            "fallback": raw.get("fallback") is True,
            "step": string(raw.get("step")) if raw.get("step") in STEPS else None,
            "replaces": string(raw.get("replaces"))}


def sort_key(d: dict[str, Any]) -> tuple[dt.datetime, int]:
    return parse_at(d["at"]) or dt.datetime.min.replace(tzinfo=dt.UTC), d["n"]


def wants(d: dict[str, Any]) -> bool:
    return d["choice"] not in NO_CARD


def opened(d: dict[str, Any]) -> bool:
    """A Jev `line` row whose gate opened (else, with no gate recorded, whose choice asks for a card)."""
    gate = d["gate"]
    return gate["open"] if gate and gate["open"] is not None else wants(d)


def dropped(d: dict[str, Any]) -> bool:
    """A `gate` row for an open dropped with nobody asked: no `step`, held for one of the drop reasons, no spend."""
    return d["trigger"] == "gate" and not d["step"] and d["held"] in DROPS and not d["usd"] and not d["shown"]


def step_of(d: dict[str, Any]) -> str:
    """The model a `gate` row belongs to: `quick` (Haiku) or `write` (the writer; also the one row of an open whose two
    answers came in the same second, and a row with no `step`)."""
    return d["step"] or "write"


# excerpts ---------------------------------------------------------------------------------------------------------

def final_lines(rows: list[dict[str, Any]]) -> list[tuple[float, str]]:
    """The final transcript lines as (audio_end, text), in audio order."""
    lines = []
    for row in rows:
        end, text = num(row.get("audio_end")), string(row.get("text"))
        if row.get("final", True) is True and end is not None and text and text.strip():
            lines.append((end, text.strip()))
    return sorted(lines, key=lambda line: line[0])


def excerpt(lines: list[tuple[float, str]], previous_end: float | None, end: float | None) -> str:
    """The words said before a decision: final lines with audio_end in (previous_end, end], capped to the last 60 s
    and about 60 words, cut from the front and marked with an ellipsis."""
    if end is None:
        return ""
    floor = -math.inf if previous_end is None else previous_end
    start = max(floor, end - EXCERPT_SECONDS)
    cut = any(floor < t <= start for t, _ in lines)
    words = " ".join(text for t, text in lines if start < t <= end).split()
    if len(words) > EXCERPT_WORDS:
        words, cut = words[-EXCERPT_WORDS:], True
    if not words:
        return ""
    return (ELLIPSIS + " " if cut else "") + " ".join(words)


# the report -------------------------------------------------------------------------------------------------------

def load_ratings(events: list[dict[str, Any]]) -> dict[str, str]:
    """Atin's latest verdict for each card or proposal id, from `react` events."""
    ratings: dict[str, str] = {}
    for ev in events:
        if ev.get("kind") == "react" and string(ev.get("target_id")) and string(ev.get("verdict")):
            ratings[ev["target_id"]] = ev["verdict"]
    return ratings


def side(d: dict[str, Any], cards: dict[str, dict[str, Any]], ratings: dict[str, str]) -> dict[str, Any]:
    """One row as one side of a comparison."""
    card = cards.get(d["card_id"]) if d["card_id"] else None
    ref = d["card_id"] or d["proposal_id"]
    gate = d["gate"] or {}
    return {"lane": d["lane"], "role": d["role"], "trigger": d["trigger"], "model": d["model"], "choice": d["choice"],
            "text": d["text"] or (string(card.get("text")) if card else None), "p_open": gate.get("p_open"),
            "worth_a_glance": gate.get("worth_a_glance"), "gate_open": gate.get("open"),
            "latency_s": d["latency_s"], "usd": d["usd"], "shown": d["shown"], "held": d["held"],
            "reason": d["reason"], "fallback": d["fallback"], "rating": ratings.get(ref) if ref else None}


def relation(haiku_choice: str, jev_choice: str) -> str:
    if "error" in (haiku_choice, jev_choice):
        return "error"
    haiku_wants, jev_wants = haiku_choice not in NO_CARD, jev_choice not in NO_CARD
    if haiku_wants and jev_wants:
        return "agree" if haiku_choice == jev_choice else "different_kind"
    if haiku_wants:
        return "haiku_only"
    return "jev_only" if jev_wants else "agree"


def moment(d: dict[str, Any]) -> tuple[str | None, float | None]:
    """What joins the two halves of a pair: the `pair` id and the `audio_end` both read up to. The id alone is not
    enough: a session taken up again after a restart by a build whose new listener began its ids again has each id
    more than once."""
    return d["pair"], None if d["audio_end"] is None else round(d["audio_end"], 2)


def build_pairs(rows: list[dict[str, Any]], excerpts: dict[int, str], cards: dict[str, dict[str, Any]],
                ratings: dict[str, str]) -> tuple[list[dict[str, Any]], int]:
    """Pairs in time order (a Haiku row and a Jev `pair` row of the same `moment`, each row in one pair at most, in
    file order), and the count of Jev pair looks that have no Haiku row. A half whose partner never came stays
    unpaired."""
    looks: dict[tuple[str | None, float | None], list[dict[str, Any]]] = {}
    for d in sorted((d for d in rows if d["trigger"] == "pair" and d["pair"]), key=lambda d: d["n"]):
        looks.setdefault(moment(d), []).append(d)
    pairs: list[tuple[tuple[dt.datetime, int], dict[str, Any]]] = []
    for h in sorted((d for d in rows if d["lane"] == "haiku" and d["pair"]), key=lambda d: d["n"]):
        waiting = looks.get(moment(h))
        if not waiting:
            continue
        j = waiting.pop(0)
        rel = relation(h["choice"], j["choice"])
        pairs.append((sort_key(h), {
            "pair": h["pair"], "at": h["at"], "clock": clock(h["at"]), "audio_end": h["audio_end"],
            "audio_clock": mmss(h["audio_end"]), "excerpt": excerpts.get(h["n"], ""), "relation": rel,
            "agree": None if rel == "error" else rel in ("agree", "different_kind"),
            "haiku": side(h, cards, ratings), "jev": side(j, cards, ratings)}))
    return [p for _, p in sorted(pairs, key=lambda item: item[0])], sum(len(left) for left in looks.values())


def after_open(d: dict[str, Any]) -> float | None:
    """Seconds from the open to this row's answer: the wait before the model was asked and its own call. The open
    came after Jev's look, so this leaves the look out; `from_words` counts it."""
    if d["waited_s"] is None and d["latency_s"] is None:
        return None
    return round((d["waited_s"] or 0.0) + (d["latency_s"] or 0.0), 1)


def look_of(g: dict[str, Any], o: dict[str, Any]) -> float | None:
    """The seconds of the look that opened the gate a `gate` row answers: the row's own `look_s`, or, on a row written
    before there was one, the `latency_s` of the open's `line` row when the two have the same `audio_end`. None when
    neither is known."""
    if g["look_s"] is not None:
        return g["look_s"]
    same = g["audio_end"] is not None and o["audio_end"] is not None and abs(g["audio_end"] - o["audio_end"]) <= 1e-6
    return o["latency_s"] if same else None


def from_words(d: dict[str, Any], look_s: float | None) -> float | None:
    """Seconds from the last words to this row's answer, the starting point of Haiku's times too: Jev's look, the
    wait before the models were asked and the call. None when the look's seconds are not known."""
    if look_s is None or (d["waited_s"] is None and d["latency_s"] is None):
        return None
    return round(look_s + (d["waited_s"] or 0.0) + (d["latency_s"] or 0.0), 1)


def maker(d: dict[str, Any]) -> str:
    model = (d["model"] or "").lower()
    return "Haiku" if "haiku" in model else "Opus" if "opus" in model else d["model"] or "the writer"


def step_info(d: dict[str, Any], cards: dict[str, dict[str, Any]], ratings: dict[str, str],
              look_s: float | None = None) -> dict[str, Any]:
    """One answer to an open, as the report shows it. `look_s`: the seconds of the look that opened it (`look_of`)."""
    s = side(d, cards, ratings)
    return {"step": step_of(d), "model": d["model"], "maker": maker(d), "choice": d["choice"], "text": s["text"],
            "shown": d["shown"], "held": d["held"], "reason": d["reason"], "replaces": d["replaces"],
            "card_id": d["card_id"] or d["proposal_id"], "rating": s["rating"], "look_s": look_s,
            "waited_s": d["waited_s"], "latency_s": d["latency_s"], "after_s": after_open(d),
            "from_words_s": from_words(d, look_s), "usd": d["usd"]}


def wrote(st: dict[str, Any]) -> bool:
    """Whether a model's answer to an open was a card or a line to say (shown or not)."""
    return st["choice"] not in NO_CARD and st["held"] != "off_record"


def said(step: dict[str, Any]) -> str:
    return f' "{step["text"]}"' if step["text"] else ""


def after_text(step: dict[str, Any]) -> str:
    """When an answer came: from the last words, as every time to a card in the report; from the open, said so, when
    the look's seconds were not logged."""
    if step["from_words_s"] is not None:
        return f"{step['from_words_s']:.1f} s after the last words"
    if step["after_s"] is not None:
        return f"{step['after_s']:.1f} s after the open (Jev's look not logged)"
    return "after an unknown time"


def answer_text(st: dict[str, Any]) -> str:
    """What a model answered, in a few words."""
    if st["held"] == "off_record":
        return "off the record"
    if st["choice"] == "error":
        return f"failed ({st['reason'] or 'error'})"
    return "NOTHING" if st["choice"] == "nothing" else f"a {st['choice']} card"


def outcome_kind(q: dict[str, Any] | None, w: dict[str, Any] | None) -> str:
    """How an open that reached the models came out, from the answers of the quick (deciding) model and of the writer,
    whichever order their rows were written in. `held` is read before `choice`: a row held off the record is not
    NOTHING."""
    rows = [st for st in (q, w) if st]
    if any(st["held"] == "off_record" for st in rows):
        return "off_record"
    if q and w:
        if q["shown"] and w["shown"]:
            return "replaced"
        if q["shown"]:
            return {"error": "quick_stood_writer_failed", "nothing": "quick_stood_writer_nothing"}.get(
                w["choice"], "quick_stood_writer_held")
        if w["shown"]:
            return "writer_instead" if wrote(q) and q["text"] else "writer_only"
        if q["choice"] == "error" and w["choice"] == "error":
            return "both_failed"
        return "held" if wrote(q) or wrote(w) else "nobody_wrote"
    only = rows[0]
    if only is q:
        return "quick_stood_unlogged" if q["shown"] else "held" if wrote(q) else "nobody_wrote"
    return "single_writer"


def story(kind: str, q: dict[str, Any] | None, w: dict[str, Any] | None) -> str:
    """The outcome of an open as one short story."""
    last = w or q
    assert last is not None
    if kind == "replaced" and q and w:
        return (f"quick card by {q['maker']} {after_text(q)},{said(q)}; "
                f"replaced by {w['maker']}'s {after_text(w)},{said(w)}")
    if kind.startswith("quick_stood") and q:
        why = {"quick_stood_writer_nothing": "the writer said NOTHING",
               "quick_stood_writer_failed": f"the writer failed ({(w or q)['reason'] or 'error'})",
               "quick_stood_writer_held": f"the writer's card was held: {(w or q)['held'] or 'not shown'}",
               "quick_stood_unlogged": "the writer's answer not logged"}[kind]
        return f"quick card by {q['maker']} {after_text(q)},{said(q)}; it stood ({why})"
    if kind == "writer_only" and q and w:
        return f"{w['maker']}'s card {after_text(w)},{said(w)}; {q['maker']}'s quick answer: {answer_text(q)}"
    if kind == "writer_instead" and q and w:
        return (f"{w['maker']}'s card {after_text(w)},{said(w)}; {q['maker']}'s quick card was written and never "
                f"shown,{said(q)}")
    if kind == "nobody_wrote":
        both = f" ({q['maker']}: {answer_text(q)}; {w['maker']}: {answer_text(w)})" if q and w else ""
        return f"neither model wrote a card{both}"
    if kind == "both_failed" and q and w:
        return f"both models failed ({q['maker']}: {answer_text(q)}; {w['maker']}: {answer_text(w)})"
    if kind == "off_record":
        return "asked while off the record: no card"
    if kind == "single_writer" and w:
        if w["shown"]:
            return f"{w['maker']}'s card {after_text(w)},{said(w)} (the one model asked)"
        if w["choice"] == "error":
            return f"the writer failed ({w['reason'] or 'error'}); no card"
        if w["choice"] == "nothing":
            return "the writer said NOTHING; no card"
    what = "a line to say" if last["choice"] == "say" else f"a {last['choice']} card"
    return f"{what} by {last['maker']} {after_text(last)}; held: {last['held'] or 'not shown'},{said(last)}"


def fate_of(rows: list[dict[str, Any]], open_row: dict[str, Any], cards: dict[str, dict[str, Any]],
            ratings: dict[str, str], pending: bool = False, switches: list[dt.datetime] | None = None
            ) -> dict[str, Any]:
    """What became of one open, from the `gate` rows that belong to it: the quick (deciding) model's and the writer's,
    in either order, or one drop row when nobody was asked. `pending`: the open is the newest in a file still being
    written. `switches`: when a `decide` event moved the session to `model`: a `superseded` drop written at one of
    them was let go by the switch, not replaced by a newer open."""
    base: dict[str, Any] = {"kind": None, "label": "", "steps": [], "quick": None, "write": None, "text": None,
                            "rating": None, "waited_s": None, "dropped_for": None}
    if open_row["role"] == "shadow":
        return {**base, "kind": "logged_only", "label": "logged only (Jev was shadowing)"}
    if not rows:
        return {**base, "kind": "in_flight" if pending else "no_row",
                "label": "still being asked" if pending else "no outcome row logged"}
    asked = [d for d in rows if not dropped(d)]
    if not asked:
        d = rows[-1]
        wait = f"; waited {d['waited_s']:.1f} s" if d["waited_s"] is not None else ""
        reason = DROP_LABEL[d["held"]]
        written, opened_at = parse_at(d["at"]), parse_at(open_row["at"])
        if d["held"] == "superseded" and written and opened_at and any(
                opened_at <= when <= written for when in switches or []):
            reason = "let go at the switch to Haiku (superseded)"
        return {**base, "kind": "dropped", "dropped_for": d["held"], "waited_s": d["waited_s"],
                "label": f"dropped, nobody asked: {reason}{wait}" if reason == DROP_LABEL[d["held"]]
                else f"{reason}{wait}"}
    quick_row = next((d for d in reversed(asked) if d["step"] == "quick"), None)
    write_row = next((d for d in reversed(asked) if d["step"] != "quick"), None)
    q = step_info(quick_row, cards, ratings, look_of(quick_row, open_row)) if quick_row else None
    w = step_info(write_row, cards, ratings, look_of(write_row, open_row)) if write_row else None
    steps = [st for st in (q, w) if st]
    kind = outcome_kind(q, w)
    final = next((st for st in reversed(steps) if st["shown"]), steps[-1])
    return {**base, "kind": kind, "label": story(kind, q, w), "steps": steps, "quick": q, "write": w,
            "text": final["text"], "rating": final["rating"]}


def same_open(g: dict[str, Any], o: dict[str, Any]) -> bool:
    """Whether a `gate` row belongs to an open: the same `audio_end` and the same scores."""
    if g["audio_end"] is None or o["audio_end"] is None or abs(g["audio_end"] - o["audio_end"]) > 1e-6:
        return False
    a, b = g["gate"], o["gate"]
    return all(a is None or b is None or a[k] is None or b[k] is None or a[k] == b[k]
               for k in ("p_open", "worth_a_glance"))


def build_opens(rows: list[dict[str, Any]], excerpts: dict[int, str], cards: dict[str, dict[str, Any]],
                ratings: dict[str, str], live: bool = False, switches: list[dt.datetime] | None = None
                ) -> list[dict[str, Any]]:
    """Every Jev `line` row whose gate opened: how many seconds of audio lay between it and the moment Haiku was next
    asked, and what became of it. Its outcome is every `gate` row with its `audio_end` and scores (the quick and the
    writer's, in either order). A row that names neither is taken by position instead: the next unused one at or
    after the open and before the next open. `live`: the file is still being written. `switches`: see `fate_of`.
    `first_card_s` is from the last words, Jev's look included, and None when the look's seconds are not known; the
    lead over Haiku's next look is given only then."""
    haiku_ends = sorted(d["audio_end"] for d in rows if d["lane"] == "haiku" and d["audio_end"] is not None)
    opens = [d for d in rows if d["trigger"] == "line" and opened(d)]
    outcomes = sorted((d for d in rows if d["trigger"] == "gate"), key=sort_key)
    used: set[int] = set()
    items = []
    for i, o in enumerate(opens):
        mine = [g for g in outcomes if g["n"] not in used and sort_key(g) >= sort_key(o) and same_open(g, o)]
        if not mine:
            ceiling = sort_key(opens[i + 1]) if i + 1 < len(opens) else None
            mine = [g for g in outcomes if g["n"] not in used and sort_key(g) >= sort_key(o)
                    and (ceiling is None or sort_key(g) < ceiling)][:1]
        if o["role"] == "decide":
            used.update(g["n"] for g in mine)
        sooner = None
        if o["audio_end"] is not None:
            after = [t for t in haiku_ends if t >= o["audio_end"]]
            sooner = round(after[0] - o["audio_end"], 1) if after else None
        gate = o["gate"] or {}
        fate = fate_of(mine, o, cards, ratings, pending=live and i == len(opens) - 1, switches=switches)
        first = min((st["from_words_s"] for st in fate["steps"] if st["shown"] and st["from_words_s"] is not None),
                    default=None)
        items.append({"at": o["at"], "clock": clock(o["at"]), "audio_end": o["audio_end"],
                      "audio_clock": mmss(o["audio_end"]), "excerpt": excerpts.get(o["n"], ""), "role": o["role"],
                      "kind": gate.get("kind") or (o["choice"] if wants(o) else None),
                      "scores": {k: gate.get(k) for k in SCORES}, "seconds_sooner": sooner,
                      "first_card_s": first,
                      "card_before_haiku_s": round(sooner - first, 1) if sooner is not None and first is not None
                      else None, "latency_s": o["latency_s"], "fate": fate})
    return items


def build_private(rows: list[dict[str, Any]], lines: list[tuple[float, str]], cards: dict[str, dict[str, Any]],
                  ratings: dict[str, str]) -> list[dict[str, Any]]:
    """Each time Jev heard a request to keep something off the record and the server asked Atin whether to go off the
    record: the words of the line it looked at, its `private` score, and whether the notice showed."""
    look_ends = sorted(d["audio_end"] for d in rows if d["trigger"] == "line" and d["audio_end"] is not None)
    items = []
    for d in (d for d in rows if d["trigger"] == "private"):
        previous = max((t for t in look_ends if d["audio_end"] is not None and t < d["audio_end"]), default=None)
        s = side(d, cards, ratings)
        items.append({"at": d["at"], "clock": clock(d["at"]), "audio_end": d["audio_end"],
                      "audio_clock": mmss(d["audio_end"]), "excerpt": excerpt(lines, previous, d["audio_end"]),
                      "private": (d["gate"] or {}).get("private"), "shown": d["shown"], "held": d["held"],
                      "text": s["text"], "rating": s["rating"]})
    return items


def percentile(sorted_values: list[float], share: float) -> float:
    """Nearest rank."""
    return sorted_values[max(0, math.ceil(share * len(sorted_values)) - 1)]


def spread(values: list[float]) -> dict[str, float | None]:
    ordered = sorted(values)
    return {"median": round(statistics.median(ordered), 3) if ordered else None,
            "p95": round(percentile(ordered, 0.95), 3) if ordered else None,
            "max": round(ordered[-1], 3) if ordered else None}


def shown_by_kind(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = dict.fromkeys(KINDS, 0)
    counts["other"] = 0
    for d in rows:
        if d["shown"]:
            counts[d["choice"] if d["choice"] in KINDS else "other"] += 1
    return counts


def spend_of(rows: list[dict[str, Any]], audio_hours: float) -> dict[str, float | None]:
    total = round(sum(d["usd"] or 0.0 for d in rows), 6)
    return {"usd": total, "usd_per_hour": round(total / audio_hours, 6) if audio_hours > 0 else None}


def haiku_totals(rows: list[dict[str, Any]], audio_hours: float) -> dict[str, Any]:
    """Haiku's column: its own rows at pauses (a quick card it writes at a gate is counted under Jev)."""
    mine = [d for d in rows if d["lane"] == "haiku"]
    wanted = [d for d in mine if wants(d)]
    times = spread([d["latency_s"] for d in mine if d["latency_s"] is not None])
    to_card = spread([PAUSE_WAIT_S + d["latency_s"] for d in mine if d["shown"] and d["latency_s"] is not None])
    spend = spend_of(mine, audio_hours)
    return {"asked": len(mine), "failed": sum(1 for d in mine if d["choice"] == "error"), "wanted": len(wanted),
            "logged_only": sum(1 for d in wanted if d["role"] == "shadow"),
            "shown": sum(1 for d in mine if d["shown"]),
            "held_or_dropped": sum(1 for d in wanted if d["role"] == "decide" and not d["shown"]),
            "shown_by_kind": shown_by_kind(mine), "fallback": sum(1 for d in mine if d["fallback"]),
            "latency_median_s": times["median"], "latency_p95_s": times["p95"], "latency_max_s": times["max"],
            "card_median_s": to_card["median"], "card_max_s": to_card["max"], "audio_hours": round(audio_hours, 4),
            "spend_usd": spend["usd"], "spend_usd_per_hour": spend["usd_per_hour"]}


def jev_totals(rows: list[dict[str, Any]], opens: list[dict[str, Any]], asked_private: int,
               audio_hours: float) -> dict[str, Any]:
    """Jev's column. Its counts of opens come from `opens` (each open's own rows), so a quick card and the card that
    replaced it are one card, counted by the final kind. Its spend is every one of its rows, the quick (Haiku) and the
    writer's included, split by what each row is."""
    mine = [d for d in rows if d["lane"] == "jev"]
    looks = [d for d in mine if d["trigger"] == "line"]
    pair_looks = [d for d in mine if d["trigger"] == "pair"]
    answers = [d for d in mine if d["trigger"] == "gate" and not dropped(d)]
    decided = [o["fate"] for o in opens if o["role"] == "decide"]
    asked = [f for f in decided if f["steps"]]
    on_phone = [f for f in asked if any(st["shown"] for st in f["steps"])]
    finals = [next(st for st in reversed(f["steps"]) if st["shown"]) for f in on_phone]
    writes = [f["write"] for f in asked if f["write"]]
    quick_s = [f["quick"] for f in asked if f["quick"]]
    # seconds to a card are from the last words, Jev's look included; a card whose look was not logged is not timed
    first = [min(st["from_words_s"] for st in f["steps"] if st["shown"] and st["from_words_s"] is not None)
             for f in on_phone if any(st["shown"] and st["from_words_s"] is not None for st in f["steps"])]
    writer_cards = [w["from_words_s"] for w in writes if w["shown"] and w["from_words_s"] is not None]
    times = spread([d["latency_s"] for d in looks if d["latency_s"] is not None])
    first_card, writer_card = spread(first), spread(writer_cards)
    spend = spend_of(mine, audio_hours)
    parts = {"looks": spend_of(looks, audio_hours)["usd"], "pair_looks": spend_of(pair_looks, audio_hours)["usd"],
             "quick": spend_of([d for d in answers if step_of(d) == "quick"], audio_hours)["usd"],
             "writer": spend_of([d for d in answers if step_of(d) == "write"], audio_hours)["usd"]}
    return {"asked": len(looks), "failed": sum(1 for d in looks if d["choice"] == "error"),
            "wanted": len(opens), "logged_only": sum(1 for o in opens if o["role"] == "shadow"),
            "shown": len(on_phone), "held_or_dropped": len(decided) - len(on_phone),
            "reached_models": len(asked),
            "quick_shown": sum(1 for st in quick_s if st["shown"]),
            "quick_replaced": sum(1 for f in asked if f["kind"] == "replaced"),
            "writer_nothing": sum(1 for st in writes if st["choice"] == "nothing" and not st["held"]),
            "writer_failed": sum(1 for st in writes if st["choice"] == "error" and not st["held"]),
            "off_record": sum(1 for f in asked if f["kind"] == "off_record"),
            "dropped": sum(1 for f in decided if f["kind"] == "dropped"),
            "dropped_by_reason": {r: sum(1 for f in decided if f["dropped_for"] == r) for r in DROPS},
            "no_outcome": sum(1 for f in decided if f["kind"] in ("no_row", "in_flight")),
            "shown_by_kind": shown_by_kind([{"shown": True, "choice": st["choice"]} for st in finals]),
            "asked_private": asked_private,
            "latency_median_s": times["median"], "latency_p95_s": times["p95"], "latency_max_s": times["max"],
            "first_card_median_s": first_card["median"], "first_card_max_s": first_card["max"],
            "cards_without_look": len(on_phone) - len(first),
            "writer_card_median_s": writer_card["median"], "writer_card_max_s": writer_card["max"],
            "audio_hours": round(audio_hours, 4), "spend_usd": spend["usd"],
            "spend_usd_per_hour": spend["usd_per_hour"], "looks_spend_usd": parts["looks"],
            "pair_looks_spend_usd": parts["pair_looks"], "quick_spend_usd": parts["quick"],
            "writer_spend_usd": parts["writer"],
            "other_spend_usd": round(spend["usd"] - sum(parts.values()), 6)}


def spend_by_model(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """requests.jsonl summed by model: every call, with the shadow calls counted apart."""
    table: dict[str, dict[str, Any]] = {}
    for r in requests:
        row = table.setdefault(string(r.get("model")) or "unknown",
                               {"model": string(r.get("model")) or "unknown", "calls": 0, "usd": 0.0,
                                "shadow_calls": 0, "shadow_usd": 0.0})
        usd = num(r.get("usd")) or 0.0
        row["calls"] += 1
        row["usd"] += usd
        if r.get("shadow") is True:
            row["shadow_calls"] += 1
            row["shadow_usd"] += usd
    for row in table.values():
        row["usd"], row["shadow_usd"] = round(row["usd"], 6), round(row["shadow_usd"], 6)
    return sorted(table.values(), key=lambda row: row["model"])


def modes_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Which mode ran when, from the rows' roles: Haiku `decide` with Jev `shadow` is `model`, the reverse is `jev`,
    both `decide` is `both`. Jev's `line` and `gate` rows say whether Jev decides (they are dense); Haiku's rows say
    whether it does too (they are sparse), and count only when written since Jev's role last changed. So a switch from
    `model` to `both` reads as `jev` until Haiku's next row, and Jev deciding before any Haiku row waits for one.
    Jev's `pair` rows are always `shadow`, a `private` row is no look at the mode, and a Haiku fallback row says
    nothing about it, so none of them counts."""
    jev_role: str | None = None
    haiku_role: str | None = None
    haiku_current = False
    runs: list[dict[str, Any]] = []
    for d in rows:
        if d["fallback"] or d["trigger"] in ("pair", "private"):
            continue
        if d["lane"] == "jev":
            if jev_role is not None and d["role"] != jev_role:
                haiku_current = False
            jev_role = d["role"]
        else:
            haiku_role, haiku_current = d["role"], True
        if jev_role == "decide":
            mode = None if haiku_role is None else "both" if haiku_role == "decide" and haiku_current else "jev"
        elif jev_role == "shadow":
            mode = "model"
        else:
            mode = "model" if haiku_role == "decide" else "jev"
        if mode and (not runs or runs[-1]["mode"] != mode):
            runs.append({"mode": mode, "from_at": d["at"], "from_audio": d["audio_end"]})
    if not runs and jev_role == "decide" and rows:          # Jev decided and Haiku was never asked
        runs.append({"mode": "jev", "from_at": rows[0]["at"], "from_audio": rows[0]["audio_end"]})
    return runs


def first_audio_from(rows: list[dict[str, Any]], when: dt.datetime | None) -> float | None:
    """The `audio_end` of the first decisions row written at or after `when`: the audio second a switch took effect
    at. None when there is no such row (the session's own wall clock says nothing about audio: a replay runs on a
    simulated one, and off-the-record time is not audio)."""
    if when is None:
        return None
    for d in rows:
        written = parse_at(d["at"])
        if written is not None and written >= when and d["audio_end"] is not None:
            return d["audio_end"]
    return None


def modes_run(rows: list[dict[str, Any]], events: list[dict[str, Any]], meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Which mode ran when. The start is the `decide_by` of session.json (what the start asked, which the server and
    the replay both write); each `decide` event switches it; a Jev row that failed with `auth` turns Jev off from
    there (the listener falls back to `model` and writes no event). A session with none of those is read from its
    rows' roles. Each switch takes its audio second from the first row written after it."""
    started_at = string(meta.get("started_at"))
    start_mode = meta.get("decide_by") if meta.get("decide_by") in MODES else None
    derived = modes_from_rows(rows)
    points: list[tuple[dt.datetime, dict[str, Any]]] = []
    for ev in events:
        when = parse_at(string(ev.get("at")))
        if ev.get("kind") == "decide" and ev.get("by") in MODES and when is not None:
            points.append((when, {"mode": ev["by"], "from_at": string(ev.get("at")),
                                  "from_audio": first_audio_from(rows, when)}))
    refused = next((d for d in rows if d["lane"] == "jev" and d["choice"] == "error" and d["reason"] == "auth"), None)
    if refused is not None and parse_at(refused["at"]) is not None:
        points.append((parse_at(refused["at"]), {"mode": "model", "from_at": refused["at"],
                                                 "from_audio": refused["audio_end"], "jev_off": True}))
    points.sort(key=lambda item: item[0])
    first_row = parse_at(rows[0]["at"]) if rows else None
    if start_mode is None and not any("jev_off" not in run for _, run in points):
        runs = list(derived)                          # no start and no event: the rows' roles, then a refused key
        for _, run in points:
            if not runs or runs[-1]["mode"] != run["mode"]:
                runs.append(run)
    else:
        runs = []
        if start_mode is not None and (not points or (first_row is not None and first_row < points[0][0])):
            runs.append({"mode": start_mode, "from_at": started_at, "from_audio": 0.0})
        elif start_mode is None and derived and points and first_row is not None and first_row < points[0][0]:
            runs.append(derived[0])
        for _, run in points:
            if not runs or runs[-1]["mode"] != run["mode"]:
                runs.append(run)
    while len(runs) > 1 and first_row is not None and (parse_at(runs[1]["from_at"]) or first_row) <= first_row:
        runs.pop(0)                                   # a mode switched away before anything was asked in it
    if runs:
        runs[0] = {**runs[0], "from_at": started_at or runs[0]["from_at"], "from_audio": 0.0}
    present = {lane: any(d["lane"] == lane for d in rows) for lane in LANES}
    return [{**run, "label": mode_label(run["mode"], present, run.get("jev_off", False))} for run in runs]


def mode_label(mode: str, present: dict[str, bool], jev_off: bool = False) -> str:
    if jev_off:
        return "Haiku decided, Jev turned off (its key was refused)"
    if mode == "both":
        return "both live"
    decider, other = ("haiku", "jev") if mode == "model" else ("jev", "haiku")
    return f"{LANE_NAME[decider]} decided, {LANE_NAME[other]} " + ("shadowed" if present[other] else "was not asked")


# how far the transcript trailed the room --------------------------------------------------------------------------

TRAILING_ASSUMPTION = ("audio second 0 is session.json started_at; the room's time for audio second t is that plus t "
                       "plus the wall seconds of the off-the-record spans (ai_out to ai_in events) before t; a line "
                       "whose audio fell between a disconnect and the next reconnect event is left out, because the "
                       "phone sends such audio late")


def off_record_spans(events: list[dict[str, Any]], start: dt.datetime, rate: float) -> list[tuple[float, float]]:
    """Each closed off-the-record span as (audio second it began at, wall seconds out). The audio second is the
    `samples` of its `ai_out` event over the sample rate; an `ai_out` without it is placed by the wall clock, less
    the spans before it. A span still open has no end, and no line is written after it began."""
    spans: list[tuple[float, float]] = []
    out: tuple[float | None, dt.datetime] | None = None
    for ev in events:
        when = parse_at(string(ev.get("at")))
        if ev.get("kind") == "ai_out" and out is None and when:
            samples = ev.get("samples")
            known = samples / rate if isinstance(samples, int) and not isinstance(samples, bool) else None
            out = (known, when)
        elif ev.get("kind") == "ai_in" and out is not None and when:
            began, began_at = out
            wall = max(0.0, (when - began_at).total_seconds())
            if began is None:
                began = max(0.0, (began_at - start).total_seconds() - sum(w for _, w in spans))
            spans.append((began, wall))
            out = None
    return spans


def disconnected(events: list[dict[str, Any]]) -> list[tuple[dt.datetime, dt.datetime | None]]:
    """The spans between a `disconnect` event and the next `reconnect` (None when it never came back)."""
    gaps: list[tuple[dt.datetime, dt.datetime | None]] = []
    since: dt.datetime | None = None
    for ev in events:
        when = parse_at(string(ev.get("at")))
        if ev.get("kind") == "disconnect" and since is None and when:
            since = when
        elif ev.get("kind") == "reconnect" and since is not None and when:
            gaps.append((since, when))
            since = None
    return gaps + ([(since, None)] if since is not None else [])


def trailing(meta: dict[str, Any], events: list[dict[str, Any]], transcript: list[dict[str, Any]]) -> dict[str, Any]:
    """The seconds between the end of each final line's audio in the room and the moment the line was written
    (`emitted_at`). Not computable for a replay, whose lines were written on a simulated clock, or without times."""
    out: dict[str, Any] = {"available": False, "reason": None, "assumption": TRAILING_ASSUMPTION, "count": 0,
                           "median_s": None, "p95_s": None, "max_s": None, "off_record_spans": 0,
                           "left_out_after_gaps": 0}
    if (string(meta.get("input")) or "").startswith("transcript:"):
        return {**out, "reason": "this session is a replay: its lines were written on a simulated clock, not in the "
                                 "room"}
    start = parse_at(string(meta.get("started_at")))
    if start is None:
        return {**out, "reason": "session.json has no started_at, so the room's time for the audio is unknown"}
    rate = num(meta.get("sample_rate")) or 16000.0
    spans = off_record_spans(events, start, rate)
    gaps = disconnected(events)
    lags, left_out = [], 0
    for row in transcript:
        end, written = num(row.get("audio_end")), parse_at(string(row.get("emitted_at")))
        if row.get("final", True) is not True or end is None or written is None:
            continue
        room = start + dt.timedelta(seconds=end + sum(wall for began, wall in spans if began < end))
        if any(since <= room and (back is None or room <= back) for since, back in gaps):
            left_out += 1
            continue
        lags.append((written - room).total_seconds())
    if not lags:
        return {**out, "reason": "no final line has both an audio time and an emitted_at"}
    stats = spread(lags)
    return {**out, "available": True, "count": len(lags), "median_s": stats["median"], "p95_s": stats["p95"],
            "max_s": stats["max"], "off_record_spans": len(spans), "left_out_after_gaps": left_out}


def build_stretches(rows: list[dict[str, Any]], opens: list[dict[str, Any]], runs: list[dict[str, Any]],
                    audio_seconds: float) -> list[dict[str, Any]]:
    """One entry for each stretch of the session in one mode: its place, its minutes of audio, what each lane was
    asked and showed, what Jev's opens came to and what the rows cost. A row belongs to the stretch its `at` is in."""
    bounds = [parse_at(run["from_at"]) for run in runs]
    out = []
    for i, run in enumerate(runs):
        lo = None if i == 0 else bounds[i]
        hi = bounds[i + 1] if i + 1 < len(runs) else None

        def inside(ts: str | None, lo: dt.datetime | None = lo, hi: dt.datetime | None = hi) -> bool:
            when = parse_at(ts)
            return when is not None and (lo is None or when >= lo) and (hi is None or when < hi)

        mine = [d for d in rows if inside(d["at"])]
        mine_opens = [o["fate"] for o in opens if o["role"] == "decide" and inside(o["at"])]
        to_audio = runs[i + 1]["from_audio"] if i + 1 < len(runs) else audio_seconds
        minutes = (round(max(0.0, to_audio - run["from_audio"]) / 60, 1)
                   if to_audio is not None and run["from_audio"] is not None else None)
        out.append({"mode": run["mode"], "label": run["label"], "from_at": run["from_at"],
                    "from_clock": clock(run["from_at"]), "from_audio": run["from_audio"], "to_audio": to_audio,
                    "minutes": minutes,
                    "asked": {"haiku": sum(1 for d in mine if d["lane"] == "haiku"),
                              "jev": sum(1 for d in mine if d["trigger"] == "line")},
                    "cards": {"haiku": sum(1 for d in mine if d["lane"] == "haiku" and d["shown"]),
                              "jev": sum(1 for f in mine_opens if any(st["shown"] for st in f["steps"]))},
                    "opens_asked": sum(1 for f in mine_opens if f["steps"]),
                    "opens_dropped": sum(1 for f in mine_opens if f["kind"] == "dropped"),
                    "spend_usd": round(sum(d["usd"] or 0.0 for d in mine), 6),
                    "lanes_asked": [lane for lane in LANES if any(d["lane"] == lane for d in mine)]})
    return out


def lane_hours(stretches: list[dict[str, Any]], lane: str, audio_hours: float) -> float:
    """Hours of audio a lane was asked over: the minutes of the stretches in which it has a row. The whole session's
    audio when a stretch's minutes are not known, or when the lane has no row at all in a session with no stretch."""
    asked = [s for s in stretches if lane in s["lanes_asked"]]
    if not asked or any(s["minutes"] is None for s in asked):
        return audio_hours
    return sum(s["minutes"] for s in asked) / 60 or audio_hours


def report(session_dir: Path) -> dict[str, Any]:
    """Everything the page and the text show, as plain JSON-safe data. FileNotFoundError when the folder or its
    decisions.jsonl is missing, ValueError when the path is not a folder."""
    session_dir = Path(session_dir)
    if not session_dir.exists():
        raise FileNotFoundError(f"no session folder at {session_dir}")
    if not session_dir.is_dir():
        raise ValueError(f"{session_dir} is not a folder")
    if not (session_dir / DECISIONS).is_file():
        raise FileNotFoundError(f"{session_dir} has no {DECISIONS}, so there is nothing to compare")

    raw, bad_decisions = read_rows(session_dir / DECISIONS)
    transcript, bad_transcript = read_rows(session_dir / TRANSCRIPT)
    card_rows, bad_cards = read_rows(session_dir / CARDS)
    events, bad_events = read_rows(session_dir / EVENTS)
    requests, bad_requests = read_rows(session_dir / REQUESTS)
    bad_meta = 0
    try:
        loaded = json.loads((session_dir / SESSION_JSON).read_text(encoding="utf-8", errors="replace"))
        meta = loaded if isinstance(loaded, dict) else {}
        bad_meta = 0 if meta else 1
    except FileNotFoundError:
        meta = {}
    except ValueError:
        meta, bad_meta = {}, 1

    rows: list[dict[str, Any]] = []
    for n, row in enumerate(raw):
        decision = clean_decision(row, n)
        if decision is None:
            bad_decisions += 1
        else:
            rows.append(decision)
    rows.sort(key=sort_key)
    cards = {c["id"]: c for c in card_rows if string(c.get("id"))}
    ratings = load_ratings(events)
    lines = final_lines(transcript)

    # the words each row read: since the same lane's previous look (Haiku's pauses; Jev's lines)
    excerpts: dict[int, str] = {}
    last_end: dict[str, float] = {}
    for d in rows:
        if d["lane"] == "haiku" or d["trigger"] == "line":
            key = d["lane"]
            excerpts[d["n"]] = excerpt(lines, last_end.get(key), d["audio_end"])
            if d["audio_end"] is not None:
                last_end[key] = d["audio_end"]

    audio_seconds = max([t for t, _ in lines] + [d["audio_end"] for d in rows if d["audio_end"] is not None],
                        default=0.0)
    audio_hours = audio_seconds / 3600
    started_at, stopped_at = string(meta.get("started_at")), string(meta.get("stopped_at"))
    live = bool(meta) and stopped_at is None
    pairs, unmatched = build_pairs(rows, excerpts, cards, ratings)
    to_model = [when for ev in events if ev.get("kind") == "decide" and ev.get("by") == "model"
                and (when := parse_at(string(ev.get("at")))) is not None]
    opens = build_opens(rows, excerpts, cards, ratings, live, to_model)
    private = build_private(rows, lines, cards, ratings)
    modes = modes_run(rows, events, meta)
    stretches = build_stretches(rows, opens, modes, audio_seconds)
    hours = {lane: lane_hours(stretches, lane, audio_hours) for lane in LANES}
    differences = {key: [p for p in pairs if p["relation"] == key] for key, _ in GROUPS}
    by_model = spend_by_model(requests)
    kinds = {"haiku": sum(1 for d in rows if d["lane"] == "haiku"),
             "jev_lines": sum(1 for d in rows if d["trigger"] == "line"),
             "jev_pair_looks": sum(1 for d in rows if d["trigger"] == "pair"),
             "jev_outcomes": sum(1 for d in rows if d["trigger"] == "gate"),
             "jev_private": len(private)}
    malformed = {"decisions.jsonl": bad_decisions, "transcript.jsonl": bad_transcript, "cards.jsonl": bad_cards,
                 "events.jsonl": bad_events, "requests.jsonl": bad_requests, "session.json": bad_meta}
    return {"session": {"session_id": string(meta.get("session_id")) or session_dir.name,
                        "started_at": started_at, "stopped_at": stopped_at,
                        "audio_seconds": round(audio_seconds, 1), "audio_minutes": round(audio_seconds / 60, 1),
                        "modes": modes, "live": live},
            "totals": {"haiku": haiku_totals(rows, hours["haiku"]),
                       "jev": jev_totals(rows, opens, len(private), hours["jev"]), "stretches": stretches,
                       "spend_by_model": by_model, "requests_usd": round(sum(r["usd"] for r in by_model), 6)},
            "differences": differences, "opens": opens, "private": private, "pairs": pairs,
            "trailing": trailing(meta, events, transcript),
            "counts": {"rows": len(rows), "rows_by_kind": kinds, "pairs": len(pairs),
                       "agreeing_pairs": sum(1 for p in pairs if p["agree"]),
                       "different_kind_pairs": len(differences["different_kind"]),
                       "differing_pairs": len(differences["haiku_only"]) + len(differences["jev_only"]),
                       "failed_side_pairs": sum(1 for p in pairs if p["relation"] == "error"),
                       "unmatched_pair_looks": unmatched, "malformed": sum(malformed.values()),
                       "malformed_by_file": malformed}}


# formatting -------------------------------------------------------------------------------------------------------

def fmt(value: float | int | None, places: int = 2) -> str:
    if value is None:
        return DASH
    return str(value) if isinstance(value, int) else f"{value:.{places}f}"


def usd(value: float | None) -> str:
    return DASH if value is None else f"{value:.4f}"


def modes_line(rep: dict[str, Any]) -> str:
    runs = rep["session"]["modes"]
    if not runs:
        return "no rows to tell"
    parts = [f"{runs[0]['label']} from the start"]
    for run in runs[1:]:
        audio = f" (audio {mmss(run['from_audio'])})" if run["from_audio"] is not None else ""
        parts.append(f"{run['label']} from {clock(run['from_at'])}{audio}")
    return "; ".join(parts)


def totals_rows(rep: dict[str, Any]) -> list[tuple[str, str, str, int]]:
    """The fixed rows of the totals table: label, Haiku, Jev, and how far the row is indented under the one above. A
    value that does not apply to a lane is a dash."""
    h, j = rep["totals"]["haiku"], rep["totals"]["jev"]
    drop = j["dropped_by_reason"]
    rows: list[tuple[str, str, str, int]] = [
        ("Times asked (Haiku: pauses; Jev: lines)", fmt(h["asked"]), fmt(j["asked"]), 0),
        ("failed", fmt(h["failed"]), fmt(j["failed"]), 1),
        ("Times it wanted a card", fmt(h["wanted"]), fmt(j["wanted"]), 0),
        ("logged only (the lane was shadowing)", fmt(h["logged_only"]), fmt(j["logged_only"]), 1),
        ("reached the phone (a quick card and its replacement once)", fmt(h["shown"]), fmt(j["shown"]), 1)]
    rows += [(k, fmt(h["shown_by_kind"][k]), fmt(j["shown_by_kind"][k]), 2) for k in (*KINDS, "other")]
    rows += [("held, dropped or not asked: nothing shown", fmt(h["held_or_dropped"]), fmt(j["held_or_dropped"]), 1),
             ("Opens that reached the models", DASH, fmt(j["reached_models"]), 0),
             ("quick cards shown (Haiku)", DASH, fmt(j["quick_shown"]), 1),
             ("quick cards replaced by the writer's (Opus)", DASH, fmt(j["quick_replaced"]), 1),
             ("writer said NOTHING", DASH, fmt(j["writer_nothing"]), 1),
             ("writer failed", DASH, fmt(j["writer_failed"]), 1),
             ("asked while off the record", DASH, fmt(j["off_record"]), 1),
             ("Opens dropped, nobody asked", DASH, fmt(j["dropped"]), 0)]
    rows += [(DROP_LABEL[r], DASH, fmt(drop[r]), 1) for r in DROPS]
    rows += [("Opens with no outcome row (not logged, or still being asked)", DASH, fmt(j["no_outcome"]), 0),
             ("Asked whether to go off the record", DASH, fmt(j["asked_private"]), 0),
             ("Haiku asked because Jev was failing", fmt(h["fallback"]), DASH, 0),
             ("One call, median, s (Haiku at a pause; Jev's look at a line)", fmt(h["latency_median_s"]),
              fmt(j["latency_median_s"]), 0),
             ("95th percentile, s", fmt(h["latency_p95_s"]), fmt(j["latency_p95_s"]), 1),
             ("slowest, s", fmt(h["latency_max_s"]), fmt(j["latency_max_s"]), 1),
             ("To a card on the phone, median, s (see the note below)", fmt(h["card_median_s"]),
              fmt(j["first_card_median_s"]), 0),
             ("slowest, s", fmt(h["card_max_s"]), fmt(j["first_card_max_s"]), 1),
             ("not timed: Jev's look not logged", DASH, fmt(j["cards_without_look"]), 1),
             ("To the writer's card, median, s", DASH, fmt(j["writer_card_median_s"]), 0),
             ("slowest, s", DASH, fmt(j["writer_card_max_s"]), 1),
             ("Audio the lane was asked over, hours", fmt(h["audio_hours"], 3), fmt(j["audio_hours"], 3), 0),
             ("Spend, USD", usd(h["spend_usd"]), usd(j["spend_usd"]), 0),
             ("Jev's looks at lines", DASH, usd(j["looks_spend_usd"]), 1),
             ("pair looks (the comparison's own overhead)", DASH, usd(j["pair_looks_spend_usd"]), 1),
             ("quick cards (Haiku, asked at a gate)", DASH, usd(j["quick_spend_usd"]), 1),
             ("writer (Opus)", DASH, usd(j["writer_spend_usd"]), 1),
             ("Spend per hour of audio the lane was asked over, USD", usd(h["spend_usd_per_hour"]),
              usd(j["spend_usd_per_hour"]), 0)]
    return rows


TOTALS_CAPTION = (
    "These sum over the whole session, across every mode; the stretches below split them by mode. In a stretch where "
    "Jev decides, the quick cards Haiku writes at a gate count under Jev, not Haiku. Person cards, typed answers and "
    "notices are counted for neither lane. A lane's wanted count is its logged-only, plus reached the phone, plus "
    "held, dropped or not asked. Seconds to a card on the phone, every one from the last words: Haiku's is the rules' "
    "1.5 s pause wait (assumed, not measured) plus its call; Jev's is its look at the line, plus the wait before the "
    "models were asked, plus the quick call (the first card) or the write call (the writer's card). A card whose look "
    "was not logged is left out of Jev's times and counted as not timed. A lane's spend includes the pair looks, the "
    "comparison's own overhead, shown as its own line; per hour divides by the audio hours the lane was asked in.")


SPEND_CAPTION = ("requests.jsonl is the session's true total: every model call of either lane, the shadow's and the "
                 "writer's included, and the calls that are no lane's (an app question's answer, the people ledger). "
                 "The lane spend above is what decisions.jsonl logged.")
SECTION_SENTENCES = {
    "totals": "What each lane was asked, what it wanted, what reached the phone, how soon after the last words and "
              "what it cost.",
    "stretches": "The same figures split by stretch of the session, one stretch for each mode in force; from and to "
                 "are audio times (mm:ss), and a row counts in the stretch it was written in.",
    "same": "Moments when Haiku was asked and Jev was asked over exactly the same words, and where the two answers "
            "differed.",
    "opens": "Every time Jev's gate opened on a line, how much sooner that was than Haiku's next look, and what "
             "became of it: the quick card, the writer's card, or why there was none. A card's seconds are from the "
             "last words of that line, Jev's look included.",
    "private": "Each time Jev heard a request to keep something off the record and Atin was asked whether to go off "
               "the record. These are not opens and not pairs.",
    "trailing": "How far the transcript trailed the room: for each final line, the seconds from the end of its audio "
                "in the room to the moment the line was written (emitted_at). Jev cannot look at a line before it is "
                "written, so this is the floor under how early any card can come.",
    "pairs": "Every moment both lanes were asked over the same words, one line each; the rows where they differ are "
             "marked.",
    "counts": "What was read from the session's files.",
}


def pair_count_line(rep: dict[str, Any]) -> str:
    c = rep["counts"]
    if not c["pairs"]:
        return "none: no moment has both a Haiku row and a Jev pair look"
    soft = f" ({c['different_kind_pairs']} of them wanted different kinds)" if c["different_kind_pairs"] else ""
    failed = f", {c['failed_side_pairs']} with a failed side" if c["failed_side_pairs"] else ""
    return f"{c['pairs']} pairs: {c['agreeing_pairs']} agreeing{soft}, {c['differing_pairs']} differing{failed}"


def scores_text(s: dict[str, Any]) -> str:
    if s.get("p_open") is None and s.get("worth_a_glance") is None:
        return DASH
    return f"p_open {fmt(s.get('p_open'))}  worth {fmt(s.get('worth_a_glance'))}"


def state_text(s: dict[str, Any]) -> str:
    if s["choice"] == "error":
        return f"failed ({s['reason'] or 'error'})"
    bits = ["logged only" if s["role"] == "shadow" else "shown" if s["shown"] else "not shown"]
    if s["held"]:
        bits.append(f"held: {s['held']}")
    if s["fallback"]:
        bits.append("fallback for Jev")
    return ", ".join(bits)


def seconds_text(value: float | None) -> str:
    return DASH if value is None else f"{value:.2f} s"


def side_lines(label: str, s: dict[str, Any]) -> list[str]:
    parts = [state_text(s), *([scores_text(s)] if scores_text(s) != DASH else []), seconds_text(s["latency_s"]),
             *([f"rated {s['rating']}"] if s["rating"] else [])]
    head = f"  {label:<6}{s['choice']:<10}" + "; ".join(parts)
    lines = textwrap.wrap(head, TEXT_WIDTH, subsequent_indent=" " * 16)
    if s["text"]:
        lines += textwrap.wrap(s["text"], TEXT_WIDTH, initial_indent=" " * 16, subsequent_indent=" " * 16)
    return lines


def said_lines(excerpt_text: str) -> list[str]:
    if not excerpt_text:
        return ["  said  (no transcript)"]
    return textwrap.wrap(excerpt_text, TEXT_WIDTH, initial_indent="  said  ", subsequent_indent=" " * 8)


def sooner_text(item: dict[str, Any]) -> str:
    """Audio time from the open to the moment Haiku was next asked, and the net: how much earlier than that Jev's first
    card reached the phone, when both are known."""
    if item["seconds_sooner"] is None:
        return "no later Haiku look"
    out = f"{item['seconds_sooner']:.1f} s of audio between the open and Haiku's next look"
    net = item["card_before_haiku_s"]
    if net is not None:
        out += f"; net: Jev's first card {abs(net):.1f} s {'before' if net >= 0 else 'after'} that look"
    return out


def open_scores(item: dict[str, Any]) -> str:
    s = item["scores"]
    return (f"{item['kind'] or DASH}; p_open {fmt(s['p_open'])}, worth {fmt(s['worth_a_glance'])}, "
            f"mid-thought {fmt(s['mid_thought'])}, covered {fmt(s['covered'])}")


def fate_lines(fate: dict[str, Any]) -> list[str]:
    lines = textwrap.wrap(f"  then  {fate['label']}", TEXT_WIDTH, subsequent_indent=" " * 8)
    return lines + ([f"        rated {fate['rating']}"] if fate["rating"] else [])


def private_lines(item: dict[str, Any]) -> list[str]:
    shown = "the notice showed" if item["shown"] else f"not shown{', held: ' + item['held'] if item['held'] else ''}"
    head = f"  {item['clock']}  audio {item['audio_clock']}  private {fmt(item['private'])}; {shown}"
    notice = textwrap.wrap(item["text"], TEXT_WIDTH, initial_indent="  said to Atin  ",
                           subsequent_indent=" " * 16) if item["text"] else []
    return ["", head, *said_lines(item["excerpt"]), *notice]


def trailing_lines(t: dict[str, Any]) -> list[str]:
    if not t["available"]:
        return [f"  {DASH}  {t['reason']}"]
    left = f" ({t['left_out_after_gaps']} more left out: after a disconnect)" if t["left_out_after_gaps"] else ""
    return [f"  lines    {t['count']}{left}", f"  median   {fmt(t['median_s'])} s", f"  95th     {fmt(t['p95_s'])} s",
            f"  slowest  {fmt(t['max_s'])} s", *textwrap.wrap(f"assumed: {t['assumption']}", TEXT_WIDTH,
                                                              initial_indent="  ", subsequent_indent="           ")]


def sentence(key: str) -> list[str]:
    return textwrap.wrap(SECTION_SENTENCES[key], TEXT_WIDTH, initial_indent="  ", subsequent_indent="  ")


def text(rep: dict[str, Any]) -> str:
    """The report for a terminal: fixed width, under 120 columns."""
    s, c = rep["session"], rep["counts"]
    out = ["FAMILIAR COMPARE", f"  session   {s['session_id']}", f"  started   {stamp(s['started_at'])}",
           f"  ended     {stamp(s['stopped_at'])}", f"  audio     {fmt(s['audio_minutes'], 1)} min"]
    out += textwrap.wrap(f"mode      {modes_line(rep)}", TEXT_WIDTH, initial_indent="  ", subsequent_indent=" " * 12)
    out += ["", "TOTALS", *sentence("totals"), "", f"  {'':<62}{'Haiku':>12}{'Jev':>12}"]
    out += [f"  {'  ' * depth + label:<62}{h:>12}{j:>12}" for label, h, j, depth in totals_rows(rep)]
    out += ["", *textwrap.wrap(TOTALS_CAPTION, TEXT_WIDTH, initial_indent="  ", subsequent_indent="  ")]
    out += ["", "STRETCHES", *sentence("stretches"), "", f"  {'from':<8}{'to':<8}{'min':>6}  {'who decided':<30}"
            f"{'cards H/J':>10}{'asked H/J':>10}{'opens':>7}{'dropped':>8}{'usd':>10}"]
    out += [f"  {mmss(r['from_audio']):<8}{mmss(r['to_audio']):<8}{fmt(r['minutes'], 1):>6}  {r['label'][:29]:<30}"
            f"{str(r['cards']['haiku']) + '/' + str(r['cards']['jev']):>10}"
            f"{str(r['asked']['haiku']) + '/' + str(r['asked']['jev']):>10}{r['opens_asked']:>7}"
            f"{r['opens_dropped']:>8}{r['spend_usd']:>10.4f}" for r in rep["totals"]["stretches"]]
    if not rep["totals"]["stretches"]:
        out.append("  none")
    out += ["", "SPEND BY MODEL (requests.jsonl)", *textwrap.wrap(SPEND_CAPTION, TEXT_WIDTH, initial_indent="  ",
                                                                   subsequent_indent="  "),
            f"  {'model':<34}{'calls':>8}{'usd':>12}{'shadow calls':>15}{'shadow usd':>12}"]
    out += [f"  {r['model']:<34}{r['calls']:>8}{r['usd']:>12.4f}{r['shadow_calls']:>15}{r['shadow_usd']:>12.4f}"
            for r in rep["totals"]["spend_by_model"]]
    out.append(f"  {'all requests':<34}{sum(r['calls'] for r in rep['totals']['spend_by_model']):>8}"
               f"{rep['totals']['requests_usd']:>12.4f}")
    out += ["", "THE SAME WORDS, TWO ANSWERS", *sentence("same"), "", "  " + pair_count_line(rep)]
    for key, title in GROUPS:
        items = rep["differences"][key]
        out += ["", f" {title} ({len(items)})"]
        for p in items:
            out += ["", f"  {p['clock']}  audio {p['audio_clock']}", *said_lines(p["excerpt"]),
                    *side_lines("Haiku", p["haiku"]), *side_lines("Jev", p["jev"])]
        if not items:
            out.append("  none")
    out += ["", "WHAT JEV OPENED FOR BETWEEN HAIKU'S PAUSES", *sentence("opens")]
    for item in rep["opens"]:
        out += ["", *textwrap.wrap(f"{item['clock']}  audio {item['audio_clock']}  {sooner_text(item)}", TEXT_WIDTH,
                                   initial_indent="  ", subsequent_indent=" " * 12),
                *said_lines(item["excerpt"]),
                *textwrap.wrap(f"  Jev   {open_scores(item)}", TEXT_WIDTH, subsequent_indent=" " * 8),
                *fate_lines(item["fate"])]
    if not rep["opens"]:
        out += ["", "  none"]
    out += ["", "ASKED WHETHER TO GO OFF THE RECORD", *sentence("private")]
    for item in rep["private"]:
        out += private_lines(item)
    if not rep["private"]:
        out += ["", "  none"]
    out += ["", "EVERY PAIR", *sentence("pairs"), "",
            f"  {'time':<9}{'audio':<7}{'Haiku':<10}{'s':>6}  {'Jev':<10}{'p_open':>7}{'worth':>7}{'s':>6}  answers"]
    for p in rep["pairs"]:
        h, j = p["haiku"], p["jev"]
        out.append(f"  {p['clock']:<9}{p['audio_clock']:<7}{h['choice']:<10}{fmt(h['latency_s']):>6}  {j['choice']:<10}"
                   f"{fmt(j['p_open']):>7}{fmt(j['worth_a_glance']):>7}{fmt(j['latency_s']):>6}  "
                   f"{RELATION_LABEL[p['relation']]}" + (f"; Haiku's card rated {h['rating']}" if h["rating"] else ""))
    if not rep["pairs"]:
        out.append("  none")
    k = c["rows_by_kind"]
    out += ["", "HOW FAR THE TRANSCRIPT TRAILED THE ROOM", *sentence("trailing"),
            "", *trailing_lines(rep["trailing"])]
    out += ["", "COUNTS", *sentence("counts"), "",
            f"  rows read          {c['rows']} (Haiku {k['haiku']}, Jev lines {k['jev_lines']}, Jev pair looks "
            f"{k['jev_pair_looks']}, outcomes of opens {k['jev_outcomes']}, private asks {k['jev_private']})",
            f"  pairs              {c['pairs']}" + (f" ({c['unmatched_pair_looks']} Jev pair looks had no Haiku row)"
                                                      if c["unmatched_pair_looks"] else ""),
            f"  malformed skipped  {c['malformed']}"]
    out += [f"    {name:<18}{n}" for name, n in c["malformed_by_file"].items()]
    return "\n".join(out) + "\n"


# the page ---------------------------------------------------------------------------------------------------------

def e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


FAVICON = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                           b'<rect width="16" height="16" fill="#111214"/><rect x="4" y="4" width="8" height="8" '
                           b'fill="#FF4F1F"/></svg>').decode()

CSS = """
:root { --surface:#111214; --field:#0C0D0F; --chip:#1A1B1F; --edge:#2C2E33; --soft:#1F2024; --ink:#FFFFFF;
  --text:rgba(255,255,255,.92); --text2:rgba(255,255,255,.68); --accent:#FF4F1F;
  --mono:"Datasheet Mono","JetBrains Mono",ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  --sans:-apple-system,"SF Pro Text",Inter,system-ui,"Helvetica Neue",Arial,sans-serif; }
* { box-sizing:border-box; border-radius:0; }
html { background:var(--field); color-scheme:dark; -webkit-text-size-adjust:100%; }
body { margin:0; background:var(--field); color:var(--text); font:16px/1.5 var(--mono);
  font-variant-numeric:tabular-nums; }
.sheet { max-width:880px; margin:0 auto; background:var(--surface); min-height:100vh; padding:16px 16px 48px; }
.placard, .lab, th, h3, .kv > span, .zone, .tag { font:600 12px/1.4 var(--mono); text-transform:uppercase;
  letter-spacing:.06em; color:var(--text2); }
h1 { font:600 28px/32px var(--sans); margin:8px 0 12px; color:var(--ink); }
p { margin:0; }
.meta { display:grid; grid-template-columns:8ch minmax(0,1fr); gap:2px 12px; border-top:1px solid var(--edge);
  border-bottom:1px solid var(--edge); padding:8px 0; margin:0; }
.meta dt { color:var(--text2); } .meta dd { margin:0; overflow-wrap:anywhere; }
.zone { display:flex; align-items:center; gap:10px; margin:32px 0 8px; color:var(--text); }
.zone .sq { display:inline-flex; width:20px; height:20px; align-items:center; justify-content:center;
  border:1px solid var(--ink); color:var(--ink); }
.zone i { flex:1; height:1px; background:var(--edge); }
.lede { font:17px/1.5 var(--sans); color:var(--text); margin:0 0 14px; }
table { width:100%; border-collapse:collapse; table-layout:fixed; font-size:15px; }
th, td { padding:5px 0; border-bottom:1px solid var(--soft); text-align:left; vertical-align:top; }
th { border-bottom:1px solid var(--edge); }
td:nth-child(n+2), th:nth-child(n+2) { width:10ch; text-align:right; }
td:first-child { overflow-wrap:anywhere; padding-right:8px; }
.sub td:first-child, .sub1 td:first-child { color:var(--text2); padding-left:2ch; }
.sub2 td:first-child { color:var(--text2); padding-left:4ch; }
.small { font-size:14px; }
.caption { color:var(--text2); font-size:14px; margin:8px 0 0; }
.group { font:600 14px/1.4 var(--mono); margin:24px 0 8px; color:var(--ink); }
.card { border:1px solid var(--edge); border-left-width:1px; background:var(--chip); padding:12px; margin:0 0 12px; }
.card.differ { border-left:4px solid var(--accent); }
.ch { display:flex; flex-wrap:wrap; gap:4px 16px; align-items:baseline; margin-bottom:8px; }
.ch .t { font-weight:600; color:var(--ink); }
.differ .tag { color:var(--accent); }
.said { font:17px/1.5 var(--sans); color:var(--text); margin:0 0 12px; overflow-wrap:anywhere; }
.none { font:17px/1.5 var(--sans); color:var(--text2); }
.sides { display:grid; grid-template-columns:1fr; gap:12px; }
.side { border:1px solid var(--edge); background:var(--field); padding:10px; min-width:0; }
.side h3 { margin:0 0 6px; color:var(--ink); }
.kv { display:grid; grid-template-columns:8ch minmax(0,1fr); gap:0 10px; padding:3px 0;
  border-top:1px solid var(--soft); }
.kv b { font-weight:500; overflow-wrap:anywhere; }
.kv .big { font-size:18px; font-weight:600; color:var(--ink); }
.kv .txt { font:16px/1.45 var(--sans); }
.pr { display:grid; grid-template-columns:9ch 6ch minmax(0,1fr); gap:2px 10px; padding:8px 0;
  border-bottom:1px solid var(--soft); font-size:14px; }
.pr .t { grid-column:1; grid-row:1; }
.pr .au { grid-column:2; grid-row:1; }
.pr .a { grid-column:3; grid-row:1; }
.pr .m, .pr .j { grid-column:1 / -1; }
.pr .lab { margin-right:8px; }
.ph { display:none; }
.sqm { display:inline-block; width:9px; height:9px; border:1px solid var(--ink); margin-right:6px; }
.differ .sqm { background:var(--accent); border-color:var(--accent); }
.pr.differ .a { color:var(--accent); }
.foot { margin-top:32px; color:var(--text2); font-size:14px; border-top:1px solid var(--edge); padding-top:12px; }
@media (min-width:640px) {
  .sides { grid-template-columns:1fr 1fr; }
  .pr { grid-template-columns:9ch 6ch minmax(0,1fr) minmax(0,1.7fr) 16ch; font-size:15px; }
  .pr .t, .pr .au, .pr .m, .pr .j, .pr .a { grid-column:auto; grid-row:auto; }
  .pr .lab { display:none; }
  .ph { display:grid; grid-template-columns:9ch 6ch minmax(0,1fr) minmax(0,1.7fr) 16ch; gap:2px 10px; padding:6px 0;
    border-bottom:1px solid var(--edge); }
}
@media (min-width:720px) { .sheet { padding:32px 40px 64px; } }
"""


def kv(label: str, value: str, cls: str = "") -> str:
    return f'<div class="kv"><span>{e(label)}</span><b class="{cls}">{e(value)}</b></div>'


def side_html(label: str, s: dict[str, Any]) -> str:
    return (f'<section class="side"><h3>{e(label)}</h3>' + kv("choice", s["choice"], "big")
            + kv("text", s["text"] or DASH, "txt") + kv("scores", scores_text(s))
            + kv("seconds", seconds_text(s["latency_s"])) + kv("state", state_text(s))
            + kv("rating", s["rating"] or DASH) + "</section>")


def said_html(excerpt_text: str) -> str:
    return f'<p class="said">{e(excerpt_text or "(no transcript)")}</p>'


def difference_html(p: dict[str, Any]) -> str:
    return (f'<article class="card differ"><div class="ch"><span class="t">{e(p["clock"])}</span>'
            f'<span>audio {e(p["audio_clock"])}</span><span class="tag">{e(RELATION_LABEL[p["relation"]])}</span></div>'
            + said_html(p["excerpt"]) + '<div class="sides">' + side_html("Haiku", p["haiku"])
            + side_html("Jev", p["jev"]) + "</div></article>")


def open_html(item: dict[str, Any]) -> str:
    fate = item["fate"]
    body = kv("gate", open_scores(item)) + kv("then", fate["label"], "txt") + kv("rating", fate["rating"] or DASH)
    return (f'<article class="card"><div class="ch"><span class="t">{e(item["clock"])}</span>'
            f'<span>audio {e(item["audio_clock"])}</span><span class="tag">{e(sooner_text(item))}</span></div>'
            + said_html(item["excerpt"]) + f'<section class="side">{body}</section></article>')


def private_html(item: dict[str, Any]) -> str:
    state = "the notice showed" if item["shown"] else f"not shown{', held: ' + item['held'] if item['held'] else ''}"
    body = kv("private", fmt(item["private"]), "big") + kv("notice", item["text"] or DASH, "txt") + kv("state", state)
    return (f'<article class="card"><div class="ch"><span class="t">{e(item["clock"])}</span>'
            f'<span>audio {e(item["audio_clock"])}</span></div>' + said_html(item["excerpt"])
            + f'<section class="side">{body}</section></article>')


def pair_html(p: dict[str, Any]) -> str:
    h, j = p["haiku"], p["jev"]
    differ = p["relation"] in ("haiku_only", "jev_only", "different_kind")
    return (f'<div class="pr{" differ" if differ else ""}"><span class="t">{e(p["clock"])}</span>'
            f'<span class="au">{e(p["audio_clock"])}</span>'
            f'<span class="m"><span class="lab">Haiku</span>{e(h["choice"])} &middot; {e(fmt(h["latency_s"]))} s'
            f'{" &middot; rated " + e(h["rating"]) if h["rating"] else ""}</span>'
            f'<span class="j"><span class="lab">Jev</span>{e(j["choice"])} p {e(fmt(j["p_open"]))} '
            f'w {e(fmt(j["worth_a_glance"]))} &middot; {e(fmt(j["latency_s"]))} s</span>'
            f'<span class="a"><span class="sqm"></span>{e(RELATION_LABEL[p["relation"]])}</span></div>')


def zone(letter: str, title: str, sentence: str) -> str:
    return (f'<h2 class="zone"><span class="sq">{e(letter)}</span>{e(title)}<i></i></h2>'
            f'<p class="lede">{e(sentence)}</p>')


NONE_HTML = '<p class="none">none</p>'


def page(rep: dict[str, Any]) -> str:
    """One self-contained HTML page: inline CSS, no script, nothing fetched. Every piece of session text is escaped."""
    s, c, body = rep["session"], rep["counts"], []
    body.append(f'<div class="placard">Compare / {e(s["session_id"])}</div><h1>Haiku and Jev</h1><dl class="meta">'
                f'<dt>started</dt><dd>{e(stamp(s["started_at"]))}</dd><dt>ended</dt><dd>{e(stamp(s["stopped_at"]))}</dd>'
                f'<dt>audio</dt><dd>{e(fmt(s["audio_minutes"], 1))} min</dd>'
                f'<dt>mode</dt><dd>{e(modes_line(rep))}</dd></dl>')
    body.append(zone("A", "Totals", SECTION_SENTENCES["totals"]))
    body.append("<table><thead><tr><th>row</th><th>Haiku</th><th>Jev</th></tr></thead><tbody>")
    for label, h, j, depth in totals_rows(rep):
        cls = f' class="sub{depth}"' if depth else ""
        body.append(f"<tr{cls}><td>{e(label)}</td><td>{e(h)}</td><td>{e(j)}</td></tr>")
    body.append(f'</tbody></table><p class="caption">{e(TOTALS_CAPTION)}</p>')
    body.append(zone("B", "Stretches", SECTION_SENTENCES["stretches"]))
    body.append("<table><thead><tr><th>from</th><th>to</th><th>min</th><th>who decided</th><th>cards H/J</th>"
                "<th>asked H/J</th><th>opens</th><th>dropped</th><th>USD</th></tr></thead><tbody>")
    for r in rep["totals"]["stretches"]:
        body.append(f"<tr><td>{e(mmss(r['from_audio']))}</td><td>{e(mmss(r['to_audio']))}</td>"
                    f"<td>{e(fmt(r['minutes'], 1))}</td><td>{e(r['label'])}</td>"
                    f"<td>{r['cards']['haiku']}/{r['cards']['jev']}</td>"
                    f"<td>{r['asked']['haiku']}/{r['asked']['jev']}</td><td>{r['opens_asked']}</td>"
                    f"<td>{r['opens_dropped']}</td><td>{r['spend_usd']:.4f}</td></tr>")
    body.append("</tbody></table>")
    body.append('<h3 class="group">Spend by model (requests.jsonl)</h3><table class="small"><thead><tr>'
                "<th>model</th><th>calls</th><th>USD</th></tr></thead><tbody>")
    for r in rep["totals"]["spend_by_model"]:
        shadow = f" ({r['shadow_calls']} shadow, {r['shadow_usd']:.4f})" if r["shadow_calls"] else ""
        body.append(f"<tr><td>{e(r['model'] + shadow)}</td><td>{r['calls']}</td><td>{r['usd']:.4f}</td></tr>")
    body.append(f'</tbody></table><p class="caption">{e(SPEND_CAPTION)}</p>')
    body.append(zone("C", "The same words, two answers", SECTION_SENTENCES["same"]))
    body.append(f'<p class="said">{e(pair_count_line(rep))}</p>')
    for key, title in GROUPS:
        items = rep["differences"][key]
        body.append(f'<h3 class="group">{e(title)} ({len(items)})</h3>')
        body += [difference_html(p) for p in items] or [NONE_HTML]
    body.append(zone("D", "What Jev opened for between Haiku's pauses", SECTION_SENTENCES["opens"]))
    body += [open_html(item) for item in rep["opens"]] or [NONE_HTML]
    body.append(zone("E", "Asked whether to go off the record", SECTION_SENTENCES["private"]))
    body += [private_html(item) for item in rep["private"]] or [NONE_HTML]
    body.append(zone("F", "Every pair", SECTION_SENTENCES["pairs"]))
    body.append('<div class="ph"><span>time</span><span>audio</span><span>Haiku</span><span>Jev</span>'
                "<span>answers</span></div>")
    body += [pair_html(p) for p in rep["pairs"]] or [NONE_HTML]
    t = rep["trailing"]
    body.append(zone("G", "How far the transcript trailed the room", SECTION_SENTENCES["trailing"]))
    if t["available"]:
        body.append("<table><tbody>"
                    f"<tr><td>Lines</td><td>{t['count']}</td></tr>"
                    f"<tr><td>Median, s</td><td>{e(fmt(t['median_s']))}</td></tr>"
                    f"<tr><td>95th percentile, s</td><td>{e(fmt(t['p95_s']))}</td></tr>"
                    f"<tr><td>Slowest, s</td><td>{e(fmt(t['max_s']))}</td></tr></tbody></table>"
                    f'<p class="caption">Assumed: {e(t["assumption"])}.'
                    + (f" {t['left_out_after_gaps']} more lines were left out after a disconnect."
                       if t["left_out_after_gaps"] else "") + "</p>")
    else:
        body.append(f'<p class="none">{DASH} {e(t["reason"])}</p>')
    body.append(zone("H", "Counts", SECTION_SENTENCES["counts"]))
    k = c["rows_by_kind"]
    body.append("<table><tbody>"
                f"<tr><td>Rows read</td><td>{c['rows']}</td></tr>"
                f'<tr class="sub"><td>Haiku</td><td>{k["haiku"]}</td></tr>'
                f'<tr class="sub"><td>Jev lines</td><td>{k["jev_lines"]}</td></tr>'
                f'<tr class="sub"><td>Jev pair looks</td><td>{k["jev_pair_looks"]}</td></tr>'
                f'<tr class="sub"><td>Outcomes of opens</td><td>{k["jev_outcomes"]}</td></tr>'
                f'<tr class="sub"><td>Private asks</td><td>{k["jev_private"]}</td></tr>'
                f"<tr><td>Pairs</td><td>{c['pairs']}</td></tr>"
                f"<tr><td>Malformed lines skipped</td><td>{c['malformed']}</td></tr>"
                + "".join(f'<tr class="sub"><td>{e(name)}</td><td>{n}</td></tr>'
                          for name, n in c["malformed_by_file"].items()) + "</tbody></table>")
    body.append('<p class="foot">Times are local, as written in the session files. A call\'s seconds are that call '
                "alone; seconds to a card are from the last words.</p>")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="dark">'
            f'<title>Compare {e(s["session_id"])}</title><link rel="icon" href="data:image/svg+xml;base64,{FAVICON}">'
            f'<style>{CSS}</style></head><body><main class="sheet">' + "".join(body) + "</main></body></html>\n")


# the command ------------------------------------------------------------------------------------------------------

def cmd_compare(args: argparse.Namespace) -> int:
    """`familiar compare <session_dir> [--json] [--html FILE]`: exit 0, or 1 with one plain sentence on stderr."""
    try:
        rep = report(Path(args.session_dir))
        if args.html:
            target = Path(args.html)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_text(page(rep), encoding="utf-8")
            os.replace(tmp, target)
    except (OSError, ValueError) as err:
        print(f"familiar compare: {err}", file=sys.stderr)
        return EXIT_FAILED
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(text(rep), end="")
    return EXIT_OK
