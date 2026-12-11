"""(w22 H) HIGHLIGHT: one press keeps "what caught my eye" (Atin's day-one notes, Dec 4).

The phone sends `highlight` {id, at, sample, via} behind the audio recorded before the tap. The server keeps the last
HIGHLIGHT_S of the conversation back from the tap, widened back to the start of the line that was under way then,
plus the line under way at the tap; it waits for that line from Atlas's speech-to-text to arrive final (`CUT_S`), at
most WAIT_S. A quiet `mark` card confirms the press at once; the stretch is kept as one
marks.jsonl row (`source` `tap`); and the deeper look writes one card about it, threaded under the `mark` card by the
press's id, whatever his `deep` dial says.

Off the record a press keeps nothing: no row, no look, and once he is back on the record its card says so.

This module holds the rules (the message, the span, the row and the card texts). The server runs a press
(`server.Live.highlight`), and the deeper look reads it (`listener.Engine.highlight`, `deep.State.highlight_turn`).
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from familiar.protocol import HIGHLIGHT_S, start_id_valid

# (the Captain, Sat Dec 5) The span is read once the line under way at the tap has arrived final: a final line that
# ends past the tap (the newest the transcriber has sent; it sends them in order). With no voice at the tap none may
# come: then once the audio transcribed is CUT_S past the tap, which the speech-to-text always cuts within
# (`stt.MAX_CHUNK_S`, 12 s, plus a second), so any line under way then has arrived. At most WAIT_S either way, counted
# from when the transcriber reaches the tap (Merge's verifier, Sat Dec 5): a phone sending its backlog after a time
# offline sends the press before Atlas has transcribed up to it. At most CATCH_S from the press in all.
CUT_S = 13.0
WAIT_S = 20.0
CATCH_S = 600.0
VIAS = ("phone", "shortcut")   # the in-app key; the Action button or Siri (H3)
SOURCE = "tap"         # a marks.jsonl row's `source` for a press ("typed" and "spoken" are a "mark that")
# session.json: the presses made off the record, [{id, at}] (kept nothing; their cards wait for the record), so a
# revived session knows them and still owes their cards (the verifier of 162abeca)
OFF_KEY = "highlights_off"
# A highlight look begins whatever his `deep` dial, gap or the hour's ceiling say, until the looks of the last hour
# cost this many times the ceiling (a key stuck down, a runaway shortcut): then a press keeps its row and its card only.
CEILING_TIMES = 2.0


@dataclass(frozen=True)
class Press:
    """One press as the phone sent it: its id ("h…"), the tap's time by the phone's clock (None when it sent none we
    can read), the audio sample its recording stood at then (None when it sent none), and how it came."""

    id: str
    at: dt.datetime | None
    sample: int | None
    via: str


def read(msg: dict[str, Any]) -> Press | None:
    """A `highlight` message's press, or None when it is not one: `id` 1 to 64 of A-Z, a-z, 0-9, _ and -; `at` (ISO
    8601 with its offset), `sample` (a whole number of samples, 0 or more) and `via` (`phone` or `shortcut`; `phone`
    when omitted) each optional. An `at` that cannot be read, or that lies more than a minute ahead, is dropped (the
    server's clock stands in), never refused."""
    hid, at, sample, via = msg.get("id"), msg.get("at"), msg.get("sample"), msg.get("via", "phone")
    if not start_id_valid(hid) or via not in VIAS:
        return None
    if sample is not None:                        # a JSON number: 1440000 or 1440000.0
        if not isinstance(sample, (int, float)) or isinstance(sample, bool) or not 0 <= sample < 2 ** 53:
            return None
        sample = int(sample)
    if at is not None and not isinstance(at, str):
        return None
    return Press(hid, _tap_time(at), sample, via)


ID_WORDS = "an id (1 to 64 of A-Z, a-z, 0-9, _ and -), an optional at (ISO 8601 with its offset), sample (a number " \
           "of samples, 0 or more) and via (phone or shortcut)"


def _tap_time(value: str | None) -> dt.datetime | None:
    if not value or len(value) > 64:
        return None
    try:
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if when.tzinfo is None or when > dt.datetime.now().astimezone() + dt.timedelta(seconds=60):
        return None
    return when


@dataclass(frozen=True)
class Span:
    """What a press keeps: the final lines (as the transcript has them, oldest first), and where the stretch begins
    and ends, in stored audio seconds (`start`, `end`: what the deeper look reads) and as seconds from the tap on the
    session's clock (`back`, 0 or more; `ahead`, 0 or more), from which its times are told."""

    lines: tuple[dict[str, Any], ...]
    start: float
    end: float
    back: float
    ahead: float


def span(lines: list[dict[str, Any]], tap: float, clock: Callable[[float], float],
         keep: float = HIGHLIGHT_S) -> Span:
    """The stretch a press at `tap` (stored audio seconds) keeps, from `lines` (final transcript lines, each with
    `audio_start` and `audio_end`): every line that ends after `keep` seconds before the tap and began by the tap. So
    the line under way `keep` seconds back is kept whole, and so is the line under way at the tap. `clock` turns
    stored audio seconds into seconds on the session's clock (the time off the record before them added): the minute
    back is the session's, never only the audio's."""
    tap_s = clock(tap)
    since = tap_s - keep
    kept = []
    for line in lines:
        start, end = float(line.get("audio_start") or 0.0), float(line.get("audio_end") or 0.0)
        if clock(end) > since and start <= tap:
            kept.append(line)
    kept.sort(key=lambda x: float(x.get("audio_start") or 0.0))
    if not kept:
        return Span((), tap, tap, keep, 0.0)
    first = float(kept[0].get("audio_start") or 0.0)
    last = max(float(x.get("audio_end") or 0.0) for x in kept)
    back = max(keep, tap_s - clock(first))
    ahead = max(0.0, clock(last) - tap_s)
    return Span(tuple(kept), min(first, tap), max(last, tap), back, ahead)


def times(at: dt.datetime, s: Span) -> dict[str, str]:
    """A span's `{from, to}`, as local ISO 8601 times, told from the tap's `at`."""
    return {"from": _iso(at - dt.timedelta(seconds=s.back)), "to": _iso(at + dt.timedelta(seconds=s.ahead))}


def nominal(at: dt.datetime) -> dict[str, str]:
    """The `span` of the confirmation card, sent at once: the minute back from the tap."""
    return {"from": _iso(at - dt.timedelta(seconds=HIGHLIGHT_S)), "to": _iso(at)}


def _iso(when: dt.datetime) -> str:
    return when.astimezone().isoformat(timespec="milliseconds")


def row(press: Press, at: dt.datetime, said: float, audio: float, s: Span) -> dict[str, Any]:
    """A marks.jsonl row for a press (PROTOCOL.md, w22 H): `at` (the tap, the phone's clock), `said` (seconds on the
    session's clock), `audio` (its place in the stored audio), `source` `tap`, `via`, `highlight` (the press's id),
    `span` {from, to}, and `lines`, the final lines it keeps. `text` is empty (no words of his go with a press), and
    `line` is null (no line of his said it), so a "mark that" reader skips what it does not know."""
    return {"at": _iso(at), "said": round(said, 3), "audio": round(audio, 3), "source": SOURCE, "via": press.via,
            "highlight": press.id, "span": times(at, s), "text": "", "line": None, "before": [],
            "lines": [{"id": x.get("id"), "at": x.get("emitted_at"), "text": x.get("text"),
                       "audio_start": x.get("audio_start"), "audio_end": x.get("audio_end")} for x in s.lines]}


def clock_text(at: dt.datetime) -> str:
    return f"{at.astimezone():%I:%M %p}".lstrip("0")


def kept_text(at: dt.datetime) -> str:
    """The confirmation card: quiet, the time of the tap, and what it keeps."""
    return f"Highlighted {clock_text(at)} · the last minute"


def refused_text(at: dt.datetime) -> str:
    """The card of a press made off the record, shown once he is back on it."""
    return f"Highlight at {clock_text(at)} not kept: you were off the record."


@dataclass(frozen=True)
class OffRecord:
    """A press made off the record: nothing kept, and its card waits for the record (the server's `app_held`)."""

    id: str
    at: dt.datetime


def offs(meta: dict[str, Any]) -> dict[str, dt.datetime]:
    """The presses made off the record that session.json holds (`OFF_KEY`), by id; any entry not whole is passed by."""
    found: dict[str, dt.datetime] = {}
    for x in meta.get(OFF_KEY) or []:
        if not isinstance(x, dict) or not start_id_valid(x.get("id")) or not isinstance(x.get("at"), str):
            continue
        try:
            at = dt.datetime.fromisoformat(x["at"])
        except ValueError:
            continue
        if at.tzinfo is not None:
            found[x["id"]] = at
    return found


@dataclass(frozen=True)
class Look:
    """What the deeper look is asked about: the press's id and its stretch in stored audio seconds (the look reads its
    own lines there, as it holds them: a claim or a Chatham House span already taken out)."""

    id: str
    start: float
    end: float
