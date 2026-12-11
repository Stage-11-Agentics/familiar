"""(w14) The leave-behind: a one-line receipt of the last conversation for Atin's QR contact card (PROTOCOL.md w14).

At the end of a good conversation the phone asks for one line ("HarborCon, Fri 6:40 PM: we talked about X. Atin will
send Y."), Atin reads and edits it, and the phone draws his contact card (a vCard, its note the line) as a QR code.
The server writes the line from the last minutes of the session's transcript, with one model request: the session
agent's canon verbatim as the system prompt (Hearth's `build_request`), the leave frame and the transcript in the user
turn. Each request is a row in `<realm>/leave/requests.jsonl`, never in the session's own `requests.jsonl`. What the
phone showed is a row of the session's `leave.jsonl`, so a promise in it reaches the night's digest.

Rare by construction: one request at a time, at most FAMILIAR_LEAVE_PER_HOUR model calls in any hour, none while the
session is off the record, and FAMILIAR_LEAVE `off` turns it all off.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from familiar import canon as fcanon
from familiar import help as fhelp
from familiar.protocol import EXIT_FAILED, EXIT_OK, REALMS, now_local
from familiar.store import (
    CARDS,
    EVENTS,
    FEEDBACK_ITEMS,
    MARKS,
    TRANSCRIPT,
    Session,
    append_jsonl,
    familiar_home,
    realm_root,
)

LEAVE_JSONL = "leave.jsonl"           # in the session folder: one row per code shown with a line
PENDING = "leave_pending.jsonl"       # (w13 My Card) each card left as it came, then settled: a restart finishes it
VIEWER_PAUSES = "words_viewer_pauses"  # (w16) session.json: the viewers' pauses, [began, ended or null] in wall s
CONFIG = "leave.json"                 # $FAMILIAR_HOME/personal/leave.json: the contact card and the event's label
MODEL = "claude-opus-5-5"
EFFORT = "medium"                      # (Dec 2 bench: tighter lines than low, 5 to 6 s, about $0.01)
FAKE = "fake"
PER_HOUR = 20                         # model calls in any hour, at most
MINUTES = 10                          # the window of transcript read, before its newest line
LEFT_OUT = "afterglow_left_out"   # (w14, as server.LEFT_OUT) session.json: ids of lines a label claimed
GIVEN_BACK = "given_back"         # (w14, as server.GIVEN_BACK) session.json: ids of lines "My day." gave back
MINUTES_MAX = 30
DEADLINE_S = 30.0                     # a reply not ready by then is `late`
MIN_WORDS = 15                        # fewer heard words in the window: nothing to write about, no model call
TYPED_AFTER_S = 5.0                   # (w13 My Card) typed lines kept past the newest line chosen for a card left
FRESH_S = 180.0                       # live, the newest heard line is older than this: no goodbye is happening now
HEAR_S = 5.0                          # live, the wait for the words still being transcribed at the request
BODY_WORDS = 40                       # a longer body is cut to its whole sentences that fit
MAX_OUTPUT_TOKENS = 4000
REASONS = ("nothing_heard", "no_conversation", "off_record", "late", "error")

FRAME = """<familiar_leave>
Atin is saying goodbye to someone he has just been talking with{where}. He is about to show them a QR code: his
contact card. Its note holds one line you write now, and their phone keeps it with his name, so that weeks from now
they remember who he was and what passed between them. Atin reads your line first and may edit it.

Below is what Familiar's microphone heard from {since} up to {end}, when he asked for this line: speech-to-text,
so words are misheard, and it does not say who is speaking (Atin is one of the voices). Times are
local.{people}{typed}{hint}

First find the conversation: the most recent stretch of Atin talking with one person or a few. Leave out a talk from a
stage, a passing hello, and earlier conversations with other people.

Then write the line's body. It follows "{head}: " and is read by them, about the two of them:
- Open with "we talked about", then the thing they will recognise as theirs: the idea they were most alive about, or
  the point where the conversation caught, in their own concrete words (a named project, a claim, a question, a book,
  a place). Never a category ("AI", "the future", "your work").
- Then each promise made aloud, as its own short sentence: "{first} will send <what>." when {first} offered to send,
  share or introduce something; "You'll send <what>." when they did. Only promises actually made; when you cannot
  tell who made one, say it plainly ("We'll swap <what>.") or leave it out.
- At most 30 words in all. Plain and warm: no flattery, no exclamation mark, no emoji, no quotation marks around it.
- Only what was said aloud in this conversation: nothing you know of {first} beyond it, nothing from your memory,
  nothing private about anyone, nothing said about someone absent that they would not want on another person's phone.
- Spell a name or a term that speech-to-text clearly misheard as it was surely meant; otherwise keep their words.

Reply with one JSON object and nothing else:
{{"with": "<their name as said, or empty>", "began": "<HH:MM:SS of its first line>", "body": "<the body>"}}
When there is no conversation to write about (only a talk, or nothing {first} took part in), reply
{{"with": "", "began": "", "body": ""}}.
</familiar_leave>"""


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "event": f"leave.{event}", **fields}), file=sys.stderr, flush=True)


# --- settings ------------------------------------------------------------------------------------------------------

def on() -> bool:
    """FAMILIAR_LEAVE: anything but `off` (case aside) leaves the leave-behind on."""
    return (os.environ.get("FAMILIAR_LEAVE") or "").strip().lower() != "off"


def per_hour() -> int:
    raw = (os.environ.get("FAMILIAR_LEAVE_PER_HOUR") or "").strip()
    try:
        value = int(raw) if raw else PER_HOUR
    except ValueError:
        raise ValueError(f"FAMILIAR_LEAVE_PER_HOUR must be a whole number: {raw!r}") from None
    if not 0 <= value <= 600:
        raise ValueError(f"FAMILIAR_LEAVE_PER_HOUR must be 0 to 600: {raw!r}")
    return value


def model_config() -> fcanon.ListenerConfig:
    """FAMILIAR_LEAVE_MODEL (default Claude Opus 5.5; `fake` writes from the transcript with no model) at
    FAMILIAR_LEAVE_EFFORT (default medium)."""
    from hearth import config as hconfig
    from hearth import stones

    name = (os.environ.get("FAMILIAR_LEAVE_MODEL") or MODEL).strip()
    effort = (os.environ.get("FAMILIAR_LEAVE_EFFORT") or EFFORT).strip()
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_LEAVE_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    model = FAKE if name.lower() == FAKE else stones.resolve(name)
    return fcanon.ListenerConfig(model=model, effort=effort, max_output_tokens=MAX_OUTPUT_TOKENS)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [" ".join(v.split()) for v in value if isinstance(v, str) and v.strip()]


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def config_path(home: Path | None = None) -> Path:
    return (home or familiar_home()) / "personal" / CONFIG


def event_label(config: dict[str, Any] | None = None) -> str:
    """The head's label: the file's `event`, else FAMILIAR_EVENT less a leading "the "; empty when neither."""
    label = _text((config or {}).get("event"))
    if label:
        return label
    where = fcanon.event()
    return where[4:] if where.lower().startswith("the ") else where


def load_config(home: Path | None = None) -> dict[str, Any]:
    """The leave file, read at each use; {} when it is missing or unreadable."""
    try:
        data = json.loads(config_path(home).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


LINK = re.compile(r"^(https?|sgnl)://", re.IGNORECASE)


def signal(value: Any) -> tuple[str, str]:
    """(w13) The file's `signal` (a username, a signal.me link, or both as a list) as (username, link): the first item
    that is a link is the link, the first that is not is the username, less a leading `@`. Empty when not set."""
    username = link = ""
    for item in _strings(value):
        if LINK.match(item):
            link = link or item.replace(" ", "")
        elif not username:
            username = item.lstrip("@").strip()
    return username, link


def contact(config: dict[str, Any]) -> dict[str, Any] | None:
    """The contact card as the phone draws it, every field present; None when there is no name."""
    raw = config.get("contact")
    if not isinstance(raw, dict):
        return None
    name = _text(raw.get("name"))
    if not name:
        return None
    first, _, last = name.rpartition(" ") if " " in name else (name, "", "")
    username, link = signal(raw.get("signal"))
    return {"name": name, "first": _text(raw.get("first")) or first, "last": _text(raw.get("last")) or last,
            "org": _text(raw.get("org")), "title": _text(raw.get("title")), "phones": _strings(raw.get("phones")),
            "emails": _strings(raw.get("emails")), "urls": _strings(raw.get("urls")), "signal": username,
            "signal_link": link}


def first_name(config: dict[str, Any]) -> str:
    card = contact(config)
    return card["first"] if card else "Atin"


# --- the window ----------------------------------------------------------------------------------------------------

def _rows(path: Path) -> list[dict[str, Any]]:
    """A session file's rows; a line still being written (or broken) is skipped."""
    out = []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _when(value: Any) -> dt.datetime | None:
    try:
        at = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return at if at.tzinfo is not None else None


@dataclass
class Window:
    lines: list[tuple[dt.datetime, str]]                  # final transcript lines, oldest first
    people: list[tuple[dt.datetime, str, str, str]]       # (at, name, heard, one_line) of person cards
    typed: list[tuple[dt.datetime, str]]                  # what Atin typed on the record
    minutes: int
    start: dt.datetime | None = None                      # where it begins: `minutes` back, or the last `ai_in`
    until: dt.datetime | None = None                      # where it ends: the request (live), else the newest line

    @property
    def words(self) -> int:
        return sum(len(text.split()) for _, text in self.lines)

    @property
    def end(self) -> dt.datetime | None:
        return self.lines[-1][0] if self.lines else None


def off_spans(events: list[dict[str, Any]]) -> list[tuple[dt.datetime, dt.datetime | None]]:
    """Each off-the-record span of the session, from its `ai_out` to the next `ai_in` (None while still out)."""
    spans: list[tuple[dt.datetime, dt.datetime | None]] = []
    for e in events:
        at = _when(e.get("at"))
        if at is None:
            continue
        if e.get("kind") == "ai_out" and (not spans or spans[-1][1] is not None):
            spans.append((at, None))
        elif e.get("kind") == "ai_in" and spans and spans[-1][1] is None:
            spans[-1] = (spans[-1][0], at)
    return spans


def off_now(session: Session) -> bool:
    """Whether the session's last `ai_out`/`ai_in` left it off the record (live or ended so)."""
    spans = off_spans(_rows(session.path / EVENTS))
    return bool(spans) and spans[-1][1] is None


def app_lines(session: Session, rows: list[dict[str, Any]], events: list[dict[str, Any]]) -> set[str]:
    """(w12) The ids of the lines that were his words to the app, never the room's: those W12 Help's desk takes as
    his, replayed over the lines heard on the session's clock (the stored audio plus the seconds off the record
    before it), so a line a label claims later ("How do I end a session?" before "App question.", "The photo never
    loaded." before "That's a feedback item.") is his too; and every line a feedback item or a mark kept. (w14) Never
    a line "My day." took and gave back (session.json `given_back`), unless a label claimed it after."""
    rate = float(session.meta.get("sample_rate") or 16000)
    offs, out_at = [], None
    for e in events:                                      # (audio before it, seconds out), as server.record_clock
        if e.get("kind") == "ai_out" and out_at is None:
            n = e.get("samples")
            out_at = (n / rate if isinstance(n, int) and not isinstance(n, bool) else None, _when(e.get("at")))
        elif e.get("kind") == "ai_in" and out_at is not None:
            began, ended = out_at[1], _when(e.get("at"))
            gone = (ended - began).total_seconds() if began is not None and ended is not None else 0.0
            offs.append((out_at[0] if out_at[0] is not None else (offs[-1][0] if offs else 0.0), max(0.0, gone)))
            out_at = None
    desk, mine = fhelp.Desk(), set()
    heard = [r for r in rows if r.get("final", True) and _text(r.get("text")) and r.get("id") is not None
             and isinstance(r.get("audio_end"), (int, float)) and not isinstance(r.get("audio_end"), bool)]
    for r in sorted(heard, key=lambda r: float(r["audio_end"])):
        audio = float(r["audio_end"])
        said = audio + sum(gone for before, gone in offs if before <= audio)
        desk.heard(_text(r.get("text")), str(r["id"]), str(r.get("emitted_at") or ""), said, said, audio)
    desk.close()
    mine |= {str(x["id"]) for x in desk.history if x.get("mine") and x.get("id") is not None}
    typed = fhelp.Desk()                                  # typed lines: a typed label claims only typed lines, on
    for e in events:                                      # the clock they were typed by (a desk of their own)
        when, text = _when(e.get("at")), _text(e.get("text"))
        if e.get("kind") == "say" and when is not None and text and e.get("id") is not None:
            typed.typed(text, str(e["id"]), str(e.get("at")), when.timestamp(), when.timestamp())
    typed.close()
    mine |= {str(x["id"]) for x in typed.history if x.get("mine") and x.get("id") is not None}
    mine |= {str(i) for i in session.meta.get(LEFT_OUT) or []}   # (w14) a label's claims, kept in session.json
    mine -= {str(i) for i in session.meta.get(GIVEN_BACK) or []}   # (w14) "My day." gave them back: the room's,
    for row in _rows(session.path / FEEDBACK_ITEMS):                 # but never a line his own record kept
        mine |= {str(x["id"]) for x in row.get("lines") or [] if isinstance(x, dict) and x.get("id") is not None}
    for row in _rows(session.path / MARKS):
        line = row.get("line")
        if isinstance(line, dict) and line.get("id") is not None:
            mine.add(str(line["id"]))
    return mine


def window(session: Session, minutes: int = MINUTES, now: dt.datetime | None = None,
           mine: set[str] | frozenset[str] = frozenset(),
           given_back: set[str] | frozenset[str] = frozenset(), through: float | None = None) -> Window:
    """What the line is written from: the session's final transcript lines, person cards and typed lines in the
    `minutes` up to `now` (the request, on a live session), else up to its newest line (a session that ended).

    *(w13 My Card)* `through`, a place in the stored audio (seconds: where the phone's audio stood when he left his
    card), picks the lines by where they were said, not when they were transcribed: each begun before it and ending
    within `minutes` of it, so a card left offline and sent later reads the conversation of its own moment however
    late its audio came. Nothing heard for FRESH_S of audio before it: no goodbye was happening (no lines). People are
    those whose cards followed a chosen line (a person card follows the line that named it at once: the newest line
    transcribed before it is its own), never someone met after the card however soon their line was read; typed lines
    are those of the wall-clock span the chosen lines were transcribed in, to TYPED_AFTER_S past the newest.

    It never reaches back past the last return to the record: a pause ends a conversation, so the one before it is
    never offered as the one he is leaving (Fable, Dec 3: Priya before the pause, Jun after it). Nothing said or
    typed off the record is in it, and (w12) nothing he said or typed to the app (`app_lines`, and `mine`: the ids the
    live session's own desk took as his), except the lines W14 Day gave back to the room (`given_back`)."""
    events = _rows(session.path / EVENTS)
    spans = off_spans(events)
    back_in = max((b for _, b in spans if b is not None), default=None)
    # Words said before the last pause can be transcribed after it (the speech engine drains them on the shared MLX
    # thread while `ai_in` is already written): by their place in the stored audio, nothing of which is stored while
    # off, they are before the pause, whenever they were emitted.
    rate = session.meta.get("sample_rate") or 16000
    out_at = None
    for e in events:
        n = e.get("samples")
        if e.get("kind") == "ai_out" and isinstance(n, int) and not isinstance(n, bool) \
                and (through is None or n / rate <= through):   # (w13 My Card) the last pause before the card
            out_at = n / rate

    def on_record(at: dt.datetime) -> bool:
        return not any(a <= at and (b is None or at <= b) for a, b in spans)

    def seconds(value: Any) -> float | None:
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    rows = _rows(session.path / TRANSCRIPT)
    his = (app_lines(session, rows, events) | set(mine)) - set(given_back)
    lines, heard_to = [], None
    owners: list[tuple[dt.datetime, bool]] = []           # (w13 My Card) each line as transcribed, and if chosen
    for row in rows:
        emitted = _when(row.get("emitted_at"))
        if emitted is not None and row.get("final", True):
            owners.append((emitted, False))
        if str(row.get("id")) in his or fhelp.read(_text(row.get("text"))).mine:
            continue                                      # (w12) his words to the app, never the room's
        at, text, said = emitted, _text(row.get("text")), seconds(row.get("audio_end"))
        before_pause = out_at is not None and said is not None and said <= out_at
        if at is None or not text or not row.get("final", True) or not on_record(at) or before_pause:
            continue
        if through is not None:                           # (w13 My Card) by where it was said
            began = seconds(row.get("audio_start"))
            if began is None or said is None or began >= through or said < through - minutes * 60:
                continue
            heard_to = said if heard_to is None else max(heard_to, said)
            owners[-1] = (at, True)
        lines.append((at, text))
    lines.sort(key=lambda x: x[0])
    if through is not None and (heard_to is None or through - heard_to > FRESH_S):
        return Window([], [], [], minutes)                # nothing said lately before the card: no goodbye
    if through is not None:
        now = None                                        # the span its lines were transcribed in, below
    until = now if now is not None else (lines[-1][0] if lines else None)
    if until is None:
        return Window([], [], [], minutes)
    start = until - dt.timedelta(minutes=minutes)
    if through is not None:
        start = lines[0][0]
    if back_in is not None and back_in > start:
        start = back_in

    upper = now if through is None else until + dt.timedelta(seconds=TYPED_AFTER_S)

    def inside(at: dt.datetime | None) -> bool:
        return at is not None and start <= at and (upper is None or at <= upper)

    owners.sort(key=lambda x: x[0])
    times = [t for t, _ in owners]

    def followed_a_chosen_line(at: dt.datetime) -> bool:   # (w13 My Card) the newest line transcribed before it
        i = bisect.bisect_right(times, at) - 1
        return i >= 0 and owners[i][1]

    lines = [x for x in lines if (through is not None or inside(x[0])) and x[0] <= until]
    people = []
    for row in _rows(session.path / CARDS):
        at, person = _when(row.get("emitted_at")), row.get("person")
        if through is not None and (at is None or not followed_a_chosen_line(at)):
            continue
        if row.get("kind") == "person" and inside(at) and isinstance(person, dict):
            name = _text(person.get("name"))
            if name:
                people.append((at, name, _text(row.get("heard")), _text(person.get("one_line"))))
    typed = []
    for row in events:
        at, text = _when(row.get("at")), _text(row.get("text"))
        if row.get("to") or str(row.get("id")) in his or fhelp.read(text, typed=True).mine:
            continue                                      # (w12) typed to the app, never what he typed to the room
        if row.get("kind") == "say" and inside(at) and text and on_record(at):
            typed.append((at, text))
    return Window(lines, people, typed, minutes, start, until)


def clock(at: dt.datetime) -> str:
    """`Fri 6:40 PM`, on the time's own clock."""
    return f"{at.strftime('%a')} {at.hour % 12 or 12}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"


def head(at: dt.datetime, label: str, tz: ZoneInfo | None = None) -> str:
    """`HarborCon, Fri 6:40 PM`, on `tz`'s clock (the phone's), else the time's own; the time alone without a label."""
    at = at.astimezone(tz) if tz is not None else at
    return f"{label}, {clock(at)}" if label else clock(at)


def zone(name: Any) -> ZoneInfo | None:
    """An IANA zone name (`America/Los_Angeles`) as a zone; None for anything else."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+)*", name or ""):
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def hms(at: dt.datetime) -> str:
    return at.strftime("%H:%M:%S")


def user_turn(win: Window, head_text: str, first: str, where: str, with_hint: str = "") -> str:
    people = ""
    if win.people:
        rows = [f"- {name}, {heard or 'named'} at {hms(at)}" + (f": {line}" if line else "")
                for at, name, heard, line in win.people]
        people = ("\n\nFamiliar recognised these people by name in that time (a help with spelling; they may or may "
                  "not be who " + first + " talked with):\n" + "\n".join(rows))
    typed = ""
    if win.typed:
        typed = (f"\n\n{first} typed to you in that time:\n"
                 + "\n".join(f"[{hms(at)}] {text}" for at, text in win.typed))
    hint = (f"\n\n{first} opened this from {with_hint}'s card: they are most likely saying goodbye to {with_hint}."
            if with_hint else "")
    frame = FRAME.format(where=f" at {where}" if where else "", since=hms(win.start) if win.start else "the start",
                         end=hms(win.until) if win.until else "now", people=people, typed=typed, hint=hint,
                         head=head_text, first=first)
    heard = "\n".join(f"[{hms(at)}] {text}" for at, text in win.lines)
    return f"{frame}\n\n<heard>\n{heard}\n</heard>"


# --- the reply -----------------------------------------------------------------------------------------------------

def read_reply(text: str) -> dict[str, str] | None:
    """The JSON object in the reply that has a `body` string (the last with a body that is not empty, else the first),
    its fields as strings; None when there is none."""
    raw, found = text or "", []
    for brace in re.finditer(r"\{", raw):
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw, brace.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("body"), str):
            found.append({k: _text(obj.get(k)) for k in ("with", "began", "body")})
    full = [f for f in found if f["body"]]
    return full[-1] if full else (found[0] if found else None)


SENTENCE_END = re.compile(r"(?<=[.!?…])[\"'”’)]*\s+")
# Words whose stop is not a sentence's end ("Dr. Okafor"), and a single letter (an initial, "J. Smith").
ABBREVIATIONS = {"dr", "mr", "mrs", "ms", "prof", "st", "mt", "jr", "sr", "vs", "etc", "e.g", "i.e", "no", "fig",
                 "approx", "inc", "ltd", "co", "dept", "univ"}
QUOTES = {'"': '"', "“": "”", "'": "'", "‘": "’"}


def sentences(body: str) -> list[str]:
    """The body's sentences: a stop, then a space, except after an abbreviation or an initial."""
    out, begin = [], 0
    for m in SENTENCE_END.finditer(body):
        word = body[begin:m.start()].split()[-1:] or [""]
        stem = word[0].rstrip(".!?…\"'”’)").lstrip("(\"“'‘").lower()
        if body[m.start() - 1:m.start()] == "." and (stem in ABBREVIATIONS or (len(stem) == 1 and stem.isalpha())):
            continue
        out.append(body[begin:m.start()].strip())
        begin = m.end()
    out.append(body[begin:].strip())
    return [x for x in out if x]


def tidy(body: str, *heads: str) -> str:
    """The body as the line carries it: one line, without a head repeated (only the `heads` given: the one the model
    was shown and the one the line takes; a time said in the conversation stays) or quotes around it, cut to its whole
    sentences within BODY_WORDS (else its first words and an ellipsis)."""
    body, before = " ".join((body or "").split()), None
    while body != before:
        before = body
        for lead in (x for h in heads if h for x in (h + ":", h)):
            if body.lower().startswith(lead.lower()):
                body = body[len(lead):].strip()
        close = QUOTES.get(body[:1])
        if close and len(body) >= 2 and body.endswith(close) and close not in body[1:-1] and body[0] not in body[1:-1]:
            body = body[1:-1].strip()
    if len(body.split()) <= BODY_WORDS:
        return body
    kept: list[str] = []
    for sentence in sentences(body):
        if len(" ".join(kept + [sentence]).split()) > BODY_WORDS:
            break
        kept.append(sentence)
    return " ".join(kept) if kept else " ".join(body.split()[:BODY_WORDS - 1]) + "…"


def began_at(win: Window, began: str) -> dt.datetime | None:
    """The line the model named as the conversation's first (by its HH:MM:SS); of lines sharing that second, the
    earliest."""
    m = re.search(r"\d{1,2}:\d{2}:\d{2}", began or "")
    stamp = m.group(0).zfill(8) if m else ""
    for at, _ in win.lines:
        if hms(at) == stamp:
            return at
    return None


def fake_body(win: Window) -> str:
    """`FAMILIAR_LEAVE_MODEL=fake`: no model, a line from the newest heard line's first 8 words."""
    words = win.lines[-1][1].split()[:8] if win.lines else []
    return ("we talked about " + " ".join(words).rstrip(".,;:!?…") + ".") if words else ""


# --- the desk ------------------------------------------------------------------------------------------------------

class Busy(Exception):
    pass


class Ceiling(Exception):
    def __init__(self, retry_after: float):
        super().__init__(f"at most {per_hour()} an hour")
        self.retry_after = retry_after


class Desk:
    """Writes leave lines: one at a time, at most `per_hour()` model calls in any hour. Thread-safe; `compose` blocks
    (run it off the event loop)."""

    def __init__(self, *, fake: bool = False, backend: Any = None):
        self.fake = fake
        self.backend = backend
        self.lock = threading.Lock()
        self.busy = False
        self.calls: collections.deque[float] = collections.deque()

    def _backend(self, model: str) -> Any:
        if self.backend is None or getattr(self.backend, "model", None) != model:
            from familiar.listener import LiveBackend, load_key
            from hearth import client as hclient

            self.backend = LiveBackend(hclient.make_client(load_key()), model)
        return self.backend

    def _take(self) -> None:
        with self.lock:
            if self.busy:
                raise Busy()
            self.busy = True

    def _release(self) -> None:
        with self.lock:
            self.busy = False

    def _count(self) -> None:
        """Counts one model call against the ceiling, or raises Ceiling."""
        limit, now = per_hour(), time.monotonic()
        with self.lock:
            while self.calls and now - self.calls[0] >= 3600:
                self.calls.popleft()
            if len(self.calls) >= limit:
                raise Ceiling(round(3600 - (now - self.calls[0]), 1) if self.calls else 3600.0)
            self.calls.append(now)

    def compose(self, session: Session, *, with_hint: str = "", minutes: int = MINUTES,
                off_record: bool | None = None, tz: ZoneInfo | None = None, now: dt.datetime | None = None,
                out: threading.Event | None = None, mine: frozenset[str] = frozenset(),
                given_back: frozenset[str] = frozenset(), through: float | None = None) -> dict[str, Any]:
        """One leave line for the session (the `POST /leave` answer), its head on `tz`'s clock. `off_record` None reads
        it from the session's events (a session that ended off the record is off). *(w13 My Card)* `through`: the card
        left at that place in the stored audio (`window`), `now` the time he left it, for the head alone.

        A live session passes `now`, the request's time: the window ends there, nothing heard for FRESH_S before it
        means no goodbye is happening (no model call), and the head is on that clock until the conversation's first
        line names it. It passes `out`, its own off-the-record flag, checked before the call, by the call's backoff
        and before the answer: once set, no request starts and no body is returned. Raises Busy or Ceiling."""
        self._take()
        try:
            off = off_now(session) if off_record is None else off_record
            return self._compose(session, with_hint=with_hint, minutes=minutes, off_record=off, tz=tz, now=now,
                                 out=out, mine=mine, given_back=given_back, through=through)
        finally:
            self._release()

    def _call(self, backend: Any, request: dict[str, Any], out: threading.Event | None) -> Any:
        """The model call, its retry backoff waiting on the session's own flag (as the listener's waits on it)."""
        if out is None or not isinstance(getattr(backend, "out", None), threading.Event):
            return backend.call(request, within=DEADLINE_S)
        saved, backend.out = backend.out, out             # one call at a time (`_take`): the swap is the desk's own
        try:
            return backend.call(request, within=DEADLINE_S)
        finally:
            backend.out = saved

    def _compose(self, session: Session, *, with_hint: str, minutes: int, off_record: bool, tz: ZoneInfo | None,
                 now: dt.datetime | None, out: threading.Event | None,
                 mine: frozenset[str] = frozenset(), given_back: frozenset[str] = frozenset(),
                 through: float | None = None) -> dict[str, Any]:
        config = load_config()
        label, first = event_label(config), first_name(config)
        win = window(session, minutes, now, mine, given_back, through)
        end = now or win.end or dt.datetime.now().astimezone()   # nothing in the window: the request's clock

        def gone() -> bool:
            return out is not None and out.is_set()

        answer: dict[str, Any] = {"session_id": session.session_id, "head": head(end, label, tz), "body": "",
                                  "line": "", "with": with_hint, "began_at": end.isoformat(timespec="milliseconds"),
                                  "at": now_local(), "model": None, "usd": 0.0, "latency_s": 0.0, "reason": None}

        def done(reason: str | None = None) -> dict[str, Any]:
            if reason == "off_record":
                answer["body"], answer["with"] = "", ""       # nothing of the conversation leaves off the record
            answer["reason"] = None if answer["body"] else (reason or "no_conversation")
            answer["line"] = f"{answer['head']}: {answer['body']}" if answer["body"] else f"{answer['head']}: "
            log("composed", session_id=session.session_id, reason=answer["reason"], model=answer["model"],
                usd=answer["usd"], latency_s=answer["latency_s"], words=len(answer["body"].split()))
            return answer

        if off_record or gone():
            return done("off_record")
        if win.words < MIN_WORDS:
            return done("nothing_heard")
        if through is None and now is not None and win.end is not None and (now - win.end).total_seconds() > FRESH_S:
            return done("nothing_heard")                  # heard long ago: not the goodbye happening now
        cfg = model_config()
        answer["model"] = cfg.model
        if cfg.model == FAKE or self.fake:
            answer["model"] = FAKE
            answer["body"] = fake_body(win)
            return done()
        try:
            canon = fcanon.load(fcanon.resolve_canon(session.realm, agent=session.meta.get("agent") or "gregorovich"))
            backend = self._backend(cfg.model)
        except Exception as e:  # noqa: BLE001 - no canon, no key: the phone is told, the server goes on
            log("failed", session_id=session.session_id, error=f"{type(e).__name__}: {e}")
            return done("error")
        given = answer["head"]                            # the head the model is shown, stripped if it echoes it
        content = user_turn(win, given, first, fcanon.event(), with_hint)
        request = fcanon.build(canon, [{"role": "user", "content": content}], cfg)
        if gone():
            return done("off_record")
        self._count()                                     # only a call that can be made counts
        t0 = time.monotonic()
        try:
            reply = self._call(backend, request, out)
        except Exception as e:  # noqa: BLE001 - the call itself failed: the phone is told, the server goes on
            log("failed", session_id=session.session_id, error=f"{type(e).__name__}: {e}")
            return done("error")
        answer["latency_s"] = round(time.monotonic() - t0, 2)
        from familiar.digest import request_row
        from familiar.listener import est_usd

        row = request_row(cfg.model, reply.usage or {}, fcanon.system_sha256(canon))
        row.update(trigger="leave", session_id=session.session_id, latency_s=answer["latency_s"], ok=reply.ok,
                   reason=None if reply.ok else reply.reason)
        answer["usd"] = round(est_usd(cfg.model, reply.usage or {}), 6)
        try:
            folder = realm_root(session.realm) / "leave"
            folder.mkdir(parents=True, exist_ok=True)
            append_jsonl(folder / "requests.jsonl", row)
        except OSError as e:
            log("row_unwritten", error=str(e))
        if gone() or (not reply.ok and reply.reason == "ai_out"):
            return done("off_record")                     # off the record while it was written: nothing returned
        if not reply.ok:
            return done("late" if reply.reason == "late" else "error")
        parsed = read_reply(reply.text)
        if parsed is None:
            return done("no_conversation")
        began = began_at(win, parsed["began"])
        if began is not None:
            answer["head"] = head(began, label, tz)
            answer["began_at"] = began.isoformat(timespec="milliseconds")
        answer["with"] = with_hint or parsed["with"]          # the card he opened it from names them as written
        answer["body"] = tidy(parsed["body"], given, answer["head"])
        return done()


SHOWN_LOCK = threading.Lock()                     # a revision's check and its write are one step


def _rev(row: dict[str, Any]) -> int:
    rev = row.get("rev")
    return rev if isinstance(rev, int) and not isinstance(rev, bool) else 0


def record_shown(session: Session, line: str, composed: str = "", with_: str = "", ref: str = "",
                 rev: int = 0, at: dt.datetime | None = None) -> tuple[str, dict[str, Any] | None]:
    """A code shown with a line: one row of the session's `leave.jsonl`, as (`kept`, the row). Rows with one `ref` (one
    opening of the phone's sheet) are one card left, and its showings are numbered (`rev`): one older than a showing
    already kept is refused (`stale`, None: a retry that lost its race), one already kept is not written again
    (`duplicate`, that row). A row without a ref stands alone."""
    if ref and rev < 1:
        raise ValueError("a showing with a ref is numbered from 1")
    with SHOWN_LOCK:
        if ref:
            same = [r for r in _rows(session.path / LEAVE_JSONL) if r.get("ref") == ref]
            if any(_rev(r) > rev for r in same):
                return "stale", None
            twin = next((r for r in same if _rev(r) == rev), None)
            if twin is not None:
                return "duplicate", twin
        when_ = at.isoformat(timespec="milliseconds") if at is not None else now_local()   # (w13 My Card) when left
        row = {"at": when_, "line": line, "composed": composed, "edited": bool(composed) and line != composed,
               "with": with_, "ref": ref, "rev": rev}
        session.append(LEAVE_JSONL, row)
        return "kept", row


def when(value: Any) -> dt.datetime | None:
    """(w13 My Card) An ISO 8601 time with its offset, else None."""
    return _when(value) if isinstance(value, str) else None


def kept_refs(session: Session) -> set[str]:
    """(w13 My Card) The refs of the cards left kept in the session."""
    return {str(r["ref"]) for r in _rows(session.path / LEAVE_JSONL) if r.get("ref")}


def note_pending(session: Session, ref: str, at: dt.datetime, with_hint: str, tz: ZoneInfo | None,
                 place: int) -> None:
    """(w13 My Card) A card left, kept the moment it comes, before its line is written: a server stopped before the
    line is kept (a restart or a deploy in the seconds after End) writes it when it starts (`pending`)."""
    session.append(PENDING, {"ref": ref, "at": at.isoformat(timespec="milliseconds"), "with": with_hint,
                             "tz": tz.key if tz is not None else "", "place": place, "received_at": now_local()})


def settle_pending(session: Session, ref: str, reason: str) -> None:
    """(w13 My Card) A card left that keeps nothing (`reason`, `off_record`): never written by a restart."""
    session.append(PENDING, {"ref": ref, "settled": reason, "at": now_local()})


def pending(session: Session) -> dict[str, dict[str, Any]]:
    """(w13 My Card) The cards left the session has noted and not settled, by ref (the first note of each, its place
    the earliest): neither kept in `leave.jsonl` nor settled as keeping nothing."""
    done = kept_refs(session)
    out: dict[str, dict[str, Any]] = {}
    for row in _rows(session.path / PENDING):
        ref = row.get("ref")
        if not isinstance(ref, str):
            continue
        if row.get("settled"):
            done.add(ref)
        elif ref not in out:
            out[ref] = row
    return {ref: row for ref, row in out.items() if ref not in done}


def place_noted(session: Session, ref: str) -> int | None:
    """(w13 My Card) The place first noted for a card left (samples), across restarts; None when never noted."""
    for row in _rows(session.path / PENDING):
        n = row.get("place")
        if row.get("ref") == ref and isinstance(n, int) and not isinstance(n, bool) and n >= 0:
            return n
    return None


def last_paused(session: Session) -> dt.datetime | None:
    """The latest `ai_out` the server took for this session (None: none): one read of events.jsonl."""
    return max((when for row in _rows(session.path / EVENTS)
                if row.get("kind") == "ai_out" and (when := _when(row.get("at"))) is not None), default=None)


def paused_since_noted(session: Session, ref: str,
                       latest: Callable[[], dt.datetime | None] | None = None) -> bool:
    """(w13 My Card; the verifier of 27b9af89, d4) The server took an `ai_out` at or after it noted this card, both on
    its own clock: off the record since the card came, as the live rule has it (`Live.went_out`), read across a
    restart that stopped its line before it was settled. His own pause sent offline ahead of the card reached the
    server before it, so it never counts here. *(The verifier of 1957be52)* `latest` gives `last_paused` from a
    caller that keeps it (a live session reads events.jsonl once, not at each resend); asked only for a card noted
    and not settled."""
    noted = next((_when(row.get("received_at")) for row in _rows(session.path / PENDING)
                  if row.get("ref") == ref and not row.get("settled")), None)
    if noted is None:
        return False
    took = latest() if latest is not None else last_paused(session)
    return took is not None and took >= noted


def paused_after(session: Session, at: dt.datetime) -> bool:
    """(w13 My Card) A viewer took him off the record while the card was on its way: a pause of W16's
    `words_viewer_pauses` (wall seconds) still open, or over at or after `at` (begun after he left it, or open when he
    did: the verifier of d645f6ad, 7). The card keeps nothing, however late it reached the server (the phone,
    offline, learns of that pause only when it comes back, even one already over). His own pauses are the phone's to
    judge (it drops a card left before one and sends one left inside one behind it): the server dates them by their
    arrival, after a card left offline, so they are not read here."""
    when = round(at.timestamp() * 1000)               # `at` is to the millisecond: one ended within it is over
    for span in session.meta.get(VIEWER_PAUSES) or []:
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            continue
        ended = span[1]
        if ended is None or (isinstance(ended, (int, float)) and not isinstance(ended, bool)
                             and int(ended * 1000) > when):
            return True
    return False


def unwritten(home: Path | None = None) -> list[tuple[Session, dict[str, dict[str, Any]]]]:
    """(w13 My Card) Every ended session (stopped) with cards left still to write, as the server finds them when it
    starts. A session still open is its phone's: it sends its cards again on its next link."""
    found = []
    for realm in REALMS:
        for path in sorted((realm_root(realm, home) / "sessions").glob(f"*/*/{PENDING}")):
            try:                                          # (the verifier of d645f6ad, 6) one session's files, alone
                session = Session.open(path.parent)
                if not isinstance(session.meta, dict) or session.meta.get("stopped_at") is None:
                    continue
                cards = pending(session)
            except Exception:  # noqa: BLE001 - a broken session is passed over; the others are still found
                continue
            if cards:
                found.append((session, cards))
    return found


CLOCK_END = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2}:\d{2} [AP]M")


def body(line: str) -> str:
    """(w13 My Card) What a kept line says after its head (`HarborCon, Fri 6:40 PM: <this>`); empty for the head alone
    (a card left with nothing heard, offline or past the ceiling). A line with no head is all body."""
    text = " ".join(str(line or "").split())
    found = CLOCK_END.search(text)
    if found is None:
        return text
    return text[found.end():].lstrip(" :").strip()


def shown_line(line: str) -> str:
    """(w13 My Card) A line as a code holds it, as the phone made it before My Card: one line, trimmed, less a colon
    left at its end (a head with nothing after it)."""
    text = " ".join(line.split())
    return text[:-1].rstrip() if text.endswith(":") else text


def shown(session_dir: Path) -> list[dict[str, Any]]:
    """The cards left in a session: its `leave.jsonl` rows, of each `ref` the newest showing (`rev`; the first row of
    it), a row without one standing alone, in the order they were first shown."""
    rows = _rows(session_dir / LEAVE_JSONL)
    best: dict[str, int] = {}
    first: dict[str, int] = {}
    for i, row in enumerate(rows):
        key = row.get("ref") or f"#{i}"
        first.setdefault(key, i)
        if key not in best or _rev(row) > _rev(rows[best[key]]):
            best[key] = i
    return [rows[best[k]] for k in sorted(best, key=lambda k: first[k])]


def find_session(session_id: str, live: list[str] | None = None) -> Session | None:
    """The session named, or for `latest` the newest of `live` (the server's open sessions), else the newest on disk."""
    if session_id not in ("", "latest"):
        return Session.find(session_id)
    for sid in sorted(live or [], reverse=True):
        found = Session.find(sid)
        if found is not None:
            return found
    return Session.latest()


# --- the CLI -------------------------------------------------------------------------------------------------------

def leave_main(args: argparse.Namespace) -> int:
    """`familiar leave [--session ID|latest] [--with NAME] [--minutes N]`: the line the phone would be offered, as one
    JSON line (the `POST /leave` answer)."""
    if not on():
        print("familiar leave: FAMILIAR_LEAVE is off", file=sys.stderr)
        return EXIT_FAILED
    session = find_session(args.session)
    if session is None or session.realm not in REALMS:
        print(f"familiar leave: no session {args.session!r}", file=sys.stderr)
        return EXIT_FAILED
    tz = zone(args.tz) if getattr(args, "tz", None) else None
    if getattr(args, "tz", None) and tz is None:                # as the server does: the line's own clock
        print(f"familiar leave: no time zone {args.tz!r}; the head is on the line's own clock", file=sys.stderr)
    try:
        answer = Desk().compose(session, with_hint=args.with_ or "", minutes=args.minutes, tz=tz)
    except (Ceiling, ValueError) as e:
        print(f"familiar leave: {e}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(answer, ensure_ascii=False))
    return EXIT_OK
