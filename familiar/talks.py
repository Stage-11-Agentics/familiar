"""(w14) The talk card: in a talk, after every FAMILIAR_TALK_EVERY minutes of its content, one card holding a question
worth asking in its Q&A, a line from GregorOvich and a line from Phosphor on what the talk is one move away from
(Phosphor's ideas 4 and 5, combined by Atin on Dec 2: "one question every 15 minutes of content ... using a
high-quality model ... Opus").

Which talk he is in, at each tick, on the talk clock (`familiar.clock`):

1. His pick in his day (`familiar.myday.current`), unless the room says otherwise: when his pick's speaker has not been
   named in this session since a few minutes before it began, and exactly one other talk on now has had its speaker
   named, he went there instead.
2. Else the one talk on now (`myday.on_at`, else the people file's talks) whose speaker was named in this session since
   a few minutes before it began (the speaker's card: an introduction, the chair's welcome, a mention).
3. Else, when the only talk on is in the main hall (a keynote), that one.
4. Else he may be anywhere (a hallway, two stages, nothing named): unsure, and nothing is written.

*(w22 T1b)* Once the room has said something (T1's `room_talk` events, `familiar.room_talk`), the room decides first:
in a talk it heard begin, he is in the programme talk it named (`room`), else in the talk found as above from its
start on; while it says no talk is under way (it heard one end, or he ended it), he is in none, whatever his day
says, until it hears another begin or he taps START. His START wins over both while it is newer than the room's word.

Its content is the seconds of speech in the final transcript lines heard since the talk began. A card is due when they
reach the next multiple of the interval, at most one at a time per session. Each voice is written on its own canon (T1,
one canon per agent): the session's agent's canon is not the system prompt of Phosphor's call, nor Phosphor's of
GregorOvich's. Both calls run at once, by FAMILIAR_TALK_MODEL (Opus), from the talk so far and the speakers' entries and
dossiers; either may answer NOTHING when what was heard is not this talk, and with no question there is no card.

The card shows only while the session is on the record, in a personal session; never spoken.
"""
from __future__ import annotations

import asyncio
import bisect
import datetime as dt
import json
import math
import os
import re
import sys
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from familiar import angle as fangle
from familiar import canon as fcanon
from familiar import capture as fcapture
from familiar import clock
from familiar import listener as fl
from familiar import people as fpeople
from familiar.protocol import now_local
from familiar.research import link_text
from hearth import canon as hcanon
from hearth import config as hconfig
from hearth import stones

try:                                   # (w15) the conference's rules: a speaker's no-AIs gap, the Chatham House rule
    from familiar import rules as frules
except ImportError:                    # until W15 Rules is on main: no gaps and no spans are known
    frules = None

KIND = "talk"                     # the card's kind (protocol.TALK)
TRIGGER = "talk"                  # its `listener` trigger and its rows' `trigger` and `step`
EVERY_ENV = "FAMILIAR_TALK_EVERY"
MODEL_ENV, EFFORT_ENV = "FAMILIAR_TALK_MODEL", "FAMILIAR_TALK_EFFORT"
MODEL, EFFORT = "claude-opus-5-5", "medium"
OFF = ("", "0", "off", "none")
MAX_EVERY_MIN = 240.0
MAX_OUTPUT_TOKENS = 16000
DEADLINE_S = 90.0                 # each call is closed after this long; a card not written by then is not shown
RETRY_S = 60.0                    # after a call that failed, the same card is asked for once more this much later
LEAD_S = 5 * 60.0                 # a speaker named this long before their talk began counts (the chair's welcome)
KEEP_S = 4 * 3600.0               # lines and names older than this are dropped from memory
SETTLE_S = 60.0                   # quiet before the first line, up to this, counts as being there
EDGE_S = 0.05                     # lines this close in time are one moment (the clocks' rounding): none is before
HALF_LIFE_S = 20 * 60.0           # a naming's weight halves every this long (recent evidence counts for more)
LEAD_WEIGHT = 0.5                 # a naming in the lead window weighs this against one inside the slot
LEAD_RATIO = 2.0                  # names find a talk only when its weight is at least this many times any other's
MOVE_NAMINGS = 2                  # namings of another talk's speaker it takes to move him out of a talk found
# "early" needs a welcome (the Merge Captain, Dec 3); a bare mention before the talk began ("going to Felix Fenwick's?",
# "welcome back, are you going to Felix Fenwick's talk?") never makes him early
WELCOME = re.compile(r"\b(welcome|welcoming|our next speaker|give it up for)\b", re.I)
# ... with the name right after the phrase ("please welcome Felix Fenwick", "our next speaker, Felix Fenwick", "join me
# in welcoming", "give it up for"; round 3: "welcome to the stage", "a warm welcome to"); "welcome back" never counts
WELCOME_PHRASE = (r"\b(?:(?:welcome|welcoming)(?:\s+to\s+the\s+stage)?|a\s+warm\s+welcome\s+to|our\s+next\s+speaker"
                  r"|give\s+it\s+up\s+for)")
WELCOME_BEFORE = re.compile(WELCOME_PHRASE + r"[\s,:]*$", re.I)
RECENT = 200                      # lines kept by id, for a label claiming one after (it reaches back 2 minutes)
LATE_S = 5.0                      # a line heard this long before the last look for his talk was filed late
RUN_S = 5 * 60.0                  # namings this close follow one another; one further back is a stray mention
LINE_MAX_S = 60.0                 # one transcript line counts for at most this many seconds of content
TRANSCRIPT_CHARS = 60_000         # the newest characters of the talk's transcript a request carries
Span = tuple[float, float | None]  # (w15) from and to, talk clock epochs; to None while it lasts
CHATHAM_WORDS = ("This talk is under the Chatham House rule: what was said may be used, but name no one, the speaker "
                 "or anyone else, and no one's affiliation.")
DOSSIER_CHARS = 16_000            # characters of each speaker's dossier a request carries
MAX_SPEAKERS = 4                  # speakers whose entries and dossiers a request carries
QUESTION_WORDS = 30               # a question is under this many words (cut at whole sentences, else words)
LINE_WORDS = 25                   # a line is under this many words
WHOLE_VENUE = "main hall"
# Programme items no one gives a talk in; `own` is an item of his own in his day (a coffee), not the programme's.
NOT_TALKS = frozenset({"checkin", "meal", "break", "social", "parallel", "own"})
AGENTS = ("gregorovich", "phosphor")
SHOWN_AS = {"gregorovich": "GregorOvich", "phosphor": "Phosphor"}
SOURCES = ("my_day", "heard", "whole_venue", "signal", "room")   # (w16) `signal`: his START on the talk's card;
#                                   (w22 T1b) `room`: the stretch of a talk the room heard, from its start to its end
ROOM_EVENT = "room_talk"          # (w22 T1b) T1's event: what the room says (protocol.ROOM_TALK)
ROOM_RESUMED = "resumed"          # (w22 T1b) its `by` for a talk it closed on applause or thanks that went on
ROOM_BOUND = "bound"              # (w22 T1b) T1-14's mark (true) on the `between` that ends a reopened talk at the next
#                                   slot's start: the programme's clock takes over, and the room has no word after it
CLOCK = "clock"                   # (w22 T1b) the stretch such a `between` begins: his day and the names decide there
END_CARD_S = 5 * 60.0             # (w22 T1b) a talk the room heard, with no card since it heard it begin, gets one at
#                                   its heard end or its question time from this much heard speech (Merge's verifier
#                                   of 92133374, items 8a and B5: a talk heard under one interval had none)
ROOM_RESUME_S = 8 * 60.0          # (w22 T1b) how long after such a close the room may still say so (T1's 7 minutes
#                                   of reads, and a read's latency): a visit it closed waits this long to end
ROOM_OVER_S = 30 * 60.0           # (w22 T1b) a talk the room heard runs past its slot's length, from its heard start,
#                                   at most this long while the room still says so (its reads may have stopped)
ROOM_LAST_S = 5 * 60.0            # (w22 T1b) the room's word of no talk this close to his START's slot's end is the
#                                   talk's end for its page and cards (his START holds against an earlier one)
FAILED =("error", "late")        # a card not written for these is asked for once more; any other reason passes it
MAX_ASKS_PER_HOUR = 8             # the hard ceiling: cards asked for in a session in any hour, whatever the interval


def log(event: str, **fields: Any) -> None:
    """One structured line on stderr: ids, counts and keys, never what was said or written."""
    print(json.dumps({"at": now_local(), "component": "talks", "event": event, **fields}), file=sys.stderr,
          flush=True)


# --- settings -------------------------------------------------------------------------------------------------------

def every_s() -> float | None:
    """FAMILIAR_TALK_EVERY: minutes of a talk's content between its cards, as seconds; None when unset, `0` or `off`
    (no talk cards; the deploy's default is 15). Raises ValueError on anything else, or over 240 minutes."""
    raw = (os.environ.get(EVERY_ENV) or "").strip().lower()
    if raw in OFF:
        return None
    try:
        minutes = float(raw)
    except ValueError:
        raise ValueError(f"{EVERY_ENV} must be minutes of talk content (15), or off: {raw!r}") from None
    if not 0 < minutes <= MAX_EVERY_MIN:
        raise ValueError(f"{EVERY_ENV} must be above 0 and at most {MAX_EVERY_MIN:g} minutes, or off: {raw!r}")
    return minutes * 60.0


def model_config() -> fcanon.ListenerConfig:
    """FAMILIAR_TALK_MODEL (default Claude Opus 5.5) at FAMILIAR_TALK_EFFORT (default medium)."""
    effort = (os.environ.get(EFFORT_ENV) or EFFORT).strip()
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"{EFFORT_ENV} must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    model = stones.resolve((os.environ.get(MODEL_ENV) or MODEL).strip())
    return fcanon.ListenerConfig(model=model, effort=effort, max_output_tokens=MAX_OUTPUT_TOKENS)


def check() -> None:
    """Raises ValueError on a setting that cannot be read (`serve` refuses to start), (w19) FAMILIAR_TALK_ANGLE's
    included; logs whether the talk angle is on."""
    if every_s() is not None:
        model_config()
    log("talk_angle", on=fangle.check())


# --- talks ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Talk:
    """One talk on the programme. `key` is its start and stage, the same whichever source named it."""

    starts_at: dt.datetime
    ends_at: dt.datetime
    stage: str
    title: str
    speakers: tuple[tuple[str, str], ...] = ()       # (slug, name); a slug may be empty
    kind: str = "talk"
    ref: str = ""                                    # its id in the schedule (my day's item id), when known

    @property
    def key(self) -> str:
        return f"{self.starts_at.isoformat()} {self.stage}"

    def on(self, at: dt.datetime) -> bool:
        return self.starts_at <= at < self.ends_at

    @property
    def slugs(self) -> tuple[str, ...]:
        return tuple(s for s, _ in self.speakers if s)

    @property
    def whole_venue(self) -> bool:
        return self.stage.strip().lower() == WHOLE_VENUE

    @property
    def label(self) -> str:
        """Its speakers' names, else its title."""
        return ", ".join(n for _, n in self.speakers if n) or self.title or "a talk"

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "title": self.title, "stage": self.stage, "starts_at": self.starts_at.isoformat(),
                "ends_at": self.ends_at.isoformat(), "speakers": [{"slug": s, "name": n} for s, n in self.speakers]}


def _get(item: Any, name: str) -> Any:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def _when(value: Any) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value if value.tzinfo is not None else None
    if isinstance(value, str) and value:
        try:
            at = dt.datetime.fromisoformat(value)
        except ValueError:
            return None
        return at if at.tzinfo is not None else None
    return None


def from_item(item: Any, people: fpeople.People | None = None) -> Talk | None:
    """A talk from one of my day's items (`familiar.myday`), or None when it is not one (a meal, a break, no times).
    Each speaker's name is the people file's for their slug; the item's own names stand only where they line up."""
    start = _when(_get(item, "starts_at"))
    end = _when(_get(item, "ends_at")) or _when(_get(item, "until"))   # my day's item with no end: its default
    kind = str(_get(item, "kind") or "talk").strip().lower()
    if start is None or end is None or end <= start or kind in NOT_TALKS:
        return None
    slugs = [str(s) for s in _get(item, "slugs") or [] if isinstance(s, str)]
    names = [str(n) for n in _get(item, "names") or [] if isinstance(n, str)]
    if not names and isinstance(label := _get(item, "label"), str) and slugs:
        names = [label]
    if not slugs:
        speakers = tuple(("", n) for n in names)
    else:
        lined_up = len(names) == len(slugs)
        speakers = tuple((slug, _name(people, slug) or (names[i] if lined_up else "")) for i, slug in enumerate(slugs))
    return Talk(start, end, str(_get(item, "stage") or "").strip(), str(_get(item, "title") or "").strip(),
                speakers, kind, str(_get(item, "id") or ""))


def _name(people: fpeople.People | None, slug: str) -> str:
    person = people.by_slug.get(slug) if people is not None else None
    if person is None:
        return ""
    return fpeople.text_field(person, "shown_as") or str(person.get("name") or "")


def programme(people: fpeople.People | None) -> list[Talk]:
    """Every talk in the people file (speakers and the like; attendees give none), one per start and stage, its
    speakers together (a panel), in order of start."""
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for person in people.people if people is not None else []:
        if fpeople.is_attendee(person):
            continue
        name = fpeople.text_field(person, "shown_as") or str(person.get("name") or "")
        for t in fpeople.talks(person):
            start, end = _when(t["starts_at"]), _when(t.get("ends_at"))
            if start is None or end is None:
                continue
            slot = by_key.setdefault((t["starts_at"], t["stage"]), {"start": start, "end": end, "stage": t["stage"],
                                                                     "titles": [], "speakers": []})
            slot["speakers"].append((str(person.get("slug") or ""), name))
            if t["title"] and t["title"] not in slot["titles"]:
                slot["titles"].append(t["title"])
            slot["end"] = max(slot["end"], end)
    return sorted((Talk(s["start"], s["end"], s["stage"], " / ".join(s["titles"]), tuple(s["speakers"]))
                   for s in by_key.values()), key=lambda t: (t.starts_at, t.stage))


class Day:
    """His day and the programme, read through `familiar.myday` when it is there; the people file's talks otherwise
    (his day then empty). A failure of my day costs only its answer, logged once per kind."""

    def __init__(self, people: fpeople.People | None, myday: Any = None):
        self.people = people
        self.talks = programme(people)
        self.myday = myday if myday is not None else _myday()
        self.failed: set[str] = set()
        self.cache: dict[tuple[str, Any, int], Any] = {}
        self.prog: tuple[int, list[Talk]] | None = None   # (w22 T1b) the whole programme, and the minute it was read

    def _stamp(self) -> Any:
        """my-day.json's change time, so an answer is asked again when he changes his day; None (no caching) for a
        my day without a file."""
        path = getattr(self.myday, "path", None)
        if path is None:
            return None
        try:
            return path().stat().st_mtime_ns
        except OSError:
            return 0

    def _ask(self, name: str, at: dt.datetime) -> Any:
        """My day's answer: read once a minute (the programme's times are on the minute), and again when he changes
        his day; never more than that, as my day reads its file each time it is asked."""
        fn = getattr(self.myday, name, None) if self.myday is not None else None
        if fn is None:
            return None
        stamp = self._stamp()
        key = (name, stamp, int(at.timestamp() // 60))
        if stamp is not None and key in self.cache:
            return self.cache[key]
        try:
            got = fn(at)
        except Exception as e:                      # his day costs its answer, never the session
            if name not in self.failed:
                self.failed.add(name)
                log("myday_error", call=name, error=type(e).__name__)
            got = None
        if stamp is not None:
            self.cache = {k: v for k, v in self.cache.items() if k[1:] == key[1:]}
            self.cache[key] = got
        return got

    def pick(self, at: dt.datetime) -> Talk | None:
        """His pick on at `at`, when it is a talk."""
        item = self._ask("current", at)
        return from_item(item, self.people) if item is not None else None

    def on(self, at: dt.datetime) -> list[Talk]:
        """The talks on at `at`: my day's programme when it answers, else the people file's."""
        items = self._ask("on_at", at)
        if items is not None:
            return _unique([t for t in (from_item(i, self.people) for i in items) if t is not None and t.on(at)])
        return [t for t in self.talks if t.on(at)]

    def by_ref(self, ref: str, at: dt.datetime) -> Talk | None:
        """(w22 T1b) The programme's talk whose schedule id is `ref` (the room names a talk by it), whenever it is on:
        one on at `at`, else my day's whole programme (a talk the room heard begin after its slot); read once a
        minute. None when nothing has it."""
        found = next((t for t in self.on(at) if t.ref == ref), None)
        return found if found is not None else next((t for t in self.programme(at) if t.ref == ref), None)

    def programme(self, at: dt.datetime) -> list[Talk]:
        """(w22 T1b) Every talk of my day's whole programme (else the people file's), read once a minute."""
        minute = int(at.timestamp() // 60)
        if self.prog is not None and self.prog[0] == minute:
            return self.prog[1]
        fn = getattr(self.myday, "programme", None) if self.myday is not None else None
        try:
            items = list(fn()) if fn is not None else []
        except Exception as e:                      # his day costs its answer, never the session
            if "programme" not in self.failed:
                self.failed.add("programme")
                log("myday_error", call="programme", error=type(e).__name__)
            items = []
        talks = [t for t in (from_item(i, self.people) for i in items) if t is not None] or list(self.talks)
        self.prog = (minute, talks)
        return talks

    def next_start(self, talk: Talk, at: dt.datetime) -> float | None:
        """(w22 T1b) Where the programme's next talk on `talk`'s stage begins, when that is before `talk` ends."""
        starts = [t.starts_at.timestamp() for t in self.programme(at)
                  if t.stage == talk.stage and talk.starts_at < t.starts_at < talk.ends_at]
        return min(starts) if starts else None


def _unique(talks: list[Talk]) -> list[Talk]:
    seen: dict[str, Talk] = {}
    for t in talks:
        seen.setdefault(t.key, t)
    return list(seen.values())


def _myday() -> Any:
    try:
        from familiar import myday  # W14 Day's seam: his picked talks
    except ImportError:
        return None
    return myday


def which(at: dt.datetime, day: Day, evidence: Callable[[Talk], tuple[float, int]]) -> tuple[Talk, str] | None:
    """The talk he is in at `at` and how that was decided (`my_day`, `heard`, `whole_venue`), or None when unsure.
    `evidence(talk)` weighs its speakers' namings (`SessionTalks.evidence`): (weight, count)."""
    on = day.on(at)
    pick = day.pick(at)
    if pick is not None and all(t.key != pick.key for t in on):
        on = [pick, *on]
    weighed = {t.key: evidence(t) for t in on}
    weight = {k: w for k, (w, _) in weighed.items()}
    named = sorted((t for t in on if weight[t.key] > 0), key=lambda t: -weight[t.key])
    lead = named[0] if named and (len(named) == 1 or weight[named[0].key] >= LEAD_RATIO * weight[named[1].key]) \
        else None
    # his pick, unless another talk leads it: one named while his pick is not, or with MOVE_NAMINGS behind it (a
    # mention of his pick's speaker does not hold him there)
    if pick is not None and (lead is None or lead.key == pick.key
                             or (weight[pick.key] > 0 and weighed[lead.key][1] < MOVE_NAMINGS)):
        return pick, "my_day"
    if lead is not None:
        return lead, "heard"
    if not named and len(on) == 1 and on[0].whole_venue:
        return on[0], "whole_venue"
    return None


# --- (w22 T1b) what the room said ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Heard:
    """One stretch of what the room said (T1's `room_talk` events), talk clock epochs: `talk`, a talk the room heard
    begin (an introduction, applause, its reads) until it heard it end or another begin, its question time included;
    `tap`, talk mode his own tap began (his word, not the room's); `between`, no talk under way (the room heard one
    end, or he ended it); `clock`, the room's word given up to the programme (T1-14's bound ended the talk it had
    reopened: what comes after is his day's and the names', Merge on d54bbf0b). `end` None while it lasts; `talk` the
    programme talk the room named (its schedule id)."""

    kind: str
    start: float
    end: float | None = None
    talk: str | None = None
    by: str = ""
    resumed: bool = False                           # reopened after the room closed it (T1's `resumed`)


def room_add(stretches: list[Heard], event: dict[str, Any]) -> bool:
    """One `room_talk` event (`{state, at, by, talk?}`) onto `stretches`, in the order written: a talk heard or tapped
    begins a stretch, question time goes on in its talk's, `between` begins one of no talk (the first word of it
    stands; a talk `resumed` just after it undoes it: the talk went on; T1-14's bound begins a `clock` stretch, and a
    word of no talk after it begins one of no talk). True when they changed. An event that cannot be read changes
    nothing."""
    state, at = event.get("state"), _when(event.get("at"))
    if state not in ("talk", "qa", "between") or at is None:
        return False
    last = stretches[-1] if stretches else None
    t = max(at.timestamp(), last.start) if last is not None else at.timestamp()   # never before the one it ends
    talk = event.get("talk") if isinstance(event.get("talk"), str) and event.get("talk") else None
    by = str(event.get("by") or "")
    if state == "between" and by == "intro":
        return False                                # (T1-17) an introduction cancelled a closed talk's reopen while
        #                                             no talk was on: still no talk, and no end of one
    if state == "talk" and by == ROOM_RESUMED and last is not None and last.kind == "between" \
            and len(stretches) > 1 and stretches[-2].kind in ("talk", "tap") and stretches[-2].talk == talk:
        stretches.pop()                             # (T1) the room closed it on applause, and it went on: one talk
        #                                             (one his START began included: T1 keeps who began it)
        stretches[-1] = replace(stretches[-1], end=None, resumed=True)
        return True
    if state == "qa" and last is not None and last.kind not in ("between", CLOCK):
        return False                                # the talk's own question time
    kind = (CLOCK if event.get(ROOM_BOUND) is True else "between") if state == "between" \
        else "tap" if by == "tap" else "talk"
    if kind in ("between", CLOCK) and last is not None and last.kind in ("between", CLOCK) \
            and not (kind == "between" and last.kind == CLOCK):
        return False
    if last is not None:
        stretches[-1] = replace(last, end=t)
    stretches.append(Heard(kind, t, None, talk if kind in ("talk", "tap") else None, by))
    return True


def unnamed_alone(event: dict[str, Any]) -> bool:
    """(D3) Whether a `room_talk` event begins a talk on reads alone that names none (T1's, while parallel talks were
    on and his stage unknown): `talk` by `read`, record only, no `talk`. Only that writes one."""
    return event.get("state") == "talk" and event.get("by") == "read" and event.get("record_only") is True \
        and not event.get("talk")


def passed_over(event: dict[str, Any], unnamed: bool) -> tuple[bool, bool]:
    """(D3) Whether a `room_talk` event is passed over where a talk begun on reads alone naming none counts for
    nothing (`unnamed`: one is on, from the events before): that talk, and the record-only `between` that ends it.
    Also whether one is on after it."""
    if unnamed_alone(event):
        return True, True
    return unnamed and event.get("state") == "between" and event.get("record_only") is True, False


def room_segments(events: Iterable[dict[str, Any]], unnamed: bool = True) -> list[Heard]:
    """Every stretch the room said in a session, in order, from its events file (`room_talk` events only). *(D3)*
    With `unnamed` false, as if the room had said nothing of a talk begun on reads alone naming none (`passed_over`):
    what a page would hold without it (`pages.unsaid`)."""
    out: list[Heard] = []
    on = False
    for e in events:
        if isinstance(e, dict) and e.get("kind") == ROOM_EVENT:
            if not unnamed:
                skip, on = passed_over(e, on)
                if skip:
                    continue
            room_add(out, e)
    return out


def start_holds(stretches: list[Heard], i: int, ref: str | None, ends: float | None = None) -> bool:
    """Whether the room's word of no talk at `stretches[i]` leaves talk `ref` on: it came straight after the stretch
    his START on `ref` began, was not his END, and came before the last ROOM_LAST_S of the talk's slot (ending at
    `ends`): his START holds until his END or the room's next heard talk (Merge's verifier of 14220ae8, item 3), but
    applause at the slot's end is its end, and what he says after it is his own."""
    s, prev = stretches[i], stretches[i - 1] if i > 0 else None
    return s.kind == "between" and s.by != "tap" and prev is not None and prev.kind == "tap" \
        and (ref is None or prev.talk in (None, ref)) and (ends is None or s.start < ends - ROOM_LAST_S)


def word_ends(word: Heard, source: str | None, began: float, starts: float) -> bool:
    """(w22 T1b) Whether the room's word of no talk `word` ends a talk he was found in by `source` from `began`, its
    slot beginning at `starts` (talk clock epochs). Neither ends one found at the word or after; his END ends any
    other. The room's word never ends one his day or names found of a slot beginning at the word or after: it ended
    the talk before it (T1-14's bound falls at the next slot's start; Astra on 57ec077c, item 3: a word at its slot's
    start, with a zero-length visit and a trimmed record). T1-14's bound ends only a talk the room had found."""
    if began >= word.start - 0.002:                 # found at the word (to the millisecond) or after: never ended
        return False                                # by it, nor by an END he gave before it was found
    if word.by == "tap":
        return True
    if word.kind == CLOCK:
        return source == "room" and starts < word.start
    return source in ("room", "signal") or starts < word.start


def room_on(stretches: list[Heard], ref: str | None, ends: float | None = None,
            starts: float | None = None) -> list[tuple[float, float]]:
    """(w22 T1b) Where the room's stretches say talk `ref` (a schedule id; None: any; its slot `starts` to `ends`)
    may be on, talk clock epochs (an open one to infinity): a talk it heard (its Q&A in it), talk mode his START on
    `ref` began, and the word of no talk his START holds against; before its first word too when that is the end of
    a talk it never heard begin. A talk it heard but never heard end (still open, or ended by his END or another
    START, not by a cue, a drift or the next talk) counts no further than the slot's end, or the slot's length from
    its heard start when it began after the slot (Merge's verifier of 2cb75b3c, item 2: what he says after it is
    his own until the room says otherwise). A `clock` stretch has no word on any talk: the visits decide there, as
    before (Merge on d54bbf0b), unless the room heard this talk (or one it did not name) begin after it: not on
    before that."""
    out: list[tuple[float, float]] = []
    for i, s in enumerate(stretches):
        after = stretches[i + 1] if i + 1 < len(stretches) else None
        if s.kind == CLOCK and after is not None and after.kind == "talk" and after.by != ROOM_RESUMED \
                and (ref is None or after.talk in (None, ref)):
            continue
        if not (s.kind in ("talk", CLOCK) or (s.kind == "tap" and (ref is None or s.talk in (None, ref)))
                or start_holds(stretches, i, ref, ends)):
            continue
        end = s.end if s.end is not None else float("inf")
        heard = after is not None and (after.kind == "talk" or (after.kind == "between" and after.by != "tap"))
        if s.kind == "talk" and not heard and ends is not None and starts is not None:
            end = min(end, ends if s.start < ends else s.start + (ends - starts))
        if end > s.start:
            out.append((s.start, end))
    if stretches and stretches[0].kind == "between" and stretches[0].by != "tap":
        out.insert(0, (float("-inf"), stretches[0].start))
    return out


# --- one session ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ask:
    """A card due: everything its writers read."""

    talk: Talk
    n: int                                         # the talk's nth card shown (never repeats in a session folder)
    source: str
    minutes: float                                 # minutes of content heard so far
    lines: tuple[tuple[float, str], ...]           # (seconds from the talk's start, text), in order
    speakers: tuple[dict[str, Any], ...]           # the speakers' people entries
    earlier: tuple[dict[str, Any], ...]            # this talk's earlier cards in this session: {question, lines}
    seconds: float = 0.0                           # seconds of content heard so far (`minutes`, unrounded)
    chatham: bool = False                          # (w15) under the Chatham House rule: no one is named
    final: bool = False                            # (w22 T1b) the card at a heard talk's end or question time
    begun: int = 0                                 # (w22 T1b) times the room had heard its talk begin when it was asked
    mix: dict[str, int] | None = None              # (w20) his angle (the phone's `prefs`), set in talk mode alone


class SessionTalks:
    """One session's talk cards: what it has heard (times on the talk clock), which talk it is in, and when a card is
    due. It never writes a file: the server does."""

    def __init__(self, every: float | None, day: Day, people: fpeople.People | None):
        self.every, self.day, self.people = every, day, people
        self.heard_lines: deque[tuple[float, float, str]] = deque()   # (talk clock epoch, speech seconds, text)
        # namings: (talk clock epoch of the line's end, the line's seconds, slug, the stage he was found on then)
        self.namings: deque[tuple[float, float, str, str | None]] = deque()
        self.welcomes: set[tuple[float, str]] = set()   # (line end, slug): a naming with welcome words beside it
        self.spans: dict[str, list[list[float]]] = {}   # talk key -> the stretches it was found, from his arrival
        self.floor = float("-inf")                  # where the last stretch ended: none begins before it
        self.shown: dict[str, list[dict[str, Any]]] = {}   # talk key -> its shown cards' {question, lines}, in order
        self.settled: dict[str, int] = {}           # talk key -> intervals settled this session (shown, passed, held)
        self.attempts: dict[tuple[str, int], int] = {}     # (talk key, interval) -> how many times it was asked for
        self.retry_at: dict[tuple[str, int], float] = {}
        self.last_content: dict[str, float] = {}    # talk key -> its content when its last interval was settled
        self.asked: deque[float] = deque()          # talk clock epochs of the asks in the last hour (the ceiling)
        # (w22 T1b) talk key -> where the content of its last ask began and ended (its first line's start, from where
        # the talk was found, and its last line's end; talk clock epochs): a page lists the card only when that is
        # on the page, as the room's later word left it (Astra on 57ec077c, item 1: a card asked before the room's
        # word read what the word then left out)
        self.asked_from: dict[str, float] = {}
        self.asked_to: dict[str, float] = {}
        # (w22 T1b) talk key -> cards shown since the room heard it begin (its card clock starts again there); a
        # heard talk the room just said ended or reached its question time (`END_CARD_S`); a talk found by the room
        # whose stretch began again where the room heard it begin (a missed introduction: `Attendance` follows)
        self.heard_cards: dict[str, int] = {}
        self.begins: dict[str, int] = {}            # (w22 T1b) talk key -> times the room heard it begin (`Ask.begun`)
        self.stale: set[str] = set()                # (w22 T1b) talks whose last card was asked before that
        self.closing: Talk | None = None
        self.restarted: dict[str, float] = {}
        self.capped = False
        self.unsure: str | None = None              # the last slot logged unsure, so it is logged once
        self.last: tuple[Talk, str] | None = None  # the talk last found, kept while it is still named (sticky)
        self.recent: deque[tuple[str, float, float, str, tuple[str, ...]]] = deque(maxlen=RECENT)   # by line id
        self.found_at: float | None = None          # when his talk was last looked for (a line before it is late)
        self.no_ais: list[Span] = []                # (w15) the session's no-AIs gaps: nothing heard in them is used
        self.chatham: list[Span] = []               # (w15) its Chatham House spans: no one is named in a card
        self.signalled: tuple[Talk, float] | None = None   # (w16) the talk he said he is in (his START), since when
        self.ended: dict[str, float] = {}           # (w16) talk key -> when he said it ended (his END)
        self.room: list[Heard] = []                 # (w22 T1b) what the room said, in order (`room_event`)
        self.room_keys: set[str] = set()            # (w22 T1b) talks found as the room heard them: their stretches
        #                                             from before it heard them begin no longer count
        self.room_begun: float | None = None        # (w22 T1b) the room's stretch its first talk was found in
        self.unnamed = False                        # (D3) a talk begun on reads alone naming none is on (`room_event`)
        self.heard_end: dict[str, float] = {}       # (w22 T1b) talk key -> where the room said the talk he was in
        #                                             ended (or he did): not found again by his day or names while it
        #                                             says no talk

    # inputs
    def rules(self, no_ais: Iterable[Span], chatham: Iterable[Span]) -> None:
        """(w15) The session's no-AIs gaps and Chatham House spans (`session_rules`): what was heard in a gap is
        forgotten, the lines and the names alike, and nothing heard in one is taken."""
        self.no_ais, self.chatham = list(no_ais), list(chatham)
        # a line that meets a gap anywhere from its start to its end goes, so no word of the gap stays
        self.heard_lines = deque(x for x in self.heard_lines if not overlaps(self.no_ais, x[0] - x[1], x[0]))
        self.namings = deque(x for x in self.namings if not overlaps(self.no_ais, x[0] - x[1], x[0]))
        self.recent = deque((x for x in self.recent if not overlaps(self.no_ais, x[1] - x[2], x[1])), maxlen=RECENT)
        # a talk card shown in one is struck too (W15 Rules): never again sent to the writer as already shown
        self.shown = {k: [c for c in v if c.get("at") is None or not within(self.no_ais, c["at"])]
                      for k, v in self.shown.items()}

    def heard(self, at: dt.datetime, start: float, end: float, text: str, slugs: Iterable[str],
              line_id: str | None = None) -> None:
        """A final transcript line, heard at `at` on the talk clock, and the people named in it."""
        t = at.timestamp()
        seconds = max(0.0, min(LINE_MAX_S, float(end) - float(start)))
        if overlaps(self.no_ais, t - seconds, t):  # any of it in a no-AIs gap: none of it is taken
            return
        if text.strip():          # in the order heard: audio sent late after a dropout is timed when it was heard
            bisect.insort(self.heard_lines, (t, seconds, text.strip()), key=lambda x: x[0])
        if self.found_at is not None and t < self.found_at - LATE_S:   # filed late: where he was when it was heard
            then = which(at, self.day, lambda x: self.evidence(x, at))
            stage = then[0].stage if then is not None else None
        else:
            stage = self.last[0].stage if self.last is not None else None
        slugs = [slug for slug in slugs if slug]
        for slug in slugs:
            self.namings.append((t, seconds, slug, stage))
        self.welcomes |= {(t, slug) for slug in welcomed(self.people, text, slugs)}
        if line_id:
            self.recent.append((line_id, t, seconds, text.strip(), tuple(slugs)))
        while self.heard_lines and self.heard_lines[0][0] < t - KEEP_S:
            self.heard_lines.popleft()
        while self.namings and self.namings[0][0] < t - KEEP_S:
            self.namings.popleft()
        if len(self.welcomes) > 500:
            self.welcomes = {x for x in self.welcomes if x[0] >= t - KEEP_S}

    def signal(self, talk: Talk | None, at: float) -> None:
        """(w16, talk signals) His START on `talk`'s card at `at` (talk clock): he is in it from then, whatever was
        heard, until it ends or he says so (found by `signal`). None: his END; the talk he was found in is not found
        again by what is heard (it is over for him) unless he starts it again."""
        if talk is not None:
            self.ended.pop(talk.key, None)
            if self.signalled is None or self.signalled[0].key != talk.key:   # said again (a resend): from the first
                self.signalled = (talk, at)
            return
        was = self.signalled[0] if self.signalled is not None else self.last[0] if self.last is not None else None
        self.signalled = None
        if was is not None:
            self.ended[was.key] = at

    def programmed(self, talk: Talk) -> Talk | None:
        """(w16) `talk` as the programme has it now (the same start and stage; its end may have moved), whether it is
        still on or not; None when the programme no longer has it."""
        return next((t for t in self.day.on(talk.starts_at) if t.key == talk.key), None)

    def resume(self, talk: Talk, source: str, since: float) -> None:
        """A revived session's visit still open (its attended record): his talk is found again as it was, its stretch
        from his arrival, so its content counts from there and it stays found while the names are even."""
        if self.last is None:
            self.last = (talk, source)
            self.spans.setdefault(talk.key, []).append([since, since])
            self.floor = max(self.floor, since)
            if source == "room":                    # (w22 T1b) found as the room heard it, from its heard start
                self.room_keys.add(talk.key)
                self.room_begun = self.room[-1].start if self.room else since
                # its cards since then (restored), so its end card comes after a crash as without one, and never as
                # a second (Merge's verifier of edecd034, Astra 5: a crash inside a heard talk lost its end card)
                self.heard_cards[talk.key] = sum(1 for c in self.shown.get(talk.key, []) if (c.get("at") or 0) >= since)

    # (w22 T1b) the room's word --------------------------------------------------------------------------------------
    def room_event(self, event: dict[str, Any]) -> None:
        """A `room_talk` event the session wrote (`{state, at, by, talk?}`): what the room says from then on. A talk
        found as the room heard it, that the room heard end (not his END), is not found again by his day or names
        while the room says no talk; one it reopened (`resumed`) is again. *(D3)* A talk begun on reads alone naming
        none (parallel talks on, his stage unknown) and the record-only `between` that ends it are passed over: the
        cards and the visits go on as if the room had said nothing of it, so no card of the talk his day found is
        written from another talk's lines; the page keeps the stretch (`pages.heard_by_session` reads the events)."""
        skip, self.unnamed = passed_over(event, self.unnamed)
        if skip:
            return
        was = self.room[-1] if self.room else None
        room = self.last is not None and self.last[1] == "room" and was is not None and was.kind == "talk"
        if room and event.get("state") == "qa":
            self.closing = self.last[0]             # (w22 T1b) its question time began (`END_CARD_S`)
        if not room_add(self.room, event):
            return
        now = self.room[-1]
        if room and not now.resumed and now.by != "tap":
            self.closing = self.last[0]             # (w22 T1b) the room heard it end, or the next talk begin (not
            #                                         his END or START: he left)
            key, begun = self.last[0].key, self.begins.get(self.last[0].key, 0)
            for c in self.shown.get(key, []) if key in self.heard_cards else []:
                if c.get("begun") == begun and not c.get("off") and c.get("to") is not None \
                        and c["to"] > now.start + 1:
                    # a card that read past the end the room now heard (asked before its word, which came later)
                    # is off its page: not the card of the talk it heard (T1's end where its talk reads stopped)
                    c["off"] = True
                    self.heard_cards[key] = max(0, self.heard_cards[key] - 1)
        mine = self.spans.get(self.last[0].key) if self.last is not None else None
        if now.kind in ("between", CLOCK) and self.last is not None and (now.by == "tap" or (
                self.last[1] != "signal" and word_ends(now, self.last[1], mine[-1][0] if mine else float("-inf"),
                                                       self.last[0].starts_at.timestamp()))):
            # the talk he was in at the word, however found, is over at the room's word or his END (his START holds
            # against the room's word alone; `word_ends` says which talk the word ended); found again in this
            # stretch, its visit would reopen at the word and close at once, every tick
            # (the Dec 4 replay at d2/t1b-heard-talks-2 0657294: his END in a talk only the room found)
            self.heard_end[self.last[0].key] = now.start
        elif now.kind in ("between", CLOCK) and now.by != "tap" and self.last is None and was is not None \
                and was.kind == "talk" and was.talk:
            # a revived session's events, read before anything was found (Merge's verifier of 2cb75b3c, item 1): the
            # talk the stretch before named; one it did not name, the records mark (`Attendance.restore`)
            named = self.day.by_ref(was.talk, dt.datetime.fromtimestamp(was.start).astimezone())
            if named is not None:
                self.heard_end[named.key] = now.start
        elif now.resumed and was is not None and was.kind == "between":
            self.heard_end = {k: v for k, v in self.heard_end.items() if v != was.start}

    def room_restore(self, events: Iterable[dict[str, Any]]) -> None:
        """A revived session's `room_talk` events (its events file), in order."""
        for e in events:
            if isinstance(e, dict) and e.get("kind") == ROOM_EVENT:
                self.room_event(e)

    def word_ended(self, talk: Talk, at: float) -> None:
        """(w22 T1b) The room's word of no talk at `at` ended `talk` here: not found again while it says no talk."""
        self.heard_end[talk.key] = at

    def room_now(self) -> Heard | None:
        """What the room says now: its newest stretch; None before it has said anything (as before T1b)."""
        return self.room[-1] if self.room else None

    def room_cut(self) -> Heard | None:
        """The room's stretch of no talk, when it says none is under way (a heard end, or his END): nothing heard in
        it belongs to a talk; or its `clock` stretch, which ends the talk it reopened and says nothing of the rest.
        None otherwise."""
        now = self.room_now()
        return now if now is not None and now.kind in ("between", CLOCK) else None

    def room_until(self, talk: Talk, since: float | None = None) -> float:
        """When a visit found as the room heard it (`room`) ends at the latest, though the room still says it is on:
        its slot's length from its heard start (`since`), or its slot's end if later, and `ROOM_OVER_S` more. A talk the
        room reopened (`resumed`) ends at its slot's end (or the next talk's start on its stage) at the latest: the next
        session may have begun unannounced (the verifier of d6991621, a1 and b1). Once T1-14's bound gave the room's
        word up to the programme's clock (`clock`), or says no talk is on, a visit found at its word or after (one its
        word did not end, `word_ends`) ends at its slot's end."""
        reopened = self._reopened_end(talk)
        if reopened is not None:
            return reopened
        now = self.room_now()
        if now is not None and now.kind in ("between", CLOCK) and since is not None and since >= now.start - 0.002:
            return talk.ends_at.timestamp()
        length = (talk.ends_at - talk.starts_at).total_seconds()
        return max(talk.ends_at.timestamp(), (since if since is not None else 0.0) + length) + ROOM_OVER_S

    def _room_cap(self, talk: Talk) -> float:
        """Where a stretch of `talk` the room says is on stops counting: its slot's end once the room reopened it
        (`resumed`), else nowhere."""
        cap = self._reopened_end(talk)
        return cap if cap is not None else float("inf")

    def _reopened_end(self, talk: Talk) -> float | None:
        """When the room says `talk` goes on after it closed it (`resumed`): its slot's end, or the next talk's start
        on its stage when sooner (the verifier of d6991621, a1 and b1). None otherwise."""
        now = self.room_now()
        if now is None or now.kind != "talk" or not now.resumed:
            return None
        following = self.day.next_start(talk, clock.now())
        return min(talk.ends_at.timestamp(), following) if following is not None else talk.ends_at.timestamp()

    def room_start(self) -> float | None:
        """Where the talk the room heard begin, and still says is on, began; None when it says no such talk."""
        now = self.room_now()
        return now.start if now is not None and now.kind == "talk" else None

    def _spent(self) -> bool:
        """Whether the room heard another talk begin since his START: one it named, not his; or one it named none of
        after it heard a talk end (a mid-talk false end never spends it: his word holds, Merge's verifier of
        14220ae8, item 3)."""
        if self.signalled is None:
            return False
        talk, since = self.signalled
        ended = False
        for s in self.room:
            if s.start <= since:
                continue
            if s.kind in ("between", CLOCK):
                ended = True
            elif s.kind == "talk" and s.by != "tap" and ((s.talk and s.talk != talk.ref) or (not s.talk and ended)):
                return True
        return False

    def _by_room(self, at: dt.datetime) -> tuple[Talk, str] | None | bool:
        """Which talk the room says he is in at `at`: (talk, `room`), (talk, `signal`) for his START, found by his day
        or names while it says no talk, None for none, or False when the room has no word on it (nothing said yet, or
        talk mode his own tap began): as before."""
        now = self.room_now()
        if now is None or now.kind == "tap":
            return False
        if now.kind in ("between", CLOCK):
            if self.signalled is not None and (now.by != "tap" or self.signalled[1] >= now.start):
                return self.signalled[0], "signal"  # his START holds against the room's word, never his own END
            # (Merge's verifier of 14220ae8, item 5) the record follows his day or names as before, never back into
            # the talk the room heard end; the talk cards and the page leave the stretch out (`counts`, pages)
            got = self._as_heard(at)
            return None if got is None or got[0].key in self.heard_end else got
        named = self.day.by_ref(now.talk, at) if now.talk else None
        signalled = self.signalled if not self._spent() else None
        # the talk found in this stretch so far (it may have moved on from the one it began as)
        here = self.last[0] if self.last is not None and self.last[1] == "room" and self.room_begun == now.start \
            else None
        if named is not None and (signalled is None or signalled[0].key != named.key):
            cur = here if here is not None else named
            return self._moved_on(cur, at, named=cur.key == named.key) or cur, "room"
        if signalled is not None:
            return signalled[0], "signal"
        if here is not None:
            return self._moved_on(here, at) or here, "room"
        # the talk it is, as found where the room heard it begin (its word comes minutes later, the slot may be over)
        begun = dt.datetime.fromtimestamp(now.start, at.tzinfo) if now.start < at.timestamp() else None
        got = (self._as_heard(begun) if begun is not None else None) or self._as_heard(at)
        return (got[0], "room") if got is not None else None

    def _moved_on(self, cur: Talk, at: dt.datetime, named: bool = False) -> Talk | None:
        """(w22 T1b) The talk the room's stretch goes on as, when it is no longer `cur` though the room never heard
        `cur` end (a missed introduction: Astra and Merge's verifier of 14220ae8, item 5): the next one his day or
        names find on its stage once `cur`'s slot has been over ROOM_RESUME_S (the room's word of its end may yet
        come), or one whose speaker is named MOVE_NAMINGS times (once its slot is over when the room `named` it). It
        begins at `cur`'s slot's end at the latest (`_found`). None while it is still `cur`."""
        got = self._as_heard(at)
        if got is None or got[0].key == cur.key:
            return None
        if self.evidence(got[0], at)[1] >= MOVE_NAMINGS and not (named and cur.on(at)):
            return got[0]
        over = at.timestamp() >= cur.ends_at.timestamp() + ROOM_RESUME_S
        return got[0] if over and got[0].stage == cur.stage else None

    def said_none(self, a: float, b: float) -> bool:
        """(w22 T1b) Whether the room said no talk was under way through all of `a` to `b` (one stretch of it)."""
        return any(s.kind == "between" and s.start <= a and (s.end is None or b <= s.end) for s in self.room)

    def counts(self, t: float, talk: Talk) -> bool:
        """(w22 T1b) Whether a line heard at `t` may count for a card of `talk`: not in a stretch the room said no talk
        was under way (a heard end, his END), but where his START on it holds against the room's word."""
        return not any(s.kind == "between" and s.start <= t and (s.end is None or t < s.end)
                       and not start_holds(self.room, i, talk.ref, talk.ends_at.timestamp())
                       for i, s in enumerate(self.room))

    def forget(self, ids: Iterable[str]) -> None:
        """Lines a later label claimed as his words to the app (W12 Help): out of the content and the namings."""
        ids = set(ids)
        for _, t, seconds, text, slugs in [x for x in self.recent if x[0] in ids]:
            if (t, seconds, text) in self.heard_lines:
                self.heard_lines.remove((t, seconds, text))
            self.namings = deque(n for n in self.namings if not (n[0] == t and n[1] == seconds and n[2] in slugs))
        self.recent = deque((x for x in self.recent if x[0] not in ids), maxlen=RECENT)

    def strike_cards(self, ids: Iterable[str]) -> None:
        """(d3; Merge's verifier, train 91, item 7) Talk cards struck: their words are never again sent to the writer
        as already on his phone. Each keeps its place, so no card's number is used again and its talk's card clock
        stands."""
        ids = {str(x) for x in ids}
        for cards in self.shown.values():
            for c in cards:
                if c.get("id") is not None and str(c["id"]) in ids:
                    c.update(question=None, lines=[])

    def replay(self, rows: Iterable[dict[str, Any]], capture: fcapture.CaptureClock | None = None) -> None:
        """A revived session's final transcript lines of the last KEEP_S (transcript.jsonl), with who they named, each
        timed when it was heard (`capture`), else when it was emitted."""
        cutoff = clock.now().timestamp() - KEEP_S
        for r in rows:
            text = r.get("text")
            at = line_time(r, capture) if r.get("final", True) and isinstance(text, str) else None
            if at is None or at.timestamp() < cutoff:
                continue
            # each naming with the stage he was found on then, as live (a mention of the next stage counts nothing)
            kept, self.last = self.last, which(at, self.day, lambda t, at=at: self.evidence(t, at))
            try:
                self.heard(at, float(r.get("audio_start") or 0), float(r.get("audio_end") or 0), text,
                           named_slugs(self.people, text))
            finally:
                self.last = kept

    def counted(self, talk: Talk, now: float) -> list[tuple[float, float, float]]:
        """The namings of `talk`'s speakers that count for it, up to `now`: (its line's end, the line's seconds,
        weight). One in its slot weighs 1; one in the lead window LEAD_WEIGHT, and only when he was then in no talk or
        in one on the same stage (the chair's welcome; a talk on another stage saying who is next door counts
        nothing)."""
        start, slugs = talk.starts_at.timestamp(), set(talk.slugs)
        out = []
        for t, seconds, slug, stage in self.namings:
            if slug in slugs and start - LEAD_S <= t <= now:
                if t >= start:
                    out.append((t, seconds, 1.0))
                elif stage is None or stage == talk.stage:
                    out.append((t, seconds, LEAD_WEIGHT))
        return out

    def evidence(self, talk: Talk, at: dt.datetime) -> tuple[float, int]:
        """The weight of the namings that count for `talk` at `at`, each halving every HALF_LIFE_S, and their count."""
        now = at.timestamp()
        found = self.counted(talk, now)
        return sum(w * 0.5 ** ((now - t) / HALF_LIFE_S) for t, _, w in found), len(found)

    def arrival(self, talk: Talk, source: str, since: float) -> float | None:
        """When he came into `talk`, by evidence, no earlier than `since`: found by its speaker's name (or his pick,
        named), the start of the first line of the last run of namings after `since` that count (from the lead window:
        the chair's welcome, so he may be early; a stray mention minutes before is not it); else from the first line
        heard after the talk began, with the quiet before it up to SETTLE_S, never before the talk's start (no early
        without evidence). Never before the end of a line heard before it. None before any such line."""
        if source == "signal" and self.signalled is not None and self.signalled[0].key == talk.key:
            return max(since, self.signalled[1])      # (w16) he said so: from his tap, no line needed
        if source == "room":                          # (w22 T1b) the room heard it begin: from then, no line needed;
            heard = self.room_start()                 # a stretch that names no talk, from LEAD_S before its slot at
            if heard is None:                         # the earliest (an opener before it: Merge's verifier, item 9)
                return None
            now = self.room_now()
            if now is not None and not now.talk:
                heard = max(heard, talk.starts_at.timestamp() - LEAD_S)
            return max(since, heard)
        start = talk.starts_at.timestamp()
        low = max(since, start - LEAD_S)
        first = None
        named = [(t, sec) for t, sec, _ in sorted(self.counted(talk, float("inf"))) if t > low]
        if named and source in ("heard", "my_day"):
            # the last run of its namings: one further back than RUN_S is a stray mention, not when he came in
            k = len(named) - 1
            while k > 0 and named[k][0] - named[k - 1][0] <= RUN_S:
                k -= 1
            # before the talk began only a welcome counts (early); a bare mention then is not when he came in
            run = [(t, sec) for t, sec in named[k:] if t - sec >= start or any(
                (t, slug) in self.welcomes for slug in talk.slugs)]
            if run:
                first = (run[0][0], run[0][0] - run[0][1])
            else:
                low = max(low, start)
        if first is None:
            low = max(low, start)
            line = next(((t, sec) for t, sec, _ in self.heard_lines if t > low), None)
            if line is None:
                return None
            first = (line[0], line[0] - line[1] - SETTLE_S)
        before = max((t for t, _, _ in self.heard_lines if t < first[0] - EDGE_S), default=low)   # not its twin
        return max(low, before, first[1])

    def _heard_begin(self, key: str) -> None:
        """(w22 T1b) The room heard talk `key` begin: its card clock starts again there, on what it heard, and it has
        had no card since (Merge's verifier of 92133374, B5: a card made of the conversation before it was its only
        one)."""
        self.last_content[key] = 0.0
        self.heard_cards[key] = 0
        self.begins[key] = self.begins.get(key, 0) + 1

    def begun(self, key: str) -> float | None:
        """When the stretch of `key` now found began (its arrival): where a talk left for it ends."""
        mine = self.spans.get(key) if self.last is not None and self.last[0].key == key else None
        return mine[-1][0] if mine else None

    def found_in(self, key: str, t: float) -> bool:
        """Whether a line heard at `t` (its end) falls in a stretch `key` was found, from his arrival (after it)."""
        return any(a < t <= b for a, b in self.spans.get(key, []))

    def found_from(self, key: str, t: float) -> float:
        """(w22 T1b) Where the stretch `key` was found in that holds a line heard at `t` (its end) began."""
        return next((a for a, b in self.spans.get(key, []) if a < t <= b), float("-inf"))

    def _found(self, found: tuple[Talk, str] | None, at: dt.datetime) -> None:
        """The stretches each talk was found: one begins at his arrival (`arrival`), no earlier than the end of the
        one before (a talk left for another ends where the other's evidence begins), and runs while it is found.
        *(w22 T1b)* A talk the room heard (`room`) is a stretch of its own from the room's heard start, never cut at
        its slot's end; it ends where the room's word changed, and its stretches from before the room heard it begin
        (his day, a hallway) no longer count."""
        now, last = at.timestamp(), self.last
        mine = self.spans.get(last[0].key) if last is not None else None
        room = found is not None and found[1] == "room"
        if found is not None and last is not None and found[0].key == last[0].key and mine \
                and room == (last[1] == "room"):
            mine[-1][1] = max(mine[-1][1], min(now, self._room_cap(last[0])) if room
                              else min(now, last[0].ends_at.timestamp()))
            if room and self.room:                  # (w22 T1b) a talk heard begin again goes on as the same talk,
                heard = self.room[-1]               # but one the room's stretch moved him on to (a missed
                if heard.kind == "talk" and heard.start != self.room_begun and self.room_begun is not None \
                        and self.room_begun + EDGE_S < mine[-1][0] < heard.start:
                    # introduction) begins where the room now heard it begin: what came before was never it, for
                    # the record, the cards and the page (Merge's verifier of 92133374, item 1)
                    self.spans[last[0].key] = [[heard.start, max(now, heard.start)]]
                    self.restarted[last[0].key] = heard.start
                    self._heard_begin(last[0].key)
                self.room_begun = heard.start
            return
        floor = mine[-1][0] if mine else self.floor
        if mine:                                    # a stretch never runs past its talk's end
            stop = min(now, last[0].ends_at.timestamp())
            if last[1] == "room":                   # (w22 T1b) the room's talk: to where the room's word changed,
                word = self.room_now()              # or, moved on to another in the same stretch (a missed
                if word is not None and word.start > mine[-1][0] and word.start != self.room_begun:
                    stop = min(now, word.start)     # introduction), its slot's end at the latest
                elif room and found is not None and found[0].key != last[0].key:
                    stop = min(now, last[0].ends_at.timestamp())
                else:
                    stop = now
                stop = min(stop, self._room_cap(last[0]))
            mine[-1][1] = max(mine[-1][0], stop)
            self.floor = mine[-1][1]
            # and the next never begins before the last naming of the talk he leaves, unless he said so (w16, Astra
            # on a1c1574b): his START is when he left, whatever was heard of that talk before the tap came in; nor
            # (w22 T1b) the room, which heard where the next began
            if found is None or found[1] not in ("signal", "room"):
                floor = max([floor] + [t for t, _, _ in self.counted(last[0], now)])
        if found is None:
            return
        if room:
            word = self.room_now()
            first = word is not None and word.start != self.room_begun   # the first talk found in the room's stretch
            arrived = self.arrival(found[0], "room", float("-inf") if first else max(floor, self.floor))
            self.room_begun = word.start if word is not None else self.room_begun
            if first and found[0].key not in self.room_keys:
                self._heard_begin(found[0].key)     # (one heard before counts on what was heard already)
        else:
            arrived = self.arrival(found[0], found[1], floor)
        # no line heard in it yet: it begins where it could (a line stamped just before this tick still counts)
        begin = arrived if arrived is not None else max(floor, found[0].starts_at.timestamp())
        if mine:
            mine[-1][1] = max(mine[-1][0], min(mine[-1][1], begin))
        if room and found[0].key not in self.room_keys:
            self.spans[found[0].key] = []           # (w22 T1b) what was found of it before the room heard it begin
            self.room_keys.add(found[0].key)
        self.floor = begin
        self.spans.setdefault(found[0].key, []).append([begin, now])

    def restore(self, cards: Iterable[dict[str, Any]], unshown: Iterable[dict[str, Any]] = ()) -> None:
        """A revived session's talk cards (cards.jsonl), so none is shown twice and none's number is used again, and
        every interval asked for (its card, or its rows in unshown.jsonl), so none is asked for again."""
        for c in cards:
            talk = c.get("talk") if c.get("kind") == KIND else None
            if isinstance(talk, dict) and isinstance(talk.get("key"), str):
                when = wall_to_talk(c.get("emitted_at"))
                self.shown.setdefault(talk["key"], []).append({"question": c.get("question"),
                                                               "lines": c.get("lines") or [],
                                                               "at": when.timestamp() if when else None,
                                                               "id": c.get("id")})   # (d3) struck by id
                self._settled_at(talk)
        for u in unshown:
            if u.get("trigger") == TRIGGER and isinstance(u.get("talk"), dict):
                self._settled_at(u["talk"])

    def _settled_at(self, talk: dict[str, Any]) -> None:
        key, minutes = talk.get("key"), talk.get("minutes")
        if isinstance(key, str) and isinstance(minutes, (int, float)):
            self.last_content[key] = max(self.last_content.get(key, 0.0), float(minutes) * 60.0)

    # what is due
    def content(self, talk: Talk, at: dt.datetime) -> float:
        """Seconds of speech heard in the talk: in the stretches it was found, from his arrival (never the hallway)."""
        now = at.timestamp()
        return sum(s for t, s, _ in self.heard_lines
                   if t <= now and self.found_in(talk.key, t) and self.counts(t, talk))

    def find(self, at: dt.datetime) -> tuple[Talk, str] | None:
        """The talk he is in at `at` and how it was found (`which`), or None when unsure (logged once a slot). A talk
        found stays found while the names are even, and one naming of another talk's speaker never moves him: it
        takes MOVE_NAMINGS (a mention of the stage next door is not a move)."""
        self.found_at = at.timestamp()
        if self.signalled is not None:              # (w16) the talk he started, as the programme has it now: one
            said, since = self.signalled            # moved later since his START is still his until its new end,
            now = next((t for t in self.day.on(at) if t.key == said.key), None)   # one cut short is over at that end
            cut = now is None and said.on(at) and self.programmed(said) is not None   # (and one gone from it stays)
            self.signalled = (now, since) if now is not None else self.signalled if said.on(at) and not cut else None
        room = self._by_room(at)                    # (w22 T1b) the room first, once it has said something
        if room is not False:
            found: tuple[Talk, str] | None = room
        elif self.signalled is not None:
            found = (self.signalled[0], "signal")   # his word, over anything heard
        else:
            found = self._as_heard(at)
        self._found(found, at)
        self.last = found
        if found is None:
            on = self.day.on(at)
            slot = ",".join(t.key for t in on)
            if on and slot != self.unsure:
                self.unsure = slot
                log("talk_unsure", on=len(on), keys=[t.key for t in on])
        return found

    def _as_heard(self, at: dt.datetime) -> tuple[Talk, str] | None:
        """The talk he is in by what is heard and his day (`which`): the one found before stays while the names are
        even, and one naming of another talk's speaker never moves him; none he said had ended."""
        found = which(at, self.day, lambda t: self.evidence(t, at))
        last = self.last if self.last is not None and self.last[0].on(at) else None
        if last is not None and self.evidence(last[0], at)[0] > 0:
            if found is None or (found[0].key != last[0].key and self.evidence(found[0], at)[1] < MOVE_NAMINGS):
                found = last if last[1] != "room" else (last[0], "heard")   # (w22 T1b) the room no longer says it
        if found is not None and found[0].key in self.ended:
            found = None                            # (w16) he said it ended: not found again by what is heard
        return found

    def last_heard(self) -> tuple[float, float] | None:
        """The newest line heard: its talk clock epoch and seconds of speech."""
        return self.heard_lines[-1][:2] if self.heard_lines else None

    def back_at(self, since: float) -> float | None:
        """(w22 T1b) Where the first line heard after `since` began (the quiet before it up to SETTLE_S counting), never
        before `since`; None before any such line."""
        line = next(((t, sec) for t, sec, _ in self.heard_lines if t > since), None)
        return max(since, line[0] - line[1] - SETTLE_S) if line is not None else None

    def due(self, at: dt.datetime, found: tuple[Talk, str] | None | bool = False) -> Ask | None:
        """The card due at `at`, or None, in the talk `found` (looked for here when not given). The caller asks once
        per tick, and not while a card is being written."""
        if found is False:
            found = self.find(at)
        if self.every is None:
            return None
        final = self.closing                        # (w22 T1b) a heard talk's end or question time: one card if it
        if final is not None and (self.heard_cards.get(final.key) != 0   # has had none since the room heard it
                                  or self.content(final, at) < END_CARD_S):   # begin and holds END_CARD_S of it
            final = self.closing = None
        if final is not None:
            talk, source = final, "room"
            heard = self.content(talk, at)
        elif not found:
            return None
        else:
            talk, source = found
            heard = self.content(talk, at)
            # A card at each interval of content, a whole interval after the one before was settled: a talk found
            # late never gets two at once.
            if heard < self.last_content.get(talk.key, 0.0) + self.every:
                return None
        key = (talk.key, self.settled.get(talk.key, 0))
        if at.timestamp() < self.retry_at.get(key, 0.0):
            return None
        now = at.timestamp()
        while self.asked and self.asked[0] <= now - 3600.0:
            self.asked.popleft()
        if len(self.asked) >= MAX_ASKS_PER_HOUR:   # the hard ceiling, whatever the interval or a fault
            if not self.capped:
                self.capped = True
                log("talk_ceiling", asks=len(self.asked), talk=talk.key)
            return None
        self.capped = False
        self.asked.append(now)
        self.attempts[key] = self.attempts.get(key, 0) + 1
        self.closing = None
        n = len(self.shown.get(talk.key, [])) + 1
        # (w22 T1b) its earlier cards, those of the talk the room heard: never one asked before the room heard it
        # begin, nor one that read past the end it then heard (Merge's verifier of 92133374, B2: a card of the
        # conversation before the talk rode into each later request)
        begun = self.begins.get(talk.key, 0)
        earlier = tuple(c for c in self.shown.get(talk.key, []) if c.get("begun", begun) == begun and not c.get("off"))
        # (w22 T1b) once the room has said anything, only what a page of the talk could hold so far: inside a
        # stretch it says the talk may be on, the whole line (a second either side), as `pages.Source` judges it
        # (Astra on 57ec077c, item 1: a card read the conversation before his START or the heard start; on
        # b6cd52ca, item 4: nor past the slot of a talk it never heard end)
        on = room_on(self.room, talk.ref or None, talk.ends_at.timestamp(), talk.starts_at.timestamp()) \
            if self.room else None
        used = [(t, s, text) for t, s, text in self.heard_lines
                if t <= at.timestamp() and self.found_in(talk.key, t) and self.counts(t, talk)
                and (on is None or any(a - 1 <= t - s and t <= b + 1 for a, b in on))]
        lines = tuple((t - talk.starts_at.timestamp(), text) for t, _, text in used)
        if used:                                    # from where the talk was found (a line across his arrival)
            self.asked_from[talk.key] = min(max(t - s, self.found_from(talk.key, t)) for t, s, _ in used)
            self.asked_to[talk.key] = max(t for t, _, _ in used)
        else:
            self.asked_from.pop(talk.key, None)
            self.asked_to.pop(talk.key, None)
        speakers = tuple(p for p in (self.people.by_slug.get(s) if self.people is not None else None
                                     for s in talk.slugs[:MAX_SPEAKERS]) if p is not None)
        if overlaps(self.chatham, talk.starts_at.timestamp(), talk.ends_at.timestamp()):
            # (w15) under the Chatham House rule nothing given to the writers names anyone: no speakers' names,
            # entries or dossiers; they are told to name no one
            return Ask(replace(talk, speakers=(), title=""), n, source, round(heard / 60.0, 1), lines, (), earlier,
                       heard, chatham=True, final=final is not None, begun=begun)
        return Ask(talk, n, source, round(heard / 60.0, 1), lines, speakers, earlier, heard, final=final is not None,
                   begun=begun)

    def done(self, ask: Ask, card: dict[str, Any] | None, failed: bool, at: dt.datetime) -> None:
        """What became of a card asked for: shown (`card`), not this talk, nothing to say or held (neither: the next
        one is due at the next interval), or failed (asked once more after RETRY_S, then given up)."""
        key = (ask.talk.key, self.settled.get(ask.talk.key, 0))
        if card is None and failed and self.attempts.get(key, 0) < 2:
            self.retry_at[key] = at.timestamp() + RETRY_S
            if ask.final:                           # (w22 T1b) its end card, asked once more
                self.closing = ask.talk
            return
        # (w22 T1b) a card asked before the room heard its talk begin (written across the word) is shown, but counts
        # neither as a card of what the room heard nor on its card clock, which started again at the heard start
        # (Merge's verifier of edecd034, Astra 4: a stale card reset the clock, and the talk got no card)
        fresh = ask.begun == self.begins.get(ask.talk.key, 0)
        (self.stale.discard if fresh else self.stale.add)(ask.talk.key)
        if card is not None:                        # (w22 T1b) where what it read ended, under which heard begin
            self.shown.setdefault(ask.talk.key, []).append({"question": card.get("question"),
                                                            "lines": card.get("lines") or [], "at": at.timestamp(),
                                                            "to": self.asked_to.get(ask.talk.key),
                                                            "begun": ask.begun, "id": card.get("id")})
            if ask.talk.key in self.heard_cards and fresh:
                self.heard_cards[ask.talk.key] += 1
        self.settled[ask.talk.key] = key[1] + 1
        if fresh:
            self.last_content[ask.talk.key] = ask.seconds or ask.minutes * 60.0


def welcomed(people: fpeople.People | None, text: str, slugs: Iterable[str]) -> list[str]:
    """Of the people a line names (`slugs`), those it welcomes: the name (whole, or one of its words) right after a
    welcome phrase (WELCOME_BEFORE), the chair's welcome. Without the people file, any name-like word right after
    one welcomes every one the line names."""
    slugs = [slug for slug in slugs if slug]
    if not slugs or not WELCOME.search(text):
        return []
    by_slug = getattr(people, "by_slug", None) or {}
    out = []
    for slug in slugs:
        name = str((by_slug.get(slug) or {}).get("name") or "")
        names = [name] + [w for w in name.split() if len(w) >= 3] if name else []
        if not names:
            if re.search(WELCOME_PHRASE + r"[\s,:]+(?!back\b)(?-i:[A-Z])", text, re.I):
                out.append(slug)
            continue
        if any(WELCOME_BEFORE.search(text[:m.start()]) for n in names
               for m in re.finditer(r"\b" + re.escape(n) + r"\b", text, re.I)):
            out.append(slug)
    return out


def named_slugs(people: fpeople.People | None, text: str) -> list[str]:
    """The slugs of everyone a line names (the server's person-card matching), or none when it cannot be read."""
    try:
        return [str(p.get("slug") or "") for p, _, _ in (people.named_as(text) if people is not None else [])]
    except Exception:
        return []


def for_session(realm: str, people: fpeople.People | None, cards: Iterable[dict[str, Any]] = (),
                unshown: Iterable[dict[str, Any]] = (), attended: bool = False) -> SessionTalks | None:
    """A personal session's talks: its cards (`every` None when FAMILIAR_TALK_EVERY is off, or cannot be read:
    logged) and which talk he is in, for the attended talks (`attended`); None when neither is wanted."""
    if realm != "personal":
        return None
    try:
        every = every_s()
    except ValueError as e:
        log("talks_off", error=str(e))
        every = None
    if every is None and not attended:
        return None
    talks = SessionTalks(every, Day(people), people)
    talks.restore(cards, unshown)
    return talks


# --- writing a card -------------------------------------------------------------------------------------------------

@dataclass
class Written:
    """What the writers returned: the question and the lines (agent -> text) that show, every call's row, and each
    reply that did not show ({step, model, reason, text, agent}). `reason` is why there is no card, else None."""

    question: str | None = None
    lines: dict[str, str] = field(default_factory=dict)
    rows: list[dict[str, Any]] = field(default_factory=list)
    unshown: list[dict[str, Any]] = field(default_factory=list)
    reason: str | None = None
    failed: bool = False


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else "+"
    s = int(abs(seconds))
    return f"{sign}{s // 60}:{s % 60:02d}"


def _hm(at: dt.datetime) -> str:
    return f"{at.hour % 12 or 12}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"


def _times(talk: Talk) -> str:
    """`Sun Dec 6, 2:00 PM to 2:30 PM`, on the conference's clock."""
    start, end = talk.starts_at.astimezone(fpeople.TALK_ZONE), talk.ends_at.astimezone(fpeople.TALK_ZONE)
    return f"{start:%a %b} {start.day}, {_hm(start)} to {_hm(end)}"


def _entry(person: dict[str, Any], dossiers: Path | None) -> str:
    slug = str(person.get("slug") or "")
    name = fpeople.text_field(person, "shown_as") or str(person.get("name") or "")
    parts = [f'<speaker name="{name}">']
    for key in ("listed_as", "one_line", "lately"):
        value = fpeople.text_field(person, key).strip()
        if value:
            parts.append(f"{key}: {link_text(value)}")
    if dossiers is not None and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", slug):
        try:
            text = (dossiers / f"{slug}.md").read_text(encoding="utf-8", errors="replace")[:DOSSIER_CHARS]
        except OSError:
            text = ""
        if text.strip():
            parts.append(f"<dossier>\n{text.strip()}\n</dossier>")
    parts.append("</speaker>")
    return "\n".join(parts)


SOURCE_WORDS = {"my_day": "He picked this talk for his day.",
                "heard": "Its speaker was named in the room just before or during it.",
                "whole_venue": "It is the only talk on, in the main hall.",
                "signal": "He said he is in this talk: he tapped START on its card.",
                "room": "The room heard this talk begin (an introduction or applause); the transcript is from then on."}
ASKS = {
    "gregorovich": (
        'Write two things, as one JSON object and nothing else: {"question": "...", "line": "..."}\n'
        f"- question: one question for Atin to ask aloud in this talk's Q&A, as his own. Specific to what this speaker "
        f"has said today, worth the room's minute, one the speaker will be glad to be asked, not one the talk already "
        f"answered. Under {QUESTION_WORDS} words.\n"
        f"- line: your own line on what this talk is one move away from: the step it is about to take, or should. "
        f"Under {LINE_WORDS} words, unsigned: the card names you."),
    "phosphor": (
        'Write one thing, as one JSON object and nothing else: {"line": "..."}\n'
        f"- line: your own line on what this talk is one move away from. Atin may carry it to the speaker as yours "
        f"(\"my agent Phosphor thinks ...\"). Under {LINE_WORDS} words, unsigned: the card names you."),
}


def frame(ask: Ask, agent: str, event: str = "", dossiers: Path | None = None, every_min: float = 15.0) -> str:
    """The one user turn of a talk card's request for `agent`. The canon is the system prompt, verbatim; this is all
    that is added."""
    talk = ask.talk
    title = f'"{talk.title}"' if talk.title else "untitled"
    head = [f"[familiar: a talk card. Atin's phone shows one every {every_min:g} minutes of a talk's content, with a "
            "question for its Q&A from GregorOvich and a line each from GregorOvich and Phosphor.]",
            f"You are with Atin{f' at {event}' if event else ''}, in the audience of a talk: {title}, by {talk.label}"
            f"{f', {talk.stage}' if talk.stage else ''}, {_times(talk)}. {SOURCE_WORDS.get(ask.source, '')}",
            f"Below: what is known of the speaker, and what the room's microphone has heard since just before the talk "
            f"began ({ask.minutes:g} minutes of speech so far). It is speech-to-text: names and terms are often "
            "misspelt, so read them as what they sound like.",
            ASKS[agent],
            *([fangle.talk_card(ask.chatham, ask.mix)] if fangle.on() else []),   # (w19) the angle, (w20) his mix
            "If what was heard is not this talk (a conversation, a hallway, another talk), or there is too little of "
            "it to say something true, reply NOTHING."]
    if ask.chatham:
        head.append(CHATHAM_WORDS)
    if ask.earlier:
        shown = []
        for card in ask.earlier:
            if card.get("question"):
                shown.append(f"- question: {card['question']}")
            for line in card.get("lines") or []:
                if isinstance(line, dict) and line.get("text"):
                    shown.append(f"- {SHOWN_AS.get(str(line.get('agent')), line.get('agent'))}: {line['text']}")
        if shown:
            head.append("Already on his phone for this talk; say something new:\n" + "\n".join(shown))
    body = [f"<speakers>\n{chr(10).join(_entry(p, dossiers) for p in ask.speakers)}\n</speakers>"
            if ask.speakers else "<speakers>none known</speakers>"]
    text = "\n".join(f"[{_clock(s)}] {line}" for s, line in ask.lines)
    if len(text) > TRANSCRIPT_CHARS:
        text = "[...]\n" + text[-TRANSCRIPT_CHARS:].split("\n", 1)[-1]
    body.append(f"<transcript>\n{text}\n</transcript>")
    return "\n\n".join(head) + "\n\n" + "\n\n".join(body)


def fit(text: str, words: int) -> str:
    """`text` under `words` words: its whole sentences that fit, else its first words and an ellipsis."""
    body = " ".join(str(text).split())
    if len(body.split()) < words:
        return body
    out = ""
    for sentence in re.findall(r"[^.!?]+[.!?]+[\"')\]]*\s*", body):
        if len((out + sentence).split()) >= words:
            break
        out += sentence
    if out.strip():
        return out.strip()
    return " ".join(body.split()[:words - 1]) + "…"


SIGNED = re.compile(r"^\s*(?:gregorovich|phosphor)\s*:\s*|\s*[-–—]+\s*(?:gregorovich|phosphor)\W*$", re.IGNORECASE)


def unsigned(line: str) -> str:
    """A line without its writer's name before or after it (`Phosphor: ...`, `... —Phosphor`): the card names it."""
    return SIGNED.sub("", line).strip() or line


def read(text: str, keys: tuple[str, ...]) -> tuple[dict[str, str] | None, str | None]:
    """A writer's reply: the first JSON object holding every one of `keys` as text, and None; or None and why not
    (`empty`, `nothing`, `not_json`, `no_text`)."""
    raw = (text or "").strip()
    if not raw:
        return None, "empty"
    if fl.said_nothing(raw):
        return None, "nothing"
    for brace in re.finditer(r"\{", raw):
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw, brace.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            got = {k: " ".join(str(obj.get(k) or "").split()) for k in keys}
            if all(isinstance(obj.get(k), str) for k in keys):
                if not all(got.values()):
                    return None, "no_text"
                if any(fl.said_nothing(v) for v in got.values()):
                    return None, "nothing"
                return got, None
    return None, "not_json"


class Writer:
    """Writes a talk card: one call per agent, at once, each on its own canon, through one `backend` (blocking
    `call(request[, within])`; `familiar.listener.LiveBackend` in `serve`)."""

    def __init__(self, backend: Any, config: fcanon.ListenerConfig, event: str = "", dossiers: Path | None = None):
        self.backend, self.config, self.event, self.dossiers = backend, config, event, dossiers

    def set_out(self, out: bool) -> None:
        setter = getattr(self.backend, "set_out", None)
        if setter is not None:
            setter(out)

    async def write(self, ask: Ask, every_min: float) -> Written:
        out = Written()
        canons: dict[str, hcanon.Canon] = {}
        for agent in AGENTS:
            try:
                canons[agent] = fcanon.load(fcanon.agent_canon_path(agent))
            except Exception as e:                # a canon that cannot be read costs its voice
                log("talk_canon_missing", agent=agent, error=type(e).__name__)
                out.unshown.append({"step": TRIGGER, "agent": agent, "model": self.config.model, "reason": "error",
                                    "text": "", "error": "canon"})
        results = await asyncio.gather(*(self._one(agent, canons[agent], ask, every_min) for agent in canons))
        for agent, (got, row, miss) in zip(canons, results, strict=True):
            if row is not None:
                out.rows.append(row)
            if miss is not None:
                out.unshown.append(miss)
            if got is None:
                continue
            if agent == "gregorovich":
                out.question = fit(got["question"], QUESTION_WORDS)
            out.lines[agent] = fit(unsigned(got["line"]), LINE_WORDS)
        if out.question is None:
            reasons = [m["reason"] for m in out.unshown if m.get("agent") == "gregorovich"]
            out.reason = reasons[0] if reasons else "error"
            if any(m["reason"] == "off_record" for m in out.unshown):
                out.reason = "off_record"           # he went off the record: held, never a failure to ask again
            out.failed = out.reason in FAILED
            for agent in list(out.lines):          # no question, no card: the lines it would have carried go unseen
                out.unshown.append({"step": TRIGGER, "agent": agent, "model": self.config.model,
                                    "reason": "no_question", "text": out.lines.pop(agent)})
        return out

    async def _one(self, agent: str, canon: hcanon.Canon, ask: Ask, every_min: float
                   ) -> tuple[dict[str, str] | None, dict[str, Any] | None, dict[str, Any] | None]:
        keys = ("question", "line") if agent == "gregorovich" else ("line",)
        messages = [{"role": "user", "content": frame(ask, agent, self.event, self.dossiers, every_min)}]
        request = fl.hour_cache(_canon_cache_only(fcanon.build(canon, messages, self.config)))
        at, t0 = now_local(), time.monotonic()
        args = (request, DEADLINE_S) if isinstance(self.backend, fl.LiveBackend) else (request,)
        work = asyncio.ensure_future(asyncio.to_thread(self.backend.call, *args))
        work.add_done_callback(lambda t: t.cancelled() or t.exception())
        try:
            answer = await asyncio.wait_for(asyncio.shield(work), DEADLINE_S + 5)
        except asyncio.TimeoutError:
            answer = fl.Answer(False, reason="late")
        except Exception as e:                    # one voice's fault costs that voice, never the other's
            log("talk_call_error", agent=agent, error=type(e).__name__)
            answer = fl.Answer(False, reason=type(e).__name__)
        usage = answer.usage or {}
        usd = fl.est_usd(self.backend.model, usage, fl.priced_usage(request, usage))
        counts = {k: int(usage.get(k) or 0) for k in fl.USAGE_KEYS}
        row = None
        if answer.ok or any(counts.values()):
            row = {"at": at, "model": self.backend.model, "trigger": TRIGGER, "step": TRIGGER, "agent": agent,
                   **counts, "usd": round(usd, 6), "latency_s": round(time.monotonic() - t0, 2), "ok": answer.ok,
                   "system_sha256": fcanon.system_sha256(canon), "tools": []}
        if not answer.ok:
            reason = {"late": "late", "ai_out": "off_record"}.get(str(answer.reason), "error")
            return None, row, {"step": TRIGGER, "agent": agent, "model": self.backend.model, "reason": reason,
                               "text": "", "error": str(answer.reason or "error")[:200]}
        got, why = read(answer.text, keys)
        if got is None:
            return None, row, {"step": TRIGGER, "agent": agent, "model": self.backend.model, "reason": why,
                               "text": (answer.text or "")[:fl.UNSHOWN_CAP]}
        return got, row, None


def _canon_cache_only(request: dict) -> dict:
    """The request with its cache breakpoint on the canon alone: a talk card's user turn is never sent twice (each
    card's frame differs from its first lines, and each voice has its own canon), so caching it would only cost."""
    for message in request.get("messages") or []:
        if isinstance(message.get("content"), list):
            for block in message["content"]:
                block.pop("cache_control", None)
    return request


class FakeBackend:
    """`--listener fake`: no network. The question and the lines name the card's number and the agent."""

    model = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def call(self, request: dict) -> Any:
        self.calls += 1
        content = request["messages"][-1]["content"]
        text = content if isinstance(content, str) else "".join(b.get("text", "") for b in content)
        n = len(re.findall(r"^- question: ", text, re.MULTILINE)) + 1
        if '{"question"' in text:
            reply = json.dumps({"question": f"fake question {n}", "line": f"fake gregorovich line {n}"})
        else:
            reply = json.dumps({"line": f"fake phosphor line {n}"})
        return fl.Answer(True, text=reply, content=[{"type": "text", "text": reply}], usage={})


def writer_factory(listener_mode: str) -> Callable[[], Writer] | None:
    """What writes talk cards in `serve`: the live models with `--listener live`, the fake with `fake`, none with `off`
    or when FAMILIAR_TALK_EVERY is off."""
    if listener_mode not in ("live", "fake") or every_s() is None:
        return None
    if listener_mode == "fake":
        return lambda: Writer(FakeBackend(), fcanon.ListenerConfig("fake", EFFORT, MAX_OUTPUT_TOKENS))

    def live() -> Writer:
        config = model_config()
        folder = (os.environ.get("FAMILIAR_DOSSIERS") or "").strip()   # the composer's dossiers (w6)
        dossiers = Path(folder).expanduser() if folder else None
        return Writer(fl.LiveBackend(fl._client(), config.model), config, fcanon.event(),
                      dossiers if dossiers is not None and dossiers.is_dir() else None)
    return live


def card_fields(ask: Ask, written: Written) -> dict[str, Any]:
    """A shown card's fields, without id and emitted_at: its text (the question and each line, one per line of text,
    for a client that shows only `text`), the question, the lines and the talk."""
    assert written.question is not None
    lines = [{"agent": a, "text": written.lines[a]} for a in AGENTS if written.lines.get(a)]
    text = "\n".join([f"FOR THE Q&A: {written.question}",
                      *(f"{SHOWN_AS[x['agent']]}: {x['text']}" for x in lines)])
    return {"kind": KIND, "text": text, "question": written.question, "lines": lines,
            "talk": {**ask.talk.as_dict(), "n": ask.n, "minutes": ask.minutes, "source": ask.source,
                     **({"chatham": True} if ask.chatham else {})}}


def within(spans: Iterable[Span], t: float) -> bool:
    """(w15) Whether a moment (talk clock epoch) is inside any of the spans."""
    return any(a <= t and (b is None or t <= b) for a, b in spans)


def overlaps(spans: Iterable[Span], a: float, b: float) -> bool:
    """(w15) Whether any of the spans meets the stretch from `a` to `b` (talk clock epochs)."""
    return any(x <= b and (y is None or y >= a) for x, y in spans)


def began_early(meta: dict[str, Any]) -> float:
    """(w13) Seconds the phone's own Start (`began_at` in session.json) is before the session's `started_at`, which
    is when the server first knew of it: a session begun offline holds audio that much older than its clock places
    it. 0.0 when it says neither."""
    began, started = wall_to_talk(meta.get("began_at")), wall_to_talk(meta.get("started_at"))
    if began is None or started is None:
        return 0.0
    return max(0.0, (started - began).total_seconds())


def heard_from(row: dict[str, Any], capture: fcapture.CaptureClock | None, end: float, early: float = 0.0) -> float:
    """(w13) The earliest a line that ended at `end` (talk clock) can have begun: its own length before, and, in a
    session begun `early` seconds before its clock (`began_early`), where its audio stands counted from the phone's
    own Start."""
    start = end - max(0.0, float(row.get("audio_end") or 0.0) - float(row.get("audio_start") or 0.0))
    if early > 0.0 and capture is not None:
        start = min(start, capture.at(float(row.get("audio_start") or 0.0)) - early)
    return start


def heard_in(spans: Iterable[Span] | None, row: dict[str, Any], capture: fcapture.CaptureClock | None,
             early: float = 0.0) -> bool:
    """(w13) Whether a transcript row was heard in one of the spans (talk clock), any part of it. It fails closed: true
    when the spans are not known (None), and when there are some and the row cannot be timed (`line_time`). In a
    session begun `early` seconds before its clock it counts from where the phone's own Start places it."""
    if spans is None:
        return True
    spans = list(spans)
    if not spans:
        return False
    at = line_time(row, capture)
    if at is None:
        return True
    try:
        return overlaps(spans, heard_from(row, capture, at.timestamp(), early), at.timestamp())
    except (TypeError, ValueError, OverflowError):
        return True


def session_rules(folder: Path) -> tuple[list[Span], list[Span]] | None:
    """(w15) A session folder's no-AIs gaps and Chatham House spans, read by W15 Rules (`familiar.rules`) from its
    events, on the talk clock; none when that module is not there or the events cannot be read. None when W15 Rules
    failed (logged): unknown, so a caller keeps what it had. A Chatham House span whose times cannot be read covers
    the whole session (no one is named)."""
    if frules is None:
        return [], []
    from familiar.store import EVENTS, read_jsonl
    try:
        events = read_jsonl(folder / EVENTS) if (folder / EVENTS).exists() else []
    except (OSError, ValueError):
        log("rules_error", folder=folder.name, error="events_unreadable")
        return None                              # unknown, never "no rules": callers keep what they had
    stopped = next((str(e.get("at")) for e in reversed(events) if e.get("kind") == "stopped"), None)

    def span(a: Any, b: Any) -> Span | None:
        start, end = wall_to_talk(str(a)) if a else None, wall_to_talk(str(b)) if b else None
        if start is None:
            return None
        return start.timestamp(), end.timestamp() if end is not None and end >= start else None

    try:
        gaps = [x for g in frules.gaps(events) if (x := span(g.start, g.end)) is not None]
        spans = [span(c.get("from"), c.get("to")) or (0.0, None) for c in frules.chatham_spans(events, stopped)]
    except Exception as e:                       # their module's fault: never the talks'
        log("rules_error", folder=folder.name, error=type(e).__name__)
        return None
    return gaps, spans


def talk_chatham(folder: Path, start: float, end: float, description: str = "") -> bool | None:
    """(w15) Whether the talk from `start` to `end` (talk clock epochs) is under the Chatham House rule by W15 Rules'
    own call (`familiar.rules.talk_chatham`, their PROTOCOL line) over this session's events, the times on the wall
    clock; None when that call is not there or failed (logged)."""
    call = getattr(frules, "talk_chatham", None) if frules is not None else None
    if call is None:
        return None
    from familiar.store import EVENTS, read_jsonl
    try:
        events = read_jsonl(folder / EVENTS) if (folder / EVENTS).exists() else []
        stopped = next((str(e.get("at")) for e in reversed(events) if e.get("kind") == "stopped"), None)
        offset = clock.now().timestamp() - dt.datetime.now().timestamp()

        def wall(t: float) -> str:
            return dt.datetime.fromtimestamp(t - offset).astimezone().isoformat()
        return bool(call(events, wall(start), wall(end), description=description, stopped_at=stopped))
    except Exception as e:                       # their module's fault: never the talks'
        log("rules_error", folder=folder.name, error=type(e).__name__)
        return None


wall_to_talk = fcapture.wall_to_talk


def untimed(row: dict[str, Any]) -> bool:
    """A row whose audio times are not finite numbers (a NaN from the transcriber): no talk takes it."""
    try:
        return not all(math.isfinite(float(row.get(k) or 0.0)) for k in ("audio_start", "audio_end"))
    except (TypeError, ValueError):
        return True


def line_time(row: dict[str, Any], capture: fcapture.CaptureClock | None) -> dt.datetime | None:
    """A transcript row's time on the talk clock: when it was heard (its `audio_end` captured, `capture`), never after
    it was emitted; when it was emitted without a capture clock. None when it cannot be timed (`untimed`)."""
    emitted = wall_to_talk(row.get("emitted_at"))
    if emitted is None or untimed(row):
        return None
    if capture is None:
        return emitted
    try:
        return dt.datetime.fromtimestamp(capture.line(float(row.get("audio_end") or 0.0),
                                                      emitted.timestamp())).astimezone()
    except (OverflowError, OSError, ValueError):
        return None
