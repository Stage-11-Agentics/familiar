"""(w22 T1) Talk detection: the room decides, the schedule hints (Atin's day-one notes, Dec 4).

On day one the programme's clock decided when a talk began and ended, and the room ran late: a START lapsed seconds
before its talk, a "Still in" card came 46 minutes early, one talk's START held through the next, talk mode with no
talk held for hours. Here the room says when a talk begins and ends, and the programme only says which talk it is.

What the room says, in three states: `talk` (one voice holds the floor), `qa` (a talk's question time) and `between`
(conversation: a break, a meal, the minutes between talks). Two kinds of evidence move it:

- **Cues**, from what speech-to-text writes (Atlas's final lines and the phone's own words): an introduction ("please
  welcome ..."), applause (as speech-to-text marks it), thanks that close a talk, an invitation to questions. A cue
  alone never changes the state.
- **Reads**: a small model (Haiku) reads the last 3 minutes of the room once a minute while the state is unsure
  (a cue waits for reads, or the reads disagree with the state), every 3 minutes otherwise, and says what the newest
  minute is (`talk`, `qa`, `conversation`, `unclear`). A read also names the cues it saw, so an introduction phrased
  in words no rule knows still counts.

Hysteresis: a start needs an introduction or applause, then `START_READS` talk reads after it; an end needs applause
or thanks, then `END_READS` conversation reads, or a new introduction (a talk of another speaker); `DRIFT_READS`
conversation reads in a row with no cue end a talk too, so a missed applause never holds talk mode forever. His own
tap (START, END) sets the state at once, and for `QUIET_S` after it the room offers and switches nothing.

*(T1-24)* A talk heard with no cue at all (no introduction or applause heard: one voice holds the floor) is begun on
reads alone, for the record only (the Captain's ruling, Dec 5, 1:25 PM, option (a)): `ALONE_READS` talk reads in a
row while the room says no talk and nothing waits, while a programme talk is on at his stage, begin it from the first
of those reads, named as that talk; it ends as a talk does (an end cue then `END_READS` conversation reads,
`DRIFT_READS` without one, the next talk begun, or his tap). Both are `record_only` events: records, pages and talk
cards follow them, and the session never offers, switches, holds or lapses anything on them. The room's own state
stays `between` throughout, so every rule above (a start on a cue, a reopen, the slot bound) runs as before.

A named speaker is matched to the programme's talks within `MATCH_S` of the cue: the schedule says which talk, never
when. *(T1-28)* An introduction by first name alone ("next up we have Wren") names the talk running then whose
speaker it is, when that name is no other talk's within `MATCH_S`; "then" is when the name was said, a read's too
(-28b), and the name is the introduction's own sentence's, never one past its end (-28c, `named_in`). The clock is
the session's stored audio (a line's `audio_end`), as the energy meter's is, so a check runs an hour of room in
seconds; each change also carries the wall time (the talk clock) its cue was heard at.

FAMILIAR_ROOM_TALK: `offer` (a card offers START when a talk begins, and "Still in" when it ends), `on` (the room
switches the mode itself, and its card shows END), `off` or unset (nothing; the programme's clock as before). It rides
on FAMILIAR_TALK_SIGNAL: with that off, this is off too.
"""
from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import math
import os
import re
import sys
import threading
import time
import unicodedata
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from familiar import programme as fprogramme
from familiar import talk_signal as ftalk_signal
from familiar.protocol import ROOM_TALK, now_local

SWITCH = "FAMILIAR_ROOM_TALK"
MODES = ("on", "offer", "off")
STATES = ("talk", "qa", "between")
BY = ("intro", "applause", "thanks", "read", "tap")   # what moved it: its cue, a run of reads, or his tap
NOW = ("talk", "qa", "conversation", "unclear")     # what a read says of the newest minute
TRIGGER = EVENT = ROOM_TALK                         # the read's `listener` trigger, and the event's kind

READ_S = 60.0           # seconds of session audio between reads while unsure
SURE_S = 180.0          # between reads while sure (the window's length: no minute goes unread)
WINDOW_S = 180.0        # a read reads the last 3 minutes, ending at the newest line
MIN_WORDS = 20          # a window with fewer words is not read (no request); it counts as unclear
START_READS = 2         # talk reads after a start cue (about 2 minutes)
END_READS = 3           # conversation reads after an end cue (about 3 minutes)
HELD_READS = 5          # after an end cue a read of talk followed soon (mid-talk applause, or the talk's last minutes)
RESUMED = "resumed"     # the `by` of a talk the room closed on a cue and reopened (it went on): the same talk
LATE_S = 900.0          # a talk begun this much after its slot (at most) may be reopened as much after the slot's end
DRIFT_READS = 10        # conversation reads in a row, no cue: the talk is over anyway (by `read`)
ALONE_READS = START_READS + 1   # (T1-24) talk reads in a row, no cue: a talk begun on reads alone (record only)
QA_READS = 2            # question-time reads in a row: the talk's Q&A (one after an invitation to questions)
MISS_READS = 2          # conversation reads after a start cue that drop it
AFTER_S = 30.0          # a read counts for a cue only when its window ends this long after the cue
PENDING_S = 420.0       # a cue waits this long for its reads, then is dropped
CUE_GAP_S = 30.0        # one cue of a kind per this span (the phone's words and Atlas's line say the same words)
NEXT_S = 300.0          # an introduction this soon after an end cue opens a new talk, whatever it names
QUIET_S = 600.0         # after his tap the room offers and switches nothing for 10 minutes
NO_TALK_S = 3600.0      # talk mode naming no talk is asked about after an hour of conversation
HEARING_S = 600.0       # the room holds a card or a "Still in" only while a read succeeded this recently
MATCH_S = 90 * 60.0     # a named speaker is matched to the programme's talks within 90 minutes of the cue
HOLD_S = 2 * 3600.0     # a room card's START holds this long (its `ends_at`); the room's next start lapses it
HOLD_CAP_S = 600.0      # a slot held while the room says a talk is on gets its card this long after it opens, when
#                         the room heard no talk begin since (`overdue`)
MAX_USD_HOUR = 0.10     # a session's reads stop for the rest of an hour once they cost this much in it
MODEL = "claude-haiku-5-5"
WITHIN_S = 15.0         # a read is closed after this many seconds
ID_PREFIX = "room-"     # a room card's `signal.talk`: `room-<n>`, never a programme id (the phone draws START on it
                        # from the card's own `ends_at`, however late the talk runs)


def log(event: str, **fields: Any) -> None:
    """One structured line on stderr."""
    print(json.dumps({"at": now_local(), "component": "room_talk", "event": event, **fields}), file=sys.stderr,
          flush=True)


def mode() -> str:
    """FAMILIAR_ROOM_TALK: `on`, `offer` or `off` (unset is off). Raises ValueError on anything else."""
    raw = (os.environ.get(SWITCH) or "").strip().lower()
    if not raw:
        return "off"
    if raw not in MODES:
        raise ValueError(f"{SWITCH} must be one of {', '.join(MODES)}, not {raw!r}")
    return raw


def check() -> str:
    """The mode, for `serve` at start (a bad value stops it there)."""
    return mode()


def on() -> bool:
    """Whether the room decides: FAMILIAR_ROOM_TALK `on` or `offer`, with FAMILIAR_TALK_SIGNAL on (its cards carry the
    talk signal's START and END). A bad value reads as off here; `serve` refused it at start."""
    try:
        return mode() != "off" and ftalk_signal.on()
    except ValueError:
        return False


def switches() -> bool:
    """Whether the room switches the mode itself (`on`), rather than offering it (`offer`)."""
    return on() and mode() == "on"


# --- cues: phrase rules over what speech-to-text wrote ------------------------------------------------------------

_INTRO = re.compile(
    r"\b(?:please (?:help me )?welcome|(?:please )?join me (?:in )?welcom\w*|let'?s (?:all )?welcome|"
    r"give (?:it up|a (?:big |warm |huge )?(?:hand|round of applause|welcome)) (?:for|to)|"
    r"put your hands together(?: for)?|welcome (?:to the stage|up)|"
    r"our (?:next|first|final|last|keynote|opening|closing) speaker(?: is)?|without further ado|"
    r"(?:i'?m|i am|we'?re|we are) (?:so |very |really )?(?:delighted|pleased|thrilled|excited|honou?red|happy|proud)"
    r" to (?:introduce|welcome|have)|"
    r"(?:it'?s|it is) (?:my|a|our) (?:great |real )?(?:pleasure|honou?r|privilege) to (?:introduce|welcome)|"
    r"i'?d (?:like|love) to (?:introduce|welcome)|(?:let me|allow me to) introduce)\b", re.I)
# (T1-29) Applause as speech-to-text marks it, with other words beside it too ("[laughter and applause]"), inside
# brackets or parentheses; a line of the word alone ("*Applause*" too); or the room asked for it ("a round of
# applause"). No asterisk or ♪ form: a closing marker would open a mark across the speech after it, and no such mark
# was written in two days. Never the word said in passing (day two: a hallway conversation about applause began a
# talk).
_CLAP = r"\b(?:applause|applauding|clapping|cheering|cheers)\b"
_APPLAUSE = re.compile(rf"\[[^\]\n]{{0,40}}?{_CLAP}|\([^)\n]{{0,40}}?{_CLAP}|"
                       r"^\W*(?:applause|applauding)\W*$|\bround of applause\b", re.I)
_THANKS = re.compile(
    r"\b(?:thank you (?:all|everyone|everybody|so much|very much)|thanks (?:everyone|everybody|all|so much)|"
    r"thank you for (?:listening|having me|your attention|coming)|that'?s (?:all|it) (?:i have|from me)|"
    r"i'?ll (?:stop|leave it|end) there|let'?s thank|please thank|(?:another|one more) round of applause)\b", re.I)
_QUESTIONS = re.compile(
    r"\b(?:any questions|(?:take|open (?:it|the floor|things) up (?:to|for)) (?:some |a few |your )?questions|"
    r"time for (?:a few |some |one or two |a couple of )?questions|questions from the (?:audience|floor|room)|"
    r"q ?(?:&|and) ?a)\b", re.I)
_NAME = re.compile(r"((?:[A-Z][\w'’.-]*)(?:\s+(?:(?:de|da|del|van|von|der|le|la|di|du|bin|al)\s+)?[A-Z][\w'’-]*){0,3})")
_SKIP = {"the", "our", "a", "an", "everyone", "everybody", "all", "you", "this", "that", "dr", "professor", "mr",
         "ms", "mrs", "doctor", "prof", "please", "i", "we", "and", "to", "for", "up", "on", "stage"}
_NOT_A_NAME = {"is", "was", "would", "has", "had", "needs", "comes", "can", "could", "might", "should", "shall",
               "does", "did", "who", "here", "now", "today", "tonight", "back", "coming", "going", "joining",
               "will", "may", "june", "april", "august", "grace", "hope", "joy", "faith", "rose", "dawn", "mark",
               "bill", "frank", "jack", "rich", "guy", "pat", "drew", "art", "ray", "sky", "summer", "chase", "max"}
#   (-31) in lowercase after an introduction's phrase, a verb there or a common word as well as a name: `named_in`
#   gives no first name for it (a capitalised one still counts), so a word never names a talk by chance
_NAME_ENDS = {"will", "is", "who", "has", "to", "from", "with", "joining", "coming", "here"}
#   (-31b) the words after which a lowercase first name `named_in` gives has plainly ended (else a stop must follow)


def cues(text: str) -> list[tuple[str, str]]:
    """The cues a line holds, each `(kind, speaker)`: `applause`, `thanks`, then `intro` with the name after the
    phrase when one is written capitalised (else ""), then `questions`; in that order, each kind once. The close comes
    before the introduction, so one line holding a talk's end and the next one's start opens the next."""
    out: list[tuple[str, str]] = []
    if _APPLAUSE.search(text):
        out.append(("applause", ""))
    if _THANKS.search(text):
        out.append(("thanks", ""))
    m = _INTRO.search(text)
    if m:
        out.append(("intro", speaker_after(text[m.end():])))
    if _QUESTIONS.search(text):
        out.append(("questions", ""))
    return out


def speaker_after(rest: str) -> str:
    """The first capitalised name in `rest` (the words after an introduction's phrase), at most four words, with
    honorifics and filler skipped; "" when there is none."""
    for m in _NAME.finditer(rest[:160]):
        words = [w for w in m.group(1).split() if w.strip(".").lower() not in _SKIP]
        if words and not (len(words) == 1 and words[0].lower().strip(".") in _SKIP):
            name = " ".join(words).strip(" .,'’")
            if len(name) >= 3:
                return name
    return ""


def named_in(words: str, speaker: str) -> str:
    """(-28c) The name an introduction gives in its own sentence, for `match`'s first-name fallback: after its phrase
    and before the sentence ends ("please welcome Wren. It's ..." gives Wren); "" when its name was found only past
    the end ("please welcome our panel. Will you take your seats?", Astra on b91e0d73). Words with no phrase (the name
    a read reported) give `speaker`. *(-31)* A sentence with no capitalised name gives its first word after the phrase
    ("our next speaker wren will be up" gives wren), but a verb or a common word there (`_NOT_A_NAME`) gives "", and
    so does one with any other word after it (-31b: "wren bell", "grant the app")."""
    m = _INTRO.search(words)
    if m is None:
        return speaker
    own = re.split(r"[.!?](?:\s|$)", words[m.end():])[0]
    if name := speaker_after(own):
        return name
    # (-31) No capitalised name: speech-to-text may write it in lowercase mid-sentence (Dec 6, the 11:30 talk). The
    # sentence's first word after the phrase, for the fallback only, never a verb or common word ("will be up").
    # (-31b) And only where the name plainly ends there: a stop or a word in `_NAME_ENDS` next ("wren will be up",
    # "wren, who"), never another word: "wren bell" is someone else's full name, "grant the app" a verb (Astra on
    # a6a6f64c, 1 and 2).
    toks = re.findall(r"[\w'’-]+|[,;:.!?]", words[m.end():])
    i = next((i for i, w in enumerate(toks) if w not in ",;:" and fold(w).strip() not in _SKIP), len(toks))
    if i == len(toks) or toks[i] in ".!?":
        return ""
    first, after = fold(toks[i]).strip(), toks[i + 1].lower() if i + 1 < len(toks) else ""
    return first if first not in _NOT_A_NAME and (after in (",", ";", ":", ".", "!", "?") or after in _NAME_ENDS) \
        else ""


def fold(text: str) -> str:
    """Lowercase words with accents gone, one space between, padded with a space either side."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    return " " + " ".join(re.findall(r"[a-z0-9]+", plain.replace("'", "").replace("’", ""))) + " "


def match(programme: fprogramme.Programme | None, text: str, at: dt.datetime,
          speaker: str = "") -> fprogramme.Session | None:
    """The talk of the programme a cue's words name: a talk on its card list (`talk_signal.is_talk`) within
    `MATCH_S` of `at` one of whose speakers the words name (the full name, the surname of 4 letters or more, a name
    the people file says sounds like it; the full name counts most), the nearest start winning a tie. None when no
    talk is named: the schedule says which talk, never when.

    *(T1-28)* With none named so, `speaker` (the name an introduction gave, never the rest of its line: "next up we
    have Wren") names the talk running at `at` that has a speaker of that first name, or of that one-word entry in
    the people file's list of what their name sounds like, when no other talk within `MATCH_S` has one: the name
    said picks the talk and its stage, never the stage he was last found at (Dec 5, the 11:30 talk). *(-28b)* Only
    when `speaker`, to the end of its sentence, is that one word alone: a longer name that begins with it ("Wren
    Bell") is someone else's, while "Wren. It" (a rule's name run on into the next sentence) is Wren."""
    if not programme:
        return None
    said = fold(text)
    alone = fold(re.split(r"[.!?](?:\s|$)", speaker)[0]) if speaker.strip() else ""   # (-28b) to its sentence's end:
    #                                                     "for Wren. It's ..." introduces Wren, a rule's name "Wren. It"
    best: tuple[int, float, fprogramme.Session] | None = None
    first: dict[str, fprogramme.Session] = {}       # (T1-28) the talks with a speaker `speaker` names by one word
    for s in programme.items:
        if not ftalk_signal.is_talk(s) or not s.speakers:
            continue
        if abs((s.starts_at - at).total_seconds()) > MATCH_S and not (s.starts_at <= at < s.until):
            continue
        score = 0
        for sp in s.speakers:
            names = [sp.name, *(programme.who[sp.slug].sounds_like if sp.slug in programme.who else ())]
            if alone:
                words = [fold(n).split() for n in names if n]
                forms = (words[0][:1] + [w[0] for w in words[1:] if len(w) == 1]) if words else []
                if any(len(w) >= 3 and f" {w} " == alone for w in forms):   # (-28b) that word alone: never
                    #                                       a word of a longer name ("Wren Bell" is not Wren Ito)
                    first[s.id] = s
            for i, name in enumerate(n for n in names if n):
                whole = fold(name)
                if len(whole.split()) >= 2 and whole in said:
                    score = max(score, 3)
                elif i == 0:
                    parts = whole.split()
                    if len(parts) >= 2 and len(parts[-1]) >= 4 and f" {parts[-1]} " in said:
                        score = max(score, 2)
        if score >= 2:
            near = abs((s.starts_at - at).total_seconds())
            if best is None or (score, -near) > (best[0], -best[1]):
                best = (score, near, s)
    if best is not None:
        return best[2]
    only = list(first.values())
    return only[0] if len(only) == 1 and only[0].on_at(at) else None


# --- a read: the model's word on the last minutes ----------------------------------------------------------------

@dataclass(frozen=True)
class Read:
    """One read of the room: what the newest minute is (`now`), and the cues it saw in the window."""

    t: float                            # the window's end, in seconds of session audio
    now: str = "unclear"
    introduced: str = ""                # the name of a speaker someone introduced, as speech-to-text wrote it
    applause: bool = False
    thanks: bool = False
    ok: bool = True
    by: str = MODEL
    usd: float = 0.0
    latency_s: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None
    text: str = ""                      # the model's reply, at most 2,000 characters
    words: int = 0                      # the words the window held

    def row(self, at: str) -> dict[str, Any]:
        """Its row of room_talk.jsonl and requests.jsonl: no words of the room, only what was said of it."""
        return {"at": at, "trigger": TRIGGER, "model": self.by, "ok": self.ok, "now": self.now,
                "introduced": bool(self.introduced), "applause": self.applause, "thanks": self.thanks,
                "t": round(self.t, 2), "words": self.words, "usd": round(self.usd, 6),
                "latency_s": round(self.latency_s, 3), "usage": self.usage, "reason": self.reason}


def at_from(value: Any) -> dt.datetime | None:
    """An event's ISO 8601 time, or None."""
    try:
        return dt.datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def prompt(lines: list[tuple[float, str]], t: float) -> str:
    """The one user turn of a read. No system prompt: a sensor, not the agent's voice. `lines`: (audio end, text) of
    the window, oldest first; `t` the window's end. Times are minutes and seconds before `t`."""
    shown = "\n".join(f"[-{_clock(t - end)}] {text}" for end, text in lines)
    return (
        "You tell what a room at a conference is doing. A microphone hears the room and speech-to-text writes it "
        "down: words may be misheard, speakers are not labelled, and applause may be marked in brackets. Below are "
        "the last 3 minutes it wrote, oldest first, each line with how long before now it ended.\n\n"
        f"<transcript>\n{shown}\n</transcript>\n\n"
        "Say what the room is doing in its newest minute (`now`):\n"
        "- talk: one person holds the floor, speaking to an audience (a talk, a keynote, a reading, a panel's "
        "speakers in turn)\n"
        "- qa: a talk's question time: people from the audience ask, and the speaker or the panel answers\n"
        "- conversation: people talking with each other, no one holding the floor (a break, a meal, a hallway, the "
        "minutes between talks)\n"
        "- unclear: too little to tell\n\n"
        "And, in the whole 3 minutes: `introduced`, the name of a speaker someone introduced to the audience to "
        "give a talk (\"please welcome ...\"), as speech-to-text wrote it, else \"\"; `applause`, whether the "
        "audience applauded; `thanks`, whether a speaker thanked the audience to close a talk.\n\n"
        'Answer with one JSON object and nothing else: {"now": "<talk, qa, conversation or unclear>", '
        '"introduced": "<a name or empty>", "applause": <true or false>, "thanks": <true or false>}')


def parse(text: str) -> dict[str, Any] | None:
    """A read's answer: the first JSON object with a `now` of NOW; the rest read leniently. None when unreadable."""
    for m in re.finditer(r"\{[^{}]*\}", text or ""):
        try:
            data = json.loads(m.group(0))
        except ValueError:
            continue
        now = data.get("now")
        if not isinstance(now, str) or now.strip().lower() not in NOW:
            continue
        intro = data.get("introduced")
        return {"now": now.strip().lower(), "introduced": intro.strip()[:80] if isinstance(intro, str) else "",
                "applause": data.get("applause") is True, "thanks": data.get("thanks") is True}
    return None


def request(model: str, lines: list[tuple[float, str]], t: float) -> dict[str, Any]:
    """The Messages request of a read: low effort, no thinking, a structured JSON answer."""
    schema = {"type": "object", "additionalProperties": False,
              "required": ["now", "introduced", "applause", "thanks"],
              "properties": {"now": {"type": "string", "enum": list(NOW)}, "introduced": {"type": "string"},
                             "applause": {"type": "boolean"}, "thanks": {"type": "boolean"}}}
    return {"model": model, "max_tokens": 200, "thinking": {"type": "disabled"},
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt(lines, t)}]}]}


class ModelReader:
    """Haiku through Hearth's client (Familiar's key), as the energy meter calls it. Blocking (the server runs it off
    its loop) and never raising. No overload is waited out: the next read is a minute away."""

    def __init__(self, model: str = MODEL, within: float = WITHIN_S, backend: Any = None):
        self.by = model
        self.within = within
        self._backend = backend
        self._lock = threading.Lock()
        self._out = False

    def _get(self) -> Any:
        with self._lock:
            if self._backend is None:
                from familiar import listener as flistener  # the Messages client and its pricing live there
                self._backend = flistener.LiveBackend(flistener._client(), self.by, retry=False)
                self._backend.set_out(self._out)
            return self._backend

    def set_out(self, out: bool) -> None:
        with self._lock:
            self._out = out
            if self._backend is not None:
                self._backend.set_out(out)

    def read(self, lines: list[tuple[float, str]], t: float) -> Read:
        began = time.monotonic()
        words = sum(len(x.split()) for _, x in lines)
        usd, usage = 0.0, {}
        try:
            from familiar import listener as flistener
            backend = self._get()
            if self._out:
                return Read(t, ok=False, by=self.by, reason="ai_out", words=words)
            answer = backend.call(request(self.by, lines, t), within=self.within)
            usage = dict(answer.usage or {})
            usd = flistener.est_usd(self.by, usage) if usage else 0.0
        except Exception as exc:                           # a read never takes the session down
            return Read(t, ok=False, by=self.by, reason=f"error: {exc!r}"[:200], words=words,
                        latency_s=time.monotonic() - began)
        latency = time.monotonic() - began
        common = {"by": self.by, "usd": usd, "latency_s": latency, "usage": usage, "text": (answer.text or "")[:2000],
                  "words": words}
        if not answer.ok:
            return Read(t, ok=False, reason=(answer.reason or "error").split(":")[0], **common)
        if answer.stop == "refusal":
            return Read(t, ok=False, reason="refusal", **common)
        got = parse(answer.text)
        if got is None:
            return Read(t, ok=False, reason="unreadable", **common)
        return Read(t, **got, **common)


class FakeReader:
    """No network (`serve --listener fake`): `qa` when the newest minute asks two questions or more, `conversation`
    when its lines are short, else `talk`."""

    by = "fake"

    def set_out(self, out: bool) -> None:
        pass

    def read(self, lines: list[tuple[float, str]], t: float) -> Read:
        newest = [x for end, x in lines if end > t - 60.0]
        words = sum(len(x.split()) for _, x in lines)
        if not newest:
            return Read(t, by=self.by, words=words)
        asks = sum(x.count("?") for x in newest)
        mean = sum(len(x.split()) for x in newest) / len(newest)
        now = "qa" if asks >= 2 else "conversation" if mean < 8 else "talk"
        text = " ".join(x for _, x in lines)
        intro = next((c for c in cues(text) if c[0] == "intro"), None)
        return Read(t, now=now, introduced=intro[1] if intro else "", applause=bool(_APPLAUSE.search(text)),
                    thanks=bool(_THANKS.search(text)), by=self.by, words=words)


def reader(listener_mode: str) -> ModelReader | FakeReader | None:
    """The reader `serve` gives every session: Haiku with the live listener, the fake with the fake one, else None
    (cues alone never change the state, so the room then says nothing)."""
    return ModelReader() if listener_mode == "live" else FakeReader() if listener_mode == "fake" else None


# --- the room: the state and its hysteresis -----------------------------------------------------------------------

@dataclass(frozen=True)
class Cue:
    kind: str                           # intro, applause, thanks, questions
    t: float                            # seconds of session audio (the line's end)
    at: dt.datetime                     # when it was heard, on the talk clock
    speaker: str = ""                   # an introduction's name, as written
    talk: str | None = None             # the programme talk the introduction names
    title: str = ""                     # that talk as a card names it
    words: str = ""                     # what it was matched on (matched again at its start when nothing was then)
    heard_in: str = ""                  # what the room said when it was heard (talk, qa, between)
    held: bool = False                  # an end cue a read of talk followed under AFTER_S: it ends on HELD_READS
    first_t: float | None = None        # an end cue's first conversation read: it waits PENDING_S from there


@dataclass(frozen=True)
class Closed:
    """A talk the room closed on its applause or thanks, kept for `PENDING_S` after: reads of a talk soon after
    (mid-talk applause, then the room turned to itself for a few minutes) reopen it as it was (`RESUMED`)."""
    decided_t: float                    # the read that closed it
    closed_at: dt.datetime | None       # its end cue, on the talk clock (the close's own `at`)
    since_t: float | None
    since: dt.datetime | None
    begun_by: str | None
    speaker: str
    talk: str | None
    title: str
    reads: int = 0                      # reads of a talk since the close
    by: str = "applause"                # the end cue it was closed on (applause or thanks)


@dataclass(frozen=True)
class Change:
    """The room's word moved: the `room_talk` event, and what the session does about it."""

    state: str
    t: float
    at: dt.datetime
    by: str
    was: str
    speaker: str = ""
    talk: str | None = None             # the programme talk it is, when known
    title: str = ""                     # its name on a card ("" when nothing names it)
    decided_t: float | None = None      # an end on a cue: the read that closed it (`on` waits from there)
    decided_at: dt.datetime | None = None   # that read on the talk clock, when reads of a talk may reopen it
    seq: int = 0                        # made by the Room in this order (`Room.take`); 0: not the Room's
    bound: bool = False                 # an end from the programme's clock (`Room.bound`), not heard
    record_only: bool = False           # recorded, never offered: an end the next talk's start confirmed (`begin`),
    #                                     or a closed talk's reopen an introduction cancelled (`cue`)
    taps: int = 0                       # (the session's) his taps it had taken when the room made this: one since,
    #                                     and it is recorded but never offered (`Live.room_act`)
    until: dt.datetime | None = None    # (D3) a talk begun on reads alone naming none: its end by the programme, as
    #                                     it began (a correction to the programme or a revive never moves it)

    def event(self) -> dict[str, Any]:
        """The `room_talk` event's fields."""
        out: dict[str, Any] = {"state": self.state, "at": self.at.isoformat(timespec="seconds"), "by": self.by}
        if self.speaker:
            out["speaker"] = self.speaker
        if self.talk:
            out["talk"] = self.talk
        if self.decided_at is not None:
            out["decided_at"] = self.decided_at.isoformat(timespec="seconds")
        if self.bound:
            out["bound"] = True
        if self.record_only:                              # kept, so a revive acts on it no more than live did
            out["record_only"] = True                     # (Astra on 97821f90, item 3)
        if self.until is not None:
            out["until"] = self.until.isoformat(timespec="seconds")
        return out


@dataclass
class Room:
    """What the room says, moved by cues and reads (`heard`, `read`) and his taps (`tap`). Pure: no files, no clock
    of its own; the server feeds it and acts on the `Change`s it returns."""

    state: str = "between"
    since_t: float | None = None        # when the state began, in seconds of session audio
    since: dt.datetime | None = None    # and on the talk clock; None: nothing heard yet
    by: str | None = None
    begun_by: str | None = None         # what began the talk it says is on (its Q&A keeps it): a cue, reads or his tap
    speaker: str = ""
    talk: str | None = None
    title: str = ""
    start: Cue | None = None            # a start cue waiting for talk reads
    start_reads: int = 0
    start_misses: int = 0
    end: Cue | None = None              # an end cue waiting for conversation reads
    last_end: Cue | None = None         # that end cue, kept past its wait until a read of the talk outlives it
    start_end: Cue | None = None        # `last_end` when an introduction in a talk opened the next one
    closed: Closed | None = None        # the talk the room closed on a cue, while reads of a talk may reopen it
    reopened: str | None = None         # the talk it says is on was reopened (`resumed`): the end cue that closed it
    aside: Cue | None = None            # the newest introduction taken as part of the talk (a read's end cue may
    #                                     show it was the next talk's)
    end_reads: int = 0
    drift: int = 0                      # conversation reads in a row in a talk, no end cue
    drift_from: tuple[float, dt.datetime] | None = None
    qa_reads: int = 0
    asked_t: float | None = None        # an invitation to questions
    end_cue_t: float | None = None      # the newest applause or thanks heard in a talk
    tapped_t: float | None = None       # his newest tap
    next_read_t: float = READ_S
    read_ok_t: float | None = None      # the newest read that answered
    talk_read_t: float | None = None    # the newest read of a talk or of question time
    talking_since: float | None = None  # the newest unbroken run of conversation reads began here
    last_cue: dict[str, float] = field(default_factory=dict)
    lines: deque = field(default_factory=lambda: deque(maxlen=400))   # (end, text), the room's final lines
    anchor: tuple[float, dt.datetime] | None = None   # the newest line's session time and talk-clock time
    made: int = 0                       # changes made so far (each `Change.seq`)
    written: int = 0                    # the newest change the session recorded (`take`)
    bounded: bool = False               # between since the slot bound's end (`bound`), nothing begun since
    bound_end_t: float | None = None    # the newest applause or thanks heard since: the bound talk's real end
    named: str | None = None            # the newest programme talk the room or his tap named: its stage is his
    # (T1-24) a talk begun on reads alone, for the record only, while the room's own state stays `between`
    alone_reads: int = 0                # talk reads in a row toward one (no cue waiting, a programme talk on)
    alone_from: tuple[float, dt.datetime, str] | None = None   # the first of them (its newest minute) and its talk
    alone: str | None = None            # the programme talk one names, while it is on ("": one naming none, D3)
    alone_end: Cue | None = None        # the first applause or thanks heard in it, kept as a talk's end cue is
    alone_end_reads: int = 0            # conversation reads since that cue (`AFTER_S` after it)
    alone_drift: int = 0                # conversation reads in a row in it, with no cue
    alone_drift_from: tuple[float, dt.datetime] | None = None
    alone_began: dt.datetime | None = None   # (-25) when it began (its event's `at`): how late, for its slot's end
    alone_until: dt.datetime | None = None   # (D3) one naming none: its end by the programme, fixed as it began

    # -- what the server asks --

    def take(self, change: Change) -> bool:
        """Whether the session records `change`: not when one the Room made after it is recorded already (the room
        moved past it while it waited for the worker: a line's cue or the slot bound queued during a read, then his
        tap or the read's own change; Astra on 9c4c0baa, item 1). A change the Room did not make is always taken."""
        if change.seq == 0:
            return True
        if change.seq < self.written:
            return False
        self.written = change.seq
        return True

    def quiet(self, t: float) -> bool:
        """Whether his tap was under `QUIET_S` ago: the room offers and switches nothing."""
        return self.tapped_t is not None and t < self.tapped_t + QUIET_S

    def hearing(self, t: float) -> bool:
        """Whether a read answered within `HEARING_S`: only then does the room hold a card back."""
        return self.read_ok_t is not None and t - self.read_ok_t <= HEARING_S

    def in_talk(self) -> bool:
        return self.state in ("talk", "qa")

    def unsure(self) -> bool:
        return self.start is not None or self.end is not None or self.drift > 0 or self.qa_reads > 0 \
            or self.closed is not None or self.alone_reads > 0 or self.alone_drift > 0 or self.alone_end is not None

    def window(self, t: float) -> list[tuple[float, str]]:
        """The lines a read at `t` reads: those that ended in the last `WINDOW_S`."""
        return [(end, text) for end, text in self.lines if t - WINDOW_S < end <= t]

    def due(self, t: float) -> bool:
        """Whether a read is due at `t` (and the window holds enough words to read)."""
        return t >= self.next_read_t and sum(len(x.split()) for _, x in self.window(t)) >= MIN_WORDS

    def schedule(self, t: float) -> None:
        """The next read: a minute on while unsure, else `SURE_S`."""
        self.next_read_t = t + (READ_S if self.unsure() else SURE_S)

    # -- what moves it --

    def heard(self, text: str, t: float, at: dt.datetime, programme: fprogramme.Programme | None = None,
              window: bool = True) -> list[Change]:
        """A final line of the room (Atlas's, `window`: it is read; or the phone's words, cues only)."""
        self.anchor = (t, at)
        if window and text.strip():
            self.lines.append((t, text.strip()))
        out: list[Change] = []
        for kind, speaker in cues(text):
            out += self.cue(kind, t, at, speaker, text, programme)
        return out + self.expire(t) + self.bound(t, programme)

    def cue(self, kind: str, t: float, at: dt.datetime, speaker: str = "", text: str = "",
            programme: fprogramme.Programme | None = None) -> list[Change]:
        """One cue. Applause and thanks also come from a read (`read`), with the read's time."""
        last = self.last_cue.get(kind)
        if last is not None and abs(t - last) < CUE_GAP_S:
            return []
        self.last_cue[kind] = t
        self.next_read_t = min(self.next_read_t, t + READ_S)   # a cue makes the room unsure: read within a minute
        if kind == "intro":
            # (T1-28) a first name names a talk only while the room says none is on: in a talk, someone named in
            # passing ("thrilled to have Wren here") never opens the talk next door; a changeover's start that its
            # end cue let through is named at its start (`matched`)
            found = match(programme, f"{speaker} {text}", at,
                          "" if self.in_talk() else named_in(f"{speaker} {text}", speaker))
            cue = Cue(kind, t, at, speaker, found.id if found else None,
                      ftalk_signal.name(found) if found else "", f"{speaker} {text}", self.state)
            if not self.in_talk():
                cancelled = self.closed is not None
                self.start, self.closed = self.merged(cue), None   # someone introduced: the closed talk is over
                self.start_reads = self.start_misses = 0
                if cancelled:                             # on record, so a revive cannot reopen it (Astra on
                    self.made += 1                        # 6cd37167, item 2); the room's own word is unchanged
                    return [Change("between", t, at, "intro", "between", seq=self.made, record_only=True)]
            elif self.new_talk(cue):
                self.start, self.start_reads, self.start_misses, self.start_end = cue, 0, 0, self.last_end
            else:
                self.aside = cue
                if self.talk is None and cue.talk is not None:   # his tap named no talk: the introduction does
                    self.talk, self.title, self.speaker = cue.talk, cue.title, cue.speaker or self.speaker
                    self.named = cue.talk                 # (-25, Astra 2) and its stage is his now
            return []
        if kind in ("applause", "thanks") and self.alone is not None and not self.in_talk() \
                and self.alone_end is None:
            self.alone_end, self.alone_end_reads = Cue(kind, t, at), 0   # (T1-24) a talk begun on reads alone ends
            #                       here if chat follows; the first cue stands, as a talk's end cue does (-25, Astra 1)
        if kind in ("applause", "thanks") and self.bounded:   # (-18) the talk the bound closed truly ending: under
            self.bound_end_t = t                              # `on` the session's held end counts from here
        if kind == "applause" and not self.in_talk():
            if self.start is None:
                self.start, self.start_reads, self.start_misses = Cue(kind, t, at), 0, 0
            return []
        if kind in ("applause", "thanks") and self.in_talk():
            self.end_cue_t = t
            if self.start is None and self.end is None:
                self.end, self.end_reads = Cue(kind, t, at), 0
                self.last_end = self.end
            return []
        if kind == "questions" and self.state == "talk":
            self.asked_t = t
        return []

    def merged(self, cue: Cue) -> Cue:
        """A new introduction while one waits: the newer, keeping the older's talk and name when it has none."""
        old = self.start
        if old is None or old.kind != "intro" or cue.talk is not None or cue.speaker:
            return cue
        return dataclasses.replace(cue, speaker=old.speaker, talk=old.talk, title=old.title,
                                   words=f"{old.words} {cue.words}".strip())

    def new_talk(self, cue: Cue) -> bool:
        """Whether an introduction heard in a talk opens another: it names another talk of the programme, or another
        speaker soon after the talk was applauded or thanked, or names a talk when the room's own (not his tap's)
        named none. Else it is part of this one (a panel's speakers, an aside)."""
        if cue.talk is not None and self.talk is not None:
            return cue.talk != self.talk
        if cue.talk is not None and self.begun_by != "tap":
            return True
        if not cue.speaker or (self.speaker and fold(cue.speaker) == fold(self.speaker)):
            return cue.talk is not None and self.talk is None and self.end_cue_t is not None \
                and 0 <= cue.t - self.end_cue_t <= NEXT_S
        return self.end_cue_t is not None and 0 <= cue.t - self.end_cue_t <= NEXT_S

    def read(self, r: Read, programme: fprogramme.Programme | None = None) -> list[Change]:
        """A read's word: its cues first, then what the newest minute is, through the hysteresis."""
        out: list[Change] = []
        if not r.ok:
            self.schedule(r.t)
            return self.expire(r.t) + self.bound(r.t, programme)
        self.read_ok_t = r.t
        at = self.at_of(r.t)
        seen = r.t - WINDOW_S                              # a cue a rule took in this window is the same cue
        intro_t = self.when(r.introduced, r.t) if r.introduced else None
        for kind, flag in (("applause", r.applause), ("thanks", r.thanks)):   # a close before the introduction
            if flag and self.last_cue.get(kind, -math.inf) < seen:
                was_aside = self.aside if self.aside is not None and self.aside.t >= seen \
                    and (self.aside.talk is None or self.aside.talk != self.talk) \
                    and fold(self.aside.speaker) != fold(self.speaker) else None
                end_t = r.t - READ_S / 2 if intro_t is None else min(r.t - READ_S / 2, intro_t)
                out += self.cue(kind, end_t, at, programme=programme)
                if was_aside is not None and self.in_talk() and self.start is None:
                    # an introduction taken as part of the talk, in the same window as the close: the next talk's
                    self.start, self.start_reads, self.start_misses, self.aside = was_aside, 0, 0, None
                    self.start_end = self.last_end
        if r.introduced and self.last_cue.get("intro", -math.inf) < seen:
            cue_t = intro_t if intro_t is not None else r.t   # (-28b) matched at its own time, never the read's: a
            #                                                    talk on then, not one begun since (Astra, b918bc66)
            out += self.cue("intro", cue_t, self.at_of(cue_t), r.introduced, r.introduced, programme)
        now = r.now
        if now == "conversation":
            self.talking_since = self.talking_since if self.talking_since is not None else r.t
        elif now in ("talk", "qa"):
            self.talking_since, self.talk_read_t = None, r.t
            if self.bound_end_t is not None and r.t >= self.bound_end_t + AFTER_S:
                self.bound_end_t = None                   # the bound talk went on after it: not its end, as a read
                #                                           of talk drops an end cue in a talk (Astra on 094a03fc, 1)
        # In a talk, the next one is confirmed by reads of a talk only: someone introduced in its Q&A ("let me
        # introduce Wren, who has a question") is not a new talk, and the read is the talk's own (its question time).
        # One such read drops an introduction that named no talk of the programme and was heard mid-talk (the room
        # said talk, not Q&A), so the talk resuming after the question opens nothing. One heard in question time
        # (the next speaker opening with a question to the room, one more question taken after her introduction),
        # or naming another talk, still waits for its reads (the changeover after Q&A).
        if self.start is not None and r.t >= self.start.t + AFTER_S and now == "qa" and self.in_talk() \
                and self.start.talk is None and self.start.heard_in == "talk":
            self.start = None
        if self.closed is not None:
            resumed = self.resume(r, now, programme)
            if resumed:
                self.schedule(r.t)
                return out + resumed + self.expire(r.t)
        if self.start is not None and r.t >= self.start.t + AFTER_S and not (now == "qa" and self.in_talk()):
            if now in ("talk", "qa"):
                self.start_reads += 1
                if self.start_reads >= START_READS:
                    out += self.begin(self.matched(self.start, programme))
            elif now == "conversation":
                self.start_misses += 1
                if self.start_misses >= MISS_READS:
                    self.start = None
        elif self.in_talk():
            out += self.during(r, now)
        out += self.alone_read(r, now, programme)
        self.schedule(r.t)
        return out + self.expire(r.t) + self.bound(r.t, programme)

    def during(self, r: Read, now: str) -> list[Change]:
        """A read while a talk is on: its end (after an end cue, or a long drift), or its question time."""
        if now == "conversation":
            if self.end is not None:
                if r.t >= self.end.t + AFTER_S:
                    self.end_reads += 1
                    if self.end.first_t is None:
                        self.end = dataclasses.replace(self.end, first_t=r.t)
                    if self.end_reads >= (HELD_READS if self.end.held else END_READS):
                        return self.close(self.end.t, self.end.at, self.end.kind, r.t)
            else:
                self.drift += 1
                self.drift_from = self.drift_from or (r.t - READ_S, self.at_of(r.t - READ_S))
                if self.drift >= DRIFT_READS:
                    return self.close(self.drift_from[0], self.drift_from[1], "read")
            return []
        if now in ("talk", "qa"):
            # A read soon after the end cue is still mostly the talk's last minutes, so it keeps the end (the
            # verifier's item 2 on 39f51a2e); but the talk may also go on after mid-talk applause and then turn to
            # the room for a few minutes (an exercise, a demo tried), so that end needs HELD_READS (item 1 on
            # 90fd7458). A read of talk later than that drops the end.
            if self.end is not None and r.t < self.end.t + AFTER_S:
                self.end = dataclasses.replace(self.end, held=True)
            else:
                self.end, self.end_reads = None, 0
                if self.last_end is not None and r.t >= self.last_end.t + AFTER_S:
                    self.last_end = None                  # the talk went on after it
                if self.start_end is not None and r.t >= self.start_end.t + AFTER_S \
                        and (self.start is None or r.t >= self.start.t + AFTER_S):
                    # The talk went on after the introduction too (its question time: such a read never counts for
                    # the start), so that end cue was not its end: the new talk's start ends it (Astra on 97821f90,
                    # item 1). A read in the introduction's own first moments proves nothing either way.
                    self.start_end = None
            if self.start is None or r.t >= self.start.t + AFTER_S:
                # Nor does it for the read end (T1b's, in `begin`): a read of talk in those moments is the
                # introduction itself, so where the old talk's reads stopped stands (the verifier of 05845b34, Astra 1)
                self.drift, self.drift_from = 0, None
        if now == "qa" and self.state == "talk":
            self.qa_reads += 1
            asked = self.asked_t is not None and 0 <= r.t - self.asked_t <= SURE_S
            if self.qa_reads >= QA_READS or asked:
                return [self.change("qa", r.t, self.at_of(r.t), "read")]
        elif now == "talk":
            self.qa_reads = 0
        return []

    # -- (T1-24) a talk begun on reads alone, for the record only --

    def alone_read(self, r: Read, now: str, programme: fprogramme.Programme | None) -> list[Change]:
        """A read while the room says no talk: toward a talk begun on reads alone, or that talk's end. Only with
        nothing else in play: no cue waiting for its reads (the room's own start decides then), no closed talk reads
        may reopen (`resume`), and not after the slot bound's end (the programme's clock names the next talk there).
        `ALONE_READS` talk reads in a row, while one programme talk is on at his stage (`here`), begin it. *(D3)* While
        several are on there (parallel talks, his stage unknown: Dec 6, 11:00, he walked into one ten minutes in), the
        same reads begin it naming none: the record keeps what was heard, and which talk it was stays the records'
        (his day, the page's check), never a guess here."""
        if self.in_talk() or self.closed is not None or self.bounded:
            self.alone_reads, self.alone_from = 0, None
            return []
        if self.alone is not None:                        # its slot's end: `bound`, after the read (-26)
            return self.alone_during(r, now)
        if self.start is not None or now == "conversation":
            self.alone_reads, self.alone_from = 0, None
            return []
        if now != "talk":                                 # question time or unclear: neither for nor against
            return []
        at = self.at_of(r.t)
        on = self.here(programme, at)
        key = " ".join(s.id for s in on)                 # the talk, or the parallel talks, on here
        if not on or (self.alone_from is not None and self.alone_from[2] != key):
            self.alone_reads, self.alone_from = 0, None   # no talk on here, or the slot changed: from the next read
            if not on:
                return []
        if len(on) > 1 and any(s.ends_at is None for s in on):   # (D3, Astra on dced854d, item 3) one naming none
            self.alone_reads, self.alone_from = 0, None          # would have no slot's end to bound it
            return []
        if self.alone_from is None:
            self.alone_from = (r.t - READ_S, self.at_of(r.t - READ_S), key)
        self.alone_reads += 1
        if self.alone_reads < ALONE_READS:
            return []
        t, began, _ = self.alone_from
        self.alone_clear()
        if len(on) > 1:                                   # (D3) parallel talks: begun, named none, his stage unmoved
            last = max(on, key=lambda s: s.until)         # each has an end (above): the latest bounds it, for good
            self.alone, self.alone_began, self.alone_until = "", began, self.slot_end(last, began)
            return [dataclasses.replace(self.alone_change("talk", t, began, "read"), until=self.alone_until)]
        talk = on[0].id
        self.alone, self.named, self.alone_began = talk, talk, began
        return [self.alone_change("talk", t, began, "read", talk, ftalk_signal.name(on[0]))]

    def alone_during(self, r: Read, now: str) -> list[Change]:
        """A read in a talk begun on reads alone: it ends as a talk does (`during`), on its first end cue and then
        `END_READS` conversation reads from `AFTER_S` after it (at the cue), or `DRIFT_READS` of them with no cue
        (where they began). A read of talk soon after the cue keeps it, then for `HELD_READS`; one later drops it.
        While a cue of the room's own waits for its reads, a read of talk moves nothing here: the cue itself in its
        first moments, the next talk's after."""
        if now in ("talk", "qa"):
            if self.start is not None:
                return []
            if self.alone_end is not None and r.t < self.alone_end.t + AFTER_S:
                self.alone_end = dataclasses.replace(self.alone_end, held=True)
            else:
                self.alone_end, self.alone_end_reads = None, 0   # the talk went on after it
            self.alone_drift, self.alone_drift_from = 0, None
            return []
        if now != "conversation":
            return []
        self.alone_drift_from = self.alone_drift_from or (r.t - READ_S, self.at_of(r.t - READ_S))
        if self.alone_end is not None:
            if r.t >= self.alone_end.t + AFTER_S:
                self.alone_end_reads += 1
                if self.alone_end_reads >= (HELD_READS if self.alone_end.held else END_READS):
                    return self.alone_over(math.inf)
            return []
        self.alone_drift += 1
        if self.alone_drift >= DRIFT_READS:
            return self.alone_over(math.inf)
        return []

    def alone_bound(self, t: float, programme: fprogramme.Programme | None) -> list[Change]:
        """(-25, the T1 verifier on 86817755, H7) A talk begun on reads alone ends, for the record, by its slot's end
        plus as late as it began (at most `LATE_S`, as a reopen may run): ten reads of conversation in a row are its
        only other end with no cue, and a voice now and then in the hallway would keep it on all day. At its end cue
        or where its conversation reads began when either came first, else a `between` by `read` there. *(D3)* One
        naming none ends by the latest end of the parallel talks on as it began, fixed then (`alone_until`, its
        event's `until`), so a correction to the programme or a revive never moves it (Astra on fa90e0c8, item 2)."""
        if self.alone == "" and self.alone_until is not None:
            ends = self.alone_until
        else:
            found = programme.by_id(self.alone) if programme and self.alone else None
            if programme and self.alone == "" and self.alone_began is not None:   # an event that kept no `until`
                timed = [s for s in self.here(programme, self.alone_began + dt.timedelta(seconds=READ_S))
                         if s.ends_at is not None]
                found = max(timed, key=lambda s: s.ends_at) if timed else None
            if found is None or found.ends_at is None:
                return []
            ends = self.slot_end(found, self.alone_began)
        at = self.at_of(t)
        if at < ends:
            return []
        cut = t - (at - ends).total_seconds()
        return self.alone_over(cut, ends) or [self.alone_change("between", cut, ends, "read")]

    @staticmethod
    def slot_end(found: fprogramme.Session, began: dt.datetime | None) -> dt.datetime:
        """A talk begun on reads alone ends by its slot's end plus as late as it began (at most `LATE_S`)."""
        late = min(LATE_S, max(0.0, (began - found.starts_at).total_seconds())) if began is not None else 0.0
        return found.until + dt.timedelta(seconds=late)

    def alone_stop(self) -> list[Change]:
        """(D3, Astra on fa90e0c8, item 1) The session stops while a talk begun on reads alone naming none waits on
        conversation reads since its last read of talk (he left for the hallway and stopped before ten of them): it
        ends at its end cue when one waits, else at that last read of talk (where they began, if none came since it
        began), so the hallway never reaches a page. A talk named as it began, or one with no such read waiting, is
        left as on main."""
        if self.alone != "" or self.alone_drift_from is None:
            return []
        last = self.talk_read_t
        if last is not None and last < self.alone_drift_from[0] and self.alone_began is not None \
                and self.at_of(last) >= self.alone_began:
            self.alone_drift_from = (last, self.at_of(last))   # reads come up to READ_S * 3 apart once sure
        return self.alone_over(math.inf)

    def here(self, programme: fprogramme.Programme | None, at: dt.datetime) -> list[fprogramme.Session]:
        """The programme talks on at `at` where he is: on the stage of the newest talk the room or his tap named
        (`named`; a main-hall session is on every stage), else every talk on then. Several when the room knows no
        stage of his and parallel talks are on: naming one would put the lines on another talk. *(D3)* A main-hall
        talk named tells no stage (Dec 6: after the morning's, no talk on a stage was ever found)."""
        if not programme:
            return []
        on = [s for s in programme.on(at) if ftalk_signal.is_talk(s)]
        known = programme.by_id(self.named) if self.named else None
        stage = known.stage.casefold() if known is not None and known.stage else ""
        if stage and stage != fprogramme.WHOLE:
            on = [s for s in on if s.stage.casefold() in (stage, fprogramme.WHOLE)]
        return on

    def alone_over(self, before: float, before_at: dt.datetime | None = None) -> list[Change]:
        """A talk begun on reads alone is over (the next talk begun at `before`, or its own end confirmed): its
        `between`, `record_only`, at its end cue when one waits, else where its conversation reads began; none when
        neither came before `before` (the next talk's start ends it there). (-26, Astra on ba981d6a, item 2) Never
        dated after `before_at`, that start's or that slot's end on the talk clock: a cue a read reports is dated
        by the read's clock, up to `READ_S / 2` after its time, and an end after the next start would move it."""
        if self.alone is None:
            return []
        cue, drifted = self.alone_end, self.alone_drift_from
        self.alone_clear()
        end: tuple[float, dt.datetime, str] | None = None
        if cue is not None and cue.t < before:
            end = (cue.t, cue.at, cue.kind)
        elif drifted is not None and drifted[0] < before:
            end = (drifted[0], drifted[1], "read")
        if end is None:
            return []
        t, at, by = end
        return [self.alone_change("between", t, at if before_at is None else min(at, before_at), by)]

    def alone_clear(self) -> None:
        self.alone, self.alone_end, self.alone_drift, self.alone_drift_from = None, None, 0, None
        self.alone_reads, self.alone_from, self.alone_end_reads, self.alone_began = 0, None, 0, None
        self.alone_until = None

    def alone_change(self, state: str, t: float, at: dt.datetime, by: str, talk: str | None = None,
                     title: str = "") -> Change:
        """A change of the talk begun on reads alone: recorded only, and the room's own state is not moved."""
        self.made += 1
        return Change(state, t, at, by, "between" if state == "talk" else "talk", talk=talk, title=title,
                      seq=self.made, record_only=True)

    @staticmethod
    def matched(cue: Cue, programme: fprogramme.Programme | None) -> Cue:
        """An introduction matched to no talk when it was heard (the programme not read yet, or a first name heard in
        a talk), matched again now its talk begins."""
        if cue.kind != "intro" or cue.talk is not None or not cue.words:
            return cue
        found = match(programme, cue.words, cue.at, named_in(cue.words, cue.speaker))   # (-28c) its own sentence's
        return dataclasses.replace(cue, talk=found.id, title=ftalk_signal.name(found)) if found else cue

    def begin(self, cue: Cue) -> list[Change]:
        """A start confirmed: the talk began at its cue. In a talk, the old one ended there, or at the end cue still
        waiting when the new one was introduced (`start_end`: applause, then a changeover too quiet to read; the
        verifier of T1b, K4b): a `between` of its own at that cue, just before, `record_only` (never offered: the new
        talk's start is what the session acts on). With no end cue waiting, where its talk reads stopped (the reads
        of conversation since its last read of talk, before the introduction) is its end the same way, `by` read
        (Merge's verifier of T1b at edecd034, follow-up 2: the chat before the next introduction stayed the old
        talk's, on its page and in its end card)."""
        ended = self.start_end if self.in_talk() and self.start_end is not None and self.start_end.t < cue.t else None
        drifted = self.drift_from if ended is None and self.in_talk() and self.drift_from is not None \
            and self.drift_from[0] < cue.t else None
        self.start, self.closed = None, None
        self.start_reads = self.start_misses = 0
        self.end, self.end_reads, self.drift, self.drift_from, self.qa_reads = None, 0, 0, None, 0
        self.asked_t = self.end_cue_t = None
        speaker = cue.speaker
        title = cue.title or (f"a talk by {speaker}" if speaker else "")
        out = [dataclasses.replace(self.change("between", ended.t, ended.at, ended.kind), record_only=True)] \
            if ended is not None else \
            [dataclasses.replace(self.change("between", drifted[0], drifted[1], "read"), record_only=True)] \
            if drifted is not None else []
        out += self.alone_over(cue.t, cue.at)             # (T1-24) a talk begun on reads alone ends there too
        return out + [self.change("talk", cue.t, cue.at, cue.kind, speaker=speaker, talk=cue.talk, title=title)]

    def close(self, t: float, at: dt.datetime, by: str, decided_t: float | None = None) -> list[Change]:
        """An end confirmed: between from its cue. A talk (not its Q&A) closed on applause or thanks is kept, so
        reads of a talk soon after reopen it (`resume`). Every close a read decided carries that read's time
        (`decided_at`), its Q&A's too: a revive's re-hold weighs his tap against it (Astra on 78dbb77d, item 2)."""
        self.closed = Closed(decided_t, at, self.since_t, self.since, self.begun_by, self.speaker, self.talk,
                             self.title, by=by) if decided_t is not None and self.state == "talk" else None
        self.end, self.end_reads, self.drift, self.drift_from, self.qa_reads = None, 0, 0, None, 0
        self.asked_t = self.end_cue_t = None
        kept = self.at_of(decided_t) if decided_t is not None else None
        return [dataclasses.replace(self.change("between", t, at, by), decided_t=decided_t, decided_at=kept)]

    def change(self, state: str, t: float, at: dt.datetime, by: str, speaker: str | None = None,
               talk: str | None = None, title: str | None = None) -> Change:
        was = self.state
        self.aside, self.bounded, self.bound_end_t = None, False, None
        if state == "between" or speaker is not None:     # a talk ended, or another begun: no reopened talk on,
            self.reopened = self.last_end = self.start_end = None   # and no end cue of the old one waiting
        if state == "talk" and speaker is not None:
            self.speaker, self.talk, self.title = speaker, talk, title or ""
            self.named = talk or self.named
        elif state == "between":
            self.speaker, self.talk, self.title = "", None, ""
        if state == "talk" and (speaker is not None or was not in ("talk", "qa")):   # a talk begun, not Q&A's end
            self.begun_by = by
        elif state == "between":
            self.begun_by = None
        self.state, self.since_t, self.since, self.by = state, t, at, by
        self.made += 1
        return Change(state, t, at, by, was, self.speaker, self.talk, self.title, seq=self.made)

    def tap(self, mode: str, t: float, at: dt.datetime, talk: str | None = None, title: str = "") -> Change | None:
        """His tap: START (talk mode, `talk` the programme's id when it names one) or END (casual). The room says
        what he said, at once, and is quiet for `QUIET_S`. None when it says so already. (T1-24) A talk begun on reads
        alone ends at it: his START begins his talk, and his END is a word of no talk of its own (`by` tap)."""
        self.tapped_t, self.bounded, self.bound_end_t = t, False, None
        self.start, self.closed, self.reopened, self.last_end, self.start_end = None, None, None, None, None
        self.start_reads = self.start_misses = 0
        self.end, self.end_reads, self.drift, self.drift_from, self.qa_reads = None, 0, 0, None, 0
        alone = self.alone is not None
        self.alone_clear()
        if mode == "talk":
            if self.in_talk() and (talk is None or talk == self.talk):
                return None
            return self.change("talk", t, at, "tap", speaker="", talk=talk, title=title)
        if not self.in_talk() and not alone:
            return None
        return self.change("between", t, at, "tap")

    def expire(self, t: float) -> list[Change]:
        """Cues that waited `PENDING_S` for their reads are dropped; an end cue from its first conversation read, so
        minutes too quiet to read (the room emptying for lunch) do not cost it (the verifier of f289ff08, item 2)."""
        if self.start is not None and t - self.start.t > PENDING_S:
            self.start = None
        if self.end is not None and t - (self.end.first_t if self.end.first_t is not None else self.end.t) > PENDING_S:
            self.end = None
        if self.closed is not None and self.closed.decided_t is not None and t - self.closed.decided_t > PENDING_S:
            self.closed = None
        return []

    def no_talk_since(self, closed_t: float, t: float) -> bool:
        """(`on`) Whether the room has heard no talk for `PENDING_S` at `t`: that long since `closed_t` (the read that
        closed a talk) and since its newest read of a talk or of question time. Only then does a held end switch him
        to casual: a talk that goes on after its false end, one an introduction interrupts or one that runs past the
        next slot's start, keeps his talk mode (the verifier of 83735234, FEI and FE2a)."""
        newest = closed_t if self.talk_read_t is None else max(closed_t, self.talk_read_t)
        return t - newest > PENDING_S

    def reopenable(self, t: float, programme: fprogramme.Programme | None) -> bool:
        """Whether reads of a talk at `t` could still reopen the talk the room closed: within `PENDING_S` of the
        close, nobody introduced since, and for a programme talk, its slot not over (shifted as late as it began, up
        to `LATE_S`) and no slot later than its own begun, before its end cue or after (the verifier of f0f537b8 and
        Astra on 10b4f9b6 and 98e9db7c: the next talk, its introduction missed, is never taken for the closed one, in
        a room running late too). Once false, false for good."""
        c = self.closed
        if c is None or self.in_talk() or (self.start is not None and self.start.kind == "intro"):
            return False
        if t - c.decided_t > PENDING_S:
            return False
        if c.talk is None or programme is None:
            return True
        at = self.at_of(t)
        found = programme.by_id(c.talk)
        ends, starts = getattr(found, "ends_at", None), getattr(found, "starts_at", None)
        late = (c.since - starts).total_seconds() if starts is not None and c.since is not None else 0.0
        if ends is not None and at >= ends + dt.timedelta(seconds=min(max(late, 0.0), LATE_S)):
            return False
        since = starts if starts is not None else c.closed_at   # a talk gone from the programme: since its end cue
        return since is None or not any(
            s.id != c.talk and ftalk_signal.is_talk(s) and s.starts_at is not None and since < s.starts_at <= at
            for s in programme.sessions)

    def resume(self, r: Read, now: str, programme: fprogramme.Programme | None) -> list[Change]:
        """(The verifier of f289ff08, item 1.) Reads of a talk soon after the room closed one on its applause or
        thanks: mid-talk applause, then the room turned to itself a few minutes (an exercise, a demo tried), and the
        talk goes on. `START_READS` of them within `PENDING_S` of the close, no introduction heard since, reopen it
        as it was (`by` `RESUMED`). Not once its programme slot is over: a talk heard then is the next one."""
        c = self.closed
        if c is None:
            return []
        if not self.reopenable(r.t, programme):
            self.closed = None
            return []
        if now != "talk":
            return []
        c = self.closed = dataclasses.replace(c, reads=c.reads + 1)
        if c.reads < START_READS:
            return []
        self.closed, self.start, self.start_reads, self.start_misses, self.aside = None, None, 0, 0, None
        self.end, self.end_reads, self.drift, self.drift_from, self.qa_reads = None, 0, 0, None, 0
        self.asked_t = self.end_cue_t = self.bound_end_t = None
        self.bounded = False
        self.speaker, self.talk, self.title, self.begun_by = c.speaker, c.talk, c.title, c.begun_by
        self.named = c.talk or self.named
        self.state, self.since_t, self.since, self.by, self.reopened = "talk", c.since_t, c.since, RESUMED, c.by
        self.made += 1
        return [Change("talk", c.since_t if c.since_t is not None else r.t, c.since or self.at_of(r.t), RESUMED,
                       "between", c.speaker, c.talk, c.title, seq=self.made)]

    def bound(self, t: float, programme: fprogramme.Programme | None) -> list[Change]:
        """A reopened talk of the programme (`resumed`) ends when a slot later than its own begins: `between` at that
        slot's start, `by` the cue that first closed it, and the programme's clock takes over (the next slot's card,
        the models' note). The next session, begun inside the closed talk's own slot with its introduction missed,
        is named as the closed one at most until the next slot's start (Astra on 6f109394, item 3; a1 and b1); a talk
        that truly went on that long loses its name there, as on main. None with no programme, or for a talk the
        programme lacks. (-26, Astra on ba981d6a, item 1) A talk begun on reads alone ends here at its slot's end
        (`alone_bound`), on the server's clock as after each read, so a failed read, sparse speech or the spend
        ceiling never keeps it on; not while a cue of the room's own waits (its start ends it)."""
        alone = [] if self.start is not None else self.alone_bound(t, programme)
        if alone:
            return alone
        if self.reopened is None or not self.in_talk() or self.talk is None or not programme:
            return []
        found = programme.by_id(self.talk)
        starts = getattr(found, "starts_at", None)
        if starts is None:
            return []
        at = self.at_of(t)
        later = [s.starts_at for s in programme.sessions if s.id != self.talk and ftalk_signal.is_talk(s)
                 and s.starts_at is not None and starts < s.starts_at <= at]
        if not later:
            return []
        when = min(later)
        since = self.since_t if self.since_t is not None else t
        out = [dataclasses.replace(c, bound=True)
               for c in self.close(max(since, t - (at - when).total_seconds()), when, self.reopened)]
        self.bounded = True                               # (-18) its real end, if the room hears one, is kept
        return out

    def when(self, name: str, t: float) -> float:
        """Where in the window a name a read reports was written: the newest line holding its surname, else the
        window's middle. *(-28d)* Never the oldest: chat that named the speaker before the introduction would start
        the talk there and put that chat on its page (the verifier of ea009772, W1)."""
        parts = fold(name).split()
        key = f" {parts[-1]} " if parts else ""
        for end, text in reversed(self.window(t)):
            if key and key in fold(text):
                return end
        return t - WINDOW_S / 2

    def at_of(self, t: float) -> dt.datetime:
        """A time on the talk clock for session time `t`: from the newest line's (`heard`)."""
        if self.anchor is None:
            return dt.datetime.now().astimezone()
        base_t, base = self.anchor
        return base + dt.timedelta(seconds=t - base_t)

    def restore(self, events: Iterable[dict[str, Any]], t: float, now: dt.datetime | None = None,
                tapped: dt.datetime | None = None, bound_end: dt.datetime | None = None) -> None:
        """A revived session's word from its last `room_talk` event (cues and reads waiting are not kept). A talk
        that event closed on a cue, while reads of a talk could still reopen it (its `decided_at` under `PENDING_S`
        before `now`), is kept as `closed`, so the talk going on after the revive reopens it as it would have live
        (Astra on 9c4c0baa, item 2: the end held again at a revive is then dropped by the reopen). Not when his tap
        (`tapped`) came after the read that decided the close, nor once an introduction cancelled it (its own
        `between`, by `intro`, `record_only`, after the close: Astra on 6cd37167, item 2; the room's word stays the
        close's, as it did live). After the slot bound's end, the real end the session kept (`bound_end`, its talk
        clock time) is taken as heard at `t`, the revive: late is the safe side (Astra on 094a03fc, item 2).
        (T1-24) A talk begun on reads alone (`talk` by `read`) and its end are the record's, never the room's own
        word: skipped here, the talk kept (`alone`) while no other word came after it, so its end is still written;
        and no reopen of a close above it (live, none could come once it began). (-25) When it began comes back too
        (`alone_began`, its event's `at`), so its slot's end is the one it had live."""
        last, prev, began, reopened, cancelled = None, None, None, None, False
        alone: str | None = None
        alone_at: Any = None
        alone_until: Any = None
        for e in events:
            if e.get("kind") == EVENT and e.get("state") in STATES:
                if e.get("state") == "talk" and isinstance(e.get("talk"), str) and e.get("talk"):
                    self.named = e["talk"]                # his stage, for a talk begun on reads alone
                if e.get("record_only") is True and e.get("by") == "intro" and last is not None \
                        and last.get("state") == "between":
                    cancelled = True                      # an introduction cancelled the reopen: the word stays
                    continue
                if e.get("state") == "talk" and e.get("by") == "read" and e.get("record_only") is True:
                    alone, alone_at, cancelled = str(e.get("talk") or ""), e.get("at"), True
                    alone_until = e.get("until")
                    continue
                if alone is not None and e.get("state") == "between" and e.get("record_only") is True:
                    alone = None                          # its end
                    continue
                alone, cancelled = None, False
                if e.get("by") == RESUMED:                # the cue that closed the talk this reopens
                    was = last.get("by") if last is not None and last.get("state") == "between" else None
                    reopened = was if was in ("applause", "thanks") else "applause"
                elif e.get("state") != "qa":              # its Q&A keeps it; an end, a new talk, a tap do not
                    reopened = None
                if e.get("state") == "talk" and e.get("by") != RESUMED:
                    began = e.get("by")
                prev, last = last, e
        self.alone = alone if last is None or last["state"] == "between" else None   # (D3) "": one naming none
        self.alone_began = at_from(alone_at) if self.alone is not None else None   # (-25) its slot's end, as live
        self.alone_until = at_from(alone_until) if self.alone == "" and alone_until else None   # (D3) as it began
        if last is None:
            return
        self.reopened = reopened if last["state"] in ("talk", "qa") else None   # `bound` ends it at the next slot
        self.bounded = last["state"] == "between" and last.get("bound") is True   # (-18) its real end still heard
        since = at_from(last.get("at"))
        with contextlib.suppress(TypeError):
            if self.bounded and bound_end is not None and (since is None or bound_end >= since):
                self.bound_end_t = t
        self.state, self.by, self.since, self.since_t = last["state"], last.get("by"), since, t
        self.begun_by = self.by if self.state != "between" else None   # a Q&A's own begin is not kept: near enough
        self.talk = last.get("talk") if isinstance(last.get("talk"), str) else None
        self.speaker = str(last.get("speaker") or "")
        self.next_read_t = t + READ_S
        decided = at_from(last.get("decided_at"))
        if self.state != "between" or decided is None or prev is None or prev.get("state") != "talk" or cancelled:
            return
        with contextlib.suppress(TypeError):
            age = ((now or self.at_of(t)) - decided).total_seconds()
            if age <= PENDING_S and (tapped is None or tapped < decided):   # live, a tap drops a close made before
                #                                                           it (Astra on 97821f90, item 2)
                self.closed = Closed(t - max(age, 0.0), since, t, at_from(prev.get("at")),
                                     began if prev.get("by") == RESUMED else prev.get("by"),
                                     str(prev.get("speaker") or ""),
                                     prev.get("talk") if isinstance(prev.get("talk"), str) else None, "",
                                     by=str(last.get("by")))


# --- what the session shows -----------------------------------------------------------------------------------------

START_HEAD, NOW_HEAD = "A talk has started", "Now in "


def offer_text(title: str) -> str:
    """The card when the room hears a talk begin and he is in none (`offer`)."""
    return f"{START_HEAD}: {title}. START?" if title else f"{START_HEAD}. START?"


def now_text(title: str) -> str:
    """The card when the room hears another talk begin while his START names one (`offer`)."""
    return f"{NOW_HEAD}{title or 'another talk'}? Tap START to move to it."


def switched_text(title: str, started: bool) -> str:
    """The card when the room switched the mode itself (`on`): its key undoes it."""
    if started:
        return f"{START_HEAD}: {title}. Talk mode is on; END undoes it." if title else \
            f"{START_HEAD}. Talk mode is on; END undoes it."
    return f"The talk has ended: {title}. Talk mode is off." if title else "The talk has ended. Talk mode is off."


NO_TALK_TEXT = "Talk mode has run through an hour of conversation. Still in a talk? If not, tap TALK MODE · END."


def is_card(text: str) -> bool:
    """Whether a `notice` card's text is one the room wrote (a rating of it tells the listener nothing)."""
    return (text.startswith((f"{START_HEAD}: ", f"{START_HEAD}. ", NOW_HEAD, "The talk has ended"))
            or text == NO_TALK_TEXT)


def is_id(talk: str | None) -> bool:
    """Whether a `signal.talk` is a room card's (`room-<n>`)."""
    return isinstance(talk, str) and talk.startswith(ID_PREFIX)


def signal(room_id: str, title: str, at: dt.datetime, talk: str | None) -> dict[str, Any]:
    """A room card's `signal`: its own id, the talk's name, an `ends_at` `HOLD_S` on (the phone draws START until
    then), `by` `room`, and `schedule_id`, the programme talk it is when one was named."""
    out: dict[str, Any] = {"talk": room_id, "title": title,
                           "ends_at": (at + dt.timedelta(seconds=HOLD_S)).isoformat(), "by": "room"}
    if talk:
        out["schedule_id"] = talk
    return out


def room_ids(cards: Iterable[dict[str, Any]]) -> dict[str, str | None]:
    """The room cards a session showed (its cards file): each `room-<n>` with the programme talk it named."""
    out: dict[str, str | None] = {}
    for c in cards:
        sig = c.get("signal")
        if isinstance(sig, dict) and is_id(sig.get("talk")):
            sid = sig.get("schedule_id")
            out[sig["talk"]] = sid if isinstance(sid, str) else None
    return out


def _n(room_id: str) -> int:
    rest = room_id[len(ID_PREFIX):]
    return int(rest) if is_id(room_id) and rest.isdigit() else 0


def next_id(known: Iterable[str]) -> str:
    """A room card id this session has not used."""
    return f"{ID_PREFIX}{max((_n(k) for k in known), default=0) + 1}"


def newest(known: Iterable[str]) -> str | None:
    """The newest room card id of those shown: the only one whose START is still good."""
    ids = [k for k in known if is_id(k)]
    return max(ids, key=_n) if ids else None


def start_good(scheduled: fprogramme.Session, starts: list[Change]) -> bool:
    """*(T1)* A scheduled talk's START past its clock (`talk_signal.over`) stays good until the room hears a later
    talk begin: no start heard since its slot opened, or one only (its own, late), unless that one was matched to
    another talk."""
    since = [c for c in starts if c.state == "talk" and c.by != "tap" and c.at >= scheduled.starts_at]
    if not since:
        return True
    return len(since) == 1 and (since[0].talk is None or since[0].talk == scheduled.id)


def overdue(scheduled: fprogramme.Session, at: dt.datetime, starts: list[Change]) -> bool:
    """*(T1)* A slot the room held (it says a talk is on) whose card comes anyway: open `HOLD_CAP_S` with no talk
    begin heard since it opened. A changeover the room missed (a first name, a bare "Thank you.") costs at most that
    long behind the clock, and a short slot half its length (its card must come while the slot is still on)."""
    ends = getattr(scheduled, "ends_at", None)
    cap = min(HOLD_CAP_S, (ends - scheduled.starts_at).total_seconds() / 2) if ends is not None else HOLD_CAP_S
    if (at - scheduled.starts_at).total_seconds() < cap:
        return False
    return not any(c.state == "talk" and c.by != "tap" and c.at >= scheduled.starts_at for c in starts)


def words(room: Room) -> str:
    """What the room says, for the models' clock note beside the programme; "" before it has said anything."""
    if room.since is None:
        return ""
    when = fprogramme.when_words(room.since)
    if room.state == "between":
        return f"The room: no talk under way since {when}."
    what = "a talk's question time" if room.state == "qa" else "a talk"
    named = room.title or (f"a talk by {room.speaker}" if room.speaker else "")
    heard = {"intro": "an introduction", "applause": "applause", "read": "the room's talk",
             "tap": "his own tap"}.get((room.begun_by if room.by == RESUMED else room.by) or "", "")
    return (f"The room: {what} under way since {when}" + (f" ({named})" if named else "")
            + (f", from {heard}" if heard else "") + ". Where the room and the programme differ, the room is right.")


# --- replay: the boundaries over a stored session, times only ---------------------------------------------------

def _wall(value: Any) -> dt.datetime | None:
    try:
        when = dt.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when if when is not None and when.tzinfo is not None else None


def replay(transcript: Iterable[dict[str, Any]], words_rows: Iterable[dict[str, Any]], read: Callable | None,
           programme: fprogramme.Programme | None, started: dt.datetime,
           taps: Iterable[dict[str, Any]] = ()) -> tuple[list[Change], list[Read]]:
    """The changes the room would have said over a session's stored lines (Atlas's final lines, the phone's taken
    words), in audio order, each at its own time (`emitted_at`, `said_at`; else `started` + its audio end); his `mode`
    events as taps at their time; reads by `read(lines, t) -> Read` when given (else cues alone, which never change
    the state). The changes and the reads. Nothing is written."""
    feed: list[tuple[float, int, Any]] = []
    for r in transcript:
        if r.get("final", True) and isinstance(r.get("text"), str):
            t = float(r.get("audio_end") or 0.0)
            feed.append((t, 0, (r["text"], _wall(r.get("emitted_at")) or started + dt.timedelta(seconds=t), True)))
    for r in words_rows:
        if r.get("row") == "words" and r.get("taken") and isinstance(r.get("text"), str):
            t = float(r.get("audio_end") or 0.0)
            at = _wall(r.get("said_at")) or _wall(r.get("at")) or started + dt.timedelta(seconds=t)
            feed.append((t, 0, (r["text"], at, False)))
    walls = sorted((at, t) for t, _, (_, at, _) in feed)
    for e in taps:                                        # his taps, placed on the audio clock by the nearest line
        at = _wall(e.get("at"))
        if e.get("mode") in ("talk", "casual") and at is not None and walls:
            near = min(walls, key=lambda w: abs((w[0] - at).total_seconds()))
            feed.append((near[1] + (at - near[0]).total_seconds(), 1, (e["mode"], at, e.get("talk"))))
    feed.sort(key=lambda x: (x[0], x[1]))
    room, out, reads = Room(), [], []
    for t, kind, item in feed:
        if kind == 1:
            change = room.tap(item[0], t, item[1], item[2] if isinstance(item[2], str) else None)
            out += [change] if change is not None else []
            continue
        text, at, window = item
        out += room.heard(text, t, at, programme, window)
        if read is not None and window and room.due(t):
            r = read(room.window(t), t)
            reads.append(r)
            out += room.read(r, programme)
    return out, reads


def taps_of(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """His taps among a session's events: every `mode` he set (a talk mode naming no talk too), none the room set."""
    return [e for e in events if e.get("kind") == "mode" and e.get("by") != "room"]


def add_parser(sub: Any) -> None:
    """`familiar room-talk replay <session-id>` (PROTOCOL.md, Day 2, T1)."""
    p = sub.add_parser("room-talk", help="(w22 T1) when the room heard talks begin and end; times only")
    acts = p.add_subparsers(dest="action", required=True)
    s = acts.add_parser("replay", help="the boundaries the room would have said over a stored session, times only")
    s.add_argument("session_id")
    s.add_argument("--reads", choices=("model", "fake", "off"), default="model",
                   help="who reads the room: Haiku (spends, about 30 cents a long day), the fake, or none (cues only)")
    s.add_argument("--taps", action="store_true", help="his START and END taps too (else the room's word alone)")


def cmd_room_talk(args: Any) -> int:
    """Prints each change as `HH:MM:SS  state  by  [programme talk: yes|no]  [record only]` on the conference's
    clock, then the reads and their cost. Never a word of the room, nor a name."""
    from familiar.store import Session
    session = Session.find(args.session_id)
    if session is None:
        print(f"familiar room-talk: no session {args.session_id!r}", file=sys.stderr)
        return 2
    started = _wall(session.meta.get("started_at")) or dt.datetime.now().astimezone()
    reader_ = ModelReader() if args.reads == "model" else FakeReader() if args.reads == "fake" else None
    try:
        programme = fprogramme.current()
    except Exception:                                     # noqa: BLE001 - no programme: no talk is matched
        programme = None
    taps = taps_of(session.rows("events.jsonl")) if args.taps else []
    changes, reads = replay(session.rows("transcript.jsonl"), session.rows("words.jsonl"),
                            reader_.read if reader_ is not None else None, programme, started, taps)
    for c in changes:
        local = c.at.astimezone(fprogramme.ZONE)
        talk = "" if c.state != "talk" or c.by == "tap" else f"  programme talk: {'yes' if c.talk else 'no'}"
        print(f"{local:%H:%M:%S}  {c.state:<8} by {c.by:<9}{talk}{'  record only' if c.record_only else ''}")
    usd = sum(r.usd for r in reads)
    failed = sum(1 for r in reads if not r.ok)
    print(f"reads {len(reads)} ({failed} failed), ${usd:.4f}; changes {len(changes)}")
    return 0
