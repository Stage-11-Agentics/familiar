"""The talks Atin attended, kept as records (seat W14 Talks; Atin, Dec 2, 11:23 PM: "we should be storing these
sessions as a data type, so whichever sessions I attend, we end up with the transcripts of, and we should be able to
handle me getting to a session late and arriving early elegantly. Maybe a confirmation whenever I leave and end a
session appears in the UI.").

One JSON file per talk he attended, `$FAMILIAR_HOME/personal/attended/<id>.json` (`<id>` its date, start and stage:
`2026-12-06-1400-main-hall`), across every session he was in it:

- `talk`: the talk as the programme names it, never the ear: `key`, `schedule_id` (my day's item id, or null),
  `title`, `track` (its first speaker's in the people file), `stage`, `starts_at`, `ends_at`, `kind`, and `speakers`
  `[{slug, name, links}]` (the people file's name and links);
- `visits`: each stretch he was in it, `{session, session_started_at, arrived_at, left_at, source, left, off}`
  (`off`: the stretches he was off the record, `[start, end]`). He arrives with the first line heard since 5 minutes
  before it began (so a few minutes early counts, with what was said before it began), since the session began, or
  since he left the talk before, whichever is latest; the quiet minute before that line counts as there. No visit
  begins before a line is heard. He leaves when it ends (`ended`), when
  another talk is found (`switched`), when which talk he is in is unsure for 2 minutes (`walked`), when nothing is
  heard on the record for 10 minutes (`quiet`, at his last line), or when the session stops (`stopped`). Coming back
  is a new visit. *(w16, talk signals)* His START on a talk's card is his own word and wins over all of that: a visit
  in that talk begins at his tap with no line needed (`source` `signal`, `signalled_at` the tap; one he was already
  found in keeps its arrival and gains `signalled_at`), a visit in another talk ends there (`switched`), quiet does
  not end it, and it runs until the talk ends or his END (`left` `signal`, at his tap), after which that talk is not
  found again by what is heard;
- `arrived_at`, `left_at` (null while he is there), `minutes` (time there), `late_min`, `early_min` and
  `left_early_min` (each 0 under 2 minutes), `kept` (null until he answers the confirmation: true for keep, false for
  not me), `card_ids`, `finished` (the talk has ended and he is not in it: a page may be made);
- `lines`: the final transcript lines heard on the record in his visits, `{start, end, who, text, session, id}` (and
  `confidence` when the line has one), in the order heard: `who` is `stage`, `room` or `unknown` (unknown until a
  line says);
- `talk_cards`: the talk cards shown in it (`familiar.talks`), `{id, at, n, minutes, question, lines, session}`, in
  order (`session`, w22 T1b: the session it was asked in);
- `gaps`: every stretch of the talk not heard, `{start, end, why}`: `not_there` (before he came, between visits,
  after he left), `not_recorded` (no session running: before it started, after it stopped) or `left_out` (off the
  record: not shared at the speaker's word; the Captain, 11:41 PM). A missing stretch is never silence.

*(w22 T1b)* Once the room has said something (T1, `familiar.room_talk`), a talk it heard begin is a visit of its own,
`source` `room`, from its heard start to its heard end (`ended`) or the next talk it heard begin (`switched`), never
cut at its slot's end and never past it by more than `talks.ROOM_OVER_S` beyond the slot's length; a visit of the same
talk opened before the room heard it begin (his day, a name) ends there (`left` `heard`, no card), and one opened while
the room said no talk is under way goes (`void` in the log, with this session's lines in it: dinner before the panel
was never the panel). While the room says no talk (it heard one end, or he ended it) the record follows his day or a
name as before, though the page and the talk cards leave that stretch out (`familiar.pages`, `familiar.talks`); a
`room` visit ends at the room's word, but one his START opened holds to its slot's end. A `room` visit closed quiet
while its talk is on opens again only at the next line heard in its slot. Late and early count from the heard start,
and a talk heard before or after its slot stretches the record's gaps and rules to it.

Times are on the talk clock (`familiar.clock`), ISO 8601 with the conference's offset. When he leaves (not when the
session stops, and never off the record) the phone gets one quiet card, kind `attended` ("Left Mira's talk at
2:24 PM · there from 2:05, 5 min late"); a `react` `keep` (or `like`) keeps the record, `dismiss` (or `dislike`) marks
it not his. At most 6 an hour. FAMILIAR_ATTENDED: `on` (records and the card), `quiet` (records only), unset or `off`
(nothing). `familiar attended` lists the records; `familiar attended <id>` prints one's transcript.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from familiar import capture as fcapture
from familiar import clock
from familiar import people as fpeople
from familiar import protocol as fprotocol
from familiar import talks as ftalks
from familiar.store import realm_root

SWITCH_ENV = "FAMILIAR_ATTENDED"
VALUES = ("on", "quiet", "off", "")
KIND = "attended"                  # the confirmation card's kind
FOLDER = "attended"
ROOM = "room"                      # (w22 T1b) a visit's `source`: the stretch of a talk the room heard
HEARD = "heard"                    # (w22 T1b) a visit's `left`: the room heard its talk begin, and a visit of its own
#                                    began there (no card)
LEAD_S = ftalks.LEAD_S             # lines heard this long before a talk began count as arriving early
QUIET_S = 10 * 60.0                # nothing heard on the record this long while it runs: he left at his last line
UNSURE_S = 2 * 60.0                # which talk he is in unsure this long while it runs: he left when it became so
MARGIN_S = 2 * 60.0                # late, early or leaving early only by more than this
EDGE_S = 0.002                     # times are kept to the millisecond: a line this close to the edge between two
                                   # visits (rounding) belongs to the earlier; any later one to the visit it is in
SWEEP_S = 60.0                     # how often the records are looked over (finished; visits a lost session left open)
RULES_REACH_S = 4 * 3600.0         # (w15) a finished record takes a later no-AIs request this long after its talk
STALE_S = 30 * 60.0                # a visit another session left open this long past its talk's end is closed
MAX_CARDS_PER_HOUR = 6
# His answer: keep or dismiss, or any reason of the like and don't like sides (the phone sends the reason, not the
# side): a liked one keeps the record, a disliked one is "not me".
KEEP = {"keep": True, "dismiss": False, **{v: True for v in fprotocol.LIKED}, **{v: False for v in fprotocol.DISLIKED}}
ZONE = fpeople.TALK_ZONE


def mode() -> str:
    """`on`, `quiet` or `off` (FAMILIAR_ATTENDED; unset is off). Raises ValueError for any other value."""
    value = (os.environ.get(SWITCH_ENV) or "").strip().lower()
    if value not in VALUES:
        raise ValueError(f"{SWITCH_ENV} must be one of on, quiet, off (got {value!r})")
    return value or "off"


def check() -> None:
    mode()


def folder(home: Path | None = None) -> Path:
    return realm_root("personal", home) / FOLDER


def record_id(talk: ftalks.Talk) -> str:
    stage = re.sub(r"[^a-z0-9]+", "-", talk.stage.lower()).strip("-") or "stage"
    return f"{talk.starts_at.astimezone(ZONE):%Y-%m-%d-%H%M}-{stage}"


def _iso(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, ZONE).isoformat(timespec="milliseconds")


def in_visit(end: float, a: float, b: float) -> bool:
    """Whether a line that ended at `end` was heard in a visit from `a` to `b`: after its arrival, to its leave. A line
    at the edge between two visits (within EDGE_S, a millisecond time's rounding) belongs to the earlier."""
    return a + EDGE_S < end <= b + EDGE_S


def _epoch(value: Any) -> float | None:
    try:
        return dt.datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def _hm(epoch: float) -> str:
    at = dt.datetime.fromtimestamp(epoch, ZONE)
    return f"{at.hour % 12 or 12}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"


def load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if _whole(data) else None


def _whole(data: Any) -> bool:
    """A record in its shape: one that parses but is not (no visits, no talk times) is unreadable too, so it is set
    aside rather than stopping every session's talks."""
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not isinstance(data.get("talk"), dict):
        return False
    visits, talk = data.get("visits"), data["talk"]
    return (isinstance(visits, list) and bool(visits) and all(isinstance(v, dict) and v.get("arrived_at")
                                                               for v in visits)
            and isinstance(data.get("lines"), list) and _epoch(talk.get("starts_at")) is not None
            and _epoch(talk.get("ends_at")) is not None)


def save(record: dict[str, Any], home: Path | None = None) -> Path:
    """Written whole (a temporary file, then renamed), so a reader never sees half of it."""
    where = folder(home)
    where.mkdir(parents=True, exist_ok=True)
    path = where / f"{record['id']}.json"
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


def record_line(row: dict[str, Any], sid: str, end: dt.datetime) -> dict[str, Any]:
    """A transcript row as a record's line, heard at `end` (talk clock): its start and end (`start` less its speech),
    who said it (`stage`, `room`, or `unknown` until a line says), its text, session and id."""
    spoke = float(row.get("audio_end") or 0) - float(row.get("audio_start") or 0)
    start = end - dt.timedelta(seconds=min(ftalks.LINE_MAX_S, max(0.0, spoke)))
    line = {"start": start.astimezone(ZONE).isoformat(timespec="seconds"),
            "end": end.astimezone(ZONE).isoformat(timespec="seconds"),
            "who": row.get("who") if row.get("who") in ("stage", "room") else "unknown",
            "text": str(row.get("text") or "").strip(), "session": sid, "id": row.get("id")}
    if isinstance(row.get("confidence"), (int, float)):
        line["confidence"] = row["confidence"]
    return line


def session_lines(transcript: Path, sid: str, a: float, b: float, not_room: Any = (),
                  capture: fcapture.CaptureClock | None = None) -> list[dict[str, Any]]:
    """A session's final transcript lines heard from `a` to `b` (talk clock epochs; `in_visit`), each timed when it
    was heard (its session's capture clock: audio sent late after a dropout is timed when it was captured), as a
    record's lines. Lines in `not_room` (his words to the app) are left out."""
    from familiar.store import read_jsonl
    if not transcript.exists():
        return []
    capture = capture or fcapture.CaptureClock.of_session(transcript.parent)
    out = []
    for r in read_jsonl(transcript):
        text = r.get("text")
        end = ftalks.line_time(r, capture) if r.get("final", True) and isinstance(text, str) else None
        if end is None or not text.strip() or r.get("id") in not_room or not in_visit(end.timestamp(), a, b):
            continue
        out.append(record_line(r, sid, end))
    return out


def _transcript_of(sid: str, home: Path | None) -> Path | None:
    found = sorted((realm_root("personal", home) / "sessions").glob(f"*/{sid}/transcript.jsonl"))
    return found[0] if found else None


def records(home: Path | None = None) -> list[dict[str, Any]]:
    """Every record, in order of the talk's start."""
    where = folder(home)
    found = [r for r in (load(p) for p in sorted(where.glob("*.json"))) if r is not None] if where.is_dir() else []
    return sorted(found, key=lambda r: (str((r.get("talk") or {}).get("starts_at") or ""), r["id"]))


def chatham_talks(sid: str, home: Path | None = None, only: Iterable[str] | None = None,
                  seen: dict[Path, tuple[tuple[int, int], list[ftalks.Span]]] | None = None) -> list[ftalks.Span]:
    """(w13) The talks attended in session `sid` that are under the Chatham House rule as the pages read their record
    (`chatham` anything but false: it fails closed), each as the stretch its lines were heard in (talk clock): from
    his first arrival in the session, or the talk's start if that is earlier, to the talk's end, or his last leaving
    if that is later; with no end while a visit of the session's is open. A record that names the session and cannot
    be read covers all of it. `only`: the records to read, by id, for a caller that knows which are the session's;
    `seen`: that caller's memory of each file as last read, so a record is parsed again only when it changed."""
    where = folder(home)
    paths = [where / f"{i}.json" for i in only] if only is not None else (
        sorted(where.glob("*.json")) if where.is_dir() else [])
    spans: list[ftalks.Span] = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue                                # not written yet: no visit to speak of
        key = (stat.st_size, stat.st_mtime_ns)
        if seen is not None and path in seen and seen[path][0] == key:
            spans += seen[path][1]
            continue
        found: list[ftalks.Span] = []
        record = load(path)
        if record is None:
            try:
                named = f'"{sid}"' in path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                named = True
            found = [(0.0, None)] if named else []
        elif record.get("chatham") is not False:
            mine = [v for v in record["visits"] if v.get("session") == sid]
            talk = record["talk"]
            came = [a for a in (_epoch(v.get("arrived_at")) for v in mine) if a is not None]
            left = [_epoch(v.get("left_at")) for v in mine]
            if mine:
                end = _epoch(talk.get("ends_at"))
                found = [(min(came + [_epoch(talk.get("starts_at")) or 0.0]) if came else 0.0,
                          None if end is None or any(x is None for x in left) else max(left + [end]))]
        if seen is not None:
            seen[path] = (key, found)
        spans += found
    return spans


def nameless(session: Path, home: Path | None = None) -> list[ftalks.Span] | None:
    """(w13) Where a session's lines name no speaker to a model (talk clock): its Chatham House spans as W15 Rules
    reads them from its events (`talks.session_rules`), and the talks attended in it whose record is under the rule
    (`chatham_talks`; a personal session's only: a company session reads nothing of his). None when the rules cannot
    be read: not known, so no line of it is named."""
    rules = ftalks.session_rules(session)
    if rules is None:
        return None
    try:
        company = json.loads((session / "session.json").read_text(encoding="utf-8")).get("realm") == "company"
    except (OSError, ValueError, AttributeError):
        company = False
    held = [] if company else chatham_talks(session.name, home)
    return sorted({*rules[1], *held}, key=lambda s: (s[0], s[1] is None, s[1] or 0.0))


def heard_spans(record: dict[str, Any]) -> list[tuple[float, float | None]]:
    """(w22 T1b) The stretches the room heard the talk (its `room` visits), in order: from its heard start to its heard
    end (None while it lasts)."""
    out = [(_epoch(v.get("arrived_at")), _epoch(v.get("left_at")) if v.get("left_at") else None)
           for v in record.get("visits") or [] if isinstance(v, dict) and v.get("source") == ROOM]
    return sorted(((a, b) for a, b in out if a is not None), key=lambda s: (s[0], s[1] is None, s[1] or 0.0))


def span(record: dict[str, Any]) -> tuple[float, float]:
    """(w22 T1b) The talk's start and end: its slot's, stretched to where the room heard it (it began early or ran
    late)."""
    talk = record["talk"]
    start, end = _epoch(talk.get("starts_at")) or 0.0, _epoch(talk.get("ends_at")) or 0.0
    for a, b in heard_spans(record):
        start, end = min(start, a), max(end, b if b is not None else a)
    return start, end


def _begun(record: dict[str, Any]) -> float:
    """(w22 T1b) When the talk began for late and early: the room's heard start when it heard it, else its slot's."""
    heard = heard_spans(record)
    return heard[0][0] if heard else _epoch(record["talk"].get("starts_at")) or 0.0


def summarize(record: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """The record's totals from its visits: arrived_at, left_at, minutes, late_min, early_min, left_early_min, its
    gaps and whether it is finished, at `now` (the talk clock)."""
    visits = record["visits"]
    start, end = span(record)                       # (w22 T1b) its slot, or where the room heard it
    begun = _begun(record)
    arrived = min(_epoch(v["arrived_at"]) or 0.0 for v in visits)
    open_ = any(v.get("left_at") is None for v in visits)
    left = None if open_ else max(_epoch(v["left_at"]) or 0.0 for v in visits)
    last = max(visits, key=lambda v: _epoch(v["arrived_at"]) or 0.0)
    seconds = sum(max(0.0, (_epoch(v["left_at"]) or 0.0) - (_epoch(v["arrived_at"]) or 0.0))
                  for v in visits if v.get("left_at"))

    def past(gap: float) -> int:
        return round(gap / 60.0) if gap > MARGIN_S else 0
    record.update(arrived_at=_iso(arrived), left_at=_iso(left) if left is not None else None,
                  minutes=round(seconds / 60.0, 1), late_min=past(arrived - begun), early_min=past(begun - arrived),
                  left_early_min=past(end - left) if left is not None and last.get("left") != "ended" else 0)
    now = now if now is not None else clock.now().timestamp()
    record["finished"] = left is not None and now >= end
    record["gaps"] = gaps(record, start, end)
    return record


def gaps(record: dict[str, Any], start: float, end: float) -> list[dict[str, Any]]:
    """Every stretch of the talk (start to end) not heard, with why: not there, not recorded, or off the record. Under
    a few seconds is no gap. An open visit runs to its talk's end."""
    out: list[dict[str, Any]] = []

    def gap(a: float, b: float, why: str) -> None:
        a, b = max(a, start), min(b, end)
        if b - a >= 5.0:
            out.append({"start": _iso(a), "end": _iso(b), "why": why})
    visits = sorted(record["visits"], key=lambda v: _epoch(v["arrived_at"]) or 0.0)
    cursor, previous = start, None
    for v in visits:
        arrived = _epoch(v["arrived_at"]) or start
        began = _epoch(v.get("session_started_at")) or arrived
        # Before his first visit, or after a stop: not recorded until this session began, then not there.
        unrecorded_to = min(max(began, cursor), arrived) if previous is None or previous.get("left") == "stopped" \
            else cursor
        gap(cursor, unrecorded_to, "not_recorded")
        gap(unrecorded_to, arrived, "not_there")
        left = (_epoch(v["left_at"]) if v.get("left_at") else None) or end
        for a, b in v.get("off") or []:            # off the record inside the visit: not shared
            gap(max(_epoch(a) or arrived, arrived), min(_epoch(b) or arrived, left), "left_out")
        cursor = max(cursor, left)
        previous = v
    if previous is not None and previous.get("left_at"):
        gap(cursor, end, "not_recorded" if previous.get("left") == "stopped" else "not_there")
    # (w15) a speaker's no-AIs request: its stretch is left out, whatever else it was, with its reason
    spans = [(_epoch(a), _epoch(b)) for a, b in record.get("no_ais") or []]
    spans = [(a, b) for a, b in spans if a is not None and b is not None]
    if spans:
        cut: list[dict[str, Any]] = []
        for g in out:
            pieces = [(_epoch(g["start"]) or start, _epoch(g["end"]) or start)]
            for a, b in spans:
                pieces = [x for c, d in pieces for x in ((c, min(d, a)), (max(c, b), d)) if x[1] - x[0] >= 5.0]
            cut += [{"start": _iso(c), "end": _iso(d), "why": g["why"]} for c, d in pieces]
        out = cut + [{"start": _iso(max(a, start)), "end": _iso(min(b, end)), "why": "no_ais", "reason": "no_ais"}
                     for a, b in spans if min(b, end) - max(a, start) >= 5.0]   # a speaker asked for no AIs
    return sorted(out, key=lambda g: g["start"])


def card_text(record: dict[str, Any], visit: dict[str, Any]) -> str:
    """The confirmation: when he left (or it ended), and from when he was there, late or early."""
    talk = record["talk"]
    names = ", ".join(s["name"] for s in talk.get("speakers") or [] if s.get("name"))
    what = f"{names}'s talk" if names else (f"“{talk['title']}”" if talk.get("title") else "the talk")
    if record.get("chatham") is True:              # (w15) the Chatham House rule: no one named
        what = f"the {talk['stage']} talk" if talk.get("stage") and talk["stage"].lower() != "main hall" \
            else "the talk"
    left, arrived = _epoch(visit["left_at"]) or 0.0, _epoch(visit["arrived_at"]) or 0.0
    start = _begun(record)                         # (w22 T1b) the room's heard start when it heard it begin
    head = (f"{what[0].upper()}{what[1:]} ended at {_hm(left)}" if visit.get("left") == "ended"
            else f"Left {what} at {'about ' if visit.get('left') == 'quiet' else ''}{_hm(left)}")
    there = f"there from {_hm(arrived)}"
    if arrived - start > MARGIN_S:
        there += f", {round((arrived - start) / 60)} min late"
    elif start - arrived > MARGIN_S:
        there += f", {round((start - arrived) / 60)} min early"
    return f"{head} · {there}"


class Attendance:
    """One session's attended talks: which talk he is in (from `talks`, each tick), his visits, their records and the
    confirmations. `lines(a, b)` gives the session's final transcript lines heard from `a` to `b` (talk clock)."""

    def __init__(self, sid: str, talks: ftalks.SessionTalks, lines: Callable[[float, float], list[dict[str, Any]]],
                 confirm: bool = True, home: Path | None = None, started_at: float | None = None,
                 out_since: float | None = None):
        self.sid, self.talks, self.lines, self.confirm, self.home = sid, talks, lines, confirm, home
        self.started_at = started_at if started_at is not None else clock.now().timestamp()
        self.current: tuple[ftalks.Talk, dict[str, Any]] | None = None
        self.out_since: float | None = None        # off the record since (talk clock), while in a visit
        self.now = self.started_at                  # the talk clock at the last tick
        self.swept_at = float("-inf")
        self.left_at: float | None = None          # when his previous visit in this session ended (talk clock)
        self.unsure_since: float | None = None
        self.out_at: float | None = None           # the last tick off the record: silence then is not leaving
        self.off_at: float | None = None           # (w16) the last tick off the record alone (never the phone away)
        self.leaving: float | None = None          # (w16) his END, taken at the next tick: the visit ends then
        self.cards: deque[float] = deque()
        self.closed: list[tuple[str, str, float, float]] = []   # this session's closed visits: record, visit, from, to
        self.held: tuple[float, float] | None = None   # (w22 T1b) the room's word of no talk a visit waits on, and
        #                                                 when it came: (its start, first tick)
        self.restore()
        if self.current is not None and out_since is not None:   # revived while off the record: since then
            self.out_since = self.out_at = out_since
        if out_since is not None:                   # (w16, Astra on a1c1574b) and still off it now: nothing by his
            self.off_at = max(out_since, clock.now().timestamp())   # word alone begins before the revival

    def restore(self) -> None:
        """A revived session: its visit still open is taken up again, and where its last closed one left is known,
        so no visit is opened again on lines already counted; then the records are looked over."""
        for r in records(self.home):
            for v in r.get("visits") or []:
                if v.get("session") != self.sid:
                    continue
                if v.get("left_at") is None:
                    talk = _talk(r.get("talk") or {})
                    arrived = _epoch(v.get("arrived_at"))
                    if talk is not None:
                        self.current = (talk, v)
                        if arrived is not None:         # found again as it was, from his arrival (not the last run)
                            self.talks.resume(talk, str(v.get("source") or "heard"), arrived)
                        said = _epoch(v.get("signalled_at"))
                        if said is not None:            # (w16) his START still holds: his word, until it ends
                            self.talks.signal(talk, said)
                else:
                    left = _epoch(v["left_at"])
                    if left is not None and (self.left_at is None or left > self.left_at):
                        self.left_at = left
                    ended = _talk(r.get("talk") or {}) if v.get("left") == "signal" and left is not None else None
                    if ended is not None:               # (w16) his END still holds: not found there again
                        self.talks.ended[ended.key] = max(left, self.talks.ended.get(ended.key, left))
                    if left is not None and v.get("id"):
                        self.closed.append((r["id"], v["id"], _epoch(v["arrived_at"]) or left, left))
                        if not r.get("finished"):       # lines heard before the restart that it never took; a
                            self._merge(r, v)           # finished record is never rewritten by a revive
                    word = self.talks.room_cut()
                    talk = _talk(r.get("talk") or {})
                    if word is not None and left is not None and left >= word.start - 1.0 and talk is not None \
                            and v.get("left") != HEARD and self._word_ends(word, v, talk):
                        # (w22 T1b) the room's word of no talk ended it before the restart: not found there again
                        # (Merge's verifier of 2cb75b3c, item 1: else a visit opens and closes at the word each tick);
                        # never one the word did not end (`ftalks.word_ends`: one begun at the word or after, his
                        # day's in the room's between, Astra on 57ec077c, item 2)
                        self.talks.word_ended(talk, word.start)
        self.sweep(self.now)

    def record_ids(self) -> list[str]:
        """(w13) The records of this session's visits, the open one's first."""
        ids = [record_id(self.current[0])] if self.current is not None else []
        return list(dict.fromkeys(ids + [rid for rid, _, _, _ in self.closed]))

    def heard_line(self, line: dict[str, Any], end: float) -> None:
        """A line heard at `end` (talk clock) that belongs to a visit of this session already closed: a talk's last
        words, transcribed after its end, or audio sent late after a dropout. It joins that record, once."""
        for rid, vid, a, b in self.closed:
            if in_visit(end, a, b):
                record = load(folder(self.home) / f"{rid}.json")
                if record is not None and (line.get("session"), line.get("id")) not in {
                        (x.get("session"), x.get("id")) for x in record["lines"]}:
                    record["lines"] = sorted(record["lines"] + [line], key=lambda x: str(x.get("end") or ""))
                    self._write(record)
                    ftalks.log("attended_late_line", session=self.sid, record=rid, visit=vid)
                return

    def forget(self, ids: Iterable[str]) -> None:
        """Lines of this session a later label claimed as his words to the app: out of the records of its closed
        visits (an open visit takes its lines when it closes, and leaves these out then)."""
        ids = set(ids)
        for rid in dict.fromkeys(rid for rid, _, _, _ in self.closed):
            record = load(folder(self.home) / f"{rid}.json")
            if record is None:
                continue
            kept = [x for x in record["lines"] if not (x.get("session") == self.sid and x.get("id") in ids)]
            if len(kept) != len(record["lines"]):
                record["lines"] = kept
                self._write(record)

    def strike(self, lines: Iterable[str], cards: Iterable[str]) -> list[tuple[str, list[dict[str, Any]],
                                                                               list[dict[str, Any]]]]:
        """(d3; Merge's verifier, train 91, item 7) A strike: this session's struck lines and talk cards (by id) out of
        every record it has a visit in, the open visit's too (`forget` reads only closed visits', and keeps talk
        cards). A talk card goes whole, its question and its lines with it. Returns, per record changed, its id and the
        lines and talk cards that left it, as they were (a page made from it is checked against them)."""
        lines, cards = {str(x) for x in lines}, {str(x) for x in cards}
        out: list[tuple[str, list[dict[str, Any]], list[dict[str, Any]]]] = []
        for rid in self.record_ids():
            record = load(folder(self.home) / f"{rid}.json")
            if record is None:
                continue
            # a card kept before cards named their session is this session's when every visit of the record is
            only = all(v.get("session") == self.sid for v in record["visits"])
            gone_l = [x for x in record["lines"] if isinstance(x, dict) and x.get("session") == self.sid
                      and str(x.get("id")) in lines]
            gone_c = [c for c in record.get("talk_cards") or [] if isinstance(c, dict) and str(c.get("id")) in cards
                      and (c.get("session") == self.sid or (c.get("session") is None and only))]
            if not gone_l and not gone_c:
                continue
            record["lines"] = [x for x in record["lines"] if not any(x is g for g in gone_l)]
            if gone_c:
                record["talk_cards"] = [c for c in record["talk_cards"] if not any(c is g for g in gone_c)]
            try:
                self._write(record)
            except OSError as e:                        # its page is still checked against what left it
                ftalks.log("attended_strike_error", session=self.sid, record=rid, error=type(e).__name__)
            out.append((rid, gone_l, gone_c))
        return out

    def _merge(self, record: dict[str, Any], visit: dict[str, Any]) -> None:
        a, b = _epoch(visit["arrived_at"]), _epoch(visit["left_at"])
        if a is None or b is None:
            return
        seen = {(x.get("session"), x.get("id")) for x in record["lines"]}
        new = [x for x in self.lines(a, b) if (x.get("session"), x.get("id")) not in seen]
        if new:
            record["lines"] = sorted(record["lines"] + new, key=lambda x: str(x.get("end") or ""))
            self._write(record)

    def sweep(self, now: float) -> None:
        """The records looked over: a visit another session left open long past its talk's end (that session never
        came back) is closed at its last line, `stopped`; a record whose talk has ended with no visit open is
        finished."""
        self.swept_at = now
        for r in records(self.home):
            end = _epoch((r.get("talk") or {}).get("ends_at")) or 0.0
            if r.get("finished"):
                # (w15) a request made after a talk ended may reach back into it (the lookback)
                if now - end <= RULES_REACH_S and self._rules(r):
                    self._write(r)
                continue
            changed = False
            for v in r.get("visits") or []:
                if v.get("left_at") is None and v.get("session") != self.sid and now - end >= STALE_S:
                    path = _transcript_of(str(v.get("session")), self.home)
                    arrived = _epoch(v["arrived_at"]) or end
                    lines = session_lines(path, str(v.get("session")), arrived, end) if path else []
                    left = max([arrived] + [_epoch(x["end"]) or arrived for x in lines])
                    v.update(left_at=_iso(min(left, end)), left="stopped")
                    seen = {(x.get("session"), x.get("id")) for x in r["lines"]}
                    r["lines"] = sorted(r["lines"] + [x for x in lines if (x.get("session"), x.get("id")) not in seen],
                                        key=lambda x: str(x.get("end") or ""))
                    changed = True
                    ftalks.log("attended_lost_visit", session=self.sid, record=r["id"], of=v.get("session"))
            if changed or (now >= end and all(v.get("left_at") for v in r.get("visits") or [])):
                self._write(r)

    # each tick ---------------------------------------------------------------------------------------------------
    def tick(self, at: dt.datetime, found: tuple[ftalks.Talk, str] | None, out: bool, away: bool = False
             ) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """What changed at `at`, given the talk found: the visits closed now that want a confirmation card, each as
        (record, visit). Records are written as visits open and close. `away`: the phone is not connected, so silence
        and doubt are not leaving (its audio may yet arrive)."""
        t = self.now = at.timestamp()
        if out or away:
            self.out_at = t
        if out:
            self.off_at = t
        if away:
            self.unsure_since = None
        if out and self.current is not None and self.out_since is None:
            self.out_since = t
        elif not out and self.out_since is not None:
            if self.current is not None:                # the stretch kept on the record at once, not only at leaving
                self.current[1].setdefault("off", []).append([_iso(self.out_since), _iso(t)])
                self._save_visit(self.current[0], self.current[1])
            self.out_since = None
        if t - self.swept_at >= SWEEP_S:
            self.sweep(t)
        closed: list[tuple[dict[str, Any], dict[str, Any]]] = []
        if self.leaving is not None:                    # (w16) his END: the visit he is in ends when he said so
            said, self.leaving = self.leaving, None
            if self.current is not None:
                closed += self._close(min(said, self.current[0].ends_at.timestamp()), "signal")
        word = self.talks.room_cut()                    # (w22 T1b) the room says no talk is under way: none is his
        heard = self.talks.room_now()
        if self.held is not None and self.current is not None and (heard is None or heard.start > self.held[0]):
            closed += self._close(self.held[0], "ended")   # the room moved on from its word of no talk: it stood
        if word is not None and word.kind == "between" and word.by != "tap" and word.start <= t and (
                self.current is None or (_epoch(self.current[1]["arrived_at"]) or t) >= word.start):
            self._earlier(word.start, keep_his=True, word=word)   # a visit closed (at a slot's end) past where the
            #                                             room heard its talk end; never one his START named (his word
            #                                             holds), nor one the word did not end (`ftalks.word_ends`)
        holds = word is not None and word.by != "tap" and self.current is not None \
            and word.start < self.current[0].ends_at.timestamp() and (
                self.current[1].get("source") == "signal" or bool(self.current[1].get("signalled_at")))
        if word is None or self.current is None or holds:
            self.held = None                            # (the room said the talk went on: its visit goes on; or his
            #                                             START holds against the room's word in its slot, to its
            #                                             end: Merge's verifier of 14220ae8, item 3; the page leaves
            #                                             the stretch out)
        elif word.start <= t and self._word_ends(word, self.current[1], self.current[0]):
            # (`ftalks.word_ends`: never a visit begun at the word, nor one his day or names found of the slot it
            # begins, and T1-14's bound only a talk the room found; else a zero-length visit and a card)
            if word.kind == "between" and word.by in ("applause", "thanks") and self.current[1].get("source") == ROOM:
                # a talk the room closed on its applause or thanks may go on (T1's `resumed`): its visit ends at the
                # room's word once that has stood ROOM_RESUME_S, and nothing else moves it meanwhile (never after
                # T1-14's bound: the talk it ends is not reopened again)
                self.held = self.held if self.held is not None and self.held[0] == word.start else (word.start, t)
                if t - self.held[1] < ftalks.ROOM_RESUME_S:
                    return [c for c in closed if self._may_confirm(c, t, out)]
            self.held = None
            closed += self._close(word.start, "signal" if word.by == "tap" else "ended")
        heard = self.talks.room_now()                   # (w22 T1b) the room heard another talk begin since this one
        if heard is not None and heard.kind == "talk" and self.current is not None \
                and self.current[1].get("source") == ROOM and heard.start <= t \
                and heard.start > (_epoch(self.current[1]["arrived_at"]) or t) + EDGE_S \
                and (found is None or found[0].key != self.current[0].key):
            closed += self._close(heard.start, "switched" if found is not None else "ended")
        again = self.talks.restarted.pop(self.current[0].key, None) if self.current is not None else None
        if again is not None and self.current is not None and self.current[1].get("source") == ROOM \
                and again > (_epoch(self.current[1]["arrived_at"]) or again) + EDGE_S:
            self._restart(again)                    # (w22 T1b) its talk began where the room heard it begin
        if out and found is not None and found[1] == "signal" and self.current is not None \
                and found[0].key != self.current[0].key:
            # (w16) his START off the record moves nothing yet: the visit he is in stays his until he is back
            found = (self.current[0], str(self.current[1].get("source") or "heard"))
        if self.current is not None and found is not None and found[0].key == self.current[0].key \
                and found[0].ends_at != self.current[0].ends_at:
            self._moved(found[0])                       # (w16) the programme moved his talk's end: the visit follows
        elif self.current is not None and self.current[1].get("signalled_at") \
                and (found is None or found[0].key != self.current[0].key):
            cut = self.talks.programmed(self.current[0])   # (w16, Astra on a1c1574b) the talk he started was cut
            if cut is not None and cut.ends_at < self.current[0].ends_at:   # short and is over: so is his visit, there
                self._moved(cut)
        if self.current is not None and found is not None and found[1] == "signal" and not out \
                and found[0].key == self.current[0].key and not self.current[1].get("signalled_at"):
            said = self.talks.signalled[1] if self.talks.signalled else t   # never a moment off the record
            self.current[1]["signalled_at"] = _iso(max(said, self.off_at if self.off_at is not None else said))
            self._save_visit(self.current[0], self.current[1])   # (w16) his START in a talk he was found in already
        if self.current is not None:
            talk, visit = self.current
            room = visit.get("source") == ROOM          # (w22 T1b) the room's talk ends where the room heard it end
            on = found is not None and found[0].key == talk.key and found[1] == ROOM   # the room says it is on
            his = visit.get("source") == "signal" or bool(visit.get("signalled_at"))   # his START named it
            end = self.talks.room_until(talk, _epoch(visit["arrived_at"])) if room \
                else self.talks.room_until(talk, self.talks.room_start()) if on and his else talk.ends_at.timestamp()
            if t >= end:
                closed += self._close(end, "ended")
            elif on and not room and not his:
                # (w22 T1b) the room heard the talk he was found in begin: a visit of its own from there, no card
                there = self.talks.begun(talk.key)
                closed += self._close(min(t, there) if there is not None else t, HEARD)
            elif found is not None and found[0].key != talk.key:
                # he left where the other talk's evidence begins, not when it became enough to move him
                arrived = _epoch(visit["arrived_at"]) or t
                there = self.talks.begun(found[0].key)    # as the talks found it (`SessionTalks._found`)
                left = max(arrived, min(t, there if there is not None else t))
                if found[1] == "signal" and self.off_at is not None:
                    left = max(left, min(t, self.off_at))   # (w16) his START's move, never in a moment off the record
                closed += self._close(left, "switched")
            elif found is None and not away:
                self.unsure_since = self.unsure_since if self.unsure_since is not None else t
                if t - self.unsure_since >= UNSURE_S:
                    closed += self._close(self.unsure_since, "walked")
            elif found is not None:
                self.unsure_since = None
                last = self.talks.last_heard()
                # his last sign of being there: his last line, or the last moment off the record or away
                heard_to = max(_epoch(visit["arrived_at"]) or t, last[0] if last else 0.0, self.out_at or 0.0)
                # (w16) quiet is not leaving a talk he said he is in: that one ends with it, or at his END
                if not out and not away and found[1] != "signal" and t - heard_to >= QUIET_S:
                    closed += self._close(heard_to, "quiet")
        # (w16) his START opens nothing off the record (Astra on 5733b04e): its visit begins when he is back
        if self.current is None and found is not None and not (out and found[1] == "signal") and t < (
                self.talks.room_until(found[0], self.talks.room_start()) if found[1] == ROOM
                else found[0].ends_at.timestamp()):
            self._open(*found)
        return [c for c in closed if self._may_confirm(c, t, out)]

    def leave(self, at: float) -> None:
        """(w16, talk signals) His END at `at` (talk clock): the visit he is in ends then (`signal`), at the next
        tick, with its confirmation as any leaving."""
        self.leaving = at

    def late(self, talk: ftalks.Talk, at: float, out: bool) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """(w16, Astra on 5733b04e) His START for `talk` at `at` (talk clock) reached the server after the talk ended
        (the phone was away): his visit runs from his tap to the talk's end, written now (`source` `signal`, `left`
        `ended`); the lines heard in it join it as they are transcribed (`heard_line`). Nothing off the record, and
        nothing when his records already hold that time: a visit closed after that talk's end, or the visit he is in
        when it began before it. A visit he is in that began later stays as it is, set aside while this one is
        written (Astra on a1c1574b, item 5). The visit to confirm, if any."""
        end = talk.ends_at.timestamp()
        since = max(self.started_at, self.left_at if self.left_at is not None else float("-inf"),
                    self.off_at if self.off_at is not None else float("-inf"))
        aside = (self.current, self.out_since, self.unsure_since)
        here = _epoch(self.current[1].get("arrived_at")) if self.current is not None else None
        if out or max(since, at) >= end or (self.current is not None and (here is None or here < end)):
            return []
        self.current, self.out_since = None, None
        was, self.talks.signalled = self.talks.signalled, (talk, at)
        try:
            self._open(talk, "signal")
            closed = self._close(end, "ended") if self.current is not None else []
        finally:
            self.talks.signalled = was                  # the talk is over: his word holds nothing open now
            if aside[0] is not None:
                self.current, self.out_since, self.unsure_since = aside
        return [c for c in closed if self._may_confirm(c, self.now, out)]

    def left_earlier(self, ref: str, at: float) -> bool:
        """(w16, Astra on 5733b04e) His END for the talk `ref` (its schedule id) at `at` (talk clock) reached the
        server after its visit was closed without it, at the talk's end: that visit ends at his tap (`left` `signal`),
        and this session's lines heard after it leave the record. True when a visit was changed."""
        for k in range(len(self.closed) - 1, -1, -1):
            rid, vid, a, b = self.closed[k]
            record = load(folder(self.home) / f"{rid}.json")
            if record is None or (record.get("talk") or {}).get("schedule_id") != ref:
                continue
            visit = next((v for v in record["visits"] if v.get("id") == vid), None)
            if visit is None or visit.get("left") != "ended" or not a <= at < b:
                return False
            visit.update(left_at=_iso(at), left="signal")
            record["lines"] = [x for x in record["lines"] if x.get("session") != self.sid
                               or (_epoch(x.get("end")) or 0.0) <= at]
            self.closed[k] = (rid, vid, a, at)
            if self.left_at == b:
                self.left_at = at
            self._write(record)
            ftalks.log("attended_left", session=self.sid, record=rid, left="signal", late=True)
            return True
        return False

    def _cut_at(self, rid: str, at: float) -> bool:
        """(w22 T1b) The visit last closed, of record `rid` and not his START's, ends at `at` (`left` `heard`): the room
        heard its talk begin there after it closed. True when it was changed."""
        return self._earlier(at, HEARD, rid, theirs_only=True)

    def _earlier(self, at: float, how: str | None = None, rid: str | None = None, theirs_only: bool = False,
                 keep_his: bool = False, word: ftalks.Heard | None = None) -> bool:
        """(w22 T1b) The visit last closed ends at `at` instead (the room's word, which comes minutes after the moment
        it names, put it there after the visit closed): `left` `how` when given, and this session's lines heard after
        it leave the record. `rid`: only a visit of that record; `theirs_only`: never one his START named, nor one the
        room heard; `keep_his`: never one his START named; `word`: the room's word of no talk, never a visit it did
        not end (`ftalks.word_ends`: Astra on 57ec077c, item 3). True when it was changed."""
        if not self.closed or (rid is not None and self.closed[-1][0] != rid):
            return False
        rid_, vid, a, b = self.closed[-1]
        if not a < at < b:
            return False
        record = load(folder(self.home) / f"{rid_}.json")
        visit = next((v for v in (record or {}).get("visits") or [] if v.get("id") == vid), None)
        his = visit is not None and (visit.get("source") == "signal" or bool(visit.get("signalled_at")))
        talk = _talk((record or {}).get("talk") or {})
        if record is None or visit is None or his and (theirs_only or keep_his) or (
                theirs_only and visit.get("source") == ROOM) or (
                word is not None and talk is not None and not self._word_ends(word, visit, talk)):
            return False
        if how == HEARD and self._unheard(visit, at):
            self._void(record, visit)                   # (w22 T1b) found while the room said no talk: never his
            return True
        visit.update(left_at=_iso(at), **({"left": how} if how else {}))
        record["lines"] = [x for x in record["lines"] if x.get("session") != self.sid
                           or (_epoch(x.get("end")) or 0.0) <= at]
        self.closed[-1] = (rid_, vid, a, at)
        if self.left_at is not None and self.left_at >= b:
            self.left_at = at
        self._write(record)
        ftalks.log("attended_left", session=self.sid, record=rid_, left=visit.get("left"), late=True)
        return True

    def said_before(self, talk: ftalks.Talk) -> float | None:
        """(w16) When he said he was in `talk` (his START, talk clock), from this session's last visit in it when a
        stop closed that visit (`stopped`): a revived session takes his word up again from there."""
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        mine = [v for v in (record or {}).get("visits") or [] if v.get("session") == self.sid]
        return _epoch(mine[-1].get("signalled_at")) if mine and mine[-1].get("left") == "stopped" else None

    def _moved(self, talk: ftalks.Talk) -> None:
        """(w16) The talk of the open visit as the programme has it now (the same start and stage, another end): the
        visit runs to the new end, and the record says it."""
        assert self.current is not None
        self.current = (talk, self.current[1])
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        if record is not None and isinstance(record.get("talk"), dict):
            record["talk"]["ends_at"] = talk.ends_at.isoformat()
            self._write(record)

    def stop(self, at: dt.datetime) -> None:
        """The session stopped: its visit ends now (`stopped`), with no card."""
        self.now = at.timestamp()
        if self.current is not None:
            talk, visit = self.current
            end = self.talks.room_until(talk, _epoch(visit.get("arrived_at"))) if visit.get("source") == ROOM \
                else talk.ends_at.timestamp()               # (w22 T1b) the room's talk, not its slot
            if self.held is not None:                       # and never past the room's word of no talk
                end, self.held = min(end, self.held[0]), None
            self._close(min(at.timestamp(), end), "stopped")

    def kept(self, record_id_: str, verdict: str, at: dt.datetime) -> bool:
        """His answer to a confirmation: keep (true) or not me (false). False when it is not an answer."""
        if verdict not in KEEP:
            return False
        path = folder(self.home) / f"{record_id_}.json"
        record = load(path)
        if record is None:
            return False
        record.update(kept=KEEP[verdict], kept_at=_iso(at.timestamp()), updated_at=_iso(at.timestamp()))
        save(record, self.home)
        return True

    # visits --------------------------------------------------------------------------------------------------------
    def _open(self, talk: ftalks.Talk, source: str) -> None:
        since = max(self.started_at, self.left_at if self.left_at is not None else float("-inf"))
        heard = self.talks.room_start() if source == ROOM else None
        again = False
        if heard is not None and self.left_at is not None and heard < self.left_at:
            # (w22 T1b) from the room's heard start, though the visit left for it ended later (the room's word came
            # after it closed): one of another talk stays as it was; one of this talk, not his START's, ends there
            # (`heard`), and never two visits of one talk at once
            if not self._cut_at(record_id(talk), heard):
                again = bool(self.closed) and self.closed[-1][0] == record_id(talk)
                heard = self.left_at if again else heard
            since = max(self.started_at, min(self.left_at, heard) if self.left_at is not None else heard)
        if again:
            # (Merge's verifier of 14220ae8, item 1) the talk's own visit closed (quiet, a stop) while the room still
            # says it is on: again from the first line heard after it ended, never at once; after its slot, never
            # once quiet closed it (a silent room is not read)
            if self._left_how() == "quiet" and self.now >= talk.ends_at.timestamp():
                return
            first = self.talks.back_at(self.left_at if self.left_at is not None else since)
        else:
            first = self.talks.arrival(talk, source, since)   # by evidence (ftalks.SessionTalks.arrival)
        if first is None:                          # nothing heard yet: no visit before there is a line
            return
        begun = self.talks.begun(talk.key)         # and never before the talks found him there
        first = max(first, begun) if begun is not None else first
        if source == "signal" and self.off_at is not None:   # (w16) nor, by his word alone, in a moment off the record
            first = max(first, self.off_at)
        word = self.talks.room_cut()
        if word is not None and word.kind == "between" and word.start <= self.now and first <= word.start + EDGE_S \
                and any(
                rid == record_id(talk) and left >= word.start - 1.0 for rid, _, _, left in self.closed):
            # (w22 T1b) never a visit the room's word would close at once, of a talk it already closed here: the
            # word ended it (Merge's verifier of 2cb75b3c, item 1: a zero-length visit and a card every tick)
            self.talks.word_ended(talk, word.start)
            return
        path = folder(self.home) / f"{record_id(talk)}.json"
        record = load(path)
        if record is None and path.exists():        # there but unreadable: set aside, never written over
            os.replace(path, path.with_name(f"{path.name}.unreadable-{int(self.now)}"))
            ftalks.log("attended_unreadable", session=self.sid, record=record_id(talk))
        record = record or {
            "version": 1, "id": record_id(talk), "talk": talk_record(talk, self.talks.people), "visits": [],
            "kept": None, "kept_at": None, "card_ids": [], "lines": [], "gaps": [],
            "chatham": False}                       # (w15) explicit: W15 Rules sets it true, never back
        visit = {"id": f"{self.sid}-{len(record['visits']) + 1}", "session": self.sid,
                 "session_started_at": _iso(self.started_at), "arrived_at": _iso(first), "left_at": None,
                 "source": source, "left": None, "off": []}
        if source == "signal":                      # (w16) his START: when he said so (never a moment off the record)
            said = self.talks.signalled[1] if self.talks.signalled else first
            visit["signalled_at"] = _iso(max(said, self.off_at) if self.off_at is not None else said)
        record["visits"].append(visit)
        self._write(record)
        self.current = (talk, visit)
        self.unsure_since = None
        ftalks.log("attended_arrived", session=self.sid, record=record["id"], source=source,
                   late_s=round(first - talk.starts_at.timestamp()))

    def _left_how(self) -> str | None:
        """(w22 T1b) How this session's visit last closed left (`quiet`, `stopped`, ...); None when unknown."""
        if not self.closed:
            return None
        rid, vid, _, _ = self.closed[-1]
        record = load(folder(self.home) / f"{rid}.json")
        visit = next((v for v in (record or {}).get("visits") or [] if v.get("id") == vid), None)
        return str(visit.get("left")) if visit is not None and visit.get("left") else None

    def _close(self, left: float, how: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        assert self.current is not None
        talk, mine = self.current
        self.current, self.unsure_since = None, None
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        if record is None:
            return []
        visit = next((v for v in record["visits"] if v.get("id") == mine.get("id")), None)
        if visit is None:
            return []
        left = max(left, _epoch(visit["arrived_at"]) or left)
        if how == HEARD and self._unheard(visit, left):
            self._void(record, visit)                   # (w22 T1b) dinner before the panel was never the panel
            return []
        visit["off"] = list(mine.get("off") or visit.get("off") or [])
        if self.out_since is not None:              # off the record when he left: that stretch ends with the visit
            visit["off"].append([_iso(self.out_since), _iso(max(left, self.out_since))])
            self.out_since = None
        visit.update(left_at=_iso(left), left=how)
        self.left_at = left
        self.closed.append((record["id"], visit["id"], _epoch(visit["arrived_at"]) or left, left))
        seen = {(x.get("session"), x.get("id")) for x in record["lines"]}
        record["lines"] += [x for x in self.lines(_epoch(visit["arrived_at"]) or left, left)
                            if (x.get("session"), x.get("id")) not in seen]
        record["lines"].sort(key=lambda x: str(x.get("end") or ""))   # in the order heard
        self._write(record)
        ftalks.log("attended_left", session=self.sid, record=record["id"], left=how, lines=len(record["lines"]))
        return [] if how in ("stopped", HEARD) else [(record, visit)]

    def _word_ends(self, word: ftalks.Heard, visit: dict[str, Any], talk: ftalks.Talk) -> bool:
        """(w22 T1b) Whether the room's word of no talk `word` ended this visit of `talk` (`ftalks.word_ends`)."""
        return ftalks.word_ends(word, visit.get("source"), _epoch(visit.get("arrived_at")) or float("-inf"),
                                talk.starts_at.timestamp())

    def _unheard(self, visit: dict[str, Any], left: float) -> bool:
        """(w22 T1b) Whether a visit his day or names found (not his START's) lay wholly in a stretch the room said no
        talk was under way (Merge's verifier of 14220ae8, item 5: the record follows his day there; nothing else
        does)."""
        return visit.get("source") != "signal" and not visit.get("signalled_at") and self.talks.said_none(
            _epoch(visit.get("arrived_at")) or left, left)

    def _void(self, record: dict[str, Any], visit: dict[str, Any]) -> None:
        """(w22 T1b) A visit found while the room said no talk, of a talk the room then heard begin: it was never his
        (dinner before the panel), so it goes with this session's lines in it, and the record is the room's from its
        heard start; a record left with no visit goes too."""
        a, b = _epoch(visit.get("arrived_at")) or 0.0, _epoch(visit.get("left_at")) or self.now
        record["visits"] = [v for v in record["visits"] if v.get("id") != visit.get("id")]
        record["lines"] = [x for x in record.get("lines") or [] if x.get("session") != self.sid
                           or not in_visit(_epoch(x.get("end")) or 0.0, a, b)]
        self.closed = [c for c in self.closed if c[1] != visit.get("id")]
        self.left_at = max((c[3] for c in self.closed), default=None)
        if record["visits"]:
            self._write(record)
        else:
            (folder(self.home) / f"{record['id']}.json").unlink(missing_ok=True)
        ftalks.log("attended_left", session=self.sid, record=record["id"], left="void")

    def _restart(self, at: float) -> None:
        """(w22 T1b) The room's stretch moved him on to the talk of the visit open (a missed introduction), and the
        room has now heard that talk begin at `at`: the visit begins there, and this session's lines before it leave
        the record; they were never the talk (Merge's verifier of 92133374, item 1: the hallway before a late talk on
        its page and in its cards). The record and its cards stay."""
        assert self.current is not None
        talk, mine = self.current
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        visit = next((v for v in (record or {}).get("visits") or [] if v.get("id") == mine.get("id")), None)
        was = _epoch(mine.get("arrived_at")) or at
        mine["arrived_at"] = _iso(at)
        if record is not None and visit is not None:
            visit["arrived_at"] = _iso(at)
            record["lines"] = [x for x in record.get("lines") or [] if x.get("session") != self.sid
                               or not in_visit(_epoch(x.get("end")) or 0.0, was, at)]
            self._write(record)
        ftalks.log("attended_restarted", session=self.sid, record=record_id(talk), late_s=round(at - was))

    def _save_visit(self, talk: ftalks.Talk, mine: dict[str, Any]) -> None:
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        visit = next((v for v in (record or {}).get("visits") or [] if v.get("id") == mine.get("id")), None)
        if record is not None and visit is not None:
            visit["off"] = list(mine.get("off") or [])
            if mine.get("signalled_at"):
                visit["signalled_at"] = mine["signalled_at"]
            self._write(record)

    def _write(self, record: dict[str, Any]) -> None:
        was = record.get("finished") is True
        try:
            self._rules(record)
        except Exception as e:                      # the record is written whatever the rules did
            ftalks.log("attended_rules_error", session=self.sid, record=record.get("id"), error=type(e).__name__)
        summarize(record, self.now)
        if was and all(v.get("left_at") for v in record["visits"]):
            record["finished"] = True               # never unfinished again (no visit opens after a talk's end)
        record["updated_at"] = _iso(self.now)
        save(record, self.home)

    def _rules(self, record: dict[str, Any]) -> bool:
        """(w15) The conference's rules, read by W15 Rules from the sessions of its visits: a speaker's no-AIs gap
        inside the talk is kept as `no_ais` (a gap of its own, why `no_ais`) and nothing heard in it stays (its
        lines and talk cards go); `chatham` is true when a Chatham House span meets the talk, else false. Without that
        module (or when it fails) `chatham` stays as it is (false as made, the Captain's call of Dec 3, 1:36 AM: W15
        Rules sets it true and it never goes back); the record's own `no_ais` still keeps its stretches out. True when
        the record changed."""
        talk = record.get("talk") or {}
        start, end = _epoch(talk.get("starts_at")), _epoch(talk.get("ends_at"))
        if start is None or end is None:
            return False
        start, end = span(record)                   # (w22 T1b) a talk heard past its slot keeps the rules there too
        spans = [(a, b) for a, b in ((_epoch(x), _epoch(y)) for x, y in record.get("no_ais") or [])
                 if a is not None and b is not None]
        chatham = record.get("chatham") is True
        known = ftalks.frules is not None
        lo = min([start] + [a for a in (_epoch(v.get("arrived_at")) for v in record.get("visits") or [])
                            if a is not None])     # an early arrival (a chair's welcome) is the talk's too
        for sid in {str(v.get("session")) for v in record.get("visits") or []} if known else ():
            found = sorted((realm_root("personal", self.home) / "sessions").glob(f"*/{sid}"))
            got = ftalks.session_rules(found[0]) if found else ([], [])
            if got is None:                         # W15 Rules failed: what the record holds stands
                known = False
                continue
            gaps, held = got                        # struck from the talk's start, which may be before it began
            spans += [(max(a, lo), min(b if b is not None else self.now, end)) for a, b in gaps]
            said = ftalks.talk_chatham(found[0], start, end) if found else None   # W15's own call, when there
            chatham = chatham or (said if said is not None else ftalks.overlaps(held, start, end))
        merged: list[tuple[float, float]] = []
        for a, b in sorted(x for x in spans if x[1] > x[0]):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        before = (record.get("no_ais"), record.get("chatham"), len(record.get("lines") or []),
                  len(record.get("talk_cards") or []))
        if merged or "no_ais" in record or known:
            record["no_ais"] = [[_iso(a), _iso(b)] for a, b in merged]
        record["chatham"] = chatham                 # never back to false once true (W15 Rules', the Captain's call)
        if merged:                                  # a line that meets a stretch anywhere goes
            record["lines"] = [x for x in record.get("lines") or [] if not ftalks.overlaps(
                merged, _epoch(x.get("start")) or _epoch(x.get("end")) or 0.0, _epoch(x.get("end")) or 0.0)]
            record["talk_cards"] = [c for c in record.get("talk_cards") or []
                                    if not ftalks.within(merged, _card_time(c))]
        return before != (record.get("no_ais"), record.get("chatham"), len(record.get("lines") or []),
                          len(record.get("talk_cards") or []))

    def rules_now(self) -> None:
        """(w15) A no-AIs leave just made: this session's records (a visit open, or a talk ended within the reach of a
        request) are read against the rules at once, so nothing struck outlives the leave."""
        for r in records(self.home):
            end = _epoch((r.get("talk") or {}).get("ends_at")) or 0.0
            mine = [v for v in r.get("visits") or [] if v.get("session") == self.sid]
            if mine and (any(v.get("left_at") is None for v in mine) or self.now - end <= RULES_REACH_S) \
                    and self._rules(r):
                self._write(r)

    def _may_confirm(self, closed: tuple[dict[str, Any], dict[str, Any]], t: float, out: bool) -> bool:
        if not self.confirm or out:
            return False
        while self.cards and self.cards[0] <= t - 3600.0:
            self.cards.popleft()
        if len(self.cards) >= MAX_CARDS_PER_HOUR:
            ftalks.log("attended_ceiling", session=self.sid, record=closed[0]["id"])
            return False
        self.cards.append(t)
        return True

    def talk_card(self, talk: ftalks.Talk, card: dict[str, Any]) -> None:
        """A talk card shown in a talk he is in, kept on its record (a page may use it)."""
        record = load(folder(self.home) / f"{record_id(talk)}.json")
        if record is None:
            return
        meta = card.get("talk") or {}
        since = self.talks.asked_from.get(talk.key)     # (w22 T1b) where what it read began and ended: a page
        until = self.talks.asked_to.get(talk.key)       # checks both; from his arrival (a line across it, or the
        if since is not None:                           # quiet before a first line, as for the record's lines)
            arrived = next((a for v in record.get("visits") or [] if v.get("session") == self.sid
                            and (a := _epoch(v.get("arrived_at"))) is not None
                            and (_epoch(v.get("left_at")) or float("inf")) >= since), None)
            # (not a card asked before the room heard its talk begin: it read the stretch before that word, keeps
            # where it began, and its page leaves it out; Merge's verifier of edecd034, Astra 3. Not by distance: a
            # card of a talk the room heard begin under his START on the one before reads from that heard start,
            # minutes before his visit to it)
            since = max(since, arrived) if arrived is not None and talk.key not in self.talks.stale else since
        record.setdefault("talk_cards", []).append({"id": card["id"], "at": card.get("emitted_at"),
                                                    "session": self.sid,   # (w22 T1b) its page reads it per session
                                                    **({"heard_from": _iso(since)} if since is not None else {}),
                                                    **({"heard_to": _iso(until)} if until is not None else {}),
                                                    "n": meta.get("n"), "minutes": meta.get("minutes"),
                                                    "question": card.get("question"), "lines": card.get("lines") or []})
        save(record, self.home)

    def carded(self, record: dict[str, Any], card_id: str) -> None:
        """The confirmation's id, kept on its record."""
        record.setdefault("card_ids", []).append(card_id)
        save(record, self.home)


def talk_record(talk: ftalks.Talk, people: fpeople.People | None) -> dict[str, Any]:
    """The talk as a record names it: the programme's words and the people file's names and links."""
    entries = [people.by_slug.get(s) if people is not None and s else None for s, _ in talk.speakers]
    track = next((fpeople.text_field(e, "track") for e in entries if e is not None and fpeople.text_field(e, "track")),
                 "")
    return {**talk.as_dict(), "schedule_id": talk.ref or None, "track": track, "kind": talk.kind,
            "speakers": [{"slug": s, "name": n, "links": fpeople.links(e) if e is not None else []}
                         for (s, n), e in zip(talk.speakers, entries, strict=True)]}


def _talk(d: dict[str, Any]) -> ftalks.Talk | None:
    try:
        return ftalks.Talk(dt.datetime.fromisoformat(d["starts_at"]), dt.datetime.fromisoformat(d["ends_at"]),
                           str(d.get("stage") or ""), str(d.get("title") or ""),
                           tuple((str(s.get("slug") or ""), str(s.get("name") or "")) for s in d.get("speakers") or []),
                           str(d.get("kind") or "talk"), str(d.get("schedule_id") or ""))
    except (KeyError, TypeError, ValueError):
        return None


def _card_time(card: dict[str, Any]) -> float:
    when = ftalks.wall_to_talk(card.get("at"))
    return when.timestamp() if when is not None else 0.0


def card_fields(record: dict[str, Any], visit: dict[str, Any]) -> dict[str, Any]:
    """The confirmation card's fields, without id and emitted_at."""
    return {"kind": KIND, "text": card_text(record, visit),
            "attended": {"id": record["id"], **{k: record["talk"][k] for k in ("key", "title", "stage", "starts_at",
                                                                               "ends_at", "speakers")},
                         **({"speakers": [], "title": "", "chatham": True} if record.get("chatham") is True else {}),
                         "arrived_at": visit["arrived_at"], "left_at": visit["left_at"], "left": visit["left"],
                         "late_min": record["late_min"], "early_min": record["early_min"],
                         "left_early_min": record["left_early_min"], "minutes": record["minutes"],
                         "lines": len(record["lines"])}}


# --- familiar attended ----------------------------------------------------------------------------------------------

def attended_main(args: argparse.Namespace) -> int:
    """`familiar attended`: the talks he attended, one a line (`--json`: the records without their lines); with an id,
    that talk's transcript."""
    if args.id:
        record = load(folder() / f"{args.id}.json")
        if record is None:
            print(f"familiar attended: no record {args.id!r} in {folder()}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(record, ensure_ascii=False, indent=1))
            return 0
        print(f"{record['id']} · {_title(record)}")
        for line in record.get("lines") or []:
            at = _epoch(line.get("start"))
            print(f"[{_hm(at) if at else '?'}] {line.get('text', '')}")
        return 0
    rows = [r for r in records() if args.all or r.get("kept") is not False]
    if args.day:
        rows = [r for r in rows if r["id"].startswith(args.day)]
    if args.json:
        print(json.dumps([{k: v for k, v in r.items() if k != "lines"} for r in rows], ensure_ascii=False, indent=1))
        return 0
    if not rows:
        print("no talks attended" + (f" on {args.day}" if args.day else ""))
        return 0
    for r in rows:
        arrived, left = _epoch(r.get("arrived_at")), _epoch(r.get("left_at"))
        when = f"{_hm(arrived) if arrived else '?'} to {_hm(left) if left else 'now'}"
        notes = [f"{r['late_min']} min late" if r.get("late_min") else "",
                 f"{r['early_min']} min early" if r.get("early_min") else "",
                 f"left {r['left_early_min']} min early" if r.get("left_early_min") else "",
                 {True: "kept", False: "not me"}.get(r.get("kept"), "")]
        print(f"{r['id']}  {_title(r)}  ·  {when}  ·  {len(r.get('lines') or [])} lines"
              + "".join(f"  ·  {n}" for n in notes if n))
    return 0


def _title(record: dict[str, Any]) -> str:
    talk = record.get("talk") or {}
    names = ", ".join(s.get("name") or "" for s in talk.get("speakers") or [] if s.get("name"))
    if record.get("chatham") is True:              # (w15) no name and no title (a title can name someone)
        return " · ".join(x for x in (talk.get("stage") or "", "Chatham House: name no one") if x)
    return " · ".join(x for x in (names, talk.get("title") or "", talk.get("stage") or "") if x)
