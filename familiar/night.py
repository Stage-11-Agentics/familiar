"""Night cards (w14): the Undertow at dinner and the Morning Star for the next morning, both written by Phosphor.

- The Undertow (Phosphor's idea 15): once a day, from the day's personal sessions so far, one card: the idea several
  separate people circled without naming it, and the word the room keeps reaching for. Written at
  FAMILIAR_UNDERTOW_AT (the deploy's default 18:00; unset or `off`: never by itself) into
  `$FAMILIAR_HOME/personal/undertow/<day>.json`.
- The Morning Star (idea 10): each night, from the day before's personal sessions, three vectors for the day: a door
  from yesterday still open, the talk that answers something he asked, the person nobody introduced him to. Written at
  FAMILIAR_MORNING_STAR_AT (the deploy's default 03:00; unset or `off`: never by itself) into
  `$FAMILIAR_HOME/personal/morning-star/<for>.json`, which the day's first Threshold card carries (seat W14 Day).

The server's night clock (`NightClock`) writes each when it falls due and shows a written one, once, as a card in the
newest personal session (the one on his phone), on the record: the Undertow as soon as there is one, the Morning Star
only when no card that day has carried it GRACE seconds after his first Start or resume after 04:00. A card counts as
shown only once the phone took it (`personal/night/shown.jsonl`); one not taken is sent again, with the same id. No
request is made while a personal session is off the record. A day is read by when each line was heard, so a session
left open overnight gives each day its own. `familiar night` writes either by hand (with the deploy's settings), and
says what stands.
Each request is the Phosphor canon verbatim as the system prompt and the frame and the sessions in the user turn, on
FAMILIAR_NIGHT_MODEL (default Claude Opus 5.5); each is a row of `personal/night/requests.jsonl`. Company sessions are
never read and never shown a night card.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from familiar import canon as fcanon
from familiar import clock
from familiar import digest as fdigest
from familiar import people as fpeople
from familiar.protocol import (
    CARD_MAX_WORDS,
    EXIT_FAILED,
    EXIT_OK,
    EXIT_REFUSED,
    MORNING_STAR,
    UNDERTOW,
    message,
    now_local,
)
from familiar.store import append_jsonl

KINDS = (UNDERTOW, MORNING_STAR)                        # the card kinds
FOLDERS = {UNDERTOW: "undertow", MORNING_STAR: "morning-star"}
SETTINGS = {UNDERTOW: "FAMILIAR_UNDERTOW_AT", MORNING_STAR: "FAMILIAR_MORNING_STAR_AT"}
REALM = "personal"
AGENT = "phosphor"
VECTORS = ("door", "talk", "person")
NIGHT_MODEL = "claude-opus-5-5"
NIGHT_EFFORT = "high"
NIGHT_MAX_OUTPUT = 32000                                # as the digest: a long day's thinking leaves room for the reply
MIN_WORDS = {UNDERTOW: 1500, MORNING_STAR: 300}   # words heard before the clock writes one: about 10 and 2 minutes
VECTOR_MAX_WORDS = 60
TICK = 5.0            # seconds between the night clock's looks
SETTLE = 10.0         # seconds a session is on the record before an Undertow shows in it
GRACE = 120.0         # seconds after a Start the Morning Star waits for a Threshold card to carry it
RETRY = 600.0         # seconds after a failed write before the clock tries again
MATERIAL_EVERY = 60.0  # seconds between the clock's counts of the words heard, while there are too few
ATTEMPTS = 3          # failed writes of one card a day before the clock stops trying (a server restart resets it)
LOOKBACK = 7          # days back a session left open may still run into the day that is read
TAIL_BYTES = 16384    # how much of a session file's end is read to find when its last line was heard

UNDERTOW_FRAME = """<familiar_undertow>
Today, {day}, Atin has been {where}with Familiar listening. Below is everything its microphone heard today so far
(speech-to-text: it has errors and does not say who is speaking), the cards put on his phone, and what he typed to
the agent. Times are local.
It is about dinner time. Find today's undertow: the one idea that several separate people circled today without
anyone naming it, and the word the room keeps reaching for (a word or short phrase heard again and again, in
different talks or conversations, that stands in for something not yet said).
Use only what was heard: never invent a speaker, a quote or a talk. Separate talks and conversations count as
separate people; one speaker saying it again does not. Lines marked [chatham] were said under the Chatham House rule:
use what was said, but name no one from those lines.
Reply with one JSON object and nothing else:
{{"idea": "<the idea, named plainly, in one sentence>", "word": "<the word or phrase, as it was heard>",
"text": "<the card Atin reads at dinner, under 40 words: the idea and the word, as a sentence he could say at the
table>"}}
If the day holds no such idea (too little was heard, or it was all one voice), reply NOTHING.
</familiar_undertow>"""

MORNING_STAR_FRAME = """<familiar_morning_star>
Yesterday, {day_from}, GregorOvich was in the room with Atin {where}through Familiar. Below is everything its
microphone heard (speech-to-text: it has errors and does not say who is speaking), the cards put on his phone, and
what he typed to the agent, then what he kept of yesterday's conversations when he kept any. Times are local.
After it: who was carded yesterday, the people here, and today's schedule ({day_for}), his picks marked when he
made any.
Write tonight's Morning Star: three vectors for today, each one sentence he can act on, under 30 words:
- door: a door from yesterday still open (a thread left hanging, a question nobody answered, a promise to follow
  up), with who and what as heard;
- talk: the talk today that answers something he asked or wondered yesterday: when, where, who, and what it answers;
- person: the person nobody introduced him to: someone in the people list he was not carded with yesterday who
  connects to what he cared about, and why.
Use only what was heard and what the lists say: never invent a talk, a person or a quote. Lines marked [chatham]
were said under the Chatham House rule: use what was said, but name no one from those lines (a door from one says
what, never who). A vector with nothing honest to say is null, and the card's text leaves it out without saying so.
Reply with one JSON object and nothing else:
{{"door": "...", "talk": "...", "person": "...", "text": "<the three as one card he reads at his first Start,
under 40 words>"}}
</familiar_morning_star>"""


class NotEnough(Exception):
    """Too little was heard to write one."""


class Failed(Exception):
    """The request failed, or its reply could not be read."""


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "event": f"night.{event}", **fields}), file=sys.stderr, flush=True)


# --- settings --------------------------------------------------------------------------------------------------------

def due_at(kind: str) -> dt.time | None:
    """When the clock writes `kind` each day: its setting as HH:MM local, or None (unset, empty or `off`). Raises
    ValueError on anything else (`serve` refuses to start)."""
    name = SETTINGS[kind]
    raw = (os.environ.get(name) or "").strip().lower()
    if raw in ("", "off"):
        return None
    try:
        hour, minute = (int(x) for x in raw.split(":"))
        return dt.time(hour, minute)
    except ValueError:
        raise ValueError(f"{name} must be HH:MM (local) or off: {raw!r}") from None


def check_settings() -> None:
    """Raises ValueError on a night setting that cannot be read."""
    for kind in KINDS:
        due_at(kind)
    clock.check()
    try:
        clock.now()                                       # nan or inf reads as a number, then cannot be a time
    except (ValueError, OverflowError, OSError):
        raise ValueError(f"FAMILIAR_CLOCK is not a time: {os.environ.get('FAMILIAR_CLOCK')!r}") from None
    night_config()


def night_config() -> fcanon.ListenerConfig:
    from hearth import config as hconfig
    from hearth import stones

    model = (os.environ.get("FAMILIAR_NIGHT_MODEL") or NIGHT_MODEL).strip()
    effort = (os.environ.get("FAMILIAR_NIGHT_EFFORT") or NIGHT_EFFORT).strip()
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_NIGHT_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    return fcanon.ListenerConfig(model=stones.resolve(model), effort=effort, max_output_tokens=NIGHT_MAX_OUTPUT)


# --- the files -------------------------------------------------------------------------------------------------------

def folder(kind: str) -> Path:
    return fcanon.familiar_home() / REALM / FOLDERS[kind]


def path(kind: str, day: str) -> Path:
    """`day` is the day the card is for: the Undertow's own day, the Morning Star's morning."""
    return folder(kind) / f"{day}.json"


def read(kind: str, day: str) -> dict[str, Any] | None:
    """The card written for `day`, or None (none, or a file that cannot be read)."""
    try:
        data = json.loads(path(kind, day).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def morning_star(day: str) -> dict[str, Any] | None:
    """The Morning Star for the morning of `day` (the Threshold card's seam), or None."""
    return read(MORNING_STAR, day)


def undertow(day: str) -> dict[str, Any] | None:
    return read(UNDERTOW, day)


def write(kind: str, day: str, record: dict[str, Any]) -> Path:
    p = path(kind, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, p)
    return p


def requests_path() -> Path:
    return fcanon.familiar_home() / REALM / "night" / "requests.jsonl"


def _rows(p: Path) -> list[dict[str, Any]]:
    """A JSON-lines file, leniently: a line being written (or any line that is not an object) is skipped."""
    try:
        text = p.read_text()
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
    return out


# --- what was heard --------------------------------------------------------------------------------------------------

def _day(day: str, delta: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=delta)).isoformat()


HEARD = {"transcript.jsonl": "emitted_at", "cards.jsonl": "emitted_at", "events.jsonl": "at"}   # file -> its time


def _visible(d: Path, name: str) -> list[dict[str, Any]]:
    """The rows of a session's file outside its no-AIs gaps (W15 Rules' `familiar.rules`, once on this branch): a
    gap is left out of everything the night cards read, its words not counted, its lines and cards not sent."""
    rows = _rows(d / name)
    rules = _optional("rules")
    return rows if rules is None else rules.visible(rows, rules.gaps(_rows(d / "events.jsonl")), HEARD[name])


def _last_at(p: Path) -> str:
    """When a session file's last line was heard (its `emitted_at` or `at`), read from its end: lines are appended in
    time order. "" when it has none."""
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    for line in reversed(tail.splitlines()):
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            if isinstance(row, dict) and (row.get("emitted_at") or row.get("at")):
                return str(row.get("emitted_at") or row.get("at"))
    return ""


def day_sessions(day: str) -> list[Path]:
    """The personal sessions with anything heard, shown or typed on `day` (local), in start order: that day's folders
    and earlier ones (up to LOOKBACK days back) still running into it. A session left open overnight keeps the folder
    of its start, so a day is read by when each line was heard, never by the folder."""
    root = fcanon.familiar_home() / REALM / "sessions"
    found = []
    for back in range(LOOKBACK, -1, -1):
        for meta in (root / _day(day, -back)).glob("*/session.json"):
            if back and not any(_last_at(meta.parent / name)[:10] >= day for name in HEARD):
                continue
            try:
                started = str(json.loads(meta.read_text()).get("started_at") or "")
            except (OSError, ValueError):
                continue
            found.append((started, meta.parent))
    return [d for _, d in sorted(found)]


def _day_rows(d: Path, name: str, day: str) -> list[dict[str, Any]]:
    """A session file's lines heard (cards shown, lines typed) on `day`, outside its no-AIs gaps."""
    return [r for r in _visible(d, name) if str(r.get(HEARD[name]) or "")[:10] == day]


def words_heard(day: str) -> int:
    """Words in the final transcript lines heard on `day` in the personal sessions, outside their no-AIs gaps."""
    return sum(len(str(r.get("text") or "").split()) for d in day_sessions(day)
               for r in _day_rows(d, "transcript.jsonl", day) if r.get("final", True))


def _day_view(day: str, into: Path) -> list[Path]:
    """Each personal session's lines of `day` (outside its no-AIs gaps) as a session folder under `into`, for the
    digest's renderer, its start and end clipped to the day when it ran past either."""
    out = []
    for d in day_sessions(day):
        files = {name: _day_rows(d, name, day) for name in HEARD}
        if not any(files.values()):
            continue
        try:
            meta = json.loads((d / "session.json").read_text())
        except (OSError, ValueError):
            continue
        times = sorted(str(r[HEARD[name]]) for name, rows in files.items() for r in rows)
        if str(meta.get("started_at") or "")[:10] < day:
            meta["started_at"] = times[0]
        if meta.get("stopped_at") and str(meta["stopped_at"])[:10] > day:
            meta["stopped_at"] = times[-1]
        view = into / d.name
        view.mkdir()
        (view / "session.json").write_text(json.dumps(meta, ensure_ascii=False))
        # (w13) Who spoke, as a model may read it (`digest.told`), from the session itself: its whole day of `speakers`
        # events, its rules and its own clock, none of which a day's view keeps. The view carries the outcome, a line
        # heard under the Chatham House rule with no speaker at all, and no `speakers` event to name it again.
        try:
            said = {str(r.get("id")): r for r in fdigest.told(d)}
        except Exception:                                 # not readable whole (a row that is no object, a file
            said = {}                                     # gone): no line of it is named, and its card still comes
        files["transcript.jsonl"] = [
            said.get(str(r.get("id"))) or {k: v for k, v in r.items() if k not in fdigest.VOICE}
            for r in files["transcript.jsonl"]]
        files["events.jsonl"] = [e for e in files["events.jsonl"] if e.get("kind") != "speakers"]
        for name, rows in files.items():
            (view / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        out.append(view)
    return out


def _carded(sessions: list[Path], day: str) -> list[str]:
    """Who was carded on `day` in these sessions, once each, as `Name (introduced)` or `Name (mentioned)`."""
    seen: dict[str, str] = {}
    for d in sessions:
        for c in _day_rows(d, "cards.jsonl", day):
            person = c.get("person") if c.get("kind") == "person" else None
            if isinstance(person, dict) and person.get("name"):
                name = str(person["name"])
                if seen.get(name) != "introduced":
                    seen[name] = str(c.get("heard") or "mentioned")
    return [f"{n} ({h})" for n, h in seen.items()]


def _clip(text: str, words: int) -> str:
    w = " ".join(str(text or "").split()).split(" ")
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


def _people_block(people: fpeople.People | None) -> str:
    """Who is here: everyone in the people file with what it says of them, attendees by their own profile line."""
    if people is None:
        return "(no people list)"
    lines = []
    for p in people.people:
        if fpeople.is_attendee(p):
            prof = fpeople.site_profile(p) or {}
            about = str(prof.get("line") or "")
        else:
            about = fpeople.text_field(p, "one_line")
        name = str(p.get("shown_as") or p.get("name"))
        lines.append(f"- {name}" + (f": {_clip(about, 30)}" if about.strip() else ""))
    return "\n".join(lines)


def _optional(name: str) -> Any:
    """A sibling module another seat builds (`myday`, `afterglow`, `rules`), or None while it is not on this branch."""
    import importlib

    try:
        return importlib.import_module(f"familiar.{name}")
    except ImportError:
        return None


def _programme_block(day: str) -> str | None:
    """(w14, W14 Day's seam) The programme of `day` with his picks marked, from `familiar.myday`; None when that is
    not here, cannot be read, or has nothing that day."""
    myday = _optional("myday")
    if myday is None:
        return None
    try:
        mine = myday.load().on(day)
        picked = {p.id for p in mine}
        programme = myday.programme()
        listed = {i.id for i in programme}
        rows = []
        for item in programme:
            if item.date != day:
                continue
            start = item.starts_at.astimezone(fpeople.TALK_ZONE)
            end = item.ends_at.astimezone(fpeople.TALK_ZONE) if item.ends_at else None
            when = start.strftime("%-I:%M %p") + (end.strftime("–%-I:%M %p") if end else "")
            parts = [when, item.stage, item.label, item.title if item.title != item.label else ""]
            rows.append(("- [his pick] " if item.id in picked else "- ") + " · ".join(x for x in parts if x))
        for item in mine:                            # his own items, not in the programme
            if item.id not in listed:
                start = item.starts_at.astimezone(fpeople.TALK_ZONE)
                rows.append(f"- [his pick] {start.strftime('%-I:%M %p')} · {item.label}")
    except Exception as e:  # noqa: BLE001 - another seat's file never fails the Morning Star
        log("programme_unavailable", error=repr(e))
        return None
    return "\n".join(rows) or None


def _kept_block(day: str) -> str | None:
    """(w14, W14 Afterglow's seam) What he kept of the day's conversations, from `familiar.afterglow.kept`; None when
    that is not here, cannot be read, or kept nothing."""
    afterglow = _optional("afterglow")
    if afterglow is None:
        return None
    try:
        rows = []
        for k in afterglow.kept(REALM, day):
            span = f"{str(k.get('from') or '')[11:16]}–{str(k.get('to') or '')[11:16]}"
            parts = [f"with {_str(k.get('who'))}" if _str(k.get("who")) else "",
                     f"glowed: {_str(k.get('glow'))}" if _str(k.get("glow")) else "",
                     f"open door: {_str(k.get('door'))}" if _str(k.get("door")) else ""]
            rows.append(f"- {span} " + "; ".join(x for x in parts if x))
    except Exception as e:  # noqa: BLE001 - another seat's file never fails the Morning Star
        log("kept_unavailable", error=repr(e))
        return None
    return "\n".join(rows) or None


def _schedule_block(people: fpeople.People | None, day: str) -> str:
    """The programme of `day` with his picks (W14 Day's), else the talks on `day` in the people file, in order of
    start, on the conference's clock."""
    programme = _programme_block(day)
    if programme is not None:
        return programme
    if people is None:
        return "(no schedule)"
    rows = []
    for p in people.people:
        for t in fpeople.talks(p):
            if t["starts_at"][:10] != day:
                continue
            start = dt.datetime.fromisoformat(t["starts_at"])
            end = dt.datetime.fromisoformat(t["ends_at"]) if t.get("ends_at") else None
            when = start.strftime("%-I:%M %p") + (end.strftime("–%-I:%M %p") if end else "")
            parts = [when, t.get("stage") or "", str(p.get("shown_as") or p.get("name")), t.get("title") or ""]
            desc = _clip(t.get("description") or "", 40)
            rows.append((t["starts_at"], " · ".join(x for x in parts if x) + (f": {desc}" if desc else "")))
    return "\n".join(f"- {r}" for _, r in sorted(rows)) or "(no talks listed for the day)"


def user_turn(kind: str, day: str, people: fpeople.People | None = None) -> str:
    """The request's user turn: the frame and what was heard (for the Morning Star, the day before's, then who was
    carded, the people and the day's schedule)."""
    where = fcanon.event()
    where = f"at {where} " if where else ""
    heard = day if kind == UNDERTOW else _day(day, -1)
    scratch = fcanon.familiar_home() / REALM / "night"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".day-", dir=scratch) as tmp:   # his words never leave his home
        views = _day_view(heard, Path(tmp))
        block = fdigest.sessions_block(views) if views else "(nothing was heard)"
    if kind == UNDERTOW:
        return UNDERTOW_FRAME.format(day=day, where=where) + "\n\n<sessions>\n" + block + "\n</sessions>"
    day_from = heard
    carded = _carded(day_sessions(day_from), day_from)
    kept = _kept_block(day_from)
    return (MORNING_STAR_FRAME.format(day_from=day_from, day_for=day, where=where)
            + "\n\n<sessions>\n" + block + "\n</sessions>"
            + (f"\n\n<kept_afterglows>\n{kept}\n</kept_afterglows>" if kept else "")
            + "\n\n<carded_yesterday>\n" + ("\n".join(f"- {c}" for c in carded) or "(no one)")
            + "\n</carded_yesterday>"
            + "\n\n<people>\n" + _people_block(people) + "\n</people>"
            + f"\n\n<schedule day=\"{day}\">\n" + _schedule_block(people, day) + "\n</schedule>")


# --- the reply -------------------------------------------------------------------------------------------------------

def parse_reply(text: str) -> dict[str, Any] | None:
    """The reply's first JSON object; None when it says NOTHING. Raises Failed when it holds neither."""
    decoder = json.JSONDecoder()
    raw = text or ""
    for i, ch in enumerate(raw):
        if ch != "{":
            continue
        with contextlib.suppress(ValueError):
            obj, _ = decoder.raw_decode(raw, i)
            if isinstance(obj, dict):
                return obj
    if raw.strip().strip(".").upper().startswith("NOTHING"):
        return None
    raise Failed("the reply is neither one JSON object nor NOTHING")


def _str(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def fit(text: str) -> str:
    """Under CARD_MAX_WORDS words: its whole sentences that fit, else its first words and an ellipsis."""
    words = text.split()
    if len(words) < CARD_MAX_WORDS:
        return text
    out: list[str] = []
    for sentence in text.replace("! ", "!\n").replace("? ", "?\n").replace(". ", ".\n").splitlines():
        if len(out) + len(sentence.split()) >= CARD_MAX_WORDS:
            break
        out += sentence.split()
    return " ".join(out) if out else " ".join(words[:CARD_MAX_WORDS - 2]) + "…"


def record_of(kind: str, day: str, reply: dict[str, Any] | None, row: dict[str, Any]) -> dict[str, Any] | None:
    """What is written for a reply: None when there is nothing to write (a Morning Star with no vector)."""
    base = {"written_at": now_local(), "agent": AGENT, "model": row["model"], "usd": row["usd"]}
    if kind == UNDERTOW:
        if reply is None:
            return {"day": day, **base, "nothing": True, "text": None}
        idea, word = _str(reply.get("idea")), _str(reply.get("word"))
        text = _str(reply.get("text")) or " ".join(x for x in (idea, f"The word: {word}." if word else "") if x)
        if not text:
            return {"day": day, **base, "nothing": True, "text": None}
        return {"day": day, **base, "idea": idea, "word": word, "text": fit(text)}
    if reply is None:
        return None
    vectors = [{"kind": k, "text": _clip(_str(reply.get(k)), VECTOR_MAX_WORDS)} for k in VECTORS if _str(reply.get(k))]
    if not vectors:
        return None
    text = _str(reply.get("text")) or " ".join(v["text"] for v in vectors)
    return {"for": day, "from": _day(day, -1), **base, "text": fit(text), "vectors": vectors}


# --- writing one -----------------------------------------------------------------------------------------------------

def _canon_path() -> Path:
    p = fcanon.agent_canon_path(AGENT)
    if p.exists():
        return p
    log("canon_fallback", missing=str(p))           # Phosphor's canon gone: GregorOvich's, never none
    return fcanon.private_canon_path()


def live_backend(config: fcanon.ListenerConfig):
    return fdigest.live_backend(config)


def compose(kind: str, day: str, backend=None, *, min_words: int | None = None) -> dict[str, Any] | None:
    """One request for `kind` on `day`, and the record of its reply (None: nothing to write). Writes the request row.
    Raises NotEnough when fewer than `min_words` words were heard, Failed when the request fails or cannot be read."""
    heard_day = day if kind == UNDERTOW else _day(day, -1)
    need = MIN_WORDS[kind] if min_words is None else min_words
    heard = words_heard(heard_day)
    if heard < max(1, need):
        raise NotEnough(f"{heard} words heard on {heard_day}, {need} wanted")
    config = night_config()
    people = None
    if kind == MORNING_STAR:
        try:
            people = fpeople.from_env()
        except ValueError as e:
            log("people_unavailable", error=str(e))
    canon = fcanon.load(_canon_path())
    try:
        turn = user_turn(kind, day, people)
    except ValueError:                                    # a line being appended as it was read: read once more
        time.sleep(0.2)
        turn = user_turn(kind, day, people)
    request = fcanon.build(canon, [{"role": "user", "content": turn}], config)
    backend = backend or live_backend(config)
    started = time.monotonic()
    answer = backend.call(request)
    row = fdigest.request_row(backend.model, answer.usage or {}, fcanon.system_sha256(canon))
    row.update(trigger=kind, day=day, ok=bool(answer.ok), latency_s=round(time.monotonic() - started, 3))
    requests_path().parent.mkdir(parents=True, exist_ok=True)
    append_jsonl(requests_path(), row)
    if not answer.ok:
        raise Failed(f"the request failed: {answer.reason}")
    return record_of(kind, day, parse_reply(answer.text), row)


# --- shown once ------------------------------------------------------------------------------------------------------

def _identity(kind: str, record: dict[str, Any]) -> tuple[str, str]:
    return kind, str(record.get("written_at") or "")


def card_detail(kind: str, record: dict[str, Any]) -> dict[str, Any]:
    """What a night card carries beside its text."""
    if kind == UNDERTOW:
        return {k: record.get(k) for k in ("day", "written_at", "idea", "word")}
    return {k: record.get(k) for k in ("for", "from", "written_at", "vectors")}


def carries(card: dict[str, Any], kind: str, record: dict[str, Any]) -> bool:
    """Whether `card` showed this record (by its `written_at`): a night card of it, or, for the Morning Star, a
    Threshold card that carried it in `day.morning_star` (W14 Day's: the record as read)."""
    written = record.get("written_at")
    detail = card.get(kind)
    if card.get("kind") == kind and isinstance(detail, dict) and detail.get("written_at") == written:
        return True
    carried = card["day"].get("morning_star") if kind == MORNING_STAR and isinstance(card.get("day"), dict) else None
    return isinstance(carried, dict) and carried.get("written_at") == written


def shown_path() -> Path:
    return fcanon.familiar_home() / REALM / "night" / "shown.jsonl"


def card_id(kind: str, record: dict[str, Any]) -> str:
    """A night card's id: the record's, the same on every try, in every session and after a restart."""
    written = hashlib.sha256(str(record.get("written_at") or "").encode()).hexdigest()[:10]
    return f"{kind}-{record.get('day') or record.get('for')}-{written}"


def night_card(kind: str, record: dict[str, Any]) -> dict[str, Any]:
    return message("card", id=card_id(kind, record), kind=kind, text=_str(record.get("text")), emitted_at=now_local(),
                   **{kind: card_detail(kind, record)})


def delivered(kind: str, record: dict[str, Any]) -> list[str]:
    """The ids the phone took this record under: rows of `personal/night/shown.jsonl`, each written only after a
    send the producer took, so a card stored but never received is not one."""
    return [str(r.get("card_id")) for r in _rows(shown_path())
            if r.get("kind") == kind and r.get("written_at") == record.get("written_at")]


def carried(record: dict[str, Any], day: str) -> list[str]:
    """The ids of the Threshold cards (W14 Day's) shown on `day`, in any personal session, that carried this Morning
    Star."""
    return [str(c.get("id")) for d in day_sessions(day) for c in _day_rows(d, "cards.jsonl", day)
            if c.get("kind") != MORNING_STAR and carries(c, MORNING_STAR, record)]


def shown_ids(kind: str, record: dict[str, Any], day: str) -> list[str]:
    """How this record reached him: the night cards the phone took, and (the Morning Star) the Threshold cards that
    carried it. By the record's identity, never by which session folder holds the card."""
    return delivered(kind, record) + (carried(record, day) if kind == MORNING_STAR else [])


def _when(ts: Any) -> float:
    try:
        return dt.datetime.fromisoformat(str(ts)).timestamp()
    except ValueError:
        return 0.0


# --- the night clock (in `serve`) ------------------------------------------------------------------------------------

class NightClock:
    """Writes each night card when it falls due and shows a written one once in the live personal session."""

    def __init__(self, hub: Any, backend_factory: Any = None):
        self.hub = hub
        self.at = {k: due_at(k) for k in KINDS}
        self.backend_factory = backend_factory
        self.writing: asyncio.Task | None = None
        self.attempts: dict[tuple[str, str], int] = {}
        self.next_look: dict[tuple[str, str], float] = {}
        self.short: dict[tuple[str, str], str] = {}  # the last "too little heard", logged once until it changes
        self.shown: set[tuple[str, str]] = set()
        self.since: dict[str, float] = {}          # session id -> monotonic time its current spell on screen began
        self.spell: dict[str, tuple[Any, dt.datetime]] = {}   # session id -> (its producer, the clock) at that start
        self.pending: dict[tuple[str, str], dict[str, Any]] = {}   # a card not yet shown: the same message each try
        self.lines: dict[str, int] = {}             # session id -> its lines heard at the last look
        self.held: set[tuple[str, str]] = set()    # records a send was held back for, logged once
        self.away: dict[Path, tuple[tuple[int, int], bool]] = {}   # a closed session's events -> left out by grace
        self.holding = False                       # a write waits while he is off the record, logged once
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        log("clock", undertow_at=_hm(self.at[UNDERTOW]), morning_star_at=_hm(self.at[MORNING_STAR]),
            simulated=bool(os.environ.get("FAMILIAR_CLOCK")))
        self.task = asyncio.get_running_loop().create_task(self.run())

    async def stop(self) -> None:
        for task in (self.task, self.writing):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    async def run(self) -> None:
        while True:
            await asyncio.sleep(TICK)
            try:
                await self.step()
            except Exception as e:  # noqa: BLE001 - the clock never stops for one bad look
                log("error", error=repr(e))

    async def step(self) -> None:
        now = clock.now()
        self.maybe_write(now)
        await self.maybe_show(now)

    # writing ------------------------------------------------------------------------------------------------------

    def maybe_write(self, now: dt.datetime) -> None:
        if self.writing is not None and not self.writing.done():
            return
        day, mono = now.date().isoformat(), time.monotonic()
        for kind in KINDS:
            at = self.at[kind]
            if at is None or now.time() < at or read(kind, day) is not None:
                continue
            key = (kind, day)
            if self.attempts.get(key, 0) >= ATTEMPTS or mono < self.next_look.get(key, 0.0):
                continue
            if self.off_record():                      # no request while he is off the record: looked at next tick
                if not self.holding:
                    self.holding = True
                    log("held", kind=kind, day=day, reason="off_record")
                return
            self.holding = False
            self.writing = asyncio.get_running_loop().create_task(self.write_one(kind, day))
            return

    def off_record(self) -> bool:
        """He is off the record: in a personal session open here, or in one the server closed because the phone stayed
        away (GRACE) while he was out, which a resume brings back still out, until a newer one is open."""
        lives = [live for live in list(self.hub.live.values()) if live.realm == REALM]
        if any(live.ai_out and not live.stopped for live in lives):
            return True
        newest = max((_when(live.meta.get("started_at")) for live in lives), default=0.0)
        open_ids = {live.sid for live in lives}
        root = fcanon.familiar_home() / REALM / "sessions"
        days = sorted((d for d in root.glob("*") if d.is_dir()), reverse=True)[:LOOKBACK + 1]
        for meta in (m for d in days for m in d.glob("*/session.json")):
            if meta.parent.name not in open_ids and self.out_by_grace(meta.parent, newest):
                return True
        return False

    def out_by_grace(self, d: Path, newest: float) -> bool:
        """A closed session that its last stop left off the record by grace (`server.ended_by_grace`, `ended_out`),
        begun after every session open now. Read once per state of its events file."""
        try:
            st = (d / "events.jsonl").stat()
        except OSError:
            return False
        key = (st.st_mtime_ns, st.st_size)
        if self.away.get(d, ((), False))[0] != key:
            from familiar import server as fserver  # the server's own reading; it imports this module
            from familiar.store import Session
            try:
                session = Session.open(d)
                self.away[d] = (key, fserver.ended_by_grace(session) and fserver.ended_out(session))
            except (OSError, ValueError, KeyError):
                self.away[d] = (key, False)
        if not self.away[d][1]:
            return False
        try:
            started = _when(json.loads((d / "session.json").read_text()).get("started_at"))
        except (OSError, ValueError):
            return False
        return started > newest

    async def write_one(self, kind: str, day: str) -> None:
        key = (kind, day)
        backend = self.backend_factory() if self.backend_factory else None
        log("writing", kind=kind, day=day)
        try:
            record = await _in_daemon(compose, kind, day, backend)
        except NotEnough as e:
            # The day's words grow until dinner; the day before's hardly do, so the Morning Star looks less often.
            self.next_look[key] = time.monotonic() + (MATERIAL_EVERY if kind == UNDERTOW else RETRY)
            if self.short.get(key) != str(e):
                self.short[key] = str(e)
                log("not_enough", kind=kind, day=day, why=str(e))
            return
        except Exception as e:  # noqa: BLE001 - a failed write is tried again later, a few times a day
            self.failed(key, "failed", error=str(e) or repr(e))
            return
        if record is None:
            self.failed(key, "empty")
            return
        if read(kind, day) is not None:                   # written by hand meanwhile: the first one written stands
            log("superseded", kind=kind, day=day)
            return
        try:
            p = write(kind, day, record)
        except OSError as e:                              # a full disk: counted, so it never buys a reply each tick
            self.failed(key, "failed", error=f"not written: {e}")
            return
        log("written", kind=kind, day=day, path=str(p), nothing=bool(record.get("nothing")), usd=record.get("usd"))

    def failed(self, key: tuple[str, str], event: str, **fields: Any) -> None:
        self.attempts[key] = self.attempts.get(key, 0) + 1
        self.next_look[key] = time.monotonic() + RETRY
        log(event, kind=key[0], day=key[1], attempt=self.attempts[key], **fields)

    # showing ------------------------------------------------------------------------------------------------------

    def eligible(self, live: Any) -> bool:
        return (live.realm == REALM and live.producer is not None and not live.ai_out and not live.stopping
                and not live.stopped)

    def newest(self) -> Any | None:
        """The newest personal session: the one on his phone's screen. An older one still open (an ended engine
        uploading what it recorded offline) is never shown a night card."""
        lives = [live for live in list(self.hub.live.values()) if live.realm == REALM]
        return max(lives, key=lambda live: _when(live.meta.get("started_at")), default=None)

    def ready(self, live: Any) -> bool:
        """Looked at again under the session's publishing lock, just before the send."""
        return self.eligible(live) and self.newest() is live

    async def maybe_show(self, now: dt.datetime) -> None:
        day, mono = now.date().isoformat(), time.monotonic()
        live = self.newest()
        if live is None or not self.eligible(live):
            self.since.clear()
            self.spell.clear()
            return
        spell, heard = self.spell.get(live.sid), getattr(live, "lines_heard", 0)
        before, self.lines = self.lines.get(live.sid, heard), {live.sid: heard}
        if (spell is None or spell[0] is not live.producer   # a Start, a resume, or back on the record
                or spell[1] < clock.morning(day) <= now and heard > before):   # on all night: first line from four
            self.since, self.spell = {live.sid: mono}, {live.sid: (live.producer, now)}
        for kind in KINDS:
            record = read(kind, day)
            if not record or record.get("nothing") or not _str(record.get("text")):
                continue
            ident = _identity(kind, record)
            if ident in self.shown or mono - self.since[live.sid] < (SETTLE if kind == UNDERTOW else GRACE):
                continue
            if kind == MORNING_STAR and self.spell[live.sid][1] < clock.morning(day):
                continue                                  # his morning: the first Start, resume or line from 04:00
            if shown_ids(kind, record, day):              # shown before this process, or carried by a Threshold
                self.shown.add(ident)
                continue
            msg = self.pending.setdefault(ident, night_card(kind, record))
            if msg["id"] in live.held_sent:               # sent to the phone now attached: its `rendered` is awaited
                continue
            drawn = functools.partial(self.drawn, ident, record, msg, live.sid, day)
            if not await live.show_night(msg, self.ready, drawn):
                if ident not in self.held:                # off the record, a newer session, or the send failed
                    self.held.add(ident)
                    log("not_taken", kind=kind, day=day, session=live.sid, card_id=msg["id"])
                return
            if ident not in self.shown:                   # (drawn already, in the same breath)
                log("sent", kind=kind, day=day, session=live.sid, card_id=msg["id"])

    def drawn(self, ident: tuple[str, str], record: dict[str, Any], msg: dict[str, Any], sid: str, day: str) -> None:
        """The phone reported a night card `rendered`: shown, once, recorded in shown.jsonl, never sent again."""
        if ident in self.shown:
            return
        kind = ident[0]
        try:
            shown_path().parent.mkdir(parents=True, exist_ok=True)
            append_jsonl(shown_path(), {"kind": kind, "written_at": record.get("written_at"), "card_id": msg["id"],
                                        "session": sid, "at": now_local()})
        except OSError as e:
            log("error", error=f"shown.jsonl not written: {e}")
        self.shown.add(ident)
        self.pending.pop(ident, None)
        log("shown", kind=kind, day=day, session=sid, card_id=msg["id"])


async def _in_daemon(fn: Any, *args: Any) -> Any:
    """`fn(*args)` on a daemon thread of its own: a request still under way when the server stops never holds up its
    exit (asyncio.run waits for its executor's threads; the deploy would wait its stop timeout, then kill)."""
    loop = asyncio.get_running_loop()
    done: asyncio.Future = loop.create_future()

    def settle(result: Any, error: BaseException | None) -> None:
        if not done.done():
            done.set_exception(error) if error is not None else done.set_result(result)

    def run() -> None:
        try:
            result, error = fn(*args), None
        except BaseException as e:  # noqa: BLE001 - handed to the waiting task, whatever it is
            result, error = None, e
        with contextlib.suppress(RuntimeError):         # the loop closed meanwhile: nobody waits for it
            loop.call_soon_threadsafe(settle, result, error)

    threading.Thread(target=run, name="familiar-night", daemon=True).start()
    return await done


def _hm(t: dt.time | None) -> str:
    return t.strftime("%H:%M") if t else "off"


# --- `familiar night` ------------------------------------------------------------------------------------------------

def default_day(what: str, now: dt.datetime) -> str:
    """The Undertow's: today. The Morning Star's: the next morning (today before noon, else tomorrow)."""
    today = now.date().isoformat()
    if what == UNDERTOW or now.hour < 12:
        return today
    return _day(today, 1)


def status(day: str) -> dict[str, Any]:
    out: dict[str, Any] = {"now": clock.now().isoformat(timespec="seconds"),
                           "undertow_at": _hm(due_at(UNDERTOW)), "morning_star_at": _hm(due_at(MORNING_STAR)),
                           "model": night_config().model, "canon": str(_canon_path())}
    for kind, d in ((UNDERTOW, day), (MORNING_STAR, day), (MORNING_STAR, _day(day, 1))):
        rec = read(kind, d)
        label = f"{kind}:{d}"
        out[label] = None if rec is None else {**rec, "shown": shown_ids(kind, rec, d)}
    return out


DEPLOY_ROOT = Path(__file__).resolve().parents[2]   # a deployed app: <root>/app-<sha>/familiar/night.py
DEPLOY_SETTINGS = ("FAMILIAR_HOME", "FAMILIAR_PEOPLE", "FAMILIAR_EVENT", "FAMILIAR_CANON_PHOSPHOR",
                   "FAMILIAR_CANON_PRIVATE", "FAMILIAR_KEY_FILE", "FAMILIAR_NIGHT_MODEL", "FAMILIAR_NIGHT_EFFORT")
SERVE_DEFAULT = re.compile(r'^export (FAMILIAR_[A-Z_]+)="\$\{\1:-([^}"]*)\}"', re.M)


def deploy_settings(root: Path | None = None) -> dict[str, str]:
    """What the deployed server reads, for a night card written by hand there: each setting from the deploy's
    deploy.json (`home`, then its `env`), else serve.sh's own default. {} outside a deploy."""
    root = root or DEPLOY_ROOT
    try:
        meta = json.loads((root / "deploy.json").read_text())
        serve = (root / "serve.sh").read_text()
    except (OSError, ValueError):
        return {}
    env = meta.get("env") if isinstance(meta, dict) and isinstance(meta.get("env"), dict) else {}
    defaults = {m.group(1): m.group(2).replace("$HOME", str(Path.home())) for m in SERVE_DEFAULT.finditer(serve)}
    found = {}
    for name in DEPLOY_SETTINGS:
        value = meta.get("home") if name == "FAMILIAR_HOME" else None
        value = value or env.get(name) or defaults.get(name)
        if value:
            found[name] = str(value)
    return found


def night_main(args: argparse.Namespace, backend=None) -> int:
    for name, value in deploy_settings().items():     # by hand on Atlas: the server's own people, event and canon
        os.environ.setdefault(name, value)
    try:
        check_settings()
    except ValueError as e:
        print(f"familiar night: {e}", file=sys.stderr)
        return EXIT_FAILED
    now = clock.now()
    what = {"undertow": UNDERTOW, "morning-star": MORNING_STAR}.get(args.what)
    day = args.day or default_day(what or UNDERTOW, now)
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        print(f"familiar night: --day must be YYYY-MM-DD, not {day!r}", file=sys.stderr)
        return EXIT_FAILED
    if what is None:
        print(json.dumps(status(day), ensure_ascii=False))
        return EXIT_OK
    if what == MORNING_STAR and not args.dry and not os.environ.get("FAMILIAR_PEOPLE"):
        print("familiar night: no people file (FAMILIAR_PEOPLE, or the deploy's): a Morning Star written now would "
              "stand without its people and schedule, and the clock would not write a proper one; --print to try it",
              file=sys.stderr)
        return EXIT_REFUSED
    old = read(what, day)
    if old is not None and not args.again and not args.dry:
        print(f"familiar night: the {args.what} for {day} was written at {old.get('written_at')} "
              f"({path(what, day)}); --again writes it anew, and the new one shows once more", file=sys.stderr)
        return EXIT_REFUSED
    try:
        record = compose(what, day, backend, min_words=1)
    except (NotEnough, Failed) as e:
        print(f"familiar night: {e}", file=sys.stderr)
        return EXIT_FAILED
    except Exception as e:  # noqa: BLE001 - no key, no canon: say so and fail
        print(f"familiar night: {e!r}", file=sys.stderr)
        return EXIT_FAILED
    if record is None:
        print(f"familiar night: the reply had no vector; nothing written for {day}", file=sys.stderr)
        return EXIT_FAILED
    if args.dry:
        print(json.dumps({**record, "written": None}, ensure_ascii=False))
        return EXIT_OK
    p = write(what, day, record)
    log("written", kind=what, day=day, path=str(p), by="hand", nothing=bool(record.get("nothing")))
    print(json.dumps({**record, "written": str(p)}, ensure_ascii=False))
    return EXIT_OK
