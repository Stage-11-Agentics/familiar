"""(w16) The conference's programme: one model of it, read by every part that can be asked about the conference.

The programme is the schedule file (FAMILIAR_SCHEDULE, by default `schedule.json` beside FAMILIAR_PEOPLE: the
the event seat's crawl of the conference site) joined to the people file, or, without a schedule file, every talk in
the people file. `current()` reads both once and again only when a file changes, so a schedule pushed during the
conference is picked up with no restart.

What it gives:
- the model: `Programme` (days, sessions in order of start with their stage, kind, title, speakers and description;
  each speaker linked to their person in the people file);
- `block()`: the whole programme as text for a model request. It holds no clock word, so it is the same for every
  request until a file changes: put it early in a user turn, where the cache keeps it;
- `now_note(at)`: the part that changes: the date and time, what is on now, what is next, how the next day opens,
  his picks. Put it last, just before what he asked;
- `Programme.as_json()`: the programme as the phone keeps it (`GET /schedule`, PROTOCOL.md);
- `audit()`: the data checked against itself (`familiar programme check`).

Never in a canon's system prompt: both texts go in the user turn.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field, fields, is_dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Iterable

from familiar import people as fpeople
from familiar.protocol import EXIT_FAILED, EXIT_OK

ZONE = fpeople.TALK_ZONE                  # the conference's clock
UMBRELLA, HELD = "parallel", "tba"        # a row over several stages; a slot the site holds with nobody in it yet
NOT_ITEMS = (UMBRELLA, HELD)
LANDMARKS = ("checkin", "meal", "plenary", "social", "break")   # the frame of a day
KINDS = ("talk", "keynote", "lightning", "workshop", "panel", *LANDMARKS, *NOT_ITEMS)
KIND_WORDS = {"checkin": "check-in", HELD: "to be announced", "lightning": "lightning talks"}
WHOLE = "main hall"                       # a stage that is every stage
DEFAULT_LEN = dt.timedelta(minutes=30)    # a session with no end runs this long
ABOUT_WORDS = 130                         # a description in the text is cut to this many words
ABOUT_STEPS = (ABOUT_WORDS, 60, 25, 0)    # ... and to fewer, then none, while the whole text is over BLOCK_WORDS
BLOCK_WORDS = 6000                        # the text's most (the real programme is under 2,000): about 9,000 tokens
LINE_WORDS = 40                           # a session's line is cut to this many words
TITLE_WORDS = 14                          # a title in the clock note is cut to this many
SCOPES = ("all", "near")                  # the whole programme; or the day of `at` and the conference day after it
SCHEDULE_URL_ID = re.compile(r"/schedule/(\d+)\b")
HANDLE = re.compile(r"\s*@\S+")
CLOCK_24 = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")
HEAD = "[familiar: the programme]"
CLOCK_HEAD = "[familiar: the clock]"
SWITCH = "FAMILIAR_PROGRAMME"             # on: model requests carry the programme and the clock
PHONE_SWITCH = "FAMILIAR_SCHEDULE_PHONE"  # on: GET /schedule and `status.schedule`, for the phone's copy
GZIP_SWITCH = "FAMILIAR_SCHEDULE_GZIP"    # on: GET /schedule answers gzipped to a client that takes it
ON, OFF = ("on", "1", "yes", "true"), ("", "off", "0", "no", "false")   # unset is off in code, on in the deploy


def _switch(name: str) -> bool:
    value = (os.environ.get(name) or "").strip().lower()
    if value not in ON + OFF:
        raise ValueError(f"{name} must be on or off: {value!r}")
    return value in ON


def check() -> None:
    """Raises ValueError when a switch is set to anything but on or off (`serve` refuses to start)."""
    _switch(SWITCH)
    _switch(PHONE_SWITCH)
    _switch(GZIP_SWITCH)


def in_requests() -> bool:
    """Whether model requests carry the programme (FAMILIAR_PROGRAMME on); a bad value counts as off."""
    try:
        return _switch(SWITCH)
    except ValueError:
        return False


def for_phone() -> bool:
    """Whether the phone is served the programme (FAMILIAR_SCHEDULE_PHONE on); a bad value counts as off."""
    try:
        return _switch(PHONE_SWITCH)
    except ValueError:
        return False


def gzipped() -> bool:
    """Whether `GET /schedule` may answer gzipped (FAMILIAR_SCHEDULE_GZIP on); a bad value counts as off."""
    try:
        return _switch(GZIP_SWITCH)
    except ValueError:
        return False


def _aware(when: dt.datetime) -> dt.datetime:
    return when if when.tzinfo is not None else when.replace(tzinfo=ZONE)


def _clock(when: dt.datetime) -> str:
    """`5:00 PM`, on the conference's clock."""
    when = when.astimezone(ZONE)
    return f"{when.strftime('%I').lstrip('0')}:{when:%M} {when:%p}"


def _span(start: dt.datetime, end: dt.datetime | None) -> str:
    """`5:00–5:30 PM`, `11:30 AM–12:30 PM`, `5:00 PM` with no end."""
    if end is None:
        return _clock(start)
    a, b = _clock(start), _clock(end)
    return f"{a[:-3]}–{b}" if a[-2:] == b[-2:] else f"{a}–{b}"


def when_words(when: dt.datetime) -> str:
    """`Sun Dec 6, 3:00 PM`: a time with its weekday and date, on the conference's clock. Every programme item a model
    reads carries its day with its time, so the model never guesses the day."""
    local = when.astimezone(ZONE)
    return f"{local:%a %b} {local.day}, {_clock(local)}"


def _when_span(start: dt.datetime, end: dt.datetime | None) -> str:
    """`Sun Dec 6, 5:00–5:30 PM`, `Sun Dec 6, 5:00 PM` with no end."""
    local = start.astimezone(ZONE)
    return f"{local:%a %b} {local.day}, {_span(start, end)}"


_ROOM: dict[str, tuple[float, str]] = {}        # (w22 T1) what the room says, by live session: (when set, its words)
_ROOM_LOCK = threading.Lock()


def room_says(session: str, words: str | None) -> None:
    """(w22 T1) What the room says now in a live session (`familiar.room_talk.words`), for the clock note; None or ""
    when the session stops or the room has said nothing. The server sets it; requests read it from any thread."""
    with _ROOM_LOCK:
        if words:
            _ROOM[session] = (time.monotonic(), words)
        else:
            _ROOM.pop(session, None)


def room_words(session: str | None) -> str:
    """(w22 T1) What the room says in this live session; "" when it says nothing (or no session asks): one session's
    room never reaches another's requests."""
    with _ROOM_LOCK:
        said = _ROOM.get(session) if session else None
    return said[1] if said else ""


def _day_name(day: str | dt.date) -> str:
    """`Friday December 4`."""
    day = dt.date.fromisoformat(day) if isinstance(day, str) else day
    return f"{day:%A %B} {day.day}"


def _wall(day: str, hhmm: str) -> dt.datetime | None:
    m = CLOCK_24.match(hhmm or "")
    if not m:
        return None
    try:
        d = dt.date.fromisoformat(day)
        return dt.datetime(d.year, d.month, d.day, int(m[1]), int(m[2]), tzinfo=ZONE)
    except ValueError:
        return None


def _clip(text: str, words: int) -> str:
    """`text` cut to `words` words, and to 16 characters a word (one endless word is cut too)."""
    parts = text.split()
    out = " ".join(parts[:words])
    cut = len(parts) > words or len(out) > 16 * words
    return out[:16 * words] + ("…" if cut else "")


def _why(e: BaseException) -> str:
    """An error as a problem says it: its kind and its first words, never the file's contents at length."""
    return f"{type(e).__name__}: {str(e)[:200]}"


def _scrub(x: Any) -> Any:
    """`x` with every lone surrogate in its text replaced (JSON's `\ud83d`, an emoji cut in half): one such
    character would fail every encode, the phone's body and a model request among them."""
    if isinstance(x, str):
        return x if x.isascii() else x.encode("utf-8", "replace").decode("utf-8")
    if isinstance(x, tuple):
        return tuple(_scrub(v) for v in x)
    if isinstance(x, list):
        return [_scrub(v) for v in x]
    if isinstance(x, dict):
        return {_scrub(k): _scrub(v) for k, v in x.items()}
    if is_dataclass(x) and not isinstance(x, type):
        return replace(x, **{f.name: _scrub(getattr(x, f.name)) for f in fields(x) if f.init})
    return x


def text_version(block: str) -> str:
    """A name for a text a conversation carries (`Programme.text`): it changes when the text does, and only then
    (the programme's own `version` also changes with a speaker's page, which the text does not hold)."""
    return hashlib.sha256(block.encode("utf-8", "replace")).hexdigest()[:16]


def _plain(name: str) -> str:
    """A name as the site prints it, without a handle: `corwin @corwinashgrove` is `corwin`."""
    return " ".join(HANDLE.sub("", name).split())


# --- the model ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Speaker:
    """Someone on a session. `slug` is their entry in the people file, None when the file has nobody of that name."""

    name: str
    slug: str | None = None


@dataclass(frozen=True)
class Who:
    """A speaker as the people file knows them: enough to say who they are and to open their page."""

    slug: str
    name: str
    line: str = ""                         # who they are, in one line
    sounds_like: tuple[str, ...] = ()
    status: str | None = None              # `not coming`, `unconfirmed`; None when they are coming
    url: str | None = None                 # their profile on the conference site
    photo: bool = False
    sessions: tuple[str, ...] = ()         # ids of their sessions, in order of start
    person: dict[str, Any] | None = field(default=None, compare=False)   # as a `person` card carries them
    photo_url: str | None = None           # `/people/<slug>/photo` when that file exists

    def as_dict(self) -> dict[str, Any]:
        return {"slug": self.slug, "name": self.name, "line": self.line, "sounds_like": list(self.sounds_like),
                "status": self.status, "url": self.url, "photo": self.photo, "sessions": list(self.sessions),
                "person": self.person, "photo_url": self.photo_url}


@dataclass(frozen=True)
class Session:
    """One row of the programme. `id` is the ticket site's schedule number when it has one (`38`), else
    `<date>T<start>/<stage>`. Times are aware, on the conference's clock."""

    id: str
    starts_at: dt.datetime
    ends_at: dt.datetime | None
    title: str
    stage: str = ""
    kind: str = "talk"
    speakers: tuple[Speaker, ...] = ()
    description: str = ""
    url: str | None = None
    tags: tuple[str, ...] = ()
    going: int | None = None

    @property
    def date(self) -> str:
        return self.starts_at.astimezone(ZONE).date().isoformat()

    @property
    def start(self) -> str:
        return f"{self.starts_at.astimezone(ZONE):%H:%M}"

    @property
    def end(self) -> str | None:
        return f"{self.ends_at.astimezone(ZONE):%H:%M}" if self.ends_at is not None else None

    @property
    def until(self) -> dt.datetime:
        return self.ends_at if self.ends_at is not None and self.ends_at > self.starts_at \
            else self.starts_at + DEFAULT_LEN

    @property
    def landmark(self) -> bool:
        return self.kind in LANDMARKS

    @property
    def item(self) -> bool:
        """Whether it is something to go to: not an umbrella over several stages, nor an empty slot."""
        return self.kind not in NOT_ITEMS

    @property
    def slugs(self) -> tuple[str, ...]:
        return tuple(s.slug for s in self.speakers if s.slug)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.speakers)

    @property
    def label(self) -> str:
        """Who, for a session with speakers (`Caspian Feyre`, `corwin and Oriane de Valcourt`); else its title."""
        if self.speakers and not self.landmark:
            return " and ".join(self.names)
        return self.title or "(untitled)"

    @property
    def topic(self) -> str:
        """Its title, when that says more than who speaks: "" for `Lucan Thornbury`, `Towards Candid Self-Models` for
        `Delphine Quist: Towards Candid Self-Models` and `Mapping Dream Signals` for `Noor Weld on Mapping Dream
        Signals`."""
        title = (self.title or "").strip()
        if not title or not self.speakers or self.landmark:
            return ""
        known = [n for n in dict.fromkeys((*self.names, self.label)) if n]
        folded = title.casefold()
        if any(folded == n.casefold() or set(fpeople.words(title)) <= set(fpeople.words(n)) for n in known):
            return ""
        for name in sorted(known, key=len, reverse=True):
            if folded.startswith(name.casefold()):
                rest = title[len(name):]
                m = re.match(r"^\s*(?:[:\-–—]|on\b)\s*(.+)$", rest, re.S)
                if m:
                    return m[1].strip()
        return title

    def on_at(self, at: dt.datetime) -> bool:
        return self.starts_at <= _aware(at) < self.until

    def as_dict(self) -> dict[str, Any]:
        """The session as the phone keeps it (`GET /schedule`)."""
        return {"id": self.id, "date": self.date, "start": self.start, "end": self.end,
                "starts_at": self.starts_at.isoformat(),
                "ends_at": self.ends_at.isoformat() if self.ends_at is not None else None,
                "stage": self.stage, "kind": self.kind, "title": self.title, "label": self.label,
                "topic": self.topic, "speakers": [{"name": s.name, "slug": s.slug} for s in self.speakers],
                "description": self.description, "url": self.url, "tags": list(self.tags), "going": self.going}


@dataclass(frozen=True)
class Programme:
    """The whole programme: every row in order of start, and the speakers the people file knows."""

    sessions: tuple[Session, ...] = ()
    who: dict[str, Who] = field(default_factory=dict)
    read: str = ""                         # when the schedule was read from its source, as the file writes it
    source: str = ""                       # where it was read from
    origin: str = ""                       # `schedule`, `people` (the people file's talks), or "" when there is none
    problems: tuple[str, ...] = ()         # why a file could not be read

    def __bool__(self) -> bool:
        return bool(self.sessions)

    @property
    def items(self) -> list[Session]:
        """The sessions to go to, in order of start (umbrellas and empty slots left out)."""
        return [s for s in self.sessions if s.item]

    @property
    def days(self) -> list[str]:
        return sorted({s.date for s in self.sessions})

    def day(self, date: str, held: bool = False) -> list[Session]:
        """One day's sessions in order of start; with `held`, its "to be announced" slots too."""
        return [s for s in self.sessions if s.date == date and (s.item or (held and s.kind == HELD))]

    def by_id(self, ident: str) -> Session | None:
        return next((s for s in self.sessions if s.id == str(ident)), None)

    # --- by the clock ---

    def on(self, at: dt.datetime) -> list[Session]:
        """Everything running at `at`, in order of start then stage."""
        return [s for s in self.items if s.on_at(at)]

    def next(self, at: dt.datetime) -> list[Session]:
        """The next sessions to start after `at` on `at`'s day: every one that starts at that time."""
        at = _aware(at)
        day = at.astimezone(ZONE).date().isoformat()
        later = [s for s in self.day(day) if s.starts_at > at]
        return [s for s in later if s.starts_at == later[0].starts_at]

    def first_speakers(self, date: str) -> list[Session]:
        """The day's first sessions with a named speaker: every one at the earliest such start."""
        named = [s for s in self.day(date) if s.speakers and not s.landmark]
        return [s for s in named if s.starts_at == named[0].starts_at]

    def rounds(self, date: str) -> list[list[Session]]:
        """The day's rounds of talks: each start time at which a talk begins, with every session on a stage then."""
        out: dict[dt.datetime, list[Session]] = {}
        for s in self.day(date):
            if s.kind in ("talk", "lightning", "workshop", "panel"):
                out.setdefault(s.starts_at, []).append(s)
        return [out[k] for k in sorted(out)]

    # --- as text for a model ---

    def text(self, scope: str = "all", at: dt.datetime | None = None, event: str = "") -> str:
        """The programme as a model reads it: a heading that says how to read it, then each day, one line a session
        (time · stage · kind · who: title) with its description under it. No clock word, so it is the same for every
        request. `scope` near: only the day of `at` and the conference day after it. Empty with no programme."""
        days = self.days
        if scope == "near":
            today = _aware(at if at is not None else dt.datetime.now(ZONE)).astimezone(ZONE).date().isoformat()
            ahead = [d for d in days if d >= today]
            days = ahead[:2] if ahead and ahead[0] == today else ahead[:1]
        if not days:
            return ""
        whole = len(days) == len(self.days)
        what = f"The programme of {event}" if event else "The conference's programme"
        if not whole:
            what += f" for {' and '.join(_day_name(d) for d in days)} (it runs {_day_name(self.days[0])} to " \
                    f"{_day_name(self.days[-1])})"
        out = [HEAD,                                      # when the site was read is the clock's: it changes each crawl
               f"{what}. All times are Pacific. One line a session: weekday, date and time · stage · kind · who: "
               "title, with its description under it where the site gives one. Sessions at the same time on different "
               "stages run in parallel; a round of talks is one time slot across the stages. \"To be announced\" is a "
               "slot the site holds with no speaker yet. A speaker with no title has not given one. The programme can "
               "change on the day: when the room says otherwise, the room is right."]
        def listed(about: int) -> list[str]:
            lines: list[str] = []
            for day in days:
                lines += ["", _day_name(day)]
                for s in self.sessions:
                    if s.date != day or (s.kind == UMBRELLA and not s.description):
                        continue                          # an umbrella is a line only when the site says what it is
                    lines.append(_line(s))
                    if s.description and about:
                        lines.append(f"    About: {_clip(' '.join(s.description.split()), about)}")
            return lines

        def words(lines: list[str]) -> int:
            return sum(len(x.split()) for x in lines)

        lines: list[str] = []
        for about in ABOUT_STEPS:                         # descriptions give way first, so the text stays bounded
            lines = listed(about)
            if words(lines) <= BLOCK_WORDS:
                break
        else:                                             # still too long with none: the first sessions that fit
            kept, room = [], BLOCK_WORDS
            for k, x in enumerate(lines):
                room -= len(x.split())
                if room < 0:
                    left = sum(1 for y in lines[k:] if " · " in y)
                    kept.append(f"({left} more sessions are not listed: the programme is too long to carry whole.)")
                    break
                kept.append(x)
            lines = kept
        return "\n".join(out + lines)

    def clock(self, at: dt.datetime, picks: Iterable[Any] = (), room: str | None = None) -> tuple[str, str]:
        """What changes with the clock, in two parts: the time (`It is Friday December 4, 5:12 PM Pacific.`), and
        what follows from it (what is on now, what is next, how the next day opens, his picks still to come), which
        stays the same until a session starts or ends. `picks`: his picked items (`familiar.myday`). The second part
        is empty with no programme. *(w22 T1)* `room`: the asking session, whose room's word (`room_says`) follows
        what is on now."""
        at = _aware(at)
        local = at.astimezone(ZONE)
        time_line = f"It is {_day_name(local.date())}, {_clock(local)} Pacific."
        days = self.days
        if not days:
            return time_line, ""
        picks = list(picks)
        picked = {str(getattr(p, "id", p)) for p in picks}
        today = local.date().isoformat()
        parts: list[str] = []
        own_on = [_own_brief(p) for p in picks if _own(p) and _runs(p, at)]   # his own item, while it runs
        room = room_words(room)                           # (w22 T1) what the room says, beside the programme
        if today in days:
            parts.append(f"It is day {days.index(today) + 1} of {len(days)} of the conference.")
            on = [_brief(s, picked, until=True) for s in self.on(at)] + own_on
            parts.append("On now: " + "; ".join(on) + "." if on else "Nothing is on right now.")
            parts.append(room)
            room = ""
            nxt = self.next(at)
            if nxt:
                parts.append(f"Next, at {when_words(nxt[0].starts_at)}: "
                             + "; ".join(_brief(s, picked) for s in nxt) + ".")
                first = self.first_speakers(today)
                if first and first[0].starts_at > nxt[0].starts_at:
                    parts.append(f"Today's first speaker, at {when_words(first[0].starts_at)}: "
                                 + "; ".join(_brief(s, picked, kind=True) for s in first) + ".")
            else:
                parts.append("Nothing more is on the programme today.")
        elif today < days[0]:
            parts.append("The conference has not started.")
        elif today > days[-1]:
            parts.append(f"The conference ended on {_day_name(days[-1])}.")
        else:
            parts.append("Nothing is on the programme today.")
        if own_on and today not in days:
            parts.append("On now: " + "; ".join(own_on) + ".")
        parts.append(room)
        ahead = next((d for d in days if d > today), None)
        if ahead is not None:
            parts.append(self._opening(ahead, today, picked))
        mine = self._picks_line(picks, at, today, ahead)
        if mine:
            parts.append(mine)
        if self.read and self.origin == "schedule":       # said here, not in the block: a new crawl re-sends no block
            parts.append(f"The programme is as its site listed it on {_read_words(self.read)}.")
        return time_line, " ".join(p for p in parts if p)

    def note(self, at: dt.datetime, picks: Iterable[Any] = (), room: str | None = None) -> str:
        """`clock` as one block for a user turn; empty with no programme."""
        time_line, body = self.clock(at, picks, room)
        return f"{CLOCK_HEAD} {time_line} {body}" if body else ""

    def _opening(self, day: str, today: str, picked: set[str]) -> str:
        """How `day` opens: its first session, its first speaker, its first round of talks."""
        sessions = self.day(day)
        if not sessions:
            return ""
        tomorrow = (dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat()
        name = (f"Tomorrow, {_day_name(day)}," if day == tomorrow else f"{_day_name(day)}")
        first = sessions[0]
        out = [f"{name} opens with {first.label} at {when_words(first.starts_at)}."]
        speakers = self.first_speakers(day)
        if speakers:
            word = "Its first speaker" if len(speakers) == 1 else "Its first speakers"
            out.append(f"{word}, at {when_words(speakers[0].starts_at)}: "
                       + "; ".join(_brief(s, picked, kind=True) for s in speakers) + ".")
        rounds = self.rounds(day)
        if rounds and (not speakers or rounds[0][0].starts_at != speakers[0].starts_at):
            out.append(f"Its first round of talks, at {when_words(rounds[0][0].starts_at)}: "
                       + "; ".join(_brief(s, picked) for s in rounds[0]) + ".")
        return " ".join(out)

    def _picks_line(self, picks: list[Any], at: dt.datetime, today: str, ahead: str | None) -> str:
        """His picks, in order of start: those still to come today and on the next conference day, then those of
        today that have started (one that is running and said under "On now" is not said twice). A pick of the
        programme is said as the programme has it now (a session moved since he picked it has its new time and
        stage); an item of his own, and a pick the programme no longer lists (said so), as his day saved it."""
        coming: list[tuple[dt.datetime, str]] = []
        earlier: list[tuple[dt.datetime, str]] = []
        for p in picks:
            gone = False
            if not _own(p):
                now = self.by_id(str(getattr(p, "id", "")))
                gone = now is None
                p = p if gone else now
            start, label = getattr(p, "starts_at", None), getattr(p, "label", "")
            if start is None or not label:
                continue
            day = start.astimezone(ZONE).date().isoformat()
            over = start <= at
            if day not in ((today,) if over else (today, ahead)) or (over and not gone and _runs(p, at)):
                continue
            when = when_words(start)
            tags = [when, _clip(getattr(p, "stage", ""), 8), "not on the programme now" if gone else ""]
            (earlier if over else coming).append((start, f"{label} ({', '.join(t for t in tags if t)})"))
        said = [f"{head}: " + "; ".join(text for _, text in sorted(rows, key=lambda r: r[0])) + "."
                for head, rows in (("His picks still to come", coming), ("His picks earlier today", earlier)) if rows]
        return " ".join(said)

    # --- for the phone ---

    @cached_property
    def _body(self) -> dict[str, Any]:
        return {"zone": ZONE.key, "read": self.read, "source": self.source,
                "days": [{"date": d, "name": _day_name(d), "sessions": [s.as_dict() for s in self.day(d, held=True)]}
                         for d in self.days],
                "speakers": [w.as_dict() for w in sorted(self.who.values(), key=lambda w: w.name.casefold())]}

    @cached_property
    def version(self) -> str:
        """The content's name: it changes when anything in the programme does, and only then."""
        return hashlib.sha256(json.dumps(self._body, sort_keys=True, ensure_ascii=False).encode("utf-8")
                              ).hexdigest()[:16]

    def as_json(self, event: str = "") -> dict[str, Any]:
        """The programme as the phone keeps it (`GET /schedule`, PROTOCOL.md)."""
        return {"version": self.version, "event": event, **self._body}


def _read_words(read: str) -> str:
    """`2026-12-02 22:55 PST` as `Wednesday December 2, 10:55 PM`; anything else as it is written."""
    m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})", read)
    if not m:
        return read.strip()
    try:
        when = dt.datetime.combine(dt.date.fromisoformat(m[1]), dt.time(int(m[2]), int(m[3])), ZONE)
    except ValueError:
        return read.strip()
    return f"{_day_name(when.date())}, {_clock(when)}"


def _kind_word(s: Session) -> str:
    """The kind as the text says it, empty where the title already does (`Check-in`, `Break`, `Lightning talks`)."""
    word = KIND_WORDS.get(s.kind, s.kind)
    plain = re.sub(r"[^a-z]", "", s.title.casefold())
    return "" if plain.startswith(re.sub(r"[^a-z]", "", word)) or plain == s.kind else word


def _line(s: Session) -> str:
    """`Fri Dec 4, 5:10–5:40 PM · Stage 1 · talk · Teodor Kask: Salt and Signal ...`."""
    if s.kind == HELD:
        what = "to be announced"
    elif s.speakers and not s.landmark:
        what = f"{s.label}: {s.topic}" if s.topic else s.label
    else:
        what = s.title or "(untitled)"
    kind = _kind_word(s) if s.kind != HELD else ""
    return " · ".join(x for x in (_when_span(s.starts_at, s.ends_at), _clip(s.stage, 8) or "-", kind,
                                  _clip(what, LINE_WORDS)) if x)


def _own(p: Any) -> bool:
    """Whether a pick is an item of his own (`familiar.myday`: `kind` `own`), which no programme lists."""
    return getattr(p, "kind", "") == "own"


def _runs(p: Any, at: dt.datetime) -> bool:
    start, end = getattr(p, "starts_at", None), getattr(p, "ends_at", None)
    return start is not None and start <= at < (end if end is not None and end > start else start + DEFAULT_LEN)


def _own_brief(p: Any) -> str:
    """His own item inside a sentence: `Coffee with Ada (his own, Lobby, until 4:30 PM)`."""
    stage, end = getattr(p, "stage", ""), getattr(p, "ends_at", None)
    tags = ["his own", _clip(stage, 8) if stage else "", f"until {when_words(end)}" if end is not None else ""]
    return f"{_clip(getattr(p, 'label', '') or '(untitled)', TITLE_WORDS)} ({', '.join(t for t in tags if t)})"


def _brief(s: Session, picked: set[str] = frozenset(), until: bool = False, kind: bool = False) -> str:
    """A session inside a sentence: `Teodor Kask, "Salt and Signal ..." (Stage 1, until 5:40 PM)`."""
    what = s.label + (f', "{_clip(s.topic, TITLE_WORDS)}"' if s.topic else "")
    tags = [s.kind if kind and s.kind not in ("talk", *LANDMARKS) else "",
            s.stage if s.stage and not (s.landmark and s.stage.casefold() == WHOLE) else "",
            f"until {when_words(s.until)}" if until else "",
            "his pick" if s.id in picked else ""]
    tags = [t for t in tags if t]
    return what + (f" ({', '.join(tags)})" if tags else "")


# --- reading the files ----------------------------------------------------------------------------------------------

def schedule_path() -> Path | None:
    """FAMILIAR_SCHEDULE, else `schedule.json` beside FAMILIAR_PEOPLE, there or not (a file that goes and comes
    back in a push is one programme's, not two), else None."""
    named = os.environ.get("FAMILIAR_SCHEDULE")
    if named:
        return Path(named).expanduser()
    people = os.environ.get("FAMILIAR_PEOPLE")
    return Path(people).expanduser().parent / "schedule.json" if people else None


def people_path() -> Path | None:
    named = os.environ.get("FAMILIAR_PEOPLE")
    return Path(named).expanduser() if named else None


def _stamp(path: Path | None) -> tuple[int, int]:
    """What changes when the file does: its time of change and its size; (-1, -1) when it cannot be read."""
    if path is None:
        return (0, 0)
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (-1, -1)


@dataclass
class Good:
    """What each file gave when it last read whole. A file that is broken at a later read stands on this alone, so
    a broken schedule never holds a people file pushed meanwhile, nor a broken people file the schedule."""

    data: Any = None                       # the schedule file's JSON, when it gave sessions
    roster: fpeople.People | None = None   # the people file


_CACHE: dict[tuple[str, str], tuple[tuple[tuple[int, int], ...], Programme, Good]] = {}
_LOADED: Programme | None = None          # what `current()` last returned for the environment's own files
_READ_LOCK = threading.Lock()             # one read of the files at a time


def current(schedule: Path | None = None, people: Path | None = None) -> Programme:
    """The programme now: the schedule file's sessions joined to the people file, else every talk in the people file
    (the same talk of two speakers once). Empty, with `problems`, when neither can be read; it never raises. Read
    again only when a file changes. A file read again that is broken (caught half-written, emptied, the wrong
    shape) or gone costs only itself: what that file gave when it last read whole stands, joined to the other file
    as it is now. With both broken, or a programme that does not render, the one read before stands whole."""
    global _LOADED
    own = schedule is None and people is None
    schedule = schedule if schedule is not None else schedule_path()
    people = people if people is not None else people_path()
    key = (str(schedule or ""), str(people or ""))
    photos = people.parent / "photos" if people is not None else None   # a photo that arrives changes a page
    def stamp() -> tuple[tuple[int, int], ...]:
        return (_stamp(schedule), _stamp(people), _stamp(photos))

    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp():
        programme = hit[1]
    else:
        # One reader at a time (the route, the watch, a turn and his day ask from several threads): the rest take
        # what it read, and what each file last gave whole (`good`) is never written by two at once.
        with _READ_LOCK:
            hit, now = _CACHE.get(key), stamp()
            if hit is not None and hit[0] == now:
                programme = hit[1]
            else:
                held, good = (hit[1], hit[2]) if hit is not None else (Programme(), Good())
                programme = read(schedule, people, good)
                if held and _broken(programme, held):
                    print(f"familiar programme: the one read before stands ({len(held.sessions)} sessions, version "
                          f"{held.version})", file=sys.stderr)
                    programme = held
                elif held and programme.problems and (programme.version, programme.text()) == (held.version,
                                                                                               held.text()):
                    programme = held                      # a broken file with nothing new beside it: as it was
                _CACHE[key] = (now, programme, good)
    if own:
        _LOADED = programme
    return programme


def _broken(new: Programme, held: Programme) -> bool:
    """Whether a programme read again is no programme where one was held: nothing of it rendered, or the schedule
    that gave the held one its sessions gives none now and none read before stands for it."""
    return (bool(held) and not new) or (held.origin == "schedule" and new.origin != "schedule")


def loaded_version() -> str | None:
    """The version of the programme `current()` last read for the environment's files, None when there is none.
    It touches no file."""
    return _LOADED.version if _LOADED else None


def status_version() -> str | None:
    """`status.schedule`: `loaded_version()` while the phone is served the programme, else None. For a message sent
    every second: it touches no file."""
    return loaded_version() if for_phone() else None


def read(schedule: Path | None, people: Path | None, good: Good | None = None) -> Programme:
    """`current` without its memory, but for `good`: what each file gave when it last read whole, which stands for a
    file that is broken now, and which a read that renders brings up to date. It never raises: files of any shape
    are a problem said, and a programme that does not render (its texts, its clock, the phone's copy) is none."""
    try:
        programme, data, roster = _read(schedule, people, good or Good())
        try:
            _ = programme.version                         # every text of it, encoded
        except UnicodeEncodeError:
            programme = _scrub(programme)
        programme.version, programme.text(), programme.clock(dt.datetime.now(ZONE))   # it renders, or it is none
        if good is not None:
            good.data, good.roster = data, roster
        return programme
    except Exception as e:                                # noqa: BLE001 - never a failed request for a bad file
        problem = f"programme not read: {_why(e)}"
        print(f"familiar programme: {problem}", file=sys.stderr)
        return Programme(problems=(problem,))


def _read(schedule: Path | None, people: Path | None, good: Good) -> tuple[Programme, Any, fpeople.People | None]:
    """The programme, and what it was made of for the next read's `good`: the schedule's JSON that gave its sessions
    (None when the people file's talks did) and the people file."""
    problems: list[str] = []
    stands = "; the one read before stands"
    roster = None
    if people is not None:
        try:
            roster = fpeople.load(people)
        except Exception as e:                            # noqa: BLE001 - whatever is wrong with it
            roster = good.roster
            problems.append(f"people file not read: {_why(e)}" + (stands if roster is not None else ""))
    sessions: list[Session] = []
    data: Any = None
    if schedule is not None:
        try:
            data = json.loads(schedule.read_text(encoding="utf-8"))
            sessions = from_schedule(data, roster)
            if not sessions:
                problems.append(f"schedule holds no session ({schedule})")
        except FileNotFoundError:                         # no schedule file: the people file's talks,
            if good.data is not None:                     # but one that goes in a push is one programme's, not two
                problems.append(f"schedule gone ({schedule})")
        except Exception as e:                            # noqa: BLE001 - whatever is wrong with it
            problems.append(f"schedule not read ({schedule}): {_why(e)}")
            sessions = []
        if not sessions:
            data = good.data
            if data is not None:                          # the schedule read before, and the people file as it is now
                sessions = from_schedule(data, roster)
                problems[-1] += stands if sessions else ""
    meta = data if sessions and isinstance(data, dict) else {}
    origin = "schedule" if sessions else ""
    if not sessions:
        data = None
        if roster is not None:
            sessions = from_people(roster)
            origin = "people" if sessions else ""
    for problem in problems:
        print(f"familiar programme: {problem}", file=sys.stderr)
    sessions.sort(key=lambda s: (s.starts_at, s.stage, s.id))
    return Programme(sessions=tuple(sessions), who=_who(sessions, roster),
                     read=str(meta.get("crawled") or "").strip(), source=str(meta.get("source") or "").strip(),
                     origin=origin, problems=tuple(problems)), data, roster


def _strings(value: Any) -> list[str]:
    return [x for x in value if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _printed_names(row: dict[str, Any]) -> list[str]:
    """The names the site prints on a session: its `people`, then its `hosts` (one string may hold several, by
    commas), handles dropped, each once."""
    out: list[str] = []
    for name in _strings(row.get("people")) + [h for hosts in _strings(row.get("hosts")) for h in hosts.split(",")]:
        name = _plain(name)
        if name and name.casefold() not in {o.casefold() for o in out}:
            out.append(name)
    return out


def _same(printed: str, slug: str, person: dict[str, Any] | None) -> bool:
    """Whether a printed name is the person of `slug`: its words are within the person's name or slug, or the
    other way (`Dunmore` is Emeric Dunmore; `Ansel Vantongeren` is ansel-corin-vantongeren)."""
    said = set(fpeople.words(printed))
    if not said:
        return False
    forms = [set(slug.split("-"))]
    if person is not None:
        forms += [set(fpeople.words(str(person.get(k) or ""))) for k in ("name", "shown_as")]
    return any(form and (said <= form or form <= said) for form in forms)


def names_read(row: dict[str, Any], roster: fpeople.People | None
               ) -> tuple[dict[str, list[str]], list[tuple[str, str | None]]]:
    """The names the site prints on a session, read against its `slugs`: each slug with every printed name that is
    that person (`Ada Field` and `Ada @field` are one), then the printed names that are none of them, each with the
    slug of the people file's one entry of exactly that name (None when there is none, or several). A name whose
    entry is already among the slugs, or was already named, is that person again and is left out."""
    printed = _printed_names(row)
    theirs: dict[str, list[str]] = {}
    for slug in dict.fromkeys(_strings(row.get("slugs"))):
        person = roster.by_slug.get(slug) if roster is not None else None
        theirs[slug] = [n for n in printed if _same(n, slug, person)]
        printed = [n for n in printed if n not in theirs[slug]]
    others: list[tuple[str, str | None]] = []
    for name in printed:
        named = [p for p in roster.people if str(p.get("name") or "").strip().casefold() == name.casefold()] \
            if roster is not None else []
        slug = str(named[0]["slug"]) if len(named) == 1 else None
        if slug is not None and (slug in theirs or any(s == slug for _, s in others)):
            continue
        others.append((name, slug))
    return theirs, others


def speakers_of(row: dict[str, Any], roster: fpeople.People | None) -> tuple[Speaker, ...]:
    """A session's speakers, each person once: each of its `slugs` as the people file names them, then any printed
    name that is none of those, linked to the people file's one entry of exactly that name when there is one."""
    out: list[Speaker] = []
    theirs, others = names_read(row, roster)
    for slug, said in theirs.items():
        person = roster.by_slug.get(slug) if roster is not None else None
        if person is not None:
            name = " ".join(str(person.get("shown_as") or person.get("name")).split())
        else:
            name = said[0] if said else slug.replace("-", " ").title()
        out.append(Speaker(name=name, slug=slug if person is not None or roster is None else None))
    out += [Speaker(name=name, slug=slug) for name, slug in others]
    return tuple(out)


def from_schedule(data: Any, roster: fpeople.People | None) -> list[Session]:
    """The schedule file's sessions, each a `Session`; a row with no real date and start is left out."""
    rows = data.get("sessions") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError("no `sessions` list")
    out: list[Session] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or "")
        start = _wall(day, str(row.get("start") or ""))
        if start is None:
            continue
        end = _wall(day, str(row.get("end") or ""))
        stage = str(row.get("stage") or "").strip()
        ident = str(row["id"]) if isinstance(row.get("id"), (int, str)) and not isinstance(row.get("id"), bool) \
            and str(row.get("id")).strip() else f"{day}T{start:%H:%M}/{stage}"
        kind = str(row.get("kind") or "talk").strip().lower()
        text = row.get("description") if isinstance(row.get("description"), str) else ""
        going = row.get("going")
        out.append(Session(
            id=ident, starts_at=start, ends_at=end if end and end > start else None,
            title=" ".join(str(row.get("title") or "").split()), stage=stage, kind=kind,
            speakers=speakers_of(row, roster) if kind not in NOT_ITEMS else (),
            description="\n\n".join(" ".join(p.split()) for p in text.split("\n\n") if p.strip()),
            url=row["url"].strip() if isinstance(row.get("url"), str) and row["url"].strip() else None,
            tags=tuple(_strings(row.get("tags"))),
            going=going if isinstance(going, int) and not isinstance(going, bool) else None))
    return out


def from_people(roster: fpeople.People) -> list[Session]:
    """Every talk in the people file, the same talk of two speakers once (no schedule file)."""
    found: dict[str, Session] = {}
    for person in roster.people:
        if fpeople.is_attendee(person):
            continue
        raw = {str(t.get("url")): t for t in fpeople._list(person.get("talks")) if isinstance(t, dict)}
        for talk in fpeople.talks(person):
            start = dt.datetime.fromisoformat(talk["starts_at"])
            end = dt.datetime.fromisoformat(talk["ends_at"]) if talk.get("ends_at") else None
            url = talk.get("url")
            m = SCHEDULE_URL_ID.search(url or "")
            ident = m[1] if m else f"{start.date().isoformat()}T{start:%H:%M}/{talk['stage']}"
            name = " ".join(str(person.get("shown_as") or person.get("name")).split())
            me = Speaker(name=name, slug=str(person["slug"]))
            if ident in found:
                old = found[ident]
                found[ident] = replace(old, speakers=old.speakers + (me,))
                continue
            found[ident] = Session(id=ident, starts_at=start, ends_at=end, title=talk["title"] or name,
                                   stage=talk["stage"], kind=str(raw.get(str(url), {}).get("kind") or "talk").lower(),
                                   speakers=(me,), description=str(talk.get("description") or ""), url=url)
    return list(found.values())


def _who(sessions: list[Session], roster: fpeople.People | None) -> dict[str, Who]:
    """Each speaker the people file knows, with their sessions in order of start."""
    if roster is None:
        return {}
    theirs: dict[str, list[str]] = {}
    for s in sorted(sessions, key=lambda s: (s.starts_at, s.stage, s.id)):
        for slug in dict.fromkeys(s.slugs):               # a session once, however its speakers were named
            theirs.setdefault(slug, []).append(s.id)
    out: dict[str, Who] = {}
    for slug, ids in theirs.items():
        person = roster.by_slug.get(slug)
        if person is None:
            continue
        profile = fpeople.site_profile(person) or {}
        line = profile.get("line") or " ".join(fpeople.text_field(person, "listed_as").split())
        try:
            card = roster.card(person, heard="mentioned")
        except Exception as e:                            # noqa: BLE001 - one entry never costs the programme
            print(f"familiar programme: no page for {slug}: {e!r}", file=sys.stderr)
            card = {}
        out[slug] = Who(slug=slug, name=" ".join(str(person.get("shown_as") or person.get("name")).split()),
                        line=line, sounds_like=tuple(fpeople.sounds_like(person)), status=fpeople.status(person)[0],
                        url=profile.get("url") or None, photo=card.get("photo_url") is not None,
                        sessions=tuple(ids), person=card.get("person"), photo_url=card.get("photo_url"))
    return out


# --- the two texts, for any request ---------------------------------------------------------------------------------

def event() -> str:
    """FAMILIAR_EVENT, spaces collapsed; empty when unset."""
    return " ".join((os.environ.get("FAMILIAR_EVENT") or "").split())


def block(scope: str = "all", at: dt.datetime | None = None) -> str:
    """The programme as text for a user turn; "" when there is none or FAMILIAR_PROGRAMME is off. The same for
    every request until a file changes, so it belongs early in the turn, where the cache keeps it."""
    return current().text(scope, at, event()) if in_requests() else ""


def his_picks() -> list[Any]:
    """His picked items (`familiar.myday`'s my-day.json); empty when it cannot be read."""
    try:
        from familiar import myday  # myday reads the programme through this module
        return list(myday.load().picks)
    except Exception:                                     # noqa: BLE001 - picks not read cost their line, never the note
        return []


def now_note(at: dt.datetime, picks: bool = True) -> str:
    """What changes with the clock, for the end of a user turn: the date and time, what is on now and next, how the
    next conference day opens and, with `picks`, his picks still to come (marked `his pick` where named). "" when
    there is no programme or FAMILIAR_PROGRAMME is off."""
    return current().note(at, his_picks() if picks else ()) if in_requests() else ""


def for_request(personal: bool = True) -> tuple[Programme, list[Any]]:
    """What a model request reads: the programme and, in a personal session, his picks; an empty programme with
    FAMILIAR_PROGRAMME off. It reads files: never call it on the event loop."""
    programme = current() if in_requests() else Programme()
    return programme, (his_picks() if programme and personal else [])


def for_turn(at: dt.datetime, personal: bool = True, room: str | None = None) -> tuple[str, str]:
    """Both texts for a request of one turn (a direct question, `more`): the programme, for a cached block of its
    own, and the clock note with his picks (a personal session's only), for the end of the turn. Two empty strings
    with no programme or FAMILIAR_PROGRAMME off. It reads files: never call it on the event loop. *(w22 T1)* `room`:
    the asking session, whose room's word the note carries."""
    programme, picks = for_request(personal)
    return (programme.text(event=event()), programme.note(at, picks, room)) if programme else ("", "")


# --- for the phone: GET /schedule -------------------------------------------------------------------------------------

WATCH_S = 20.0                            # how often the server looks whether a file changed
_WIRE: dict[tuple[str, str, bool], bytes] = {}   # GET /schedule's body for the newest version: plain, and gzipped
_WIRE_LOCK = threading.Lock()


def wire(programme: Programme, name: str = "", packed: bool = False) -> bytes:
    """The body of `GET /schedule` for this programme and event name: its JSON, or with `packed` that gzipped. Made
    once for a version and kept until another is asked for, so a fetch costs no second pass over 200 KB."""
    key = (programme.version, name, packed)
    with _WIRE_LOCK:
        body = _WIRE.get(key)
    if body is None:                                      # made outside the lock: a second maker costs only its time
        body = (gzip.compress(wire(programme, name), 6, mtime=0) if packed
                else json.dumps(programme.as_json(name), ensure_ascii=False).encode("utf-8"))
        with _WIRE_LOCK:                                  # fetches come from several threads at once
            for old in [k for k in _WIRE if k[:2] != key[:2]]:
                del _WIRE[old]
            _WIRE[key] = body
    return body


def takes_gzip(accept: str) -> bool:
    """Whether an `Accept-Encoding` header names gzip with a weight above zero."""
    for part in accept.split(","):
        coding, _, weight = part.partition(";")
        if coding.strip().lower() in ("gzip", "x-gzip"):
            q = weight.replace(" ", "").lower()
            try:
                return not q.startswith("q=") or float(q[2:]) > 0
            except ValueError:
                return False
    return False


def add_routes(app: Any) -> None:
    """`GET /schedule` (PROTOCOL.md, w16), and the watch that picks a changed file up with no restart."""
    from aiohttp import web

    async def schedule(request: web.Request) -> web.Response:
        programme = await asyncio.to_thread(current) if for_phone() else Programme()
        if not programme:
            raise web.HTTPNotFound()
        etag = f'"{programme.version}"'
        headers = {"ETag": etag, "Cache-Control": "no-cache"}
        packed = False
        if gzipped():                                     # off: the response is as it was before the switch
            headers["Vary"] = "Accept-Encoding"
            packed = takes_gzip(request.headers.get("Accept-Encoding", ""))
        if etag in [t.strip() for t in request.headers.get("If-None-Match", "").split(",")]:
            return web.Response(status=304, headers=headers)
        if packed:
            headers["Content-Encoding"] = "gzip"
        body = await asyncio.to_thread(wire, programme, event(), packed)
        return web.Response(body=body, content_type="application/json", charset="utf-8", headers=headers)

    async def watch(_: Any):
        async def look() -> None:
            seen = loaded_version()
            while True:
                try:
                    programme = await asyncio.to_thread(current)
                    if programme.version != seen and (programme or seen):
                        seen = programme.version if programme else None
                        print(f"familiar programme: read, version {seen}, {len(programme.sessions)} sessions",
                              file=sys.stderr)
                except Exception as e:                    # noqa: BLE001 - a bad read never ends the watch
                    print(f"familiar programme: not read: {e!r}", file=sys.stderr)
                await asyncio.sleep(WATCH_S)

        task = asyncio.get_running_loop().create_task(look())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    app.router.add_get("/schedule", schedule)
    app.cleanup_ctx.append(watch)


# --- the data, checked against itself -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    """One thing the check found. `level`: `contradiction` (two parts of the data disagree), `gap` (something a
    session should have is missing), or `note` (worth knowing; nothing to fix unless the site changes)."""

    level: str
    where: str
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "where": self.where, "text": self.text}


def _minutes(hhmm: Any) -> int | None:
    m = CLOCK_24.match(hhmm) if isinstance(hhmm, str) else None
    return int(m[1]) * 60 + int(m[2]) if m and int(m[1]) < 24 and int(m[2]) < 60 else None


def _printed_span(when: Any) -> tuple[int, int] | None:
    """`2:45–4:15 PM` or `11:30 AM–12:30 PM` as minutes of the day, or None when it is not that form."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*(AM|PM)?\s*[–—-]\s*(\d{1,2}):(\d{2})\s*(AM|PM)\s*$",
                 when if isinstance(when, str) else "", re.I)
    if not m:
        return None

    def at(hour: str, minute: str, half: str) -> int:
        return (int(hour) % 12 + (12 if half.upper() == "PM" else 0)) * 60 + int(minute)

    end = at(m[4], m[5], m[6])
    start = at(m[1], m[2], m[3] or m[6])
    if not m[3] and start > end:                          # `11:30–12:30 PM`: the start is before noon
        start -= 12 * 60
    return start, end


def audit(schedule: Path | None = None, people: Path | None = None) -> list[Finding]:
    """The schedule file and the people file checked against themselves and each other: every session has its
    date, start, end, stage and title; every slug is a person; every person's `talks` agree with the schedule;
    umbrellas and empty slots make sense. Nothing is changed."""
    schedule = schedule if schedule is not None else schedule_path()
    people = people if people is not None else people_path()
    out: list[Finding] = []

    def add(level: str, where: str, text: str) -> None:
        out.append(Finding(level, where, text))

    if schedule is None or not schedule.exists():
        return [Finding("gap", "schedule", "no schedule file (FAMILIAR_SCHEDULE, or schedule.json beside "
                                           "FAMILIAR_PEOPLE)")]
    try:
        data = json.loads(schedule.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [Finding("gap", "schedule", f"cannot be read: {e}")]
    rows = data.get("sessions") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        return [Finding("gap", "schedule", "no `sessions` list")]
    roster = None
    if people is not None:
        try:
            roster = fpeople.load(people)
        except ValueError as e:
            add("gap", "people", f"cannot be read: {e}")
    else:
        add("gap", "people", "no people file (FAMILIAR_PEOPLE): speakers are not checked")
    rows = [r for r in rows if isinstance(r, dict)]

    def has_id(row: dict[str, Any]) -> bool:
        return isinstance(row.get("id"), (int, str)) and not isinstance(row.get("id"), bool) \
            and bool(str(row.get("id")).strip())

    def name_of(row: dict[str, Any]) -> str:
        lead = f"session {row['id']}" if has_id(row) else "the row"
        return f"{lead} ({row.get('date', '?')} {row.get('start', '?')}, " \
               f"{row.get('stage') or 'no stage'}: {str(row.get('title') or 'no title')[:50]})"

    def kind_of(row: dict[str, Any]) -> str:
        return str(row.get("kind") or "").strip().lower()

    # each session by itself
    seen: dict[str, dict[str, Any]] = {}
    for row in rows:
        where = name_of(row)
        for key in ("id", "date", "start", "end", "stage", "title", "kind"):
            if key == "id" and kind_of(row) in NOT_ITEMS:  # an umbrella or a held slot has no page of its own
                continue
            if row.get(key) in (None, "", []):
                add("gap", where, f"no `{key}`")
        try:
            dt.date.fromisoformat(str(row.get("date") or ""))
        except ValueError:
            add("contradiction", where, f"`date` is not a date: {row.get('date')!r}")
        start, end = _minutes(row.get("start")), _minutes(row.get("end"))
        if row.get("start") and start is None:
            add("contradiction", where, f"`start` is not HH:MM: {row.get('start')!r}")
        if row.get("end") and end is None:
            add("contradiction", where, f"`end` is not HH:MM: {row.get('end')!r}")
        if start is not None and end is not None and end <= start:
            add("contradiction", where, f"ends ({row['end']}) at or before it starts ({row['start']})")
        printed = _printed_span(row.get("when"))
        if printed is not None and start is not None and end is not None and printed != (start, end):
            add("contradiction", where, f"`when` ({row.get('when')}) is not its start and end "
                                        f"({row.get('start')} to {row.get('end')})")
        kind = kind_of(row)
        if kind and kind not in KINDS:
            add("note", where, f"a kind not seen before: {kind!r}")
        if has_id(row):
            ident = str(row["id"]).strip()
            if ident in seen:
                add("contradiction", where, f"the same id as {name_of(seen[ident])}")
            seen[ident] = row

    # speakers
    items = [r for r in rows if kind_of(r) not in NOT_ITEMS]
    untitled: list[str] = []
    for row in items:
        where = name_of(row)
        kind = kind_of(row)
        slugs, printed = _strings(row.get("slugs")), _printed_names(row)
        for slug in slugs:
            person = roster.by_slug.get(slug) if roster is not None else None
            if roster is not None and person is None:
                add("contradiction", where, f"slug `{slug}` is nobody in the people file")
            elif person is not None and fpeople.status(person)[0]:
                add("note", where, f"{person.get('name')} is on it and marked `{fpeople.status(person)[0]}` in the "
                                   "people file")
        for name, found in names_read(row, roster)[1]:    # as the programme reads them: one person, one name
            hint = (f"; the people file has `{found}` of that name" if found is not None
                    else "; nobody of that name, or more than one, is in the people file" if roster is not None
                    else "")
            add("gap", where, f"`{name}` is printed on it with no slug{hint}")
        if kind in ("talk", "keynote") and not slugs and not printed:
            add("gap", where, f"a {kind} with no speaker")
        if kind in ("talk", "keynote") and (slugs or printed):
            session = Session(id="-", starts_at=dt.datetime.now(ZONE), ends_at=None,
                              title=str(row.get("title") or ""), kind=kind, speakers=speakers_of(row, roster))
            if not session.topic:
                untitled.append(f"{row.get('id')} {session.label}")

    if untitled:
        add("note", "schedule", f"{len(untitled)} talks have no title beyond the speaker's name: "
                                + ", ".join(untitled))

    # the same stage twice at once; empty stretches in a day
    def spans(row: dict[str, Any]) -> tuple[int, int] | None:
        a, b = _minutes(row.get("start")), _minutes(row.get("end"))
        return (a, b) if a is not None and b is not None and b > a else None

    by_day: dict[str, list[dict[str, Any]]] = {}
    for row in items:
        if spans(row) is not None:
            by_day.setdefault(str(row.get("date")), []).append(row)
    for day, rows_of in sorted(by_day.items()):
        rows_of.sort(key=lambda r: (spans(r), str(r.get("stage"))))
        for i, a in enumerate(rows_of):
            for b in rows_of[i + 1:]:
                if str(a.get("stage")) == str(b.get("stage")) and spans(a)[1] > spans(b)[0]:
                    add("contradiction", name_of(a), f"overlaps {name_of(b)} on the same stage")
        reach = spans(rows_of[0])[1]
        for row in rows_of[1:]:
            a, b = spans(row)
            if a > reach:
                add("note", f"{day}", f"nothing listed from {reach // 60:02d}:{reach % 60:02d} to "
                                      f"{a // 60:02d}:{a % 60:02d}")
            reach = max(reach, b)

    # umbrellas and held slots
    umbrellas = [r for r in rows if kind_of(r) == UMBRELLA and spans(r) is not None]
    held = [r for r in rows if kind_of(r) == HELD]
    unused: dict[str, list[str]] = {}
    outside: list[str] = []
    for row in umbrellas:
        where = name_of(row)
        a, b = spans(row)
        inside = [r for r in rows if r is not row and r.get("date") == row.get("date") and spans(r) is not None
                  and spans(r)[0] >= a and spans(r)[1] <= b and kind_of(r) != UMBRELLA]
        stages = [s.strip() for s in str(row.get("stage") or "").split(",") if s.strip()]
        for stage in stages:
            if not any(str(r.get("stage")) == stage for r in inside):
                unused.setdefault(stage, []).append(f"{row.get('date')} {row.get('start')}")
        for r in inside:
            if str(r.get("stage") or "").casefold() == WHOLE:
                add("note", where, f"holds a main-hall session, {name_of(r)}")
        starts = sorted({spans(r)[0] for r in inside if str(r.get("stage")) in stages})
        used = sorted({str(r.get("stage")) for r in inside if str(r.get("stage")) in stages})
        for stage in used:
            for at in starts:
                whole = any(str(r.get("stage") or "").casefold() == WHOLE and spans(r)[0] <= at < spans(r)[1]
                            for r in inside)
                if not whole and not any(str(r.get("stage")) == stage and spans(r)[0] <= at < spans(r)[1]
                                         for r in inside):
                    add("gap", where, f"{stage} has nothing at {at // 60:02d}:{at % 60:02d}, not even a "
                                      "\"to be announced\" row")
    for row in items:
        if kind_of(row) != "talk" or spans(row) is None:
            continue
        if umbrellas and not any(u.get("date") == row.get("date") and spans(u)[0] <= spans(row)[0]
                                 and spans(row)[1] <= spans(u)[1] for u in umbrellas):
            outside.append(f"{row.get('id')} ({row.get('date')} {row.get('start')} {row.get('stage')})")
    for stage, at in unused.items():
        add("gap", "schedule", f"{len(at)} \"Parallel sessions\" rows name {stage}, and no session is listed on "
                               f"{stage} in them: {', '.join(at)}")
    if outside:
        add("note", "schedule", f"{len(outside)} talks sit outside every \"Parallel sessions\" row, so those rows "
                                "do not mark the rounds: " + ", ".join(outside))
    if held:
        add("note", "schedule", f"{len(held)} slots are \"to be announced\": "
            + ", ".join(f"{r.get('date')} {r.get('start')} {r.get('stage')}" for r in held))

    # every person's talks against the schedule
    if roster is not None:
        for person in roster.people:
            slug = str(person.get("slug"))
            for talk in fpeople._list(person.get("talks")):
                if not isinstance(talk, dict):
                    continue
                m = SCHEDULE_URL_ID.search(str(talk.get("url") or ""))
                where = f"{slug}'s talk ({talk.get('date')} {talk.get('start')})"
                if not m:
                    add("gap", where, "no schedule url, so it cannot be matched to a session")
                    continue
                row = seen.get(m[1])
                if row is None:
                    add("contradiction", where, f"points at session {m[1]}, which is not in the schedule")
                    continue
                for key in ("date", "start", "stage", "kind"):
                    if talk.get(key) != row.get(key):
                        add("contradiction", where, f"`{key}` is {talk.get(key)!r}; session {m[1]} has "
                                                    f"{row.get(key)!r}")
                ends, has = fpeople._span_end(talk), _minutes(row.get("end"))   # its `end`, else its printed span
                if ends is not None and has is not None and ends[0] * 60 + ends[1] != has:
                    add("contradiction", where, f"it ends at {ends[0]:02d}:{ends[1]:02d} "
                                                f"(`end` {talk.get('end')!r}, `time` {talk.get('time')!r}); session "
                                                f"{m[1]} has {row.get('end')!r}")
                if slug not in _strings(row.get("slugs")):
                    add("contradiction", where, f"session {m[1]} does not list `{slug}`")
                title = " ".join(str(talk.get("title") or "").split())
                session = Session(id=m[1], starts_at=dt.datetime.now(ZONE), ends_at=None,
                                  title=" ".join(str(row.get("title") or "").split()),
                                  kind=str(row.get("kind") or "talk"), speakers=speakers_of(row, roster))
                if title and title not in (session.title, session.topic):
                    add("contradiction", where, f"title {title!r}; session {m[1]} has {session.title!r}")
                if not title and session.topic:
                    add("gap", where, f"no title; session {m[1]} has {session.title!r}")
        for row in items:
            for slug in _strings(row.get("slugs")):
                person = roster.by_slug.get(slug)
                if person is not None and not any(
                        (m := SCHEDULE_URL_ID.search(str(t.get("url") or ""))) and m[1] == str(row.get("id"))
                        for t in fpeople._list(person.get("talks")) if isinstance(t, dict)):
                    add("contradiction", name_of(row), f"lists `{slug}`, whose `talks` in the people file do not "
                                                       "have it")

    # what the crawl itself says is open
    if isinstance(data, dict):
        for key, what in (("roster_without_a_slot", "on the speaker roster with no slot yet"),
                          ("talks_without_a_roster_match", "sessions whose speaker is not on the roster"),
                          ("session_pages_not_in_list", "session pages the list does not show"),
                          ("speakers_on_site_not_in_roster", "speakers on the site who are not on the roster")):
            listed = _strings(data.get(key))
            if listed:
                add("note", "schedule", f"{len(listed)} {what}: {', '.join(listed)}")
    return out


# --- `familiar programme` -------------------------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    """`familiar programme ...` (PROTOCOL.md, w16)."""
    p = sub.add_parser("programme", help="(w16) the conference's programme, as every agent path reads it")
    acts = p.add_subparsers(dest="action")
    s = acts.add_parser("show", help="the text a model request carries (the default)")
    s.add_argument("--scope", choices=SCOPES, default="all")
    s.add_argument("--at", help="ISO 8601 (default now): the clock for --scope near")
    s = acts.add_parser("now", help="the clock note at a time (default now)")
    s.add_argument("--at", help="ISO 8601; without an offset, the conference's clock")
    s.add_argument("--no-picks", action="store_true", help="leave his picks out")
    acts.add_parser("json", help="the programme as the phone keeps it (GET /schedule)")
    s = acts.add_parser("check", help="the data checked against itself; exits 1 on a contradiction with --strict")
    s.add_argument("--json", action="store_true")
    s.add_argument("--strict", action="store_true")


def _at(value: str | None) -> dt.datetime:
    if not value:
        from familiar import clock as fclock
        return fclock.now()
    return _aware(dt.datetime.fromisoformat(value))


def cmd_programme(args: argparse.Namespace) -> int:
    action = getattr(args, "action", None) or "show"
    if action == "check":
        found = audit()
        if args.json:
            print(json.dumps([f.as_dict() for f in found], ensure_ascii=False, indent=1))
        else:
            for level in ("contradiction", "gap", "note"):
                rows = [f for f in found if f.level == level]
                if rows:
                    print(f"\n{level} ({len(rows)})")
                    for f in rows:
                        print(f"  {f.where}: {f.text}")
            if not found:
                print("nothing found")
        return EXIT_FAILED if args.strict and any(f.level == "contradiction" for f in found) else EXIT_OK
    programme = current()
    if not programme:
        print("familiar programme: no programme (FAMILIAR_SCHEDULE, or FAMILIAR_PEOPLE's talks)"
              + "".join(f"\n  {p}" for p in programme.problems), file=sys.stderr)
        return EXIT_FAILED
    try:
        at = _at(getattr(args, "at", None))
    except ValueError:
        print(f"familiar programme: --at is not a time: {args.at!r}", file=sys.stderr)
        return EXIT_FAILED
    if action == "json":
        print(json.dumps(programme.as_json(event()), ensure_ascii=False, indent=1))
    elif action == "now":
        print(programme.note(at, () if args.no_picks else his_picks()))
    else:
        print(programme.text(getattr(args, "scope", "all"), at, event()))
    return EXIT_OK
