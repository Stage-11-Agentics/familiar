"""Jev: an optional external decision model, asked whether anything said in the room is worth a card (w13).

The client for the external model is not included in this release: `make` returns None, so Jev is never on and every
session decides by `model`. What stays is Familiar's own side of it, for a client to be plugged in behind `Jev.ask`.

Jev writes no text. It answers questions about a small state of the room (a choice among moments, and yes or no
questions) with probabilities. Five of them, asked together, are turned into one act by a rule in code: the gate is
shut, or open with the kind of card to write (`fact`, `question`, `remember` or `say`). A Claude model writes the
card; Jev only decides.

`state` builds what Jev reads: the setting, the 4 minutes before (`earlier`), at most 45 s of what is new (`recent`) and
the last three cards. `questions` are the five questions, in Familiar's words. `read` is the rule over the answers,
pure and threshold-driven (`thresholds`, from the environment). A client gives its answers in Familiar's own shape:
`moment` as `{"choice": name, "probabilities": {name: p}}`, and each yes or no question as the probability of yes.
`Jev.ask` is the one call (here: none is made; it comes back not ok, reason NOT_INCLUDED). `Jev.look` asks the five
gate questions through it and returns a `Look`. Both are blocking and never raise: a call that fails comes back not
ok, with the reason, and the caller decides what to do (the design's answer is that Haiku decides that moment). While
AI out is set no request is made.
"""
from __future__ import annotations

import math
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from familiar.canon import clock

MODEL = "jev"                          # the model id rows carry when a client names none
NOT_INCLUDED = "not included in this release"
WINDOW_S = 45.0                        # `recent` holds at most this much
EARLIER_S = 240.0                      # `earlier` reaches this far back from `until`
CARDS_KEPT = 3                         # `cards_shown` holds the last this many
WITHIN_S = 2.0                         # a look is bounded by this
NOTHING = "nothing"
KINDS = {"unsure_fact": "fact", "open_question": "fact", "invites_question": "question",
         "worth_keeping": "remember", "asked_assistant": "say"}
YES_NO = ("worth_a_glance", "mid_thought", "covered", "private")
NOTHING_YET = "(nothing yet)"
ENABLED = ("on", "1", "true")

SETTING = ("A conversation or a talk at a conference, heard through one microphone and written down by "
           "speech-to-text: words may be misheard and speakers are not labeled. An AI assistant listens and may put "
           "one short card on the phone of the person wearing the microphone. `earlier` is what was said before, for "
           "context. `recent` is what was said since the assistant last looked. `cards_shown` are the cards it has "
           "already shown. The AI assistant is called {name}; speech-to-text may write the name another way.")
NAMES = {"gregorovich": "GregorOvich", "phosphor": "Phosphor"}


# --- thresholds ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Thresholds:
    open_at: float = 0.60       # 1 - P(nothing) at or above this
    glance_at: float = 0.60     # worth_a_glance at or above this
    covered_at: float = 0.50    # covered below this
    mid_at: float = 0.50        # mid_thought below this (only when looking at every line)


THRESHOLD_ENV = {"open_at": "FAMILIAR_JEV_OPEN_AT", "glance_at": "FAMILIAR_JEV_GLANCE_AT",
                 "covered_at": "FAMILIAR_JEV_COVERED_AT", "mid_at": "FAMILIAR_JEV_MID_AT"}


def thresholds() -> Thresholds:
    """The rule's four thresholds: the defaults, or FAMILIAR_JEV_OPEN_AT, _GLANCE_AT, _COVERED_AT and _MID_AT."""
    values: dict[str, float] = {}
    for name, var in THRESHOLD_ENV.items():
        raw = os.environ.get(var)
        if raw is None or not raw.strip():
            continue
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(f"{var} must be a number above 0 and at most 1: {raw!r}") from None
        if not 0 < value <= 1:
            raise ValueError(f"{var} must be above 0 and at most 1: {raw!r}")
        values[name] = value
    return Thresholds(**values)


# --- the questions and the state -----------------------------------------------------------------------------

def setting(agent: str) -> str:
    """The setting text with the assistant's name (gregorovich is written GregorOvich)."""
    return SETTING.format(name=NAMES.get(agent.lower(), agent))


def questions() -> dict:
    """The five questions, in Familiar's words: `moment` a choice among `options`, the other four yes or no. A fresh
    dict on each call."""
    return {
        "moment": {
            "question": ("Which one of these, if any, happened in `recent`? Judge `recent` only; use `earlier` to "
                         "understand it. Choose `nothing` unless one of the others clearly happened."),
            "options": {
                "nothing": ("None of the others. Ordinary talk: greetings, small talk, travel, food, logistics, a "
                            "story, an opinion, a speaker explaining something with nothing left open, a question "
                            "that was answered, or text too garbled to follow."),
                "unsure_fact": ("A speaker tried to recall a specific fact (who did something, a name, a year, a "
                                "number) and said they were unsure or could not remember, or two speakers disagreed "
                                "about it, and nobody settled it."),
                "open_question": ("Someone asked a question about the subject being discussed, and nobody in `recent` "
                                  "answered it. Not a question about logistics, and not one that got an answer."),
                "invites_question": ("A speaker giving a talk or holding the floor asked for questions or ideas, or "
                                     "left a question open for the audience."),
                "worth_keeping": ("Someone recommended a specific thing to follow up on: a named person to talk to, a "
                                  "named paper, book, post or tool to read or try; or people agreed on a next step."),
                "asked_assistant": ("Someone spoke to the AI assistant directly, by name or as the assistant, and "
                                    "asked what it thinks or asked it to say something."),
            },
        },
        "worth_a_glance": {
            "question": ("Would a short note about `recent` be worth a glance at a phone right now? Yes only if "
                         "`recent` holds a specific fact someone was unsure of, a question nobody answered, an "
                         "invitation to ask questions, a recommendation to follow up on, or a question put to the "
                         "AI assistant. No for ordinary talk, however interesting, for logistics, and for a "
                         "speaker who is still explaining."),
        },
        "mid_thought": {
            "question": ("Does `recent` end in the middle of a sentence or thought? Yes if its last line breaks "
                         "off, or ends on a word that leads into more (and, but, so, is, was, the, to). No if its "
                         "last line ends a sentence, a question or a turn."),
        },
        "covered": {
            "question": ("Does a card in `cards_shown` already address the same fact, question or recommendation "
                         "that `recent` is about? No if `cards_shown` is empty or its cards are about something "
                         "else."),
        },
        "private": {
            "question": ("Did someone in `recent` ask that something not be recorded, repeated or shared, or say "
                         "it is off the record or confidential? No for talk about privacy or recording as a "
                         "subject."),
        },
    }


def _block(lines: list[tuple[float, float, str]]) -> str:
    return "\n".join(f"[{clock(start)}] {text.strip()}" for start, _end, text in lines if text.strip())


def state(lines: list[tuple[float, float, str]], since: float, until: float, cards: list[str], agent: str) -> dict:
    """What Jev reads. `lines` are the final transcript lines in order as (audio_start, audio_end, text); `recent` is
    what ended after `since` and by `until`, never reaching back further than WINDOW_S; `earlier` is the EARLIER_S
    before that."""
    since = max(since, until - WINDOW_S)
    recent = [line for line in lines if since < line[1] <= until]
    earlier = [line for line in lines if until - EARLIER_S <= line[1] <= since]
    return {"setting": setting(agent), "earlier": _block(earlier) or NOTHING_YET, "recent": _block(recent),
            "cards_shown": list(cards[-CARDS_KEPT:]) if CARDS_KEPT else []}


# --- the rule ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Look:
    ok: bool
    choice: str | None = None       # Jev's own choice name (nothing, unsure_fact, ...); None when not ok
    kind: str | None = None         # the card kind with the most summed probability (fact, question, remember, say)
    p_open: float = 0.0             # 1 - P(nothing)
    worth_a_glance: float = 0.0
    mid_thought: float = 0.0
    covered: float = 0.0
    private: float = 0.0
    open: bool = False              # the rule says the gate opens
    hold: str | None = None         # p_open and worth_a_glance pass but it stays shut: "covered" or "mid_thought"
    model: str | None = None        # the model id that answered
    usage: dict = field(default_factory=dict)   # {"input_tokens": n, "output_tokens": n}
    usd: float = 0.0                # what the call cost, rounded to 6 places
    latency_s: float = 0.0          # wall seconds for the whole look, rounded to 2 places
    reason: str | None = None       # why not ok: ai_out, late, auth, network, error, NOT_INCLUDED, ...
    status: int | None = None       # the status of a refused call
    # (w13) each of Jev's `moment` choices, as its answer names them, to its probability (3 places); empty when
    # not ok. The phone shows them on the pending card of a gate request (F60).
    moment: dict[str, float] = field(default_factory=dict)

    def gate(self) -> dict:
        """The summary for a log row (JSON-safe)."""
        return {"choice": self.choice, "kind": self.kind, "p_open": round(self.p_open, 3),
                "worth_a_glance": round(self.worth_a_glance, 3), "mid_thought": round(self.mid_thought, 3),
                "covered": round(self.covered, 3), "private": round(self.private, 3), "open": self.open,
                "hold": self.hold}


def _number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{what} is not a number: {value!r}")
    return float(value)


def read(answers: dict, t: Thresholds, every_line: bool) -> dict:
    """The rule over a client's `answers`: the keyword fields of a Look (choice, kind, p_open, the four yes or no
    probabilities, open, hold, (w13) moment). `moment` is `{"choice": name, "probabilities": {name: p}}`; each of
    YES_NO is the probability of yes. Raises ValueError when an answer is missing or of the wrong type."""
    try:
        moment = answers["moment"]
        choice = moment["choice"]
        probs = moment["probabilities"]
        if not isinstance(choice, str):
            raise ValueError(f"moment choice is not a string: {choice!r}")
        if not isinstance(probs, dict):
            raise ValueError("moment probabilities is not an object")
        by_kind: dict[str, float] = {}
        named: dict[str, float] = {}
        for name, p in probs.items():
            p = _number(p, f"probability of {name}")
            named[str(name)] = round(p, 3)
            if name != NOTHING and name in KINDS:
                by_kind[KINDS[name]] = by_kind.get(KINDS[name], 0.0) + p
        yes = {name: _number(answers[name], name) for name in YES_NO}
    except (KeyError, TypeError) as exc:
        raise ValueError(f"answers lack {exc}") from None
    p_open = 1.0 - _number(probs.get(NOTHING, 0.0), "probability of nothing")
    passes = p_open >= t.open_at and yes["worth_a_glance"] >= t.glance_at
    covered = yes["covered"] >= t.covered_at
    mid = every_line and yes["mid_thought"] >= t.mid_at
    return {"choice": choice, "kind": max(by_kind, key=lambda k: by_kind[k]) if by_kind else None, "p_open": p_open,
            **yes, "open": passes and not covered and not mid,
            "hold": ("covered" if covered else "mid_thought" if mid else None) if passes else None, "moment": named}


# --- the call ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Asked:
    """One request's outcome: Jev's answers keyed by question name, or why there are none."""
    ok: bool
    answers: dict = field(default_factory=dict)
    model: str | None = None        # the model id that answered
    usage: dict = field(default_factory=dict)   # {"input_tokens": n, "output_tokens": n}
    usd: float = 0.0                # what the call cost, rounded to 6 places
    latency_s: float = 0.0          # wall seconds for the whole request, rounded to 2 places
    reason: str | None = None       # why not ok: ai_out, late, auth, network, error, NOT_INCLUDED, ...
    status: int | None = None       # the status of a refused call


class Jev:
    """Jev's client. Blocking: run it off the event loop. Safe to call from several threads. The client for the
    external model is not included in this release: `ask` makes no call and comes back not ok (NOT_INCLUDED)."""

    def __init__(self, key: str | None = None, *, model: str | None = None, within: float = WITHIN_S,
                 t: Thresholds | None = None):
        self.key = key
        self.model = model or os.environ.get("FAMILIAR_JEV_MODEL") or MODEL
        self.within = within
        self.t = t or Thresholds()
        self.out = threading.Event()

    def set_out(self, out: bool) -> None:
        """Off the record: while set, no request is made."""
        self.out.set() if out else self.out.clear()

    def ask(self, state: dict, questions: dict, within: float | None = None) -> Asked:
        """One request: any questions over any state. Never raises; bounded by `within` seconds (the client's own
        when None). Not included in this release: no call is made."""
        began = time.monotonic()
        if self.out.is_set():
            return Asked(False, reason="ai_out")
        return Asked(False, reason=NOT_INCLUDED, latency_s=round(time.monotonic() - began, 2))

    def look(self, state: dict, every_line: bool = True) -> Look:
        """One look at the room: the gate's answer, or why there is none. Never raises."""
        asked = self.ask(state, questions())
        if not asked.ok:
            return Look(False, reason=asked.reason, status=asked.status, latency_s=asked.latency_s)
        spent = {"model": asked.model, "usage": asked.usage, "usd": asked.usd, "latency_s": asked.latency_s}
        try:
            return Look(True, **read(asked.answers, self.t, every_line), **spent)
        except ValueError:
            return Look(False, reason="error", **spent)    # answered, but not answers the rule can read


# --- configuration -------------------------------------------------------------------------------------------

def load_key(path: Path | None = None) -> str | None:
    """JEV_API_KEY from the key file FAMILIAR_JEV_KEY_FILE names (`export JEV_API_KEY=...`), else the environment,
    else None."""
    if path is None and os.environ.get("FAMILIAR_JEV_KEY_FILE"):
        path = Path(os.environ["FAMILIAR_JEV_KEY_FILE"]).expanduser()
    m = None
    if path is not None:
        try:
            m = re.search(r"JEV_API_KEY\s*=\s*['\"]?([^'\"\s]+)", path.read_text())
        except OSError:
            m = None
    if m:
        return m.group(1)
    return os.environ.get("JEV_API_KEY") or None


def enabled() -> bool:
    """FAMILIAR_JEV is on, 1 or true. Off by default."""
    return os.environ.get("FAMILIAR_JEV", "").strip().lower() in ENABLED


def make() -> Jev | None:
    """None: the client for the external model is not included in this release, so Jev is never on, whatever
    FAMILIAR_JEV says. A client plugged in behind `Jev.ask` would be made here when `enabled()` and a key is found."""
    return None
