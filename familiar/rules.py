"""(w15) The conference's rules for agents, in short: an agent shows a badge whenever it is active, so people nearby
know they may be recorded, and leaves any session whose speaker asks for no AIs (PROTOCOL.md, w15).

- **Asked on "no AIs", left by his tap.** `Watch` hears a speaker's request in what the room says (`no_ais.json`, the
  list the phone bundles too); the phone's own words, the transcript (event `no_ais_ask`) or the schedule, for a talk
  whose description asks for it, raise a card with LEAVE and STAY. Familiar never leaves on its own (Atin, Dec 3,
  9:16 AM: "those sorts of state change actions require user interface on a card"): his LEAVE takes the session off
  the record with reason `no_ais`, his STAY is logged (`no_ais_stay`). Everything before the leave stays a normal
  recording (8:22 AM: "keep it as a normal recording for everything prior to that"): nothing is sealed or struck.
- **The gap is the record.** `gaps()` gives a session's `no_ais` gaps from its events, from the leave to his return:
  the digest says each with its reason and times, and W14 Talks keeps nothing heard in one.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from familiar.protocol import now_local

NO_AIS = "no_ais"                          # the reason on the `ai_out` event
COMING = dt.timedelta(minutes=5)           # (review) a request this close before a talk's start is for that talk
BYS = ("phone", "server", "schedule", "tap")   # what raised the card (phone words, transcript, his day)
TALK_LEN = dt.timedelta(minutes=30)        # a talk with no end runs this long
HEARD_MAX = 80                             # characters of the words heard that the event keeps
TAIL_WORDS = 12                            # words of the line before that a phrase may begin in (review: 8 missed
#                                            28 of 1966 requests cut in two, 12 misses 3, none of them short)

_PHRASES = json.loads((Path(__file__).with_name("no_ais.json")).read_text())
_NORMALIZE = [(re.compile(p), r) for p, r in _PHRASES["normalize"]]
_PATTERNS = [re.compile(p) for p in _PHRASES["patterns"]]
BOUNDARY = "xx"                            # (review) `normalize`'s mark for a clause's end or a line's start


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "event": f"rules.{event}", **fields}), file=sys.stderr, flush=True)


# --- hearing the request ---------------------------------------------------------------------------------------------

def normalize(text: str) -> str:
    out = text.lower()
    for pattern, repl in _NORMALIZE:
        out = pattern.sub(repl, out)
    return out.strip()


def spoken(found: str) -> str:
    """(review) The words found, without `normalize`'s clause marks (`xx`, a sentence's end or a line's start)."""
    return " ".join(w for w in found.split() if w != BOUNDARY)


def heard(text: str) -> str | None:
    """The words of a request for no AIs in `text` (normalized, without its clause marks), or None."""
    said = normalize(text)
    for pattern in _PATTERNS:
        m = pattern.search(said)
        if m:
            return spoken(m.group(0))[:HEARD_MAX]
    return None


class Watch:
    """Hears a request across line breaks: each line is read with the last words of the line before, and a request
    already heard in those words is not heard again. `hear` is `heard` (no AIs) unless another is given."""

    def __init__(self, hear: Any = None) -> None:
        self.hear = hear or heard
        self.tail = ""

    def feed(self, text: str) -> str | None:
        line = normalize(text)
        if not line:
            return None
        found = self.hear(f"{self.tail} {line}".strip()) if self.tail else self.hear(line)
        if found is not None and self.tail and self.hear(self.tail) == found:
            found = None
        self.tail = " ".join(line.split()[-TAIL_WORDS:])
        return found

    def clear(self) -> None:
        self.tail = ""


# --- the talk under way ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Talk:
    title: str
    starts_at: dt.datetime
    ends_at: dt.datetime | None
    stage: str = ""
    no_ais: bool = False                  # its description marks it as without AIs

    @property
    def key(self) -> str:
        return f"{self.starts_at.isoformat()} {self.title}"

    @property
    def until(self) -> dt.datetime:
        return self.ends_at if self.ends_at is not None and self.ends_at > self.starts_at \
            else self.starts_at + TALK_LEN

    def as_dict(self) -> dict[str, Any]:
        return {"title": self.title, "stage": self.stage, "starts_at": self.starts_at.isoformat(),
                "ends_at": self.ends_at.isoformat() if self.ends_at is not None else None,
                "until": self.until.isoformat()}


def _aware(value: Any) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value if value.tzinfo is not None else value.astimezone()
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        when = dt.datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return when if when.tzinfo is not None else when.astimezone()


def marks_no_ais(description: str) -> bool:
    """A talk's description marks it as without AIs."""
    return bool(description) and heard(description) is not None


def people_talks(people: Any) -> list[Talk]:
    """Every talk in the people file (w6's `talks`), once each, in order of start."""
    if people is None:
        return []
    from familiar import people as fpeople

    seen: dict[tuple[str, str], Talk] = {}
    for person in getattr(people, "people", []):
        for t in fpeople.talks(person):
            start = _aware(t.get("starts_at"))
            if start is None:
                continue
            key = (t["starts_at"], t.get("title") or "")
            about = t.get("description") or ""
            talk = Talk(title=t.get("title") or "", starts_at=start, ends_at=_aware(t.get("ends_at")),
                        stage=t.get("stage") or "", no_ais=marks_no_ais(about))
            old = seen.get(key)
            if old is None or talk.no_ais > old.no_ais:
                seen[key] = Talk(talk.title, talk.starts_at, talk.ends_at, talk.stage,
                                 talk.no_ais or (old is not None and old.no_ais))
    return sorted(seen.values(), key=lambda t: t.starts_at)


def _my_pick(at: dt.datetime) -> Talk | None:
    """His pick under way at `at`, from W14 Day's my-day.json, when that module is here."""
    try:
        from familiar import myday  # type: ignore[attr-defined]
    except ImportError:
        return None
    try:
        item = myday.current(at)
    except Exception as e:  # his day is a help here, never a failure
        log("myday_error", error=repr(e))
        return None
    if item is None:
        return None
    return Talk(title=str(getattr(item, "title", "") or ""), starts_at=item.starts_at,
                ends_at=getattr(item, "until", None) or item.ends_at, stage=str(getattr(item, "stage", "") or ""))


def talk_at(at: dt.datetime, people: Any = None) -> Talk | None:
    """The talk a request at `at` is about: his pick from his day first, else the people file's. (review) A talk that
    starts within `COMING` after `at` comes first (back to back, the host asks for the session about to begin, not the
    one ending): his pick that starts then, else the people file's first to start then. *(review of 5f848f6)* Only when
    no talk is under way, or the coming one is on the stage of the talk under way: a talk starting elsewhere (or with
    no stage given) never takes a request said in the middle of this one. Else the
    talk under way: his pick, else the people file's talk that began last before `at` and has not ended."""
    pick = _my_pick(at)
    talks = people_talks(people) if pick is None else []
    on = [t for t in talks if t.starts_at <= at < t.until]
    under = pick or (on[-1] if on else None)

    def here(t: Talk) -> bool:
        return under is None or bool(t.stage and under.stage and t.stage == under.stage)

    coming = _my_pick(at + COMING)
    if coming is not None and coming.starts_at > at and here(coming):
        return coming
    soon = [t for t in talks if at < t.starts_at <= at + COMING and here(t)]
    if soon:
        return soon[0]
    return under


def marked_at(at: dt.datetime, people: Any) -> list[Talk]:
    """Talks under way at `at` whose description marks them as without AIs."""
    return [t for t in people_talks(people) if t.starts_at <= at < t.until and t.no_ais]


# --- the gap ---------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Gap:
    """One `no_ais` gap of a session: from `start` (his LEAVE: the `ai_out` event; *(Atin, Dec 3, 9:16 AM)* the time
    between the request and his tap is a normal recording, so the request's `requested_at` never starts it) to `end`
    (back on the record, or the stop; None while it lasts). `left_at` is the same time, kept for readers; `back` says
    `end` is his tap (`ai_in`). Nothing is recorded in it: off the record."""

    start: str
    left_at: str
    end: str | None
    by: str
    heard: str | None
    talk: dict[str, Any] | None
    back: bool = False

    def contains(self, at: str | None) -> bool:
        when = _aware(at)
        if when is None:
            return False
        start, end = _aware(self.start), _aware(self.end)
        return start is not None and start <= when and (end is None or when <= end)

    def hides(self, row: dict[str, Any], key: str = "emitted_at") -> bool:
        """Whether a row is inside the gap, by its time (`key`, else `at`). A transcript line (`audio_start`) never is:
        nothing said off the record is stored, and a line said before the leave and transcribed after it is a normal
        recording."""
        if isinstance(row.get("audio_start"), (int, float)):
            return False
        return self.contains(row.get(key) if row.get(key) is not None else row.get("at"))

    def as_dict(self) -> dict[str, Any]:
        return {"from": self.start, "left_at": self.left_at, "to": self.end, "back": self.back, "reason": NO_AIS,
                "by": self.by, "heard": self.heard, "talk": self.talk}


def gaps(events: Iterable[dict[str, Any]]) -> list[Gap]:
    """A session's `no_ais` gaps from its events, in order: each `ai_out` with reason `no_ais`, closed by the next
    `ai_in`, else by the last `stopped` after it (a session the server reopens stays out until his tap). (w15) One that
    comes while a plain pause is open (his LEAVE during a viewer's pause) starts the gap there."""
    out: list[Gap] = []
    open_: dict[str, Any] | None = None
    stopped_at: str | None = None
    for e in events:
        kind = e.get("kind")
        if kind == "ai_out" and open_ is None:
            open_, stopped_at = e, None
        elif kind == "ai_out" and open_ is not None and open_.get("reason") != NO_AIS and e.get("reason") == NO_AIS:
            open_ = e                                     # his LEAVE during a viewer's plain pause: the gap is his
        elif kind == "ai_in" and open_ is not None:
            if open_.get("reason") == NO_AIS:
                out.append(_gap(open_, str(e.get("at")), back=True))
            open_ = None
        elif kind == "stopped" and open_ is not None:
            stopped_at = str(e.get("at"))
    if open_ is not None and open_.get("reason") == NO_AIS:
        out.append(_gap(open_, stopped_at))
    return out


def _gap(e: dict[str, Any], end: str | None, *, back: bool = False) -> Gap:
    left = str(e.get("at"))
    return Gap(start=left, left_at=left, end=end, by=str(e.get("by") or "tap"),
               heard=e.get("heard") if isinstance(e.get("heard"), str) else None,
               talk=e.get("talk") if isinstance(e.get("talk"), dict) else None, back=back)


def session_gaps(session_dir: Path) -> list[Gap]:
    from familiar.store import EVENTS, read_jsonl

    return gaps(read_jsonl(session_dir / EVENTS))


def inside(found: list[Gap], at: str | None) -> bool:
    """Whether a moment (a row's `emitted_at` or `at`) is inside any gap."""
    return any(g.contains(at) for g in found)


def hidden(found: list[Gap], row: dict[str, Any], key: str = "emitted_at") -> bool:
    """Whether a row is inside any gap (`Gap.hides`)."""
    return any(g.hides(row, key) for g in found)


def visible(rows: Iterable[dict[str, Any]], found: list[Gap], key: str = "emitted_at") -> list[dict[str, Any]]:
    """The rows inside no gap (`hidden`)."""
    return [r for r in rows if not hidden(found, r, key)]


# --- for main's readers ---------------------------------------------------------------------------------------------

def chatham_spans(events: Iterable[dict[str, Any]], stopped_at: str | None = None) -> list[dict[str, str | None]]:
    """Kept for main's W13 and W14 readers (`talks.session_rules` calls it with these arguments, beside `gaps`): this
    head marks no Chatham House span, so there is none. W15's Chatham House card (head B) fills it."""
    return []
