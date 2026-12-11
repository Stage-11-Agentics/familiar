"""(w14) His day: the conference's programme, the talks he picked, and the Threshold card (PROTOCOL.md, w14).

The programme is the conference's schedule (FAMILIAR_SCHEDULE, by default `schedule.json` beside FAMILIAR_PEOPLE: the
event seat's `research/schedule.json`), or, without one, every talk in the people file. His day is the items he
picked from it, and any of his own ("coffee with Juno at 3"), kept in `$FAMILIAR_HOME/personal/my-day.json`, which
`familiar myday`, his "my day" lines (spoken or typed; read by `familiar/help.py`) and the phone's Menu
change. Other parts read it only through
this module: `load`, `current`, `next_after`, `programme`, `morning_star`.

The Threshold: the first Start of each part of the day (morning, afternoon, evening) opens with one `day` card that
says where and when it is and what is left of his day, at most one every two hours, and never when switched off.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable

from familiar import clock as fclock
from familiar import people as fpeople
from familiar import programme as fprogramme
from familiar import protocol
from familiar.protocol import EXIT_FAILED, EXIT_OK, now_local
from familiar.store import CARDS, read_jsonl, realm_root

ZONE = fpeople.TALK_ZONE                  # the conference's clock
MY_DAY = "my-day.json"
LOCK = "my-day.lock"
MORNING_STAR = "morning-star"             # (w14) W14 Night's folder: <YYYY-MM-DD>.json, the day it is for
DAY = protocol.DAY                        # the card kind
STAR_CARD = "morning_star"                # (w14) W14 Night's own card: the Morning Star, when no Threshold carried it
LANDMARKS = ("checkin", "meal", "plenary", "social", "break")   # the frame of a day: shown, never needed as a pick
NOT_ITEMS = ("parallel", "tba")           # an umbrella over several stages, or an empty slot: not an item
OWN = "own"                               # an item of his own, not in the programme
PARTS = (("evening", 0), ("morning", fclock.MORNING.hour), ("afternoon", 12), ("evening", 17))   # each from this hour
GAP_S = 2 * 3600.0                        # at most one Threshold every two hours
DEFAULT_LEN = dt.timedelta(minutes=30)    # an item with no end runs this long
CHANGES_KEPT = 200
CARD_WORDS = 40                           # a `day` card's schedule stays under this many words
STAR_WORDS = 45                           # the Morning Star's words a Threshold carries, at most
SCHEDULE_URL_ID = re.compile(r"/schedule/(\d+)\b")
PHONE_SWITCH = "FAMILIAR_MYDAY_PHONE"     # (w16) on: GET and POST /myday, his day for the phone over HTTP
MENU_IDS = 50                             # the most ids one `myday` picks, and drops
MENU_SHAPE = "`myday` takes `pick` and `drop` (lists of ids) and `threshold` (true or false), each optional"


def _clock(when: dt.datetime) -> str:
    """`5 PM`, `5:30 PM` (the conference's clock)."""
    when = when.astimezone(ZONE)
    hour = when.strftime("%I").lstrip("0")
    return f"{hour} {when:%p}" if when.minute == 0 else f"{hour}:{when:%M} {when:%p}"


def _aware(when: dt.datetime) -> dt.datetime:
    return when if when.tzinfo is not None else when.replace(tzinfo=ZONE)


def _iso(when: dt.datetime | None) -> str | None:
    return when.isoformat() if when is not None else None


def _parse_time(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _aware(dt.datetime.fromisoformat(value.strip()))
    except ValueError:
        return None


def _wall(day: str, hhmm: str) -> dt.datetime | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", hhmm or "")
    if not m:
        return None
    try:
        d = dt.date.fromisoformat(day)
        return dt.datetime(d.year, d.month, d.day, int(m[1]), int(m[2]), tzinfo=ZONE)
    except ValueError:
        return None


# --- items --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Item:
    """One thing in the programme or his day. `id` is the ticket site's schedule number when it has one (`38`),
    else `<date>T<start>/<stage>`; his own items are `own-<n>`. Times are aware, on the conference's clock."""

    id: str
    starts_at: dt.datetime
    ends_at: dt.datetime | None
    title: str
    stage: str = ""
    kind: str = "talk"
    slugs: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    url: str | None = None
    picked: bool = False
    picked_at: str | None = None
    via: str | None = None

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
    def label(self) -> str:
        """Who, for a talk with speakers (`Odalys Lisk`, `Mira and Wren Orr`); else its title."""
        if self.names and self.kind not in LANDMARKS:
            return " and ".join(self.names)
        return self.title or "(untitled)"

    @property
    def topic(self) -> str:
        """Its title, when that says more than its label: "" for "Odalys Lisk", "Towards Candid Self-Models" for
        "Delphine Quist: Towards Candid Self-Models"."""
        title, label = (self.title or "").strip(), self.label
        if not title or title in self.names or title == label:
            return ""
        if title.lower().startswith(label.lower()) and title[len(label):len(label) + 1] in ":-\u2013\u2014":
            return title[len(label) + 1:].strip()
        return title

    @property
    def landmark(self) -> bool:
        return self.kind in LANDMARKS

    def on_at(self, at: dt.datetime) -> bool:
        return self.starts_at <= _aware(at) < self.until

    def overlaps(self, other: "Item") -> bool:
        return self.starts_at < other.until and other.starts_at < self.until

    def as_dict(self) -> dict[str, Any]:
        """What my-day.json and a `day` card hold for it (times ISO 8601 with the conference's offset)."""
        out = {"id": self.id, "date": self.date, "start": self.start, "end": self.end,
               "starts_at": _iso(self.starts_at), "ends_at": _iso(self.ends_at), "title": self.title,
               "label": self.label, "stage": self.stage, "kind": self.kind, "slugs": list(self.slugs),
               "names": list(self.names), "url": self.url, "picked": self.picked}
        if self.picked:
            out.update(picked_at=self.picked_at, via=self.via)
        return out

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "Item | None":
        """An item as my-day.json holds it, or None when it has no id or start."""
        if not isinstance(row, dict):
            return None
        start = _parse_time(row.get("starts_at"))
        ident = row.get("id")
        if start is None or not isinstance(ident, str) or not ident:
            return None

        def strings(key: str) -> tuple[str, ...]:
            v = row.get(key)
            return tuple(x for x in v if isinstance(x, str)) if isinstance(v, list) else ()

        def text(key: str) -> str:
            v = row.get(key)
            return v.strip() if isinstance(v, str) else ""

        return cls(id=ident, starts_at=start, ends_at=_parse_time(row.get("ends_at")), title=text("title"),
                   stage=text("stage"), kind=text("kind") or "talk", slugs=strings("slugs"), names=strings("names"),
                   url=text("url") or None, picked=bool(row.get("picked", True)),
                   picked_at=text("picked_at") or None, via=text("via") or None)


# --- the programme ------------------------------------------------------------------------------------------------

def schedule_path() -> Path | None:
    """FAMILIAR_SCHEDULE, else `schedule.json` beside FAMILIAR_PEOPLE (there or not), else None."""
    return fprogramme.schedule_path()


def _item(session: fprogramme.Session) -> Item:
    return Item(id=session.id, starts_at=session.starts_at, ends_at=session.ends_at, title=session.title,
                stage=session.stage, kind=session.kind, slugs=session.slugs, names=session.names, url=session.url)


def programme(schedule: Path | None = None, people_path: Path | None = None) -> list[Item]:
    """The conference's programme, in order of start: the schedule file's sessions (umbrellas and empty slots left
    out), else every talk in the people file (the same talk of two speakers once). Empty when neither can be read.
    (w16) Read by `familiar.programme`, the one reader of both files, and again only when a file changes."""
    return [_item(s) for s in fprogramme.current(schedule, people_path).items]


# --- his day --------------------------------------------------------------------------------------------------------

def path(home: Path | None = None) -> Path:
    return realm_root("personal", home) / MY_DAY


@dataclass
class MyDay:
    """What my-day.json holds: his picks in order of start, the changes made (newest last), and the Threshold's
    switch."""

    picks: list[Item] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    threshold: bool = True
    updated_at: str | None = None

    @property
    def any(self) -> bool:
        return bool(self.picks)

    def on(self, day: dt.date | str) -> list[Item]:
        day = day if isinstance(day, str) else day.isoformat()
        return [p for p in self.picks if p.date == day]

    def current(self, at: dt.datetime) -> Item | None:
        """His pick running at `at` (the latest to start, when two overlap), or None."""
        return running(self.picks, at)

    def as_json(self) -> dict[str, Any]:
        return {"version": 1, "updated_at": self.updated_at, "threshold": self.threshold,
                "picks": [p.as_dict() for p in self.picks], "changes": self.changes[-CHANGES_KEPT:]}


def running(picks: list[Item], at: dt.datetime) -> Item | None:
    """The pick on at `at`: the latest to start when kept overlaps run at once (the one rule for "now")."""
    on = [p for p in picks if p.on_at(at)]
    return max(on, key=lambda p: (p.starts_at, p.id)) if on else None


_READ: dict[Path, tuple[tuple[int, int], Any]] = {}   # path -> ((mtime_ns, size), the parsed file or None)


def _data(p: Path) -> Any:
    """The parsed file, read again only when its mtime or size changed (readers call each second); None when it is
    missing or cannot be read (said once per version of the file)."""
    try:
        st = p.stat()
    except OSError:
        _READ.pop(p, None)
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    if (hit := _READ.get(p)) is not None and hit[0] == stamp:
        return hit[1]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"familiar myday: {p} not read: {e}", file=sys.stderr)
        data = None
    _READ[p] = (stamp, data)
    return data


def load(home: Path | None = None) -> MyDay:
    """His day as my-day.json holds it; empty when there is none. A file that cannot be read is empty too (logged
    once), so a reader never fails a session over it. Each call returns a new MyDay."""
    data = _data(path(home))
    if not isinstance(data, dict):
        return MyDay()
    picks = [i for i in (Item.from_dict(r) for r in data.get("picks") or []) if i is not None]
    picks = [replace(i, picked=True) for i in picks]
    changes = [c for c in data.get("changes") or [] if isinstance(c, dict)]
    return MyDay(sorted(picks, key=lambda i: (i.starts_at, i.id)), changes, data.get("threshold") is not False,
                 data.get("updated_at") if isinstance(data.get("updated_at"), str) else None)


@contextlib.contextmanager
def _locked(home: Path | None):
    """The file's lock, for a change. A my-day.json present but unreadable is moved aside first
    (`my-day.json.unreadable-<time>`), so a change never writes over his picks."""
    root = realm_root("personal", home)
    root.mkdir(parents=True, exist_ok=True)
    with open(root / LOCK, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            _set_aside(path(home))
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _set_aside(p: Path) -> None:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        pass
    aside = p.with_name(f"{p.name}.unreadable-{dt.datetime.now():%Y%m%d-%H%M%S}")
    with contextlib.suppress(OSError):
        os.replace(p, aside)
        print(f"familiar myday: {p} could not be read; moved to {aside.name}", file=sys.stderr)


def _save(day: MyDay, home: Path | None) -> None:
    p = path(home)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(day.as_json(), ensure_ascii=False, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
    with contextlib.suppress(OSError):
        fd = os.open(p.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def current(at: dt.datetime, home: Path | None = None) -> Item | None:
    """His pick running at `at` (aware), or None."""
    return load(home).current(at)


def on_at(at: dt.datetime, home: Path | None = None, items: list[Item] | None = None) -> list[Item]:
    """Everything running at `at` (aware): the programme's items and his own, each with `picked` set, in order of
    start."""
    mine = load(home).picks
    picked = {p.id for p in mine}
    pool = [replace(i, picked=i.id in picked) for i in (items if items is not None else programme())]
    pool += [p for p in mine if p.kind == OWN]
    return sorted([i for i in pool if i.on_at(at)], key=lambda i: (i.starts_at, i.stage, i.id))


def next_after(at: dt.datetime, home: Path | None = None, *, same_day: bool = True,
               items: list[Item] | None = None) -> Item | None:
    """The next thing in his day that starts at or after `at`: his next pick, or a landmark of the programme (check-in,
    a meal, a plenary, the social; breaks too), whichever starts first (a pick when they tie). With `same_day`, only on
    `at`'s day on the conference's clock."""
    at = _aware(at)
    pool = [p for p in load(home).picks if p.starts_at >= at]
    pool += [i for i in (items if items is not None else programme()) if i.landmark and i.starts_at >= at]
    if same_day:
        pool = [i for i in pool if i.date == at.astimezone(ZONE).date().isoformat()]
    return min(pool, key=lambda i: (i.starts_at, not i.picked), default=None)


@dataclass
class Change:
    """What one change did: the items added and removed, and why any part of it was refused."""

    added: list[Item] = field(default_factory=list)
    removed: list[Item] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)

    @property
    def any(self) -> bool:
        return bool(self.added or self.removed)

    def summary(self) -> str:
        """`Picked Rosalind 2:10 PM, Sun. Dropped Dagny Ferreol 11:40 AM, Sun.` (plain, for a card or the CLI)."""
        parts = []
        if self.added:
            parts.append("Picked " + ", ".join(_said(i) for i in self.added) + ".")
        if self.removed:
            parts.append("Dropped " + ", ".join(_said(i) for i in self.removed) + ".")
        return " ".join(parts)


def _said(item: Item) -> str:
    return f"{item.label} {_clock(item.starts_at)} {item.starts_at.astimezone(ZONE):%a}"


def change(add: Iterable[Item] = (), remove: Iterable[str] = (), *, via: str, words: str = "",
           session_id: str | None = None, keep_overlaps: bool = False, home: Path | None = None,
           at: str | None = None) -> Change:
    """Pick `add` and drop the picks whose ids are in `remove`, under the file's lock, and record the change. A pick
    replaces any pick it overlaps (he is in one place at a time) unless `keep_overlaps`. Nothing is written when
    nothing changes."""
    out = Change()
    stamp = at or now_local()
    with _locked(home):
        day = load(home)
        picks = list(day.picks)
        n_own = _last_own(day)
        for ident in dict.fromkeys(remove):
            gone = [p for p in picks if p.id == ident]
            if not gone:
                out.refused.append(f"{ident} is not picked")
            picks = [p for p in picks if p.id != ident]
            out.removed += gone
        for item in add:
            if item.kind == OWN:                          # its id given here, under the lock: never one in use
                n_own += 1
                item = replace(item, id=f"own-{n_own}")
            if any(p.id == item.id for p in picks):
                continue
            if not keep_overlaps:
                clash = [p for p in picks if p.overlaps(item)]
                picks = [p for p in picks if p not in clash]
                new = {i.id for i in out.added}           # one added just now and replaced in the same change: never
                out.added = [i for i in out.added if not any(c.id == i.id for c in clash)]
                out.removed += [c for c in clash if c.id not in new]
            picks.append(replace(item, picked=True, picked_at=stamp, via=via))
            out.added.append(item)
        if not out.any:
            return out
        day.picks = sorted(picks, key=lambda i: (i.starts_at, i.id))
        day.changes.append({"at": stamp, "via": via, "words": words, "session_id": session_id,
                            "added": [_brief(i) for i in out.added], "removed": [_brief(i) for i in out.removed]})
        day.updated_at = stamp
        _save(day, home)
    return out


def _brief(item: Item) -> dict[str, Any]:
    return {"id": item.id, "label": item.label, "starts_at": _iso(item.starts_at)}


def set_threshold(on: bool, home: Path | None = None) -> None:
    with _locked(home):
        day = load(home)
        day.threshold = on
        day.updated_at = now_local()
        _save(day, home)


def _last_own(day: MyDay) -> int:
    """The highest n of an `own-<n>` id his day has used, in its picks or its changes."""
    used = [int(m[1]) for p in day.picks if (m := re.fullmatch(r"own-(\d+)", p.id))]
    used += [int(m[1]) for c in day.changes for a in c.get("added") or []
             if isinstance(a, dict) and (m := re.fullmatch(r"own-(\d+)", str(a.get("id"))))]
    return max(used, default=0)


def own_item(title: str, start: dt.datetime, end: dt.datetime | None = None, stage: str = "",
             home: Path | None = None) -> Item:
    """An item of his own: `own-<n>`, n one past the highest used (`change` gives the final id, under the lock)."""
    return Item(id=f"own-{_last_own(load(home)) + 1}", starts_at=_aware(start),
                ends_at=_aware(end) if end is not None else None, title=" ".join(title.split()), stage=stage,
                kind=OWN)


# --- finding items by what he calls them -------------------------------------------------------------------------

_STOP = frozenset("the a an to talk talks session at on of and with by keynote go going i im i'm".split())
TIME = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m?\.?\s*$|^\s*(\d{1,2}):(\d{2})\s*$", re.I)


def _fold(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fpeople._fold(text).lower())


def _when_said(query: str) -> tuple[int, int] | None:
    m = TIME.match(query)
    if not m:
        return None
    if m[4] is not None:
        return int(m[4]), int(m[5])
    hour, minute = int(m[1]) % 12, int(m[2] or 0)
    return (hour + 12 if m[3].lower() == "p" else hour), minute


def find(query: str, items: list[Item], day: str | None = None) -> list[Item]:
    """Items `query` names: an id; a time (`3 PM`, `15:00`: what starts then); else every item whose speakers, title,
    slugs and stage hold all its words (`mira`, `wren orr`, `odalys stage 1`). With `day`, that day's only."""
    pool = [i for i in items if day is None or i.date == day]
    exact = [i for i in pool if i.id == query.strip()]
    if exact:
        return exact
    when = _when_said(query)
    if when is not None:
        return [i for i in pool if (i.starts_at.astimezone(ZONE).hour, i.starts_at.astimezone(ZONE).minute) == when]
    words = [w for w in _fold(query) if w not in _STOP]
    if not words:
        return []
    found = []
    for i in pool:
        slugs = " ".join(s.replace("-", " ") for s in i.slugs)
        hay = set(_fold(" ".join((*i.names, i.title, i.stage, slugs))))
        if all(w in hay for w in words):
            found.append(i)
    return found


# --- the Threshold card -------------------------------------------------------------------------------------------

def part_of_day(at: dt.datetime) -> str:
    hour = _aware(at).astimezone(ZONE).hour
    return [name for name, start in PARTS if hour >= start][-1]


def day_of(at: dt.datetime) -> str:
    """The day a part of the day belongs to, on the conference's clock: before 04:00, the day before (its evening;
    `clock.day_of`, as W14 Night's Morning Star has it)."""
    return fclock.day_of(_aware(at).astimezone(ZONE)).isoformat()


def morning_star(day: dt.date | str, home: Path | None = None) -> dict[str, Any] | None:
    """W14 Night's Morning Star for `day` (`personal/morning-star/<day>.json`): {for, written_at, text, vectors}, with
    `text` its line (else its vectors' texts joined), or None when there is none or it says nothing."""
    day = day if isinstance(day, str) else day.isoformat()
    p = realm_root("personal", home) / MORNING_STAR / f"{day}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"familiar myday: {p} not read: {e}", file=sys.stderr)
        return None
    if not isinstance(data, dict):
        return None
    text = data.get("text") if isinstance(data.get("text"), str) else ""
    vectors = [v for v in data.get("vectors") or [] if isinstance(v, dict) and isinstance(v.get("text"), str)]
    if not text.strip():
        text = " ".join(v["text"].strip() for v in vectors)
    text = " ".join(text.split())
    if not text:
        return None
    return {"for": day, "written_at": data.get("written_at"), "text": text, "vectors": vectors}


def _cards_near(at: dt.datetime, home: Path | None) -> list[dict[str, Any]]:
    """Every card in the personal realm's session folders of `at`'s day and the day before (and of the real today and
    yesterday, where a session made under a simulated clock lives)."""
    root = realm_root("personal", home) / "sessions"
    days = {(d - dt.timedelta(days=n)).isoformat() for d in (_aware(at).astimezone().date(), dt.date.today())
            for n in (0, 1)}
    cards: list[dict[str, Any]] = []
    for d in sorted(days):
        for f in sorted(root.glob(f"{d}/*/{CARDS}")):
            with contextlib.suppress(OSError, ValueError):
                cards += [c for c in read_jsonl(f) if isinstance(c, dict)]
    return cards


def thresholds_shown(at: dt.datetime, home: Path | None = None) -> list[dict[str, Any]]:
    """Every Threshold card near `at` (`_cards_near`), in the order of the clock time each was made for (`day.at`)."""
    cards = [c for c in _cards_near(at, home)
             if c.get("kind") == DAY and isinstance(c.get("day"), dict) and c["day"].get("reason") == "threshold"]
    return sorted(cards, key=lambda c: str(c["day"].get("at") or c.get("emitted_at") or ""))


def star_carried(star: dict[str, Any], at: dt.datetime, home: Path | None = None) -> bool:
    """The Morning Star `star` was shown already: by a Threshold, or by seat W14 Night's own `morning_star` card (its
    fallback), matched by the record's `written_at` (a Threshold of its day, when it has none)."""
    written = star.get("written_at")
    for c in _cards_near(at, home):
        if c.get("kind") == DAY and isinstance(c.get("day"), dict) and c["day"].get("reason") == "threshold":
            shown = c["day"].get("morning_star")
            if isinstance(shown, dict) and (shown.get("written_at") == written if written
                                            else c["day"].get("date") == star.get("for")):
                return True
        elif c.get("kind") == STAR_CARD and isinstance(c.get("morning_star"), dict) and written \
                and c["morning_star"].get("written_at") == written:
            return True
    return False


def threshold_off() -> bool:
    return os.environ.get("FAMILIAR_THRESHOLD", "on").strip().lower() in ("off", "0", "no", "false")


def threshold_due(at: dt.datetime, home: Path | None = None, gap_s: float | None = None) -> str | None:
    """The part of the day a Threshold opens at `at`, or None: switched off (FAMILIAR_THRESHOLD or my-day.json), one
    already shown in this part of this day, or one shown less than `gap_s` (FAMILIAR_THRESHOLD_GAP, default two hours)
    ago."""
    if threshold_off() or not load(home).threshold:
        return None
    at = _aware(at)
    gap = gap_s if gap_s is not None else float(os.environ.get("FAMILIAR_THRESHOLD_GAP") or GAP_S)
    part, day = part_of_day(at), day_of(at)
    for card in thresholds_shown(at, home):
        when = _parse_time(card["day"].get("at") or card.get("emitted_at"))
        if card["day"].get("date") == day and card["day"].get("part") == part:
            return None
        if when is not None and 0 <= (at - when).total_seconds() < gap:
            return None
    return part


def _named(item: Item) -> str:
    if item.picked or not item.landmark:
        stage = f" ({item.stage})" if item.stage and item.stage != "Main hall" else ""
        return f"{item.label} {_clock(item.starts_at)}{stage}"
    title = item.title[:1].lower() + item.title[1:] if item.title else item.kind
    return f"{title} {_clock(item.starts_at)}"


def _here(item: Item) -> str:
    """The item on now, without its time: `Mira`, `Odalys Lisk (Stage 1)`, `dinner`."""
    if item.picked or not item.landmark:
        stage = f" ({item.stage})" if item.stage and item.stage != "Main hall" else ""
        return f"{item.label}{stage}"
    return item.title[:1].lower() + item.title[1:] if item.title else item.kind


def schedule_line(at: dt.datetime, picks: list[Item], items: list[Item], budget: int = CARD_WORDS,
                  when: str = "today", say_none: bool = True) -> tuple[str, list[Item]]:
    """What is left of `at`'s day, in a line under `budget` words, and the items it names: the pick on now, then each
    pick and landmark still to start (breaks left out), in order. Without a pick that day it names the programme's
    landmarks and says nothing is picked (`when`: that day's word; none of that with `say_none` false)."""
    at = _aware(at)
    day = at.astimezone(ZONE).date().isoformat()
    mine = [p for p in picks if p.date == day]
    now = running(picks, at)                              # one rule for "now", across midnight too
    later = [p for p in mine if p.starts_at > at]
    marks = [i for i in items if i.date == day and i.landmark and i.kind != "break" and i.starts_at > at
             and not any(p.id == i.id for p in mine)]
    if now is None:
        now = next((i for i in items if i.date == day and i.landmark and i.kind != "break" and i.on_at(at)), None) \
            if not mine else None
    head = f"Now: {_here(now)}, until {_clock(now.until)}." if now is not None else ""
    ahead = sorted(later + marks, key=lambda i: (i.starts_at, not i.picked))
    if not say_none:
        lead = ""
    elif not mine:
        lead = f"Nothing picked for {when}." if picks else "Nothing picked yet."
    elif not later and now is None:
        lead = f"Nothing more picked {when}."
    else:
        lead = ""
    shown: list[Item] = []
    while True:
        rest = ", ".join(_named(i) for i in shown)
        line = " ".join(x for x in (head, ("Then " if head else "Next: ") + rest + "." if shown else "", lead) if x)
        if len(ahead) == len(shown):
            break
        nxt = ahead[len(shown)]
        trial = shown + [nxt]
        trial_line = " ".join(x for x in (head, ("Then " if head else "Next: ") + ", ".join(_named(i) for i in trial)
                                          + ".", lead) if x)
        if len(trial_line.split()) >= budget - 6:      # room for the opening words
            break
        shown = trial
    return line.strip(), ([now] if now is not None else []) + shown


def threshold_card(at: dt.datetime, home: Path | None = None, items: list[Item] | None = None,
                   event: str | None = None, star: bool = True) -> dict[str, Any] | None:
    """The Threshold at `at`: {text, day} for a `day` card, or None when the day holds nothing to say (no programme
    that day, none tomorrow, and no picks). On the eve of a conference day it says what tomorrow opens with. Carries
    today's Morning Star when one exists and no Threshold today has carried it (`star`)."""
    at = _aware(at)
    items = items if items is not None else programme()
    mine = load(home).picks
    local = at.astimezone(ZONE)
    calendar = local.date().isoformat()                  # what is ahead: the clock's day
    day, part = day_of(at), part_of_day(at)               # what it counts against: before 4 AM, the evening before
    early = day != calendar
    where = event if event is not None else os.environ.get("FAMILIAR_EVENT", "").strip()
    today = [i for i in items if i.date == calendar] + [p for p in mine if p.date == calendar]
    if today:
        line, named = schedule_line(at, mine, items)
        if not any(i.until > at and i.kind != "break" for i in today):   # by the times left, not what fits the card
            line = (line + " " if line else "") + "Nothing more on the programme today."
        opening = (f"Early {local:%A}" if early else f"{local:%A} {part}") + (f" at {where}" if where else "") + "."
        text = f"{opening} {line}".strip()
    else:
        tomorrow = (local + dt.timedelta(days=1)).date().isoformat()
        first = [i for i in items if i.date == tomorrow]
        if not first:
            return None
        eve_at = dt.datetime.combine(dt.date.fromisoformat(tomorrow), dt.time(0, 0), ZONE)
        line, named = schedule_line(eve_at, mine, items, budget=CARD_WORDS - 6, when="tomorrow")
        what = (where[:1].upper() + where[1:]) if where else "The programme"
        opening = f"Early {local:%A}" if early else f"{local:%A} {part}"
        text = f"{opening}. {what} starts tomorrow. {line}".strip()
    morning = morning_star(day, home) if star and not early else None   # after midnight: the next morning's
    if morning is not None and star_carried(morning, at, home):
        morning = None
    if morning is not None:
        words = morning["text"].split()
        text += "\n\nMorning star: " + " ".join(words[:STAR_WORDS]) + ("…" if len(words) > STAR_WORDS else "")
    return {"text": text, "day": {"reason": "threshold", "at": local.isoformat(), "date": day, "part": part,
                                  "eve": not today, "items": [i.as_dict() for i in named],
                                  "picks": [p.as_dict() for p in mine if p.date == calendar],
                                  "morning_star": morning}}


def day_card(at: dt.datetime, home: Path | None = None, items: list[Item] | None = None,
             reason: str = "asked", lead: str = "") -> dict[str, Any]:
    """A `day` card on request ("my day?") or after a change: `lead` (what changed), then what is left of today."""
    at = _aware(at)
    items = items if items is not None else programme()
    mine = load(home).picks
    budget = CARD_WORDS - len(lead.split())
    line, named = schedule_line(at, mine, items, budget=max(budget, 12), say_none=not lead)
    if not named and not mine and not lead:
        line = "Nothing picked yet."
    text = " ".join(x for x in (lead, line) if x)
    day = at.astimezone(ZONE).date().isoformat()
    return {"text": text, "day": {"reason": reason, "at": at.astimezone(ZONE).isoformat(), "date": day,
                                  "part": part_of_day(at), "items": [i.as_dict() for i in named],
                                  "picks": [p.as_dict() for p in mine if p.date == day], "morning_star": None}}


# --- his words: "my day" (the key is read in familiar/help.py, with the other words to the app) ----------------------

ASKS = ("", "please", "what's on", "what is on", "what's next", "what is next", "show", "show me", "now", "today")
REPLY_WORDS = 30       # words of the model's own text a card carries (an answer, or why nothing changed)


def clip(text: str, words: int) -> str:
    parts = text.split()
    return " ".join(parts[:words]) + ("…" if len(parts) > words else "")


def check() -> None:
    """Raises ValueError when FAMILIAR_THRESHOLD_GAP is set but is not a number of seconds, or (w16) when
    FAMILIAR_MYDAY_PHONE is set to anything but on or off (`serve` refuses)."""
    raw = (os.environ.get("FAMILIAR_THRESHOLD_GAP") or "").strip()
    if raw:
        try:
            if float(raw) < 0:
                raise ValueError
        except ValueError:
            raise ValueError(f"FAMILIAR_THRESHOLD_GAP must be seconds (0 or more): {raw!r}") from None
    fprogramme._switch(PHONE_SWITCH)                      # the values FAMILIAR_SCHEDULE_PHONE takes, read the same way


def for_phone() -> bool:
    """(w16) Whether the phone reads and changes his day over HTTP (FAMILIAR_MYDAY_PHONE on); a bad value counts as
    off."""
    try:
        return fprogramme._switch(PHONE_SWITCH)
    except ValueError:
        return False


def ask_words(words: str) -> str:
    """His words with "my day", empty when they only ask what it is ("", "what's next", "show me", ...)."""
    rest = (words or "").strip().lstrip(".,;:-\u2013\u2014 ").strip()
    return "" if rest.lower().rstrip("?.! ") in ASKS else rest


# --- the change, read by a model ----------------------------------------------------------------------------------

FRAME = """[familiar: his day]
Atin is speaking to the app about his own schedule at the conference: the items he has picked, which he can change \
at any time. It is {now}. Here is the programme (id · day and time · stage · who or what), with his picks marked \
PICKED and his own items marked OWN:

{programme}

{how}: "{words}"

Reply with exactly one JSON object and nothing else:
- a change: {{"kind": "change", "add": ["<programme id>", ...], "remove": ["<id of a pick>", ...], \
"own": [{{"title": "<what>", "date": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM or null"}}], \
"text": "<what changed, 20 words or fewer>"}}
- an answer about his day: {{"kind": "answer", "text": "<30 words or fewer>"}}
- {{"kind": "unclear", "text": "<what you could not tell, 20 words or fewer>"}}
{none}
"X instead" picks X and drops his pick at the same time. "Skip X" or "not going to X" drops it. A time without a day \
means today, or the next day of the conference when today has none left. Something he will do that is not in the \
programme is an own item. Use only ids from the programme; never invent one."""

NONE_SPOKEN = ('- {"kind": "none"} when the words are not his instruction or question about his schedule (someone '
               'else talking, or a sentence that only happens to start "my day").')


def programme_block(items: list[Item], picks: list[Item], at: dt.datetime) -> str:
    """The programme as the model reads it: from `at`'s day on, his own items among it, one line each."""
    day = _aware(at).astimezone(ZONE).date().isoformat()
    picked = {p.id for p in picks}
    rows = sorted([i for i in items if i.date >= day] + [p for p in picks if p.kind == OWN and p.date >= day],
                  key=lambda i: (i.starts_at, i.stage))
    out = []
    for i in rows:
        when = f"{i.starts_at.astimezone(ZONE):%a %b %-d}, {_clock(i.starts_at)}" + \
            (f"–{_clock(i.ends_at)}" if i.ends_at is not None else "")
        what = f"{i.label}: {i.topic}" if i.topic else i.label
        mark = " · OWN" if i.kind == OWN else " · PICKED" if i.id in picked else ""
        out.append(f"{i.id} · {when} · {i.stage or '-'} · {what}{mark}")
    return "\n".join(out)


def request_turn(words: str, typed: bool, at: dt.datetime, items: list[Item], picks: list[Item]) -> str:
    when = _aware(at).astimezone(ZONE)
    return FRAME.format(now=f"{when:%A %B %-d}, {_clock(when)} (Pacific)", programme=programme_block(items, picks, at),
                        how="He typed" if typed else "He said, by speech-to-text (expect misheard names)",
                        words=words.replace('"', "'"), none="" if typed else NONE_SPOKEN)


def first_object(text: str) -> dict[str, Any] | None:
    """The first JSON object in `text`, or None."""
    start = text.find("{")
    while start != -1:
        depth, quoted, escaped = 0, False, False
        for n, ch in enumerate(text[start:], start):
            if quoted:
                escaped, quoted = (False, quoted) if escaped else (ch == "\\", ch != '"')
                continue
            if ch == '"':
                quoted = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    with contextlib.suppress(ValueError):
                        obj = json.loads(text[start:n + 1])
                        if isinstance(obj, dict):
                            return obj
                    break
        start = text.find("{", start + 1)
    return None


@dataclass
class Outcome:
    """What his words came to: `kind` change, answer, unclear, none (not his) or failed; the card's text; the change."""

    kind: str
    text: str = ""
    change: Change | None = None


def apply_reply(reply: dict[str, Any] | None, *, words: str, typed: bool, at: dt.datetime, items: list[Item],
                via: str, session_id: str | None = None, home: Path | None = None) -> Outcome:
    """Carry out what the model replied: only ids of the programme are picked, only his picks dropped."""
    if reply is None:
        return Outcome("failed", "could not read the reply")
    kind = str(reply.get("kind") or "").lower()
    text = clip(" ".join(str(reply.get("text") or "").split()), REPLY_WORDS)
    if kind == "none" and not typed:
        return Outcome("none")
    if kind == "answer" and text:
        return Outcome("answer", text)
    if kind != "change":
        return Outcome("unclear", text or "could not tell what to change")
    lists = {k: reply.get(k) if reply.get(k) is not None else [] for k in ("add", "remove", "own")}
    if not all(isinstance(v, list) for v in lists.values()) \
            or not all(isinstance(i, (str, int)) and not isinstance(i, bool) for k in ("add", "remove")
                       for i in lists[k]):
        return Outcome("unclear", "could not tell what to change")
    by_id = {i.id: i for i in items}
    picks = load(home).picks
    add: list[Item] = []
    refused: list[str] = []
    for ident in lists["add"]:
        item = by_id.get(str(ident))
        (add.append(item) if item is not None else refused.append(f"{ident} is not on the programme"))
    for own in lists["own"]:
        if not isinstance(own, dict):
            continue
        start = _wall(str(own.get("date") or ""), str(own.get("start") or ""))
        title = str(own.get("title") or "").strip()
        if start is None or not title:
            refused.append("an item of your own had no title or time")
            continue
        end = _wall(str(own.get("date") or ""), str(own.get("end") or ""))
        add.append(own_item(title, start, end if end and end > start else None, home=home))
    remove = []
    for r in map(str, lists["remove"]):
        if any(p.id == r for p in picks):
            remove.append(r)
        else:
            refused.append(f"{_said(by_id[r]) if r in by_id else r} is not in your day")
    done = change(add, remove, via=via, words=words, session_id=session_id, home=home)
    done.refused = refused + done.refused
    if not done.any:
        already = [i for i in add if i.kind != OWN and any(p.id == i.id for p in picks)]
        if already and not remove:
            return Outcome("answer", "Already in your day: " + ", ".join(_said(i) for i in already) + ".", done)
        return Outcome("unclear", text or "; ".join(done.refused) or "nothing to change", done)
    not_done = f" Not done: {'; '.join(done.refused)}." if done.refused else ""   # never a clean change when it was not
    return Outcome("change", done.summary() + not_done, done)


def interpret(words: str, typed: bool, at: dt.datetime, backend: Any, canon: Any, config: Any,
              items: list[Item] | None = None, home: Path | None = None,
              within: float | None = None) -> tuple[dict[str, Any] | None, Any]:
    """Ask the model what his words mean for his day (the agent's canon as the system prompt, verbatim; the frame in
    the user turn). Returns the reply's object (None when there is none) and the backend's answer."""
    from familiar import canon as fcanon

    items = items if items is not None else programme()
    turn = request_turn(words, typed, at, items, load(home).picks)
    request = fcanon.build(canon, [{"role": "user", "content": turn}], config)
    answer = backend.call(request, within=within) if within is not None else backend.call(request)
    return (first_object(answer.text or "") if answer.ok else None), answer


# --- `familiar myday` ---------------------------------------------------------------------------------------------

def _print_items(items: list[Item], as_json: bool) -> None:
    if as_json:
        print(json.dumps([i.as_dict() for i in items], ensure_ascii=False, indent=1))
        return
    last = None
    for i in items:
        if i.date != last:
            print(f"\n{i.starts_at.astimezone(ZONE):%A %b %-d}")
            last = i.date
        end = f"–{_clock(i.ends_at)}" if i.ends_at is not None else ""
        mark = "*" if i.picked else " "
        title = f" · {i.topic}" if i.topic else ""
        print(f" {mark} {i.id:>16}  {_clock(i.starts_at):>8}{end:<10} {i.stage or '-':<12} {i.label}{title}")


def _day_arg(value: str | None) -> str | None:
    if value is None:
        return None
    if value.lower() in ("today", "tomorrow"):
        d = fclock.now().astimezone(ZONE).date() + dt.timedelta(days=1 if value.lower() == "tomorrow" else 0)
        return d.isoformat()
    return dt.date.fromisoformat(value).isoformat()


def add_parser(sub: Any) -> None:
    """`familiar myday ...` (PROTOCOL.md, w14)."""
    p = sub.add_parser("myday", help="(w14) his day: the talks he picked, and the Threshold")
    p.add_argument("--json", action="store_true", help="print JSON")
    acts = p.add_subparsers(dest="action")
    s = acts.add_parser("show", help="his picks (the default)")
    s.add_argument("--day", help="YYYY-MM-DD, today or tomorrow")
    s = acts.add_parser("programme", help="the conference's programme, his picks starred")
    s.add_argument("--day", help="YYYY-MM-DD, today or tomorrow")
    s = acts.add_parser("pick", help="pick items: an id, a time (3 PM) or names (mira); replaces what each overlaps")
    s.add_argument("queries", nargs="+")
    s.add_argument("--day", help="YYYY-MM-DD, today or tomorrow: where a time or a name is looked for")
    s.add_argument("--keep", action="store_true", help="keep the picks each overlaps")
    s = acts.add_parser("drop", help="drop picks: an id, a time or names")
    s.add_argument("queries", nargs="+")
    s.add_argument("--day", help="YYYY-MM-DD, today or tomorrow")
    s = acts.add_parser("add", help="an item of his own")
    s.add_argument("title")
    s.add_argument("--day", required=True, help="YYYY-MM-DD, today or tomorrow")
    s.add_argument("--at", required=True, help="HH:MM, 24-hour, the conference's clock")
    s.add_argument("--until", help="HH:MM")
    s.add_argument("--stage", default="")
    s.add_argument("--keep", action="store_true", help="keep the picks it overlaps")
    s = acts.add_parser("clear", help="drop every pick (of one day with --day)")
    s.add_argument("--day", help="YYYY-MM-DD, today or tomorrow")
    s = acts.add_parser("threshold", help="what the Threshold would say at a time (default now); nothing is shown")
    s.add_argument("--at", help="ISO 8601 (with offset, or the conference's clock)")
    acts.add_parser("on", help="the Threshold on")
    acts.add_parser("off", help="the Threshold off")
    s = acts.add_parser("change", help="his words, as the phone sends them, read by the model (makes a request)")
    s.add_argument("words")
    s.add_argument("--at", help="ISO 8601: the time the words are read at (default now)")


def _resolve(queries: list[str], pool: list[Item], day: str | None) -> tuple[list[Item], list[str]]:
    found, errors = [], []
    for q in queries:
        hits = find(q, pool, day)
        if len(hits) == 1:
            found.append(hits[0])
        elif not hits:
            errors.append(f"{q!r} names nothing" + (f" on {day}" if day else ""))
        else:
            errors.append(f"{q!r} names {len(hits)}: " + "; ".join(f"{h.id} {h.label} {_clock(h.starts_at)} "
                                                                     f"{h.starts_at:%a}" for h in hits))
    return found, errors


def myday_main(args: argparse.Namespace) -> int:
    action = getattr(args, "action", None) or "show"
    as_json = bool(getattr(args, "json", False))
    try:
        day = _day_arg(getattr(args, "day", None))
    except ValueError:
        print(f"familiar myday: --day must be YYYY-MM-DD, today or tomorrow, not {args.day!r}", file=sys.stderr)
        return EXIT_FAILED
    if action == "show":
        mine = load()
        _print_items([p for p in mine.picks if day is None or p.date == day], as_json)
        if not as_json:
            print(f"\nThreshold: {'on' if mine.threshold and not threshold_off() else 'off'}; file {path()}")
        return EXIT_OK
    items = programme()
    picked = {p.id for p in load().picks}
    if action == "programme":
        if not items:
            print("familiar myday: no programme (FAMILIAR_SCHEDULE, or FAMILIAR_PEOPLE's talks)", file=sys.stderr)
            return EXIT_FAILED
        _print_items([replace(i, picked=i.id in picked) for i in items if day is None or i.date == day], as_json)
        return EXIT_OK
    if action in ("pick", "drop"):
        pool = items if action == "pick" else load().picks
        found, errors = _resolve(args.queries, pool, day)
        if errors:
            print("familiar myday: " + "\n".join(errors), file=sys.stderr)
            return EXIT_FAILED
        words = " ".join(args.queries)
        done = change(found, via="cli", words=f"{action} {words}", keep_overlaps=getattr(args, "keep", False)) \
            if action == "pick" else change(remove=[i.id for i in found], via="cli", words=f"drop {words}")
        print(json.dumps({"added": [_brief(i) for i in done.added], "removed": [_brief(i) for i in done.removed]},
                         ensure_ascii=False) if as_json else (done.summary() or "No change."))
        return EXIT_OK
    if action == "add":
        start = _wall(day or "", args.at)
        end = _wall(day or "", args.until) if args.until else None
        if start is None or (args.until and end is None):
            print("familiar myday: --at and --until are HH:MM", file=sys.stderr)
            return EXIT_FAILED
        item = own_item(args.title, start, end if end and end > start else None, args.stage)
        done = change([item], via="cli", words=f"add {args.title}", keep_overlaps=args.keep)
        print(done.summary() or "No change.")
        return EXIT_OK
    if action == "clear":
        gone = [p.id for p in load().picks if day is None or p.date == day]
        done = change(remove=gone, via="cli", words="clear" + (f" {day}" if day else ""))
        print(done.summary() or "No change.")
        return EXIT_OK
    if action in ("on", "off"):
        set_threshold(action == "on")
        print(f"Threshold {action}.")
        return EXIT_OK
    at = _parse_time(getattr(args, "at", None)) if getattr(args, "at", None) else fclock.now()
    if at is None:
        print(f"familiar myday: --at must be ISO 8601, not {args.at!r}", file=sys.stderr)
        return EXIT_FAILED
    if action == "threshold":
        card = threshold_card(at, items=items)
        due = threshold_due(at)
        if as_json:
            print(json.dumps({"due": due, "card": card}, ensure_ascii=False, indent=1))
        else:
            print(f"due: {due or 'no'}\n{card['text'] if card else '(no card: nothing on the programme)'}")
        return EXIT_OK
    if action == "change":
        return _change_main(args.words, at, items, as_json)
    return EXIT_FAILED


def _change_main(words: str, at: dt.datetime, items: list[Item], as_json: bool) -> int:
    from familiar import canon as fcanon
    from familiar.listener import LiveBackend, load_key
    from hearth import client as hclient

    try:
        listener = fcanon.listener_config()
        config = fcanon.compose_config(listener) or listener
        canon = fcanon.load(fcanon.resolve_canon("personal"))
        backend = LiveBackend(hclient.make_client(load_key()), config.model)
    except Exception as e:  # noqa: BLE001 - no key or no config: say so
        print(f"familiar myday: {e}", file=sys.stderr)
        return EXIT_FAILED
    reply, answer = interpret(words, True, at, backend, canon, config, items)
    outcome = apply_reply(reply, words=words, typed=True, at=at, items=items, via="cli")
    print(json.dumps({"kind": outcome.kind, "text": outcome.text, "reply": reply,
                      "refused": outcome.change.refused if outcome.change else []}, ensure_ascii=False)
          if as_json else f"{outcome.kind}: {outcome.text}")
    return EXIT_OK if outcome.kind in ("change", "answer") else EXIT_FAILED


def state(at: dt.datetime, items: list[Item] | None = None, done: Change | None = None,
          home: Path | None = None) -> dict[str, Any]:
    """His day for the phone's Menu (a `myday` message): the clock time, the switch, his picks, the programme from
    the clock's day on (each item with `picked`), and what the change just made added and removed."""
    items = items if items is not None else programme()
    mine = load(home)
    picked = {p.id for p in mine.picks}
    day = _aware(at).astimezone(ZONE).date().isoformat()
    return {"at": _aware(at).astimezone(ZONE).isoformat(), "threshold": mine.threshold and not threshold_off(),
            "picks": [p.as_dict() for p in mine.picks],
            "programme": [replace(i, picked=i.id in picked).as_dict() for i in items if i.date >= day],
            "added": [_brief(i) for i in done.added] if done else [],
            "removed": [_brief(i) for i in done.removed] if done else []}


class BadMenu(ValueError):
    """A `myday` refused, in words for the phone; nothing was changed."""


def menu(body: Any, session_id: str | None = None, home: Path | None = None, words: str = "menu") -> dict[str, Any]:
    """The phone's Menu: the `myday` message's body and rules, one function for the WebSocket message and (w16)
    `POST /myday`. `pick` and `drop` (lists of at most 50 ids) pick, each pick dropping the picks it overlaps, and
    drop, via `phone` with `words` saying from where (`menu`, the message; `schedule`, the route); `threshold` (true
    or false) switches the Threshold; each is optional, and none only reads. Returns `state` after the change.
    Raises BadMenu, having changed nothing, for any other shape or a `pick` not in the programme (a `drop` names a
    pick held: one that names none drops nothing). It reads and writes files: never call it on the event loop."""
    def ids(x: Any) -> bool:
        return isinstance(x, list) and len(x) <= MENU_IDS and all(isinstance(i, str) for i in x)

    if not isinstance(body, dict):
        raise BadMenu(MENU_SHAPE)
    pick, drop = ([] if body.get(k) is None else body[k] for k in ("pick", "drop"))
    switch = body.get("threshold")
    if not (ids(pick) and ids(drop) and (switch is None or type(switch) is bool)):
        raise BadMenu(MENU_SHAPE)
    items = programme()
    by_id = {i.id: i for i in items}
    unknown = [i for i in pick if i not in by_id]
    if unknown:
        raise BadMenu(f"not in the programme: {', '.join(unknown)}")
    done = None
    if pick or drop:
        done = change([by_id[i] for i in pick], drop, via="phone", words=words, session_id=session_id, home=home)
    if switch is not None:
        set_threshold(switch, home)
    return state(fclock.now(), items, done, home)


def add_routes(app: Any) -> None:
    """(w16) `GET /myday` and `POST /myday` (PROTOCOL.md, "The programme"): his day for the phone over HTTP, `menu`'s
    answer without `programme` (the phone holds it from `GET /schedule`). 404 with FAMILIAR_MYDAY_PHONE off."""
    from aiohttp import web

    def answer(body: dict[str, Any], status: int = 200) -> web.Response:
        return web.json_response(body, status=status, headers={"Cache-Control": "no-store"},
                                 dumps=lambda o: json.dumps(o, ensure_ascii=False))

    async def route(request: web.Request) -> web.Response:
        if not for_phone():
            raise web.HTTPNotFound()
        body: Any = {}
        if request.method == "POST":
            # A page in a browser on the tailnet can POST text/plain, a form or multipart to another origin unasked;
            # application/json it cannot (the browser asks first, and nothing here says yes). The phone says JSON.
            try:
                said = request.content_type
            except Exception:                             # noqa: BLE001 - a type that does not read is not JSON
                said = ""
            if said != "application/json":
                return answer({"error": "POST /myday takes Content-Type: application/json"}, 415)
            try:
                body = json.loads(await request.read())
            except (ValueError, RecursionError):
                return answer({"error": "the body is not JSON"}, 400)
        try:
            out = await asyncio.to_thread(menu, body, None, None, "schedule")
        except BadMenu as e:
            return answer({"error": str(e)}, 400)
        out.pop("programme")
        return answer(out)

    app.router.add_get("/myday", route)
    app.router.add_post("/myday", route)


# --- the server's readers -----------------------------------------------------------------------------------------

def not_changed(why: str) -> str:
    """A `day` card's text when his words changed nothing."""
    why = clip(why, REPLY_WORDS).rstrip(". ")
    return f'Your day is unchanged: {why}. Say it again, as in "My day: Rosalind instead of Dagny Ferreol."'


def reader(mode: str) -> Any:
    """What reads his "my day" words in `serve`: the model (`--listener live`), a fixed grammar for checks
    (`fake`), or nothing (`off`)."""
    if mode == "fake":
        return fake_reader
    if mode == "live":
        return LiveReader()
    return None


class LiveReader:
    """The model reads his words: the composer's model and effort (Opus on the deploy; the listener's when the
    composer is off), the session agent's canon verbatim as the system prompt, the frame in the user turn. Returns
    the reply's object and the request row (PROTOCOL.md, w14: trigger and step `day`)."""

    WITHIN = 25.0

    def __init__(self) -> None:
        self.backend: Any = None
        self.config: Any = None

    def _ready(self) -> None:
        if self.backend is None:
            from familiar import canon as fcanon
            from familiar.listener import LiveBackend, load_key
            from hearth import client as hclient

            listener = fcanon.listener_config()
            self.config = fcanon.compose_config(listener) or listener
            self.backend = LiveBackend(hclient.make_client(load_key()), self.config.model, retry=False)

    def __call__(self, words: str, typed: bool, at: dt.datetime, agent: str,
                 items: list[Item]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        import time

        from familiar import canon as fcanon
        from familiar.listener import est_usd

        self._ready()
        canon = fcanon.load(fcanon.agent_canon_path(agent))
        began = time.monotonic()
        reply, answer = interpret(words, typed, at, self.backend, canon, self.config, items, within=self.WITHIN)
        usage = answer.usage or {}
        row = {"at": now_local(), "model": self.backend.model, "trigger": DAY, "step": DAY,
               "input_tokens": int(usage.get("input_tokens") or 0),
               "output_tokens": int(usage.get("output_tokens") or 0),
               "cache_read_input_tokens": int(usage.get("cache_read_input_tokens") or 0),
               "cache_creation_input_tokens": int(usage.get("cache_creation_input_tokens") or 0),
               "usd": round(est_usd(self.backend.model, usage), 6), "card_id": None, "proposal_id": None,
               "system_sha256": fcanon.system_sha256(canon), "listener_id": None,
               "latency_s": round(time.monotonic() - began, 3), "ok": bool(answer.ok), "tools": []}
        return reply, row


FAKE_ADD = re.compile(r"^(?:pick|add|going to|i'm going to|im going to)\s+(?P<q>.+)$|^(?P<q2>.+?)\s+instead$", re.I)
FAKE_DROP = re.compile(r"^(?:skip|drop|not going to)\s+(?P<q>.+)$", re.I)


def fake_reader(words: str, typed: bool, at: dt.datetime, agent: str,
                items: list[Item]) -> tuple[dict[str, Any] | None, None]:
    """`--listener fake`: no model. `pick X`, `add X`, `X instead`, `going to X` pick what X names (on the clock's day
    first); `skip X`, `drop X` drop it; a question is answered `fake answer`; anything else is unclear (typed) or not
    his (said). X is read as `familiar myday pick` reads it."""
    text = words.strip().rstrip(".!")
    day = _aware(at).astimezone(ZONE).date().isoformat()
    if text.endswith("?"):
        return {"kind": "answer", "text": "fake answer"}, None
    m = FAKE_ADD.match(text)
    if m:
        q = (m["q"] or m["q2"]).strip()
        hits = find(q, items, day) or find(q, items)
        if len(hits) == 1:
            return {"kind": "change", "add": [hits[0].id], "remove": [], "text": ""}, None
        return {"kind": "unclear", "text": f"{q} names {len(hits)} items"}, None
    m = FAKE_DROP.match(text)
    if m:
        picks = load().picks
        hits = find(m["q"], picks, day) or find(m["q"], picks)
        if len(hits) == 1:
            return {"kind": "change", "add": [], "remove": [hits[0].id], "text": ""}, None
        return {"kind": "unclear", "text": f"{m['q']} names {len(hits)} picks"}, None
    return ({"kind": "unclear", "text": "not a change"} if typed else {"kind": "none"}), None
