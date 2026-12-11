"""The conversation digest (w18): who Atin talked with, what about, and every follow-up, written down as he goes.

Atin, after an evening session: "Part of the value here is I'm realizing it's really on the conversation side, and
helping me remember who I meet, and what we talk about, and follow-up items."

When a session ends (his End, or sealed: not one the server closed and will reopen) and every FAMILIAR_DIGEST_EVERY
minutes of wall time while it is open (90 by default), one request (FAMILIAR_DIGEST_MODEL, Claude Opus 5.5) reads what
was heard since the session's last digest and writes the conversations in order: each one's span, the people in it
(the names heard, matched to the people file here, `unsure` when the name was only guessed or matched loosely), what
it was about, and every follow-up either way (who owes what to whom). Kept in the session folder: `digest.jsonl`, a
row per digest (and a row per card the phone took), and `digest.md`, every digest of the session to read.

On the phone it is one card of kind `remember` with the whole digest behind MORE: MORE is written from the digest's
rows as they read at the tap (`more_now`), so it answers at once and no model is asked. The card shows in the newest
live session of the realm once it is on the record with its phone attached (an interval's mostly in its own session,
an End's at the next Start), and only within SHOW_WITHIN of its writing. It counts as shown once the phone reports it
`rendered` (as a night card does); until then it is sent again, under the same id. A rating on it never reaches the
room's listener.

Off the live loop: the server's digest clock (`DigestClock`) looks every TICK seconds, makes one request at a time on
a daemon thread, and never touches a stop: an End is read from the session's files once it has ended, so nothing of a
stop, End or finalize waits for it. No request is made while a session of the realm is off the record. Nothing said
off the record or in a no-AIs gap was ever stored; his words to the app, the agent's cards and his typed lines to the
agent are left out (`digest.session_entries`). An interval reads only lines whose audio is HOLD_S behind the newest
audio heard, so a label that claims a line for the app (said after it, transcribed late after a dropout) is in before
the line is read. A failed request is logged and tried again after RETRY, at most ATTEMPTS times at one cursor; every
attempt's request is a row of requests.jsonl; nothing else waits for it.

What a digest wrote is read back through `views`: each digest's conversations against the session as it reads now, so
a line that his words to the app claimed after the digest read it (`read`, the lines it read, against the lines read
now) takes out what may rest on it, and a line under the Chatham House rule names no one. MORE, the next request's
`<earlier>` (times and people only, never what a conversation was about), `digest.md`, `familiar promises` and
`familiar met` all read the views; the rows as written stay as they are.

(w22 P2) What he reads on the phone writes names as the people file has them (`shown_as`, else `name`) and never says
"unsure": a person only guessed at is not named there, a loose match shows no more of a name than was heard
(`phone_name`), and a follow-up whose quote was not found is a "possible" one. digest.md and the rows keep what was
unsure. A talk's speaker is named, anywhere, only when a line introducing them was heard (`introduces`). Each press of
HIGHLIGHT in a digest's stretch (marks.jsonl, `source` `tap`) is one line of it, read from the marks as they are now.

The follow-ups reach `familiar promises` (`source` `digest`, so `familiar promises --drafts` writes each a draft that
stays a draft email on his word), but for one a ledger row or a card he left, heard inside that
follow-up's conversation, holds already (`heard_in`, `cover`: the same side owes the same person), listed under that row
as also heard and never drafted, so drafts stay the ledger's first; and the people named reach `familiar met` (`source`
`digest`): both
read the digest rows (`promise_rows`, `met_rows`). Nothing is written into the ledger's own files, so the live
listener, person cards and promise cards are as they were.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import fcntl
import functools
import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from familiar import canon as fcanon
from familiar import digest as fdigest
from familiar import help as fhelp
from familiar import ledger as fledger
from familiar import people as fpeople
from familiar import strike as fstrike
from familiar.protocol import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, REALMS, message, now_local
from familiar.store import MARKS, REQUESTS, append_jsonl, read_jsonl

ENV, EVERY_ENV, MODEL_ENV, EFFORT_ENV, DEADLINE_ENV = (
    "FAMILIAR_DIGEST", "FAMILIAR_DIGEST_EVERY", "FAMILIAR_DIGEST_MODEL", "FAMILIAR_DIGEST_EFFORT",
    "FAMILIAR_DIGEST_DEADLINE")
ON, OFF = ("on", "1", "yes", "true"), ("off", "0", "no", "false", "")
FAKE = "fake"
FILE, MD = "digest.jsonl", "digest.md"
KIND = "remember"                 # the card's kind: one the phone knows, with MORE
CARD_KEY = fdigest.DIGEST_CARD    # what the card carries beside its text: {session_id, n, reason, from, to, ...}
TRIGGER = "digest"                # requests.jsonl `trigger` and `step`
INTERVAL, END, HAND = "interval", "end", "hand"   # why a digest was written: the clock, the session's end, by hand
EVERY_MIN = 90.0
MODEL, EFFORT = "claude-opus-5-5", "medium"
DEADLINE_S = 300.0                # seconds a request may take: it is off the live loop, and a long one is fine
MAX_OUTPUT = 16000                # tokens of reply, thinking included
TICK = 15.0                       # seconds between the clock's looks
SETTLE = 5.0                      # seconds a session is on the record with its phone before a digest's card shows
RETRY = 300.0                     # seconds after a failed write before it is tried again
ATTEMPTS = 3                      # failed writes at one cursor before it is given up (a row says so); an interval
                                  # given up is tried once more at the next interval, then moved past
END_WITHIN = 3 * 3600.0           # an ended session is digested only this soon after its end (a restart catches up)
SHOW_WITHIN = 24 * 3600.0         # a digest's card is offered only this soon after it was written; then files only
MIN_WORDS = 40                    # fewer words heard since the last digest: no request
LAG = 180.0                       # an interval reads only lines this old by the wall clock, and
HOLD_S = fhelp.BEFORE_S + fhelp.CATCH_UP_S   # only lines whose audio is this far behind the newest audio heard: a
                                  # label claims a line for the app up to BEFORE_S after it on the said clock, and is
                                  # transcribed by CATCH_UP_S more audio, however late its audio arrives (a dropout)
LOCK_WAIT_S = 30.0                # seconds a writer waits for digest.jsonl's lock before it fails
LOOKBACK_DAYS = 1                 # the day folders read besides today's: a session started yesterday may end today
BUDGET_CHARS = 400_000            # the lines in a request, thinned evenly past it (about 110k tokens)
EVENING_HOUR = 18                 # a span that ended at or after this hour the day before is "last night"
DAY_STARTS_HOUR = 4               # a time before this hour belongs to the evening before; a lead needs this long a gap
DAY_SHIFT = dt.timedelta(hours=DAY_STARTS_HOUR)
CARD_WORDS = 40                  # a card's text is under this many words
QUOTE_WORDS = 40
COVER_WORDS = 4                   # a quote this many words long or more, held in the ledger's, is the same words
COVER_SLACK_S = 120.0             # a ledger row this near a conversation's span (and nearer no other) was heard in it
DRAIN_S = 2.0                     # seconds a stop waits for a card's `shown` row still waiting on the lock
NAME_WORDS = 4
OWNERS = ("atin", "them", "both", "other")
KINDS = ("conversation", "talk")
TAP = "tap"                       # (w22) a marks.jsonl row's `source` for a press of HIGHLIGHT
HIGHLIGHT_WORDS = 16              # the words a highlight's line quotes: the last heard by the tap's stretch
SOMEONE = "someone"               # (w22) what the phone writes for a name no one said


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "component": "conversations", "event": event, **fields},
                     ensure_ascii=False), file=sys.stderr, flush=True)


# --- settings --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Settings:
    every_s: float = EVERY_MIN * 60
    model: str = MODEL
    effort: str = EFFORT
    deadline: float = DEADLINE_S


def enabled() -> bool:
    """FAMILIAR_DIGEST: `on` (or `1`, `yes`, `true`); unset or `off` is off. Raises ValueError on anything else."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in ON:
        return True
    if raw in OFF:
        return False
    raise ValueError(f"{ENV} must be on or off: {raw!r}")


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number: {raw!r}") from None
    if not low < value <= high:
        raise ValueError(f"{name} must be above {low:g} and at most {high:g}: {raw!r}")
    return value


def settings(listener_mode: str | None = "live") -> Settings:
    """FAMILIAR_DIGEST_* (each optional). The model is `fake` (no network) unless the listener is live. Raises
    ValueError on a bad value, so `serve` refuses to start."""
    effort = (os.environ.get(EFFORT_ENV) or EFFORT).strip()
    from hearth import config as hconfig
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"{EFFORT_ENV} must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    model = (os.environ.get(MODEL_ENV) or (MODEL if listener_mode == "live" else FAKE)).strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]*", model):
        raise ValueError(f"{MODEL_ENV} must be a model id or `fake`: {model!r}")
    return Settings(every_s=_number(EVERY_ENV, EVERY_MIN, 0, 1440) * 60, model=model, effort=effort,
                    deadline=_number(DEADLINE_ENV, DEADLINE_S, 0, 1800))


# --- reading a session ------------------------------------------------------------------------------------------

def _when(ts: Any) -> dt.datetime | None:
    try:
        when = dt.datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return when if when.tzinfo is not None else when.astimezone()


def _after(at: str, since: str | None, upto: str | None) -> bool:
    when = _when(at)
    if when is None:
        return False
    lo, hi = _when(since) if since else None, _when(upto) if upto else None
    return (lo is None or when > lo) and (hi is None or when <= hi)


@dataclass
class Window:
    """What a digest reads: a session's lines heard after `since` (exclusive) through `upto`."""

    folder: Path
    meta: dict[str, Any]
    since: str | None
    upto: str | None                        # None: nothing could be read yet (an interval's held lines)
    entries: list[tuple[str, str, str]]     # (at, text, what) as `digest.session_entries` gives them
    gone: frozenset[str] = frozenset()      # read again for a digest kept: the lines it read not read now (his since)
    then: frozenset[str] = frozenset()      # read again for a digest kept: the lines it read

    @property
    def lines(self) -> list[tuple[str, str]]:
        return [(at, text) for at, text, what in self.entries if what == fdigest.LINE]

    @property
    def read(self) -> list[str]:
        """The `emitted_at` of each line read: kept with the digest, so what his words to the app claim later is
        known (`views`)."""
        return [at for at, _, what in self.entries if what == fdigest.LINE]

    @property
    def words(self) -> int:
        return sum(len(_said(text).split()) for _, text in self.lines)

    @functools.cached_property
    def heard(self) -> str:
        """Every word heard in the window, normalized, between spaces: what a quote is looked for in."""
        texts = [_said(text) for at, text, what in self.entries if what in (fdigest.LINE, fdigest.LEFT)]
        return f" {fledger.norm(' '.join(texts))} "

    @functools.cached_property
    def open_heard(self) -> str:
        """As `heard`, without the lines heard under the Chatham House rule: where a name may be taken from."""
        texts = [_said(text) for at, text, what in self.entries
                 if what in (fdigest.LINE, fdigest.LEFT) and not _chatham(text)]
        return f" {fledger.norm(' '.join(texts))} "

    @functools.cached_property
    def has_chatham(self) -> bool:
        return any(what == fdigest.LINE and _chatham(text) for _, text, what in self.entries)


STAMP = re.compile(r"^\[(\d\d:\d\d:\d\d)\]\s*")
CHATHAM = "[chatham] "            # after the stamp, on a line heard under the Chatham House rule (the frame's mark)


def _said(text: str) -> str:
    """A rendered line's words: its stamp and mark gone."""
    return STAMP.sub("", text).removeprefix(CHATHAM)


def _chatham(text: str) -> bool:
    return STAMP.sub("", text).startswith(CHATHAM)


def chatham_at(folder: Path) -> set[str] | None:
    """The `emitted_at` of each transcript line heard under the Chatham House rule, read as `digest.told` reads it
    (`attended.nameless`, the capture clock, an offline start); None when that cannot be known, and then every line
    is read as under it: no one is named (it fails closed, as `told` does)."""
    from familiar import attended as fattended
    from familiar import capture as fcapture
    from familiar import talks as ftalks
    try:
        spans = fattended.nameless(folder)
        if spans is None:
            return None
        if not spans:
            return set()
        capture = fcapture.CaptureClock.of_session(folder)
        if capture is None:
            return None
        early = ftalks.began_early(json.loads((folder / "session.json").read_text()))
        rows = read_jsonl(folder / "transcript.jsonl")
        return {str(r.get("emitted_at")) for r in rows if ftalks.heard_in(spans, r, capture, early)}
    except Exception as e:  # noqa: BLE001 - whatever failed, no one is named
        log("chatham_unknown", session=folder.name, error=type(e).__name__)
        return None


# What a digest reads: the room's lines, what he left on a card, and the record's own marks; never the agent's cards
# or his typed lines to the agent, which are not conversation.
READ = (fdigest.LINE, fdigest.LEFT, fdigest.GAP, fdigest.EVENT)


@dataclass
class Heard:
    """A session as the digest reads it, read once: every entry it may read (`digest.session_entries`, a line heard
    under the Chatham House rule marked), and the audio each line ends at."""

    folder: Path
    meta: dict[str, Any]
    entries: list[tuple[str, str, str]]
    audio: dict[str, float]                 # a line's `emitted_at` -> its `audio_end`
    newest: float | None                    # the newest audio any line was heard to

    def window(self, since: str | None, upto: str, hold: float | None = None,
               read: list[str] | None = None) -> Window:
        """The entries after `since` through `upto`. `hold` (an interval's): only up to the first line whose audio is
        not `hold` seconds behind the newest audio heard, and `upto` then the last entry read (the rest are the next
        digest's). `read` (a digest kept): the lines it read, so `gone` holds those not read now."""
        kept = [e for e in self.entries if e[2] in READ and _after(e[0], since, upto)]
        if hold is not None and self.newest is not None:
            limit = self.newest - hold
            for i, (at, _, what) in enumerate(kept):
                end = self.audio.get(at)
                if what == fdigest.LINE and end is not None and end > limit:
                    kept = kept[:i]
                    upto = kept[-1][0] if kept else since   # type: ignore[assignment]
                    break
        if read is None:
            return Window(self.folder, self.meta, since, upto, kept)
        now = {at for at, _, what in kept if what == fdigest.LINE}
        then = frozenset(str(x) for x in read)
        return Window(self.folder, self.meta, since, upto, kept, then - now, then)


def read_heard(folder: Path) -> Heard:
    """The session as the digest reads it. A live session's files grow as they are read: a row torn mid-write is read
    again a moment later."""
    meta = json.loads((folder / "session.json").read_text())
    for attempt in range(3):
        try:
            entries = fdigest.session_entries(folder)
            transcript = read_jsonl(folder / "transcript.jsonl")
            break
        except ValueError:
            if attempt == 2:
                raise
            time.sleep(0.2)
    chat = chatham_at(folder)
    for _ in range(2):                                    # a torn row of a live session's events: read again
        if chat is not None:
            break
        time.sleep(0.2)
        chat = chatham_at(folder)
    marked = []
    for at, text, what in entries:
        if what == fdigest.LINE and (chat is None or at in chat):
            stamp = STAMP.match(text)
            text = (stamp.group(0) if stamp else "") + CHATHAM + _said(text)
        marked.append((at, text, what))
    audio: dict[str, float] = {}
    for r in transcript:
        end = r.get("audio_end")
        if isinstance(end, (int, float)) and not isinstance(end, bool):
            key = str(r.get("emitted_at") or "")
            audio[key] = max(float(end), audio.get(key, float(end)))
    return Heard(folder, meta, marked, audio, max(audio.values(), default=None))


def read_window(folder: Path, since: str | None, upto: str, hold: float | None = None) -> Window:
    """The session's entries after `since` through `upto` (`Heard.window`)."""
    return read_heard(folder).window(since, upto, hold)


def rows(folder: Path) -> list[dict[str, Any]]:
    """The session's digest.jsonl as written, read leniently (a torn row is skipped)."""
    return _lenient(folder / FILE)


def _lenient(path: Path) -> list[dict[str, Any]]:
    out = []
    try:
        text = path.read_text()
    except OSError:
        return []
    for line in text.splitlines():
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
    return out


def digests(folder: Path) -> list[dict[str, Any]]:
    return [r for r in rows(folder) if r.get("row") == "digest"]


def last_upto(folder: Path) -> str | None:
    """Through when the session's digests have read: the latest `upto` of any digest row, else None (its start). It
    never moves back: a digest that read less and was kept after another (`familiar conversations --write` beside the
    clock) leaves it where it was."""
    best: tuple[dt.datetime, str] | None = None
    for r in digests(folder):
        when = _when(r.get("upto")) if r.get("upto") else None
        if when is not None and (best is None or when > best[0]):
            best = (when, str(r["upto"]))
    return best[1] if best else None


def highlights_of(heard: Heard, since: str | None, upto: str | None) -> list[dict[str, Any]]:
    """(w22 P2) The presses of HIGHLIGHT tapped after `since` through `upto`, oldest first, each `{at, id, words}`:
    `words`, the last HIGHLIGHT_WORDS of the lines it kept that are read now (never one that is his words to the app,
    and never one under the Chatham House rule), or "" when none is."""
    if upto is None:
        return []
    standing = {at: text for at, text, what in heard.entries if what == fdigest.LINE}
    out: dict[str, dict[str, Any]] = {}
    for r in _lenient(heard.folder / MARKS):
        at = str(r.get("at") or "")
        if r.get("source") != TAP or not _after(at, since, upto):
            continue
        said: list[str] = []
        for line in r.get("lines") or []:
            entry = standing.get(str(line.get("at"))) if isinstance(line, dict) else None
            if entry is None or _chatham(entry):
                continue
            raw = " ".join(str(line.get("text") or "").split())
            said += (raw if raw and raw in _said(entry) else _said(entry)).split()
        words = " ".join(said[-HIGHLIGHT_WORDS:])
        if len(said) > HIGHLIGHT_WORDS:
            words = "…" + words
        hid = str(r.get("highlight") or at)
        out[hid] = {"at": at, "id": hid, "words": words}
    return sorted(out.values(), key=lambda h: _when(h["at"]) or dt.datetime.min.replace(tzinfo=dt.timezone.utc))


# --- the request -----------------------------------------------------------------------------------------------

FRAME = """<familiar_conversations>
Below is what Familiar's microphone heard on Atin{where} from {start} to {end}, local time. It is speech-to-text: it
has errors, garbles names, and runs separate conversations together. A line may begin with who its voice was taken
for (`Atin:`, a person who gave their name, or `Speaker 2:`); that is a machine's guess from the sound, least sure on
short lines, and a line with no name could be anyone's. Atin wears the microphone, so his own words are among the
lines. A line "(Atin left his card with ...)" is the note on a contact card he gave someone. A line "(ai_out)" or
"(left: ...)" is a stretch nothing was recorded in: say nothing about it.

Write the conversations in order, so that tomorrow Atin remembers who he met, what they talked about and what he
owes or is owed. A conversation is one stretch of talk among the same people; a new one begins when the people or
the subject clearly change, or after a long quiet. A talk or panel heard from the audience is one entry of kind
"talk". Leave out stretches with nothing worth keeping (directions, a device's own voice, a few lines of small talk)
unless someone is named in them.

For each conversation:
- "from", "to": the times of its first and last lines, copied from their [HH:MM:SS] stamps.
- "people": everyone in it other than Atin, each {{"name": the name as heard, "said": true when the name was said
  aloud in these lines (by them or to them), false when you infer who it was from what they said, "listed": the name
  as the people list below writes it when the person is likely someone on it, else ""}}. Never invent a name; anyone
  never named and not inferable is left out and counted in "unnamed".
- For a talk, "people" holds its speakers only, each with "intro": the exact words, copied from one line, at most 25,
  that introduced them as its speaker (a chair or host introducing them, or their own opening "I'm <name>"), else "".
  Someone called on, thanked, addressed or asking a question is not a speaker, even when named: leave them out of
  "people", and never call them the speaker in "about".
- In "about" and "what", write a name only as far as it was said in these lines (a first name heard alone stays a
  first name; someone you only infer is "someone"), spelled as the people list below writes it.
- "unnamed": how many others took part whose names were never heard.
- "about": what it was about, in one or two plain sentences, in the room's own words where you can.
- "follow_ups": every promise, offer, ask or plan to meet again, either way, each {{"owner": "atin" (Atin owes it,
  offered it, or was asked for it), "them" (the other person owes it to Atin), "both" (a plan they share, such as
  drinks), or "other" (between two others); "person": the other party's name as heard, or "" when never named;
  "what": the owner's action, with whom it is for, as a short phrase with no subject ("send Wren the paper on agent
  memory", "introduce Atin to her cofounder"); "quote": the words that say it, copied exactly from one line, at most
  25 words}}.
Use only what was heard: never invent a person, a follow-up or a quote. A line marked [chatham] was said under the
Chatham House rule: keep what was said, and name no one from it.
Reply with one JSON object and nothing else:
{{"conversations": [{{"kind": "conversation", "from": "HH:MM:SS", "to": "HH:MM:SS", "people": [{{"name": "...",
"said": true, "listed": "", "intro": ""}}], "unnamed": 0, "about": "...", "follow_ups": [{{"owner": "atin",
"person": "...", "what": "...", "quote": "..."}}]}}]}}
When nothing here was a conversation, reply {{"conversations": []}}.
</familiar_conversations>"""

ROSTER_WORDS = 18


def listed_form(name: str, shown: str) -> str:
    """(w22 P2) A file person's name as the request writes it, for the model to copy into its prose: their `shown_as`
    when it is the same name written differently (case, accents, punctuation), else `name`, which a reply is matched
    by."""
    shown = " ".join(shown.split())
    return shown if shown and fledger.folded(shown) == fledger.folded(name) else name


def roster(people: fpeople.People | None) -> str:
    """The people list in the request: the event's speakers and organisers with a short line each, then the attendees
    by name alone."""
    if people is None:
        return ""
    named, attendees = [], []
    for p in people.people:
        name = " ".join(str(p.get("name") or "").split())
        if not name or p.get("speakable") is False or fpeople.is_agent(p):
            continue
        name = listed_form(name, fpeople.text_field(p, "shown_as"))
        if fpeople.is_attendee(p):
            attendees.append(name)
            continue
        from familiar import research as fresearch
        line = " ".join(fresearch.link_text(fpeople.text_field(p, "one_line")).split()[:ROSTER_WORDS])
        named.append(f"- {name}" + (f": {line}" if line else ""))
    parts = []
    if named:
        parts.append("Speakers and organisers:\n" + "\n".join(named))
    if attendees:
        parts.append("Attendees: " + "; ".join(attendees))
    return "<people>\n" + "\n\n".join(parts) + "\n</people>" if parts else ""


def earlier_block(done: list[dict[str, Any]]) -> str:
    """The last conversations the session's digests wrote (`views`: as they read now), so one that runs on keeps its
    people's names: their times and people only. What one was about is never read back: the model's own words may
    rest on a line that is his to the app now."""
    done = [r for r in done if r.get("row") == "digest" and r.get("conversations")]
    if not done:
        return ""
    out = []
    for c in done[-1]["conversations"][-4:]:
        who = ", ".join(listed_form(p.get("name", ""), p.get("shown", "")) for p in named(c)) or "no one named"
        out.append(f"- {clock_label(c.get('from'))} to {clock_label(c.get('to'))}: {who}")
    return ("<earlier>\nThe last conversations already written down, with who was in each (a conversation that runs "
            "on into the lines below keeps these names):\n" + "\n".join(out) + "\n</earlier>")


def running_talk(done: list[dict[str, Any]]) -> dict[str, str]:
    """(w22) The introduced speakers (slug to the words) of a talk the last digest with conversations ended in."""
    last = next((r["conversations"][-1] for r in reversed(done)
                 if r.get("row") == "digest" and r.get("conversations")), None)
    if last is None or last.get("kind") != "talk":
        return {}
    return {p["slug"]: p["intro"] for p in last.get("people") or [] if p.get("intro")}


def user_turn(w: Window, people: fpeople.People | None, earlier: str | None = None) -> str:
    """The request's one user turn. `earlier`: the `<earlier>` block (read from the session's views when not given)."""
    where = fcanon.event()
    start = clock_label(w.since or w.meta.get("started_at"))
    texts = fdigest.thin([text for _, text, _ in w.entries], BUDGET_CHARS)
    if earlier is None:
        earlier = earlier_block(views(w.folder))
    parts = [FRAME.format(where=f" at {where}" if where else "", start=start, end=clock_label(w.upto)),
             roster(people), earlier,
             f"<heard from=\"{start}\" to=\"{clock_label(w.upto)}\">\n" + "\n".join(texts) + "\n</heard>"]
    return "\n\n".join(p for p in parts if p)


# --- the reply -------------------------------------------------------------------------------------------------

def parse_reply(text: str) -> list[dict[str, Any]] | None:
    """The reply's conversations: the first JSON object holding a `conversations` list (read leniently); [] for
    NOTHING; None when it holds neither."""
    raw = text or ""
    decoder = json.JSONDecoder()
    for i, ch in enumerate(raw):
        if ch != "{":
            continue
        with contextlib.suppress(ValueError):
            obj, _ = decoder.raw_decode(raw, i)
            if isinstance(obj, dict) and isinstance(obj.get("conversations"), list):
                return [c for c in obj["conversations"] if isinstance(c, dict)]
    if raw.strip().strip(".").upper().startswith("NOTHING"):
        return []
    return None


def _str(value: Any, words: int | None = None) -> str:
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if words is not None and len(text.split()) > words:
        text = " ".join(text.split()[:words]) + "…"
    return text


def _at(label: Any, w: Window) -> str | None:
    """A stamp the model copied (`HH:MM:SS` or `HH:MM`) as the local time it names: the window's line nearest it."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d\d)(?::(\d\d))?\s*", str(label or ""))
    times = [t for t in (_when(at) for at, _, _ in w.entries) if t is not None]
    if not m or not times:
        return None
    h, mi, s = int(m[1]), int(m[2]), int(m[3] or 0)
    if h > 23 or mi > 59 or s > 59:
        return None
    best = None
    for t in times:
        for day in {t.date() - dt.timedelta(days=1), t.date(), t.date() + dt.timedelta(days=1)}:
            cand = dt.datetime.combine(day, dt.time(h, mi, s), t.tzinfo)
            gap = abs((cand - t).total_seconds())
            if best is None or gap < best[0]:
                best = (gap, cand)
    return best[1].isoformat(timespec="seconds") if best and best[0] <= 3600 else None


def _selves() -> set[tuple[str, ...]]:
    raw = os.environ.get(fledger.ENV_SELF) or "Atin"
    return {fledger.folded(x) for x in raw.split(",") if fledger.folded(x)}


def match(people: fpeople.People | None, item: dict[str, Any], selves: set[tuple[str, ...]]) -> dict[str, Any] | None:
    """One person the model named, matched to the people file. Their `name` is the file's when matched; `unsure`
    when the name was only inferred (not said), or matched loosely: by the list's name for another heard (`Lowell` as
    `Lowell Thorne`), a letter off, a `sounds_like`, or a first name alone. (w22) A file person also carries
    `shown` (the file's `shown_as`, else `name`) and `near` (the name as heard is theirs said a letter off, by a
    `sounds_like` or short, as the speech rules read it, not only the model's say-so). None for Atin himself or no
    name."""
    heard, listed = _str(item.get("name")), _str(item.get("listed"))
    said = item.get("said") is True
    if not fledger.folded(heard or listed) or len((heard or listed).split()) > NAME_WORDS:
        return None
    if fledger.folded(heard) in selves or (listed and fledger.folded(listed) in selves):
        return None
    person, exact = None, False
    for cand in [c for c in (heard, listed) if c]:
        hits = fledger.file_people_named(people, cand)
        if len(hits) == 1:
            person, exact = hits[0], cand == heard
            break
    if person is None and people is not None and heard:
        found = people.named_as(heard)
        if len(found) == 1:
            person = found[0][0]
    name = " ".join(str(person["name"]).split()) if person is not None else (heard or listed)
    out = {"name": name, "heard": heard or listed, "said": said, "file": person is not None,
           "slug": str(person["slug"]) if person is not None else fledger.slug_for(heard or listed),
           "unsure": not said or (person is not None and not exact)}
    if person is not None:
        out["shown"] = " ".join(fpeople.text_field(person, "shown_as").split()) or name
        out["near"] = bool(heard) and any(p["slug"] == person["slug"] for p, _, _ in people.named_as(heard))
    return out


# An introduction of someone as a speaker: their own, or a chair's leading to the name within a few words.
_SELF_INTRO = r"\b(?:i'm|i am|my name is|my name's)\s+(?:(?:dr|prof)\.?\s+|professor\s+)?"
_CHAIR_INTRO = (r"\b(?:welcome(?:\s+back)?|introduc(?:e|es|ing)|joined by|give it up for|applause for|"
                r"hand(?:ing)?(?:\s+(?:it|things))?(?:\s+(?:over|off))?\s+to|turn(?:ing)?(?:\s+(?:it|things))?\s+over\s+to|"
                r"take it away|next up|next (?:speaker|presenter|talk)|please meet|"
                r"(?:our|the|today's|tonight's)(?:\s+(?:next|first|last|final))?\s+"
                r"(?:speaker|presenter|keynote|host|moderator|panell?ists?))\b"
                r"(?:[\s,:;-]+(?:(?:dr|prof)\.|[\w']+)){0,6}?[\s,:;-]+")
_AFTER_NAME = (r"(?:\s+[\w'-]+)?,?\s+(?:(?:is|will be)\s+(?:our|the|today's|tonight's)\s+(?:[\w'-]+\s+)?"
               r"(?:speaker|presenter|keynote|moderator|host)|"
               r"(?:is going to|is here to|will)\s+(?:speak|talk|present))\b")


def introduces(quote: str, names: list[str]) -> bool:
    """(w22 P2) Whether these words introduce one of `names` (a person's name as heard and as written; any word of it)
    as a speaker. Calling on someone, thanking them or addressing them does not."""
    words = {w for name in names for w in name.lower().split() if len(w.strip(".")) > 1}
    if not words:
        return False
    text = re.sub("[‘’]", "'", " ".join(quote.split()).lower())
    who = r"(?<![\w'-])(?:" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")(?![\w-]|'s)"
    return any(re.search(p, text) for p in (_SELF_INTRO + who, _CHAIR_INTRO + who, who + _AFTER_NAME))


def _introduction(item: dict[str, Any], p: dict[str, Any], w: Window) -> str:
    """The words that introduced a talk's speaker, as the model copied them, when they were heard (outside the Chatham
    House rule) and introduce that name; else ""."""
    quote = _str(item.get("intro"), QUOTE_WORDS)
    if heard_quote(quote, w) and f" {fledger.norm(quote)} " in w.open_heard \
            and introduces(quote, [p["heard"], p["name"]]):
        return quote
    return ""


def heard_quote(quote: str, w: Window) -> bool:
    """A quote rests on the window when its words are there, in order (case and punctuation aside)."""
    q = fledger.norm(quote)
    return bool(q) and len(q.split()) <= QUOTE_WORDS and f" {q} " in w.heard


def follow_slug(person: str, people: list[dict[str, Any]]) -> tuple[str | None, bool]:
    """Whose a follow-up is, among its conversation's people: (their slug, unsure). The person whose whole name it is
    (as matched or as heard); else, for a first name alone, the one person of the conversation with that first name.
    A name two of them could be, or a whole name none of them has beside a first name one does, is unsure and has no
    slug: Sam Chen's promise never goes to Sam Lee. A first name alone that two of them share is such a name whatever
    either was heard as (Sam Lee heard as "Sam" beside Sam Chen: the Merge Captain's review of 5c5b350d). And a
    follow-up is unsure whenever its person is: a bare "Alex" matched loosely to the file's Alex Kim never gives his
    follow-up alex-kim for sure (the Merge Captain's review of 61ecde94, the verifier's 28)."""
    key = fledger.folded(person)
    if not key:
        return None, False
    firsts = {p["slug"] for p in people if key[0] in fledger.folded(p["name"])[:1] + fledger.folded(p["heard"])[:1]}
    if len(key) == 1 and len(firsts) > 1:
        return None, True
    whole = {p["slug"] for p in people if key in (fledger.folded(p["name"]), fledger.folded(p["heard"]))}
    if whole:
        slug = whole.pop() if len(whole) == 1 else None
    elif len(key) == 1 and len(firsts) == 1:
        slug = firsts.pop()
    else:
        return None, bool(firsts)
    if slug is None or any(p["slug"] == slug and p.get("unsure") for p in people):
        return None, True
    return slug, False


def conversations_of(reply: list[dict[str, Any]], w: Window, people: fpeople.People | None,
                     running: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """The reply's conversations as kept: times read against the window, people matched, follow-ups checked against
    what was heard (`heard`: its quote is in the window's words), in time order, each conversation and follow-up
    with its `id` (its place, 1 up, for good), and the rules `kept` applies. (w22) A talk's people carry `intro`, the
    words that introduced them (""): `running` (slug to words) are the speakers of a talk the last digest ended in,
    kept for the first conversation here when it is that talk running on (`intro_earlier`)."""
    selves = _selves()
    out = []
    for c in reply:
        start, end = _at(c.get("from"), w), _at(c.get("to"), w)
        if start is None and end is None:
            continue
        start, end = start or end, end or start
        if _when(end) < _when(start):                     # type: ignore[operator]
            start, end = end, start
        kind = c.get("kind") if c.get("kind") in KINDS else "conversation"
        seen: dict[str, dict[str, Any]] = {}
        for item in c.get("people") or []:
            p = match(people, item, selves) if isinstance(item, dict) else None
            if p is None:
                continue
            if kind == "talk":
                p["intro"] = _introduction(item, p, w)
            had = seen.get(p["slug"])
            if had is None or had["unsure"] and not p["unsure"]:
                if had is not None and had.get("intro") and not p.get("intro"):
                    p["intro"] = had["intro"]
                seen[p["slug"]] = p
            elif p.get("intro") and not had.get("intro"):
                had["intro"] = p["intro"]
        follow = []
        for f in c.get("follow_ups") or []:
            if not isinstance(f, dict) or not _str(f.get("what")):
                continue
            owner = f.get("owner") if f.get("owner") in OWNERS else "atin"
            person = _str(f.get("person"), NAME_WORDS)
            slug, unsure = follow_slug(person, list(seen.values()))
            quote = _str(f.get("quote"), QUOTE_WORDS)
            follow.append({"id": len(follow) + 1, "owner": owner, "person": person, "slug": slug,
                           "unsure": unsure, "what": _str(f.get("what"), 40), "quote": quote,
                           "heard": heard_quote(quote, w)})
        try:
            unnamed = max(0, int(c.get("unnamed") or 0))
        except (TypeError, ValueError):
            unnamed = 0
        out.append({"kind": kind, "from": start, "to": end, "people": list(seen.values()), "unnamed": unnamed,
                    "about": _str(c.get("about"), 80), "follow_ups": follow})
    out.sort(key=lambda c: _when(c["from"]) or dt.datetime.min.replace(tzinfo=dt.timezone.utc))
    for i, c in enumerate(out, 1):
        c["id"] = i
    if out and out[0]["kind"] == "talk":
        for p in out[0]["people"]:
            if not p["intro"] and (running or {}).get(p["slug"]):
                p["intro"], p["intro_earlier"] = running[p["slug"]], True
    out = kept(out, w)
    for c in out:
        if swaps := unheard_names(c, w, people):
            c["unheard"] = swaps
    return out


def unheard_names(c: dict[str, Any], w: Window, people: fpeople.People | None) -> dict[str, str]:
    """(w22 P2) The names in the model's own words about a conversation that the phone must not repeat, each with what
    it writes instead. A whole name (the people file's, or one the reply gives) that was not heard outside the Chatham
    House rule, and is not one the conversation's people line states in full, is cut to its first or last word when
    that was heard, else it is "someone"; the whole name of someone only guessed at is always "someone" (a first name
    heard may be another's). Each unheard word of the name of someone guessed at or loosely matched becomes what the
    people line calls them, else "someone". digest.md and the rows keep the words."""
    def heard(text: str) -> bool:
        return f" {fledger.norm(text)} " in w.open_heard

    follows = c.get("follow_ups") or []
    words = [c.get("about"), *(f.get(k) for f in follows for k in ("what", "person"))]
    written = " | ".join(f" {fledger.norm(str(x))} " for x in words if x)
    persons = c.get("people") or []
    stated, guessed, whole = set(), set(), set()
    for p in persons:
        forms = {str(p.get(k) or "") for k in ("name", "shown", "heard")}
        whole |= forms
        if phone_name(p) == shown_name(p):
            stated |= {fledger.folded(x) for x in forms}
        elif phone_name(p) is None:
            guessed |= {fledger.folded(x) for x in forms}
    for p in people.people if people is not None else []:
        name = str(p.get("name") or "")
        whole |= {name, fpeople.text_field(p, "shown_as"), fpeople._said_name(name)}
    whole |= {str(f.get("person") or "") for f in follows}
    out: dict[str, str] = {}
    for form in (" ".join(x.split()) for x in whole):
        parts = form.split()
        if len(parts) > 1 and f" {fledger.norm(form)} " in written and fledger.folded(form) not in stated \
                and not heard(form):
            theirs = () if fledger.folded(form) in guessed else (parts[0], parts[-1])
            out[form] = next((x for x in theirs if heard(x)), SOMEONE)
    named_words = {x for key in stated for x in key}
    for p in persons:
        called = phone_name(p)
        if called == shown_name(p):
            continue
        for part in f"{p.get('name') or ''} {p.get('shown') or ''}".split():
            instead = called.split()[0] if called else SOMEONE
            key = fledger.folded(part)
            if len(part) > 1 and key and not set(key) <= named_words and f" {fledger.norm(part)} " in written \
                    and not heard(part) and key != fledger.folded(instead):
                out[part] = instead
    return out


def claimed(text: str, c: dict[str, Any]) -> str:
    """The model's words as the phone may repeat them: `c`'s `unheard` names written as it says. A whole name matches
    in any case; one word only as written, or capitalized."""
    swaps = c.get("unheard") or {}
    if not swaps:
        return text
    ways: dict[str, str] = {}
    patterns = []
    for form in sorted(swaps, key=len, reverse=True):
        if len(form.split()) > 1:
            patterns.append(f"(?i:{re.escape(form)})")
        else:
            patterns += [re.escape(x) for x in {form, form[:1].upper() + form[1:]}]
        ways[form.casefold()] = swaps[form]

    def instead(m: re.Match[str]) -> str:
        say = ways[m[0].casefold()]
        opens = m.start() == 0 or re.search(r"[.!?]\s+$", m.string[:m.start()])
        return say.capitalize() if say == SOMEONE and opens else say

    return re.sub(r"(?<![\w-])(?:" + "|".join(patterns) + r")(?![\w-])", instead, text)


def _span(c: dict[str, Any]) -> tuple[dt.datetime, dt.datetime] | None:
    start, end = _when(c.get("from")), _when(c.get("to"))
    return (start, end) if start is not None and end is not None else None


def _within(ats: frozenset[str], span: tuple[dt.datetime, dt.datetime] | None) -> list[str]:
    """The lines (by `emitted_at`) heard within a conversation's span, to the second; all of them when it has none."""
    if span is None:
        return sorted(ats)
    out = []
    for at in ats:
        when = _when(at)
        if when is not None and span[0] <= when.replace(microsecond=0) <= span[1]:
            out.append(at)
    return out


def kept(convs: list[dict[str, Any]], w: Window) -> list[dict[str, Any]]:
    """The conversations as they may be kept and shown, against the window as it reads now (copies; the input is left
    as it is).

    Under the Chatham House rule, in a window that holds such a line: a person stays only when their name was heard
    outside such lines, and a follow-up whose words were said only in them stays with no person.
    (TODO, the Captain's item 1, downgraded on Dec 4 while no head marks a real Chatham House span: the names a line
    under the rule holds reach the model with its words, and `about`, `what` and `quote` are not checked for them.)

    His words to the app since (`w.gone`: lines the digest read that are his now): a conversation all of whose lines
    are his goes; one holding some loses what it was about, the people whose names are no longer heard in what is
    read, and the follow-ups whose words are no longer heard. A follow-up whose words were heard and are not now goes
    wherever it stood. A follow-up's slug is always one of its conversation's people's."""
    out = []
    for c in convs:
        span = _span(c)
        gone = _within(w.gone, span) if w.gone else []
        then = _within(w.then, span) if w.gone else []
        if then and len(gone) == len(then):
            continue                                      # every line it rests on is his to the app now
        people = []
        for p in c.get("people") or []:
            name = f" {fledger.norm(str(p.get('heard') or p.get('name') or ''))} "
            if w.has_chatham and name not in w.open_heard:
                continue                                  # named only under the Chatham House rule: no one
            if gone and (not p.get("said") or name not in w.heard):
                continue                                  # named (or guessed) from what is his to the app now
            if p.get("intro") and not p.get("intro_earlier"):
                intro = f" {fledger.norm(str(p['intro']))} "
                if w.gone and intro not in w.heard or w.has_chatham and intro not in w.open_heard:
                    p = {**p, "intro": ""}                # introduced only in words not read now: not as a speaker
            people.append(p)
        slugs = {p.get("slug") for p in people}
        follows = []
        for f in c.get("follow_ups") or []:
            quote = f" {fledger.norm(str(f.get('quote') or ''))} "
            now = bool(quote.strip()) and quote in w.heard
            if w.gone and (gone or f.get("heard")) and not now:
                continue                                  # its words are his to the app now
            f = dict(f)
            if w.has_chatham and (not f.get("heard") or quote not in w.open_heard
                                  or f" {fledger.norm(str(f.get('person') or ''))} " not in w.open_heard):
                f["person"], f["slug"] = "", None         # said under the Chatham House rule: kept, unattributed
            if f.get("slug") not in slugs:
                f["slug"] = None
            follows.append(f)
        out.append({**c, "people": people, "follow_ups": follows, "about": "" if gone else c.get("about", "")})
    return out


# --- what he reads -----------------------------------------------------------------------------------------------

def clock_label(ts: Any) -> str:
    """`6:16 PM` for a local ISO time; `?` when there is none."""
    when = _when(ts)
    return when.strftime("%I:%M %p").lstrip("0") if when else "?"


def span_label(start: Any, end: Any) -> str:
    a, b = clock_label(start), clock_label(end)
    if a == b:
        return a                                          # within a minute: `3:00 PM`, never `3:00 to 3:00 PM`
    if a[-2:] == b[-2:] and a != "?":
        a = a[:-3]
    return f"{a} to {b}"


def day_lead(end: Any, now: dt.datetime | None) -> str:
    """When a digest's span was, for a card read on a later local day: `Last night` (it ended after 6 PM, or before
    4 AM, of the day before), `Yesterday`, else the weekday (`Thursday`); "" when `now` is not given, the span ended
    less than 4 hours ago, or it ended on the same day. A time before 4 AM belongs to the evening before, so the
    day of a time is its date 4 hours back (12:30 AM Saturday is still Friday night). The day is the span's own
    local day, in the offset its times were written in."""
    then = _when(end)
    if now is None or then is None:
        return ""
    now = now.astimezone(then.tzinfo)
    if now - then < dt.timedelta(hours=DAY_STARTS_HOUR):
        return ""
    then_day, now_day = (then - DAY_SHIFT).date(), (now - DAY_SHIFT).date()
    days = (now_day - then_day).days
    if days < 1:
        return ""
    if days == 1:
        return "Last night" if then.hour >= EVENING_HOUR or then.hour < DAY_STARTS_HOUR else "Yesterday"
    return then_day.strftime("%A")


def shown_name(p: dict[str, Any]) -> str:
    """A person's name as the people file writes it (`shown_as`, else `name`); as heard when they are not on it."""
    return str(p.get("shown") or p["name"])


def named(c: dict[str, Any]) -> list[dict[str, Any]]:
    """The people a conversation may name: all of them, but a talk's only when introduced as its speaker (w22)."""
    return [p for p in c.get("people") or [] if c.get("kind") != "talk" or p.get("intro") != ""]


def _as_written(heard: str, full: str) -> str:
    """`full` cut to the shape of `heard`: for one word, that word of it as written (else its first); else all."""
    if len(heard.split()) != 1:
        return full
    parts = full.split()
    return next((w for w in parts if fledger.folded(w) == fledger.folded(heard)), parts[0])


def phone_name(p: dict[str, Any]) -> str | None:
    """(w22) A person's name on the phone, where nothing says `unsure`: None when the name was only guessed (never
    said). A loose match claims no more than was heard: one word heard gives one word of the file's name, and a whole
    name heard stays as heard unless the speech rules read it as that person's (`near`: a letter off, `sounds_like`)."""
    if not p.get("said") and not p.get("intro"):
        return None
    if not (p.get("file") and p.get("unsure")):
        return shown_name(p)
    heard = str(p.get("heard") or "")
    if len(heard.split()) == 1:
        return _as_written(heard, shown_name(p))
    theirs = p.get("near") or fledger.folded(heard) == fledger.folded(shown_name(p))
    return shown_name(p) if theirs else heard or shown_name(p)


def person_label(p: dict[str, Any]) -> str:
    """digest.md's name for a person, which keeps what was unsure."""
    return shown_name(p) + (" (unsure)" if p.get("unsure") else "")


def people_label(c: dict[str, Any], phone: bool = False) -> str:
    """`with Wren Ito, Sam (unsure), 1 unnamed` for a conversation; `by Okonkwo Brennan` for a talk (its audience
    is no one he talked with). `phone`: no `unsure`; someone only guessed at counts among the unnamed."""
    people = named(c)
    names = [n for p in people if (n := phone_name(p))] if phone else [person_label(p) for p in people]
    if c.get("kind") == "talk":
        return f"by {', '.join(names)}" if names else ""
    unnamed = int(c.get("unnamed") or 0) + (len(people) - len(names) if phone else 0)
    if unnamed:
        names.append(f"{unnamed} unnamed")
    return f"with {', '.join(names)}" if names else ""


def cased(text: str, c: dict[str, Any], phone: bool = False) -> str:
    """The model's words about a conversation with its file people's names written as the file has them: a whole name
    in any case, and a first name heard a letter off (as capitalized)."""
    for p in c.get("people") or []:
        target = (phone_name(p) if phone else shown_name(p)) if p.get("file") else None
        if target is None:
            continue
        heard = str(p.get("heard") or "")
        forms = {str(p["name"]), shown_name(p)} | ({heard} if p.get("near") or not p.get("unsure") else set())
        whole = sorted((v for v in forms if len(v.split()) > 1), key=len, reverse=True)
        if whole:
            pattern = r"(?<![\w-])(?:" + "|".join(map(re.escape, whole)) + r")(?![\w-])"
            text = re.sub(pattern, lambda _, new=target: new, text, flags=re.IGNORECASE)
        if p.get("near") and len(heard.split()) == 1 and heard[0].isupper() \
                and fledger.folded(heard)[:1] != fledger.folded(target)[:1]:
            first = target.split()[0]
            text = re.sub(r"(?<![\w-])" + re.escape(heard) + r"(?![\w-])", lambda _, new=first: new, text)
    return text


def follow_label(f: dict[str, Any], c: dict[str, Any], short: bool = False, phone: bool = False) -> str:
    """`You: send Wren the paper.`, `You and Wren: ...`, `Wren: ...`; `short` names a person by first name (the
    card). digest.md adds `(unsure)` when its words were not found in what was heard, or whose it is could not be
    told; on the `phone` nothing does, a person only guessed at is not named, and no name goes further than it was
    heard (`claimed`)."""
    person, what = str(f.get("person") or ""), cased(f["what"], c, phone)
    if phone:
        person, what = claimed(person, c), claimed(what, c)
        if person.casefold() == SOMEONE:
            person = ""
    theirs = [p for p in c.get("people") or [] if p.get("slug") == f.get("slug")] if f.get("slug") else \
        [p for p in c.get("people") or [] if fledger.folded(str(p.get("heard") or "")) == fledger.folded(person)]
    if person and len(theirs) == 1:
        p = theirs[0]
        if phone and phone_name(p) is None:
            person = ""
        elif p.get("file"):
            person = _as_written(person, str(phone_name(p) if phone else shown_name(p)))
    if short and person:
        person = person.split()[0]
    who = {"atin": "You", "both": "You and " + (person or "them")}.get(f.get("owner"), person or "Someone")
    sure = phone or f.get("heard") and not f.get("unsure")
    return f"{who}: {what.rstrip('.')}" + ("" if sure else " (unsure)") + "."


def highlight_label(h: dict[str, Any]) -> str:
    """One line for a press of HIGHLIGHT: `Highlight 2:14 PM: "…the last words of its stretch"`."""
    head = f"Highlight {clock_label(h.get('at'))}"
    return f"{head}: \"{h['words']}\"" if h.get("words") else f"{head}."


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def card_text(record: dict[str, Any], now: dt.datetime | None = None) -> str:
    """The card, under CARD_WORDS words: how many conversations and when, with whom, the highlights, and the
    follow-ups whose words were heard (MORE also lists the possible ones). Given `now`, a digest whose span ended on
    an earlier local day opens with when (`Last night: `, `Yesterday: `, `Thursday: `; those words count)."""
    convs, highs = record["conversations"], record.get("highlights") or []
    if not convs:
        day = day_lead(highs[-1]["at"], now)
        return f"{day + ': ' if day else ''}{_count(len(highs), 'highlight')}, " \
               f"{span_label(highs[0]['at'], highs[-1]['at'])}. MORE has {'it' if len(highs) == 1 else 'them'}."
    day = day_lead(convs[-1]["to"], now)
    talks = sum(1 for c in convs if c["kind"] == "talk")
    n = len(convs) - talks
    head = (_count(n, "conversation") if n else "") + \
        (f"{' and ' if n else ''}{_count(talks, 'talk')}" if talks else "")
    head += f", {span_label(convs[0]['from'], convs[-1]['to'])}"
    names: list[str] = []
    for c in convs:
        if c["kind"] == "talk":
            continue                                  # a talk's speaker is no one he talked with
        for p in c["people"]:
            name = phone_name(p)
            if name and name not in names:
                names.append(name)
    follows = [(f, c) for c in convs for f in c["follow_ups"] if f.get("heard")]
    possible = sum(len(c["follow_ups"]) for c in convs) - len(follows)

    def text(k_names: int, k_follows: int) -> str:
        who = ""
        if names:
            shown = names[:k_names]
            more = len(names) - len(shown)
            who = " with " + ", ".join(shown) + (f" and {more} more" if more else "")
        parts = [(day + ": " if day else "") + head + who + "."]
        if highs:
            parts.append(_count(len(highs), "highlight") + ".")
        if follows:
            parts.append(_count(len(follows), "follow-up") + (":" if k_follows else "."))
            parts += [follow_label(f, c, short=True, phone=True) for f, c in follows[:k_follows]]
        elif possible:
            parts.append(_count(possible, "possible follow-up") + ".")
        else:
            parts.append("No follow-ups heard.")
        return " ".join(parts)

    # The most names and follow-ups that fit, a name before a follow-up when they tie (MORE holds them all).
    fits = sorted(((kn, kf) for kn in range(min(len(names), 4) + 1) for kf in range(min(len(follows), 3) + 1)),
                  key=lambda k: (-(k[0] + k[1]), -k[0]))
    for k_names, k_follows in fits:
        out = text(k_names, k_follows)
        if len(out.split()) < CARD_WORDS:
            return out
    return " ".join(text(0, 0).split()[:CARD_WORDS - 1])


def more_text(record: dict[str, Any], now: dt.datetime | None = None) -> str:
    """The whole digest as MORE shows it: plain text, a line a highlight, then a paragraph a conversation; no
    markdown, and no `unsure`. Given `now`, its first line opens with when, as the card's does."""
    convs, highs = record["conversations"], record.get("highlights") or []
    head = f"{span_label(convs[0]['from'], convs[-1]['to'])}, {len(convs)} in all" if convs else "Highlights"
    day = day_lead(convs[-1]["to"] if convs else highs[-1]["at"], now) if convs or highs else ""
    if day:
        head = f"{day}, {head}" if convs else f"{day}'s highlights"
    if record.get("since"):
        head += f" (since the digest at {clock_label(record['since'])})"
    out = [head + "."]
    if highs:
        out += ["", *map(highlight_label, highs)]
    for c in convs:
        lead = span_label(c["from"], c["to"])
        if c["kind"] == "talk":
            lead += ", a talk"
        who = people_label(c, phone=True)
        out.append("")
        out.append(lead + (f" {who}" if who else ""))
        if c.get("about"):
            out.append(claimed(cased(c["about"], c, phone=True), c))
        for f in c["follow_ups"]:
            kind = "Follow-up. " if f.get("heard") else "Possible follow-up. "
            out.append(kind + follow_label(f, c, phone=True))
    return "\n".join(out)


def markdown(folder: Path, done: list[dict[str, Any]] | None = None) -> str:
    """digest.md: every digest of the session, oldest first, as it reads now (`views`, or `done` when given)."""
    meta = {}
    with contextlib.suppress(OSError, ValueError):
        meta = json.loads((folder / "session.json").read_text())
    out = [f"# Conversations, session {meta.get('session_id') or folder.name}", "",
           f"Started {clock_label(meta.get('started_at'))}"
           + (f", ended {clock_label(meta['stopped_at'])}" if meta.get("stopped_at") else "") + ".", ""]
    for r in [r for r in (views(folder) if done is None else done) if r.get("row") == "digest"]:
        why = {INTERVAL: "every interval", END: "at the end", HAND: "by hand"}.get(r.get("reason"), r.get("reason"))
        out.append(f"## Digest {r.get('n')}, {span_label(r.get('since') or meta.get('started_at'), r.get('upto'))} "
                   f"(written {clock_label(r.get('at'))}, {why})")
        out.append("")
        if not r.get("ok"):
            out += [f"Not written: {r.get('error') or 'the request failed'}.", ""]
            continue
        if r.get("skipped"):
            out += [f"Nothing to read ({r['skipped']}: {r.get('words', 0)} words heard).", ""]
        else:
            out += [f"Model {r.get('model')}, ${float(r.get('usd') or 0):.4f}.", ""]
        if highs := r.get("highlights"):
            out += ["### Highlights", "", *(f"- {highlight_label(h)}" for h in highs), ""]
        if r.get("skipped"):
            continue
        if r.get("withdrawn"):
            out += ["Taken out since: what it rested on became his words to the app.", ""]
        elif not r.get("conversations"):
            out += ["No conversation heard.", ""]
        for c in r.get("conversations") or []:
            title = span_label(c["from"], c["to"]) + (", a talk" if c["kind"] == "talk" else "")
            who = people_label(c)
            out.append(f"### {title}" + (f", {who}" if who else ""))
            out.append("")
            if c.get("about"):
                out += [cased(c["about"], c), ""]
            for f in c["follow_ups"]:
                quote = f" \"{f['quote']}\"" if f.get("quote") else ""
                out.append(f"- {follow_label(f, c)}{quote}")
            if c["follow_ups"]:
                out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_markdown(folder: Path) -> None:
    tmp = folder / (MD + ".tmp")
    tmp.write_text(markdown(folder))
    os.replace(tmp, folder / MD)


def views(folder: Path, heard: Heard | None = None, now: dt.datetime | None = None) -> list[dict[str, Any]]:
    """The session's digest.jsonl rows as they may be read now: each digest's conversations through `kept` against
    the session as it reads now (`heard`, read here when not given), (w22) its highlights read again from the marks
    (a press that arrived late is in), its card's `text` and `more` written again from them (None when none stand;
    `withdrawn` then). What his words to the app claimed after a digest read it, and a line found to be under the
    Chatham House rule since, are taken out of every reader: MORE, `<earlier>`, digest.md, `familiar promises` and
    `familiar met`. A session that cannot be read shows none of its digests."""
    got = rows(folder)
    if not (folder / MARKS).exists() and not any(
            r.get("row") == "digest" and (r.get("conversations") or r.get("highlights")) for r in got):
        return got
    if heard is None:
        try:
            heard = read_heard(folder)
        except (OSError, ValueError, KeyError) as e:
            log("unreadable", session=folder.name, error=repr(e))
            heard = None
    out = []
    for r in got:
        if r.get("row") != "digest" or not r.get("ok", True):
            out.append(r)
            continue
        upto = str(r["upto"]) if r.get("upto") else None
        highs = highlights_of(heard, r.get("since"), upto) if heard is not None else []
        if not (r.get("conversations") or r.get("highlights") or highs):
            out.append(r)
            continue
        convs: list[dict[str, Any]] = []
        if heard is not None and upto and r.get("conversations"):
            w = heard.window(r.get("since"), upto, read=r.get("read"))
            convs = kept(r["conversations"], w)
        view = {**r, "conversations": convs}
        if highs or r.get("highlights"):
            view["highlights"] = highs
        if r.get("conversations") and not convs:
            view["withdrawn"] = True
        stands = (convs or highs) and r.get("card_id")
        view["text"], view["more"] = (card_text(view, now), more_text(view, now)) if stands else (None, None)
        out.append(view)
    return out


def view_of(folder: Path, cid: str, now: dt.datetime | None = None) -> dict[str, Any] | None:
    """The digest whose card this is, as it reads now (`views`; `now` given: opening with when), or None."""
    return next((r for r in views(folder, now=now) if r.get("row") == "digest" and r.get("card_id") == cid), None)


def more_now(about: dict[str, Any], cid: str) -> tuple[str | None, str | None]:
    """MORE on a digest's card (`about`: the card's CARD_KEY): (its text as it reads now, None), or (None, why:
    `nothing` when nothing of it stands now, `error` when it cannot be read). Blocking: the server runs it on a
    thread."""
    from familiar.store import Session
    try:
        session = Session.find(str(about.get("session_id") or ""))
        view = view_of(session.path, cid, _now()) if session is not None else None
    except Exception as e:  # noqa: BLE001 - MORE says it failed, never the server
        log("more_error", card_id=cid, error=repr(e))
        return None, "error"
    if view is None:
        return None, "error"
    return (view["more"], None) if view.get("more") else (None, "nothing")


def card_id(sid: str, n: int) -> str:
    """A digest's card id: the same on every try, in every session and after a restart."""
    return f"digest-{sid}-{n}"


def card(record: dict[str, Any]) -> dict[str, Any]:
    convs, highs = record["conversations"], record.get("highlights") or []
    start, end = (convs[0]["from"], convs[-1]["to"]) if convs else (highs[0]["at"], highs[-1]["at"])
    return message("card", id=record["card_id"], kind=KIND, text=record["text"], emitted_at=now_local(),
                   **{CARD_KEY: {"session_id": record["session_id"], "n": record["n"], "reason": record["reason"],
                                 "from": start, "to": end, "count": len(convs),
                                 "follow_ups": sum(len(c["follow_ups"]) for c in convs)}})


# --- one digest -------------------------------------------------------------------------------------------------

@dataclass
class Answer:
    """The shape of `listener.Answer` the fake gives, so neither it nor a test loads the model's SDK."""

    ok: bool
    text: str = ""
    content: list[dict] | None = None
    usage: dict = field(default_factory=dict)
    reason: str | None = None
    stop: str | None = None
    status: int | None = None


INTRO = re.compile(r"\b(?:I'm|I am|my name is)\s+((?:[A-Z][\w'-]+)(?:\s+[A-Z][\w'-]+)?)")
PROMISE = re.compile(r"\b(?:I'll|I will)\s+([^.?!]{3,80})")


class FakeBackend:
    """No network (`--listener fake`, `--stub`, tests): one conversation over every line, its people from `I'm
    <Name>`, its follow-ups from `I'll ...`."""

    model = FAKE

    def __init__(self) -> None:
        self.calls = 0

    def call(self, request: dict, within: float | None = None) -> Any:
        self.calls += 1
        turn = request["messages"][-1]["content"]
        turn = turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)
        body = turn.split("<heard", 1)[-1]
        lines = [x for x in body.splitlines() if STAMP.match(x) and not _said(x).startswith("(")]
        convs = []
        if lines:
            people: list[dict[str, Any]] = []
            follows: list[dict[str, Any]] = []
            for x in lines:
                said = _said(x)
                for name in INTRO.findall(said):
                    people.append({"name": name, "said": True, "listed": ""})
                for m in PROMISE.finditer(said):
                    follows.append({"owner": "atin", "person": people[-1]["name"] if people else "",
                                    "what": m[1].strip(), "quote": m[0].strip()})
            convs.append({"kind": "conversation", "from": STAMP.match(lines[0])[1], "to": STAMP.match(lines[-1])[1],
                          "people": people, "unnamed": 0, "about": f"fake digest {self.calls}",
                          "follow_ups": follows})
        text = json.dumps({"conversations": convs})
        return Answer(True, text=text, content=[{"type": "text", "text": text}],
                      usage={"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                             "cache_creation_input_tokens": 0})


def make_backend(s: Settings) -> Any:
    if s.model == FAKE:
        return FakeBackend()
    from familiar.listener import LiveBackend, _client
    return LiveBackend(_client(), s.model)


def _canon(meta: dict[str, Any]) -> Any:
    realm, agent = str(meta.get("realm") or "personal"), str(meta.get("agent") or "gregorovich")
    try:
        return fcanon.load(fcanon.resolve_canon(realm, None, agent))
    except fcanon.Refused:
        return fcanon.load(fcanon.resolve_canon(realm))


@dataclass
class Written:
    """A digest made: its digest.jsonl row and its requests.jsonl row (None when no request was made)."""

    record: dict[str, Any]
    request: dict[str, Any] | None


class Failed(Exception):
    def __init__(self, why: str, request: dict[str, Any] | None = None, upto: str | None = None):
        super().__init__(why)
        self.request = request                            # its requests.jsonl row: every attempt is one
        self.upto = upto                                  # through when it read


def compose(folder: Path, reason: str, upto: str, s: Settings, backend: Any,
            people: fpeople.People | None = None, hold: float | None = HOLD_S) -> Written:
    """One digest of `folder` from its last digest through `upto`: the record to keep (not yet written). An interval
    reads only lines whose audio is `hold` seconds behind the newest audio heard (`Heard.window`). Blocking: a daemon
    thread runs it. Raises Failed when the request fails or its reply cannot be read."""
    since = last_upto(folder)
    heard = read_heard(folder)
    w = heard.window(since, upto, hold if reason == INTERVAL else None)
    n = len(digests(folder)) + 1
    sid = str(w.meta.get("session_id") or folder.name)
    base = {"row": "digest", "n": n, "at": now_local(), "reason": reason, "session_id": sid, "since": since,
            "upto": w.upto, "lines": len(w.lines), "words": w.words}
    highs = highlights_of(heard, since, w.upto)
    if w.words < MIN_WORDS:                               # an interval's few words are read by the next digest
        record = {**base, "upto": since if reason == INTERVAL else w.upto, "ok": True, "skipped": "few_words",
                  "conversations": [], "card_id": None}
        if highs and reason != INTERVAL:                  # no next digest to carry a press: its card, with no model
            record.update(highlights=highs, card_id=card_id(sid, n))
            record.update(text=card_text(record), more=more_text(record))
        return Written(record, None)
    canon = _canon(w.meta)
    config = fcanon.ListenerConfig(model=_resolved(s.model), effort=s.effort, max_output_tokens=MAX_OUTPUT)
    done = views(folder, heard)
    turn = user_turn(w, people, earlier_block(done))
    request = fcanon.build(canon, [{"role": "user", "content": turn}], config)
    live = not isinstance(backend, FakeBackend)
    if live:
        # The canon is cached for the hour, as the ledger's Opus reads on the same canon cache it, so a digest during a
        # session can read it at a tenth of the price. The user turn is never sent twice: a breakpoint on it would write
        # the whole transcript at twice the input price for nothing (as talks.py's `_canon_cache_only`).
        from familiar.listener import hour_cache
        for m in request.get("messages") or []:
            for block in m.get("content") if isinstance(m.get("content"), list) else []:
                block.pop("cache_control", None)
        request = hour_cache(request)
    t0 = time.monotonic()
    row = {"at": base["at"], "model": backend.model, "trigger": TRIGGER, "step": TRIGGER, "input_tokens": 0,
           "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "usd": 0.0,
           "latency_s": 0.0, "ok": False, "system_sha256": fcanon.system_sha256(canon), "tools": [],
           "listener_id": None, "card_id": None, "proposal_id": None}
    try:
        answer = backend.call(request, s.deadline) if live else backend.call(request)
    except Exception as e:  # noqa: BLE001 - an attempt that raised is still one: its row says so
        row["latency_s"] = round(time.monotonic() - t0, 2)
        raise Failed(str(e) or repr(e), row, w.upto) from e
    usage = {k: int((answer.usage or {}).get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                                "cache_read_input_tokens",
                                                                "cache_creation_input_tokens")}
    usd = 0.0
    if live:
        from familiar.listener import est_usd, priced_usage
        usd = est_usd(backend.model, usage, priced_usage(request, usage))
    row.update(usage, usd=round(usd, 6), latency_s=round(time.monotonic() - t0, 2), ok=bool(answer.ok))
    if not answer.ok:
        raise Failed(str(answer.reason or "error"), row, w.upto)
    reply = parse_reply(answer.text)
    if reply is None:
        row["ok"] = False
        raise Failed("max_tokens" if answer.stop == "max_tokens" else "not_json", row, w.upto)   # cut off: asked
        #                                                                                        again in vain
    convs = conversations_of(reply, w, people, running_talk(done))
    record = {**base, "ok": True, "skipped": None, "model": backend.model, "usd": row["usd"],
              "latency_s": row["latency_s"], "conversations": convs, "card_id": None, "read": w.read}
    if highs:
        record["highlights"] = highs
    if convs or highs:
        record["card_id"] = card_id(sid, n)
        record["text"] = card_text(record)
        record["more"] = more_text(record)
        row["card_id"] = record["card_id"]
    return Written(record, row)


def _resolved(model: str) -> str:
    if model == FAKE:
        return model
    from hearth import stones
    return stones.resolve(model)


@contextlib.contextmanager
def _locked(folder: Path, wait: float = LOCK_WAIT_S) -> Iterator[None]:
    """digest.jsonl's lock, held while a writer numbers its row and appends it, so a digest written by hand beside the
    clock never takes the same number (and card id). Polled, never a blocking wait (a blocking lock busy-waits in
    macOS's kernel); OSError after `wait` (LOCK_WAIT_S; *(d3; Astra on 9ea22921, item 12)* a strike's, on the
    server's loop, waits `strike.DIGEST_WAIT_S` and is tried again later)."""
    with open(folder / FILE, "a") as f:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise OSError(f"{FILE} stayed locked for {wait:g} s") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def _append(path: Path, row: dict[str, Any]) -> None:
    """One row appended whole, after a line break when the file does not end in one (a row torn by a crash would
    otherwise swallow this one)."""
    try:
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            torn = f.read(1) != b"\n"
    except OSError:                                       # no file, or an empty one
        torn = False
    if torn:
        with open(path, "ab", buffering=0) as f:
            f.write(b"\n")
    append_jsonl(path, row)


def struck_under(folder: Path, record: dict[str, Any]) -> bool:
    """(d3; Merge's verifier, train 91, item 12) Whether a line the digest read is gone from the transcript since it
    was read: a strike took it while the model wrote. Always False with FAMILIAR_STRIKE off (no strike can run)."""
    read = {str(x) for x in record.get("read") or []}
    if not read or not fstrike.on():
        return False
    there: set[str] = set()
    with contextlib.suppress(OSError):
        for line in (folder / "transcript.jsonl").read_text().splitlines():
            try:                                          # a row torn mid-write is a new line, never one it read
                there.add(str(json.loads(line).get("emitted_at")))
            except (ValueError, AttributeError):
                continue
    return bool(read - there)


def keep(folder: Path, written: Written) -> None:
    """Write a digest made: its row, numbered under the lock (its card id with it), its request's row in the session's
    requests.jsonl, then digest.md. *(d3)* A digest a line it read was struck from while it was written is kept
    nowhere (its request's row stays, paid): the next digest reads the same stretch as it stands (`struck` on the
    record, which never shows)."""
    record, request = written.record, written.request
    with _locked(folder):
        if struck_under(folder, record):
            record.update({"struck": True, "card_id": None})
            if request is not None:
                _append(folder / REQUESTS, {**request, "card_id": None})
            log("struck", session=folder.name, n=record.get("n"))
            return
        n = len(digests(folder)) + 1
        if record.get("n") != n:                          # another digest was kept while this one was written
            record["n"] = n
            if record.get("card_id"):
                record["card_id"] = card_id(str(record.get("session_id") or folder.name), n)
                if request is not None:
                    request["card_id"] = record["card_id"]
        _append(folder / FILE, record)
        if request is not None:
            _append(folder / REQUESTS, request)
    write_markdown(folder)


def keep_failed(folder: Path, reason: str, since: str | None, upto: str | None, error: str, attempts: int,
                moved: bool) -> None:
    """A digest given up: a row says so. `moved`: it reads no further than `upto` (an End's; an interval given up a
    second time at one cursor); else its lines go to the next digest (an interval's, the first time)."""
    meta = {}
    with contextlib.suppress(OSError, ValueError):
        meta = json.loads((folder / "session.json").read_text())
    with _locked(folder):
        _append(folder / FILE, {"row": "digest", "n": len(digests(folder)) + 1, "at": now_local(), "reason": reason,
                                "session_id": meta.get("session_id") or folder.name, "since": since,
                                "upto": upto if moved else since, "ok": False, "error": error, "attempts": attempts,
                                "moved": moved, "conversations": [], "card_id": None})
    write_markdown(folder)


def given_up(folder: Path, reason: str, since: str | None) -> int:
    """How many times digests of this kind were given up at this cursor (the rows say)."""
    return sum(1 for r in digests(folder) if r.get("ok") is False and r.get("reason") == reason
               and r.get("since") == since)


def write_one(folder: Path, reason: str, upto: str, s: Settings, backend: Any, hold: float | None) -> Written:
    """One digest composed and kept, on the clock's thread."""
    try:
        people = fpeople.from_env()
    except Exception as e:  # noqa: BLE001 - a digest without the people file still names who was heard
        log("people_unavailable", error=str(e) or repr(e))
        people = None
    written = compose(folder, reason, upto, s, backend, people, hold)
    keep(folder, written)
    return written


# --- the server's clock ------------------------------------------------------------------------------------------

def _now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def ended(folder: Path, meta: dict[str, Any]) -> bool:
    """Finally stopped: by its phone, or sealed; not one the server closed and reopens when its phone returns."""
    from familiar import sessions as fsessions
    return meta.get("stopped_at") is not None and fsessions.session_state(folder, meta, None, time.time()) is None


@dataclass
class Job:
    folder: Path
    realm: str
    reason: str
    upto: str
    live: Any = None

    @property
    def key(self) -> tuple[str, str, str | None]:
        return (str(self.folder), self.reason, last_upto(self.folder))


class DigestClock:
    """Writes each digest when it falls due and shows its card once in the newest live session of its realm."""

    def __init__(self, hub: Any, s: Settings, backend_factory: Callable[[], Any] | None = None,
                 now: Callable[[], dt.datetime] = _now):
        self.hub, self.s, self.now = hub, s, now
        self.backend_factory = backend_factory or (lambda: make_backend(s))
        self.backend: Any = None
        self.task: asyncio.Task | None = None
        self.writing: asyncio.Task | None = None
        self.attempts: dict[tuple, int] = {}
        self.next_try: dict[tuple, float] = {}
        self.pending: dict[str, tuple[Path, dict[str, Any]]] = {}   # card id -> (its digest's folder, its record)
        self.msgs: dict[tuple[str, str], dict[str, Any]] = {}       # (card id, session) -> the message, each try
        self.shown: set[str] = set()
        self.spell: dict[str, tuple[Any, float]] = {}               # session id -> (its producer, when on screen)
        self.cache: dict[Path, tuple[tuple, bool]] = {}             # folder -> (its files' state, an End is due)
        self.cards_seen: dict[Path, tuple] = {}                     # folder -> its digest.jsonl's state, read
        self.held = False
        self.lag = LAG                                              # an interval's lines this old and older
        self.hold = HOLD_S                                          # and with audio this far behind the newest
        self.given: dict[tuple, int] = {}                           # job key -> times given up at it (rows too)
        self.marking: list[threading.Thread] = []                   # `shown` rows being written (`_drawn`)

    def start(self) -> None:
        log("clock", every_min=round(self.s.every_s / 60, 2), model=self.s.model, effort=self.s.effort)
        self.task = asyncio.get_running_loop().create_task(self.run())

    async def stop(self) -> None:
        """The clock let go: a digest being written is cancelled, never waited for; a card's `shown` row still waiting
        on digest.jsonl's lock is waited for, up to DRAIN_S in all (off the loop), so a card the phone drew is not
        offered again after a restart (the Merge Captain's review of 61ecde94, Astra 5)."""
        for task in (self.task, self.writing):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        deadline = time.monotonic() + DRAIN_S
        for t in self.marking:
            await asyncio.to_thread(t.join, max(0.0, deadline - time.monotonic()))
        self.marking = [t for t in self.marking if t.is_alive()]
        if self.marking:                                  # still waiting: a restart may offer those cards again
            log("shown_undrained", rows=len(self.marking), waited_s=DRAIN_S)

    async def run(self) -> None:
        while True:
            await asyncio.sleep(TICK)
            try:
                await self.step()
            except Exception as e:  # noqa: BLE001 - the clock never stops for one bad look
                log("error", error=repr(e))

    async def step(self) -> None:
        if self.writing is None or self.writing.done():
            job = self.due()
            if job is not None:
                self.writing = asyncio.get_running_loop().create_task(self.write(job))
        await self.maybe_show()

    # writing ------------------------------------------------------------------------------------------------------

    def lives(self) -> list[Any]:
        return [live for live in list(self.hub.live.values()) if not live.stopped]

    def out(self, realm: str) -> bool:
        """He is off the record in a session of the realm: no request is made."""
        return any(live.realm == realm and live.ai_out for live in self.lives())

    def due(self) -> Job | None:
        """The next digest to write: an ended session's first (oldest first), then a live session whose interval has
        passed. None while every one waits."""
        now, mono = self.now(), time.monotonic()
        for job in self.ended_jobs(now) + self.interval_jobs(now):
            if self.out(job.realm):
                if not self.held:
                    self.held = True
                    log("held", reason="off_record", session=job.folder.name, why=job.reason)
                continue
            if mono < self.next_try.get(job.key, 0.0):
                continue
            self.held = False
            return job
        return None

    def interval_jobs(self, now: dt.datetime) -> list[Job]:
        out = []
        for live in self.lives():
            if live.stopping:
                continue
            folder = live.session.path
            done = digests(folder)
            base = _when(done[-1].get("at")) if done else _when(live.meta.get("started_at"))
            if base is not None and (now - base).total_seconds() >= self.s.every_s:
                upto = (now - dt.timedelta(seconds=self.lag)).isoformat(timespec="milliseconds")
                out.append(Job(folder, live.realm, INTERVAL, upto, live))
        return out

    def folders(self) -> list[tuple[str, Path]]:
        """The realms' recent session folders: today's and LOOKBACK_DAYS before it."""
        out = []
        today = self.now().date()
        for realm in REALMS:
            root = fcanon.familiar_home() / realm / "sessions"
            for back in range(LOOKBACK_DAYS, -1, -1):
                day = root / (today - dt.timedelta(days=back)).isoformat()
                if day.is_dir():
                    out += [(realm, d) for d in sorted(day.iterdir()) if (d / "session.json").exists()]
        return out

    def ended_jobs(self, now: dt.datetime) -> list[Job]:
        """Sessions ended within END_WITHIN whose digests have not read through their end. Each folder is read again
        only when its session.json or digest.jsonl changed."""
        open_ids = {live.sid for live in list(self.hub.live.values())}
        jobs = []
        for realm, folder in self.folders():
            if folder.name in open_ids:
                continue
            try:
                state = tuple(_mtime(folder / name) for name in ("session.json", FILE, "events.jsonl"))
                if folder in self.cache and self.cache[folder][0] == state:
                    due, meta = self.cache[folder][1], None
                else:
                    meta = json.loads((folder / "session.json").read_text())
                    due = self.end_due(folder, meta, now)
                    self.cache[folder] = (state, due)
                if due:
                    meta = meta or json.loads((folder / "session.json").read_text())
                    stopped = _when(meta.get("stopped_at"))
                    if stopped is None or (now - stopped).total_seconds() > END_WITHIN:
                        self.cache[folder] = (state, False)
                        continue
                    jobs.append(Job(folder, realm, END, str(meta["stopped_at"])))
            except (OSError, ValueError, KeyError) as e:
                log("skip", session=folder.name, error=repr(e))
        return sorted(jobs, key=lambda j: j.upto)

    def end_due(self, folder: Path, meta: dict[str, Any], now: dt.datetime) -> bool:
        stopped = _when(meta.get("stopped_at"))
        if stopped is None or (now - stopped).total_seconds() > END_WITHIN or not ended(folder, meta):
            return False
        upto = last_upto(folder)
        return upto is None or (_when(upto) or stopped) < stopped

    async def write(self, job: Job) -> None:
        from familiar.night import _in_daemon
        key = job.key
        try:                                              # anything that fails is counted and tried again later
            if self.backend is None:
                self.backend = self.backend_factory()
            log("writing", session=job.folder.name, why=job.reason, upto=job.upto)
            written = await _in_daemon(write_one, job.folder, job.reason, job.upto, self.s, self.backend, self.hold)
        except Exception as e:  # noqa: BLE001 - a failed digest is tried again later, never more than ATTEMPTS
            await self.failed(job, key, e)
            return
        self.cache.pop(job.folder, None)
        r = written.record
        log("written", session=job.folder.name, why=job.reason, n=r["n"], skipped=r.get("skipped"),
            conversations=len(r.get("conversations") or []), usd=r.get("usd"), card_id=r.get("card_id"),
            struck=r.get("struck"))                       # (d3) struck while written: kept nowhere, read again
        usd = float((written.request or {}).get("usd") or 0)
        live = job.live if job.live is not None and not job.live.stopped else None
        if live is not None and usd:
            live.spend += usd                             # the session's spend, as the phone's status carries it
            with contextlib.suppress(Exception):
                await live.broadcast_status()
        if r.get("card_id"):
            self.pending[r["card_id"]] = (job.folder, r)

    async def failed(self, job: Job, key: tuple, e: BaseException) -> None:
        """A failed attempt: its request's row kept (each attempt is paid for), counted at its cursor, tried again
        after RETRY. ATTEMPTS failures give it up with a row: an End's moves past its end; an interval's waits for the
        next interval, which tries once more (with what has been heard since) and moves past the stretch if it fails
        too. A give-up whose row cannot be written is never tried again by this server."""
        request = getattr(e, "request", None)
        if request is not None:
            try:
                await asyncio.to_thread(_append, job.folder / REQUESTS, request)
            except OSError as err:
                log("request_row_error", session=job.folder.name, error=repr(err))
            live = job.live if job.live is not None and not job.live.stopped else None
            if live is not None and request.get("usd"):
                live.spend += float(request["usd"])
        prior = max(self.given.get(key, 0), given_up(job.folder, job.reason, key[2]))
        n = ATTEMPTS if str(e) == "max_tokens" or prior else self.attempts.get(key, 0) + 1   # the same request fails
        self.attempts[key] = n                                                              # the same
        self.next_try[key] = time.monotonic() + RETRY
        log("failed", session=job.folder.name, why=job.reason, attempt=n, error=str(e) or repr(e))
        if n < ATTEMPTS:
            return
        moved = job.reason != INTERVAL or prior > 0
        upto = getattr(e, "upto", None) or job.upto
        self.given[key] = prior + 1
        try:
            await asyncio.to_thread(keep_failed, job.folder, job.reason, key[2], upto, str(e) or repr(e), n, moved)
        except OSError as err:
            log("given_up_unwritten", session=job.folder.name, why=job.reason, error=repr(err))
            self.next_try[key] = float("inf")
            return
        log("given_up", session=job.folder.name, why=job.reason, attempts=n, moved=moved,
            upto=upto if moved else key[2])
        self.cache.pop(job.folder, None)
        self.attempts.pop(key, None)
        self.next_try.pop(key, None)

    # showing ------------------------------------------------------------------------------------------------------

    def unshown(self) -> None:
        """Cards of digests written within SHOW_WITHIN that the phone has not taken, from the files: after a restart,
        and for a digest written by hand."""
        now = self.now()
        for _, folder in self.folders():
            state = _mtime(folder / FILE)
            if not state or self.cards_seen.get(folder) == state:
                continue
            self.cards_seen[folder] = state
            got = rows(folder)
            taken = {str(r.get("card_id")) for r in got if r.get("row") == "shown"}
            for r in got:
                cid = r.get("card_id")
                at = _when(r.get("at"))
                if (r.get("row") != "digest" or not cid or not r.get("text") or cid in taken or cid in self.shown
                        or at is None or (now - at).total_seconds() > SHOW_WITHIN):
                    continue
                self.pending.setdefault(str(cid), (folder, r))
            for cid in taken:
                self.pending.pop(cid, None)
                self.shown.add(cid)

    def newest(self, realm: str) -> Any | None:
        lives = [live for live in self.lives() if live.realm == realm]
        return max(lives, key=lambda live: _when(live.meta.get("started_at")) or dt.datetime.min.replace(
            tzinfo=dt.timezone.utc), default=None)

    def eligible(self, live: Any) -> bool:
        return live.producer is not None and not live.ai_out and not live.stopping and not live.stopped

    def ready(self, live: Any) -> bool:
        """Looked at again under the session's publishing lock, just before the send."""
        return self.eligible(live) and self.newest(live.realm) is live

    async def maybe_show(self) -> None:
        self.unshown()
        mono, now = time.monotonic(), self.now()
        on = {live.sid for live in self.lives() if self.eligible(live)}
        for sid in [sid for sid in self.spell if sid not in on]:   # off the record, away or ended: its time on
            self.spell.pop(sid, None)                              # screen starts again, and an ended one is let go
        open_ids = {live.sid for live in self.lives()}
        self.msgs = {k: m for k, m in self.msgs.items() if k[1] in open_ids and k[0] not in self.shown}
        for cid, (folder, record) in sorted(self.pending.items(), key=lambda kv: str(kv[1][1].get("at") or "")):
            written_at = _when(record.get("at"))
            if written_at is None or (now - written_at).total_seconds() > SHOW_WITHIN:
                self.pending.pop(cid, None)               # offered only so soon after its writing; then files only
                log("too_late", card_id=cid, written=record.get("at"))
                continue
            realm = str(folder.parent.parent.parent.name)
            live = self.newest(realm)
            if live is None or not self.eligible(live):
                continue
            spell = self.spell.get(live.sid)
            if spell is None or spell[0] is not live.producer:   # a Start, a resume, or back on the record
                self.spell[live.sid] = (live.producer, mono)
                continue
            if mono - spell[1] < SETTLE:
                continue
            msg = self.msgs.get((cid, live.sid))
            if msg is None:                               # its first send here: the digest as it reads now
                try:
                    view = await asyncio.to_thread(view_of, folder, cid, now)
                except Exception as e:  # noqa: BLE001 - looked at again on the next tick
                    log("view_error", card_id=cid, error=repr(e))
                    continue
                if view is None or not view.get("text"):
                    self.pending.pop(cid, None)           # nothing of it stands now (his words to the app since)
                    log("withdrawn", card_id=cid)
                    continue
                msg = self.msgs[(cid, live.sid)] = card(view)
            if msg["id"] in live.held_sent:               # sent to the phone now attached: its `rendered` is awaited
                continue
            ids = getattr(live, "digest_ids", None)
            if ids is not None:
                ids.add(cid)                              # a rating on it is not the room listener's
            drawn = self._drawn(cid, folder, live.sid)
            sent = await live.show_night(msg, self.ready, drawn)
            if sent:
                log("sent", card_id=cid, session=live.sid)

    def _drawn(self, cid: str, folder: Path, sid: str) -> Callable[[], None]:
        """The phone's `rendered`, on the server's loop: shown at once here, and its `shown` row written on a daemon
        thread of its own, which waits for digest.jsonl's lock (up to LOCK_WAIT_S) so the live loop never does (the
        Merge Captain's review of 5c5b350d, item 21); `stop` waits for it a while (DRAIN_S)."""
        def drawn() -> None:
            if cid in self.shown:
                return
            self.shown.add(cid)
            self.pending.pop(cid, None)
            log("shown", card_id=cid, session=sid)
            row = {"row": "shown", "card_id": cid, "session": sid, "at": now_local()}
            t = threading.Thread(target=_mark_shown, args=(folder, row), name="familiar-digest-shown", daemon=True)
            self.marking = [m for m in self.marking if m.is_alive()] + [t]
            t.start()
        return drawn


def _mark_shown(folder: Path, row: dict[str, Any]) -> None:
    """A card's `shown` row, under digest.jsonl's lock (blocking: a thread's, never the loop's)."""
    try:
        with _locked(folder):
            _append(folder / FILE, row)
    except OSError as e:
        log("shown_unwritten", card_id=row.get("card_id"), error=repr(e))


def _mtime(path: Path) -> tuple[int, int] | tuple[()]:
    try:
        st = path.stat()
    except OSError:
        return ()
    return (st.st_mtime_ns, st.st_size)


# --- into the promise and met paths -------------------------------------------------------------------------------

def same_promise(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two follow-ups are one only when the same side owes the same obligation to the same person: their slugs alike
    (else, when either has none, their names as heard alike, and never when unnamed), and what is owed the same text,
    case and punctuation aside. Never across people, and never two obligations that share most words ("send
    benchmark results" and "send benchmark code"; "send Sam the paper" and "send Sam the slides"): a twin listed
    twice costs a glance, a promise hidden costs the promise."""
    side = {"both": "atin"}
    if side.get(a.get("owner"), a.get("owner")) != side.get(b.get("owner"), b.get("owner")):
        return False
    sa, sb = a.get("slug"), b.get("slug")
    if sa and sb:
        if sa != sb:
            return False
    else:
        pa, pb = fledger.folded(str(a.get("person") or "")), fledger.folded(str(b.get("person") or ""))
        if not pa or pa != pb:
            return False
    what = fledger.norm(str(a.get("what") or ""))
    return bool(what) and what == fledger.norm(str(b.get("what") or ""))


def same_person(f: dict[str, Any], k: dict[str, Any], people: list[dict[str, Any]]) -> bool | None:
    """Whether a ledger row or a card left (`k`) names the person a digest follow-up (`f`) names, inside the
    follow-up's conversation (`people`, its people), as `cover` reads it (the Merge Captain's review of 61ecde94):
    True, one person; False, never the same; None, the names cannot tell, and the quote alone may.

    - An unsure follow-up (no slug, or `unsure`) or an unnamed one, and an unnamed row: None.
    - Two slugs: True only when equal. Never two by different slugs, minted or the file's: alex-kim never alex-chen,
      Ann Lee never Ann Lee Carter, Sam Lee never Sam Chen. But a slug the ledger minted from a first name alone
      (met-sam, met-alex: `_bare`) is a bare name, read as a row with no slug is (the Captain's ruling on 61ecde94).
    - A row with no slug, a first name alone that two of the conversation's people share ("Sam" beside Sam Lee and
      Sam Chen): None.
    - Else its name is the follow-up's person's whole name (as matched or as heard), or a first name alone that starts
      it ("Jonah" and "Jonah Feld"): True. Any other name: False."""
    fslug, kslug = str(f.get("slug") or ""), str(k.get("slug") or "")
    fp, kp = fledger.folded(str(f.get("person") or "")), fledger.folded(str(k.get("person") or ""))
    if not fslug or f.get("unsure") or not fp or not kp:
        return None
    if kslug and not _bare(kslug):
        return kslug == fslug
    if len(kp) == 1 and len({p.get("slug") for p in people if any(n[:1] == kp for n in _names(p))}) > 1:
        return None
    names = {fp, *(n for p in people if p.get("slug") == fslug for n in _names(p))}
    return kp in names or (len(kp) == 1 and any(n[:1] == kp for n in names))


def _bare(slug: str) -> bool:
    """A slug minted from a first name alone (met-sam): it names no one person, only a first name."""
    rest = slug[len(fledger.MET_SLUG):] if slug.startswith(fledger.MET_SLUG) else ""
    return bool(rest) and "-" not in rest


def _names(p: dict[str, Any]) -> list[tuple[str, ...]]:
    """A conversation person's names, folded: as matched and as heard."""
    return [fledger.folded(str(p.get("name") or "")), fledger.folded(str(p.get("heard") or ""))]


def cover(row: dict[str, Any], owner: str, known: list[dict[str, Any]],
          people: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The ledger's row (or a card he left) that already holds a digest follow-up, if any, of `known`: the rows heard
    inside the follow-up's conversation (`heard_in`), whose people are `people`. One the same side owes (a `both`
    either side) to the same person (`same_person` True), or, where the names cannot tell (`same_person` None: an
    unsure or unnamed follow-up, an unnamed row, a first name two of the conversation's people share), one whose quote
    holds the follow-up's or is held in it (COVER_WORDS words or more). A row naming someone else never holds it,
    whatever words they share. The ledger and the digest word one promise differently ("Priya Halloran will send
    you the link to her public dataset tonight", "send Atin the link to the public knot dataset tonight"), so no test
    of the text tells a twin from a second promise to the same person in the same conversation; the ledger's comes
    first, as before the digest, and the follow-up is listed under it as also heard, never drafted. Of several, the
    one whose quote overlaps the follow-up's, else the first."""
    q = f" {fledger.norm(str(row.get('quote') or ''))} "
    first = None
    for k in known:
        ko = str(k.get("owner") or "")
        if not ("both" in (owner, ko) or (ko == "them") == (owner == "them")):
            continue
        kq = f" {fledger.norm(str(k.get('quote') or ''))} "
        shorter = min(len(q.split()), len(kq.split()))
        words = shorter >= COVER_WORDS and (q in kq or kq in q)
        same = same_person(row, k, people)
        if same is False or (same is None and not words):
            continue
        if words:
            return k
        first = first or k
    return first


def _gap(when: dt.datetime, span: tuple[dt.datetime, dt.datetime]) -> float:
    """Seconds from `when` to a conversation's span: 0 inside it."""
    return max(0.0, (span[0] - when).total_seconds(), (when - span[1]).total_seconds())


def heard_in(c: dict[str, Any], known: list[dict[str, Any]],
             spans: list[tuple[dt.datetime, dt.datetime]]) -> list[dict[str, Any]]:
    """The rows of `known` (the ledger's, the cards left) heard inside conversation `c`: their `when` within its span
    with COVER_SLACK_S either side, and no nearer the span of another of the session's conversations (`spans`, every
    one of its digests'). Never across conversations, so never across days; none for a conversation without times
    (the Merge Captain's review of 61ecde94)."""
    span = _span(c)
    if span is None:
        return []
    out = []
    for k in known:
        when = _when(k.get("when"))
        if when is None:
            continue
        gap = _gap(when, span)
        if gap <= COVER_SLACK_S and all(gap <= _gap(when, s) for s in spans):
            out.append(k)
    return out


def promise_rows(path: Path, realm: str, day: str | None, known: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A session's digest follow-ups as `familiar promises` rows (`source` `digest`), as the digests read now
    (`views`): those with Atin on one side whose words were heard (their quote is in the lines), each once. One a
    row of `known` (the ledger's and the cards he left, every one of that session's, whatever its day) heard inside
    its conversation already holds (`heard_in`, then `cover`) carries `also`, the key of the row that holds it: it is
    listed under that row as also heard, never as a promise of its own, and never drafted. A row's key is the
    follow-up's place as written (`digest-<n>-<conversation id>-<follow-up id>`), the same however many of its
    neighbours are taken out."""
    out: list[dict[str, Any]] = []
    done = [r for r in views(path) if r.get("row") == "digest"]
    spans = [s for r in done for c in r.get("conversations") or [] if (s := _span(c)) is not None]
    for r in done:
        for i, c in enumerate(r.get("conversations") or []):
            here: list[dict[str, Any]] | None = None
            for j, f in enumerate(c.get("follow_ups") or []):
                if not f.get("heard") or f.get("owner") not in ("atin", "them", "both"):
                    continue
                at = str(c.get("from") or r.get("at") or "")
                if day is not None and not at.startswith(day):
                    continue
                place = f"{c.get('id') or i + 1}-{f.get('id') or j + 1}"
                row = {"key": f"{path.name}/digest-{r.get('n')}-{place}", "when": at, "day": at[:10],
                       "session_id": path.name, "person": f.get("person") or "", "slug": f.get("slug"),
                       "owner": "them" if f.get("owner") == "them" else "atin", "what": f.get("what") or "",
                       "quote": f.get("quote") or "", "card_id": r.get("card_id"), "held": None, "realm": realm,
                       "source": "digest"}
                if any(same_promise(row, k) for k in out):
                    continue
                if here is None:
                    here = heard_in(c, known, spans)
                held = cover({**row, "unsure": f.get("unsure")}, str(f.get("owner")), here, c.get("people") or [])
                if held is not None:
                    row["also"] = held.get("key")
                out.append(row)
    return out


def met_rows(path: Path, realm: str, day: str | None, known: set[str]) -> list[dict[str, Any]]:
    """A session's digest people as `familiar met` rows (`source` `digest`): each person in a conversation (not a
    talk) whose name was said and matched surely, once, and none already met by that slug (`known`). A first name
    alone that is not in the people file is left out: its slug would make one person of every Sam of the weekend."""
    out = []
    seen = set(known)
    for r in views(path):
        if r.get("row") != "digest":
            continue
        for c in r.get("conversations") or []:
            if c.get("kind") != "conversation":
                continue
            at = str(c.get("from") or "")
            if day is not None and not at.startswith(day):
                continue
            for p in c.get("people") or []:
                if p.get("unsure") or not p.get("said") or p.get("slug") in seen:
                    continue
                if not p.get("file") and len(str(p.get("name") or "").split()) < 2:
                    continue
                seen.add(p.get("slug"))
                out.append({"at": r.get("at"), "when": at, "day": at[:10], "session_id": path.name, "line_ids": [],
                            "name": p.get("name"), "slug": p.get("slug"), "file": bool(p.get("file")),
                            "does": f"talked about: {c.get('about')}" if c.get("about") else "", "quote": "",
                            "card_id": r.get("card_id"), "held": None, "realm": realm, "source": "digest"})
    return out


# --- the command --------------------------------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    p = sub.add_parser("conversations", help="(w18) the conversation digest of a session: read it, or write one now")
    p.add_argument("session", nargs="?", default="latest", help="a session id or folder (default the newest)")
    p.add_argument("--write", action="store_true",
                   help="write one digest now of what was heard since the last (a model request; FAMILIAR_DIGEST_*)")
    p.add_argument("--json", action="store_true", help="the digest rows as JSON lines")


def conversations_main(args: argparse.Namespace) -> int:
    from familiar.store import Session
    folder = Path(args.session).expanduser()
    if (folder / "session.json").exists():
        session = Session.open(folder)
    elif args.session == "latest":
        session = Session.latest()
    else:
        session = Session.find(args.session)
    if session is None:
        print(f"familiar conversations: no session {args.session!r}", file=sys.stderr)
        return EXIT_REFUSED
    folder = session.path
    if args.write:
        try:
            s = settings("live")
            written = compose(folder, HAND, session.meta.get("stopped_at") or _now().isoformat(timespec="milliseconds"),
                              s, make_backend(s), fpeople.from_env())
            keep(folder, written)
        except (Failed, ValueError, RuntimeError, OSError) as e:
            print(f"familiar conversations: {e}", file=sys.stderr)
            return EXIT_FAILED
    done = views(folder)                                  # as they read now
    if args.json:
        for r in done:
            print(json.dumps(r, ensure_ascii=False))
    else:
        print(markdown(folder, done), end="")
    return EXIT_OK
