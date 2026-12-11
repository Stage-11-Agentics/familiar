"""The room's energy (w14, Atin's idea 17): every few minutes of talk a small model reads the last few minutes of the
room and says how much energy it has, a level from 1 to 10 and one word for its kind. Atin may answer a reading:
more or less energy than it said. His answers set an offset the next readings add, so the level learns his scale.

A reading is never a card: it is its own quiet message (`energy`), never spoken, never in the listener's conversation.
No request is made off the record, while the session has it switched off, or past its spend ceiling.

The clock is the session's stored audio (a transcript line's `audio_end`), so readings fall every `every_s` seconds of
talk at any replay speed, and a check runs an hour of room in seconds.

Readers, all blocking (the server runs them off its loop) and none raising:
- `ModelReader`: a Claude model (Haiku by default) through Hearth's client: one user turn, no system prompt, JSON out.
- `JevReader`: Jev, the optional external decision model, through `familiar.jev` (its client is not included in
  this release): two choices.
- `FakeReader`: no network, a level from the words a minute (`serve --energy fake`).

What it reads: the final transcript lines of the window, and signals our own code measures on Atlas: loudness from the
stored audio (against this session's own usual), the share of the window with sound well above its floor, words a
minute, laughter and applause as speech-to-text marked them, questions, and the longest gap between lines.
"""
from __future__ import annotations

import array
import json
import math
import operator
import os
import re
import statistics
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from familiar.canon import clock
from familiar.protocol import BYTES_PER_SAMPLE, now_local
from familiar.store import append_jsonl, realm_root

ENERGY = "energy"                     # the reading's message type and the session file's stem
ENERGY_FILE = "energy.jsonl"          # one row per reading tried, in the session folder
SCALE_FILE = "scale.jsonl"            # his answers, per realm, under <realm>/energy/
MODES = ("live", "fake", "off")       # `serve --energy`
WORDS = {                             # the word for the kind of energy, longest 8 letters (the phone's fixed width)
    "hushed": "quiet and attentive: people listening closely, little or no back and forth",
    "calm": "relaxed and unhurried: easy talk at an even pace",
    "focused": "concentrated: people working through something together, or one voice explaining carefully",
    "warm": "friendly and open: easy rapport, kindness, people glad to be talking",
    "playful": "joking and teasing: banter and laughter",
    "lively": "animated: quick exchanges, many voices, enthusiasm",
    "tense": "strained: disagreement, pressure or unease",
    "electric": "excitement at its peak: applause, cheering, a room carried away",
}
LADDER = {                                       # the level's five steps, two levels each, lowest first
    "still": "almost no talk, or slow, flat, low talk",
    "quiet": "calm, measured talk; one voice at an even pace",
    "engaged": "steady back and forth, or a talk that holds attention",
    "lively": "quick exchanges, laughter, voices overlapping, excitement",
    "electric": "a burst: applause, cheering, loud laughter, thrilled or heated talk",
}
FEEDBACK = {"more": 1, "less": -1, "right": 0}   # his answer to a reading, as levels the room was above what it said

EVERY_S = 180.0          # seconds of session audio between readings
WINDOW_S = 180.0         # the stretch of the room a reading reads, ending at the newest line
MIN_WORDS = 25           # a window with fewer words is not read (no request)
MAX_USD_HOUR = 0.05      # a session's readings stop for the rest of an hour once they have cost this much in it
WITHIN_S = 15.0          # a model reading is closed after this many seconds
SCALE_N = 8              # the newest this many answers set the offset
OFFSET_MAX = 5.0
LEVELS = (1, 10)
MODEL = "claude-haiku-5-5"
JEV = "jev"
FRAME_S = 0.05           # loudness frames
STRIDE = 4               # every 4th sample is enough for a frame's level
FLOOR_DB = -100.0
LAUGH = re.compile(r"\b(laugh\w*|haha\w*|chuckl\w*)", re.IGNORECASE)
APPLAUSE = re.compile(r"\b(applause|clapping|cheer\w*)", re.IGNORECASE)


def log(event: str, **fields: Any) -> None:
    """One structured line on stderr."""
    print(json.dumps({"at": now_local(), "component": "energy", "event": event, **fields}), file=sys.stderr,
          flush=True)


# --- configuration ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Config:
    by: str = MODEL                  # FAMILIAR_ENERGY_MODEL: a Claude model id, or `jev`
    shadow: bool = True              # FAMILIAR_ENERGY_SHADOW: the other reader is asked too, and only logged
    every_s: float = EVERY_S         # FAMILIAR_ENERGY_EVERY
    window_s: float = WINDOW_S       # FAMILIAR_ENERGY_WINDOW
    min_words: int = MIN_WORDS       # FAMILIAR_ENERGY_MIN_WORDS
    max_usd_hour: float = MAX_USD_HOUR  # FAMILIAR_ENERGY_MAX_USD_HOUR
    within_s: float = WITHIN_S       # FAMILIAR_ENERGY_WITHIN


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, not {raw!r}") from None
    if not (math.isfinite(value) and low < value <= high):
        raise ValueError(f"{name} must be above {low:g} and at most {high:g}, not {raw!r}")
    return value


def config() -> Config:
    """The settings from the environment. Raises ValueError on a bad one (`serve` refuses to start)."""
    by = (os.environ.get("FAMILIAR_ENERGY_MODEL") or MODEL).strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{0,63}", by):
        raise ValueError(f"FAMILIAR_ENERGY_MODEL must be a model id or jev, not {by!r}")
    if by != JEV:
        from familiar import listener as flistener  # a model with no price would never reach the ceiling
        if flistener.est_usd(by, {"input_tokens": 1_000_000, "output_tokens": 0}) <= 0:
            raise ValueError(f"FAMILIAR_ENERGY_MODEL {by!r} has no known price, so its ceiling could not hold")
    shadow = (os.environ.get("FAMILIAR_ENERGY_SHADOW") or "on").strip().lower()
    if shadow not in ("on", "off", "1", "0", "true", "false"):
        raise ValueError(f"FAMILIAR_ENERGY_SHADOW must be on or off, not {shadow!r}")
    return Config(by=by, shadow=shadow in ("on", "1", "true"),
                  every_s=_number("FAMILIAR_ENERGY_EVERY", EVERY_S, 0, 3600),
                  window_s=_number("FAMILIAR_ENERGY_WINDOW", WINDOW_S, 0, 1800),
                  min_words=int(_number("FAMILIAR_ENERGY_MIN_WORDS", MIN_WORDS, -1, 10_000)),
                  max_usd_hour=_number("FAMILIAR_ENERGY_MAX_USD_HOUR", MAX_USD_HOUR, 0, 10),
                  within_s=_number("FAMILIAR_ENERGY_WITHIN", WITHIN_S, 0, 120))


# --- the window and its signals ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Window:
    """What one reading reads: the final lines whose `audio_end` falls in (start, end], and the measured signals."""

    start: float
    end: float
    lines: tuple[tuple[float, float, str], ...]
    signals: dict[str, Any] = field(default_factory=dict)

    @property
    def words(self) -> int:
        return sum(len(text.split()) for _s, _e, text in self.lines)

    def transcript(self) -> str:
        return "\n".join(f"[{clock(s)}] {text.strip()}" for s, _e, text in self.lines if text.strip())


def text_signals(lines: tuple[tuple[float, float, str], ...] | list, span: float) -> dict[str, Any]:
    """What the transcript says of the room's pace: words a minute over the window, laughter and applause as
    speech-to-text marked them, questions asked, and the longest gap between one line's end and the next's start."""
    words = sum(len(t.split()) for _s, _e, t in lines)
    gaps = [b[0] - a[1] for a, b in zip(lines, lines[1:], strict=False)]
    text = " ".join(t for _s, _e, t in lines)
    return {"words": words, "wpm": round(words * 60 / span) if span > 0 else 0,
            "laughter": len(LAUGH.findall(text)), "applause": len(APPLAUSE.findall(text)),
            "questions": text.count("?"), "longest_gap_s": round(max(gaps, default=0.0), 1)}


def audio_signals(pcm: bytes, rate: int) -> dict[str, Any]:
    """Loudness of the window's stored audio, in 50 ms frames: the median level of the frames 10 dB or more above
    the window's floor (its 10th percentile), the share of frames that loud (`sounding`), and the spread between the
    90th and 10th percentiles (`range_db`). Levels are dBFS. Empty for no audio."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % BYTES_PER_SAMPLE])
    if sys.byteorder == "big":
        samples.byteswap()
    frame = max(1, int(rate * FRAME_S))
    levels = []
    for i in range(0, len(samples) - frame + 1, frame):
        part = samples[i:i + frame:STRIDE]
        power = sum(map(operator.mul, part, part)) / len(part)
        levels.append(10 * math.log10(power / 32768 ** 2) if power > 0 else FLOOR_DB)
    if not levels:
        return {}
    ordered = sorted(levels)
    floor = ordered[len(ordered) // 10]
    top = ordered[min(len(ordered) - 1, len(ordered) * 9 // 10)]
    loud = [x for x in levels if x >= floor + 10]
    return {"loudness_db": round(statistics.median(loud or levels), 1), "floor_db": round(floor, 1),
            "range_db": round(top - floor, 1), "sounding": round(len(loud) / len(levels), 2)}


def signals_text(signals: dict[str, Any]) -> str:
    """The signals as the readers see them, one per line, plain words; what was not measured is left out."""
    s = signals
    out = []
    if "wpm" in s:
        out.append(f"- pace: {s['wpm']} words a minute ({s.get('words', 0)} words)")
    if s.get("loudness_db") is not None:
        rel = s.get("vs_usual_db")
        usual = "" if rel is None else f", {abs(rel):.0f} dB {'above' if rel >= 0 else 'below'} this session's usual"
        out.append(f"- loudness: {s['loudness_db']:.0f} dBFS{usual}")
    if s.get("sounding") is not None:
        out.append(f"- sound well above the room's floor: {round(100 * s['sounding'])}% of the time")
    if s.get("range_db") is not None:
        out.append(f"- loudness range: {s['range_db']:.0f} dB")
    for key, words in (("laughter", "laughter marked by speech-to-text"), ("applause", "applause or cheering marked"),
                       ("questions", "questions asked")):
        if key in s:
            out.append(f"- {words}: {s[key]}")
    if "longest_gap_s" in s:
        out.append(f"- longest silence between lines: {s['longest_gap_s']:.0f} s")
    return "\n".join(out)


# --- readers ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Read:
    """One reader's answer: a raw level from 1 to 10 (a fraction for Jev's score) and a word, or why there is none."""

    by: str
    ok: bool
    level: float | None = None
    word: str | None = None
    usd: float = 0.0
    latency_s: float = 0.0
    usage: dict = field(default_factory=dict)
    reason: str | None = None       # why not ok: unreadable, network, late, overloaded, ai_out, refusal, error, ...
    text: str = ""                  # the model's reply (a model reader), at most 2,000 characters

    def row(self) -> dict[str, Any]:
        out = {"by": self.by, "ok": self.ok, "level": self.level, "word": self.word, "usd": round(self.usd, 6),
               "latency_s": round(self.latency_s, 2)}
        if self.usage:
            out["usage"] = self.usage
        if self.reason:
            out["reason"] = self.reason
        if self.text:
            out["text"] = self.text[:2000]
        return out


class Reader(Protocol):
    by: str

    def read(self, window: Window, *, agent: str = "", event: str = "") -> Read: ...

    def set_out(self, out: bool) -> None: ...


def prompt(window: Window, event: str = "") -> str:
    """The one user turn a model reader gets. No system prompt: this is a sensor, not the agent's voice."""
    where = f" at {event}" if event else ""
    words = "\n".join(f"- {w}: {d}" for w, d in WORDS.items())
    ladder = "\n".join(f"{2 * i + 1}-{2 * i + 2} {step}: {d}" for i, (step, d) in enumerate(LADDER.items()))
    return (
        f"You read the energy of a room. A microphone{where} hears a conversation or a talk, and speech-to-text "
        "writes it down: words may be misheard, and speakers are not labelled. Below are the last minutes it wrote, "
        "and signals measured from the same minutes of audio.\n\n"
        f"<transcript>\n{window.transcript()}\n</transcript>\n\n<signals>\n{signals_text(window.signals)}\n"
        "</signals>\n\n"
        "Rate the energy of the room, its pace, volume, laughter and excitement, not how interesting the subject "
        f"is, from 1 to 10:\n{ladder}\n\nand name its kind with one of these words:\n{words}\n\n"
        'Answer with one JSON object and nothing else: {"level": <a whole number from 1 to 10>, "word": "<one of '
        'the words>"}')


def parse(text: str) -> tuple[float, str] | None:
    """The level and word of a model's reply: the first JSON object holding both, the level a whole number from 1 to
    10 and the word one of WORDS (case aside). None when it cannot be read."""
    for m in re.finditer(r"\{[^{}]*\}", text or ""):
        try:
            data = json.loads(m.group(0))
        except ValueError:
            continue
        level, word = data.get("level"), data.get("word")
        if isinstance(level, str) and level.strip().isdigit():
            level = int(level.strip())
        if isinstance(level, bool) or not isinstance(level, (int, float)) or not math.isfinite(level):
            continue
        if not isinstance(word, str) or word.strip().lower() not in WORDS:
            continue
        if LEVELS[0] <= level <= LEVELS[1] and float(level).is_integer():
            return float(level), word.strip().lower()
    return None


def request(model: str, window: Window, event: str = "") -> dict:
    """The Messages request of a model reading: low effort, no thinking, a structured JSON answer."""
    schema = {"type": "object", "additionalProperties": False, "required": ["level", "word"],
              "properties": {"level": {"type": "integer", "enum": list(range(LEVELS[0], LEVELS[1] + 1))},
                             "word": {"type": "string", "enum": list(WORDS)}}}
    return {"model": model, "max_tokens": 256, "thinking": {"type": "disabled"},
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt(window, event)}]}]}


class ModelReader:
    """A Claude model through Hearth's client (Familiar's key), as the listener calls it. No overload is waited out:
    the next reading is minutes away."""

    def __init__(self, model: str, within: float = WITHIN_S, backend: Any = None):
        self.by = model
        self.within = within
        self._backend = backend
        self._lock = threading.Lock()
        self._out = False

    def _get(self):
        with self._lock:
            if self._backend is None:
                from familiar import listener as flistener  # the Messages client and its pricing live there
                self._backend = flistener.LiveBackend(flistener._client(), self.by, retry=False)
                self._backend.set_out(self._out)        # a backend made after he went off the record knows it
            return self._backend

    def set_out(self, out: bool) -> None:
        with self._lock:
            self._out = out
            if self._backend is not None:
                self._backend.set_out(out)

    def read(self, window: Window, *, agent: str = "", event: str = "") -> Read:
        began = time.monotonic()
        try:
            from familiar import listener as flistener
            backend = self._get()
            if self._out:
                return Read(self.by, False, reason="ai_out", latency_s=time.monotonic() - began)
            body = request(self.by, window, event)
            answer = backend.call(body, within=self.within)
            usage = dict(answer.usage or {})
            usd = flistener.est_usd(self.by, usage) if usage else 0.0
        except Exception as exc:                           # a reading never takes the session down
            return Read(self.by, False, reason=f"error: {exc!r}"[:200], latency_s=time.monotonic() - began)
        latency = time.monotonic() - began
        if not answer.ok:
            reason = (answer.reason or "error").split(":")[0]
            return Read(self.by, False, usd=usd, latency_s=latency, usage=usage, reason=reason, text=answer.text)
        if answer.stop == "refusal":
            return Read(self.by, False, usd=usd, latency_s=latency, usage=usage, reason="refusal", text=answer.text)
        got = parse(answer.text)
        if got is None:
            return Read(self.by, False, usd=usd, latency_s=latency, usage=usage, reason="unreadable", text=answer.text)
        return Read(self.by, True, got[0], got[1], usd, latency, usage, text=answer.text)


def jev_state(window: Window, event: str = "") -> dict:
    where = f" at {event}" if event else ""
    return {"setting": (f"A conversation or a talk{where}, heard through one microphone and written down by "
                        "speech-to-text: words may be misheard and speakers are not labelled. `signals` were measured "
                        "from the same minutes of audio."),
            "transcript": window.transcript(), "signals": signals_text(window.signals)}


def jev_questions() -> dict:
    """The two questions, a fresh dict each call, both choices among `options`: the level's step on the ladder (its
    probabilities give the level) and the word."""
    return {
        "level": {"options": dict(LADDER),
                  "question": ("How much energy does the room have in `transcript`, with `signals`? Energy is "
                               "pace, volume, laughter, voices overlapping and excitement, not how interesting the "
                               "subject is.")},
        "word": {"options": dict(WORDS),
                 "question": "Which word best names the kind of energy in `transcript`, with `signals`?"},
    }


def jev_level(answer: Any, steps: int = len(LADDER)) -> float:
    """Jev's answer on the ladder as a level from 1 to 10: the expected step from its `probabilities` by step name,
    else its `choice` as a step. Raises ValueError when neither can be read."""
    if not isinstance(answer, dict):
        raise ValueError("the level answer is not an object")
    probs = answer.get("probabilities")
    expected = None
    if isinstance(probs, dict) and probs:
        keys = {k: i for i, k in enumerate(LADDER)}
        pairs = [(keys[str(k)], float(p)) for k, p in probs.items()
                 if str(k) in keys and isinstance(p, (int, float)) and not isinstance(p, bool)
                 and math.isfinite(p) and p >= 0]
        total = sum(p for _i, p in pairs)
        expected = sum(i * p for i, p in pairs) / total if pairs and total > 0 else None
    if expected is None and answer.get("choice") in LADDER:
        expected = float(list(LADDER).index(answer["choice"]))
    if expected is None:
        raise ValueError(f"the level answer has no probabilities or choice: {answer!r}"[:200])
    if not math.isfinite(expected):
        raise ValueError("the level answer is not a finite number")
    return round(1 + 9 * expected / (steps - 1), 2)


def jev_word(answer: Any) -> str:
    if not isinstance(answer, dict):
        raise ValueError("the word answer is not an object")
    choice = answer.get("choice")
    if isinstance(choice, str) and choice in WORDS:
        return choice
    probs = answer.get("probabilities")
    if isinstance(probs, dict):
        known = {k: p for k, p in probs.items() if k in WORDS and isinstance(p, (int, float))}
        if known:
            return max(known, key=known.get)
    raise ValueError(f"the word answer names no word: {answer!r}"[:200])


class JevReader:
    """Jev, through its client (`familiar.jev`): its `ask(state, questions, within)` makes the one bounded call and
    never raises."""

    def __init__(self, jev: Any, within: float = 2.0):
        self.jev = jev
        self.within = within
        self.by = JEV
        self._out = False

    def set_out(self, out: bool) -> None:
        self._out = out
        setter = getattr(self.jev, "set_out", None)
        if setter is not None:
            setter(out)

    def read(self, window: Window, *, agent: str = "", event: str = "") -> Read:
        began = time.monotonic()
        if self._out:
            return Read(self.by, False, reason="ai_out")
        try:
            asked = self.jev.ask(jev_state(window, event), jev_questions(), within=self.within)
        except Exception as exc:                           # the driver should never raise; a reading never does
            return Read(self.by, False, reason=f"error: {exc!r}"[:200], latency_s=time.monotonic() - began)
        by = getattr(asked, "model", None) or self.by
        usd = float(getattr(asked, "usd", 0.0) or 0.0)
        latency = float(getattr(asked, "latency_s", 0.0) or (time.monotonic() - began))
        usage = dict(getattr(asked, "usage", None) or {})
        if not getattr(asked, "ok", False):
            return Read(by, False, usd=usd, latency_s=latency, usage=usage,
                        reason=getattr(asked, "reason", None) or "error")
        answers = getattr(asked, "answers", None) or {}
        try:
            level, word = jev_level(answers.get("level")), jev_word(answers.get("word"))
        except ValueError as exc:
            return Read(by, False, usd=usd, latency_s=latency, usage=usage, reason="unreadable",
                        text=str(exc)[:2000])
        return Read(by, True, level, word, usd, latency, usage, text=json.dumps(answers)[:2000])


class FakeReader:
    """`serve --energy fake`: no network. The level is the window's words a minute over 20 (at least 1, at most 10)
    and the word follows the level, so a check can predict every reading."""

    def __init__(self, by: str = "fake"):
        self.by = by

    def set_out(self, out: bool) -> None:
        pass

    def read(self, window: Window, *, agent: str = "", event: str = "") -> Read:
        wpm = int(window.signals.get("wpm") or 0)
        level = float(min(LEVELS[1], max(LEVELS[0], round(wpm / 20))))
        word = list(WORDS)[min(len(WORDS) - 1, int(level - 1) * len(WORDS) // 10)]
        return Read(self.by, True, level, word, 0.0, 0.0, {})


def jev_driver() -> Any | None:
    """Jev's client when it is included, switched on (FAMILIAR_JEV) and keyed, and it has `ask`; else None (always,
    in this release: `familiar.jev.make` returns None)."""
    try:
        from familiar import jev as fjev  # not on main until the W13 Jev branch lands
    except ImportError:
        return None
    try:
        driver = fjev.make()
    except Exception as exc:
        log("jev_off", error=repr(exc)[:200])
        return None
    return driver if driver is not None and callable(getattr(driver, "ask", None)) else None


def readers(mode: str, cfg: Config) -> tuple[Reader | None, Reader | None]:
    """The reader that shows and the one that shadows (or None) for `serve --energy <mode>`."""
    if mode == "off":
        return None, None
    if mode == "fake":
        return FakeReader(), None
    driver = jev_driver()
    jev = JevReader(driver) if driver is not None else None
    model = ModelReader(cfg.by if cfg.by != JEV else MODEL, cfg.within_s)
    if cfg.by == JEV:
        if jev is None:
            log("jev_unavailable", fallback=model.by)
            return model, None
        return jev, model if cfg.shadow else None
    return model, jev if cfg.shadow else None


# --- his scale --------------------------------------------------------------------------------------------------

class Scale:
    """His answers to readings, kept per realm across sessions (`<realm>/energy/scale.jsonl`), and the offset they
    set for one reader: the mean, over the newest SCALE_N readings he answered (his last answer to each), of what the
    reading implied (the level shown, one more for `more`, one less for `less`) less the reader's own level. Within
    OFFSET_MAX either way."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.rows: list[dict[str, Any]] = []
        if path.exists():                               # a line that cannot be read is passed over, never fatal
            for line in path.read_text(errors="replace").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    self.rows.append(row)

    @classmethod
    def for_realm(cls, realm: str, home: Path | None = None) -> "Scale":
        return cls(realm_root(realm, home) / ENERGY / SCALE_FILE)

    def offset(self, by: str) -> float:
        with self._lock:
            latest: dict[tuple[str, str], dict[str, Any]] = {}
            for r in self.rows:
                if r.get("by") == by and r.get("feedback") in FEEDBACK:
                    key = (str(r.get("session_id")), str(r.get("reading_id")))
                    latest.pop(key, None)
                    latest[key] = r                         # the newest answer to a reading counts, in its place
            implied = []
            for r in list(latest.values())[-SCALE_N:]:
                try:
                    implied.append(float(r["shown"]) + FEEDBACK[r["feedback"]] - float(r["raw"]))
                except (KeyError, TypeError, ValueError):
                    continue
        if not implied:
            return 0.0
        return round(min(OFFSET_MAX, max(-OFFSET_MAX, sum(implied) / len(implied))), 2)

    def shown(self, raw: float, by: str) -> tuple[int, float]:
        """The level to show for a raw one, and the offset used."""
        off = self.offset(by)
        return int(min(LEVELS[1], max(LEVELS[0], math.floor(raw + off + 0.5)))), off

    def answer(self, row: dict[str, Any]) -> None:
        """Keep one answer. Raises OSError when it cannot be written (nothing is kept then)."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            append_jsonl(self.path, row)
            self.rows.append(row)


# --- one session's meter ----------------------------------------------------------------------------------------

def wire(row: dict[str, Any]) -> dict[str, Any]:
    """The `energy` message for a shown reading's row."""
    keys = ("id", "level", "word", "by", "raw_level", "offset", "audio_end", "window_s", "emitted_at", "spend_usd")
    return {"type": ENERGY, **{k: row.get(k) for k in keys}}


@dataclass
class Backlog:
    """Whether stored audio is arriving faster than real time: a backlog the phone sends after a dropout, which is not
    the room now. Measured over `window_s` from the first frame after a gap (a dropout), so the minutes the phone was
    away never average the upload down to real time, and from its real start, so an upload is one from its first
    second, not once `window_s` of audio has come. Times are the caller's clock in seconds."""

    rate: int
    settle_s: float = 2.0                             # nothing stored for this long: the backlog is in
    window_s: float = 10.0                            # the rate is measured over this long
    gap_s: float = 2.0                                # no frame for this long: the measure starts again
    times: float = 1.5                                # faster than this many times real time is a backlog
    least_s: float = 1.0                              # a measure begun this recently counts as this long
    arrivals: deque = field(default_factory=deque)    # (time, samples stored); one older than window_s is the base

    def arrived(self, now: float, start: int, end: int) -> None:
        """Samples `start` to `end` were stored at `now`."""
        if self.arrivals and now - self.arrivals[-1][0] > self.gap_s:
            self.arrivals.clear()
        if not self.arrivals:
            self.arrivals.append((now, start))
        self.arrivals.append((now, end))
        self._prune(now)

    def catching_up(self, now: float) -> bool:
        self._prune(now)
        if len(self.arrivals) < 2 or self.arrivals[-1][0] <= now - self.settle_s:
            return False
        stored = (self.arrivals[-1][1] - self.arrivals[0][1]) / self.rate
        return stored > self.times * max(self.least_s, now - self.arrivals[0][0])

    def _prune(self, now: float) -> None:
        while len(self.arrivals) > 1 and self.arrivals[1][0] <= now - self.window_s:
            self.arrivals.popleft()


@dataclass
class Meter:
    """One session's readings: when one is due, what it reads, who reads it, and his scale. The server owns ids,
    messages and files; the meter decides and reads."""

    reader: Reader
    shadow: Reader | None
    scale: Scale
    cfg: Config
    rate: int
    audio: Path                                       # the session's audio.pcm
    event: str = ""
    lines: deque = field(default_factory=deque)       # final lines (audio_start, audio_end, text), the window's span
    line_ids: deque = field(default_factory=deque)    # each line's transcript id, beside it (None when it has none)
    last_end: float = 0.0                             # audio_end at the last reading begun
    loudness: list = field(default_factory=list)      # each reading's loudness, for "this session's usual"
    spent: list = field(default_factory=list)         # (monotonic time, usd) of every reading, shadow included
    usd: float = 0.0                                  # the session's readings, shadow included
    ceiling_logged: float = -1.0
    out: threading.Event = field(default_factory=threading.Event)   # off the record: no reader is asked
    spend_lock: threading.Lock = field(default_factory=threading.Lock)

    def charge(self, usd: float, at: float | None = None) -> None:
        """A reader's cost, counted against the hour's ceiling (a late shadow's too, from its own thread)."""
        if usd:
            with self.spend_lock:
                self.spent.append((time.monotonic() if at is None else at, usd))
                self.usd += usd

    def heard(self, start: float, end: float, text: str, line_id: str | None = None) -> None:
        if not text.strip():
            return
        at = len(self.lines)                          # in order of their audio: a line given back (w14 Day) comes late
        while at > 0 and self.lines[at - 1][0] > float(start):
            at -= 1
        self.lines.insert(at, (float(start), float(end), text))
        self.line_ids.insert(at, line_id)
        newest = max(float(end), self.lines[-1][1])
        while self.lines and self.lines[0][1] <= newest - self.cfg.window_s:
            self.lines.popleft()
            self.line_ids.popleft()

    def forget(self, ids: list[str]) -> None:
        """Lines found afterwards to be his words to the app (w12), by transcript id: out of every later window."""
        gone = set(ids)
        kept = [(i, x) for i, x in zip(self.line_ids, self.lines, strict=True) if i is None or i not in gone]
        self.line_ids = deque(i for i, _x in kept)
        self.lines = deque(x for _i, x in kept)

    def resume(self, rows: list[dict[str, Any]], transcript: list[dict[str, Any]]) -> None:
        """A revived session: its readings so far (what they cost in the last hour still counts against the
        ceiling) and its transcript's tail."""
        wall, mono = time.time(), time.monotonic()
        for r in rows:
            self.last_end = max(self.last_end, float(r.get("audio_end") or 0.0))
            usd = float(r.get("usd") or 0.0)
            self.usd += usd
            try:
                age = wall - datetime.fromisoformat(str(r.get("at"))).timestamp()
            except ValueError:
                age = 0.0                                  # when unknown, counted as just now
            if usd and age < 3600:
                self.spent.append((mono - max(0.0, age), usd))
            if (r.get("signals") or {}).get("loudness_db") is not None:
                self.loudness.append(float(r["signals"]["loudness_db"]))
        for t in transcript:
            if t.get("final", True):
                self.heard(float(t.get("audio_start") or 0), float(t.get("audio_end") or 0), str(t.get("text") or ""),
                           t.get("id"))

    def over_ceiling(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self.spend_lock:
            spent = sum(usd for at, usd in self.spent if at > now - 3600)
        if spent >= self.cfg.max_usd_hour:
            if now - self.ceiling_logged > 600:
                self.ceiling_logged = now
                log("ceiling", spent_usd=round(spent, 6), max_usd_hour=self.cfg.max_usd_hour)
            return True
        return False

    def due(self, now: float | None = None, take: bool = True) -> Window | None:
        """The window to read now, or None: under `every_s` of audio since the last reading, too few words, or past
        the hour's spend. A window returned counts as begun unless `take` is false (`begin` then marks it)."""
        if not self.lines:
            return None
        end = self.lines[-1][1]
        if end - self.last_end < self.cfg.every_s:
            return None
        lines = tuple(x for x in self.lines if x[1] > end - self.cfg.window_s)
        if sum(len(t.split()) for _s, _e, t in lines) < self.cfg.min_words or self.over_ceiling(now):
            return None
        if take:
            self.last_end = end
        return Window(max(0.0, end - self.cfg.window_s), end, lines)

    def begin(self, window: Window) -> None:
        self.last_end = max(self.last_end, window.end)

    def measure(self, window: Window) -> Window:
        """The window with its signals: the transcript's and the stored audio's (blocking: reads the file)."""
        signals = text_signals(window.lines, window.end - window.start)
        try:
            first = int(window.start * self.rate) * BYTES_PER_SAMPLE
            last = int(window.end * self.rate) * BYTES_PER_SAMPLE
            with open(self.audio, "rb") as f:
                f.seek(first)
                pcm = f.read(max(0, last - first))
            sound = audio_signals(pcm, self.rate)
        except OSError:
            sound = {}
        if sound.get("loudness_db") is not None and sound["sounding"] > 0:
            if self.loudness:
                sound["vs_usual_db"] = round(sound["loudness_db"] - statistics.median(self.loudness), 1)
            self.loudness.append(sound["loudness_db"])
        return replace(window, signals={**signals, **sound})

    def set_out(self, out: bool) -> None:
        self.out.set() if out else self.out.clear()
        for r in (self.reader, self.shadow):
            if r is not None:
                r.set_out(out)

    def read(self, window: Window, agent: str = "") -> dict[str, Any]:
        """Measure and read one window (blocking): the row for energy.jsonl, without the server's fields (id, times,
        whether it showed). The shadow, when there is one, is asked in parallel and only logged. Off the record by
        the time the audio is measured, no reader is asked."""
        window = self.measure(window)
        row: dict[str, Any] = {"ok": False, "by": self.reader.by, "reader": self.reader.by,
                               "audio_start": round(window.start, 3), "audio_end": round(window.end, 3),
                               "window_s": round(window.end - window.start, 1), "signals": window.signals}
        if self.out.is_set():
            return {**row, "reason": "ai_out", "usd": 0.0, "spend_usd": round(self.usd, 6)}
        box: dict[str, Any] = {}
        lock = threading.Lock()
        worker = None
        if self.shadow is not None:
            shadow = self.shadow

            def ask_shadow() -> None:
                got = shadow.read(window, agent=agent, event=self.event)
                with lock:
                    box["shadow"] = got
                    late = box.get("late", False)
                if late:                                   # its row is written; its cost still counts
                    self.charge(got.usd)
            worker = threading.Thread(target=ask_shadow, daemon=True)
            worker.start()
        main = self.reader.read(window, agent=agent, event=self.event)
        if worker is not None:
            worker.join(max(self.cfg.within_s, 2.0) + 5)
        with lock:
            shadow_got = box.get("shadow")
            box["late"] = shadow_got is None
        self.charge(main.usd)
        if shadow_got is not None:
            self.charge(shadow_got.usd)
        row.update(ok=main.ok, by=main.by, read=main.row())
        if main.ok and main.level is not None:
            level, off = self.scale.shown(main.level, self.reader.by)
            row.update(level=level, word=main.word, raw_level=main.level, offset=off)
        else:
            row["reason"] = main.reason
        if shadow_got is not None:
            row["shadow"] = shadow_got.row()
        elif self.shadow is not None:
            row["shadow"] = {"by": self.shadow.by, "ok": False, "reason": "late"}
        row["usd"] = round(main.usd + (shadow_got.usd if shadow_got is not None else 0.0), 6)
        row["spend_usd"] = round(self.usd, 6)
        return row
