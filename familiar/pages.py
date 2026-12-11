"""Talk pages (w14, seat W14 Pages Build): after a talk Atin attended, one page that captures it, at an unguessable
address he can show as a QR code (Atin, Dec 2, 10:38 PM: "Really cool HTML pages that capture summaries of that talk
that are only available to other people that are at the event"; 11:27 to 11:30 PM: build it for the weekend, hosted
at pages.example.org under an unguessable token, the Datasheet look, the foot says whether the speaker has seen it,
questions from the room by their text with the asker never named, nothing to the organisers).

A page is made from one attended-talk record (W14 Talks, `$FAMILIAR_HOME/personal/attended/<id>.json`), read as
plain JSON, once the talk has ended and he is out of it (`finished`), unless he said it was not his (`kept` false):

    record -> one composing request (Opus; the model writes JSON, never HTML) -> the checks -> a fixed template
           -> private.html (his copy, with what the page was unsure of), page.html (the copy a reader gets), page.txt

A page that fails a check is never made: the model is asked once more with what failed, and a second failure is
recorded with its reasons. Everything lives under `$FAMILIAR_HOME/personal/pages/<record id>/`. A page goes on the
host (a Cloudflare Worker, `cloudflare/pages/`) only when he shares it; taking it down is for good.

FAMILIAR_PAGES: `on` (pages and a card when one is ready), `quiet` (pages only), unset or `off` (nothing).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import datetime as dt
import fcntl
import html
import json
import os
import re
import secrets
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from familiar import clock
from familiar.protocol import now_local
from familiar.store import append_jsonl, read_jsonl, realm_root

SWITCH_ENV = "FAMILIAR_PAGES"
VALUES = ("on", "quiet", "off", "")
MODEL_ENV, DEFAULT_MODEL = "FAMILIAR_PAGES_MODEL", "claude-opus-5-5"
EFFORT_ENV, DEFAULT_EFFORT = "FAMILIAR_PAGES_EFFORT", "high"
HOST_ENV = "FAMILIAR_PAGES_HOST"                       # https://pages.example.org once Atin says go; unset: no sharing
KEY_ENV, DEFAULT_KEY = "FAMILIAR_PAGES_KEY_FILE", "~/.gregorovich/familiar-pages.env"   # PAGES_ADMIN_TOKEN=...
PER_HOUR_ENV, DEFAULT_PER_HOUR = "FAMILIAR_PAGES_PER_HOUR", 6
EVENT_ENV = "FAMILIAR_EVENT"
FOLDER, ATTENDED = "pages", "attended"
CARD_KIND = "page"
CARDS_PER_HOUR = 4                 # a talk is at least 15 minutes, so this is never the limit in a real day
EXPIRE_DAYS = 14                   # a shared page the speaker has not seen comes down this long after the talk
SCAN_S = 30.0
MIN_WORDS = 120                    # fewer words heard on the record than this: no page (too little to be fair to it)
TRIES = 3                          # a request that fails in transit is tried again on a later pass, this many in all
RETRY_S = 120.0                    # the least wait before a page whose request failed in transit is tried again
STALE_S = 1200.0                   # `composing` this long (past the client's 900 s): the server stopped; once more
CHECK_ENV = "FAMILIAR_PAGES_CHECK"  # (D3) on: a page's transcript is checked against the talk it names, first
CHECK_EFFORT = "medium"             # (D3) the check's effort, on the page's model
CHECK_AROUND_S = 30 * 60.0          # (D3) the programme's talks this near the heard stretch are the check's others
CHECK_TRIGGER = "page_check"        # (D3) the check's rows in requests.jsonl (not counted by the hourly ceiling)
VERDICTS = ("named", "other", "neither", "unclear")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
KIT = Path(__file__).resolve().parent / "pagekit"
WHO = {"stage": "STAGE", "room": "ROOM"}
WHY = {"not_there": "Atin was not in the room", "not_recorded": "not recorded",
       "left_out": "left out at the speaker's word", "ai_free": "off the record",
       "no_talk": "no talk was under way"}           # (w22 T1b) the room said so: a meal, a hallway, a break
GAP_LABEL = {"left_out": "Left out at the speaker's word", "ai_free": "Not recorded", "not_recorded": "Not recorded",
             "not_there": "Not heard", "no_talk": "No talk"}
LIMITS = {"five_words": 22, "line_words": 25, "asked_words": 45, "answer_words": 60, "body_words": 60,
          "page_words": 1100}


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "event": f"pages_{event}", **fields}, ensure_ascii=False), file=sys.stderr,
          flush=True)


# --- configuration ------------------------------------------------------------------------------------------------

def mode() -> str:
    """`on`, `quiet` or `off` (FAMILIAR_PAGES; unset is off). Raises ValueError for any other value."""
    value = (os.environ.get(SWITCH_ENV) or "").strip().lower()
    if value not in VALUES:
        raise ValueError(f"{SWITCH_ENV} must be one of on, quiet, off (got {value!r})")
    return value or "off"


def per_hour() -> int:
    raw = (os.environ.get(PER_HOUR_ENV) or "").strip()
    try:
        value = int(raw) if raw else DEFAULT_PER_HOUR
    except ValueError:
        raise ValueError(f"{PER_HOUR_ENV} must be 0, or a whole number from 2 to 60 (got {raw!r})") from None
    if not (value == 0 or 2 <= value <= 60):                       # a page may take two calls: 1 would make none
        raise ValueError(f"{PER_HOUR_ENV} must be 0, or a whole number from 2 to 60 (got {raw!r})")
    return value


def host() -> str | None:
    """The public base (scheme and host, no path), or None when sharing is not set up. Raises ValueError for a value
    that is not an https origin (plain http only to this machine: the admin key never crosses a network in clear)."""
    raw = (os.environ.get(HOST_ENV) or "").strip().rstrip("/")
    if not raw:
        return None
    if not (re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?", raw)
            or re.fullmatch(r"http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?", raw)):
        raise ValueError(f"{HOST_ENV} must be an origin like https://pages.example.org (got {raw!r})")
    return raw


def check_on() -> bool:
    """(D3) Whether a page's transcript is checked against the talk it names before the page is composed
    (FAMILIAR_PAGES_CHECK `on`; unset or `off`: as before). Raises ValueError for any other value."""
    value = (os.environ.get(CHECK_ENV) or "").strip().lower()
    if value not in ("on", "off", ""):
        raise ValueError(f"{CHECK_ENV} must be on or off (got {value!r})")
    return value == "on"


def check() -> None:
    """Raises ValueError for a setting `serve` must refuse to start with."""
    mode()
    per_hour()
    host()
    check_on()
    clock.check()


def model() -> tuple[str, str]:
    return ((os.environ.get(MODEL_ENV) or DEFAULT_MODEL).strip(),
            (os.environ.get(EFFORT_ENV) or DEFAULT_EFFORT).strip())


def admin_token() -> str | None:
    path = Path(os.environ.get(KEY_ENV) or DEFAULT_KEY).expanduser()
    try:
        m = re.search(r"PAGES_ADMIN_TOKEN\s*=\s*['\"]?([^'\"\s]+)", path.read_text())
    except OSError:
        m = None
    return m.group(1) if m else (os.environ.get("PAGES_ADMIN_TOKEN") or None)


def folder(home: Path | None = None) -> Path:
    return realm_root("personal", home) / FOLDER


# --- time ---------------------------------------------------------------------------------------------------------

def _epoch(value: Any) -> float | None:
    try:
        moment = dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def _epoch_in(value: Any, zone: dt.tzinfo) -> float | None:
    """`_epoch`, with a time that carries no zone read in `zone`."""
    try:
        moment = dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=zone)).timestamp()


def _zone(value: Any) -> dt.tzinfo:
    try:
        moment = dt.datetime.fromisoformat(str(value))
    except ValueError:
        moment = None
    return (moment.tzinfo if moment and moment.tzinfo else None) or dt.datetime.now().astimezone().tzinfo


def hm(epoch: float, zone: dt.tzinfo, ampm: bool = True) -> str:
    at = dt.datetime.fromtimestamp(epoch, zone)
    return f"{at.hour % 12 or 12}:{at.minute:02d}" + ((" AM" if at.hour < 12 else " PM") if ampm else "")


def mmss(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 60:02d}:{s % 60:02d}"


def secs(stamp: Any) -> int | None:
    """`mm:ss` or `h:mm:ss` (brackets allowed) to seconds; None when it is not a stamp."""
    m = re.fullmatch(r"\[?(?:(\d+):)?(\d{1,3}):(\d{2})\]?", str(stamp or "").strip())
    if not m:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


# --- what a page is made from -------------------------------------------------------------------------------------

CHATHAM_LINE = "Chatham House: no names"


WITHHELD = "(name withheld)"


def chatham(record: dict[str, Any]) -> bool:
    """A talk under the conference's Chatham House rule (the Captain, Thu Dec 3, 12:06 AM). The attended
    record's top-level `chatham` says so (W15 Rules' line in PROTOCOL.md): W14 Talks writes false, W15 Rules sets it
    true. It fails closed (the Captain and the Merge Captain): only `chatham: false` lets a page name its speaker."""
    return record.get("chatham") is not False


HONORIFICS = frozenset({"dr", "mr", "mrs", "ms", "mx", "prof", "phd", "md", "jr", "sr", "ii", "iii", "iv", "esq"})


# Letters NFKD leaves whole, read as the ear and an English keyboard write them (Søren as Soren, Łukasz as Lukasz).
_PLAIN = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i", "ħ": "h",
                        "ŧ": "t", "ƒ": "f", "ə": "a",
                        # Cyrillic and Greek letters that look Latin: a name spelt with one reads as the name. Keys
                        # are lowercase only (fold casefolds first), so a name folds the same in any case; where a
                        # Greek capital and its small letter look unlike (Ν/ν, Η/η, Υ/υ), the small letter's look.
                        "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "һ": "h", "о": "o", "р": "p",
                        "с": "c", "т": "t", "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ԛ": "q",
                        "ԝ": "w", "ӏ": "l", "ɡ": "g", "α": "a", "β": "b", "ε": "e", "ζ": "z", "η": "n", "ι": "i",
                        "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x"})
# Apostrophes Unicode counts as letters (U+02BC, the okina U+02BB and their like): splits, as ' and ’ are.
_MARKS = frozenset("ʼʻʽʹʺˈ")


def fold(text: str) -> str:
    """The one normaliser for names under the Chatham House rule: Unicode NFKD, accents dropped, invisible format
    characters (a soft hyphen, a zero-width space or joiner, a word joiner) dropped, casefolded, then the letters NFKD
    leaves whole and the look-alikes made plain (`_PLAIN`, lowercase keys: the same word in any case folds the same)."""
    return "".join(c for c in unicodedata.normalize("NFKD", text)
                   if not unicodedata.combining(c) and unicodedata.category(c) != "Cf").casefold().translate(_PLAIN)


def _letter(ch: str) -> bool:
    """A letter, an accent on one, or an invisible format character (which never splits a word: "Love\u00adlace")."""
    if ch in _MARKS:
        return False
    return ch.isalpha() or unicodedata.category(ch)[0] == "M" or unicodedata.category(ch) == "Cf"


def name_tokens(text: str) -> list[tuple[int, int, str]]:
    """Each run of letters in `text` (with their accents), as (start, end, folded): every other character, an
    apostrophe of any form, a quote, a bracket, a hyphen, a dot or an @ included, splits. Names and texts alike."""
    out, i, n = [], 0, len(text)
    while i < n:
        if _letter(text[i]):
            j = i + 1
            while j < n and _letter(text[j]):
                j += 1
            folded = fold(text[i:j])
            if folded:                                         # invisibles alone are no word
                out.append((i, j, folded))
            i = j
        else:
            i += 1
    return out


def _plural_of(word: str, forms: set[str]) -> bool:
    """Whether a folded word is a form of a name in the plural ("Lovelaces", "Joneses"): a stem of three letters or
    more. Privacy first: "prices" for a speaker named Price is withheld too."""
    return len(word) >= 4 and word.endswith("s") and (
        word[:-1] in forms and len(word) - 1 >= 3 or word.endswith("es") and len(word) - 2 >= 3 and word[:-2] in forms)


_JOIN = re.compile(r"[\s'’ʼʻʽʹ‘\"“”().,\-‐‑–]{0,4}")


_RUN = re.compile(r"[\s'’ʼʻʽʹ‘\-‐‑–]{0,3}")


def _beside(text: str, a: tuple[int, int, str], b: tuple[int, int, str], *, tight: bool = False) -> bool:
    """Whether two words of `text` stand side by side in a name (a space, an apostrophe, a hyphen, a dot between);
    `tight`: as one name's pieces do ("De Vries", "Mc-Coy"), never across a stop or a comma ("as. If")."""
    between = "".join(c for c in text[a[1]:b[0]] if unicodedata.category(c) != "Cf")
    return (_RUN if tight else _JOIN).fullmatch(between) is not None


def visible(name: str, text: str) -> str:
    """What a reader can see of a form, for the check of its words: an HTML page's text and the words of its content,
    title, alt and aria-label attributes (never its tags, classes or styles); a JSON form's values, never its keys or
    the server's own ids and addresses; any other form as it is. Links are checked in the form as written."""
    if name.endswith(".html"):
        text = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", text)
        said = re.findall(r'(?i)\b(?:content|title|alt|aria-label)="([^"]*)"', text)
        return html.unescape(re.sub(r"<[^>]*>", " ", text) + " " + " ".join(said))
    if name.endswith(".json") or name == "the API":
        try:
            value = json.loads(text)
        except ValueError:
            return text
        out: list[str] = []

        def walk(v: Any) -> None:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, dict):
                for k, x in v.items():
                    if k not in OURS:
                        walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(value)
        return "\n".join(out)
    return text


OURS = frozenset({"token", "url", "card_id", "card_keys", "carded_key", "card_session", "model"})


_TAG = re.compile(r"</?[A-Za-z][^<>]*>")


def _text(value: Any) -> str:
    """A source text as read: HTML tags dropped and entities decoded ("De <i>Vries</i>" is De Vries, "Mc&nbsp;Tavish" is
    McTavish, "R&amp;D" is R&D), trimmed. A "<" that opens no tag ("x < y") stays."""
    return html.unescape(_TAG.sub("", str(value or ""))).strip()


Heard = dict[str, "list[tuple[float, float]] | None"]   # (w22 T1b) session id -> where its lines may come from


def heard_of(record: dict[str, Any]) -> Heard:
    """(w22 T1b) A source.json's `heard` as the page was made (every line kept in it lies inside them), for every
    session alike (`*`); none when it has none (the room said nothing in its sessions)."""
    out: list[tuple[float, float]] = []
    for x in record.get("heard") or [] if isinstance(record.get("heard"), list) else []:
        a, b = (_epoch(x[0]), _epoch(x[1])) if isinstance(x, (list, tuple)) and len(x) == 2 else (None, None)
        if a is not None and b is not None and b >= a:
            out.append((a, b))
    return {"*": sorted(out)} if out else {}


def heard_by_session(record: dict[str, Any], home: Path | None = None, unnamed: bool = True) -> Heard:
    """(w22 T1b) Per session of the record's visits, where its lines may reach a page, talk clock epochs: None when the
    room said nothing in it (T1's `room_talk` events: everything as before); else the stretches it said this talk may
    have been on (`talks.room_on`: one it heard, its question time, talk mode his START on this talk began and the
    room's word of no talk that START holds against; an open one runs on), so everything before its first word,
    after it heard one end and after his END is left out. One session's word never cuts another's
    lines (Astra and Merge's verifier of 14220ae8, items 1, 6, 7). A session whose events cannot be read gives none
    (logged); a line of them that cannot be read is passed over. *(D3)* A record moved from another talk (by the check
    or by hand) counts his START on that talk as on this one (Astra on 51c3fc27, item 1). *(D3)* With `unnamed` false,
    a talk the room heard naming none (parallel talks on) counts for nothing, as if unsaid (`talks.room_segments`)."""
    from familiar import talks as ftalks
    out: Heard = {}
    talk = record.get("talk")
    ref = talk.get("schedule_id") if isinstance(talk, dict) and isinstance(talk.get("schedule_id"), str) else None
    ends = _epoch(talk.get("ends_at")) if isinstance(talk, dict) else None
    starts = _epoch(talk.get("starts_at")) if isinstance(talk, dict) else None
    was = refiled_ref(record, home)
    sids = sorted({str(v.get("session")) for v in record.get("visits") or [] if isinstance(v, dict)
                   and isinstance(v.get("session"), str)})
    for sid in sids:
        if not ID_RE.match(sid):
            out[sid] = []                              # never read outside the sessions: nothing of it is used
            continue
        rows: list[dict[str, Any]] = []
        try:
            for path in sorted((realm_root("personal", home) / "sessions").glob(f"*/{sid}/events.jsonl")):
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    with contextlib.suppress(ValueError):
                        row = json.loads(line) if line.strip() else None
                        if isinstance(row, dict) and row.get("kind") == ftalks.ROOM_EVENT:
                            rows.append(row)
        except OSError as e:
            log("room_unread", record=str(record.get("id")), session=sid, error=type(e).__name__)
            out[sid] = []
            continue
        said = ftalks.room_segments(rows, unnamed)
        on = ftalks.room_on(said, ref, ends, starts) if said else None
        if on is not None and was is not None and was != ref:
            on = _merged(on + ftalks.room_on(said, was, ends, starts))
        out[sid] = on
    return out


def refiled_ref(record: dict[str, Any], home: Path | None = None) -> str | None:
    """(D3) The schedule id of the talk a record was moved from (its `refiled_from` record's), or None."""
    from familiar import attended as fattended
    rid = record.get("refiled_from")
    if not isinstance(rid, str) or not ID_RE.match(rid):
        return None
    talk = (fattended.load(fattended.folder(home) / f"{rid}.json") or {}).get("talk") or {}
    return talk.get("schedule_id") if isinstance(talk.get("schedule_id"), str) else None


def _merged(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(x for x in spans if x[1] > x[0]):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _less(t0: float, t1: float, cut: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """What is left of `t0` to `t1` without the stretches `cut` (merged, in order)."""
    out, edge = [], t0
    for a, b in cut:
        if a > edge:
            out.append((edge, min(a, t1)))
        edge = max(edge, b)
    if edge < t1:
        out.append((edge, t1))
    return [(a, b) for a, b in out if b > a]


def _inside(a: float, b: float, spans: list[tuple[float, float]]) -> bool:
    """Whether `a` to `b` lies inside one of `spans` (a second's rounding either side)."""
    return any(x - 1 <= a and b <= y + 1 for x, y in spans)


class Source:
    """One attended-talk record, read as W14 Talks writes it (PROTOCOL.md, "The talks he attended"): the talk as the
    programme names it, when he was there, the lines heard, the stretches not heard, and the agents' talk cards. The
    page covers the stretch from when he arrived (never before the talk began: the stage only) to when he left, less
    every stretch not heard: a line or talk card inside one never reaches the request or the checks.

    *(w22 T1b)* `heard` (`heard_by_session`): per session, where its lines may come from. Once the room has said
    anything in a session, a line or talk card of that session reaches the page only from a stretch it said a talk
    was on (his tap's included), never before its first word, after it heard one end, or after his END; a session it
    said nothing in keeps its visits as before. The page spans what some session may use (never cut to the slot when
    the room heard the talk begin early), and a stretch none may use is a gap, `no_talk`. A source.json keeps them as
    `heard` (for every session), so a render agrees."""

    def __init__(self, record: dict[str, Any], people: dict[str, dict[str, Any]] | None = None,
                 heard: Heard | None = None):
        talk = record.get("talk") or {}
        self.record = record
        self.id = str(record["id"])
        self.zone = _zone(talk.get("starts_at"))
        self.starts = _epoch(talk.get("starts_at"))
        self.ends = _epoch(talk.get("ends_at"))
        if self.starts is None or self.ends is None:
            raise ValueError(f"record {self.id}: the talk has no starts_at or ends_at")
        self.speakers = []
        for sp in talk.get("speakers") or []:
            if not isinstance(sp, dict) or not str(sp.get("name") or "").strip():
                continue
            links = [ln for ln in (sp.get("links") or []) if isinstance(ln, dict) and _http(ln.get("url"))]
            if not links and people and sp.get("slug") in people:
                links = [ln for ln in people[sp["slug"]].get("links") or []
                         if isinstance(ln, dict) and _http(ln.get("url"))]
            self.speakers.append({"name": str(sp["name"]).strip(), "slug": sp.get("slug"), "links": _dedupe(links)})
        # Under the Chatham House rule nothing names the speaker, in any field of any form: the request, the page, its
        # text, page.json, source.json, the API and the card. Their names and links are kept here only to withhold
        # them and to check every form against.
        self.chatham = chatham(record)
        self.hidden: list[str] = []
        self.hidden_links: list[str] = []
        self.forms: set[str] = set()
        self.initials: set[str] = set()
        if self.chatham:
            self.hidden = [sp["name"] for sp in self.speakers] + [str(x) for x in record.get("hidden") or []
                                                                  if isinstance(x, str)]
            for sp in talk.get("speakers") or []:                  # every way the ear or the programme writes them
                if not isinstance(sp, dict):
                    continue
                for person in (sp, (people or {}).get(sp.get("slug")) or {}):
                    said = person.get("sounds_like")
                    self.hidden += [str(x) for x in (said if isinstance(said, list) else []) if isinstance(x, str)]
                    self.hidden += [str(person[k]) for k in ("name", "docs_name") if isinstance(person.get(k), str)]
            for name in self.hidden:
                parts = [f for _, _, f in name_tokens(name) if f not in HONORIFICS]
                self.initials |= {f for f in parts if len(f) == 1}
                self.forms |= {"".join(parts[a:b]) for a in range(len(parts)) for b in range(a + 1, len(parts) + 1)
                               if len("".join(parts[a:b])) >= 2}
            self.hidden_links = [re.sub(r"^https?://(www\.)?", "", ln["url"]).rstrip("/").lower()
                                 for sp in self.speakers for ln in sp["links"]]
            self.speakers = []
        self.title = self.withhold(_text(talk.get("title"))) or "Untitled talk"
        self.track = self.withhold(_text(talk.get("track")))
        self.stage = self.withhold(_text(talk.get("stage")))
        arrived = _epoch(record.get("arrived_at")) or self.starts
        left = _epoch(record.get("left_at")) or self.ends
        # (w22 T1b) where each session's lines may come from (`heard_by_session`; a source.json's `heard` for all):
        # a session the room said nothing in, its visits; the page spans what some session may use, and no more
        self.heard_by: Heard = heard if heard is not None else heard_of(record)
        self.restricted = any(v is not None for v in self.heard_by.values())
        rooms = bool(self.heard_by.get("*")) or any(isinstance(v, dict) and v.get("source") == "room"
                                                    for v in record.get("visits") or [])
        self.t0 = arrived if rooms else max(arrived, self.starts)   # (w22 T1b) a talk the room heard begin early
        self.t1 = max(left, self.t0)
        self.usable_spans: list[tuple[float, float]] = []   # (w22 T1b) what of the span may be used, restricted
        holes: list[tuple[float, float]] = []
        if self.restricted:
            usable_: list[tuple[float, float]] = []
            for sid, spans in self.heard_by.items():
                there = [(a, _epoch(v.get("left_at")) or self.t1) for v in record.get("visits") or []
                         if isinstance(v, dict) and (sid == "*" or v.get("session") == sid)
                         and (a := _epoch(v.get("arrived_at"))) is not None]
                if spans is None:                      # a session the room said nothing in: its visits, as before
                    usable_ += there
                elif sid == "*":                       # a source.json's, as the page was made
                    usable_ += spans
                else:                                  # where the room said a talk was on, while he was there
                    usable_ += [(max(a, x), min(b, y)) for a, b in spans for x, y in there if a < y and b > x]
            self.usable_spans = [(max(a, self.t0), min(b, self.t1)) for a, b in _merged(usable_)
                                 if a < self.t1 and b > self.t0]
            if self.usable_spans:
                self.t0, self.t1 = self.usable_spans[0][0], self.usable_spans[-1][1]
                holes = _less(self.t0, self.t1, self.usable_spans)
        self.blank = self.restricted and not self.usable_spans   # nothing of it may be used: no line reaches it
        self.arrived = max(arrived, self.t0)
        self.late = not rooms and self.arrived > self.starts + 120
        self.total = int(round(self.t1 - self.t0))
        self.gaps = []
        for g in record.get("gaps") or []:
            if not isinstance(g, dict):
                continue
            # A time with no zone is the talk's; a start or end that cannot be read reaches the window's edge, so a
            # stretch left out is never let in by a time it does not carry (it fails closed).
            a, b = _epoch_in(g.get("start"), self.zone), _epoch_in(g.get("end"), self.zone)
            a, b = self.t0 if a is None else a, self.t1 if b is None else b
            a, b = max(a, self.t0) - self.t0, min(b, self.t1) - self.t0
            if b - a >= 5:
                self.gaps.append({"start": a, "end": b, "why": g.get("why") if g.get("why") in WHY else "not_recorded"})
        # (w22 T1b) where no session may use anything, and no other stretch not heard says why: no talk was under way
        told = _merged([(self.t0 + g["start"], self.t0 + g["end"]) for g in self.gaps])
        self.gaps += [{"start": a - self.t0, "end": b - self.t0, "why": "no_talk"}
                      for x, y in holes for a, b in _less(x, y, told) if b - a >= 1]
        self.gaps.sort(key=lambda g: (g["start"], g["end"]))
        self.visits = [(v.get("session"), _epoch(v.get("arrived_at")), _epoch(v.get("left_at")))
                       for v in record.get("visits") or [] if isinstance(v, dict)]
        self.lines = []
        for ln in record.get("lines") or []:
            if not isinstance(ln, dict):
                continue
            at = _epoch(ln.get("start"))
            text = _text(ln.get("text"))
            if at is None or not text or not self.t0 - 1 <= at <= self.t1 + 1:
                continue
            end = _epoch(ln.get("end"))
            a, b = at - self.t0, (max(end, at) if end is not None else at) - self.t0
            if self.inside_gap(a, b) or not self.usable(self.t0 + a, self.t0 + b,
                                                        ln.get("session") or self.session_at(self.t0 + b)):
                continue        # said in a stretch left out or not heard, or (w22 T1b) one its room said was no talk
            who = ln.get("who") if ln.get("who") in ("stage", "room") else "unknown"
            self.lines.append({"at": a, "end": b, "who": who, "text": self.withhold(text)})
        # The agents' talk cards from while he was there only (like the lines): none from before the talk began, and
        # none from a stretch not heard. (w22 T1b) Nor one whose content began where its room said no talk was on, or
        # before it heard the talk begin (Astra on 57ec077c, item 1: a card asked before the room's word read the
        # conversation before the talk).
        self.talk_cards = []
        for c in record.get("talk_cards") or []:
            at = _epoch(c.get("at")) if isinstance(c, dict) else None
            if at is None:
                continue
            session = c.get("session") or self.session_at(at)
            if self.worded(session) and c.get("heard_from"):
                # (w22 T1b) where its room spoke, a card stands on what it read, from where that began to where it
                # ended (one at a heard talk's end is asked after it): both in a visit of its session, in stretches
                # the room's word left on (Merge's verifier of 92133374, item 1: a card read the hallway before the
                # room heard the talk begin)
                began = _epoch(c.get("heard_from"))
                ended = _epoch(c.get("heard_to")) or at
                if began is None or not all(self.during(x, session) and self.usable(x, x, session)
                                            for x in (began, ended)):
                    continue
            elif not self.t0 - 1 <= at <= self.t1 + 1 or self.inside_gap(at - self.t0, at - self.t0) \
                    or not self.usable(at, at, session):
                continue
            elif self.worded(session):
                # (w22 T1b) a card kept with no word of what it read (written before T1b kept it): from its visit's
                # arrival (Merge's verifier of 92133374, Astra 3)
                began = next((a for s, a, b in self.visits if s == session and a is not None
                              and a - 1 <= at <= (b if b is not None else at) + 1), None)
                if began is None or not self.usable(began, began, session):
                    continue
            said = [{"agent": ln.get("agent"), "text": self.withhold(_text(ln.get("text")))}
                    for ln in c.get("lines") or [] if isinstance(ln, dict)]
            self.talk_cards.append({"at": c.get("at"), "question": self.withhold(_text(c.get("question"))),
                                    "lines": said})
        # "As heard" lines are the speaker's: lines on the stage, or, when the ear has not said who spoke any line,
        # lines it did not place (a question from the floor is still the room's, by the rules the model keeps).
        self.quotable = "stage" if any(ln["who"] == "stage" for ln in self.lines) else "unknown"

    def usable(self, a: float, b: float, session: Any = None) -> bool:
        """(w22 T1b) Whether what session `session` said from `a` to `b` (talk clock epochs) may reach the page: as
        before when the room said nothing in any of the record's sessions; else inside a stretch its own session's room
        said a talk was on (or any of the source.json's, `*`), or anywhere in a session it said nothing in. A session
        the record does not know, nothing (privacy first)."""
        if not self.restricted:
            return True
        if self.blank:
            return False
        spans = self.heard_by.get("*", self.heard_by.get(session, []) if isinstance(session, str) else [])
        return spans is None or _inside(a, b, spans)

    def during(self, t: float, session: Any = None) -> bool:
        """(w22 T1b) Whether `t` falls in a visit of session `session` (a second's rounding either side)."""
        return any(s == session and a is not None and a - 1 <= t <= (b if b is not None else float("inf")) + 1
                   for s, a, b in self.visits)

    def worded(self, session: Any = None) -> bool:
        """(w22 T1b) Whether the room's word cuts what session `session` said on this page (it said anything there);
        a session it said nothing in is as before."""
        if not self.restricted or self.blank:
            return False
        return self.heard_by.get("*", self.heard_by.get(session, []) if isinstance(session, str) else []) is not None

    def session_at(self, at: float) -> str | None:
        """(w22 T1b) The session of the visit `at` falls in (a talk card written before it kept its session)."""
        return next((s for s, a, b in self.visits if a is not None and a - 1 <= at <= (b if b is not None else at) + 1
                     and isinstance(s, str)), None)

    def inside_gap(self, a: float, b: float) -> bool:
        """The stretch from `a` to `b` (offsets) touches a stretch not heard: a point inside one, or any overlap."""
        return any((g["start"] <= a < g["end"]) if a == b else (a < g["end"] and b > g["start"]) for g in self.gaps)

    def _iso(self, epoch: float) -> str:
        return dt.datetime.fromtimestamp(epoch, self.zone).isoformat()

    def withhold(self, text: str) -> str:
        """Under the Chatham House rule, every word of the text whose folded form (`name_tokens`) is a form of a
        withheld name, as WITHHELD: a part of it, two or more parts run together ("Feifei", "adalovelace"), a
        `sounds_like` or `docs_name` spelling, a nickname in quotes or brackets. A one-letter part goes with a
        withheld word beside it ("J. Smith", "O'Brien"); withheld words side by side are one WITHHELD."""
        if not self.forms or not text:
            return text
        toks, hit = self.named_words(text)
        spans: list[list[int]] = []
        for k, (a, b, _) in enumerate(toks):
            if not hit[k]:
                continue
            if spans and hit[k - 1] and _beside(text, toks[k - 1], toks[k]):
                spans[-1][1] = b
            else:
                spans.append([a, b])
        for a, b in reversed(spans):
            text = text[:a] + WITHHELD + text[b:]
        return text

    def named_words(self, text: str) -> tuple[list[tuple[int, int, str]], list[bool]]:
        """The words of `text` (`name_tokens`) and which of them name a withheld speaker: a word whose folded form is
        a form of their name; two or three words side by side that together are one ("De Vries", "Le Cun", "Mc Tavish"
        for DeVries, LeCun, McTavish; each of two letters or more, so "in a" is never "Ina"); and a one-letter part
        beside such a word. The masking and the leak check both read this, and nothing else."""
        toks = name_tokens(text)
        hit = [f in self.forms or _plural_of(f, self.forms) for _, _, f in toks]
        for k, (a, b, _) in enumerate(toks):                       # an invisible inside a word: its pieces too
            raw = text[a:b]
            if not hit[k] and any(unicodedata.category(c) == "Cf" for c in raw):
                pieces = "".join(" " if unicodedata.category(c) == "Cf" else c for c in raw).split()
                hit[k] = any(fold(x) in self.forms for x in pieces)
        for k in range(len(toks)):
            for m in (2, 3):
                run = toks[k:k + m]
                if (len(run) == m and all(len(f) >= 2 for _, _, f in run)
                        and "".join(f for _, _, f in run) in self.forms
                        and all(_beside(text, run[i], run[i + 1], tight=True) for i in range(m - 1))):
                    hit[k:k + m] = [True] * m
        for k, (_, _, f) in enumerate(toks):
            if not hit[k] and f in self.initials:
                hit[k] = any(0 <= o < len(toks) and hit[o] and _beside(text, toks[min(k, o)], toks[max(k, o)])
                             for o in (k - 1, k + 1))
        return toks, hit

    def leaks(self, text: str) -> bool:
        """Whether `text` names a withheld speaker or holds one of their links: any word of it whose folded form is
        a form of their name (searched for here, not by masking), or a link as written."""
        if not self.chatham:
            return False
        low = text.lower()
        if any(link and link in low for link in self.hidden_links):
            return True
        # As a person reads it too: entities decoded (twice: one escaped once more still reads) and tags dropped, so
        # "Mc&nbsp;Coy" or "De <i>Vries</i>" shown as written is still the name.
        read = _TAG.sub("", html.unescape(html.unescape(text)))
        return bool(self.forms) and any(any(self.named_words(t)[1]) for t in {text, read})

    def kept(self) -> dict[str, Any]:
        """The source as the page was made from it, for source.json: only what a page is made from, its speakers'
        links resolved, every stretch not heard already left out and, under the Chatham House rule, every name
        withheld; nothing else of the record (its keys, ids and visits) is kept."""
        return {"id": self.id, "chatham": self.chatham,
                "talk": {"title": self.title, "track": self.track, "stage": self.stage,
                         "starts_at": self._iso(self.starts), "ends_at": self._iso(self.ends),
                         "speakers": self.speakers, "chatham": self.chatham},
                "arrived_at": self._iso(self.arrived), "left_at": self._iso(self.t1),
                "heard": [[self._iso(a), self._iso(b)] for a, b in self.usable_spans],   # (w22 T1b) usable
                "lines": [{"start": self._iso(self.t0 + ln["at"]), "end": self._iso(self.t0 + ln["end"]),
                           "who": ln["who"], "text": ln["text"]} for ln in self.lines],
                "gaps": [{"start": self._iso(self.t0 + g["start"]), "end": self._iso(self.t0 + g["end"]),
                          "why": g["why"]} for g in self.gaps],
                "talk_cards": self.talk_cards}

    @property
    def words(self) -> int:
        return sum(len(ln["text"].split()) for ln in self.lines)

    def clock(self, offset: float, ampm: bool = True) -> str:
        return hm(self.t0 + offset, self.zone, ampm)

    def when(self) -> str:
        day = dt.datetime.fromtimestamp(self.starts, self.zone)
        a, b = hm(self.starts, self.zone), hm(self.ends, self.zone)
        if a[-2:] == b[-2:]:
            a = a[:-3]
        return f"{day:%a} {day:%b} {day.day}, {a}–{b}"

    def heard(self) -> str:
        a, b = self.clock(0), self.clock(self.total)
        return f"{a[:-3] if a[-2:] == b[-2:] else a}–{b}"

    def text_of(self, who: set[str]) -> str:
        return " ".join(ln["text"] for ln in self.lines if ln["who"] in who)

    def runs(self, who: set[str]) -> list[str]:
        """Each unbroken run of lines of one kind among `who`, normalised and padded with spaces: a passage found in
        one is found word for word, never inside a longer word, never stitched across a change of speaker, and never
        across a stretch not heard."""
        out: list[list[str]] = []
        run: list[str] = []
        kind, prev_end = None, None
        for ln in self.lines:
            broken = (ln["who"] != kind or prev_end is None
                      or any(prev_end <= g["start"] < ln["at"] or prev_end < g["end"] <= ln["at"] for g in self.gaps))
            if run and (broken or ln["who"] not in who):
                out.append(run)
                run = []
            if ln["who"] in who:
                run.append(ln["text"])
            kind, prev_end = ln["who"], ln["end"]
        if run:
            out.append(run)
        return [f" {norm(' '.join(r))} " for r in out]


def _http(url: Any) -> bool:
    return isinstance(url, str) and re.match(r"https?://[^\s/]+", url.strip()) is not None


def _dedupe(links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for ln in links:
        url = ln["url"].strip()
        if url not in seen:
            seen.add(url)
            out.append({"label": str(ln.get("label") or ln.get("kind") or _host_of(url)).strip(), "url": url,
                        "kind": str(ln.get("kind") or "").strip()})
    return out


def _host_of(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")


def load_people() -> dict[str, dict[str, Any]]:
    """The people file's entries by slug (for speakers' links), or empty when FAMILIAR_PEOPLE is unset or unreadable."""
    try:
        from familiar import people as fpeople
        found = fpeople.from_env()
    except (ValueError, OSError, ImportError):
        return {}
    if found is None:
        return {}
    entries = getattr(found, "people", None) or getattr(found, "entries", None) or []
    out: dict[str, dict[str, Any]] = {}
    for p in entries:
        data = p if isinstance(p, dict) else getattr(p, "raw", None) or getattr(p, "__dict__", {})
        if isinstance(data, dict) and data.get("slug"):
            out[str(data["slug"])] = data
    return out


# --- the composing request -----------------------------------------------------------------------------------------

RULES = """You write the content of one talk page: a summary of a conference talk that Atin attended, for other
people who were at the event, read on a phone. You return one JSON object and nothing else. A fixed template turns it
into the page; you never write HTML or Markdown.

The rules:

1. Only what the transcript holds. Every line you write about the talk must be supported by words in the
   transcript. If you are not sure the speaker said it, leave it out. Add no fact from your own knowledge about the
   speaker or the subject.
2. Plain words. Short sentences. No praise, no adjectives about the talk ("fascinating", "powerful"). Say what was
   claimed and what was offered for it.
3. Stamps. Every claim, term, line, question and mention carries the [mm:ss] stamp of the transcript line it comes
   from, written "mm:ss".
4. Lines are exact. `lines` holds at most three short passages, 25 words or fewer each, copied word for word from
   lines marked {quotable}. Never tidy a quotation. If the transcript looks misheard at that spot, pick another line.
5. Names as heard. The transcript is speech-to-text and mishears names and terms. If a name or term looks wrong and
   you cannot settle it from the transcript itself or the names given in <talk>, write it as heard and add it to
   `check` with the stamp. Never guess a spelling.
6. The room. Words from the audience are not the speaker's. Each line is marked STAGE (the speaker), ROOM (the
   audience) or ? (not known: judge by what is said; a question from the floor is the room's). For each audience
   question give three things: its subject, in your own words and in one line (`about`); the question as it was
   asked (`asked`), copied word for word from the transcript, 45 words or fewer, cut to the question itself; and the
   speaker's answer, in your words, 60 words or fewer. Never a questioner's name, role, employer or voice, and cut
   any part of the question that says who they are ("at my lab", "as someone who works on"). If the question's words
   look misheard or run together with other voices, set `asked` to null and keep the subject.
7. People in the room. If the speaker points at or names someone present ("as Sam said at dinner", "my collaborator
   in the third row"), leave the person out. People cited for public work (an author, a paper, a product) stay, and
   go in `mentioned`.
8. Not heard. The stretches in <not_heard> were not heard (Atin was out of the room, the recorder was off, or the
   session was off the record). Write nothing about them and stamp nothing inside them; list each in `shape` as a
   `gap` stretch. If the speaker asks that something not be shared ("don't tweet this part", "this is unpublished"),
   nothing from that stretch appears anywhere, and it is a `gap` too.
9. The agents' own lines are theirs. `open_questions` (by GregorOvich) and `one_move_away` (by Phosphor) are readings
   by Atin's two agents, not things the speaker said. When <agents_lines> holds lines they wrote during the talk,
   take the best of them that still hold after the whole talk, copied or cut, never reworded into the speaker's
   mouth; write your own only when there are none fit to keep. Keep them to what a careful listener could fairly ask.
10. Links. `mentioned[].url` stays null unless the URL is among the links in <talk>.

The shape (every field required; use [] or null where there is nothing):

{{
  "five_lines": ["", "", "", "", ""],
  "shape": [{{"start": "mm:ss", "end": "mm:ss", "label": "a few words", "kind": "talk | qa | gap"}}],
  "claims": [{{"at": "mm:ss", "head": "one sentence", "body": "two to four sentences: what was said for it"}}],
  "words": [{{"term": "", "means": "one line, as the speaker used it", "at": "mm:ss"}}],
  "lines": [{{"text": "word for word", "at": "mm:ss"}}],
  "room": [{{"about": "the subject of a question, one line", "asked": "the question, word for word, or null",
            "answer": "what the speaker said", "at": "mm:ss"}}],
  "open_questions": [{{"by": "GregorOvich", "text": ""}}],
  "one_move_away": {{"by": "Phosphor", "text": ""}},
  "mentioned": [{{"name": "", "what": "one line: why it came up", "url": null, "at": "mm:ss"}}],
  "check": [{{"at": "mm:ss", "heard": "", "why": "looks misheard | could not confirm"}}]
}}

Limits: the whole page 900 words or fewer. `five_lines` exactly five, each 22 words or fewer: the whole talk in plain
words. `claims` three (two or four when the talk truly has that many), each `body` 60 words or fewer. `words` at most
six. `room` at most five. `open_questions` at most three. `mentioned` at most eight. `shape` one to eight stretches
covering 00:00 to the end given in <talk>, in order, each starting where the one before ended."""


CHATHAM_RULE = """

11. Chatham House. This talk is under the Chatham House rule, so the page names no one: not the speaker, not anyone
    in the room, not anyone cited, and no affiliation, employer, lab, company or title that would say who someone is.
    Write "the speaker" and "someone in the room". `mentioned` stays []. A passage for `lines` or a question for
    `asked` that holds a name is not used: pick another, or set `asked` to null. Rule 7's exception for people cited
    for public work does not apply here; rule 10 has no links to give."""


def rules(src: Source) -> str:
    quotable = ("STAGE" if src.quotable == "stage"
                else "? (no line is marked STAGE, so the speaker's lines are among them)")
    return RULES.format(quotable=quotable) + (CHATHAM_RULE if src.chatham else "")


def user_turn(src: Source, event: str | None) -> str:
    speakers = []
    for s in src.speakers:
        links = "; ".join(f"{ln['label']} <{ln['url']}>" for ln in s["links"])
        speakers.append(f"- {s['name']}" + (f" (links: {links})" if links else ""))
    talk = [f"Event: {event}" if event else "", f"Title: {src.title}", f"Track: {src.track}" if src.track else "",
            f"Stage: {src.stage}" if src.stage else "", f"Scheduled: {src.when()}",
            *(["Speakers: not named (the Chatham House rule)"] if src.chatham else
              ["Speakers, exactly as the programme lists them:", *(speakers or ["- (none listed)"])]),
            f"Heard: {src.heard()}. Stamps are minutes and seconds from {src.clock(0)}; the transcript runs 00:00 to "
            f"{mmss(src.total)}."]
    gaps = [f"[{mmss(g['start'])}]–[{mmss(g['end'])}] {WHY[g['why']]}" for g in src.gaps]
    lines = [f"[{mmss(ln['at'])}] {WHO.get(ln['who'], '?')}: {ln['text']}" for ln in src.lines]
    agents = []
    for c in src.talk_cards:
        at = _epoch(c.get("at"))
        stamp = f"[{mmss(at - src.t0)}] " if at is not None else ""
        if c.get("question"):
            agents.append(f"{stamp}Question for Atin: {c['question']}")
        for ln in c.get("lines") or []:
            if isinstance(ln, dict) and ln.get("text"):
                agent = str(ln.get("agent"))
                who = {"gregorovich": "GregorOvich", "phosphor": "Phosphor"}.get(agent, agent)
                agents.append(f"{stamp}{who}: {ln['text']}")
    return ("<talk>\n" + "\n".join(x for x in talk if x) + "\n</talk>\n\n"
            "<not_heard>\n" + ("\n".join(gaps) or "(nothing: the whole stretch was heard)") + "\n</not_heard>\n\n"
            "<transcript>\n" + "\n".join(lines) + "\n</transcript>\n\n"
            "<agents_lines>\n" + ("\n".join(agents) or "(none)") + "\n</agents_lines>\n\n"
            "Return the JSON object only.")


def build_request(src: Source, model_name: str, effort: str, event: str | None,
                  again: tuple[str, list[str]] | None = None) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "user", "content": user_turn(src, event)}]
    if again and src.chatham:
        # Under the Chatham House rule a failed reply is never sent back (it may name the speaker): the request is
        # asked again with what failed, which quotes nothing of it.
        _, problems = again
        messages = [{"role": "user", "content": user_turn(src, event)
                     + "\n\nAn earlier reply to this request failed these checks (it is not shown again):\n"
                     + "\n".join(f"- {p}" for p in problems)
                     + "\nWrite the whole JSON object with each one fixed, naming no one, and nothing else."}]
    elif again:
        reply, problems = again
        messages += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": "The page failed these checks:\n"
                      + "\n".join(f"- {p}" for p in problems)
                      + "\nReturn the whole JSON object again with each one fixed, and nothing else."}]
    return {"model": model_name, "max_tokens": 32000, "system": [{"type": "text", "text": rules(src)}],
            "messages": messages, "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": effort}}


def parse_reply(text: str) -> dict[str, Any] | None:
    """The first JSON object in the reply (a fence around it is allowed)."""
    start = text.find("{")
    while start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
        except ValueError:
            start = text.find("{", start + 1)
            continue
        if isinstance(obj, dict) and "five_lines" in obj:
            return obj
        start = text.find("{", start + 1)
    return None


def ask(request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """One streamed request (a long reply needs a stream). Returns the reply's text and its usage."""
    from familiar.listener import load_key
    from hearth import client as hclient
    # No retries inside the client: every attempt is one row the ceiling counts; a later pass tries again.
    api = hclient.make_client(load_key()).with_options(max_retries=0, timeout=900)
    with api.messages.stream(**request) as stream:
        final = stream.get_final_message()
    text = "".join(getattr(b, "text", "") for b in final.content if getattr(b, "type", "") == "text")
    usage = final.usage.model_dump() if hasattr(final.usage, "model_dump") else dict(final.usage or {})
    return text, usage


def fake_doc(src: Source) -> dict[str, Any]:
    """A page with no model (FAMILIAR_PAGES_MODEL=fake, `serve --stub`): its parts from the heard lines alone."""
    said = [ln for ln in src.lines if ln["who"] == src.quotable] or src.lines
    first = said[0] if said else {"at": 0, "text": ""}
    quote = " ".join(first["text"].split()[:12])
    shape, cursor = [], 0.0
    for g in src.gaps:
        if g["start"] > cursor:
            shape.append({"start": mmss(cursor), "end": mmss(g["start"]), "label": "The talk", "kind": "talk"})
        shape.append({"start": mmss(g["start"]), "end": mmss(g["end"]), "label": GAP_LABEL[g["why"]], "kind": "gap"})
        cursor = g["end"]
    if cursor < src.total or not shape:
        shape.append({"start": mmss(cursor), "end": mmss(src.total), "label": "The talk", "kind": "talk"})
    return {"five_lines": [f"Line {i} of a page made with no model." for i in range(1, 6)], "shape": shape,
            "claims": [{"at": mmss(first["at"]), "head": "A page made with no model.",
                        "body": "Every part of it is a placeholder."}],
            "words": [], "lines": [{"text": quote, "at": mmss(first["at"])}] if quote else [], "room": [],
            "open_questions": [], "one_move_away": None, "mentioned": [],
            "check": [{"at": mmss(first["at"]), "heard": (src.speakers[0]["name"] if src.speakers else src.title),
                       "why": "a page made with no model: every name is unchecked"}]}


# --- (D3) the talk heard: a page carries the name of the talk its transcript is ------------------------------------

CHECK_RULES = """You check one thing before a talk page is made: whether the transcript of a conference talk is the talk
the programme names for it. The programme is often wrong about which talk was heard: talks move, two stages run at
once, and a speaker mentions another talk. Judge only from the transcript.

Return one JSON object and nothing else:

{"verdict": "named | other | neither | unclear", "talk": "the id of a talk in <programme>, only when other, else null",
 "line": "the words of the transcript that show it, copied word for word from one line, 25 words or fewer, or null",
 "why": "one plain sentence"}

- named: for the most part, the transcript is the talk in <named>: its speaker is introduced or speaks as themselves,
  or what is said is plainly that talk's subject.
- other: for the most part, it is a talk listed in <programme>. Give its id, and as `line` the words that show it: a
  host introducing its speaker, its speaker naming themselves or their talk, or the words of its title.
- neither: for the most part, it is plainly not the named talk nor any listed one: a conversation, a meal, a break, a
  talk not listed. Give as `line` the words that show it.
- unclear: the transcript cannot tell.

A name said in passing ("as Sam said this morning", "where's Sam?", "next is Sam's talk", "right now, Sam's talk")
does not make a talk Sam's; a host's introduction ("next up we have Sam", "please welcome Sam") does. Speech-to-text
mishears names: a name heard a letter or two off is that name when the rest fits. When the transcript could be the
named talk, the verdict is named or unclear, never other or neither."""


def _talk_line(talk: dict[str, Any] | Any, zone: dt.tzinfo) -> str:
    """One talk for the check: its stage, its times, its title and its speakers' names."""
    get = talk.get if isinstance(talk, dict) else lambda k, d=None: getattr(talk, k, d)
    a, b = _epoch(get("starts_at")), _epoch(get("ends_at"))
    when = f"{hm(a, zone)}–{hm(b, zone)}" if a is not None and b is not None else "time not known"
    names = [str(s.get("name") or "") if isinstance(s, dict) else str(s[1]) for s in get("speakers") or []]
    return " · ".join(x for x in (str(get("stage") or ""), when, str(get("title") or ""),
                                  ", ".join(n for n in names if n)) if x)


def heard_others(record: dict[str, Any], lo: float, hi: float) -> list[Any]:
    """(D3) The programme's talks (through my day; the people file's without it) whose slot meets `lo` to `hi` (talk
    clock epochs), on any stage, but the one the record names: a talk its page's transcript may be instead. Each has
    its schedule id."""
    from familiar import people as fpeople
    from familiar import talks as ftalks
    talk = record.get("talk") or {}
    try:
        talks = ftalks.Day(fpeople.from_env()).programme(dt.datetime.fromtimestamp(lo, _zone(talk.get("starts_at"))))
    except (ValueError, OSError) as e:
        log("check_programme_unread", record=str(record.get("id")), error=type(e).__name__)
        return []
    return sorted((t for t in talks if t.ref and t.ref != talk.get("schedule_id")
                   and t.starts_at.timestamp() < hi and t.ends_at.timestamp() > lo),
                  key=lambda t: (t.starts_at, t.stage))


def check_turn(src: Source, record: dict[str, Any], others: list[Any]) -> str:
    named = record.get("talk") or {}
    listed = [f"- id {t.ref}: {_talk_line(t, src.zone)}" for t in others]
    lines = [f"[{mmss(ln['at'])}] {WHO.get(ln['who'], '?')}: {ln['text']}" for ln in src.lines]
    return ("<named>\n" + _talk_line(named, src.zone) + "\n</named>\n\n"
            "<programme>\n" + ("\n".join(listed) or "(no other talk near then)") + "\n</programme>\n\n"
            f"<transcript>\nHeard {src.heard()}; stamps are minutes and seconds from {src.clock(0)}.\n"
            + "\n".join(lines) + "\n</transcript>\n\nReturn the JSON object only.")


def ask_check(request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The check's one call (its own name, so a test can stand in for it alone)."""
    return ask(request)


def heard_check(src: Source, record: dict[str, Any], model_name: str, home: Path | None = None) -> dict[str, Any]:
    """(D3) One model call: is the page's transcript the talk its record names? `verdict` `named`, `other` (with
    `talk`, a schedule id among the programme's talks around then), `neither` or `unclear`; `other` and `neither`
    stand only on a `line` found word for word in the transcript, else they are `unclear`. A call that fails is
    `unclear` too (the page is made as before, marked to check). Every call is a row of requests.jsonl."""
    from familiar.listener import est_usd
    others = heard_others(record, src.t0 - CHECK_AROUND_S, src.t1 + CHECK_AROUND_S)
    request = {"model": model_name, "max_tokens": 4000, "system": [{"type": "text", "text": CHECK_RULES}],
               "messages": [{"role": "user", "content": check_turn(src, record, others)}],
               "thinking": {"type": "adaptive", "display": "summarized"}, "output_config": {"effort": CHECK_EFFORT}}
    began, usage, got = time.monotonic(), {}, None
    try:
        text, usage = ask_check(request)
        got = next((o for o in _objects(text) if "verdict" in o), None)
        bad = [] if got is not None else ["the reply held no JSON object with verdict"]
    except Exception as exc:                                       # noqa: BLE001 (a dropped stream, a timeout, a 529)
        bad = [f"the check failed: {type(exc).__name__}"]
    usd = est_usd(model_name, usage) if usage else 0.0
    folder(home).mkdir(parents=True, exist_ok=True)
    with REQUESTS_LOCK:                                            # (d3) a strike may rewrite it meanwhile
        append_jsonl(folder(home) / "requests.jsonl", {
            "at": now_local(), "model": model_name, "trigger": CHECK_TRIGGER, "record": src.id, "attempt": 1,
            "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
            "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
            "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"), "usd": round(usd, 6),
            "latency_s": round(time.monotonic() - began, 2), "ok": not bad, "problems": bad})
    got = got or {}
    verdict = str(got.get("verdict") or "").strip().lower()
    line = str(got.get("line") or "").strip()
    ids = {t.ref: t for t in others}
    talk = str(got.get("talk") or "").strip() or None
    if verdict not in VERDICTS:
        verdict = "unclear"
    if verdict in ("other", "neither") and not (line and _n(line) <= 40 and _said(line, src)):
        verdict = "unclear"                                        # it stands only on the transcript's own words
    if verdict == "other" and talk not in ids:
        verdict = "neither"                                        # not the named talk, and none we can name
    if verdict == "other" and not _names_it(line, ids[talk]):
        verdict = "unclear"                                        # any doubt is unsure, never a move (Captain)
    out = {"verdict": verdict, "talk": talk if verdict == "other" else None, "line": line or None,
           "why": str(got.get("why") or "").strip()[:300] or None, "model": model_name, "usd": round(usd, 6),
           "at": now_local(), "problems": bad}
    # (d3; Strike N5) the verdict and numbers alone: serve.log is no copy a strike reaches, so it keeps no quote
    log("checked", record=src.id, verdict=verdict, talk=out["talk"], line_words=_n(line) if line else 0,
        usd=round(usd, 4))
    return out


_PLAIN_WORDS = frozenset({"about", "after", "against", "and", "for", "from", "into", "talk", "that", "the", "their",
                          "this", "what", "when", "where", "which", "while", "with", "your", "our", "how", "why"})


def _names_it(line: str, talk: Any) -> bool:
    """(D3) Whether the quoted line holds a word of the talk's title (four letters or more, not a plain word) or a
    part of a speaker's name (three or more), whole and folded: the words that make a move to it beyond doubt."""
    said = {f for _, _, f in name_tokens(line)}
    title = {f for _, _, f in name_tokens(str(getattr(talk, "title", "") or ""))
             if len(f) >= 4 and f not in _PLAIN_WORDS}
    names = {f for _, n in getattr(talk, "speakers", ()) for _, _, f in name_tokens(n) if len(f) >= 3}
    return bool(said & (title | names))


def _objects(text: str) -> list[dict[str, Any]]:
    out, start = [], text.find("{")
    while start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
        except ValueError:
            start = text.find("{", start + 1)
            continue
        if isinstance(obj, dict):
            out.append(obj)
        start = text.find("{", start + 1)
    return out


def _said(text: str, src: Source) -> bool:
    """Whole words within one unbroken run of the transcript's lines, of any kind."""
    return bool(norm(text)) and any(f" {norm(text)} " in r for r in src.runs({"stage", "room", "unknown"}))


class Changed(Exception):
    """(D3) The record changed while its check was out: the verdict is of what it held then, not now."""


def refile(record: dict[str, Any], to: Any, home: Path | None = None) -> str | None:
    """(D3) The record of a talk its page's check heard as another talk in the same slot (two stages at once) moves
    to that talk, as a refile by hand does: a new record of the heard talk with the same visits, lines and gaps (its
    talk cards were asked of the named talk, and go), `refiled_from`; the old one `kept` false with `refiled_to`, so
    its page comes down and `familiar attended` leaves it out. `record` is the record as the check judged it. None,
    and nothing written, when the heard talk is in another slot or has a record already, or the record was moved
    already (by hand or by a check): under `refiling`, the lock a refile by hand holds too, the new record is created
    only where none is and the old one read again just before it is written, so a refile by hand always wins (Astra
    on 51c3fc27, item 3). `Changed`, and nothing moved, when the record is no longer what the check judged (a late
    END trimmed it, a late START added to it; Astra on 644f662c, item 1). A new record rolled back is removed only
    while it is still what was written: one another writer added to stays, beside the old (item 2). Returns the new
    record's id."""
    from familiar import attended as fattended
    from familiar import people as fpeople
    talk = record.get("talk") or {}
    if (_epoch(talk.get("starts_at")), _epoch(talk.get("ends_at"))) != (to.starts_at.timestamp(),
                                                                         to.ends_at.timestamp()):
        return None
    new_id = fattended.record_id(to)
    where = fattended.folder(home)
    if new_id == record["id"]:
        return None
    with refiling(home):
        old = fattended.load(where / f"{record['id']}.json")
        if old is None or _moved(old):
            return None
        if old != record:                                         # not what the check judged: the verdict is stale
            log("refile_refused", record=old["id"], to=new_id, why="changed_under_check")
            raise Changed(old["id"])
        if (where / f"{new_id}.json").exists():
            return None
        try:
            people = fpeople.from_env()
        except (ValueError, OSError):
            people = None
        new = {k: v for k, v in old.items() if k != "refiled_to"}
        note = f"Re-filed by the page check {now_local()}: the talk heard was {to.title or to.label}."
        new.update(id=new_id, talk=fattended.talk_record(to, people), kept=None, kept_at=None, card_ids=[],
                   talk_cards=[], refiled_from=old["id"], refiled_note=note)   # the fields of a refile by hand
        wrote = _create(new, where)
        if wrote is None:
            log("refile_refused", record=old["id"], to=new_id, why="record_there")
            return None
        now = fattended.load(where / f"{record['id']}.json")
        if now != old:                                            # moved or changed meanwhile: that stands
            if not _unmake(where / f"{new_id}.json", wrote):
                log("refile_left_both", record=old["id"], to=new_id)   # another writer added to it: both stay
            log("refile_refused", record=old["id"], to=new_id, why="changed")
            if now is None or _moved(now):
                return None
            raise Changed(old["id"])
        old.update(kept=False, kept_at=now_local(), refiled_to=new_id)
        fattended.save(old, home)
    log("refiled", record=old["id"], to=new_id)
    return new_id


REFILE_LOCK = ".refile.lock"       # (D3) in the attended folder: held by every refile, the check's and one by hand
_REFILE_GUARD = threading.Lock()


@contextlib.contextmanager
def refiling(home: Path | None = None) -> Any:
    """(D3) One refile of an attended record at a time, across the server's threads and an agent's refile by hand: an
    exclusive flock on the attended folder's `.refile.lock` (PROTOCOL.md, "D3: a page names the talk it heard")."""
    from familiar import attended as fattended
    where = fattended.folder(home)
    where.mkdir(parents=True, exist_ok=True)
    with _REFILE_GUARD, open(where / REFILE_LOCK, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _moved(record: dict[str, Any]) -> bool:
    """(D3) A record moved already, or marked not his: never moved (again) by a check."""
    return record.get("kept") is False or bool(record.get("refiled_to")) or bool(record.get("refiled_from"))


def _create(record: dict[str, Any], where: Path) -> bytes | None:
    """A new attended record written whole, only where none is (a hard link fails on one there): the bytes written,
    or None if one is."""
    path = where / f"{record['id']}.json"
    tmp = path.with_suffix(".json.refile")
    body = (json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    with open(tmp, "wb") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)
    except FileExistsError:
        return None
    finally:
        tmp.unlink(missing_ok=True)
    return body


def _unmake(path: Path, wrote: bytes) -> bool:
    """Removes a record `_create` made, only while it is still exactly what was written: True if it is gone."""
    try:
        if path.read_bytes() != wrote:
            return False
    except FileNotFoundError:
        return True
    except OSError:
        return False
    path.unlink(missing_ok=True)
    return True


def _reread(record: dict[str, Any], home: Path | None) -> dict[str, Any] | None:
    """(D3) The record on disk when it is no longer what the check judged (and was not moved meanwhile), else None."""
    from familiar import attended as fattended
    now = fattended.load(fattended.folder(home) / f"{record.get('id')}.json") \
        if isinstance(record.get("id"), str) and ID_RE.match(record["id"]) else None
    return now if now is not None and not _moved(now) and now != record else None


def _changed(record: dict[str, Any], home: Path | None) -> bool:
    """(D3) Whether the record on disk is no longer what the check judged (and was not moved meanwhile)."""
    return _reread(record, home) is not None


def heard_outcome(check: dict[str, Any] | None, record: dict[str, Any], home: Path | None = None
                  ) -> dict[str, Any] | None:
    """(D3) What the check means for a page: None when it is made (or stays) as before (`named`, `unclear`, no
    check); else the page is not offered under the record's name: `{"reason": "refiled", "refiled_to": id}` when
    the record moved to the talk heard, or `{"reason": "not_this_talk", "heard_as": id or None}`. A record moved
    once (`refiled_from`, by the check or by hand) is never moved again nor skipped: it is made, marked (`unsure`).
    Nor is one that changed while its check was out (`record` is the record as judged): the check says `changed`
    true, and the page is made, marked (Astra on 644f662c, item 1)."""
    if not check or check.get("verdict") not in ("other", "neither") or record.get("refiled_from") \
            or check.get("changed"):
        return None
    if check["verdict"] == "other":
        talk = record.get("talk") or {}
        a, b = _epoch(talk.get("starts_at")), _epoch(talk.get("ends_at"))
        to = next((t for t in heard_others(record, a, b) if t.ref == check.get("talk")), None) \
            if a is not None and b is not None else None
        try:
            moved = refile(record, to, home) if to is not None else None
        except Changed:
            moved, check["changed"] = None, True
        if check.get("changed"):
            return None
        if moved:
            return {"reason": "refiled", "refiled_to": moved}
    if _changed(record, home):
        check["changed"] = True
        log("changed_under_check", record=str(record.get("id")))
        return None
    return {"reason": "not_this_talk", "heard_as": check.get("talk")}


def confirmed(check: dict[str, Any] | None, record: dict[str, Any]) -> bool:
    """(D3) Whether the page's talk is known from what was heard: the check named it, or the record was moved to the
    talk heard (by the check, or by his hand). Only then may a talk the room heard naming none reach its page."""
    return (check or {}).get("verdict") == "named" or bool(record.get("refiled_from"))


def unsaid(record: dict[str, Any], home: Path | None = None) -> Source:
    """(D3) The record's page source were a talk the room heard naming none (parallel talks on, his stage unknown)
    unsaid (`heard_by_session`, `unnamed` false): what main makes its page from."""
    return Source(record, load_people(), heard_by_session(record, home, False))


def unnamed_in(src: Source, record: dict[str, Any], home: Path | None = None, bare: Source | None = None) -> bool:
    """(D3) Whether a line of `src` comes from a talk the room heard naming none: one the record's page would not
    hold were that talk unsaid (`unsaid`, or `bare` when it is at hand)."""
    bare = bare if bare is not None else unsaid(record, home)
    kept = {(round(bare.t0 + ln["at"], 3), ln["text"]) for ln in bare.lines}
    return any((round(src.t0 + ln["at"], 3), ln["text"]) not in kept for ln in src.lines)


def unsure(check: dict[str, Any] | None, record: dict[str, Any]) -> bool:
    """(D3) Whether a page made goes first on his list to check: `unclear`, a moved record's `other` or `neither`
    (Merge's verifier of 422a7926: his hand, or the first move, is never overruled), or a verdict on a record that
    changed while it was out."""
    check = check or {}
    verdict = check.get("verdict")
    return verdict == "unclear" or (verdict in ("other", "neither")
                                    and (bool(record.get("refiled_from")) or bool(check.get("changed"))))


UNSURE_TALK = "could not confirm this was the talk named"


# --- the checks ---------------------------------------------------------------------------------------------------

def norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\[\d+:\d+(?::\d+)?\]", " ", text)
    return re.sub(r"[^a-z0-9']+", " ", text).strip()


def _n(text: Any) -> int:
    return len(str(text or "").split())


def tidy(doc: dict[str, Any], src: Source) -> dict[str, Any]:
    """What may be fixed without asking again: lists cut to their limits, a link not given dropped, the shape's ends
    put on the transcript's ends. Never what a reader would read differently."""
    given = {ln["url"] for s in src.speakers for ln in s["links"]}
    for key in ("claims", "lines", "shape"):
        if isinstance(doc.get(key), list):
            doc[key] = [x for x in doc[key] if isinstance(x, dict)]
    for key, most in (("words", 6), ("mentioned", 8), ("open_questions", 3), ("check", 40), ("room", 5)):
        if isinstance(doc.get(key), list):
            doc[key] = [x for x in doc[key] if isinstance(x, dict)][:most]
        else:
            doc[key] = []
    if src.chatham:
        doc["mentioned"] = []
    for m in doc["mentioned"]:
        if m.get("url") not in given:
            m["url"] = None
    for q in doc["open_questions"]:
        q["by"] = "GregorOvich"
    oma = doc.get("one_move_away")
    doc["one_move_away"] = {"by": "Phosphor", "text": str(oma["text"]).strip()} \
        if isinstance(oma, dict) and str(oma.get("text") or "").strip() else None
    shape = [s for s in doc.get("shape") or [] if isinstance(s, dict)]
    if shape:
        if (secs(shape[0].get("start")) or 0) <= 5:
            shape[0]["start"] = "00:00"
        last = secs(shape[-1].get("end"))
        if last is not None and abs(last - src.total) <= 90:
            shape[-1]["end"] = mmss(src.total)
    doc["shape"] = shape
    return doc


def problems(doc: dict[str, Any], src: Source) -> list[str]:
    """What must hold before a page may exist. Each failure is one plain line, written for the model to fix. Under the
    Chatham House rule a line quotes none of the reply's text (it is kept in page.json and requests.jsonl)."""
    bad: list[str] = []

    def said(text: Any, most: int) -> str:
        return "" if src.chatham else f": {str(text)[:most]}"
    five = doc.get("five_lines")
    if not isinstance(five, list) or len(five) != 5 or not all(isinstance(x, str) and x.strip() for x in five):
        bad.append("five_lines must be exactly five non-empty strings")
        five = []
    for i, line in enumerate(five, 1):
        if _n(line) > LIMITS["five_words"]:
            bad.append(f"five_lines {i} is {_n(line)} words (limit 22)")
    claims = doc.get("claims")
    if not isinstance(claims, list) or not 1 <= len(claims) <= 5:
        bad.append("claims must hold one to five claims")
        claims = []
    for c in claims:
        if not isinstance(c, dict) or not str(c.get("head") or "").strip():
            bad.append("a claim has no head")
        elif _n(c.get("body")) > LIMITS["body_words"]:
            bad.append(f"a claim's body is {_n(c.get('body'))} words (limit 60){said(c['head'], 50)}")
    lines = doc.get("lines") if isinstance(doc.get("lines"), list) else []
    if len(lines) > 3:
        bad.append("lines holds more than three passages")
    quotable = src.runs({src.quotable})
    everything = src.runs({"stage", "room", "unknown"})

    def found(text: str, runs: list[str]) -> bool:
        return bool(norm(text)) and any(f" {norm(text)} " in r for r in runs)
    for q in lines:
        text = str(q.get("text") or "") if isinstance(q, dict) else ""
        if _n(text) > LIMITS["line_words"]:
            bad.append(f"a line is {_n(text)} words (limit 25){said(text, 40)}")
        if not found(text, quotable):
            where = "the speaker's lines" if src.quotable == "stage" else "the transcript"
            bad.append(f"a line is not found word for word in {where}{said(text, 60)}")
    for q in doc.get("room") or []:
        if not isinstance(q, dict):
            continue
        about = str(q.get("about") or "")
        if not about.strip():
            bad.append("a question from the room has no subject")
        if '"' in about or "“" in about:
            bad.append(f"a question's subject is quoted, not described{said(about, 50)}")
        if q.get("asked"):
            if _n(q["asked"]) > LIMITS["asked_words"]:
                bad.append(f"a question as asked runs to {_n(q['asked'])} words (limit 45){said(q['asked'], 40)}")
            if not found(str(q["asked"]), everything):
                bad.append(f"a question as asked is not found word for word in the transcript{said(q['asked'], 60)}")
        if _n(q.get("answer")) > LIMITS["answer_words"]:
            bad.append(f"an answer is {_n(q.get('answer'))} words (limit 60){said(about, 40)}")
    shape = doc.get("shape") or []
    if not 1 <= len(shape) <= 8:
        bad.append(f"shape has {len(shape)} stretches (one to eight)")
    prev = 0
    for s in shape:
        a, b = secs(s.get("start")), secs(s.get("end"))
        if a is None or b is None or s.get("kind") not in ("talk", "qa", "gap"):
            bad.append(f"a stretch of the shape is not mm:ss to mm:ss of kind talk, qa or gap{said(s, 80)}")
            continue
        if abs(a - prev) > 2:
            bad.append(f"shape has a hole or an overlap at {s.get('start')}")
        if b <= a:
            bad.append(f"a stretch of the shape ends before it starts: {s.get('start')} to {s.get('end')}")
        prev = b
    if shape and abs(prev - src.total) > 2:
        bad.append(f"shape ends at {mmss(prev)}, not at the transcript's end {mmss(src.total)}")
    marked = [(secs(s.get("start")) or 0, secs(s.get("end")) or 0) for s in shape if s.get("kind") == "gap"]
    for g in src.gaps:
        if g["end"] - g["start"] >= 60 and not any(min(b, g["end"]) - max(a, g["start"]) >= (g["end"] - g["start"]) / 2
                                                   for a, b in marked):
            bad.append(f"the stretch not heard from {mmss(g['start'])} to {mmss(g['end'])} is not a gap in shape")
    for group in ("claims", "words", "lines", "room", "mentioned", "check"):
        for item in doc.get(group) or []:
            if not isinstance(item, dict) or not item.get("at"):
                continue
            at = secs(item["at"])
            if at is None:
                bad.append(f"{group}: a stamp is not mm:ss{said(repr(item['at']), 20)}")
            elif at > src.total + 2:
                bad.append(f"{group}: stamp {item['at']} is after the end ({mmss(src.total)})")
            elif any(g["start"] + 1 < at < g["end"] - 1 for g in src.gaps):
                bad.append(f"{group}: stamp {item['at']} falls inside a stretch that was not heard")
    if src.chatham:
        named = named_at(doc, src)
        if named:
            # Where, never who: the problem is kept in page.json and requests.jsonl, which name no one either.
            bad.append("this talk is under the Chatham House rule and the page names the speaker or links to them in "
                       + ", ".join(named) + ": write it with no name, as \"the speaker\"")
    if page_words(doc) > LIMITS["page_words"]:
        bad.append(f"the page is {page_words(doc)} words (limit 900); cut it")
    return [src.withhold(b) for b in bad] if src.chatham else bad


def named_at(value: Any, src: Source, path: str = "") -> list[str]:
    """The paths (`claims[0].body`) of the strings in `value` that name a withheld speaker or hold their link."""
    if isinstance(value, str):
        return [path or "the reply"] if src.leaks(value) else []
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in named_at(v, src, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in named_at(v, src, f"{path}[{i}]")]
    return []


def page_words(doc: dict[str, Any]) -> int:
    n = sum(_n(x) for x in doc.get("five_lines") or [])
    for c in doc.get("claims") or []:
        n += _n(c.get("head")) + _n(c.get("body"))
    for group, keys in (("words", ("term", "means")), ("lines", ("text",)), ("room", ("about", "asked", "answer")),
                        ("open_questions", ("text",)), ("mentioned", ("name", "what"))):
        for item in doc.get(group) or []:
            n += sum(_n(item.get(k)) for k in keys)
    return n + _n((doc.get("one_move_away") or {}).get("text"))


# --- the page -----------------------------------------------------------------------------------------------------

e = html.escape
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect "
           "width='64' height='64' fill='%23111214'/%3E%3Crect x='40' y='40' width='12' height='12' "
           "fill='%23FF4F1F'/%3E%3C/svg%3E")


def _css() -> str:
    css = (KIT / "datasheet.css").read_text(encoding="utf-8")
    for weight, name in (("400", "Regular"), ("500", "Medium")):
        data = base64.b64encode((KIT / f"mono-{name}.woff2").read_bytes()).decode()
        css = css.replace(f"{{{{MONO_{weight}}}}}", f"data:font/woff2;base64,{data}")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.sub(r"\s*\n\s*", "\n", css).strip()


def _section(num: int, sid: str, name: str, body: str, note: str = "") -> str:
    note_html = f'<p class="note">{e(note)}</p>' if note else ""
    return (f'<section class="sec {sid}" id="{sid}"><h2 class="shead"><span class="snum">{num:02d}</span>'
            f'<span class="sname">{e(name)}</span></h2>{note_html}{body}</section>')


def render(doc: dict[str, Any], src: Source, state: dict[str, Any], *, private: bool) -> str:
    """The page. `private`: his copy, with what the page was unsure of; the shared copy leaves that list out."""
    stamp = lambda at: f'<span class="stamp">{src.clock(secs(at) or 0)}</span>' if at else ""  # noqa: E731
    total = max(1, src.total)
    parts: list[tuple[str, str, str, str]] = []
    five = "".join(f'<li><span class="n">{i}</span><span class="t">{e(x)}</span></li>'
                   for i, x in enumerate(doc["five_lines"], 1))
    parts.append(("five", "The talk in five lines", f'<ol class="fivelist">{five}</ol>', ""))

    segs, legend = [], []
    for i, s in enumerate(doc["shape"], 1):
        a, b = secs(s["start"]) or 0, secs(s["end"]) or 0
        segs.append(f'<a class="seg {e(s["kind"])}" href="#s{i}" style="flex-grow:{max(1, b - a)}" '
                    f'title="{e(str(s.get("label") or ""))}"><span class="segn">{i}</span></a>')
        legend.append(f'<li id="s{i}" class="{e(s["kind"])}"><span class="ln">{i}</span><span class="lt">'
                      f'{src.clock(a)}</span><span class="ll">{e(str(s.get("label") or ""))}</span>'
                      f'<span class="ld">{max(1, round((b - a) / 60))} min</span></li>')
    pins = "".join(f'<a class="pin" href="#c{i}" style="left:{min(100, (secs(c.get("at")) or 0) / total * 100):.2f}%" '
                   f'title="Claim {i}"><span>{i}</span></a>' for i, c in enumerate(doc["claims"], 1))
    moments = [a for a in (_epoch(x) for x in src.record.get("alive") or []) if a is not None and src.t0 <= a <= src.t1]
    alive = "".join(f'<span class="alive" style="left:{(a - src.t0) / total * 100:.2f}%"></span>' for a in moments)
    key = ['<span class="key-pin">a claim was made</span>']
    if alive:
        key.append('<span class="key-alive">the room came alive</span>')
    if any(s["kind"] == "qa" for s in doc["shape"]):
        key.append('<span class="key-qa">questions</span>')
    if any(s["kind"] == "gap" for s in doc["shape"]):
        key.append('<span class="key-gap">not heard</span>')
    parts.append(("shape", "The shape of the talk",
                  f'<div class="stripwrap"><div class="marks">{alive}{pins}</div>'
                  f'<div class="strip">{"".join(segs)}</div>'
                  f'<div class="ends"><span>{src.clock(0)}</span><span>{src.clock(src.total)}</span></div></div>'
                  f'<p class="key">{"".join(key)}</p><ol class="legend">{"".join(legend)}</ol>', ""))

    claims = "".join(f'<article class="claim" id="c{i}"><p class="cmeta"><span class="cn">Claim {i}</span>'
                     f'{stamp(c.get("at"))}</p><h3>{e(str(c["head"]))}</h3>'
                     f'<p class="cbody">{e(str(c.get("body") or ""))}</p></article>'
                     for i, c in enumerate(doc["claims"], 1))
    parts.append(("claims", "What was claimed", claims, ""))
    if doc.get("lines"):
        parts.append(("lines", "Lines, as heard", "".join(
            f'<figure class="line"><blockquote>{e(str(q["text"]))}</blockquote><figcaption><span class="asheard">'
            f'as heard</span>{stamp(q.get("at"))}</figcaption></figure>' for q in doc["lines"]), ""))
    if doc.get("words"):
        parts.append(("words", "Words it used", '<dl class="wordlist">' + "".join(
            f'<div class="word"><dt>{e(str(w.get("term") or ""))}</dt><dd>{e(str(w.get("means") or ""))}</dd></div>'
            for w in doc["words"]) + "</dl>", ""))
    if doc.get("room"):
        room = "".join(
            f'<li><p class="q"><span class="qk">Asked about</span><span class="qt">{e(str(q["about"]))}</span></p>'
            + (f'<p class="asked"><span class="askk">As asked</span><span class="askt">{e(str(q["asked"]))}</span></p>'
               if q.get("asked") else "")
            + f'<p class="a">{e(str(q.get("answer") or ""))}</p>{stamp(q.get("at"))}</li>' for q in doc["room"])
        parts.append(("room", "Questions from the room", f'<ol class="qa">{room}</ol>',
                      "Each question is given by its subject and, where it was heard clearly, as it was asked. "
                      "No one who asked is named."))
    agents = ""
    if doc.get("open_questions"):
        agents += ('<div class="agent gregorovich"><p class="aname">GregorOvich</p>'
                   '<p class="akind">Questions it leaves open</p><ul>'
                   + "".join(f"<li>{e(str(q.get('text') or ''))}</li>" for q in doc["open_questions"])
                   + "</ul></div>")
    if doc.get("one_move_away"):
        agents += ('<div class="agent phosphor"><p class="aname">Phosphor</p><p class="akind">One move away</p>'
                   f'<p class="oma">{e(doc["one_move_away"]["text"])}</p></div>')
    if agents:
        parts.append(("agents", "From the two agents who listened", f'<div class="agentgrid">{agents}</div>',
                      "These are the agents' own readings. The speaker did not say them."))
    if doc.get("mentioned"):
        rows = ""
        for m in doc["mentioned"]:
            name = (f'<a class="mname" href="{e(m["url"])}" rel="noreferrer">{e(str(m.get("name") or ""))}</a>'
                    if m.get("url") else f'<span class="mname">{e(str(m.get("name") or ""))}</span>')
            rows += f'<li>{name}<span class="mwhat">{e(str(m.get("what") or ""))}</span>{stamp(m.get("at"))}</li>'
        parts.append(("mentioned", "Mentioned in the talk", f'<ul class="mlist">{rows}</ul>', ""))
    links = [(s["name"], ln) for s in src.speakers for ln in s["links"]]
    if links:
        many = len({n for n, _ in links}) > 1
        items = "".join(f'<li><a href="{e(ln["url"])}" rel="noreferrer">{e((n + ": ") if many else "")}{e(ln["label"])}'
                        f'</a></li>' for n, ln in links)
        parts.append(("speaker", "The speaker's own work" if not many else "The speakers' own work",
                      f'<ul class="links">{items}</ul>', ""))
    body = "".join(_section(i, sid, name, b, note) for i, (sid, name, b, note) in enumerate(parts, 1))
    if private:
        body = mark_unsure(body, [str(c.get("heard") or "") for c in doc.get("check") or []])

    read_min = max(1, round(page_words(doc) / 230))
    heard = src.heard() + (" (came in late)" if src.late else "")
    facts = [("When", src.when()), ("Where", src.stage), ("Heard", heard), ("Read", f"{read_min} min")]
    facts_html = "".join(f'<li><span class="k">{k}</span><span class="v">{e(v)}</span></li>' for k, v in facts if v)
    event = os.environ.get(EVENT_ENV, "").strip()
    event = event[4:] if event.lower().startswith("the ") else event
    eyebrow = ' <span class="sep">·</span> '.join(f"<span>{e(x)}</span>" for x in (event, src.track) if x)
    names = CHATHAM_LINE if src.chatham else ", ".join(s["name"] for s in src.speakers)
    mast = (f'<header class="mast"><p class="eyebrow"><span class="mark">✦</span>{eyebrow}</p>'
            f'<h1 class="title">{e(src.title)}</h1><p class="who"><span class="name">{e(names)}</span></p>'
            f'<ul class="facts">{facts_html}</ul></header>')

    seen = state.get("seen")
    if seen:
        changes = int(state.get("changes") or 0)
        said = (f"{changes} change{'s' if changes != 1 else ''} made at their word" if changes
                else "no changes asked")
        seal = ('<div class="seal seen"><span class="dot"></span><span class="sealk">Seen by the speaker</span>'
                f'<span class="sealv">{e(str(seen))}, {said}</span></div>')
    else:
        seal = ('<div class="seal unseen"><span class="dot"></span>'
                '<span class="sealk">Not yet seen by the speaker</span>'
                '<span class="sealv">Read it as one listener\'s notes</span></div>')
    written = state.get("written") or ""
    token = state.get("token") or ""
    colophon = (f'<footer class="colophon" id="foot">{seal}'
                f'<p>Written by Atin\'s agents, GregorOvich and Phosphor, with Claude Opus, from what Atin\'s own '
                f'recorder heard in the room.{(" Written " + e(written) + ".") if written else ""} It is a summary, '
                'not a transcript. The words are ours, except the lines marked “as heard” and the questions as asked.'
                '</p><p>Wrong, or yours and you want it gone? Tell Atin and it is fixed or taken down within the hour.'
                '</p><p class="foragents"><span class="mark">✦</span>For agents: '
                f'<a href="{e(token)}.txt">this page as plain text</a></p></footer>')
    unsure = ""
    if private and doc.get("check"):
        rows = "".join(f'<li>{stamp(c.get("at"))}<span class="uh">{e(str(c.get("heard") or ""))}</span>'
                       f'<span class="uw">{e(str(c.get("why") or ""))}</span></li>' for c in doc["check"])
        n = len(doc["check"])
        # Where the phone opens his copy before a first share: the first marked name, else this list.
        first = "" if 'id="unsure-1"' in body else '<span id="unsure-1"></span>'
        unsure = (f'<details class="unsure" id="unsure" open>{first}<summary>'
                  '<span class="uk">For you and the speaker only</span>'
                  f'<span class="us">What this page was unsure of: {n} thing{"s" if n != 1 else ""}</span></summary>'
                  '<p class="note">The ear mishears names and terms. Each one below was kept as heard, or corrected '
                  'only where the transcript itself settles it. This list is cut from the page before it is shared.'
                  f'</p><ul class="ulist">{rows}</ul></details>')
    return ("<!doctype html>\n"
            '<html lang="en" data-look="datasheet">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            '<meta name="robots" content="noindex, nofollow, noarchive">\n'
            '<meta name="referrer" content="no-referrer">\n'
            f"<title>{e(src.title)}</title>\n"
            '<meta property="og:title" content="A talk page">\n'
            '<meta property="og:description" content="Shared in person. Open the link to read it.">\n'
            '<meta name="description" content="Shared in person. Open the link to read it.">\n'
            f'<link rel="icon" type="image/svg+xml" href="{FAVICON}">\n'
            f"<style>\n{_css()}\n</style>\n</head>\n"
            f'<body class="talk">\n<div class="page">\n{mast}\n<main>{body}</main>\n{colophon}\n{unsure}\n</div>\n'
            "</body>\n</html>\n")


def mark_unsure(body: str, terms: list[str]) -> str:
    """His copy only: each name or term the page was unsure of, marked wherever the page's words hold it, the first
    one `id="unsure-1"` (the phone opens his copy there before a first share). Only text between tags is touched."""
    wanted = sorted({e(t.strip()) for t in terms if len(t.strip()) >= 2}, key=len, reverse=True)
    if not wanted:
        return body
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in wanted) + r")(?!\w)", re.I)
    out, inside, first = [], 0, True
    for piece in re.split(r"(<[^>]+>|&#?\w+;)", body):              # never inside a tag or an entity
        if piece.startswith("&"):
            out.append(piece)
        elif piece.startswith("<"):
            inside += 1 if piece.startswith("<mark") or piece.startswith("<a ") else 0
            inside -= 1 if piece in ("</mark>", "</a>") else 0
            out.append(piece)
        elif piece and inside <= 0:
            def one(m: re.Match) -> str:
                nonlocal first
                mid = ' id="unsure-1"' if first else ""
                first = False
                return f'<mark class="um"{mid}>{m.group(0)}</mark>'
            out.append(pattern.sub(one, piece))
        else:
            out.append(piece)
    return "".join(out)


def plain(doc: dict[str, Any], src: Source, state: dict[str, Any]) -> str:
    """The page as plain text, for the other agents at the conference."""
    at = lambda x: f" [{src.clock(secs(x) or 0)}]" if x else ""  # noqa: E731
    names = CHATHAM_LINE if src.chatham else ", ".join(s["name"] for s in src.speakers)
    out = [f"# {src.title}", f"{names}. {', '.join(x for x in (src.when(), src.stage) if x)}. Heard {src.heard()}.",
           "", "## The talk in five lines", *[f"{i}. {x}" for i, x in enumerate(doc["five_lines"], 1)],
           "", "## What was claimed"]
    for i, c in enumerate(doc["claims"], 1):
        out += [f"{i}. {c['head']}{at(c.get('at'))}", f"   {c.get('body') or ''}"]
    if doc.get("lines"):
        out += ["", "## Lines, as heard"] + [f"- \"{q['text']}\"{at(q.get('at'))}" for q in doc["lines"]]
    if doc.get("words"):
        out += ["", "## Words it used"] + [f"- {w.get('term')}: {w.get('means')}" for w in doc["words"]]
    if doc.get("room"):
        out += ["", "## Questions from the room (no one who asked is named)"]
        for q in doc["room"]:
            out.append(f"- Asked about: {q['about']}{at(q.get('at'))}")
            if q.get("asked"):
                out.append(f"  As asked: \"{q['asked']}\"")
            out.append(f"  Answer: {q.get('answer') or ''}")
    if doc.get("open_questions") or doc.get("one_move_away"):
        out += ["", "## From the two agents who listened (their readings, not the speaker's words)"]
        out += [f"- GregorOvich: {q.get('text')}" for q in doc.get("open_questions") or []]
        if doc.get("one_move_away"):
            out.append(f"- Phosphor: {doc['one_move_away']['text']}")
    if doc.get("mentioned"):
        out += ["", "## Mentioned in the talk"]
        out += [f"- {m.get('name')}: {m.get('what')}" + (f" <{m['url']}>" if m.get("url") else "")
                for m in doc["mentioned"]]
    links = [(s["name"], ln) for s in src.speakers for ln in s["links"]]
    if links:
        out += ["", "## The speaker's own work"] + [f"- {n}: {ln['label']} <{ln['url']}>" for n, ln in links]
    seen = state.get("seen")
    out += ["", "---", "Written by Atin's agents, GregorOvich and Phosphor, with Claude Opus, from what Atin's own "
            "recorder heard in the room. A summary, not a transcript.",
            f"Seen by the speaker: {seen}." if seen else "Not yet seen by the speaker.",
            "Wrong, or yours and you want it gone? Tell Atin and it is fixed or taken down within the hour."]
    return "\n".join(out) + "\n"


# --- the store ----------------------------------------------------------------------------------------------------

def page_dir(record_id: str, home: Path | None = None) -> Path:
    if not ID_RE.match(record_id):
        raise ValueError(f"not a record id: {record_id!r}")
    return folder(home) / record_id


def read_state(record_id: str, home: Path | None = None) -> dict[str, Any] | None:
    try:
        data = json.loads((page_dir(record_id, home) / "page.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_state(state: dict[str, Any], home: Path | None = None) -> None:
    where = page_dir(state["id"], home)
    where.mkdir(parents=True, exist_ok=True)
    _write(where / "page.json", json.dumps(state, ensure_ascii=False, indent=1) + "\n")


_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


@contextlib.contextmanager
def held(record_id: str, home: Path | None = None) -> Any:
    """One change to a page at a time, across the server's threads and a `familiar pages` command at once. Every
    change reads page.json again inside, so none writes back an older copy over another's."""
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(record_id, threading.Lock())
    where = page_dir(record_id, home)
    where.mkdir(parents=True, exist_ok=True)
    with lock, open(where / ".lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _fresh(record_id: str, home: Path | None) -> dict[str, Any]:
    state = read_state(record_id, home)
    if state is None:
        raise HostError("unknown_page", 404)
    return state


def states(home: Path | None = None) -> list[dict[str, Any]]:
    root = folder(home)
    found = [read_state(p.name, home) for p in sorted(root.iterdir()) if p.is_dir() and ID_RE.match(p.name)] \
        if root.is_dir() else []
    return [s for s in found if s]


def by_token(token: str, home: Path | None = None) -> dict[str, Any] | None:
    if not TOKEN_RE.match(token):
        return None
    return next((s for s in states(home) if s.get("token") == token), None)


def render_files(state: dict[str, Any], home: Path | None = None) -> None:
    """(Re)writes private.html, page.html and page.txt from doc.json and source.json, as the state now stands."""
    where = page_dir(state["id"], home)
    doc = json.loads((where / "doc.json").read_text(encoding="utf-8"))
    src = Source(json.loads((where / "source.json").read_text(encoding="utf-8")))     # its speakers resolved
    _write(where / "private.html", render(doc, src, state, private=True))
    _write(where / "page.html", render(doc, src, state, private=False))
    _write(where / "page.txt", plain(doc, src, state))


def make(record: dict[str, Any], home: Path | None = None, *, model_name: str | None = None,
         effort: str | None = None, token: str | None = None, prior: dict[str, Any] | None = None) -> dict[str, Any]:
    """Composes, checks and writes one page from one record (blocking: the server runs it in a thread). Returns the
    page's state: `made`; `failed` with its `problems`; `waiting` (a request failed in transit: a later pass tries
    again, up to TRIES); `skipped` with its `reason` (nothing asked); or `down`, if it was taken down meanwhile.
    page.json says `composing` before the first call, every call is a row of requests.jsonl whatever comes of it (the
    ceiling counts them), and the result is written under the page's lock, never over a page taken down."""
    from familiar.listener import est_usd
    src = Source(record, load_people(), heard_by_session(record, home))   # (w22 T1b) only where a talk was heard
    name, level = model()
    name, level = model_name or name, effort or level
    prior = prior or {}
    state: dict[str, Any] = {"id": src.id, "title": src.title, "speakers": [s["name"] for s in src.speakers],
                             "talk_ends_at": dt.datetime.fromtimestamp(src.ends, src.zone).isoformat(),
                             "model": name, "usd": float(prior.get("usd") or 0.0), "attempts": 0,
                             "tries": int(prior.get("tries") or 0),
                             "token": token or prior.get("token") or secrets.token_urlsafe(16)}
    if prior.get("state") == "composing":
        state["restarted"] = True                         # a stale `composing` is tried once more, never again
    if src.chatham:
        state["chatham"] = True
    if src.words < MIN_WORDS:
        return {**state, "state": "skipped", "reason": "too_little_heard", "words": src.words}
    where = page_dir(src.id, home)
    where.mkdir(parents=True, exist_ok=True)
    # (D3; the verifier of b9094a4c, F4, and Astra's item 1) until the check confirms the record's talk, source.json
    # holds none of a talk the room heard naming none, only what main makes the page from (`unsaid`): a skip on the
    # check, or a strike while it is out, finds none of it there
    bare = None if confirmed(None, record) else unsaid(record, home)
    kept = src.kept()
    if bare is not None and unnamed_in(src, record, home, bare):
        # (D3; the verifier's F7, train 108) only the lines both sources hold: with the talk naming none unsaid, a
        # session whose only room word it was falls back to its whole visit (`unsaid`), hallway included, which the
        # full source never held; a skip on the check leaves neither talk's lines nor the hallway here
        full = {(round(src.t0 + ln["at"], 3), ln["text"]) for ln in src.lines}
        kept = bare.kept()
        kept["lines"] = [k for k, ln in zip(kept["lines"], bare.lines, strict=True)
                         if (round(bare.t0 + ln["at"], 3), ln["text"]) in full]
    with held(src.id, home):
        now = read_state(src.id, home)
        if now is not None and now.get("state") == "down":         # taken down before it was composed: it stands
            log("down_while_composing", record=src.id)
            return now
        if src.id in _STRUCK:
            if _struck_since(record, home):
                # (d3) a strike took from the record since it was read: nothing of the copy read is written, and the
                # next pass makes the page from the record as it now stands
                log("struck_while_reading", record=src.id)
                return {**state, "state": "struck"}
            _STRUCK.discard(src.id)                                 # a copy read after the strike: checked no more
        # (D3) the copy is the record on disk (as `due` and `familiar pages make` give it): a strike after the check,
        # from any process, is asked of the disk (a copy held only in memory is not)
        tracked = not _struck_since(record, home)
        if not tracked and (realm_root("personal", home) / ATTENDED / f"{src.id}.json").exists() \
                and _gone_since(record, home):
            # (D3, Astra on 8d99d6f8, item 1) a strike from another process (the server's while `familiar pages make`
            # runs) took from the record after this copy was read and before any source was here for it to take
            # down: nothing of the copy is written, and the next pass makes the page from the record as it now stands
            log("struck_while_reading", record=src.id)
            return {**state, "state": "struck"}
        _write(where / "source.json", json.dumps(kept, ensure_ascii=False, indent=1) + "\n")
        write_state({**state, "state": "composing", "began_at": now_local()}, home)
    # (D3) the transcript against the talk the record names, once a page (a retry keeps the first answer); never under
    # the Chatham House rule (no name may reach a request) nor with no model
    heard = None
    if check_on():                                  # off (`FAMILIAR_PAGES_CHECK=off familiar pages make --again`): none
        heard = prior.get("heard_check") if isinstance(prior.get("heard_check"), dict) else None
        if heard is not None:
            # (D3, Astra on 2f511e10, item 4) an earlier pass's answer: the copy of the record it read is not known
            # (a strike since may have taken the line it quotes, and its scrub of page.json may come after `prior`
            # was read), so it is kept without anything that may quote one
            heard = {k: v for k, v in heard.items() if k not in ("line", "why", "problems")}
        if heard is None:
            heard = {"verdict": "unchecked", "at": now_local()} if name == "fake" or src.chatham \
                else heard_check(src, record, name, home)
            state["usd"] = round(state["usd"] + float(heard.get("usd") or 0.0), 6)
            if _struck_under(src.id, record, home, tracked):      # (d3; Astra on 9ea22921, item 6) its line, read
                heard = unquoted(heard)                            # from the copy before the strike, is not kept
    if heard is not None:
        state["heard_check"] = heard
        if tracked:
            _CHECKED[src.id] = record               # (D3) what the check read: `_settle` asks the disk against it
    away = heard_outcome(heard, record, home)
    if away is not None:                                          # never offered under a name its content contradicts
        state.update(state="skipped", **away)
        return _settle(state, home)
    now_record = _reread(record, home) if heard is not None else None
    if now_record is not None:          # (D3) changed while the check was out: the page is of the record as it is now
        gone = {(ln.get("start"), ln.get("text")) for ln in record.get("lines") or []} \
            - {(ln.get("start"), ln.get("text")) for ln in now_record.get("lines") or []}
        record, src = now_record, Source(now_record, load_people(), heard_by_session(now_record, home))
        tracked = True                                              # read from disk just now
        _CHECKED[src.id] = record
        if gone and heard is not None:
            # (D3, Astra on 430e00e4, item 2) lines taken from the record (a strike) since the check read it: its
            # answer keeps nothing that may quote one, as a strike while composing leaves it
            heard = {k: v for k, v in heard.items() if k not in ("line", "why", "problems")}
            state["heard_check"] = heard
            log("check_quote_dropped", record=src.id, lines=len(gone))
        state.update(title=src.title, speakers=[s["name"] for s in src.speakers])
        if src.chatham:
            state["chatham"] = True
        log("reread_after_check", record=src.id, words=src.words)
        if src.words < MIN_WORDS:
            state.update(state="skipped", reason="too_little_heard", words=src.words)
            with held(src.id, home):
                # (D3, Astra on 2f511e10, item 1) the source written before the check is of a copy that is no longer
                # the record (a strike from another process can land before that write, `familiar pages make`, and
                # find no page to take down): empty, as a strike leaves one
                current = read_state(src.id, home)
                if current is None or current.get("state") != "down":
                    _write(where / "source.json", "")
            return _settle(state, home)
    # (D3, Astra on 6c40a904, item 1) built again after the check, never the one written before it: the room's words
    # can change while the check is out (a closing cue it confirms), the record not
    bare = None if confirmed(heard, record) else unsaid(record, home)
    out = bare if bare is not None and unnamed_in(src, record, home, bare) else src
    if out is bare:
        # (D3) lines the room heard as a talk naming none (parallel talks on, his stage unknown) reach a page only
        # under a name the check confirmed (Merge's verifier of 8586af48, B1 and B2: on `unclear` a hallway, or the
        # other parallel talk's words, became a page under his day's talk). Else the page is made as main makes it,
        # from what is left without them, and source.json keeps none of them (the verifier of 726fea70, L1 and F1:
        # the talk just after a parallel slot lost its page to a few lines of that slot)
        log("unnamed_left_out", record=src.id, words=out.words, verdict=(heard or {}).get("verdict"))
    with held(src.id, home):
        current = read_state(src.id, home)
        if current is not None and current.get("state") == "down":
            log("down_while_composing", record=src.id)
            return current
        # (D3, Astra on b9094a4c, item 2) a strike since the record was read: nothing of that copy is written (the
        # source owed can hold a line the one written lacked, which `strike_page` never saw there), nor kept of the
        # check's answer (the verifier of 6c40a904, F9: a skip settled after the strike). Asked of the record on disk,
        # never of `_STRUCK` alone: that is this process's, and a strike the server makes while `familiar pages make`
        # runs marks only the server's (Astra on 430e00e4, item 1)
        struck = tracked and _struck_since(record, home)
        if not struck and out.kept() != kept:   # (D3) the source owed is not the one written: its talk confirmed, the
            kept = out.kept()                   # record read again, or rebuilt; `kept` stays what source.json holds
            _write(where / "source.json", json.dumps(kept, ensure_ascii=False, indent=1) + "\n")   # (Chatham, F3)
    if struck:                                          # the next pass makes the page from the record as it stands
        log("struck_while_reading", record=src.id)
        if heard is not None:                                       # nothing that may quote the copy read
            state["heard_check"] = {k: v for k, v in heard.items() if k not in ("line", "why", "problems")}
        state.update(state="waiting", failed_at=now_local())
        return _settle(state, home)
    if out is bare and out.words < MIN_WORDS:
        state.update(state="skipped", reason="unconfirmed", words=out.words)
        return _settle(state, home)
    src = out
    event = os.environ.get(EVENT_ENV, "").strip() or None
    doc, bad, again, broke, struck, down = None, [], None, False, False, False
    for attempt in (1, 2):
        request = None
        if attempt > 1:
            # (D3, Astra on 8d99d6f8, item 2) a strike can finish after the first call's own check, while its row is
            # written and logged: asked again of the disk and the page's state right before the retry is sent, so a
            # retry goes out only with a copy no strike had taken from when it left (one that lands while it is out
            # is the first call's case: never asked again, nothing written)
            with held(src.id, home):
                if name != "fake":
                    # (D3, Astra on ef1b1f0f, item 2) built first, then the look, under the same lock: only the sending
                    # follows the look (a strike's record is saved off this lock, so the look must come last)
                    try:
                        request = build_request(src, name, level, event, again)
                    except Exception:                              # noqa: BLE001 (built again below, where it counts)
                        request = None
                struck, down = _halted(src.id, record, home, tracked)
            if struck or down:
                break
        state["attempts"] = attempt
        began = time.monotonic()
        text, usage, broke = "", {}, False
        try:
            if name == "fake":
                text = json.dumps(fake_doc(src))
            else:
                text, usage = ask(request or build_request(src, name, level, event, again))
        except Exception as exc:                                   # noqa: BLE001 (a dropped stream, a timeout, a 529)
            bad, broke = [f"the request failed: {type(exc).__name__}"], True
        else:
            try:
                doc = parse_reply(text)
                bad = problems(tidy(doc, src), src) if doc is not None \
                    else ["the reply held no JSON object with five_lines"]
            except Exception as exc:                               # noqa: BLE001 (a reply of the wrong shape)
                doc, bad = None, [f"the reply could not be read: {type(exc).__name__}"]
        usd = est_usd(name, usage) if usage else 0.0
        state["usd"] = round(state["usd"] + usd, 6)
        row = {"at": now_local(), "model": name, "trigger": "page", "record": src.id, "attempt": attempt,
               "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
               "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
               "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"), "usd": round(usd, 6),
               "latency_s": round(time.monotonic() - began, 2), "ok": not bad, "problems": bad}
        # (d3; Astra on 9ea22921, item 6) a strike took from the record while this call was out: its row keeps its
        # numbers and spend and none of the words it was sent or given (`problems` may quote them), as
        # `strike_page` leaves the rows before it, and it is never asked again with that copy
        with held(src.id, home):
            # (D3, Astra on 8d99d6f8, item 2) asked and written under the page's lock, which `strike_page` holds while
            # it empties the rows of a page it takes down, from any process: a strike finds this row there, or is seen
            # here first
            struck, down = _halted(src.id, record, home, tracked)
            if struck:
                row.update(problems=[], struck=True)
            folder(home).mkdir(parents=True, exist_ok=True)
            with REQUESTS_LOCK:                                    # (d3) a strike may rewrite it meanwhile
                append_jsonl(folder(home) / "requests.jsonl", row)
        log("composed", record=src.id, attempt=attempt, ok=not bad, problems=len(bad), usd=round(usd, 4),
            latency_s=row["latency_s"])
        if not bad or broke or struck or down:
            break
        again = (text, bad)
    if struck:
        # (d3; Astra on 9ea22921, item 6) nothing of the copy read before the strike is written: a page whose source
        # held the span is taken down (`strike_page`, which stands); else a later pass makes it from the record as it
        # now stands (`waiting`, no try counted)
        log("struck_while_composing", record=src.id)
        if heard is not None:
            state["heard_check"] = unquoted(heard)
        state.update(state="waiting", failed_at=now_local())
        return _settle(state, home)
    if broke:
        state["tries"] += 1
        late = state["tries"] >= TRIES or state.get("restarted")
        state.update(state="failed" if late else "waiting", problems=bad, failed_at=now_local())
        return _settle(state, home)
    if bad or doc is None:
        state.update(state="failed", problems=bad, failed_at=now_local())
        return _settle(state, home)
    if unsure(heard, record):                                     # (D3) his copy opens on it before a share
        doc["check"] = [{"at": "00:00", "heard": src.title, "why": UNSURE_TALK}, *(doc.get("check") or [])]
    made = dt.datetime.now().astimezone()
    state.update(state="made", made_at=now_local(), unsure=len(doc.get("check") or []), words=page_words(doc),
                 written=f"{made:%a} {made:%b} {made.day}, {hm(made.timestamp(), made.tzinfo)}")
    forms = {"private.html": render(doc, src, state, private=True), "page.html": render(doc, src, state, private=False),
             "page.txt": plain(doc, src, state)}
    if src.chatham:
        # Every form a reader, an agent or the phone could see, checked before the page counts as made.
        seen = {**forms, "page.json": json.dumps(state, ensure_ascii=False), "doc.json": json.dumps(doc),
                "source.json": json.dumps(kept, ensure_ascii=False), "the card": card_text(state),
                "the API": json.dumps(public(state), ensure_ascii=False)}
        low = {form: text.lower() for form, text in seen.items()}
        named = [form for form, text in seen.items() if src.leaks(visible(form, text))
                 or any(link and link in low[form] for link in src.hidden_links)]
        if named:
            state.update(state="failed", problems=[f"Chatham House: {', '.join(named)} would name the speaker"],
                         failed_at=now_local())
            return _settle(state, home)
    return _settle(state, home, doc=doc, forms=forms)


_CHECKED: dict[str, dict[str, Any]] = {}   # (D3) record id -> the copy its page's check read (`make`, for `_settle`)


def _gone_since(record: dict[str, Any], home: Path | None) -> bool:
    """(D3) Whether the record on disk lacks a line (by start and text) or a talk card (by id and moment) of the copy
    `record`: a strike took it since that was read. A line or card added since is not. One that cannot be read counts
    as gone."""
    try:
        now = json.loads((realm_root("personal", home) / ATTENDED / f"{record['id']}.json").read_text(encoding="utf-8"))
        # (D3, the verifier's N1 on ef1b1f0f) an entry that is not an object is no line or card a strike could take:
        # skipped, so a record holding one is never read as struck at every pass
        kept = {(ln.get("start"), ln.get("text")) for ln in now.get("lines") or [] if isinstance(ln, dict)}
        shown = {(c.get("id"), c.get("at")) for c in now.get("talk_cards") or [] if isinstance(c, dict)}
        return any((ln.get("start"), ln.get("text")) not in kept for ln in record.get("lines") or []
                   if isinstance(ln, dict)) \
            or any((c.get("id"), c.get("at")) not in shown for c in record.get("talk_cards") or []
                   if isinstance(c, dict))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def _settle(state: dict[str, Any], home: Path | None, *, doc: dict[str, Any] | None = None,
            forms: dict[str, str] | None = None) -> dict[str, Any]:
    """Writes a page's outcome under its lock, unless it was taken down while it was composed (then that stands)."""
    read = _CHECKED.pop(state["id"], None)
    with held(state["id"], home):
        now = read_state(state["id"], home)
        if now is not None and now.get("state") == "down":
            log("down_while_composing", record=state["id"])
            return now
        check = state.get("heard_check")
        if read is not None and isinstance(check, dict) and {"line", "why", "problems"} & set(check) \
                and _gone_since(read, home):
            # (D3, Astra on 8f83f955) a strike took a line of the record the check read, at any point before this
            # write (a skip on the check included): its answer keeps nothing that may quote it, whatever source.json
            # holds (`strike_page` takes down only a page whose source holds the line, and one settled later than
            # it ran is left to this)
            state["heard_check"] = {k: v for k, v in check.items() if k not in ("line", "why", "problems")}
            log("check_quote_dropped", record=state["id"], by="settle")
        where = page_dir(state["id"], home)
        if doc is not None:
            _write(where / "doc.json", json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        for name, text in (forms or {}).items():
            _write(where / name, text)
        write_state(state, home)
    return state


# --- the host -----------------------------------------------------------------------------------------------------

class HostError(RuntimeError):
    def __init__(self, reason: str, status: int | None = None):
        super().__init__(reason)
        self.reason, self.status = reason, status


def _call(method: str, url: str, body: bytes | None, token: str, kind: str = "text/html; charset=utf-8",
          extra: dict[str, str] | None = None) -> dict:
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": kind,
                                          "User-Agent": "familiar-pages/1", **(extra or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            reason = json.loads(exc.read() or b"{}").get("error") or f"http_{exc.code}"
        except ValueError:
            reason = f"http_{exc.code}"
        raise HostError(reason, exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HostError(f"unreachable: {exc}") from None


def publish(record_id: str, home: Path | None = None) -> dict[str, Any]:
    """Puts the shared copy (no unsure list) and its text on the host. Returns the state with `url`, `shared_at`."""
    with held(record_id, home):
        return _publish(_fresh(record_id, home), home)


def _publish(state: dict[str, Any], home: Path | None) -> dict[str, Any]:
    base, secret = host(), admin_token()
    if not base:
        raise HostError("no_host")
    if not secret:
        raise HostError("no_key")
    if state.get("state") != "made":
        raise HostError("not_made" if state.get("state") != "down" else "gone")
    where, token = page_dir(state["id"], home), state["token"]
    # From the first PUT on, a takedown must reach the host, even if the second PUT fails.
    if not state.get("put_at"):
        state["put_at"] = now_local()
        write_state(state, home)
    # The host takes an unseen page down by itself at the sweep's moment (14 days after the talk), so it comes down
    # even if no server of ours is running then; a page the speaker has seen is put with no expiry, which clears it.
    ends = _epoch(state.get("talk_ends_at"))
    expiry = {"X-Expires-At": str(int(ends + EXPIRE_DAYS * 86400))} if ends and not state.get("seen") else {}
    _call("PUT", f"{base}/admin/t/{token}", (where / "page.html").read_bytes(), secret, extra=expiry)
    _call("PUT", f"{base}/admin/t/{token}.txt", (where / "page.txt").read_bytes(), secret, "text/plain; charset=utf-8",
          extra=expiry)
    state.update(url=f"{base}/t/{token}", shared_at=state.get("shared_at") or now_local(), published_at=now_local())
    write_state(state, home)
    log("shared", record=state["id"])
    return state


def take_down(record_id: str, reason: str, home: Path | None = None) -> dict[str, Any]:
    """Takes a page down for good: off the host (when anything of it was ever put there; the host keeps the token
    gone) and never shared again. A page never put on the host comes down here only."""
    with held(record_id, home):
        state = _fresh(record_id, home)
        if state.get("state") == "down":
            return state
        if state.get("put_at") or state.get("shared_at"):
            base, secret = host(), admin_token()
            if not base or not secret:
                raise HostError("no_host" if not base else "no_key")
            _call("DELETE", f"{base}/admin/t/{state['token']}", None, secret)
        state.update(state="down", down_at=now_local(), down_reason=reason)
        write_state(state, home)
    log("down", record=record_id, reason=reason)
    return state


# --- a strike (d3) ------------------------------------------------------------------------------------------------

STRUCK_FORMS = ("source.json", "doc.json", "private.html", "page.html", "page.txt")
STRUCK_STATE = ("problems",)       # page.json fields that may quote the page's words; `heard_check` loses `line`, `why`
_STRUCK: set[str] = set()          # records a strike took from, in this process: `make` reads one again before writing
REQUESTS_LOCK = threading.Lock()   # requests.jsonl: appended by a page's calls, rewritten by a strike (this process)
STRIKE_OWED = "strike_owed.json"   # (d3; Astra on 8d99d6f8, item 3) a strike's page step not yet run: times, no words
_OWED_LOCK = threading.Lock()      # the owed files (this process: only the server's strikes and passes write them)


def _struck_since(record: dict[str, Any], home: Path | None) -> bool:
    """(d3) Whether the record on disk is no longer the copy `record` (a strike rewrote it since that was read). Not
    Page Names' `_changed`, which asks whether the record moved under its check."""
    try:
        return json.loads((realm_root("personal", home) / ATTENDED / f"{record['id']}.json").read_text(
            encoding="utf-8")) != record
    except (OSError, ValueError):
        return True


def _struck_under(record_id: str, record: dict[str, Any], home: Path | None, tracked: bool = False) -> bool:
    """(d3; Astra on 9ea22921, item 6) Whether a strike took from the record since `record`, the copy a page's call
    was made from, was read. Never with no strike marked in this process (`_STRUCK`), unless the copy was the record
    on disk when `make` began (`tracked`): then the disk says, by a line or talk card of the copy gone from it (never
    one added), as a strike from another process (the server's while `familiar pages make` runs) marks only its own
    (D3, Astra on 2f511e10, item 3)."""
    return (record_id in _STRUCK and _struck_since(record, home)) or (tracked and _gone_since(record, home))


def _halted(record_id: str, record: dict[str, Any], home: Path | None, tracked: bool) -> tuple[bool, bool]:
    """(D3, Astra on 8d99d6f8, item 2) For a page's composing call, under the page's lock: whether a strike took from
    the copy it is made from (`_struck_under`, or the page taken down for a strike, which a copy not on disk cannot
    show), and whether the page is down at all (nothing more is asked for it)."""
    now = read_state(record_id, home) or {}
    return (_struck_under(record_id, record, home, tracked) or now.get("down_reason") == "struck",
            now.get("state") == "down")


def unquoted(heard: dict[str, Any]) -> dict[str, Any]:
    """(d3) A check's answer without what may quote the transcript (`line`, `why`, `problems`): its verdict and
    numbers stay."""
    return {k: v for k, v in heard.items() if k not in ("line", "why", "problems")}


def struck_records(record_ids: list[str]) -> None:
    """(d3) Records a strike is about to take from (marked before it writes them): a page begun from a copy read
    before the strike writes nothing (`make`); the first make that reads one unchanged clears its mark."""
    _STRUCK.update(record_ids)


def holds(source: dict[str, Any], lines: list[dict[str, Any]], cards: list[dict[str, Any]]) -> bool:
    """(d3) Whether a page's source.json holds any of a record's lines or talk cards (as `Attendance.strike` returns
    them). source.json keeps no ids, and under the Chatham House rule not every word as heard: a line is its start and
    end (each copied from the record's line, to within half a second), a talk card the moment it was shown (`at`,
    copied as it is)."""
    gone = [(_epoch(x.get("start")), _epoch(x.get("end"))) for x in lines]
    gone = [(a, b) for a, b in gone if a is not None and b is not None]
    shown = {str(c.get("at")) for c in cards if c.get("at")}
    for x in source.get("lines") or []:
        a, b = (_epoch(x.get("start")), _epoch(x.get("end"))) if isinstance(x, dict) else (None, None)
        if a is not None and b is not None and any(abs(a - c) <= 0.5 and abs(b - d) <= 0.5 for c, d in gone):
            return True
    return any(isinstance(c, dict) and str(c.get("at")) in shown for c in source.get("talk_cards") or [])


def _owed_entry(lines: list[Any], cards: list[Any]) -> dict[str, Any]:
    """What `holds` reads of a strike's lines and talk cards, and nothing else: a line's start and end, a card's
    moment. Never a word."""
    return {"lines": [{"start": x.get("start"), "end": x.get("end")} for x in lines if isinstance(x, dict)],
            "cards": [{"at": c.get("at")} for c in cards if isinstance(c, dict) and c.get("at")]}


def _owed_rows(path: Path) -> list[dict[str, Any]]:
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def strike_owed(record_id: str, lines: list[dict[str, Any]], cards: list[dict[str, Any]],
                home: Path | None = None) -> None:
    """(d3; Astra on 8d99d6f8, item 3) Before a strike's page step (`strike_page`, on a thread, which may wait on the
    page's lock while a publish holds it): what it must take down, kept on disk beside the page (`STRIKE_OWED`) as
    times alone (`_owed_entry`), so a server stopped before the step has run finishes it at its next start
    (`finish_owed`, the maker's first pass). The step clears it once run. A record with no page folder keeps none:
    a page begun later reads the record, struck already. Raises OSError when it cannot be written."""
    where = page_dir(record_id, home)
    if not where.exists():
        return
    entry = _owed_entry(lines, cards)
    with _OWED_LOCK:
        rows = _owed_rows(where / STRIKE_OWED)
        if not any(_same(r, entry) for r in rows):
            _write(where / STRIKE_OWED, json.dumps(rows + [entry]))


def _same(row: dict[str, Any], entry: dict[str, Any]) -> bool:
    """Whether an owed row is the step of `entry` (its times; `take_down` aside)."""
    return row.get("lines") == entry["lines"] and row.get("cards") == entry["cards"]


def _owed_decide(record_id: str, lines: list[Any], cards: list[Any], home: Path | None) -> None:
    """(d3; Astra on 2c635771) The step found the page's source holding what the strike took: its owed entry says so
    (`take_down`, still times alone) before anything is wiped, so a step cut off after that point is finished whole
    when run again, whatever source.json then holds. One not owed before (a step run by hand) is owed now."""
    path = page_dir(record_id, home) / STRIKE_OWED
    entry = _owed_entry(lines, cards)
    with _OWED_LOCK:
        rows = _owed_rows(path)
        rows = [{**r, "take_down": True} if _same(r, entry) else r for r in rows]
        if not any(_same(r, entry) for r in rows):
            rows.append({**entry, "take_down": True})
        _write(path, json.dumps(rows))


def _owed_done(record_id: str, lines: list[Any], cards: list[Any], home: Path | None) -> None:
    path = page_dir(record_id, home) / STRIKE_OWED
    if not path.exists():
        return
    entry = _owed_entry(lines, cards)
    with _OWED_LOCK:
        rows = [r for r in _owed_rows(path) if not _same(r, entry)]
        if rows:
            _write(path, json.dumps(rows))
        else:
            path.unlink(missing_ok=True)


def strikes_owed(home: Path | None = None) -> list[str]:
    """(d3; Astra on 8d99d6f8, item 3) The pages a strike's step is owed to (`strike_owed`)."""
    root = folder(home)
    return [p.name for p in sorted(root.iterdir())
            if p.is_dir() and ID_RE.match(p.name) and (p / STRIKE_OWED).exists()] if root.is_dir() else []


def finish_owed(home: Path | None = None) -> list[str]:
    """(d3; Astra on 8d99d6f8, item 3) Every page step a strike left owed (its server stopped while the step waited,
    or the step failed), run now as the strike would have run it: at every pass of the maker, the first right after a
    start, whatever the switch says. A step that fails stays owed for the next pass. Returns the ids run."""
    done: list[str] = []
    for rid in strikes_owed(home):
        for entry in _owed_rows(page_dir(rid, home) / STRIKE_OWED):
            lines, cards = entry.get("lines"), entry.get("cards")
            try:                                                   # (Astra on 2c635771) a decided one whole
                strike_page(rid, lines if isinstance(lines, list) else [], cards if isinstance(cards, list) else [],
                            home, decided=entry.get("take_down") is True)
            except Exception as exc:                               # noqa: BLE001 (tried again at the next pass)
                log("error", step="strike_owed", record=rid, error=repr(exc))
                continue
            log("strike_owed_done", record=rid)
            done.append(rid)
    return done


def strike_page(record_id: str, lines: list[dict[str, Any]], cards: list[dict[str, Any]],
                home: Path | None = None, *, decided: bool = False) -> dict[str, Any] | None:
    """(d3; Merge's verifier, train 91, item 8) A struck record's page taken down when its source holds what the
    strike took (`_strike_page`). *(Astra on 8d99d6f8, item 3)* Once run, the step owed for it on disk is cleared
    (`strike_owed`); a step that raises stays owed. *(Astra on 2c635771)* `decided`: its owed entry says the step
    found the source holding them (`take_down`): the page comes down whole whatever its source.json holds now."""
    state = _strike_page(record_id, lines, cards, home, decided)
    _owed_done(record_id, lines, cards, home)
    return state


def _strike_page(record_id: str, lines: list[dict[str, Any]], cards: list[dict[str, Any]],
                 home: Path | None = None, decided: bool = False) -> dict[str, Any] | None:
    """(d3; Merge's verifier, train 91, item 8) A page made from a record a strike took `lines` and talk `cards` from
    (a page made while recording was paused can hold the minute): when its source.json holds any of them, it is taken
    down for good (`down_reason` `struck`), as `take_down` does, and never made again by itself. Its source and every
    form of it (`STRUCK_FORMS`) are written empty, never deleted, so the nightly copy to Vela, which deletes nothing,
    takes the empty files over its old ones; and its shared copy comes off the host when anything of it was ever put
    there. A page composing then writes nothing (`_settle` never writes over a page taken down). Blocking (the host
    call): the server runs it on a thread, off the strike's lock. A host that cannot be reached is logged
    (`down_failed`) and left to the sweep (`host_left`); it never raises for that. Returns the page's state when it
    was struck, else None."""
    where = page_dir(record_id, home)
    if not where.exists():
        # no page begun: `make` makes this folder before it takes the lock and asks the disk, so one begun after this
        # look finds the strike there (the record is saved before this runs)
        return None
    with held(record_id, home):
        # (D3, Astra on ef1b1f0f, item 1) looked for under the lock: `make`'s look at the disk and its first write are
        # one step against this, so a strike either is seen there or finds the source written
        if not decided and not (where / "source.json").exists():
            return None
        try:
            source = json.loads((where / "source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            source = None
        if not decided and (not isinstance(source, dict) or not holds(source, lines, cards)):
            # (D3, Astra on 6c40a904, item 2; the verifier's F9) the page of a struck record stands, but its check's
            # answer keeps nothing that may quote what was struck: the check read the whole record, and its source can
            # be the rest alone (a talk the room heard naming none left out, a skip on the check)
            state = read_state(record_id, home)
            check = (state or {}).get("heard_check")
            if isinstance(check, dict) and {"line", "why", "problems"} & set(check):
                state["heard_check"] = {k: v for k, v in check.items() if k not in ("line", "why", "problems")}
                write_state(state, home)
                log("check_quote_dropped", record=record_id, by="strike")
            return None
        # (d3; Astra on 2c635771) the decision is kept before anything is wiped: source.json goes first (a `recheck`
        # or a nightly copy meanwhile finds none of it), and a step cut off after this is finished whole when run
        # again (`finish_owed`), each part the same a second time, whatever source.json then holds
        if not decided:
            _owed_decide(record_id, lines, cards, home)
        for name in STRUCK_FORMS:
            if (where / name).exists():
                _write(where / name, "")
        # (Astra on 69f400eb, item 2) the request rows of this page lose what may quote its words (`problems`); their
        # numbers and spend stay
        from familiar.strike import rewrite
        with REQUESTS_LOCK:
            rewrite(folder(home) / "requests.jsonl",
                    lambda r: {**r, "problems": [], "struck": True}
                    if r.get("record") == record_id and r.get("problems") else r)
        state = read_state(record_id, home)
        if state is None:                                          # no state to keep: its forms are empty now
            log("struck", record=record_id)
            return {"id": record_id, "state": "down", "down_reason": "struck"}
        for k in STRUCK_STATE:                                     # (Astra, item 2) nor page.json
            state.pop(k, None)
        if isinstance(state.get("heard_check"), dict):
            state["heard_check"] = unquoted(state["heard_check"])
        if state.get("state") != "down":                           # one taken down before is off the host already
            state.update(state="down", down_at=now_local(), down_reason="struck",
                         host_left=bool(state.get("put_at") or state.get("shared_at")))
        state["struck_at"] = now_local()
        write_state(state, home)
        if state.get("host_left"):
            _unshare(state, home)
    log("struck", record=record_id, host_left=bool(state.get("host_left")))
    return state


def _unshare(state: dict[str, Any], home: Path | None) -> None:
    """(d3) A struck page's shared copy off the host (under its lock); `host_left` stays when the host cannot be
    reached, and the sweep tries again."""
    try:
        base, secret = host(), admin_token()
        if not base or not secret:
            raise HostError("no_host" if not base else "no_key")
        _call("DELETE", f"{base}/admin/t/{state['token']}", None, secret)
    except (HostError, ValueError) as exc:
        log("down_failed", record=state["id"], reason=getattr(exc, "reason", type(exc).__name__))
        return
    state.pop("host_left", None)
    state["unshared_at"] = now_local()
    write_state(state, home)


def mark_seen(record_id: str, changes: int, home: Path | None = None) -> dict[str, Any]:
    """The speaker has seen it: the seal says so (with the local date), and a shared page is put up again."""
    with held(record_id, home):
        state = _fresh(record_id, home)
        if state.get("state") != "made":
            raise HostError("not_made")
        now = dt.datetime.now().astimezone()
        state.update(seen=f"{now:%a} {now:%b} {now.day}", changes=max(0, int(changes)), seen_at=now_local())
        render_files(state, home)
        write_state(state, home)
        if state.get("shared_at"):
            _publish(state, home)
        return state


def public(state: dict[str, Any]) -> dict[str, Any]:
    """A page as the phone and `GET /pages` see it."""
    made = state.get("state") == "made"
    return {"id": state["id"], "state": state.get("state"), "title": state.get("title"),
            "speakers": state.get("speakers") or [], "read_url": f"/pages/{state['token']}" if made else None,
            "url": state.get("url") if made else None,
            "unsure": state.get("unsure", 0), "seen": state.get("seen"), "made_at": state.get("made_at"),
            "shared_at": state.get("shared_at"), "reason": state.get("reason") or state.get("down_reason"),
            "problems": state.get("problems") or []}


# --- the maker: pages as talks end --------------------------------------------------------------------------------

def due(home: Path | None = None, now: float | None = None) -> list[dict[str, Any]]:
    """Records a page is owed for: finished, not marked not his, with no page tried yet, the talk over on the clock.
    *(w22 T1b)* While the room may speak (FAMILIAR_ROOM_TALK not off), not until `talks.ROOM_RESUME_S` after the talk's
    end and its last visit's: the room's word comes minutes after the moment it names, and may move the record (Astra
    on 14220ae8, item 2)."""
    from familiar import room_talk as froom
    from familiar import talks as ftalks
    now = clock.now().timestamp() if now is None else now
    try:
        wait = 0.0 if froom.mode() == "off" else ftalks.ROOM_RESUME_S
    except ValueError:                                     # a switch that cannot be read: wait, as if on
        wait = ftalks.ROOM_RESUME_S
    root = realm_root("personal", home) / ATTENDED
    out = []
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not ID_RE.match(record["id"]):
            continue
        ends = _epoch((record.get("talk") or {}).get("ends_at"))
        if record.get("kept") is False or record.get("finished") is not True or ends is None or now < ends:
            continue
        left = max([ends] + [_epoch(v.get("left_at")) or 0.0 for v in record.get("visits") or []
                             if isinstance(v, dict)])
        if now < left + wait:
            continue
        prior = read_state(record["id"], home)
        if prior is None and not (page_dir(record["id"], home) / "page.json").exists():
            out.append(record)
        elif prior is not None and _again(prior):
            out.append(record)
    return out


def _again(state: dict[str, Any]) -> bool:
    """A page tried before that a later pass tries again: a request that failed in transit (after RETRY_S, up to
    TRIES in all), or a `composing` left by a server that stopped mid-request (once)."""
    wall = time.time()
    if state.get("state") == "waiting":
        return int(state.get("tries") or 0) < TRIES and wall - (_epoch(state.get("failed_at")) or 0) >= RETRY_S
    if state.get("state") == "composing" and not state.get("restarted"):
        return wall - (_epoch(state.get("began_at")) or 0) >= STALE_S
    return False


def calls_last_hour(home: Path | None = None) -> int:
    cutoff = time.time() - 3600
    return sum(1 for r in read_jsonl(folder(home) / "requests.jsonl")
               if (_epoch(r.get("at")) or 0) >= cutoff and r.get("trigger") != CHECK_TRIGGER)   # (D3) not a check


def sweep(home: Path | None = None, now: float | None = None) -> list[str]:
    """Takes down what must come down: a page whose record was marked not his, and a shared page the speaker has not
    seen 14 days after the talk (the clock). *(d3)* A struck page whose shared copy the host could not take
    (`host_left`) is asked again. Returns the ids taken down."""
    now = clock.now().timestamp() if now is None else now
    done = []
    root = realm_root("personal", home) / ATTENDED
    for state in states(home):
        if state.get("state") == "down" and state.get("host_left"):   # (d3) a struck page the host still holds
            with held(state["id"], home):
                fresh = read_state(state["id"], home)
                if fresh is not None and fresh.get("host_left"):
                    _unshare(fresh, home)
            continue
        if state.get("state") != "made":
            continue
        reason = None
        try:
            record = json.loads((root / f"{state['id']}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
        if isinstance(record, dict) and record.get("kept") is False:
            reason = "refiled" if record.get("refiled_to") else "not_his"   # (D3) moved to the talk heard
        ends = _epoch(state.get("talk_ends_at"))
        if not state.get("seen") and ends is not None and now >= ends + EXPIRE_DAYS * 86400:
            reason = reason or "expired"
        if reason:
            try:
                take_down(state["id"], reason, home)
                done.append(state["id"])
            except HostError as exc:
                log("down_failed", record=state["id"], reason=exc.reason)
    return done


def recheck(home: Path | None = None) -> str | None:
    """(D3) One page made before the check (made, never put on the host, no `heard_check`), checked as `make` checks
    a new one, against what it was made from (its source.json) and its record's talk. `named` or `unclear`: it stays
    as it is, the answer kept. `other` in its slot: the record moves to the talk heard (`refile`). Either way that it
    is not the talk named, it comes down now, before anyone shares it (`refiled` or `not_this_talk`); so does one
    holding lines of a talk the room heard naming none, unless the check named it (`unconfirmed`: none is composed
    again here). Never
    a page under the Chatham House rule, nor with no model (`unchecked`). One shared while it was checked stands as
    it is, the answer kept in page.json. Returns the page's id, or None when none is left."""
    if not check_on():
        return None
    from familiar import attended as fattended
    name, _ = model()
    for st in states(home):
        if st.get("state") != "made" or "heard_check" in st or st.get("put_at") or st.get("shared_at") \
                or st.get("seen"):
            continue                                               # shared, or seen by the speaker: never touched
        rid = st["id"]
        record = fattended.load(fattended.folder(home) / f"{rid}.json")
        try:
            src: Source | None = Source(json.loads((page_dir(rid, home) / "source.json").read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError):
            src = None
        if name == "fake" or record is None or record.get("kept") is False or src is None or src.chatham \
                or st.get("chatham") or not src.lines:
            heard: dict[str, Any] = {"verdict": "unchecked", "at": now_local()}
        else:
            heard = heard_check(src, record, name, home)
        try:                                                       # (D3) as `make`: B1, B2 of 8586af48's verifier
            unconfirmed = record is not None and src is not None and not confirmed(heard, record) \
                and unnamed_in(src, record, home)
        except (ValueError, KeyError, TypeError) as e:
            log("unnamed_unread", record=rid, error=type(e).__name__)
            unconfirmed = False
        with held(rid, home):
            state = read_state(rid, home)
            if state is None or state.get("state") != "made":
                return rid                                         # changed meanwhile: that stands
            if state.get("put_at") or state.get("shared_at") or state.get("seen"):
                state["heard_check"] = heard                       # shared meanwhile: that stands, the answer kept
                write_state(state, home)
                log("checked_shared", record=rid, verdict=heard.get("verdict"))
                return rid
            away = heard_outcome(heard, record or {}, home)
            if away is None and unconfirmed:
                away = {"reason": "unconfirmed"}
            state["heard_check"] = heard
            if away is not None:                                   # never put on the host: down here only
                state.update(state="down", down_at=now_local(), down_reason=away["reason"],
                             **{k: v for k, v in away.items() if k != "reason"})
            elif unsure(heard, record or {}) and src is not None:
                marked(state, src, home)                           # his copy opens on it before a share
            write_state(state, home)
        if away is not None:
            log("down", record=rid, reason=away["reason"])
        return rid
    return None


def marked(state: dict[str, Any], src: Source, home: Path | None = None) -> None:
    """(D3) A made page the check could not confirm: the talk it names goes first on its list to check (its unsure
    count with it) and his copy is made again, so SHARE opens it there first. A page whose files cannot be read is
    left as it is (logged)."""
    where = page_dir(state["id"], home)
    try:
        doc = json.loads((where / "doc.json").read_text(encoding="utf-8"))
        doc["check"] = [{"at": "00:00", "heard": src.title, "why": UNSURE_TALK}, *(doc.get("check") or [])]
        _write(where / "doc.json", json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        state["unsure"] = len(doc["check"])
        render_files(state, home)
    except (OSError, ValueError, KeyError, TypeError) as e:
        log("mark_failed", record=state["id"], error=type(e).__name__)


def card_text(state: dict[str, Any]) -> str:
    speakers = ", ".join(state.get("speakers") or [])
    unsure = state.get("unsure") or 0
    text = (f"Talk page ready: {state['title']}" + (f", {speakers}" if speakers else "") + "."
            + (f" {CHATHAM_LINE}." if state.get("chatham") else "")
            + (f" {unsure} name{'s' if unsure != 1 else ''} to check before sharing." if unsure else ""))
    words = text.split()
    return " ".join(words[:38]) + ("…" if len(words) > 38 else "")


def card_message(state: dict[str, Any], card_id: str, emitted_at: str | None = None) -> dict[str, Any]:
    return {"type": "card", "id": card_id, "kind": CARD_KIND, "text": card_text(state), "page": public(state),
            "emitted_at": emitted_at or now_local()}


def reachable(live: Any) -> bool:
    """A session a page card may go to: his own (personal), on the record, not stopping, with the phone attached."""
    return (getattr(live, "realm", None) == "personal" and not getattr(live, "ai_out", False)
            and not getattr(live, "stopping", False) and not getattr(live, "stopped", False)
            and getattr(live, "producer", None) is not None)


_SENT: dict[str, str] = {}                     # "<session id>/<card id>" -> page id, for `rendered`


def card_key(session_id: str, card_id: str) -> str:
    """A page card as the phone draws it: card ids are counted per session, so an id alone names nothing."""
    return f"{session_id}/{card_id}"


async def offer(hub: Any, live: Any = None, home: Path | None = None, *, again: bool = False) -> int:
    """Puts each made page whose card the phone has not drawn on a reachable session: `live` (a phone that just
    attached), else the newest reachable one. A page already carded there is sent again, same id, only when
    `again` (the phone may have missed it; it keeps one card per id); a page carded in an older session gets a new
    card here. At most CARDS_PER_HOUR new pages an hour. Returns the cards sent. Nothing when pages are not on.
    One offer at a time per server (the maker's pass and a phone's start or resume can meet), and each card is
    written to the page's state before it is published."""
    if mode() != "on" or hub is None:
        return 0
    lock = getattr(hub, "_pages_offer", None)
    if lock is None:
        lock = asyncio.Lock()
        hub._pages_offer = lock
    async with lock:
        return await _offer(hub, live, home, again)


async def _offer(hub: Any, live: Any, home: Path | None, again: bool) -> int:
    from familiar.store import CARDS
    if live is None:
        lives = [lv for lv in getattr(hub, "live", {}).values() if reachable(lv)]
        live = max(lives, key=lambda lv: lv.sid) if lives else None
    if live is None or not reachable(live):
        return 0
    pending = [st for st in states(home) if st.get("state") == "made" and not st.get("carded_at")]
    for st in pending:
        for key in st.get("card_keys") or []:
            _SENT[key] = st["id"]
    recent = sum(1 for st in states(home) if (_epoch(st.get("first_sent_at")) or 0) >= time.time() - 3600)
    sent = 0
    for st in pending:
        if st.get("card_session") == live.sid and st.get("card_id"):
            # The session's own held cards (W14 Talks) went to the phone as it attached; only one they did not carry
            # (a session revived after a restart holds none) is sent again here.
            if again and live.producer is not None and st["card_id"] not in (getattr(live, "held_sent", None) or ()):
                await live.producer.send(card_message(st, st["card_id"], st.get("sent_at")))
                sent += 1
            continue
        if not st.get("first_sent_at") and recent >= CARDS_PER_HOUR:
            continue
        msg = card_message(st, live.new_id("c"))
        if not await in_thread(_sent, st["id"], msg["id"], live.sid, msg["emitted_at"], home):
            continue                                               # taken down (or carded) since it was read
        _SENT[card_key(live.sid, msg["id"])] = st["id"]
        live.session.append(CARDS, msg)
        live.reactable.add(msg["id"])
        await live.publish(msg)
        recent += 0 if st.get("first_sent_at") else 1
        sent += 1
    return sent


def _sent(record_id: str, card_id: str, session_id: str, at: str, home: Path | None) -> bool:
    """Records a card under the page's lock, right before it is sent; False when the page is no longer made and owed
    a card (taken down meanwhile), and then it is not sent."""
    with held(record_id, home):
        state = _fresh(record_id, home)
        if state.get("state") != "made" or state.get("carded_at"):
            return False
        state.update(card_id=card_id, card_session=session_id, sent_at=at,
                     card_keys=[*(state.get("card_keys") or []), card_key(session_id, card_id)])
        state.setdefault("first_sent_at", at)
        write_state(state, home)
        return True


async def rendered(session_id: str, card_id: str, home: Path | None = None) -> bool:
    """The phone drew card `card_id` of session `session_id`: when it is a page's, the page is carded (`carded_at`)
    and never sent again. A card of the same id in another session is not the page's."""
    key = card_key(session_id, card_id)
    record_id = _SENT.get(key)
    if record_id is None:
        return False
    await in_thread(_carded, record_id, key, home)
    _SENT.pop(key, None)
    return True


def _carded(record_id: str, key: str, home: Path | None) -> None:
    with held(record_id, home):
        state = _fresh(record_id, home)
        if key in (state.get("card_keys") or []) and not state.get("carded_at"):
            state.update(carded_at=now_local(), carded_key=key)
            write_state(state, home)


async def maker(hub: Any, home: Path | None = None, interval: float = SCAN_S) -> None:
    """The server's page maker: every `interval`, one owed page at a time (under the hourly ceiling), its card, and
    the sweep. Never raises: a failure is logged and tried at the next pass."""
    while True:
        try:
            await tick(hub, home)
        except asyncio.CancelledError:
            raise
        except Exception as exc:                                   # noqa: BLE001 (one bad record never stops it)
            log("error", error=repr(exc))
        await asyncio.sleep(interval)


async def in_thread(fn: Any, *args: Any) -> Any:
    """`fn(*args)` on a daemon thread: a server that stops never waits for a model call still under way."""
    loop = asyncio.get_running_loop()
    done: asyncio.Future = loop.create_future()

    def run() -> None:
        try:
            result: Any = fn(*args)
        except BaseException as exc:                               # noqa: BLE001 (handed to the awaiting task)
            loop.call_soon_threadsafe(lambda err=exc: done.done() or done.set_exception(err))
        else:
            loop.call_soon_threadsafe(lambda: done.done() or done.set_result(result))
    threading.Thread(target=run, name="familiar-pages", daemon=True).start()
    return await done


async def tick(hub: Any, home: Path | None = None) -> None:
    """One pass: the pages owed (one at a time, under the ceiling), their cards (when on), and the sweep. Off makes
    and cards nothing, but what was made still comes down when it must. A record that cannot be made is written
    `failed` once and never asked about again; nothing in one step stops the next."""
    try:                                                           # (d3; Astra on 8d99d6f8, item 3) first of all
        await in_thread(finish_owed, home)
    except Exception as exc:                                       # noqa: BLE001
        log("error", step="strike_owed", error=repr(exc))
    current = mode()
    owed: list[dict[str, Any]] = []
    if current != "off":
        try:
            owed = due(home)
        except Exception as exc:                                   # noqa: BLE001 (an unreadable folder or row)
            log("error", step="due", error=repr(exc))
    for record in owed:
        try:
            ceiling = calls_last_hour(home) + 2 > per_hour()       # a page may take two calls
        except Exception as exc:                                   # noqa: BLE001
            log("error", step="ceiling", error=repr(exc))
            break
        if ceiling:
            log("ceiling", record=record["id"], per_hour=per_hour())
            break
        try:
            state = await in_thread(lambda r=record: make(r, home, prior=read_state(r["id"], home)))
        except Exception as exc:                                   # noqa: BLE001 (a record of the wrong shape)
            talk = record.get("talk") if isinstance(record.get("talk"), dict) else {}
            title = "" if chatham(record) else str(talk.get("title") or "")    # a name may be in the title
            state = {"id": record["id"], "title": title, "speakers": [], "token": secrets.token_urlsafe(16),
                     "state": "failed", "failed_at": now_local(),
                     "problems": [f"the record could not be read: {type(exc).__name__}"]}
            await in_thread(write_state, state, home)
        log("made" if state["state"] == "made" else state["state"], record=state["id"], usd=state.get("usd"),
            problems=len(state.get("problems") or []), reason=state.get("reason"))
        if state["state"] == "skipped" and "heard_check" not in state:
            # (D3, Astra on 2f511e10, item 2) only a skip `make` may not have written (too little heard, before any
            # check), under the page's lock and never over a page taken down: one settled after its check is
            # `make`'s, and a strike may have taken the check's quote from it since
            await in_thread(_settle, state, home)
    if current != "off":
        try:                                                       # (D3) one page made before the check, a pass
            await in_thread(recheck, home)
        except Exception as exc:                                   # noqa: BLE001
            log("error", step="recheck", error=repr(exc))
    if current == "on":
        try:
            await offer(hub, home=home)
        except asyncio.CancelledError:
            raise
        except Exception as exc:                                   # noqa: BLE001
            log("error", step="cards", error=repr(exc))
    try:
        await in_thread(sweep, home)
    except Exception as exc:                                       # noqa: BLE001
        log("error", step="sweep", error=repr(exc))


# --- the server's routes (served on the tailnet only, like the photo and the dossier) ------------------------------

def add_routes(app: Any) -> None:
    from aiohttp import web

    def find(request: web.Request) -> dict[str, Any]:
        rid = request.match_info["id"]
        state = read_state(rid) if ID_RE.match(rid) else None
        if state is None:
            raise web.HTTPNotFound(text=json.dumps({"reason": "unknown_page"}), content_type="application/json")
        return state

    def off() -> None:
        if mode() == "off":
            raise web.HTTPNotFound(text=json.dumps({"reason": "off"}), content_type="application/json")

    async def listing(request: web.Request) -> web.Response:
        off()
        return web.json_response({"pages": [public(s) for s in states()]}, headers={"Cache-Control": "no-store"})

    async def read(request: web.Request) -> web.Response:
        off()
        name = request.match_info["name"]
        token, txt = (name[:-4], True) if name.endswith(".txt") else (name, False)
        state = by_token(token)
        if state is None or state.get("state") != "made":
            raise web.HTTPNotFound()
        body = (page_dir(state["id"]) / ("page.txt" if txt else "private.html")).read_text(encoding="utf-8")
        return web.Response(text=body, content_type="text/plain" if txt else "text/html", charset="utf-8",
                            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                     "Referrer-Policy": "no-referrer"})

    async def act(request: web.Request) -> web.Response:
        off()
        state, what = find(request), request.match_info["what"]
        try:
            data = await request.json() if request.can_read_body else {}
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        try:
            if what == "share":
                state = await in_thread(publish, state["id"])
            elif what == "down":
                state = await in_thread(take_down, state["id"], str(data.get("reason") or "asked")[:40])
            elif what == "seen":
                changes = data.get("changes", 0)
                if not isinstance(changes, int) or isinstance(changes, bool) or changes < 0:
                    return web.json_response({"reason": "bad_request"}, status=400)
                state = await in_thread(mark_seen, state["id"], changes)
            else:
                raise web.HTTPNotFound()
        except HostError as exc:
            status = {"no_host": 409, "no_key": 409, "not_made": 409, "gone": 410,
                      "unknown_page": 404}.get(exc.reason, 502)
            return web.json_response({"reason": exc.reason}, status=status)
        return web.json_response(public(state), headers={"Cache-Control": "no-store"})

    app.router.add_get("/pages", listing)
    app.router.add_get("/pages/{name}", read)
    app.router.add_post("/pages/{id}/{what}", act)


# --- the command --------------------------------------------------------------------------------------------------

def cmd(args: argparse.Namespace) -> int:
    """`familiar pages [list | due | make <record> [--again] | share <id> | down <id> | seen <id> | sweep]`."""
    try:
        check()
        if args.action in (None, "list"):
            for s in states():
                print(json.dumps(public(s), ensure_ascii=False))
            return 0
        if args.action == "due":
            print(json.dumps({"due": [r["id"] for r in due()], "calls_last_hour": calls_last_hour()}))
            return 0
        if args.action == "sweep":
            print(json.dumps({"down": sweep()}))
            return 0
        if args.action == "make":
            path = Path(args.target or "")
            if not path.is_file():
                path = realm_root("personal") / ATTENDED / f"{args.target}.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or not ID_RE.match(str(record.get("id") or "")):
                raise ValueError("not an attended-talk record")
            ends = _epoch((record.get("talk") or {}).get("ends_at"))
            if record.get("kept") is False or record.get("finished") is not True:
                raise ValueError("the record is not finished, or is marked not his")
            if ends is None or clock.now().timestamp() < ends:
                raise ValueError("the talk has not ended on the clock")
            old = read_state(record["id"])
            if old and not (getattr(args, "again", False) and old.get("state") in ("failed", "skipped", "composing")):
                raise ValueError(f"page {record['id']} is already {old.get('state')}"
                                 + (" (--again makes a failed or skipped page again)"
                                    if old.get("state") in ("failed", "skipped", "composing") else ""))
            state = make(record, model_name=args.model, token=(old or {}).get("token"))
            print(json.dumps({**public(state), "usd": state.get("usd"), "attempts": state.get("attempts"),
                              "path": str(page_dir(state["id"]))}, ensure_ascii=False))
            return 0 if state["state"] == "made" else 1
        state = read_state(args.target or "")
        if state is None:
            print(f"familiar pages: no page {args.target!r}", file=sys.stderr)
            return 1
        if args.action == "share":
            state = publish(state["id"])
        elif args.action == "down":
            state = take_down(state["id"], "asked")
        elif args.action == "seen":
            state = mark_seen(state["id"], args.changes)
        print(json.dumps(public(state), ensure_ascii=False))
        return 0
    except HostError as exc:
        print(f"familiar pages: the host refused: {exc.reason}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"familiar pages: {exc}", file=sys.stderr)
        return 1
