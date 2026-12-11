"""The Familiar server: one WebSocket (`/ws`), the panel (`/`), and the session store (PROTOCOL.md).

The server owns ids, `emitted_at`, the session files and the rules (realm, consent, AI out). Engines (speech to
text, the listener) plug in through `familiar.engines`; they never write a session file and are never called while a
session is out. `--stub` selects the fake engines, so the whole protocol runs with no other dependency.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import functools
import ipaddress
import json
import math
import os
import re
import secrets
import signal
import ssl
import sys
import threading
import time
import traceback
from collections import deque
from collections.abc import Container, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from aiohttp import WSMsgType, web
from yarl import URL

from familiar import afterglow as fafterglow
from familiar import archive_live as farchive_live
from familiar import attended as fattended
from familiar import canon as fcanon
from familiar import capture as fcapture
from familiar import chat as fchat
from familiar import clock as fclock
from familiar import conversations as fconv
from familiar import converse as fconverse
from familiar import deep as fdeep
from familiar import digest as fdigest
from familiar import energy as fenergy
from familiar import engines, myday
from familiar import help as fhelp
from familiar import highlight as fhighlight
from familiar import jev as fjev
from familiar import leave as fleave
from familiar import ledger as fledger
from familiar import mixer as fmixer
from familiar import night as fnight
from familiar import notes as fnotes
from familiar import opus as fopus
from familiar import pages as fpages
from familiar import people as fpeople
from familiar import programme as fprogramme
from familiar import research as fresearch
from familiar import room_talk as froom
from familiar import rules as frules
from familiar import sessions as fsessions
from familiar import speakers as fspeakers
from familiar import strike as fstrike
from familiar import talk_signal as ftalk_signal
from familiar import talks as ftalks
from familiar import wake as fwake
from familiar import words as fwords
from familiar.engines import Decision, Line, Listener, More, Reply, SessionInfo, Started, Stt, Typed
from familiar.protocol import (
    ABOUT_TEXT_MAX,
    AFTERGLOW,
    AGENTS,
    AI_IN,
    AI_OUT,
    ALOUD_KINDS,
    ALOUD_SWITCH,
    ANSWER,
    APP,
    BAD_MESSAGE,
    BADGE,
    CANON,
    CANON_REFUSED,
    CARD_MAX_WORDS,
    CARDS_PREFS,
    CONSENT,
    CONSENT_REQUIRED,
    CONVERSE,
    DAY,
    DECIDE,
    DECIDE_BY,
    DECIDE_INVALID,
    DEEP,
    DEEP_PREFS,
    DIRECT,
    END,
    ENERGY_FEEDBACK,
    ENERGY_SWITCH,
    EVENT_KINDS,
    FEEDBACK_MSG,
    GRACE_REASON,
    HELP,
    HIGHLIGHT,
    LEAVE,
    LISTENER,
    MARK,
    MODE,
    MODE_INVALID,
    MODES,
    MORE,
    MORE_KEPT,
    MORE_KINDS,
    MYDAY,
    NIGHT_KINDS,
    NO_AIS_STAY,
    NO_ANSWER,
    NOTE,
    NOTED,
    NOTICE,
    PHONE_BUSY,
    PREFS,
    PROPOSAL_TTL,
    REACT,
    REALMS,
    RENDERED,
    REOPENS,
    RESUME,
    SAID_AGAIN,
    SAY,
    SAY_ALOUD,
    SERVER_STOP,
    SHUTDOWN_REASON,
    SPOKEN,
    START,
    STOP,
    STRIKE_TAP,
    TYPED_PROPOSAL_TTL,
    UNKNOWN_ID,
    UNKNOWN_SESSION,
    VERDICTS,
    VIAS,
    WATCH,
    WORDS,
    began_at_valid,
    card_valid,
    default_canon,
    error,
    message,
    no_answer,
    now_local,
    phone_of,
    proposal_valid,
    read_about,
    ref_fields,
    ref_valid,
    start_id_valid,
    unpack_frame,
    validate_start,
    would_say_card,
)
from familiar.store import (
    AUDIO,
    CARDS,
    DECISIONS,
    EVENTS,
    FEEDBACK_ITEMS,
    MARKS,
    MORE_ANSWERS,
    PHONE_WORDS,
    PROPOSALS,
    RENDERS,
    REQUESTS,
    SESSION_JSON,
    TRANSCRIPT,
    UNSHOWN,
    Session,
    realm_root,
    spend_summary,
)

PANEL = Path(__file__).resolve().parent / "panel" / "index.html"
ACK_DELAY = 0.2            # seconds: acks are batched, and always follow an fsync
STATUS_EVERY = 1.0         # seconds between status messages while audio flows
SEND_TIMEOUT = 10.0        # a client that cannot take a message in this long is dropped
TICK_EVERY = 1.0           # listener ticks (pause detection lives there)
GRACE = 30 * 60            # a session whose producer never returns is finalized after this long
FINISH_TIMEOUT = 120.0     # how long a stop waits for the engines
TALK_FINISH_S = 5.0        # (w14) how long a stop waits for a talk card being written, for its rows
LEFT_OUT = "afterglow_left_out"   # (w14, w12) session.json: ids of lines a label claimed (W14 Afterglow's list too)
GIVEN_BACK = "given_back"         # (w14) session.json: ids of lines "My day." took and gave back, the room's after all
TALK_KEY = -14             # (w14) the talk card's place among the requests under way (`listening`)
ENERGY_STOP_WAIT_S = 5.0   # (w14) how long a stop waits for an energy reading under way
ENERGY_SETTLE_S = 2.0      # (w14) a backlog is in once nothing is stored for this long; a reading put off looks again
ENERGY_RATE_WINDOW_S = 10.0  # (w14) audio stored faster than ENERGY_BACKLOG_RATE over this long is a backlog
ENERGY_GAP_S = 2.0         # (w14) no audio for this long (a dropout): the rate is measured afresh from the next frame
ENERGY_BACKLOG_RATE = 1.5  # (w14) times real time
DAY_SETTLE_S = myday.LiveReader.WITHIN + 5.0   # (w14) how long a stop waits for his day's read under way
DELIVERIES = "deliveries.jsonl"  # speech owed a producer that was away, one row per late delivery
MORE_LINES, MORE_AFTER = 20, 5   # (w13) transcript lines a `more` reads: around its card, at most 5 after it
MORE_SLACK = 5.0           # (w13) seconds past FAMILIAR_ANSWER_DEADLINE after which the server answers a `more` late
NOTES_NAMED_S = 900.0      # (w21) a person named this recently has their notes in the agents' next turns
NOTE_SLUG_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")   # (w21) a `note`'s slug: a person's, never a path
HELD_TYPES = frozenset({"card"})  # (w14) messages held for the producer until it reports them rendered
HELD_MAX = 50              # (w14) at most this many held, the newest
HELD_S = 2 * 3600.0        # (w14) one made longer ago than this is no longer sent again
MODE_TAPS = 64             # (w16) the `mode` taps a session remembers it took, the newest: none is taken twice
CUT = object()             # on the STT queue: the stream breaks here (AI out)
RULES_EVERY = 30.0         # (w15) seconds between looks at the schedule's marked talks
ANSWERED_S = 60.0          # (w15, review R7) a request the transcript hears this close to one he answered STAY on the
#                            phone's own card is that request (the phone's own window for one request, decision 3)
STAY_SLACK_S = 30.0        # (R7 offline; the Merge Captain, 12:51 PM) a STAY's `samples` may run this far past the
#                            session's elapsed recording time (`Live.recorded_s`): two clocks and a tap's latency
BACK_IN = object()         # on the STT queue, with the wall seconds spent out: back on the record (AI in)
# (w13) What speech-to-text tells the server about a line's voice; none of it reaches the listener as it came.
VOICE_KEYS = frozenset({"speaker", "speaker_name", "speaker_own", "same", "same_names", "voices_missed"})
NAME_KEYS = frozenset({"speaker", "speaker_name", "voices"})   # (w13) what tells a model who spoke a line
NAMED_KEPT = 4000          # (w13) lines remembered as fed under a name: a talk's worth and more


def voice_notes(start: Any, notes: list[str]) -> Line:
    """(w13) What a line showed about the session's voices, for the listener, without the line: a line of no words
    and no length, so it is no speech to any listener and nothing a label can claim."""
    return {"final": True, "text": "", "audio_start": float(start or 0.0), "audio_end": 0.0, "voices": list(notes)}

TWO_STARTS_S = 10.0        # (w12) a start this soon after another that is still live is logged `two_starts`
STOP_WAIT = 60.0           # (w12) seconds the stop route waits for the session's end before it answers 202
RESUME_WAIT = 60.0         # (w12) seconds a producer back while its session is finalized waits, then is told to retry
STOPPED_BY = "producer"    # (w12) a `stopped` event's `by`: its producer's own `stop` ended a session asked to end
LOOPBACK = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})   # (w12) the only remotes the stop route takes
# (Captain 2:49 PM) A page in a browser on a tailnet device never reaches the server. On (serve.sh), a WebSocket or a
# POST that carries an Origin other than the server's own (or one named in FAMILIAR_ORIGINS) is refused (403); the
# apps and the e2e clients send none. Off when unset, so it can be turned off on Atlas if a phone is ever refused;
# off, a foreign origin is logged (`origin_foreign`), so a client to let in can be named first.
ORIGIN_CHECK = "FAMILIAR_ORIGIN_CHECK"
ORIGINS = "FAMILIAR_ORIGINS"              # more origins let in, comma-separated (scheme://host[:port])
# (The cross-site verifier of 165ceee0) With the check on, a request's Host must be one of the server's own names, and
# an Origin must name one too: a page whose name was rebound to the server (DNS rebinding) is no longer its own.
HOSTS = "FAMILIAR_HOSTS"                  # more names of this server, comma-separated (beside FAMILIAR_TAILNET_HOST)
LOOPBACK_NAMES = ("localhost", "127.0.0.1", "::1")
# The POSTs that read a body take JSON alone, whatever the switch: a cross-site form (text/plain, urlencoded,
# multipart) or a body-less no-cors fetch never reaches them (415). By route, as the router names it.
JSON_POSTS = frozenset({"/leave", "/leave/shown", "/pages/{id}/{what}", "/myday", "/chat"})
FLUSH = object()           # (w14) on the STT queue, with a future: transcribe what is pending now, then resolve it
ENDED_IDS = 64             # (w13) listener ids kept by key after their request ends, for a Decision that names one
VIEWER_EDGE_S = 1.0        # (w16) a viewer's pause, widened each side for the phone's clock: its words there drop
PAUSE_EDGE_S = 0.1         # (w16) a phone line whose audio runs this far past a point he went off was heard across it
EVENT_AT_S = 0.001         # (w15) an event's `at` is cut to the millisecond: a line held for `ai_in` may come after it
ASK_LAG_S = 10.0           # (w15 fix 2) a request's `at` is when its words were final, after they were said: an off
#                            span reaches this far past its end (and VIEWER_EDGE_S before its start) for a no-AIs answer
VIEWER_PAUSES = fleave.VIEWER_PAUSES   # (w16) session.json: the viewers' pauses (wall seconds), kept for a revive


LABELS = frozenset({"realm", "agent", "canon", "reason", "mode", "verdict", "via", "proposal_id",
                    "target_id", "ref", "by", "decide_by", "began_at",
                    "cards", "deep", "writer", "spoken", "angle"})   # fixed words, ids and times, not content; (w20)
#                                                                      his `prefs` (the angle is three numbers)


def direct_ids_in(session: Session) -> set[str]:
    """(w16, K5) The ids of what answered a direct question in a session's files: the cards and proposals of its
    `direct` requests, the cards that carry its voice (`agent`: (w18) talk mode's answer to a line to say, on no
    request's row), and the notices said for one ("No answer to "…": … Ask it again.", `protocol.no_answer`)."""
    ids = {str(r[k]) for r in session.rows(REQUESTS) if r.get("trigger") == DIRECT
           for k in ("card_id", "proposal_id") if r.get(k)}
    return ids | {str(c["id"]) for c in session.rows(CARDS) if "id" in c and (
        c.get("agent") in fcanon.AGENTS
        or c.get("kind") == NOTICE and str(c.get("text") or "").startswith('No answer to "')
        and str(c.get("text") or "").endswith(SAID_AGAIN))}


def keep_newest(table: dict[int, Any], key: int, value: Any) -> None:
    """(w13) `table[key] = value`, keeping only the ENDED_IDS newest keys."""
    table.pop(key, None)
    table[key] = value
    while len(table) > ENDED_IDS:
        del table[next(iter(table))]


def decide_by_default() -> str:
    """FAMILIAR_DECIDE_BY (w13): who decides in a session whose `start` names no `decide_by`: `model` (default), `jev`
    or `both`. Any other value stops `serve` at start."""
    value = (os.environ.get("FAMILIAR_DECIDE_BY") or DECIDE_BY[0]).strip().lower()
    if value not in DECIDE_BY:
        raise ValueError(f"FAMILIAR_DECIDE_BY must be one of {', '.join(DECIDE_BY)}: {value!r}")
    return value


BUSY_LOG_EVERY = 60                    # (w17) `phone_busy` is logged at a phone's first refusal and every 60th after
PHONE_GONE_S = 60.0                    # (w17) a phone away this long (or, after a restart, its audio this old) is gone
ONE_PHONE_ON, ONE_PHONE_OFF = ("on", "1", "yes", "true"), ("off", "0", "no", "false", "")


def one_phone_on() -> bool:
    """FAMILIAR_ONE_PHONE (w17): one phone records at a time (`on`; serve.sh's default) or any number (`off`, unset).
    Any other value stops `serve` at start."""
    value = (os.environ.get("FAMILIAR_ONE_PHONE") or "").strip().lower()
    if value not in ONE_PHONE_ON + ONE_PHONE_OFF:
        raise ValueError(f"FAMILIAR_ONE_PHONE must be on or off: {value!r}")
    return value in ONE_PHONE_ON


def _metadata(detail: dict[str, Any]) -> dict[str, Any]:
    """Diagnostic form of an event's detail: numbers and flags as they are, any text as its length.

    Typed text and consent notes belong in the session's own files, never on the shared stderr.
    """
    return {k: v if isinstance(v, (bool, int, float)) or v is None or k in LABELS else f"<{len(str(v))} chars>"
            for k, v in detail.items()}


def log(event: str, **fields: Any) -> None:
    """One JSON line on stderr per notable thing: what an agent diagnoses from."""
    print(json.dumps({"at": now_local(), "event": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def raised_at(e: BaseException) -> str:
    """(audit T1) Where an exception was raised, for its log line: the innermost three frames, innermost first, each
    `file:line function`. File names and line numbers only, never a value."""
    frames = traceback.extract_tb(e.__traceback__)[-3:]
    return " < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames))


def log_task_failure(task: asyncio.Task) -> None:
    """(audit T2) A task the hub spawned (`Hub.spawn`: a stop, a timer's close, an ack flush) that ended in an exception
    is logged `task_error` when it ends, never only when it is collected."""
    if task.cancelled():
        return
    e = task.exception()
    if e is not None:
        log("task_error", task=getattr(task.get_coro(), "__qualname__", task.get_name()), error=repr(e),
            where=raised_at(e))


LINK_TRY_KEYS = ("ms", "dns_ms", "tcp_ms", "tls_ms", "upgrade_ms")


def link_report(msg: dict[str, Any]) -> dict[str, Any]:
    """(w16) What a hello says about reaching the server (`link`, PROTOCOL.md): `since_start_ms` and `attempt_ms`
    (whole milliseconds), and `tries`, the links given up or failed before this one (at most 8: `why`, `stuck_in`
    and the step timings). For a `start`, `start_after_s`: the phone's Start (`began_at`) to now. Anything else in it,
    or of the wrong type, is left out: a phone's report is never refused."""
    out: dict[str, Any] = {}
    link = msg.get("link")
    if isinstance(link, dict):
        for key in ("since_start_ms", "attempt_ms"):
            if isinstance(link.get(key), int) and not isinstance(link.get(key), bool):
                out[key] = link[key]
        tries = []
        listed = link.get("tries")
        for t in listed if isinstance(listed, list) else []:   # (review C4) anything else is left out
            if not isinstance(t, dict):
                continue
            row = {k: t[k] for k in LINK_TRY_KEYS if isinstance(t.get(k), int) and not isinstance(t.get(k), bool)}
            for k in ("why", "stuck_in"):
                if isinstance(t.get(k), str):
                    row[k] = t[k][:80]
            tries.append(row)
            if len(tries) == 8:
                break
        if tries:
            out["tries"] = tries
    if msg.get("type") == "start" and began_at_valid(msg.get("began_at")):
        began = dt.datetime.fromisoformat(msg["began_at"])
        out["start_after_s"] = round((dt.datetime.now(began.tzinfo) - began).total_seconds(), 3)
    return out


def log_link(kind: str, msg: dict[str, Any]) -> None:
    """(w16) `producer_link`: how a hello reached the server, when the phone said or the server can tell."""
    report = link_report(msg)
    if report:
        log("producer_link", hello=kind, **report)


PROPOSAL_TTL_MAX = 3600.0              # `--proposal-ttl` upper bound, seconds
REF_WORDS = "1 to 64 of A-Z, a-z, 0-9, _ and -"   # what a `ref` is, for a refusal
ABOUT_WORDS = "an object with a string id of 1 to 64 characters, a string kind and a string text of at most 2000"


def spoken_time(value: Any) -> dt.datetime | None:
    """A `spoken` timestamp: an ISO 8601 string with its UTC offset, or None when it is not one."""
    if not isinstance(value, str):
        return None
    try:
        t = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def grace_s() -> float:
    """(w15) FAMILIAR_GRACE_S, for checks: seconds a session waits for its producer (1 to 86400), else GRACE."""
    try:
        value = float(os.environ.get("FAMILIAR_GRACE_S", GRACE))
    except ValueError:
        return GRACE
    return value if 1 <= value <= 86400 else GRACE


def requested_at(value: Any) -> dt.datetime | None:
    """(w15) The time a producer says it asked to go out (local, with offset): kept when it is no later than a minute
    from now, else None."""
    if not isinstance(value, str):
        return None
    try:
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if when.tzinfo is None or when > dt.datetime.now().astimezone() + dt.timedelta(seconds=60):
        return None
    return when


def heard_words(msg: dict[str, Any]) -> str | None:
    """(w15) The words a producer says it heard (a LEAVE's or a STAY's `heard`), trimmed; None when it sent none."""
    heard = msg.get("heard")
    return heard.strip() if isinstance(heard, str) and heard.strip() else None


def stay_upto(samples: Any, stored: int, rate: float, elapsed: float) -> int:
    """(R7 offline) Where a STAY on the phone's own card puts the request behind the server: the larger of the audio
    stored and the phone's `samples` (what it had recorded at his tap; the STAY goes ahead of its backlog, so that
    audio may still be on its way). A figure that cannot be its recording (not a whole number, below zero, or more
    than the session can have recorded: `elapsed` seconds of recording and STAY_SLACK_S, at `rate`) is left out, as
    is a missing one: what is stored, as before. *(the Merge Captain, 12:51 PM)* Bounded by the session's own time,
    so no figure can switch the transcript's request check off for the rest of a session."""
    if (isinstance(samples, int) and not isinstance(samples, bool)
            and 0 <= samples <= (max(0.0, elapsed) + STAY_SLACK_S) * rate):
        return max(stored, samples)
    return stored


def proposal_ttl_valid(ttl: Any) -> bool:
    """`--proposal-ttl`: a finite number of seconds above 0 and at most PROPOSAL_TTL_MAX."""
    return (isinstance(ttl, (int, float)) and not isinstance(ttl, bool) and math.isfinite(ttl)
            and 0 < ttl <= PROPOSAL_TTL_MAX)


class Conn:
    """One WebSocket client. Sends are serialized; a send that fails or stalls reports False."""

    def __init__(self, ws: web.WebSocketResponse, peer: str | None = None):
        self.ws = ws
        self.peer = peer                      # (d3; Astra on 9ea22921, item 1) the device's address: an offer's tap
        self.lock = asyncio.Lock()
        self.live: Live | None = None
        self.role: str | None = None          # "producer" or "viewer"
        self.follows_latest = False
        self.disk_sid: str | None = None      # a viewer shown a session from disk: it joins the session if revived
        self.accepts_end = False              # (w12) its start or resume said `accepts_end`: it ends when asked
        self.keep_wait: float | None = None   # (w16, CO4) its hello's `keep_wait`: it takes back an unsent keep
        self.ended = False                    # (w17) its start or resume said `ended`: an ended recording's upload
        self.codec = fopus.PCM                # (w16) its audio frames' codec, from its start or resume (`codec`)
        self.cards: str | None = None         # (w18) its `prefs` `cards`: the session's once it is the producer
        self.deep_dial: str | None = None     # (w19) its `prefs` `deep`: the session's once it is the producer
        self.mixer: dict[str, Any] = {}       # (w20) its `prefs` `spacing`, `writer`, `angle`, `spoken`, the same way
        # (w21 repair 2) The session this link last named (`start`, `resume`, `watch`), live or from disk, as its id and
        # the realm its own record gives: a `note` on the link is that realm's, after a restart or a stop too.
        self.keyed: tuple[str, str] | None = None

    async def send(self, msg: dict[str, Any], *then: dict[str, Any]) -> bool:
        """`msg`, and (w12) any messages after it with nothing of another sender's between them."""
        if self.ws.closed:
            return False
        try:
            async with self.lock:
                for m in (msg, *then):
                    await asyncio.wait_for(self.ws.send_str(json.dumps(m, ensure_ascii=False)), SEND_TIMEOUT)
            return True
        except (asyncio.TimeoutError, ConnectionError, RuntimeError):
            return False

    async def close(self, code: int = 1000) -> None:
        with contextlib.suppress(Exception):
            await self.ws.close(code=code)


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)



def owed_until(expires_at: str, accepted_at: str, ttl: float) -> str:
    """(w16, CO1) Until when accepted speech is owed a producer that is away: the proposal's own expiry or `ttl` (the
    room's `--proposal-ttl`) after the keep, whichever comes first. A typed line's offer is open 2 minutes, but speech
    in the room cannot be taken back: a line is never voiced long after the tap that asked for it."""
    by_keep = dt.datetime.fromisoformat(accepted_at) + dt.timedelta(seconds=ttl)
    return min(dt.datetime.fromisoformat(expires_at), by_keep).isoformat(timespec="milliseconds")


# (SA6) What a card's text says aloud is the words ios/Familiar/RichText.swift shows, never a URL or a hidden citation.
# These mirror its patterns (RichText.citationPattern, nestedPattern, linkPattern).
# [r5, r6], [3], (Source 2):
CITATION = re.compile(r" ?(?:\[r?\d+[a-z]?(?:, ?r?\d+[a-z]?)*\](?!\()|\(Sources? [\d, ]+\))")
NESTED_LINK = re.compile(
    r"\[((?:[^\[\]\n]{0,100}\[[^\[\]\n]{0,100}\]){1,5}[^\[\]\n]{0,100})\]\((?=\s*<?(?:https?://|www\.))")
LINK_OR_URL = re.compile(
    r"\[([^\[\]\n]{1,300})\]\(\s*((?:[^()\s]|\([^()\s]{0,200}\)){1,2000})(?:\s+\"[^\"\n]{0,300}\")?\s*\)"
    r"|((?:https?://|www\.)[^\s<>\[\]\"\u201C\u201D]{1,2000})")


def _bare_url_tail(raw: str) -> str:
    """The punctuation RichText leaves after a bare address: its sentence's, and a closing bracket it did not open."""
    tail = ""
    while raw and raw[-1] in ".,;:!?'\u2019)*`":
        if raw[-1] == ")" and raw.count("(") >= raw.count(")"):
            break
        tail = raw[-1] + tail
        raw = raw[:-1]
    return tail


def spoken_text(text: str) -> str:
    """(SA6) A card's text as it is said aloud: what RichText draws, in words. A markdown link (a title, spaces round
    its target, `<...>`, brackets in its name) is its name; a bare address is not read, only the punctuation after
    it; `[r5, r6]`, `[3]` and `(Source 2)` are dropped; the doubled spaces, the space before a mark and the empty
    brackets such a removal leaves are tidied."""
    text = CITATION.sub("", text)
    text = NESTED_LINK.sub(lambda m: "[" + " ".join(m.group(1).replace("[", "").replace("]", "").split()) + "](", text)
    text = LINK_OR_URL.sub(lambda m: m.group(1) if m.group(1) is not None else _bare_url_tail(m.group(3)), text)
    text = re.sub(r"[ \t]*\([ \t]*\)", "", text)               # brackets left empty
    text = re.sub(r"\([ \t]+", "(", text)
    text = re.sub(r"[ \t]+([,.;:!?)\]])", r"\1", text)        # a space before a mark
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def say_cards_enabled() -> bool:
    """(w16, F61) FAMILIAR_SAY_CARDS is on, 1 or true (the deploy sets it on): a card's own text may be said aloud on
    his press (`say_aloud`). Off, every `say_aloud` is refused `off` and `status.say_cards` is false, so the phone
    draws no key on a card."""
    return os.environ.get(ALOUD_SWITCH, "").strip().lower() in ("on", "1", "true")


def keep_wait_of(value: Any) -> float | None:
    """(w16, CO4) A hello's `keep_wait`: the seconds after which the phone takes back a keep it could not send. A
    number from 0 (exclusive) to 3600; any other value is absent, as for a phone that takes back nothing."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 < value <= 3600 else None


def owed_key(text: str, app: bool) -> str:
    """(w13) Where a typed line's refs wait in `Live.typed_refs`: an app question's apart from the agent's."""
    return f"app\x00{text}" if app else str(text)

def finish_strikes(session: Session) -> list[tuple[dict[str, Any], fstrike.Struck]]:
    """(d3; Astra on 9ea22921, item 11) Every strike session.json keeps as not yet written (`strike.PENDING`), written
    into the session's files (`strike.apply_strike`, which takes the same when run again) and out of the afterglow's
    kept cards, then marked written in session.json. Returns each one written with what it changed; one that cannot be
    is logged and stays, to be tried again (`Live.strike_retry`, the stop, `Hub.revive`)."""
    done: list[tuple[dict[str, Any], fstrike.Struck]] = []
    rate = int(float(session.meta.get("sample_rate") or 16000))
    sid = str(session.meta.get("session_id"))
    for entry in session.meta.get(fstrike.STRIKES) or []:
        got = fstrike.planned(entry)
        if got is None:
            continue
        plan, since, until, taken, upto = got
        try:
            s = fstrike.apply_strike(session.path, plan, since, rate, until=until, taken=taken, upto=upto)
            if s.cards:                                   # an afterglow card struck that he had kept
                s.tally(fafterglow.KEPT, fstrike.strike_kept(
                    fafterglow.day_dir(session.realm, fafterglow.session_day(session.path)) / fafterglow.KEPT, sid,
                    s.cards))
        except (OSError, ValueError) as e:
            log("strike_error", session=sid, step="files", error=repr(e))
            continue
        entry.pop(fstrike.PENDING, None)
        done.append((entry, s))
    if done:
        try:
            session.write_meta()
        except OSError as e:                              # written with the next: run again, it changes nothing
            log("strike_error", session=sid, step="meta", error=repr(e))
    return done


STRUCK_TYPES = frozenset({"card", "transcript", "event", "proposal", "speak"})   # (d3) what `published` withholds


class Live:
    """A session that is open in memory: its engines, its viewers and the rules that apply to it."""

    def __init__(self, hub: "Hub", session: Session, *, consented: bool):
        self.hub = hub
        self.session = session
        self.meta = session.meta
        self.next_sample = session.samples()
        self.acked = self.next_sample
        self.producer_acked = self.next_sample  # the last ack a producer took: pauses from here on it may not know
        self.producer: Conn | None = None
        self.keep_wait: float | None = None   # (w16, CO4) the last producer's `keep_wait`; none in a revived one
        self.viewers: set[Conn] = set()
        self.lock = asyncio.Lock()            # publishing and attaching a viewer never interleave
        self.history: list[dict[str, Any]] = []
        self.emitted: dict[str, str] = {}
        self.counters = {"t": 0, "c": 0, "e": 0, "p": 0, "r": 0, "en": 0, "v": 0}   # v: (w13) voices at a resume
        self.listening: dict[int, dict[str, Any]] = {}   # requests under way: the listener's key -> their `thinking`
        self.listener_last: dict[str, Any] | None = None  # the newest `done`
        self.mode: str = session.meta.get("mode") or MODES[0]
        self.decide_asked: str = session.meta.get("decide_by") or hub.decide_default   # (w13) who it asks to decide
        self.decide_by: str = DECIDE_BY[0]             # (w13) who decides, as the listener answered: model until then
        cards = session.meta.get("cards")
        self.cards: str = cards if cards in CARDS_PREFS else "normal"   # (w18) his `prefs` `cards` (session.json)
        deep = session.meta.get("deep")
        self.deep_dial: str = deep if deep in DEEP_PREFS else "normal"   # (w19) his `prefs` `deep` (session.json)
        # (w20) the Mixer's four his `prefs` set (session.json), by name; none with FAMILIAR_MIXER off
        self.mixer: dict[str, Any] = fmixer.taken(session.meta) if hub.mixer else {}
        self.ended_ids: dict[int, str] = {}            # (w13) the listener's key -> `r<n>`, for requests that ended
        self.cards_by_key: dict[int, str] = {}         # (w13) a reply's key -> the card it showed, for `replaces`
        self.reactable: set[str] = set()               # card and proposal ids a client was sent
        self.night_out: dict[str, Callable[[], None]] = {}   # (w14) night cards sent a producer, owed its `rendered`
        self.lines_heard = 0                            # (w14) final lines heard so far (the night clock's morning)
        # (w7) The event recorded for each `react` sent with a `ref`, by ref: a repeat is answered with it and never
        # recorded twice. A react whose write failed is not here, so its repeat is recorded.
        self.reacts_by_ref: dict[str, dict[str, Any]] = {}
        self.proposals: dict[str, dict[str, Any]] = {}  # open proposals a client was sent, by id
        self.expiries: dict[str, asyncio.TimerHandle] = {}
        self.spoken: set[str] = set()                   # proposals whose speak went out
        self.aloud: dict[str, str] = {}                   # (w16, F61) a card's line said aloud: its card, by line id
        self.converse = fconverse.Converse(self)          # (w22 C) a guest's conversation through his phone
        self.pending_speak: list[tuple[dict[str, Any], str]] = []  # accepted speech owed a producer: (speak, until)
        self.silence = 0                                  # bumped when talk, off the record or stop cancels owed speech
        self.people = load_people()
        # Person cards shown, kept across a restart; (d1) a mention repeats after an hour, 10 minutes after a card he
        # rated or asked about (read below, from events.jsonl)
        self.recall = fpeople.Recall.from_cards(session.rows(CARDS), repeat_s=fpeople.REPEAT_S)
        self.voices = fspeakers.Names(self.people)      # (w13) the names of the session's voices
        self.out_since: float | None = None             # loop time the session went off the record
        self.out_flag = threading.Event()                 # (w14) `ai_out`, readable from a thread (leave work)
        self.ai_out = False
        self.out_reason: str | None = None              # (w15) `no_ais` while out by his LEAVE on a no-AIs card
        # (w15) Samples stored at the last no_ais leave *(review R7)* or STAY on the phone's own card (*(R7 offline)* or
        # the phone's own figure, when larger): the watch never hears a line said before it again.
        rows = session.rows(EVENTS)
        self.recall.engaged |= engaged_cards(rows)        # (d1) the cards he rated or asked about
        self.heard_upto = max([int(e["samples"]) for e in rows if isinstance(e.get("samples"), int) and (
            e.get("kind") == "ai_out" and e.get("reason") == frules.NO_AIS
            or e.get("kind") == "no_ais_stay" and e.get("by") == "phone")] or [0])
        # (review R7) When the requests he answered STAY on the phone were made: the transcript's hearing of one
        # within ANSWERED_S is the same request.
        self.stayed: list[dt.datetime] = [w for e in rows if e.get("kind") == "no_ais_stay" and e.get("by") == "phone"
                                          and (w := frules._aware(e.get("requested_at"))) is not None]
        # (review R6) Asks no answer has met yet, by event id: sent again to a producer that resumes (`catch_up`).
        self.asks: dict[str, dict[str, Any]] = held_asks(rows)
        self.asks_sending: set[str] = set()             # (review R6) asks between `ask` and their publish
        self.watch = frules.Watch()                     # (w15) hears a speaker's request for no AIs
        self.schedule_asked: set[str] = set()           # (w15) talks marked no-AIs the card was raised for: once
        self.consented = consented
        self.consent_warned = False
        self.spend = 0.0                                # the whole session's: a revive restores what it spent before
        self.stt: Stt | None = None
        self.listener: Listener | None = None
        self.stt_q: asyncio.Queue[Any] = asyncio.Queue()
        self.lis_q: asyncio.Queue[Any] = asyncio.Queue()
        self.held: list[tuple[str, Any]] = []        # heard lines and says taken while out, in order
        self.tasks: list[asyncio.Task] = []
        self.stt_task: asyncio.Task | None = None
        self.lis_task: asyncio.Task | None = None
        self.ack_handle: asyncio.TimerHandle | None = None
        self.grace_handle: asyncio.TimerHandle | None = None
        self.last_status = 0.0
        self.stopping = False
        self.stopped = False
        self.begun: float | None = None                 # (w12) loop time its `start` came, for `two_starts`
        self.away_since: float | None = None            # (w17) loop time its producer left; None while one is attached
        self.unsaid: list[str] = []                     # (w8) typed lines no request took before the stop
        # (w13) A typed line's `ref` rides on what settles it: the lines still owed an answer, by text, each one's refs
        # (none, or one; an app question typed in two lines has both) in the order typed; the `say` event recorded for
        # each ref, so a repeat is never asked again; and the card, proposal or notice that settled each ref, for a
        # repeat that comes after it. `settling`: refs taken for a reply whose card, proposal or notice is still being
        # made (a resend then is not told its answer was lost).
        self.typed_refs: dict[str, list[tuple[str, ...]]] = {}
        self.says_by_ref: dict[str, dict[str, Any]] = {}
        self.settled_by_ref: dict[str, dict[str, Any]] = {}
        self.settling: set[str] = set()
        self.taking: set[str] = set()                     # (w13) refs kept and not yet owed: a resend now is on its way
        self.agent_refs: dict[str, str] = {}              # (w13) his typed lines to the agent: event id -> ref
        # (w13) `more`: the answer sent for each card, and the clients waiting for each one still being written.
        self.more_answers: dict[str, dict[str, Any]] = {}
        self.more_waiting: dict[str, list[Conn]] = {}
        # (w13) His typed lines to the app (w12) that carried a ref, by their `say` event's id: whatever the desk makes
        # of one (an answer, a feedback item's or a mark's card, a notice) carries it, so it lands on his page.
        self.app_refs: dict[str, str] = {}
        self.talks: ftalks.SessionTalks | None = None   # (w14) the talk card's state, when it is on
        self.talk_writer: ftalks.Writer | None = None
        self.talk_task: asyncio.Task | None = None
        self.talk_rid: str | None = None                 # the `listener` id of the talk card being written
        self.went_out = 0                                # (w14) times he went off the record, so a write can tell
        self.leave_kept: set[str] | None = None          # (w13 My Card) refs of the cards left kept (read once)
        self.leaving: set[str] = set()                   # and those being written now
        self.leave_answers: dict[str, dict[str, Any]] = {}   # each settled card left's answer, for a resend
        self.leave_places: dict[str, int] = {}           # and the place in the audio each was first read at
        self.capture: fcapture.CaptureClock | None = None    # (w14) when each line was heard, for the talks
        self.attendance: fattended.Attendance | None = None   # (w14) the talks he attended, when it is on
        self.talk_carded: dict[str, dt.datetime | None] | None = None   # (w16) the talks carded at their start, and
                                                         # each one's end (read from the cards file at first look)
        self.talk_until: dt.datetime | None = None       # (w16) the end of the talk he signalled the start of
        self.talk_said: str | None = None                # (w16) that talk's id, when his START named it
        self.mode_at: str | None = None                  # (w16) the newest `mode` tap taken from the phone: its `at`
        self.mode_taps: list[str] = []                   # (w16) and the last MODE_TAPS taken: none is taken twice
        self.talk_never = False                          # (w16) he was in NEVER (talk mode, no talk) at that START
        self.talk_past: tuple[ftalks.Talk, dt.datetime] | None = None   # (w16) a START whose talk ended since its tap
        self.talk_stilled: set[str] | None = None        # (w18) talks asked "Still in" (read from the cards at first)
        self.room: froom.Room | None = None              # (w22 T1) what the room says, with FAMILIAR_ROOM_TALK on
        self.room_q: asyncio.Queue | None = None         # its changes and reads, in order (`room_worker`)
        self.room_reader: Any = None                     # its reader (`froom.reader`): Haiku, the fake, or None
        self.room_reading = False                        # a read is queued or under way
        self.room_newest: float | None = None            # the newest line the reads read (catch-up after a burst)
        self.room_owed: froom.Change | None = None       # a start or end the quiet after his tap held back
        self.room_starts: list[froom.Change] = []        # the starts it heard (a scheduled START lapses on the next)
        self.room_shown: dict[str, str | None] | None = None   # its cards' ids -> the programme talk (read once)
        self.room_programme: fprogramme.Programme | None = None   # the programme as the newest look read it
        self.room_spent: list[tuple[float, float]] = []  # (monotonic, usd) of its reads, for the hourly ceiling
        self.room_held: set[str] = set()                 # scheduled talks whose card it held (logged once)
        self.mode_by = "tap"                             # (w22 T1) who set the mode in force: his tap, or the room
        # (on) an end held until the room has heard no talk for PENDING_S: (its change, the talk it ends, the close)
        self.room_end_owed: tuple[froom.Change, str, float | None] | None = None
        self.room_taps = 0                               # his taps taken (`room_tap_again`): stamps the room's changes
        self.mode_t: float | None = None                 # session time talk mode began (the hour's ask)
        self.room_asked = False                          # that ask came in this run of talk mode
        self.attended_cards: dict[str, str] = {}         # (w14) a confirmation's card id -> its record's id
        self.rules_seen: tuple[int, int] | None = None    # (w15) the events file as last read for the rules
        self.chatham: list[ftalks.Span] | None = []      # (w13) its Chatham House spans as last read; None: not known
        self.nameless_seen: list[ftalks.Span] | None = []   # (w13) where no line names its speaker to a model, so
        self.records_seen: dict[Any, Any] = {}           # (w13) and the attended records as last read for it
        self.clock_read: tuple[Any, fcapture.CaptureClock | None] | None = None   # (w13) `heard_clock`, as last read
        self.unquoted: set[str] = set()                   # (w13) cards and proposals a reaction no longer quotes
        self.cut_keys: set[Any] = set()                   # (w13) ... and the requests under way whose cards join them
        self.cutting = False                              # (w18) such a request's reply is being shown now
        # (w13) what the room's listener holds under a speaker's name, by line: the line's times, the line as held,
        # its words alone, and the notes about voices given with it; a span that reaches back takes the names out
        self.named_fed: dict[str, tuple[dict[str, Any], str, str, tuple[str, ...]]] = {}
        self.talk_faults: set[str] = set()               # (w14) faults of the talk ticker already logged
        self.not_room: set[str] = set()                  # (w14) ids of lines never the room's: his, to the app
        self.held_cards: dict[str, dict[str, Any]] = {}  # (w14) cards owed the producer until it renders them, by id
        self.held_sent: set[str] = set()                 # (w14) held cards the producer now attached was sent
        self.capture_held: list[tuple[dict[str, Any], list[str]]] = []   # (w14) lines waiting for the capture clock
        # (w14) The room's energy: the session's meter (None when the server reads none), whether the session has it
        # on, the reading under way, the readings shown (by id: what his answer to one needs), and answers by ref.
        self.meter: fenergy.Meter | None = None
        self.energy_on = session.meta.get("energy") is not False
        self.energy_task: asyncio.Task | None = None
        self.energy_shown: dict[str, dict[str, Any]] = {}
        self.energy_by_ref: dict[str, dict[str, Any]] = {}
        self.energy_answers: dict[str, dict[str, Any]] = {}   # reading id -> his newest answer's event
        # A reading's generation: going off the record or switching the readings off begins a new one, and a reading
        # begun in an older generation is held (with why) even if he is back by the time it ends.
        self.energy_gen = 0
        self.energy_break: str | None = None
        self.backlog = fenergy.Backlog(int(self.meta.get("sample_rate") or 16000), ENERGY_SETTLE_S,
                                       ENERGY_RATE_WINDOW_S, ENERGY_GAP_S, ENERGY_BACKLOG_RATE)
        self.energy_recheck: asyncio.TimerHandle | None = None
        self.energy_deferred = False                      # logged once per backlog
        # (w14) The afterglow: its writer, the conversation under way, the composition in flight, the cards it showed
        # and whether each is kept.
        self.glow: fafterglow.Composer | None = None
        self.glow_tracker: fafterglow.Tracker | None = None
        self.glow_task: asyncio.Task | None = None
        self.glows: dict[str, dict[str, Any]] = {}
        self.glow_kept: dict[str, bool] = {}
        self.glow_ticks = 0                               # switch changes seen: the first is the session's start
        self.glow_gen = 0                                 # bumped at each switch change: what began before shows none
        self.glow_queue: list[tuple[fafterglow.Conversation, int]] = []   # closed, to be written one at a time
        self.glow_pause_at: float | None = None           # off the record since this audio second: a boundary
        self.glow_closing: list[tuple[float, int]] = []   # back on: (pause second, its cut), closed once the cut is out
        self.stt_cuts = self.stt_cuts_done = 0            # cuts sent to the speech-to-text, and cuts it has finished
        self.glow_failed = False                          # no writer could be made: none is tried again
        self.glow_error = False                           # a watch error was logged (once)
        self.desk = fhelp.Desk()                          # (w12) his words to the app: app questions, feedback items
        self.desk_handle: asyncio.TimerHandle | None = None
        self.app_held: list[Any] = []                     # (w12) what they asked for while off, in order
        self.unasked: list[fhelp.Ask] = []              # (w12) app questions no request took before the stop
        self.undirected: list[fwake.Direct] = []        # (w16) direct questions no request took before the stop
        self.direct_ids: set[str] = set()               # (w16) the cards, proposals and notices that answered one
        self.unlisted: set[str] = set()                 # (w18) cards of no request of the room's speech (deep_lists)
        self.digest_ids: set[str] = set()               # (w18) the conversation digest's cards shown here
        self.direct_settled: dict[int, str] = {}          # (w16, K2) direct questions with a card or a notice (by key)
        self.marks_kept: set[str] = set()               # (w12) the ids of the lines whose marks are in marks.jsonl
        self.highlights_seen: set[str] = set()          # (w22 H) the ids of presses taken (kept, or refused off)
        self.highlights_keeping: set[asyncio.Task] = set()   # (w22 H) presses waiting for their stretch's lines
        self.heard_all = False                          # (w22 H) set by a stop once the transcriber has finished
        self.highlights_off: dict[str, dt.datetime] = {}   # (w22 H) presses made off the record, their cards owed
        self.off_spans: list[tuple[int, float]] | None = None   # (w12) off-the-record spans closed (record_clock)
        self.day_tasks: dict[asyncio.Task, Any] = {}      # (w14) his "my day" reads, queued or running: their Day
        self.day_running: asyncio.Task | None = None      # (w14) the one reading now
        self.day_finish: asyncio.Future | None = None     # (w14) its change, card and row, once its reply is in
        self.withheld: dict[str, tuple[dict[str, Any], Line]] = {}   # (w14) final lines his words to the app took
        self.given_back: set[str] = set()                 # (w14 Leave) lines "My day." took and gave back: the room's
        self.reclaimed: set[str] = set()                  # (w14) lines his own claim took (a label, an item, a mark)
        self.morning_seen: str | None = None      # (w14) the last day whose morning a Start, resume or line looked at
        self.room_fed: dict[str, tuple[float, str]] = {}  # (w12) final lines the room's listener got: (start, text)
        # (w16) The phone's own words (`words`): what each source carried to the decide path, so the other's line for
        # the same words is not decided again; the refs taken; lines that came off the record, held for `ai_in`; and
        # the pauses a viewer made (wall seconds, open while it lasts), whose words the phone could not know to drop.
        self.match = fwords.Match()
        # (d1) What the phone heard (its lines on the record), against which Atlas's names card; the places of Atlas's
        # lines still waiting for the phone's words (start, end, places, who was named before, when); the names prompt
        # Whisper was given (from the session's engine, read once).
        self.heard = fwords.Heard()
        self.unheard: list[tuple[float, float, list[Any], dict[str, float], float]] = []
        self.settle_timer: asyncio.TimerHandle | None = None   # (d1) settles them as the oldest wait runs out
        self.names_prompt: list[str] | None = None
        self.words_refs: set[str] = set()
        self.words_held: list[fwords.Words] = []
        self.viewer_pauses: list[tuple[float, float | None]] = []
        self.out_walls: list[tuple[float, float | None]] | None = None   # (w15) every pause, wall seconds (said_off)
        self.last_out: dt.datetime | None = None          # (d4) the latest pause the server took, when known
        self.last_out_known = False
        self.fed_to = self.next_sample                  # (w12) audio the transcriber has returned from
        self.ledger = self.open_ledger()                  # (w14) people met and promises made
        # (w21) Notes on people, with FAMILIAR_NOTES on: the realm's store; the people whose card this session carried
        # their notes (a noted person named is carded once for them, even inside the w4 recall); and when each person
        # was last named (wall seconds), for the notes block in the agents' user turns.
        self.notes: fnotes.Store | None = fnotes.store(self.realm) if fnotes.on() else None
        if self.notes is not None:
            self.notes.use_people(self.people)            # the people file's own notes (`atin_note`), read-only
        self.noted_carded: set[str] = {str(c["person"]["slug"]) for c in session.rows(CARDS)
                                       if c.get("kind") == "person" and isinstance(c.get("person"), dict)
                                       and c["person"].get("notes") and c["person"].get("slug")}
        self.named_at: dict[str, float] = {}
        self.ledger_handle: asyncio.TimerHandle | None = None
        self.ledger_task: asyncio.Task | None = None
        self.ledger_watching: asyncio.Task | None = None  # (w22) the boundary watch, once a line is heard
        self.ledger_out = threading.Event()               # set off the record: a ledger read backing off gives up
        self.release_handle: asyncio.TimerHandle | None = None   # when held ledger items may show
        self.hold = fsessions.hold(session.path / AUDIO)  # (w12) held open by this server, until its end
        if self.hold is None:
            log("hold_unavailable", session=self.sid)
        self.ended = asyncio.Event()                      # (w12) set once its files are written at its stop
        # (d3) Strike the last minute: the spans struck (audio seconds; a line or audio from inside one is dropped or
        # silenced), the cards struck (never shown, answered or told again), and the listener's requests under way
        # at a strike (their replies read the span: held `struck`).
        self.strikes: list[tuple[float, float]] = fstrike.spans_of(session.meta)
        self.strike_refs: set[str] = {str(x["ref"]) for x in session.meta.get(fstrike.STRIKES) or []
                                      if isinstance(x, dict) and x.get("ref")}   # typed asks taken: once each
        self.struck_cards: set[str] = set()
        # (d3; Astra on 9ea22921, items 4 and 7, the repair's own finding) Every id a strike took (lines, cards, typed
        # lines, proposals): a message written before the strike that waited for the publishing lock it held goes out
        # to no one after it (`published`).
        self.struck_ids: set[str] = set()
        self.struck_refs: set[str] = set()                # (Astra on f5fcb1bc, item 3) refs of typed lines struck
        self.struck_keys: set[Any] = set()
        # (d3; Merge's verifier, train 91, items 6, 9, 12) Each strike taken here: when its span's first audio came
        # (wall time). A request notes how many there were when it began (`strike_mark`); a result whose request began
        # after a later strike's span had begun may hold it, and is written nowhere (`struck_after`).
        self.strike_walls: list[dt.datetime] = []
        self.listen_marks: dict[int, Any] = {}           # a listener request's key -> its mark, the newest few
        # (d3; the Captain, Sun Dec 6) An ask only offers: its span, fixed when asked, waits for his tap on STRIKE
        # (`strike` {id}). In memory: a restart drops the offers, and he asks again. id -> the offer.
        self.strike_offers: dict[str, dict[str, Any]] = {}
        self.strikes_taken: dict[str, dict[str, Any]] = {}   # an offer struck: its answer, for a second tap
        # (d3; Astra on 9ea22921, item 1) The address of the device that last held the session (`attached`): an offer
        # is bound to it, so a device that watched the offer come and then resumed the session cannot strike with it.
        self.producer_peer: str | None = None
        self.retrying: asyncio.Task | None = None         # (Astra on 9ea22921, item 11) `strike_retry`, while one waits
        self.unreached: list[str] | None = None           # (Astra on 1a756d96, item 9) a strike's steps that failed
        # (d3) When audio came (wall seconds, the sample it reached), as far back as one strike reaches: nothing shown
        # before the span's first audio came can have been drawn from it, however fast a backlog arrived.
        self.arrivals: deque[tuple[float, int]] = deque(maxlen=fstrike.ARRIVALS_KEPT)

    # identity ------------------------------------------------------------------------------------------------------

    @property
    def sid(self) -> str:
        return self.meta["session_id"]

    @property
    def realm(self) -> str:
        return self.meta["realm"]

    def info(self) -> SessionInfo:
        m = self.meta
        return SessionInfo(m["session_id"], m["realm"], m["agent"], m["canon"], m["input"], m["sample_rate"],
                           self.session.path)

    def status_msg(self) -> dict[str, Any]:
        m = self.meta
        decide_by, jev = self.decide_now()
        return message("status", session_id=self.sid, realm=m["realm"], agent=m["agent"], canon=m["canon"],
                       mode=self.mode,
                       decide_by=decide_by, jev=jev,
                       input=m["input"], ai_out=self.ai_out, spend_usd=round(self.spend, 6), samples=self.next_sample,
                       consent=self.consented if m["realm"] == "company" else None, energy=self.energy_state(),
                       ai_out_reason=self.out_reason if self.ai_out else None,
                       schedule=fprogramme.status_version(), say_cards=self.hub.say_cards,
                       speaker=False,                     # (Dec 5) no `speak` is sent: a phone hides speaker settings
                       # (w16) the talk he started, and the newest mode tap of his taken (its own `at`)
                       **({"talk": self.talk_said, "mode_at": self.mode_at} if ftalk_signal.on() else {}),
                       **({"mode_by": self.mode_by} if froom.on() else {}),   # (w22 T1) his tap, or the room
                       **({"spend": self.spend_now()} if self.hub.mixer else {}),   # (w20) the Mixer's foot
                       **({"strike": True} if self.hub.strike else {}))   # (d3) the phone strikes its own copy

    def spend_now(self) -> dict[str, float]:
        """(w20) The session's spend so far, `{usd, usd_per_hour}`, as session.json's `spend` is written at the stop:
        every request of the session over its wall time from `started_at`. `spend` is that sum already: a revived
        session's starts from its requests.jsonl (`Hub.revive`), so nothing is added to it here."""
        usd = round(self.spend, 6)
        try:
            hours = (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(self.meta["started_at"])
                     ).total_seconds() / 3600
        except (KeyError, TypeError, ValueError):
            hours = 0.0
        return {"usd": usd, "usd_per_hour": round(usd / hours, 6) if hours > 0 else 0.0}

    def energy_state(self) -> str:
        """(w14) `unavailable` when the server reads no energy, else whether this session has it on."""
        return "unavailable" if self.meter is None else "on" if self.energy_on else "off"

    def decide_now(self) -> tuple[str, bool]:
        """(w13) Who decides now and whether Jev can be used, as the listener's `decide_state` says (a refused key may
        turn Jev off mid-session); without it, the value in force and false."""
        state = getattr(self.listener, "decide_state", None)
        try:
            got = state() if state is not None else None
        except Exception as e:                            # a status never fails for it
            log("listener_error", session=self.sid, error=repr(e))
            got = None
        if not isinstance(got, dict):
            return self.decide_by, False
        by = got.get("decide_by")
        return (by if by in DECIDE_BY else self.decide_by), got.get("jev") is True

    # engines -------------------------------------------------------------------------------------------------------

    def start_engines(self) -> None:
        loop = asyncio.get_running_loop()
        if any(fstrike.PENDING in e for e in self.meta.get(fstrike.STRIKES) or [] if isinstance(e, dict)):
            self.retrying = loop.create_task(self.strike_retry())   # (d3; Astra on 9ea22921, item 11) still unwritten
            self.tasks.append(self.retrying)
        # (w13) A revived session's voices as its files left them, whatever engines it runs: a phone that resumes it
        # is told where they stand (`catch_up`).
        self.voices.restore(self.session.rows(TRANSCRIPT), self.session.rows(EVENTS))
        if self.hub.stt_factory:
            self.stt = self.hub.stt_factory(self.meta["sample_rate"])
            resume = getattr(self.stt, "resume", None)
            if resume is not None:                        # a revived session's lines are already in its transcript
                resume(max((float(r.get("audio_end") or 0) for r in self.session.rows(TRANSCRIPT)), default=0.0))
            resume_clock = getattr(self.stt, "resume_clock", None)
            if resume_clock is not None:                  # session time survives a restart, pauses included
                pauses, out = record_clock(self.session)
                resume_clock(self.next_sample, pauses, None if out is None else out[0])
            resume_speakers = getattr(self.stt, "resume_speakers", None)
            if resume_speakers is not None:               # (w13) a revived session's new voices take new numbers
                resume_speakers(self.voices.highest())
            self.stt_task = loop.create_task(self.stt_worker())
        if self.hub.listener_factory:
            self.listener = self.hub.listener_factory(self.info())
            engine = getattr(self.listener, "engine", None)
            if engine is not None and hasattr(engine, "ready"):   # (w16) a direct answer goes out as it is ready
                engine.ready = self.poke
            if engine is not None and hasattr(engine, "deep_hold"):   # (w18) no deeper look while a no-AIs ask waits
                engine.deep_hold = self.deep_held
            if engine is not None and hasattr(engine, "room_session"):   # (w22 T1) this session's room, no other's
                engine.room_session = self.sid
            if engine is not None and hasattr(engine, "notes_for") and self.notes is not None:
                engine.notes_for = self.notes_for         # (w21) his notes on people here, in the agents' turns
            self.seed_deep()
            self._tell_listener()
            self.lis_task = loop.create_task(self.listener_worker())
            self.tasks.append(loop.create_task(self.ticker()))
        self.tasks.append(loop.create_task(self.rules_clock()))
        if ftalk_signal.on():                             # (w16) a card when a talk starts, with START on the phone
            self.tasks.append(loop.create_task(self.talk_signal_clock()))
        if froom.on():                                    # (w22 T1) the room says when a talk begins and ends
            self.start_room(loop)
        if self.hub.archive is not None:                  # (w18) to the archive every 90 minutes while it is open
            self.tasks.append(loop.create_task(self.archive_clock()))
        self.start_talks()
        self.start_energy()
        if self.hub.afterglow_factory:
            self.start_afterglow()

    @property
    def ai_out(self) -> bool:
        """Off the record. Kept as an event, so work in a thread (a leave line being written) sees it the moment it
        is set."""
        return self.out_flag.is_set()

    @ai_out.setter
    def ai_out(self, value: bool) -> None:
        self.out_flag.set() if value else self.out_flag.clear()

    async def hear_now(self, within: float) -> None:
        """(w14) The words still being transcribed now become final lines (as going off the record cuts the stream,
        without its pause), waiting at most `within` seconds: the promise said just before LEAVE is in its window."""
        if self.stt is None or self.ai_out or self.stopping or self.stopped:
            return
        done = asyncio.get_running_loop().create_future()
        self.stt_q.put_nowait((FLUSH, done))
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.shield(done), within)
        if not done.done():
            done.cancel()                                 # too late to be read: never run after this request

    # his card left (w13 My Card) ---------------------------------------------------------------------------------

    async def hear_through(self, paused: Callable[[], bool], deadline: float) -> None:
        """The words said before a card left, final before its line is written: a flush queued behind the audio
        already here, so it runs once all of it is transcribed (a backlog the link just brought, however long that
        takes), then cuts the words still in progress. Waited for until `deadline` (monotonic), given up the moment
        he goes off the record (`paused`). A session ending transcribes its last words itself: that is waited for."""
        if self.stt is None or paused():
            return
        flush: asyncio.Future | None = None
        if self.stopping or self.stopped:
            waiting: asyncio.Future | None = self.stt_task
        else:
            flush = waiting = asyncio.get_running_loop().create_future()
            self.stt_q.put_nowait((FLUSH, flush))
        while waiting is not None and not waiting.done() and not paused() and time.monotonic() < deadline:
            await asyncio.wait({waiting}, timeout=min(0.25, max(0.01, deadline - time.monotonic())))
        if flush is not None and not flush.done():
            flush.cancel()                                # too late to be read: never run after this

    async def leave(self, conn: Conn, ref: str, at: dt.datetime, with_hint: str, tz: ZoneInfo | None,
                    sample: int | None = None) -> None:
        """He left his card (MY CARD) on the record at `at` (the phone's clock; `with_hint`, the person whose page it
        was opened from). The phone sends it behind the audio recorded before it, so the audio here now ends where it
        stood: the line is written from the conversation said up to there (`fleave.window`'s `through`), however late
        the link brought it, and kept as one `leave.jsonl` row dated `at`. Its place is the earliest known: the
        phone's (`sample`, where its recording stood at the tap), where the audio here stood when it first came, and
        where it stands now; so a resend (after a failed write, a restart or a relaunch, minutes of later audio
        between) still reads its own moment. Answered by its ref, once settled: `kept`,
        or not (`reason` `off_record`: off the record when it came, or since, so nothing of it is kept; `off`: no
        cards left on this server). A ref kept or being written is never written again; a resend of a settled one is
        told the same answer. *(Captain, 1:59 PM)* Noted on disk the moment it comes (`fleave.note_pending`), so a
        server stopped before its line is kept writes it when it starts (`finish_cards_left`). It keeps nothing when
        he is off the record now; when a viewer took him off the record after its `at` (`fleave.paused_after`: the
        phone could not know to drop it); or when the server took a pause after it noted the card (`fleave.
        paused_since_noted`, d4: a write cut off by a pause or a restart). His own pause, sent offline ahead of the
        card, reached the server before it and does not count."""
        if ref in self.leave_answers:
            await conn.send(self.leave_answers[ref])
            return
        if ref in self.leaving or (self.sid, ref) in self.hub.recovering:
            return                                        # being written: its answer goes to the producer then
        if self.leave_kept is None:
            self.leave_kept = fleave.kept_refs(self.session)
        if ref not in self.leave_kept and ref in fleave.kept_refs(self.session):
            self.leave_kept.add(ref)                      # kept by a restart's catch-up
        desk = self.hub.leave_desk
        kept = ref in self.leave_kept
        off = self.ai_out or (not kept and (fleave.paused_after(self.session, at)
                                            or fleave.paused_since_noted(self.session, ref, self.last_paused)))
        if kept or off or desk is None or not fleave.on():
            if off and not kept and fleave.place_noted(self.session, ref) is not None:
                fleave.settle_pending(self.session, ref, "off_record")
            answer = message(LEAVE, ref=ref, kept=kept, **({} if kept else {"reason": "off_record" if off else "off"}))
            self.leave_answers[ref] = answer
            await conn.send(answer)
            return
        self.leaving.add(ref)                             # no await before: a resend meanwhile is not written twice
        noted = fleave.place_noted(self.session, ref)
        place = min(x for x in (self.next_sample, sample, self.leave_places.get(ref), noted) if x is not None)
        self.leave_places[ref] = place
        if noted is None:
            try:                                          # before any await: a stop after it finds it on disk
                fleave.note_pending(self.session, ref, at, with_hint, tz, place)
            except OSError as e:                          # the phone keeps it while the session is open
                log("leave_note_failed", session=self.sid, error=f"{type(e).__name__}: {e}")
        through = place / float(self.meta.get("sample_rate") or 16000)
        log("leave", session=self.sid, through=round(through, 2))
        self.hub.spawn(self.leave_card(desk, ref, at, through, self.went_out, with_hint, tz))

    async def leave_card(self, desk: fleave.Desk, ref: str, at: dt.datetime, through: float, went_out: int,
                         with_hint: str, tz: ZoneInfo | None) -> None:
        """The line for one card left, written as `POST /leave` writes it (the desk one line at a time: it waits its
        turn up to LEAVE_WAIT_S; past it, or at the hour's ceiling, the head alone, no call) and kept, unless he went
        off the record at any time since he left it (`went_out` moved; a pause and a return included): then nothing
        is kept. A failure keeps nothing and answers nothing: the phone sends it again on its next link."""
        answer: dict[str, Any] | None = None

        def paused() -> bool:
            return self.ai_out or self.went_out != went_out

        try:
            deadline = time.monotonic() + LEAVE_WAIT_S
            await self.hear_through(paused, deadline)     # every word said before it transcribed, a backlog's too
            kept = await keep_card_left(desk, self.session, ref, at, through, with_hint, tz, paused, deadline,
                                        self.out_flag, self.app_ids(), frozenset(self.given_back))
            if kept:
                assert self.leave_kept is not None
                self.leave_kept.add(ref)
            answer = message(LEAVE, ref=ref, kept=True) if kept else message(LEAVE, ref=ref, kept=False,
                                                                                 reason="off_record")
            log("leave_kept", session=self.sid, kept=kept)
        except Exception as e:  # noqa: BLE001 - logged; the phone sends it again on its next link
            log("leave_failed", session=self.sid, error=f"{type(e).__name__}: {e}")
        finally:
            self.leaving.discard(ref)
        if answer is not None:
            self.leave_answers[ref] = answer
            if self.producer is not None:
                await self.producer.send(answer)

    def start_energy(self) -> None:
        """(w14) The session's energy meter, when the server reads energy. A meter that cannot be made leaves the
        session without one (logged `energy_off`); it never fails a session."""
        rows = self.session.rows(fenergy.ENERGY_FILE)
        used = [int(str(r.get("id"))[2:]) for r in rows if re.fullmatch(r"en\d+", str(r.get("id")))]
        self.counters["en"] = max([self.counters["en"], len(rows), *used])
        self.energy_shown = {str(r["id"]): r for r in rows if r.get("shown") and r.get("id")}
        answers = [{**e, "type": "event"} for e in self.session.rows(EVENTS) if e.get("kind") == ENERGY_FEEDBACK]
        self.energy_by_ref = {str(e["ref"]): e for e in answers if e.get("ref")}
        self.energy_answers = {str(e["reading_id"]): e for e in answers if e.get("reading_id")}
        if self.hub.energy_mode == "off":
            return
        try:
            reader, shadow = fenergy.readers(self.hub.energy_mode, self.hub.energy_cfg)
            if reader is None:
                return
            self.meter = fenergy.Meter(reader, shadow, self.hub.scale(self.realm), self.hub.energy_cfg,
                                       int(self.meta["sample_rate"]), self.session.path / "audio.pcm",
                                       event=os.environ.get("FAMILIAR_EVENT", "").strip())
            self.meter.resume(rows, [r for r in self.session.rows(TRANSCRIPT)[-400:] if not fwords.set_aside(r)])
            self.meter.set_out(self.ai_out)
        except Exception as e:
            log("energy_off", session=self.sid, error=repr(e))
            self.meter = None

    async def stt_worker(self) -> None:
        assert self.stt is not None
        while True:
            item = await self.stt_q.get()
            if item is None:
                break
            if isinstance(item, tuple) and item[0] is FLUSH:
                if item[1].done():                        # its request stopped waiting: nothing to flush for
                    continue
                try:
                    flush = getattr(self.stt, "flush", None)
                    lines = [] if flush is None or self.ai_out else await flush()
                    for line in lines:
                        await self.emit_guarded(line)
                except Exception as e:  # an engine failure never takes the session down
                    log("stt_error", session=self.sid, error=repr(e))
                finally:
                    if not item[1].done():
                        item[1].set_result(None)
                continue
            try:
                if isinstance(item, tuple) and item[0] is BACK_IN:
                    back_in = getattr(self.stt, "back_in", None)
                    if back_in is not None:
                        back_in(item[1])
                    continue
                if item is CUT:
                    cut = getattr(self.stt, "cut", None)
                    lines = await cut() if cut is not None else []
                else:
                    pcm, first = item
                    lines = await self.stt.feed(pcm, first)
            except Exception as e:  # an engine failure never takes the session down
                log("stt_error", session=self.sid, error=repr(e))
                lines = []                                # (w14) a failed cut is still done: its boundary closes
            for line in lines:
                await self.emit_guarded(line)             # (audit T1) a line that fails costs that line alone
            if isinstance(item, tuple) and item[0] is not BACK_IN:   # (w12) a wait's audio is done with, even
                self.fed_to = max(self.fed_to, item[1] + len(item[0]) // 2)   # when it failed: no words will come
            if item is CUT:                               # (w14) what the pause held is out: its boundary may close
                self.stt_cuts_done += 1
                try:
                    self.glow_settle()
                except Exception as e:  # noqa: BLE001 - the afterglow never costs the transcript
                    log("afterglow_error", session=self.sid, error=repr(e))

    async def listener_worker(self) -> None:
        assert self.listener is not None
        loop = asyncio.get_running_loop()
        while True:
            item = await self.lis_q.get()
            if item is None:
                break
            if item[0] == "strike":                       # (d3) a span struck: out of the lines held while off and
                start, end, gone = item[1]                # of the listener (its conversation dropped whole);
                # (Astra on 1a756d96, item 2) out of all else held for it, and of what the stop owes a notice: his
                # lines typed in it, app and direct questions of it, reactions to cards it took (each may quote it)
                self.held = [(k, a) for k, a in self.held if not held_struck(k, a, start, end, gone)]
                self.unsaid = [a for a in self.unsaid if not held_struck("said", a, start, end, gone)]
                self.unasked = [a for a in self.unasked if not held_struck("help", a, start, end, gone)]
                self.undirected = [a for a in self.undirected if not held_struck(DIRECT, a, start, end, gone)]
                strike = getattr(self.listener, "strike", None)
                if strike is not None:
                    try:
                        strike(start, end, gone)
                    except Exception as e:                # never the end of the room's listener
                        log("listener_error", session=self.sid, op="strike", error=repr(e))
                continue
            if self.stopping:
                self.unsaid += [arg for kind, arg in (*self.held, item) if kind == "said"]
                self.unasked += [arg for kind, arg in (*self.held, item) if kind == "help"]
                self.undirected += [arg for kind, arg in (*self.held, item) if kind == DIRECT]
                self.held = []
                continue
            if item[0] == "unname":                       # (w13) a Chatham House span reached back over them
                starts = [float(t) for t, _, _ in item[1]]
                self.held = [(k, {x: v for x, v in a.items() if x not in NAME_KEYS}) if k == "heard" and any(
                    abs(float(a.get("audio_start") or 0.0) - t) < 0.001 for t in starts) else (k, a)
                    for k, a in self.held]
                self.held = [(k, (*a[:3], {x: v for x, v in a[3].items() if x != "text"})) if k == "react" and a[3]
                             else (k, a) for k, a in self.held]   # a held reaction no longer quotes its card
                unname = getattr(self.listener, "unname", None)
                if unname is not None:
                    try:
                        unname(item[1])
                    except Exception as e:                # never the end of the room's listener
                        log("listener_error", session=self.sid, op="unname", error=repr(e))
                continue
            if item[0] == "forget":                       # (w12) claimed by his words to the app: out of the room's
                gone = [(float(t), str(x)) for t, x in item[1]]
                kept: list[tuple[str, Any]] = []
                for k, a in self.held:
                    if k == "heard" and any(
                            x and abs(float(a.get("audio_start") or 0.0) - t) < 0.001
                            and fspeakers.labeled(a.get("text"), a.get("speaker_name")).strip() == x   # (w13) as fed
                            for t, x in gone):
                        if a.get("voices"):               # (w13) his words go; what they showed of the voices stays
                            kept.append((k, voice_notes(a.get("audio_start"), a["voices"])))
                        continue
                    kept.append((k, a))
                self.held = kept
                forget = getattr(self.listener, "forget", None)
                if forget is not None:
                    try:
                        forget(item[1])
                    except Exception as e:                # (w13) nor is a claim it cannot place
                        log("listener_error", session=self.sid, op="forget", error=repr(e))
                continue
            if self.ai_out:
                if item[0] in ("heard", "said", "react", "help", DIRECT, HIGHLIGHT):   # (w22 H) a press's look too
                    self.held.append(item)               # held, never lost: delivered once, in order, at ai_in
                elif item[0] == "collect":
                    await self.collect()                 # a request that ends while out ends now, held off_record
                continue
            held, self.held = self.held, []
            for kind, arg in (*held, item):
                if self.ai_out or self.stopping:         # out again mid-delivery: keep the rest for the next ai_in
                    if kind in ("heard", "said", "react", "help", DIRECT, HIGHLIGHT) and not self.stopping:
                        self.held.append((kind, arg))
                    elif kind == "said":
                        self.unsaid.append(arg)
                    elif kind == "help":
                        self.unasked.append(arg)
                    elif kind == DIRECT:
                        self.undirected.append(arg)
                    continue
                try:
                    if kind == "heard":
                        replies = await self.listener.heard(arg, loop.time())
                    elif kind == "said":
                        replies = await self.listener.said(arg, loop.time())
                    elif kind == "tick":
                        replies = await self.listener.tick(loop.time())
                    elif kind == "help":
                        replies = await self.listener.help(arg, loop.time())
                    elif kind == DIRECT:                 # (w16) a direct question, with the room's lines before it
                        replies = await self.listener.direct(arg, loop.time())
                    elif kind == HIGHLIGHT:              # (w22 H) a press, after the lines of its stretch
                        replies = await self.listener.highlight(arg, loop.time())
                    elif kind == "react":
                        react = getattr(self.listener, "react", None)
                        target, verdict, via, about = arg
                        replies = await react(target, verdict, via, loop.time(), about=about) if react else []
                    else:
                        continue
                except Exception as e:
                    log("listener_error", session=self.sid, error=repr(e))
                    if kind == "said":
                        await self.unanswered((arg,), "error")
                    elif kind == "help":
                        await self.unanswered((arg.question,), "error", help=True)
                    elif kind == DIRECT:
                        await self.unanswered((arg.question,), "error", said=True)
                    continue
                for reply in replies:
                    await self.take_guarded(reply)        # (audit T1) a reply that fails costs that reply alone

    async def collect(self) -> int:
        """Off the record no listener step runs, but a request already under way may end: its reply is taken now, so
        the off-the-record guards hold its card or proposal (`off_record`) and its `done` goes out at once (w5).
        Returns how many replies and starts it took."""
        collect = getattr(self.listener, "collect", None)
        try:
            replies = collect() if collect is not None else []
        except Exception as e:
            log("listener_error", session=self.sid, error=repr(e))
            return 0
        for reply in replies:
            await self.take_guarded(reply)
        return len(replies)

    async def take_reply(self, reply: Reply | Started | Decision) -> None:
        if isinstance(reply, Started):
            await self.listener_thinking(reply.trigger, reply.key, reply.jev)
        elif isinstance(reply, Decision):
            self.take_decision(reply)
        else:
            await self.apply_reply(reply)

    async def take_guarded(self, reply: Reply | Started | Decision) -> None:
        """(audit T1) `take_reply`, where an exception costs this reply alone (logged `take_reply_error`), never the
        listener's worker, a return to the record or a stop."""
        try:
            await self.take_reply(reply)
        except Exception as e:  # noqa: BLE001 - one reply's failure never ends the session's listener
            log("take_reply_error", session=self.sid, reply=type(reply).__name__, error=repr(e), where=raised_at(e))

    def take_decision(self, decision: Decision) -> None:
        """(w13) A look or decision that is only logged: each of its calls a requests.jsonl row and spend, its row in
        decisions.jsonl. Nothing goes to any client and no status is sent for it: the spend rides in the next one."""
        rid = self.listener_id(decision.key)
        if self.strikes and ((decision.key is not None and decision.key in self.struck_keys)
                             or self.struck_after(self.listen_marks.get(decision.key) if decision.key is not None
                                                  else None)
                             or self.read_struck(decision.row)):
            # (d3; Merge's verifier, train 91, item 9) a look from before a strike that read the span: its calls'
            # numbers and spend stay; its row (as a strike removes a look that read the span), its searches and what
            # it did not show are written nowhere
            log("decision_struck", session=self.sid, listener_id=rid)
            decision = replace(decision, calls=tuple(fstrike.no_queries(c) for c in decision.calls), unshown=(),
                               row={})
        for call in decision.calls:
            try:
                self.session.append(REQUESTS, {**call, "listener_id": rid, "card_id": None, "proposal_id": None})
            except (OSError, TypeError, ValueError) as e:  # a full disk costs the row, never the session
                log("decision_error", session=self.sid, error=repr(e))
            self.spend += float(call.get("usd") or 0)
        if decision.row:                                  # (w16) a direct question's late quick call: its row alone
            self.record_decision(decision.row, rid)
        if decision.unshown:
            trigger = str((decision.calls[0] if decision.calls else {}).get("trigger") or "")
            self.record_unshown(rid or "", trigger, list(decision.unshown))

    def record_decision(self, part: dict[str, Any], rid: str | None, **server: Any) -> None:
        """(w13) One decisions.jsonl row: the listener's part, with `at`, the listener id and what the server adds (the
        card and proposal ids, and for a request that could show something `shown` and the final `held`)."""
        row = ({"at": now_local()} | {k: v for k, v in part.items() if k != "at"}
               | {"listener_id": rid, "card_id": None, "proposal_id": None} | server)
        try:
            self.session.append(DECISIONS, row)
        except (OSError, TypeError, ValueError) as e:      # a full disk costs the row, never the session
            log("decision_error", session=self.sid, error=repr(e))

    def listener_id(self, key: int | None) -> str | None:
        """(w13) The `r<n>` of the listener request `key` names: one under way, or one that ended lately; else None."""
        if key is None:
            return None
        begun = self.listening.get(key)
        return begun["id"] if begun is not None else self.ended_ids.get(key)

    def remember_ended(self, key: int | None, rid: str) -> None:
        """(w13) A request with this key ended as `rid`: kept for a Decision that names it after (the newest few)."""
        if key is not None:
            keep_newest(self.ended_ids, key, rid)

    def poke(self) -> None:
        """(w16) A tick now, as the ticker's: a direct answer ready in the listener goes out without waiting for it."""
        if not self.stopping:
            self.lis_q.put_nowait(("collect" if self.ai_out else "tick", None))

    async def ticker(self) -> None:
        while True:
            await asyncio.sleep(TICK_EVERY)
            if self.named_fed and not self.stopping:      # (w13) a span newly known takes the names it reaches,
                try:                                      # ahead of the tick: in every session, talks or none
                    self.names_now()
                except Exception as e:
                    log("names_error", session=self.sid, error=repr(e))
            if not self.stopping and self.lis_q.empty():   # off the record a tick only collects what ended
                self.lis_q.put_nowait(("collect" if self.ai_out else "tick", None))

    # publishing ----------------------------------------------------------------------------------------------------

    def new_id(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1   # a revived session's counters hold what its files do
        return f"{prefix}{self.counters[prefix]}"

    def recipients(self) -> list[Conn]:
        out = list(self.viewers)
        if self.producer is not None and self.producer not in self.viewers:
            out.append(self.producer)
        return out

    async def publish(self, msg: dict[str, Any]) -> bool:
        """Remember `msg` for late viewers and send it to everyone attached, in order. (w14) A card is also held for
        the producer until the producer reports it rendered (`hold_for_producer`): one sent to a phone whose link died
        unseen (a Wi-Fi handoff) reaches it when it resumes. *(w15)* True when a producer took it."""
        async with self.lock:
            return await self.published(msg)

    async def published(self, msg: dict[str, Any]) -> bool:
        """`publish`, for a caller that holds `self.lock` (`show_on_record`). *(d3; Astra on 9ea22921)* One a strike
        took while it waited for the lock (written to its file before, so struck there and named in the strike's
        event, which the phone had before it) goes to no one, and is not remembered."""
        if self.struck_ids and str(msg.get("id")) in self.struck_ids and msg.get("type") in STRUCK_TYPES:
            log("strike_withheld", session=self.sid, type=msg.get("type"))
            return False
        self.history.append(msg)
        self.emitted.setdefault(msg["id"], msg.get("emitted_at") or msg.get("at") or "")
        if msg.get("type") in HELD_TYPES:
            self.hold_for_producer(msg)
        if msg.get("type") == "card":                     # (w18) the deeper look repeats no card he has
            self.tell_shown(msg)
        return await self.fan_out(msg)

    def tell_shown(self, msg: dict[str, Any], told: bool = True) -> None:
        """(w18) A card on his phone, to the deeper look's list (and a look's own card to the room's next request),
        only when it is the room's (`deep_lists`, an allow-list: never his words to the app, a direct question's answer
        or a typed line's, whatever mode it showed in). One written before names were taken back (`unquoted`, or of a
        request under way then) goes with no text: neither listed nor told."""
        shown = getattr(self.listener, "card_shown", None)
        if shown is None or not deep_lists(msg, self.direct_ids, self.unlisted):
            return
        quoted = msg.get("id") not in self.unquoted and not self.cutting
        try:
            shown(msg, told, quoted)
        except Exception as e:                            # never stops a card
            log("listener_error", session=self.sid, error=repr(e))

    def hold_for_producer(self, msg: dict[str, Any]) -> None:
        """(w14) Keep `msg` (a card of any kind) for the producer, which was away or could not take it. Each producer
        that attaches is sent every held message once, in the order held (`send_held`); one leaves only when the
        producer reports it `rendered` (`rendered`), so a drop before that sends it again. A viewer's render never
        counts. At most HELD_MAX, the newest, and none sent again past HELD_S. In memory only: a revived session holds
        nothing from before."""
        self.held_cards.setdefault(msg["id"], msg)
        while len(self.held_cards) > HELD_MAX:
            self.held_cards.pop(next(iter(self.held_cards)))

    def attached(self, conn: Conn) -> None:
        """(w14) `conn` is the producer now: every held card is owed it once more, except one it is sent meanwhile.
        (w16, CO4) Its hello's `keep_wait` is the session's until another producer attaches, its link down meanwhile
        included. One without it (any stand-in for a phone) has none."""
        self.producer, self.held_sent = conn, set()
        self.producer_peer = getattr(conn, "peer", None)  # (d3; Astra on 9ea22921, item 1) whom an offer is made to
        self.keep_wait = getattr(conn, "keep_wait", None)
        self.away_since = None                            # (w17)

    def may_record(self) -> bool:
        """(w17) Live, not asked to end, and not an ended recording's upload: a session FAMILIAR_ONE_PHONE weighs."""
        return not (self.stopping or self.stopped or self.meta.get("end_asked") or self.meta.get("ended") is True)

    def gone(self, now: float) -> bool:
        """(w17) Its phone has been away PHONE_GONE_S. A producer swapping links (attach_producer) is not away."""
        return self.producer is None and self.away_since is not None and now - self.away_since >= PHONE_GONE_S

    async def send_held(self, conn: Conn) -> None:
        """(w14) Every message held for the producer, once each and in order, to `conn`, a producer that attached.
        Called under `self.lock`, so nothing published meanwhile comes between them. They stay held."""
        now = dt.datetime.now().timestamp()
        for msg in list(self.held_cards.values()):
            made = _wall(msg.get("emitted_at"))
            if msg["id"] in self.held_sent or (made is not None and now - made > HELD_S):
                continue                                  # sent since it attached, or too old to show
            if msg.get("kind") == "day" and not day_fresh(msg):   # its part of the day is over (W14 Day)
                self.held_cards.pop(msg["id"], None)
                continue
            if (msg.get("kind") in NIGHT_KINDS or msg.get(fconv.CARD_KEY)) and (self.ai_out or self.stopping):
                continue                                  # (w14) never off the record: the night clock sends it later
                #                                           (w18) and the digest clock its card
            if not await conn.send(msg):
                return
            self.held_sent.add(msg["id"])

    def remove_viewer(self, conn: "Conn", *, failed: bool = False) -> bool:
        """Takes `conn` out of the viewers and records the transition once, with the count that remains."""
        if conn not in self.viewers:
            return False
        self.viewers.discard(conn)
        if failed:
            log("viewer_dropped", session=self.sid)
        log("viewer_disconnect", session=self.sid, viewers=len(self.viewers))
        return True

    async def fan_out(self, msg: dict[str, Any]) -> bool:
        """Send `msg` to every viewer and the producer. (w14) True when a producer took it."""
        taken = False
        for conn in self.recipients():
            sent = await conn.send(msg)
            if conn is self.producer:
                taken = sent
                if sent and (msg.get("type") in HELD_TYPES or msg.get("kind") == "no_ais_ask"):
                    self.held_sent.add(msg["id"])         # (w14) not again in this attach's catch-up (w15: nor an ask)
            elif not sent:
                self.remove_viewer(conn, failed=True)
        return taken

    async def broadcast_status(self) -> None:
        self.last_status = asyncio.get_running_loop().time()
        async with self.lock:
            await self.fan_out(self.status_msg())

    def record(self, kind: str, at: str | None = None, msg_id: str | None = None, **detail: Any) -> dict[str, Any]:
        """An event, written to events.jsonl and not yet sent. Raises, with nothing written, when it cannot be."""
        assert kind in EVENT_KINDS, kind
        msg = message("event", id=msg_id or self.new_id("e"), kind=kind, at=at or now_local(), **detail)
        self.session.append(EVENTS, msg)
        if kind in ("ai_out", "ai_in"):                   # (w15) the phone's words read the pause from now on
            self.out_walls = None
            self.last_out_known = False                   # (d4) and a resend reads the latest pause again
        return msg

    def last_paused(self) -> dt.datetime | None:
        """(d4; the verifier of 1957be52) The latest `ai_out` the server took for this session: events.jsonl read once,
        and again only after a pause or a return, never at each resend of a card left."""
        if not self.last_out_known:
            self.last_out, self.last_out_known = fleave.last_paused(self.session), True
        return self.last_out

    async def event(self, kind: str, **detail: Any) -> dict[str, Any]:
        at, msg_id = detail.pop("at", None), detail.pop("msg_id", None)
        return await self.send_event(self.record(kind, at, msg_id, **detail), detail)

    async def send_event(self, msg: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
        await self.publish(msg)
        log("event", session=self.sid, kind=msg["kind"], **_metadata(detail))
        return msg

    async def emit_guarded(self, line: Line) -> None:
        """(audit T1) `emit_line`, where an exception in it or any of its per-line hooks (people, the desk, words,
        energy, the ledger, the rules, the talks) costs this line alone, logged `emit_line_error`, never the transcript
        worker and with it every later line and card of the session."""
        try:
            await self.emit_line(line)
        except Exception as e:  # noqa: BLE001 - one line's failure never ends the session's transcript
            log("emit_line_error", session=self.sid, audio_start=line.get("audio_start"), error=repr(e),
                where=raised_at(e))

    def aside(self, line: Line) -> str | None:
        """(d1) Whether a final line of Atlas's is no one's speech, though it stays in the transcript as heard: `stock`,
        nothing but Whisper's stock lines (`words.stock`); or `echo`, Whisper saying its names prompt back on noise
        (`words.echo`: two or more of its words are the prompt's names, over half of them) that the phone did not hear:
        the phone's words can judge these seconds (`Heard.judges`), reach past the line's end, and hold none of those
        names' forms (`echo_forms`, a `sounds_like` word included). None for any other line, for one that tells voices
        joined (`same`), and when it cannot be read (as before d1). Logged `line_aside`, times and counts only."""
        if not line.get("final", True) or line.get("same"):
            return None
        text = str(line.get("text", ""))
        try:
            start, end = float(line.get("audio_start", 0.0)), float(line.get("audio_end", 0.0))
            hits: list[str] = []
            if fwords.stock(text):
                why = "stock"
            else:
                if self.names_prompt is None:
                    self.names_prompt = [str(n) for n in getattr(getattr(self.stt, "engine", None), "names", None)
                                         or []]
                hits = fwords.echo(text, self.names_prompt) if self.names_prompt else []
                if (not hits or not self.heard.judges(start, time.time()) or not self.heard.caught(end)
                        or self.heard.holds(start, end, self.echo_forms(hits))):
                    return None
                why = "echo"
        except Exception as e:  # noqa: BLE001 - a failure here reads the line, as before d1
            log("words_error", session=self.sid, error=repr(e))
            return None
        log("line_aside", session=self.sid, why=why, audio_start=start, audio_end=end, names=len(hits),
            words=len(fpeople.words(text)))
        return why

    def echo_forms(self, hits: list[str]) -> set[str]:
        """(d1) The words that show the names of an echo were heard: those words, and every form (`people.forms`) of
        each person in the file one of them is a form of (`Ren` for Wren Ito, when it is one of her `sounds_like`)."""
        out = set(hits)
        for person in self.people.people if self.people is not None else []:
            forms = fpeople.forms(person)
            if forms.intersection(hits):
                out |= forms
        return out

    async def emit_line(self, line: Line) -> None:
        if (self.strikes or self.hub.strike) and await self.strike_line(line):
            return                                        # (d3) struck, or an ask to strike: nothing else hears it
        aside = self.aside(line)                          # (d1) a stock line, or the names prompt said back on noise
        tid, text = self.new_id("t"), str(line.get("text", ""))
        who, notes = await self.tell_voices(tid, line, text)
        msg = message("transcript", id=tid, text=text,
                      audio_start=float(line.get("audio_start", 0.0)), audio_end=float(line.get("audio_end", 0.0)),
                      final=bool(line.get("final", True)), emitted_at=now_local(), **who,
                      **({aside: True} if aside else {}))
        room: Line = {k: v for k, v in line.items() if k not in VOICE_KEYS} | who   # (w13) as the room's listener
        self.session.append(TRANSCRIPT, msg)                                        # reads it: its voice as told
        await self.publish(msg)
        if aside:                                         # (d1) kept as heard and marked, and no one's speech: never
            self.not_room.add(msg["id"])                  # carded, keyed or read by the agents; what it showed of
            if notes and self.listener is not None and not self.stopping:   # the voices still is
                told = self.without_names(msg, voice_notes(msg["audio_start"], notes))
                if told.get("voices"):
                    self.lis_q.put_nowait(("heard", told))
            return
        rate = float(self.meta.get("sample_rate") or 16000)
        if (msg["final"] and not self.ai_out and not self.stopping   # (w15) final lines only, and never one said
                and msg["audio_end"] * rate > self.heard_upto      # before the last leave (a backlog, a quick tap)
                and (found := self.watch.feed(msg["text"])) is not None):
            # (w15) A speaker asked for no AIs: the phone asks him (Atin, Dec 3, 9:16 AM: "those sorts of state change
            # actions require user interface on a card"). Familiar leaves only by his LEAVE; until then it keeps
            # hearing, and everything stays a normal recording (8:22 AM). (R7) One he already answered STAY on the
            # phone's own card is not asked again.
            when = dt.datetime.fromisoformat(msg["emitted_at"])
            if any(abs((when - x).total_seconds()) <= ANSWERED_S for x in self.stayed):
                log("no_ais_answered", session=self.sid, line=msg["id"])
            else:
                await self.ask(self.no_ais_detail("server", found, when))
        self.lines_heard += bool(msg["final"])
        seen, his, keyed = self.atlas_seen(msg) if msg["final"] else ([], False, False)   # (w16) the phone's words
        mine, actions, claimed = False, [], []
        if his:                                           # (w16) words the phone's lines took as his: his, no key again
            mine = True
        elif msg["final"] and (not seen or keyed):        # (w12) his words to the app are never the room's; (w16) a
            # line the phone's words decided is read again only for a key they did not hold, without them (PW2b)
            if keyed:
                self.desk.unhear({s.id for s in seen})
            actions, mine, claimed = self.desk.heard(msg["text"], msg["id"], msg["emitted_at"],
                                                     self.session_s(msg["audio_end"]),
                                                     asyncio.get_running_loop().time(), msg["audio_end"])
            claimed = self.claim_matched(([msg] if mine else []), claimed)   # (w16) and the lines matched with them
        if msg["final"]:
            if mine:                                      # (w14) kept, for a line "My day." took that was not his
                self.not_room.add(msg["id"])              # (w14) nor a talk's: never a record's, content or a naming
                self.keep_left_out([msg["id"]])           # (w14) his by any path, so a revive needs no re-reading
                self.withheld[msg["id"]] = (msg, room)
                while len(self.withheld) > 20:
                    del self.withheld[next(iter(self.withheld))]
        if msg["final"] and self.glow_tracker is not None and not mine:   # (w14, w12) the room's lines only, and
            try:                                          # before its person card: the line opens the conversation
                self.glow_tracker.heard(msg["audio_start"], msg["audio_end"], msg["text"], msg["emitted_at"],
                                        asyncio.get_running_loop().time())
                self.glow_flush()
            except Exception as e:                        # the afterglow never costs a transcript line
                log("afterglow_error", session=self.sid, error=repr(e))
        named = await self.show_people(msg["text"], (msg["audio_start"], msg["audio_end"])) if (
            msg["final"] and not mine                     # (w14) never for a line a key took; (d1) its names as the
            and (self.people is not None or self.ledger is not None or self.notes is not None)) else []   # phone heard
        if msg["final"]:
            await self.desk_act(actions)
            self.forget(claimed)
            notes = notes + await self.withdraw_names(([msg["id"]] if mine else []) + [
                str(x["id"]) for x in claimed if x.get("id")])
        if mine and self.glow_tracker is not None:       # (w14) his to the app: out of the afterglow on a revive too
            self.glow_left_out([{"id": msg["id"], "at": msg["emitted_at"], "text": msg["text"]}])
        if not mine and not seen:                         # (w13) with what changed about the voices, told before it
            self.to_room(msg, room | ({"voices": notes} if notes else {}), named)
        elif not mine:                                    # (w16) the room's, its words decided from the phone's: the
            self.to_room(msg, room, named, decide=False)  # record takes it, and the listener what it showed of voices
        if (mine or seen) and notes and self.listener is not None and not self.stopping:   # his words to the app are
            # not the room's, (w16) nor do the phone's words go to the listener twice;
            told = self.without_names(msg, voice_notes(msg["audio_start"], notes))   # what they showed of voices is,
            if told.get("voices"):                                                    # outside a Chatham House span
                self.lis_q.put_nowait(("heard", told))
        if msg["final"] and self.realm == "personal" and not (self.ai_out or self.stopping):
            at = fclock.now()                             # (w14) on the record all night, no resume: his first line
            if myday.part_of_day(at) == "morning" and self.morning_seen != myday.day_of(at):   # from 04:00 opens
                self.morning_seen = myday.day_of(at)      # the morning's Threshold, once, as a resume would
                self.tasks.append(asyncio.get_running_loop().create_task(self.threshold(resumed=True)))

    def to_room(self, msg: dict[str, Any], line: Line, named: list[str] | None = None, decide: bool = True) -> None:
        """A line the room's (w12: never his words to the app): the ledger, the room's listener and *(w14)* the
        room's energy hear it, and (w14) the talks: its content, and who was named in it (`named`). *(w16)* With
        `decide` false (the phone's own words already took its words to the listener), the listener does not."""
        if msg["final"]:
            self.energy_heard(msg)
            self.room_line(msg)                           # (w22 T1) the room's cues and its reads' window
        if msg["final"] and self.ledger is not None and not self.stopped:
            self.ledger_heard(msg)                        # (w14) people met and promises made
        if msg["final"] and self.talks is not None:     # (w14) filed by when it was heard
            if self.capture is not None and self.capture.unsettled():
                self.capture_held.append((msg, named or []))   # not known yet: a backlog, or a gap
            else:
                self.file_line(msg, named or [])
        if self.listener is not None and not self.stopping and decide:
            line = self.without_names(msg, line)        # (w13) under the Chatham House rule a model reads no speaker
            self.lis_q.put_nowait(("heard", line))      # while out the worker holds it, in order with the says
            if msg["final"]:                              # (w12) a label after it may claim it
                shown = fspeakers.labeled(msg["text"], line.get("speaker_name"))  # (w13) as the listener holds it
                self.room_fed[msg["id"]] = (msg["audio_start"], shown.strip())
                while len(self.room_fed) > 100:
                    del self.room_fed[next(iter(self.room_fed))]

    # the phone's own words (w16) ------------------------------------------------------------------------------------

    def words_row(self, row: dict[str, Any]) -> None:
        """(w16) A row of words.jsonl. A write that fails costs the row, never the line."""
        try:
            self.session.append(PHONE_WORDS, row)
        except OSError as e:
            log("words_error", session=self.sid, error=repr(e))

    def atlas_seen(self, msg: dict[str, Any]) -> tuple[list[fwords.Said], bool, bool]:
        """(w16) A final line of Atlas's: the phone's lines that already took its words to the decide path (`seen`),
        whether it is his (they were his words to the app, or it overlaps a phone line that was: its key is not acted
        on twice), and whether it holds a key they did not (`keyed`: the desk reads it after all). None seen: it is
        decided now, and kept, so a phone line for the same words that comes after it is not."""
        try:
            start, end = msg["audio_start"], msg["audio_end"]
            seen = self.match.seen(fwords.ATLAS, start, end, msg["text"])
            took = [s for s in self.match.his(fwords.ATLAS, start, end) if s not in seen]
            his = self.match.mine(seen) or bool(took)
            keyed = bool(seen) and not his and self.desk.holds_key(msg["text"])
            self.match.add(fwords.ATLAS, msg["id"], start, end, msg["text"], at=msg["emitted_at"], mine=his,
                           inherited=True, seen=(seen + took) or None)   # his by the lines it carried (PW4b)
        except Exception as e:  # noqa: BLE001 - never costs the line: it is decided, as before
            log("words_error", session=self.sid, error=repr(e))
            return [], False, False
        if seen or took:
            self.words_row({"row": "seen", "line": msg["id"], "words": [s.id for s in seen + took],
                            "at": now_local()})
            log("words_seen", session=self.sid, line=msg["id"], words=len(seen + took), his=his, keyed=keyed)
        return seen, his, keyed

    def claim_matched(self, lines: list[dict[str, Any]], claimed: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """(w16) Lines his words to the app took (`lines`: the line itself; `claimed`: lines a label after them took):
        the other source's lines matched with them are his too. Returns `claimed` with those, so the record and the
        listener forget them as they forget the rest."""
        ids = [str(x["id"]) for x in [*lines, *claimed] if x.get("id") is not None]
        more = self.match.claim(ids)
        return claimed + [{"id": s.id, "at": s.at, "text": s.text} for s in more if s.id not in ids]

    async def take_claimed(self, claimed: list[dict[str, Any]]) -> None:
        """(w16) Lines a label claimed by any path (a line, the wait's timer, the stop, a typed key): with the other
        source's lines matched with them, out of the room's listener and the record, and any voice they named."""
        claimed = self.claim_matched([], claimed)
        self.forget(claimed)
        await self.withdraw_names([str(x["id"]) for x in claimed if x.get("id")])

    def across_pause(self, start: float, end: float) -> bool:
        """(w16) Whether a phone line's audio runs across a point where the session went off the record: heard
        across his pause, it is not taken (the phone's recognizer stops there; this holds if it did not)."""
        if self.off_spans is None:
            self.off_spans = record_clock(self.session)[0]
        rate = float(self.meta.get("sample_rate") or 16000)
        return any(start + PAUSE_EDGE_S < before / rate < end - PAUSE_EDGE_S for before, _ in self.off_spans)

    def keep_viewer_pauses(self) -> None:
        """(w16) The viewers' pauses in session.json, so a revived session still drops the phone's lines from them."""
        self.meta[VIEWER_PAUSES] = [[a, b] for a, b in self.viewer_pauses]
        with contextlib.suppress(OSError):
            self.session.write_meta()

    def in_viewer_pause(self, wall: float) -> bool:
        """(w16) Whether a time (wall seconds) fell in a pause a viewer made, widened by `VIEWER_EDGE_S`: the phone
        heard those words before it knew, and they leave its recording."""
        return any(a - VIEWER_EDGE_S <= wall <= (math.inf if b is None else b + VIEWER_EDGE_S)
                   for a, b in self.viewer_pauses)

    def said_off(self, words: fwords.Words) -> bool:
        """(w16, w15) Whether a phone line was said off the record, whatever the phone says. Its time is the earlier
        of its `said_at` and when it came (`came`; a held line is timed by its arrival, never its release), so a
        phone clock off by seconds or no `said_at` moves it only earlier. Said off: that time in a viewer's pause,
        widened, or *(w15)* in any of the session's pauses as the server took them (`ai_out` to the `ai_in` after it,
        his own included); come at all in a viewer's pause, widened, whatever its `said_at`; or, by its audio, heard
        across a point he went off. Events that cannot be read count it as said off: the record's lines decide."""
        came = words.came if words.came is not None else time.time()
        said = came if words.said is None else min(words.said, came)
        try:
            if self.out_walls is None:                    # each pause's `at`s; one whose end cannot be read stays open
                self.out_walls = [(a, None if s["to"] is None else _wall(s["to"]))
                                  for s in paused_spans(self.session.rows(EVENTS), 0)
                                  if (a := _wall(s["from"])) is not None]
            across = self.across_pause(words.start, words.end)   # reads the events too
        except (OSError, ValueError) as e:
            log("words_error", session=self.sid, error=repr(e))
            return True
        return (self.in_viewer_pause(said) or self.in_viewer_pause(came)
                or any(a <= said <= (math.inf if b is None else b + EVENT_AT_S) for a, b in self.out_walls) or across)

    async def phone_words(self, words: fwords.Words) -> None:
        """(w16) A line the phone's own recognizer finalized: decided at once, as a final line of Atlas's is, unless
        Atlas's line for the same words came first. A ref already taken is a resend and changes nothing. Off the
        record it waits for `ai_in`; stopping, or before a company session's consent, it is dropped."""
        words = replace(words, came=time.time())          # (w15) its arrival, whenever it is judged
        if words.ref is not None:
            if words.ref in self.words_refs:
                return
            self.words_refs.add(words.ref)
        if self.stopping or (self.realm == "company" and not self.consented):
            why = "off_record" if self.said_off(words) else "stopped" if self.stopping else "consent"
            self.words_row(self.words_entry(self.new_id("w"), words, why))
            return
        if self.ai_out:
            self.words_held.append(words)
            return
        await self.take_words(words)

    def words_entry(self, wid: str, words: fwords.Words, why: str | None, **more: Any) -> dict[str, Any]:
        """(w16) A line's row of words.jsonl. *(w15)* A row not taken has no `text` (dropped `off_record`, `stopped`
        or `consent`), but `atlas`, whose words Atlas's line holds on the record anyway: only that a line came, its
        times and why it was dropped. Nothing reads a dropped row's words."""
        said = None if words.said is None else \
            dt.datetime.fromtimestamp(words.said).astimezone().isoformat(timespec="milliseconds")
        row = {"row": "words", "id": wid, "ref": words.ref, "text": words.text, "audio_start": words.start,
               "audio_end": words.end, "said_at": said, "at": now_local(), "taken": why is None, "why": why, **more}
        if why not in (None, "atlas"):
            del row["text"]
        return row

    async def take_words(self, words: fwords.Words) -> None:
        """(w16) A phone line on the record: dropped when said off the record (`said_off`: a viewer's pause, *(w15)*
        any pause by the said clock, heard across one) or when Atlas's line for its words was decided; else the desk
        reads it (his words to the app, a wake word), the people file names in it, and the room's listener hears it.
        The transcript, the voices, the talks, the ledger, the energy and the afterglow take Atlas's line for it when
        that comes: the record is Atlas's."""
        if self.strikes and fstrike.within(self.strikes, words.start, words.end):
            log("strike_dropped", session=self.sid, source="phone", audio_start=words.start, audio_end=words.end)
            return                                        # (d3) from inside a span struck: never taken
        if (self.hub.strike and not self.ai_out and not self.stopping and not self.said_off(words)
                and (ask := fstrike.spoken(words.text)) is not None):
            await self.offer_strike(ask, words.start, words.end)   # (d3) his ask, heard by the phone first: an offer,
                                                          # and the words go on as any (only his tap strikes)
        wid = self.new_id("w")
        seen: list[fwords.Said] = []
        his, keyed = False, False
        why = "off_record" if self.said_off(words) else None
        if why is None:
            seen = self.match.seen(fwords.PHONE, words.start, words.end, words.text)
            seen += [s for s in self.match.his(fwords.PHONE, words.start, words.end) if s not in seen]
            his = self.match.mine(seen)                   # his words to the app already: no key acted on twice
            keyed = bool(seen) and not his and self.desk.holds_key(words.text)   # a key Atlas's line did not hold
            why = "atlas" if seen and not keyed else None
        if why != "off_record":                           # (d1) what the phone heard: Atlas's names waiting on it
            self.heard.add(words.start, words.end, words.text, words.came if words.came is not None else time.time())
            await self.settle_unheard()
        if why is not None:
            if seen:
                self.match.add(fwords.PHONE, wid, words.start, words.end, words.text, at=now_local(),
                               mine=his, inherited=True, seen=seen)   # his only by Atlas's lines: no chain (PW4b)
            self.words_row(self.words_entry(wid, words, why, lines=[s.id for s in seen]))
            log("words_dropped", session=self.sid, id=wid, why=why)
            return
        at, loop = now_local(), asyncio.get_running_loop()
        if keyed:                                         # Atlas's lines it carries again leave the desk (PW2b)
            self.desk.unhear({s.id for s in seen})
        actions, mine, claimed = self.desk.heard(words.text, wid, at, self.session_s(words.end), loop.time(),
                                                 words.end)
        self.match.add(fwords.PHONE, wid, words.start, words.end, words.text, at=at, mine=mine, seen=seen or None)
        claimed = self.claim_matched(([{"id": wid}] if mine else []), claimed)   # Atlas's lines matched: his too
        self.words_row(self.words_entry(wid, words, None, mine=mine))
        log("words_taken", session=self.sid, id=wid, mine=mine,
            behind_s=None if words.said is None else round(time.time() - words.said, 2))
        if mine:                                          # his before the desk acts, as in emit_line: what it asks
            self.not_room.add(wid)                        # (a direct question) never reads it back as the room's
            self.keep_left_out([wid])
        if not mine and not seen and (self.people is not None or self.ledger is not None):
            await self.show_people(words.text)
        if not mine and not seen:                         # (w22 T1) the room's cues, sooner than Atlas's line
            self.room_heard(words.text, words.end, fclock.now(), window=False)
        await self.desk_act(actions)
        self.forget(claimed)
        await self.withdraw_names([str(x["id"]) for x in claimed if x.get("id")])   # a matched line named a voice
        if not mine and not seen and self.listener is not None and not self.stopping:
            self.lis_q.put_nowait(("heard", {"text": words.text, "audio_start": words.start,
                                             "audio_end": words.end, "final": True}))
            self.room_fed[wid] = (words.start, words.text)  # (w12) a label after it may claim it
            while len(self.room_fed) > 100:
                del self.room_fed[next(iter(self.room_fed))]

    async def release_words(self) -> None:
        """(w16) Back on the record: the phone lines that came while off, in order. The phone hears nothing off the
        record, so these were said after his own tap back on (its audio still on its way); those said in a viewer's
        pause, *(w15)* or in any pause by the said clock (the server takes his tap back on behind the audio, so one
        said between it and the server's `ai_in` drops too: Atlas's line decides on it), or heard across the point he
        went off, are dropped (`take_words`)."""
        held, self.words_held = self.words_held, []
        for words in held:
            if self.ai_out or self.stopping:              # out again, or stopping, while they were taken
                self.words_held.append(words)
                continue
            await self.take_words(words)

    async def tell_voices(self, tid: str, line: Line, text: str) -> tuple[dict[str, str], list[str]]:
        """(w13) The `speaker` and `speaker_name` of the line about to go out as `tid` (none when its voice was not
        told), after the `speakers` events that correct earlier lines: voices found to be one, and a voice that says
        who it is. Returns them and each event in words for the listener. A failure here costs the line its speaker,
        never the line."""
        if line.get("voices_missed"):
            log("voices_missed", session=self.sid, line=tid, why=str(line["voices_missed"]))
        if line.get("speaker_own") is False:              # its voice was the neighbour's, or its sound did not vouch
            log("speaker_not_own", session=self.sid, line=tid)   # for an "I'm ...": the line can name no one
        try:
            before = dict(self.voices.names)
            changes = self.voices.same(line.get("same") or {}, line.get("same_names"))
            for gone, stays in self.voices.take_apart():  # both gave a name, and not the same one: not joined
                log("speakers_kept_apart", session=self.sid, was=gone, speaker=stays)
            who, named = self.voices.hear(tid, line.get("speaker"), line.get("speaker_name"), text,
                                          own=line.get("speaker_own") is not False)
        except Exception as e:
            log("speakers_error", session=self.sid, error=repr(e))
            return {}, []
        kept: list[dict[str, Any]] = []
        for detail in changes + named:
            try:
                await self.event("speakers", **detail)
                kept.append(detail)
            except Exception as e:    # the line keeps its speaker; every later event carries all the names again
                log("speakers_error", session=self.sid, error=repr(e))
                if detail.get("why") == fspeakers.INTRODUCED:  # a name stands only with its event: not given
                    voice = str(detail.get("speaker") or "")
                    who = self.voices.unsay(voice, before.get(voice) or str(line.get("speaker_name") or voice))
        return who, fspeakers.notes(kept, before)

    async def withdraw_names(self, ids: list[str]) -> list[str]:
        """(w13) Lines that were his words to the app (plain in their words, or claimed by a label after them) name no
        one: a name one of them gave its voice is taken back, as a `speakers` event (`why: "withdrawn"`), for every
        client and the files. Returns each in words for the listener."""
        told: list[str] = []
        for tid in ids:
            try:
                before = dict(self.voices.names)
                details = self.voices.withdraw(tid)
                for detail in details:
                    await self.event("speakers", **detail)
                told += fspeakers.notes(details, before)
                if details:
                    log("speakers_withdrawn", session=self.sid, line=tid)
            except Exception as e:
                log("speakers_error", session=self.sid, error=repr(e))
        return told

    def app_ids(self) -> frozenset[str]:
        """(w14) The ids of the lines, heard or typed, the desk took as his words to the app (a label after a line
        claims it): never in a Leave request."""
        recent = {str(x["id"]) for x in list(self.desk.history) if x.get("mine") and x.get("id") is not None}
        return frozenset((recent | self.not_room) - self.given_back)   # not_room: every one, past the desk's 60

    def file_line(self, msg: dict[str, Any], named: list[str]) -> None:
        """(w14) A final line of the room's, filed by when it was heard: the talk's content and namings, and a closed
        visit's record when it was heard in one (a talk's last words, or audio sent late after a dropout)."""
        if msg["id"] in self.not_room:                   # claimed by a label while it waited
            return
        if ftalks.untimed(msg):                           # a NaN time from the transcriber: no talk takes it
            self.talks_failed("talks_error", ValueError("untimed line"))
            return
        try:                                              # a line it cannot time costs the talks that line only
            when = ftalks.line_time(msg, self.capture) or fclock.now()
            if self.talks is not None:
                self.talks.heard(when, msg["audio_start"], msg["audio_end"], msg["text"], named, line_id=msg["id"])
        except Exception as e:
            self.talks_failed("talks_error", e)
            return
        if self.attendance is not None and msg["id"] not in self.not_room:
            try:
                self.attendance.heard_line(fattended.record_line(msg, self.sid, when), when.timestamp())
            except Exception as e:
                self.talks_failed("attended_error", e)

    def held_line_ids(self) -> list[str]:
        """(w14) The lines waiting for the capture clock to settle, in the order heard."""
        return [msg["id"] for msg, _ in self.capture_held]

    def settle_lines(self, force: bool = False) -> None:
        """(w14) The lines held while the capture clock watched, filed now that it has settled (or the session
        stops): each timed with what it now knows, in order."""
        if not self.capture_held or (not force and self.capture is not None and self.capture.unsettled()):
            return
        held, self.capture_held = self.capture_held, []
        for msg, named in held:
            self.file_line(msg, named)

    async def give_back(self, line_id: str | None) -> None:
        """(w14) A line a "My day." said alone took as his words that the read found were not his: the room's after
        all, late (its people's cards, the ledger, the room's listener)."""
        said = self.match.by_id.get(str(line_id)) if line_id else None
        if said is not None and said.source == fwords.PHONE:
            await self.give_back_words(said)              # (w16) a phone line: its words to the decide path
            return
        kept = self.withheld.pop(line_id, None) if line_id else None
        if kept is None or self.stopped:
            return
        if str(line_id) in self.reclaimed:                # (w14) his own claim took it while it was read: his
            log("my_day_kept_claimed", session=self.sid)
            return
        self.desk.give_back(str(line_id))                 # (w14) a label after it now claims it, and says so
        self.given_back.add(str(line_id))                 # (w14 Leave) the room's: a Leave request may read it
        back = [str(i) for i in self.meta.get(GIVEN_BACK) or []]
        if str(line_id) not in back:                      # (w14 Night) kept in session.json: the digest, the night
            self.meta[GIVEN_BACK] = back + [str(line_id)]   # cards and Leave read it as the room's once it has ended
            with contextlib.suppress(OSError):
                self.session.write_meta()
        msg, line = kept
        log("my_day_given_back", session=self.sid)
        tracker = self.glow_tracker
        if tracker is not None:                           # as emit_line: the afterglow first, then person cards
            try:
                tracker.heard(msg["audio_start"], msg["audio_end"], msg["text"], msg["emitted_at"],
                              asyncio.get_running_loop().time())
                tracker.lines.sort(key=lambda h: h.start)  # late, it keeps its place in the conversation
                self.glow_flush()
                self.glow_given_back(msg["id"])
            except Exception as e:                        # the afterglow never costs a transcript line
                log("afterglow_error", session=self.sid, error=repr(e))
        named = await self.show_people(msg["text"], (msg["audio_start"], msg["audio_end"])) if (
            self.people is not None or self.ledger is not None or self.notes is not None) else []
        self.not_room.discard(msg["id"])                  # (w14) the room's after all: the talks take it too
        self.glow_given_back(msg["id"])                   # (w14) out of the list, the afterglow on or off
        if line.get("speaker"):                           # (w13) under the voice and the name its line has by now
            voice = self.voices.lines.get(msg["id"], line["speaker"])
            line = line | {"speaker": voice, "speaker_name": self.voices.names.get(voice, line.get("speaker_name"))}
        if said is not None:                              # (w16) the phone's lines matched with it: the room's too
            self.match.unclaim(said.id)
            for link in said.links:
                self.match.unclaim(link)
        self.to_room(msg, line, named, decide=said is None or said.decided)   # (w16) once to the listener

    async def give_back_words(self, said: fwords.Said) -> None:
        """(w16) A phone line a "My day." said alone took that its read found was not his: its words go to the
        decide path after all (people's cards, the room's listener), and Atlas's lines matched with it, to the
        record."""
        if self.stopped or said.id in self.reclaimed:
            return
        self.desk.give_back(said.id)
        self.match.unclaim(said.id)
        self.not_room.discard(said.id)
        self.given_back.add(said.id)
        back = [str(i) for i in self.meta.get(GIVEN_BACK) or []]
        if said.id not in back:                           # kept in session.json, as an Atlas line's: a revive keeps it
            self.meta[GIVEN_BACK] = back + [said.id]
            with contextlib.suppress(OSError):
                self.session.write_meta()
        log("my_day_given_back", session=self.sid)
        if self.people is not None or self.ledger is not None:
            await self.show_people(said.text)
        if self.listener is not None and not self.stopping:
            self.lis_q.put_nowait(("heard", {"text": said.text, "audio_start": said.start, "audio_end": said.end,
                                             "final": True}))
            self.room_fed[said.id] = (said.start, said.text)
        for link in said.links:
            await self.give_back(link)

    def reclaim(self, ids: list[str]) -> None:
        """(w14) Lines his own claim took (a label after them, a feedback item's lines, a mark's line): his for good.
        Out of `given_back`, in memory and in session.json, and never given back after (`give_back`)."""
        ids = [str(i) for i in ids if i is not None]
        self.reclaimed.update(ids)
        self.given_back.difference_update(ids)
        back = [str(i) for i in self.meta.get(GIVEN_BACK) or []]
        if any(i in back for i in ids):
            self.meta[GIVEN_BACK] = [i for i in back if i not in ids]
            with contextlib.suppress(OSError):
                self.session.write_meta()

    def keep_left_out(self, ids: list[str]) -> None:
        """(w14, w12) Ids of lines W12's desk took as his to the app, by any path (his words alone, the words a key
        said alone waited for, a question said again, a label after them), kept in session.json's LEFT_OUT, the list
        W14 Afterglow keeps too (both writers idempotent): a revived session leaves them out with no re-reading."""
        kept = [str(i) for i in self.meta.get(LEFT_OUT) or []]
        if any(str(i) not in kept for i in ids):
            self.meta[LEFT_OUT] = kept + [str(i) for i in ids if str(i) not in kept]
            with contextlib.suppress(OSError):
                self.session.write_meta()

    # strike the last minute (d3) ------------------------------------------------------------------------------------

    async def strike_line(self, line: Line) -> bool:
        """(d3) A line from inside a span already struck (the transcriber's buffer held it) is dropped; a final line
        that asks an agent by name to strike (FAMILIAR_STRIKE on) puts up an offer, and goes on as any line: only his
        tap strikes, and the line goes with its span then. True when the line is done with."""
        start, end = float(line.get("audio_start", 0.0)), float(line.get("audio_end", 0.0))
        if self.strikes and fstrike.within(self.strikes, start, end):
            log("strike_dropped", session=self.sid, source="atlas", audio_start=start, audio_end=end)
            return True
        if not self.hub.strike or not line.get("final", True) or self.ai_out or self.stopping:
            return False
        ask = fstrike.spoken(str(line.get("text", "")))
        if ask is not None:
            await self.offer_strike(ask, start, end)
        return False

    def struck_reply(self, reply: Reply) -> bool:
        """(d3) Whether a listener reply read a span struck after it began: its request was under way at a strike, or
        its look read up to a second inside a span struck."""
        if not self.strikes:
            return False
        if reply.key is not None and reply.key in self.struck_keys:
            return True
        return self.read_struck(reply.decision)

    def read_struck(self, look: dict[str, Any] | None) -> bool:
        """(d3) Whether a look's audio ends inside a span struck (`audio_end`): it read a line of it."""
        try:
            ae = float((look or {}).get("audio_end"))
        except (TypeError, ValueError):
            return False
        return any(s < ae <= e for s, e in self.strikes)

    def strike_mark(self) -> tuple[int, dt.datetime]:
        """(d3) What a request notes as it begins: how many strikes there have been, and when it began."""
        return len(self.strike_walls), dt.datetime.now().astimezone()

    def struck_after(self, mark: tuple[int, dt.datetime] | None) -> bool:
        """(d3; Merge's verifier, train 91, items 6, 9, 12) Whether a strike since `mark` may have struck what its
        request read: one whose span's first audio came before the request began (every line of a span came after
        its first audio). Such a result is from before the strike and is written nowhere: not its card, its words or
        its searches; its numbers and spend stay. No mark (a request from before a restart): none."""
        if mark is None:
            return False
        n, began = mark
        return any(since <= began for since in self.strike_walls[n:])

    def strike_clock(self, audio: float) -> str:
        """(d3) A place in the session's audio as his local clock time ("1:13:58 PM")."""
        t = dt.datetime.fromisoformat(self.said_at(self.session_s(audio)))
        return t.strftime("%I:%M:%S %p").lstrip("0")

    async def offer_strike(self, ask: fstrike.Ask, back_from: float | None, ask_end: float | None,
                           ref: str | None = None, conn: Conn | None = None, until: float | None = None) -> None:
        """(d3; the Captain, Sun Dec 6, 1:26 AM) His ask, spoken or typed, never strikes by itself. Its span is fixed
        now: `ask.taken` seconds of stored audio back from `back_from` (a spoken ask's start; a typed one's, the place
        the phone gave, else the audio stored as it came), through the audio stored now; *(5a; the stack verifier)* a
        spoken ask's span ends with the ask (`ask_end`), so nothing said after it is in it, however far Atlas's
        transcription lags; *(5b)* a typed ask with its place ends there (`until`): the minute is the one before he
        typed, however much audio the server held when it came. *(N2)* A spoken ask the phone heard more than
        `strike.AHEAD_S` past the audio stored (an upload backlog) offers nothing: its minute is not here yet, and
        Atlas's line for it offers once its audio has come. One notice names it (`strike.offer`: "Strike 1:13:58 to
        1:15:01 PM? Nothing goes until you tap STRIKE. ...") and carries the offer, `strike` {id, from, to}, which the
        phone shows as a STRIKE key; only his tap strikes (`take_strike`), within `strike.OFFER_S`. A spoken ask the
        phone and Atlas both heard offers once; a typed ask sent again (`ref`) is answered with its notice, and a typed
        ask is always answered (never taken for a spoken one)."""
        if ref is not None and ref in self.strike_refs:
            if conn is not None and ref in self.settled_by_ref:
                await conn.send(self.settled_by_ref[ref])
            return
        now = asyncio.get_running_loop().time()
        self.strike_offers = {k: o for k, o in self.strike_offers.items() if o["until"] > now}
        if ref is None and back_from is not None and any(o["asked"][0] - 1.0 <= back_from <= o["asked"][1] + 1.0
                                                         for o in self.strike_offers.values() if o["ref"] is None):
            return                                        # the same ask, heard by the other side
        rate = float(self.meta.get("sample_rate") or 16000)
        if ref is None and until is None and ask_end is not None:
            until = ask_end                               # (5a; the stack verifier) a spoken ask's minute ends with it
        async with self.lock:
            stored = self.next_sample / rate
            if ref is None and ask_end is not None and ask_end > stored + fstrike.AHEAD_S:
                # (d3; the stack verifier, N2) heard on the phone well ahead of its audio (an upload backlog): its
                # minute is not stored yet. Atlas's line for it offers when the audio has come.
                log("strike_offer_waits", session=self.sid, audio_end=round(ask_end, 3), stored=round(stored, 3))
                return
            back = stored if back_from is None else min(back_from, stored)
            start, end = fstrike.span(self.session.rows(TRANSCRIPT), back,
                                      stored if until is None else min(until, stored), ask.taken)
        offer = {"id": f"k{secrets.token_hex(4)}", "from": round(start, 3), "to": round(end, 3)}
        self.strike_offers[offer["id"]] = {
            **offer, "ask": ask, "ref": ref, "until": now + fstrike.OFFER_S,
            "asked": (back, stored if ask_end is None else ask_end),
            "peer": self.producer_peer, "made": dt.datetime.now().astimezone()}
        if ref is not None:
            self.strike_refs.add(ref)
        log("strike_offer", session=self.sid, source=ask.source, audio_start=offer["from"], audio_end=offer["to"])
        await self.show(NOTICE, fstrike.offer(start, end, self.strike_clock, ask.seconds), strike=offer,
                        **(ref_fields([ref]) if ref is not None else {}))

    async def take_strike(self, conn: Conn, oid: str) -> None:
        """(d3) His tap on STRIKE: the offer's span, as fixed when he asked, is struck (`strike`). A second tap strikes
        nothing more; an offer lapsed (or made before a restart) strikes nothing, and a notice says to ask again.
        *(Astra on 9ea22921, item 1)* Only the device the offer was made to strikes with it (the address of the phone
        that held the session then, `producer_peer`): another device that watched it come and resumed the session is
        refused, and the offer stands for his phone."""
        if oid in self.strikes_taken:
            return
        held = self.strike_offers.get(oid)
        if held is not None and (held.get("peer") is None or getattr(conn, "peer", None) != held["peer"]):
            log("strike_refused", session=self.sid, why="another device")
            if conn is not None:
                await conn.send(error(BAD_MESSAGE, "that offer was made to another device: only its STRIKE strikes"))
            return
        offer = self.strike_offers.pop(oid, None)
        if offer is None or offer["until"] <= asyncio.get_running_loop().time():
            log("strike_lapsed", session=self.sid)
            await self.show(NOTICE, "Nothing was struck: that offer has lapsed. Ask again.")
            return
        self.strikes_taken[oid] = offer
        await self.strike(offer["ask"], offer["from"], offer["to"], ref=offer["ref"], made=offer["made"])

    async def strike(self, ask: fstrike.Ask, start: float, end: float, ref: str | None = None,
                     made: dt.datetime | None = None) -> None:
        """(d3) A span struck at his tap (`take_strike`): out of the session's files (`strike.strike_folder`), out of
        all the server holds that could reach a model or a phone again, out of the phone's own copy (a `strike` event
        it acts on) and, by a copy at once, out of the live copy on Vela. Then one notice says what was struck. Files,
        memory and the event under the publishing lock: nothing goes out between.

        *(Astra on 9ea22921, item 11)* What it takes is read first, changing nothing (`strike.plan_strike`), and kept in
        session.json with the span (ids and times, never words) and the ids it removes, before any file is touched; a
        failure there strikes nothing and says so. Then the event, then the files (`finish_strikes`): a file that cannot
        be written leaves the strike kept as not yet written, tried again every `strike.RETRY_S` (`strike_retry`), at
        the stop, and before a session revived after a crash is read (`Hub.revive`), and his notice says so; it is never
        undone, and never needs his tap again."""
        rate = float(self.meta.get("sample_rate") or 16000)
        async with self.lock:
            stored = self.next_sample / rate
            rows = self.session.rows(TRANSCRIPT)
            since = fstrike.began(self.arrivals, start, rate, stored, rows)
            until = fstrike.ended(self.arrivals, end, rate, stored)   # his typed lines after the span stay (Astra, 4)
            if made is not None:                          # (Astra on 9ea22921, item 2) and those after the offer: with
                until = min(until, made)                  # no audio since (paused), `ended` is the tap
            taken = dt.datetime.now().astimezone()
            try:
                plan: fstrike.Struck | None = fstrike.plan_strike(self.session.path, start, end, since, int(rate),
                                                                  until=until)
            except OSError as e:
                log("strike_error", session=self.sid, step="read", error=repr(e))
                plan = None
            entry: dict[str, Any] = {"from": round(start, 3), "to": round(end, 3), "at": now_local(),
                                     "source": ask.source, "asked_s": ask.seconds, "ref": ref}
            if plan is not None:
                kept = {k: self.meta.get(k) for k in (fstrike.STRIKES, fstrike.STRUCK_ROWS, "notices_owed")}
                counts = dict(self.meta.get(fstrike.STRUCK_ROWS) or {})
                for k, n in plan.ids.items():             # so a restarted server never reuses an id, finished or not
                    counts[k] = int(counts.get(k) or 0) + n
                entry[fstrike.PENDING] = fstrike.pending(plan, since, until, taken, stored)
                self.meta[fstrike.STRUCK_ROWS] = counts
                self.meta[fstrike.STRIKES] = [*(self.meta.get(fstrike.STRIKES) or []), entry]
                owed = self.meta.get("notices_owed")      # (Astra on 1a756d96, item 2) a notice owed at his return
                if owed and plan.refs:                    # that quotes a line he typed in it: in the same write
                    left = [o for o in owed if set(refs_of(o)).isdisjoint(plan.refs)]
                    if left:
                        self.meta["notices_owed"] = left
                    else:
                        self.meta.pop("notices_owed")
                try:
                    self.session.write_meta()
                except OSError as e:
                    log("strike_error", session=self.sid, step="meta", error=repr(e))
                    for k, v in kept.items():             # nothing touched: as before it
                        if v is None:
                            self.meta.pop(k, None)
                        else:
                            self.meta[k] = v
                    plan = None
            if plan is not None:
                self.unreached = []                       # (Astra on 1a756d96, item 9) named in the notice
                self.strikes.append((start, end))
                self.strike_walls.append(since)           # what a request under way read may hold it
                told = self.record(fstrike.EVENT, **{"from": round(start, 3), "to": round(end, 3)},
                                   lines=plan.lines, words=plan.words, cards=plan.cards, refs=plan.refs,
                                   mores=plan.mores, notes=self.typed_notes(plan))   # (Astra on 1a756d96, item 6)
                written = finish_strikes(self.session)
                self.strike_memory(plan, since, until)   # (item 4) a guest's turns after the span stay
                await self.published(told)
        if plan is None:
            await self.show(NOTICE, "Nothing was struck: the session's files could not be written.")
            return
        done = fstrike.PENDING not in entry
        applied = next((s for e, s in written if e is entry), None)
        kept = bool(applied is not None and applied.files.get(fafterglow.KEPT))   # (Astra on f5fcb1bc, item 7)
        log("strike", session=self.sid, source=ask.source, audio_start=round(start, 3), audio_end=round(end, 3),
            lines=len(plan.lines), words=len(plan.words), cards=len(plan.cards), says=len(plan.says),
            audio_s=round(applied.audio_s, 3) if applied is not None else None,
            files=applied.files if applied is not None else None, written=done)
        if not done:
            await self.show(NOTICE, self.strike_told(plan, ask, kept) + " " + fstrike.UNWRITTEN)
            if self.retrying is None or self.retrying.done():
                self.retrying = asyncio.get_running_loop().create_task(self.strike_retry())
                self.tasks.append(self.retrying)
            return
        await self.show(NOTICE, self.strike_told(plan, ask, kept))
        if self.hub.archive is not None:                  # the live copy on Vela: every file rewritten over the old
            self.hub.archive.ship(self.session.path, self.sid, "struck")

    def strike_missed(self, step: str, e: BaseException) -> None:
        """(d3; Astra on 1a756d96, item 9) A step of a strike that could not change its copy: logged, and named in the
        strike's done-notice (`strike.UNREACHED`), never said to be struck."""
        log("strike_error", session=self.sid, step=step, error=repr(e))
        name = fstrike.UNREACHED_NAMES.get(step)
        if name is not None and self.unreached is not None and name not in self.unreached:
            self.unreached.append(name)

    def strike_told(self, plan: fstrike.Struck, ask: fstrike.Ask, kept: bool = False) -> str:
        """(d3; Astra on 1a756d96, items 9 and 13) The done-notice: what was struck, what a step could not reach,
        and, with the live copy on, the realm's copies on Vela the strike changed, which take it at the nightly copy
        (`familiar archive --due`; the session's own copy is sent at once)."""
        unreached, self.unreached = self.unreached or [], None
        archived: list[str] = []
        if self.hub.archive is not None:
            files = plan.files
            if files.get(fnotes.FILE):
                archived.append("your notes")
            if files.get(fattended.FOLDER):
                archived.append("your attended talks and their pages")
            if files.get("digests"):
                archived.append("the day's digest")
            if kept:                                      # (Astra on f5fcb1bc, item 7) the day folder's kept.jsonl
                archived.append(fstrike.KEPT_NAME)
        return fstrike.told(fstrike.answer(plan, self.strike_clock, ask.seconds), unreached, archived)

    async def strike_retry(self) -> None:
        """(d3; Astra on 9ea22921, item 11) The strikes session.json keeps as not yet written, written as soon as the
        disk allows: tried every `strike.RETRY_S` under the publishing lock while the session is open (the stop tries
        once more); each one written is told in a notice, and the live copy on Vela is sent again."""
        while True:
            await asyncio.sleep(fstrike.RETRY_S)
            async with self.lock:
                written = finish_strikes(self.session)
                left = any(fstrike.PENDING in e for e in self.meta.get(fstrike.STRIKES) or [] if isinstance(e, dict))
            for _, s in written:
                log("strike_written", session=self.sid, audio_start=round(s.start, 3), audio_end=round(s.end, 3),
                    files=s.files)
                text = fstrike.WRITTEN.format(start=self.strike_clock(s.start), end=self.strike_clock(s.end))
                if s.files.get(fafterglow.KEPT) and self.hub.archive is not None:   # (Astra on f5fcb1bc, item 7)
                    text = fstrike.told(text, [], [fstrike.KEPT_NAME])
                await self.show(NOTICE, text)
            if written and self.hub.archive is not None:
                self.hub.archive.ship(self.session.path, self.sid, "struck")
            if not left:
                return

    def strike_memory(self, s: fstrike.Struck, since: dt.datetime, until: dt.datetime | None = None) -> None:
        """(d3) A strike, out of what the server holds: the listener (its conversation begun anew), the afterglow,
        the talks and records, the energy, the ledger, the desk's lines, the messages a phone or a viewer is sent
        again, MORE answers, open proposals and the settled refs; and from now on no card struck is shown, answered
        or told. *(Astra on 9ea22921, item 4)* `until`: when audio past the span's end came (`strike.ended`), for a
        guest's turns after the span, which stay; None, not known: every turn since `since` goes. *(Astra on
        1a756d96, item 2)* His lines typed in it wait nowhere: the listener and its worker are told what it took by id
        (`held_struck`), what his words to the app left waiting off the record goes (`strike_held`), and the refs it
        took are owed nothing."""
        ids, cards, says = set(s.lines), set(s.cards), set(s.says)
        self.strike_records(s)                            # before `forget`: a page is checked against the records' copy
        self.strike_notes(s)                              # (Astra on 9ea22921, item 8) a note typed in the span
        self.strike_day(s, since)                         # (item 9) the day's digest, which may have read it
        self.forget([{"id": str(r.get("id")), "at": r.get("emitted_at"), "text": r.get("text")} for r in s.gone
                     if r.get("id") is not None])         # (w12) the afterglow, talks, records, energy: as a claim
        self.strike_glow(s, since)                        # (the stack's verifier, N3b) closed, waiting to be written
        self.converse.struck(since, until)                # (N3c; Astra on 9ea22921, item 4) a guest's conversation
        for lines in self.match.lines.values():           # the phone's words ahead of Atlas's lines (`lines_near`)
            for said in [x for x in lines if x.id in s.words or x.id in ids or s.start < x.end and x.start < s.end]:
                lines.remove(said)
                self.match.by_id.pop(said.id, None)

        def struck(m: dict[str, Any]) -> bool:
            kind, mid = m.get("type"), str(m.get("id"))
            if kind == "transcript":
                return mid in ids or fstrike.overlaps(m, s.start, s.end)
            if kind == "card":
                return mid in cards
            if kind == "event":
                return m.get("kind") == "say" and mid in says
            if kind == LISTENER:
                return str(m.get("card_id")) in cards
            if kind in ("proposal", "speak"):
                t = fstrike.wall(m.get("emitted_at") or m.get("at"))
                return t is not None and t >= since
            return False
        self.history = [m for m in self.history if not struck(m)]
        for i in ids | cards | says:
            self.emitted.pop(i, None)
        for cid in cards:
            self.held_cards.pop(cid, None)
            self.held_sent.discard(cid)
            self.more_answers.pop(cid, None)
            self.reactable.discard(cid)
            self.glows.pop(cid, None)                     # an afterglow card struck: kept or rated no more
            self.glow_kept.pop(cid, None)
        self.more_answers = {k: v for k, v in self.more_answers.items()
                             if (t := fstrike.wall(v.get("emitted_at"))) is None or t < since}
        last = self.listener_last                         # (N6) the newest `done`, sent to every client that attaches:
        if last is not None and ((t := fstrike.wall(last.get("at"))) is None or t >= since):   # no web search kept
            self.listener_last = {**last, "calls": [fstrike.no_queries(c) if isinstance(c, dict) else c
                                                    for c in last.get("calls") or []]}
        self.struck_cards |= cards
        self.struck_ids |= ids | cards | says
        self.struck_keys |= set(self.listening)
        self.unquoted |= cards
        props = [p for p, m in self.proposals.items() if (t := fstrike.wall(m.get("emitted_at"))) and t >= since]
        for pid in props:
            self.claim_proposal(pid)
            self.struck_ids.add(pid)
        if self.listener is not None:                     # (Astra on 1a756d96, item 2) with what it took by id: his
            gone = frozenset(ids | cards | says | set(props))   # lines typed in it, and what a reaction may quote
            self.lis_q.put_nowait(("strike", (s.start, s.end, gone)))
        self.strike_held(s)
        for i in ids:
            self.room_fed.pop(i, None)
            self.withheld.pop(i, None)
            self.named_fed.pop(i, None)
        self.desk.unhear(ids | says)
        for ref in [r for r, m in self.settled_by_ref.items() if str(m.get("id")) in cards] + s.refs:
            self.settled_by_ref.pop(ref, None)
            self.says_by_ref.pop(ref, None)
        self.struck_refs |= set(s.refs)                   # (Astra on f5fcb1bc, item 3) a resend of one is taken nowhere
        refs = set(s.refs)                                # (Astra on 1a756d96, item 2) owed nothing any longer: a later
        for key, owed in list(self.typed_refs.items()):   # line of the same words never takes their place
            left = [r for r in owed if not refs.intersection(r)]
            if left:
                self.typed_refs[key] = left
            else:
                del self.typed_refs[key]
        if self.ledger is not None:
            try:
                self.ledger.strike(ids)
            except Exception as e:                        # never the strike's end
                self.strike_missed("ledger", e)
        if self.room is not None:                         # (w22 T1) the room's lines its reads read: (end, text)
            took = {(round(float(r.get("audio_end") or 0.0), 3), str(r.get("text") or "").strip()) for r in s.gone}
            kept = [(e, t) for e, t in self.room.lines      # (Astra on 1a756d96, item 4) and a line the strike took
                    if not s.start < float(e) <= s.end and (round(float(e), 3), t) not in took]   # past the end
            self.room.lines.clear()
            self.room.lines.extend(kept)

    def strike_glow(self, s: fstrike.Struck, since: dt.datetime) -> None:
        """(d3; the stack's verifier, N3b) The afterglow's conversations closed and waiting to be written lose the
        lines whose audio reaches into the span, and the people whose cards were shown since it began (the strike takes
        those cards; a name heard in the span was carded then); one left with no lines, or now under the ceiling's
        floor (`short`), is dropped (`afterglow_skipped`, reason `struck`, no words). The conversation under way loses
        those people too (its lines went with `forget`). One being written is checked as it lands (`afterglow`)."""
        def kept(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [p for p in people if (t := fstrike.wall(p.get("at"))) is None or t < since]
        if self.glow_tracker is not None:
            self.glow_tracker.people = {p["slug"]: p for p in kept(list(self.glow_tracker.people.values()))}
        queue: list[tuple[fafterglow.Conversation, int]] = []
        for conv, gen in self.glow_queue:
            lines = [h for h in conv.lines if not fstrike.within([(s.start, s.end)], h.start, h.end)]
            people = kept(conv.people)
            if len(lines) == len(conv.lines) and len(people) == len(conv.people):
                queue.append((conv, gen))
                continue
            left = fafterglow.Conversation(lines, people, conv.boundary)
            if lines and (self.glow is None or left.short(self.glow.s) is None):
                queue.append((left, gen))
                continue
            log("afterglow_skipped", session=self.sid, reason="struck", boundary=conv.boundary,
                span_s=round(conv.span, 1), words=conv.words, struck_lines=len(conv.lines) - len(lines))
        self.glow_queue = queue

    def glow_struck(self, conv: fafterglow.Conversation) -> bool:
        """(d3) Whether a span struck reaches into a conversation's lines: never with nothing struck."""
        return bool(self.strikes) and any(fstrike.within(self.strikes, h.start, h.end) for h in conv.lines)

    def strike_records(self, s: fstrike.Struck) -> None:
        """(d3; Merge's verifier, train 91, items 7 and 8) The struck lines and talk cards out of every attended record
        this session has a visit in (`Attendance.strike`: the open visit's too, and its talk cards) and out of what the
        talks tell the next card's writer is already on his phone; then a page made from a record changed whose
        source holds any of them is taken down (`pages.strike_page`), on a thread, never under the strike's lock (its
        host call). A failure is logged, never raised into the strike."""
        if s.cards and self.talks is not None:
            try:
                self.talks.strike_cards(s.cards)
            except Exception as e:
                self.strike_missed("talks", e)
        if self.attendance is None or not (s.lines or s.cards):
            return
        try:
            fpages.struck_records(self.attendance.record_ids())   # before the writes: a make reading one then
            hit = self.attendance.strike(s.lines, s.cards)        # checks it again (`pages.make`)
        except Exception as e:
            self.strike_missed("attended", e)
            return
        if hit:
            s.tally(fattended.FOLDER, len(hit))
            for rid, lines, cards in hit:                 # (Astra on 8d99d6f8, item 3) owed on disk before the step:
                try:                                      # a stop while it waits leaves it to the next start
                    fpages.strike_owed(rid, lines, cards, self.attendance.home)
                except (OSError, ValueError) as e:
                    log("strike_error", session=self.sid, step="page_owed", record=rid, error=repr(e))
            self.hub.spawn(self.strike_pages(hit, self.attendance.home))

    def typed_notes(self, s: fstrike.Struck) -> list[str]:
        """(d3; Astra on 1a756d96, item 6) The ids of the notes he typed in CHAT as lines the strike takes, which
        `strike_notes` takes out of notes.jsonl next: the event names them (`notes`), and the phone drops its copies
        (its notes cache). Read only; a store that cannot be read names none, and is logged."""
        if not s.says:
            return []
        try:
            return fnotes.store(self.realm).typed(self.sid, s.says)
        except (OSError, ValueError) as e:
            self.strike_missed("notes_read", e)
            return []

    def strike_notes(self, s: fstrike.Struck) -> None:
        """(d3; Astra on 9ea22921, item 8) A note he typed in CHAT as a line the strike took (its `say`): out of the
        realm's notes.jsonl, which every later request's notes block and every card reads (`notes.Store.strike`), and
        out of what waits off the record to answer it (`app_held`: its cards, with his words for a pick). A note from
        the NOTE key was no line of the session and stays. A failure is logged, never raised into the strike."""
        if not s.says:
            return
        says = set(s.says)
        self.app_held = [a for a in self.app_held if not (isinstance(a, TypedNote) and a.id in says)]
        try:
            s.tally(fnotes.FILE, fnotes.store(self.realm).strike(self.sid, says))
        except (OSError, ValueError) as e:
            self.strike_missed("notes", e)

    def strike_held(self, s: fstrike.Struck) -> None:
        """(d3; Astra on 1a756d96, item 2) What his words to the app asked for off the record and waits for his return
        (`app_held`), of a span struck: an app question, his day, a direct question, a moment marked or a key said
        alone whose line the strike took goes (each would quote it, or ask a model with it); a feedback item keeps the
        lines it came from and the lines before it that stand, as the strike leaves one in feedback.jsonl, and goes
        when none of its own is left. A note typed in CHAT goes by `strike_notes`; a HIGHLIGHT press made off the
        record holds no words and stays."""
        gone = set(s.lines) | set(s.says)
        if not gone or not self.app_held:
            return

        def stand(rows: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
            return tuple(x for x in rows if not (isinstance(x, dict) and str(x.get("id")) in gone))
        kept: list[Any] = []
        for a in self.app_held:
            if isinstance(a, fhelp.Note):
                own = {str(x.get("id")) for x in a.lines if isinstance(x, dict) and x.get("id") is not None}
                if own and own <= gone:
                    continue
                a = replace(a, lines=stand(a.lines), before=stand(a.before))
            elif isinstance(a, fhelp.Mark):
                if str(a.line.get("id")) in gone:
                    continue
            elif isinstance(a, fhelp.Alone):
                if a.id in gone:
                    continue
            elif not gone.isdisjoint(str(i) for i in getattr(a, "ids", ()) or ()):   # an Ask, Day, Direct, HeldDay
                continue
            kept.append(a)
        if len(kept) < len(self.app_held):
            log("strike_held", session=self.sid, dropped=len(self.app_held) - len(kept))
        self.app_held = kept

    def strike_day(self, s: fstrike.Struck, since: dt.datetime) -> None:
        """(d3; Astra on 9ea22921, item 9) The realm's digest of this session's day (`<realm>/digests/<day>.md`, made
        by `familiar digest`), written since the span began: written over with a line saying it was struck, to be
        made again (`digest.strike_day`); one being written now is not kept (`digest.digest_realm` finds the strike in
        session.json, written before this). A failure is logged, never raised into the strike."""
        folder = self.session.path
        if folder.parent.parent.name != "sessions":       # a folder outside the store's layout has no day's digest
            return
        try:
            if fdigest.strike_day(folder.parents[2], folder.parent.name, since):
                s.tally("digests", 1)
        except OSError as e:
            self.strike_missed("day_digest", e)

    async def strike_pages(self, hit: list[tuple[str, list[dict[str, Any]], list[dict[str, Any]]]],
                           home: Path | None) -> None:
        """(d3) The pages of the records a strike changed, each on a thread (`pages.strike_page`)."""
        for rid, lines, cards in hit:
            try:
                state = await fpages.in_thread(fpages.strike_page, rid, lines, cards, home)
            except Exception as e:
                log("strike_error", session=self.sid, step="page", record=rid, error=repr(e))
                await self.show(NOTICE, fstrike.PAGE_LEFT)   # (Astra on 1a756d96, item 9) after the done-notice
                continue
            if state is not None:
                log("strike_page", session=self.sid, record=rid, host_left=bool(state.get("host_left")))
                if state.get("host_left"):
                    await self.show(NOTICE, fstrike.PAGE_LEFT)

    def forget(self, claimed: list[dict[str, Any]]) -> None:
        """(w12) Lines a label claimed after they went to the room's listener ("How do I end?" then "App question."):
        out of every later request of the room's (the one already made with it, if any, cannot be unmade)."""
        if claimed and self.glow_tracker is not None:     # (w14) out of the afterglow's conversation under way
            self.glow_left_out(claimed)
        lines = [self.room_fed[x["id"]] for x in claimed if x.get("id") in self.room_fed]
        if lines and self.listener is not None and not self.stopping:
            self.lis_q.put_nowait(("forget", lines))
        ids = [str(x["id"]) for x in claimed if x.get("id")]   # (w14) nor a talk's: out of its content, names, records
        if ids:
            self.not_room.update(ids)
            self.reclaim(ids)                             # (w14) a line given back, claimed by a label: his again
            self.keep_left_out(ids)
            try:
                if self.talks is not None:
                    self.talks.forget(ids)
                if self.attendance is not None:
                    self.attendance.forget(ids)
            except Exception as e:
                self.talks_failed("talks_error", e)
        if claimed and self.meter is not None:            # (w14) and out of every later energy window
            self.meter.forget([str(x["id"]) for x in claimed if x.get("id")])

    def session_s(self, audio: float) -> float:
        """(w12) A place in the stored audio as seconds on the session's clock: plus the seconds off the record
        before it (a line heard is transcribed from stored audio only)."""
        if self.off_spans is None:
            self.off_spans = record_clock(self.session)[0]
        rate = float(self.meta.get("sample_rate") or 16000)
        return audio + sum(out for before, out in self.off_spans if before <= audio * rate + 1)

    def heard_to(self) -> float:
        """(w12) The audio transcribed so far (the end of the last audio the transcriber returned from; with none, the
        audio stored), on the session's clock: a wait for his words ends only once its audio is past it."""
        samples = self.fed_to if self.stt is not None else self.next_sample
        return self.session_s(samples / float(self.meta.get("sample_rate") or 16000))

    def said(self) -> float:
        """(w12) Now, in seconds on the session's clock (a typed line's `said`): since the session started."""
        return dt.datetime.now().timestamp() - (_wall(self.meta.get("started_at")) or dt.datetime.now().timestamp())

    def said_at(self, said: float) -> str:
        """(w12) A time on the session's clock as local ISO 8601: when a mark was said."""
        start = _wall(self.meta.get("started_at"))
        if start is None:
            return now_local()
        return dt.datetime.fromtimestamp(start + said).astimezone().isoformat(timespec="milliseconds")

    async def show_people(self, text: str, span: tuple[float, float] | None = None) -> list[str]:
        """A final line that names someone in the people file: that person's card, with no model request, in every
        mode (PROTOCOL.md, w4): an introduced card once per session, a mentioned one (a repeat introduction
        included) when no card of that person went out in the last 10 minutes ((d1) an hour, `Recall.window`). (w14)
        An agent's card once per session; no agent is read on the words of a stranger met. (w14) Returns the slugs
        of everyone the line named, carded or not. (T5) The cards are read with `cards=True` (a first name alone that
        an attendee shares cards no one); the slugs returned, which the talks count, are read as before (`Please
        welcome Talia.` in Talia Quinterra's slot still names him). (d1) Each place a name was heard cards at most one
        person (`card_place`). `span`: the audio of an Atlas line (None for the phone's own words): its names card only
        as the phone heard them too (`vouched`)."""
        try:
            apart = self.ledger.weekend.spans(text) if self.ledger is not None else set()
            named = self.people.named_as(text, apart) if self.people is not None else []
            places = self.people.named_places(text, apart, cards=True) if self.people is not None else []
        except Exception as e:
            log("people_error", session=self.sid, error=repr(e))
            return []
        now = dt.datetime.now().timestamp()
        before = dict(self.named_at)                      # (d1) who was named before this line: a tie's choice
        for person, _, _ in named:                        # (w21) who was named, for the notes in the agents' turns
            if person.get("slug"):
                self.named_at[str(person["slug"])] = now
        if span is not None and places:
            places = self.vouched(span, places, before)
        for place in places:
            await self.card_place(place, before)
        await self.show_met(text)
        await self.show_noted(text)                       # (w21) someone only noted, by their whole name
        return [str(person.get("slug") or "") for person, _, _ in named]

    def vouched(self, span: tuple[float, float], places: list[Any], before: dict[str, float]) -> list[Any]:
        """(d1) The places of an Atlas line whose names the phone heard too (the Captain, Dec 5: Whisper's names prompt
        echoed into six of day one's fifteen person cards). While the phone's words cannot judge these seconds
        (`Heard.judges`: an older app, FAMILIAR_PHONE_WORDS off, its words for them let go), every place, as before.
        Otherwise a place cards now when the phone's words for the same seconds hold one of its forms
        (`people.forms`, `Heard.holds`); is dropped, logged `person_unheard`, when they do not and the phone has sent
        its words past those seconds; and else waits for the phone's next lines (`settle_unheard`, at most
        `words.WAIT_S`)."""
        start, end = span
        try:
            if not self.heard.judges(start, time.time()):
                return places
            now_places, waiting = [], []
            for place in places:
                if self.heard.holds(start, end, place_forms(place)):
                    now_places.append(place)
                elif self.heard.caught(end):
                    log("person_unheard", session=self.sid, audio_start=start, audio_end=end, people=len(place))
                else:
                    waiting.append(place)
        except Exception as e:  # noqa: BLE001 - a failure here cards as before d1
            log("words_error", session=self.sid, error=repr(e))
            return places
        if waiting:
            self.unheard.append((start, end, waiting, before, time.time()))
            log("person_waits", session=self.sid, audio_start=start, audio_end=end, places=len(waiting))
            self.settle_later()
        return now_places

    async def settle_unheard(self) -> None:
        """(d1) A phone line came, or a wait ran out (`settle_later`): each place of an Atlas line waiting for the
        phone's words cards when they now hold it, and is dropped (`person_unheard`) once the phone has sent its words
        past its seconds without it. One whose wait of `words.WAIT_S` is over with the phone's words never reaching its
        seconds (a phone whose words stalled), or whose seconds they can no longer judge (`Heard.judges`), cards as
        before d1 (logged `person_wait_over` for the first)."""
        if not self.unheard:
            return
        waiting, self.unheard = self.unheard, []
        now = time.time()
        for start, end, places, before, since in waiting:
            rest = []
            judged = self.heard.judges(start, now)
            for place in places:
                if not judged or self.heard.holds(start, end, place_forms(place)):
                    await self.card_place(place, before)
                elif self.heard.caught(end):
                    log("person_unheard", session=self.sid, audio_start=start, audio_end=end, people=len(place))
                elif now - since > fwords.WAIT_S:
                    log("person_wait_over", session=self.sid, audio_start=start, audio_end=end, people=len(place))
                    await self.card_place(place, before)
                else:
                    rest.append(place)
            if rest:
                self.unheard.append((start, end, rest, before, since))
        self.settle_later()

    def settle_later(self) -> None:
        """(d1) One timer for the names waiting on the phone's words: it settles them (`settle_unheard`) as the oldest
        wait runs out, so a phone whose words stalled holds no card past `words.WAIT_S`."""
        if self.settle_timer is not None or not self.unheard:
            return
        due = min(since for *_, since in self.unheard) + fwords.WAIT_S - time.time()
        self.settle_timer = asyncio.get_running_loop().call_later(max(0.0, due) + 0.5, self.settle_due)

    def settle_due(self) -> None:
        self.settle_timer = None
        if not (self.stopping or self.stopped):
            self.tasks.append(asyncio.get_running_loop().create_task(self.settle_guarded()))

    async def settle_guarded(self) -> None:
        try:
            await self.settle_unheard()
        except Exception as e:  # noqa: BLE001 - a waiting name's failure never costs the session
            log("words_error", session=self.sid, error=repr(e))

    def on_stage(self) -> set[str]:
        """(d1) The slugs of the people on stage now, never carded: the speakers of every talk the programme has on
        (`talk_signal.is_talk`), and of the talk his START names while it is in force. Empty with no programme."""
        try:
            programme = fprogramme.current()
            talks = [s for s in programme.on(fclock.now()) if ftalk_signal.is_talk(s)]
            ref = self.talk_ref(self.talk_said) if self.mode == "talk" else None   # (w22 T1) a room card's START:
            said = programme.by_id(ref) if ref is not None else None              # the talk it named
            return {slug for s in [*talks, *([said] if said is not None else [])] for slug in s.slugs}
        except Exception as e:  # noqa: BLE001 - no programme: no one is on stage
            log("people_error", session=self.sid, error=repr(e))
            return set()

    async def card_place(self, place: list[Any], before: dict[str, float]) -> None:
        """(d1) One place in a line where a name was heard: at most one card. Two people there (a `sounds_like` tie)
        are one, when only one of them was named or carded in the last 10 minutes or is on stage now; else one
        `notice` names both (`show_tie`). Never a card of someone on stage (`on_stage`), during the talk they give."""
        stage = self.on_stage()
        now = dt.datetime.now().timestamp()
        if len(place) > 1:
            near = [hit for hit in place if str(hit[0].get("slug") or "") in stage
                    or self.lately(str(hit[0].get("slug") or ""), before, now)]
            if len(near) != 1:
                await self.show_tie(place, stage, now)
                return
            place = near
        person, heard, heard_as = place[0]
        slug = str(person.get("slug") or "")
        if slug in stage:
            log("person_on_stage", session=self.sid)
            return
        heard = self.recall.take(slug, heard, now, once=fpeople.is_agent(person)) if slug else None
        if heard is None and self.noted_due(slug):        # (w21) the note is why: once a session, inside the recall
            heard = "mentioned"
            self.recall.note(slug, heard, now)
        if heard is None:
            return
        try:
            card = self.people.card(self.overlay(person), heard, heard_as) if self.people is not None else None
        except Exception as e:                            # a bad entry costs its own card, never the transcript
            log("people_error", session=self.sid, slug=slug, error=repr(e))
            return
        if card is None:
            return
        msg = message("card", id=self.new_id("c"), kind="person", text=card["text"],
                      person={**card["person"], **self.note_fields(slug)},
                      heard=heard, heard_as=heard_as, photo_url=card["photo_url"], emitted_at=now_local())
        if msg["person"].get("notes"):
            self.noted_carded.add(slug)
        self.recall.shown(slug, msg["id"])
        self.session.append(CARDS, msg)
        self.reactable.add(msg["id"])
        await self.publish(msg)
        log("person_card", session=self.sid, id=msg["id"], heard=heard)
        if self.glow_tracker is not None:
            try:
                self.glow_tracker.person(msg)
            except Exception as e:
                log("afterglow_error", session=self.sid, error=repr(e))

    def lately(self, slug: str, before: dict[str, float], now: float) -> bool:
        """(d1) Whether `slug` was named (before the line at hand) or carded in the last RESHOW_S."""
        return bool(slug) and (now - before.get(slug, -math.inf) <= fpeople.RESHOW_S
                               or now - self.recall.last.get(slug, -math.inf) <= fpeople.RESHOW_S)

    async def show_tie(self, place: list[Any], stage: set[str], now: float) -> None:
        """(d1) One heard name that two people fit, neither chosen: one `notice` that names both (`Heard "Junie": Juno
        Vale or Juna Hale.`), carrying `people` ([{slug, name}]) and `heard_as`, under the recall as one of its own
        (`people.tie_key`): the same tie again within the hour shows nothing, and either person named in full still
        cards. None when either is on stage."""
        slugs = [str(p.get("slug") or "") for p, _, _ in place]
        key = fpeople.tie_key(slugs)                      # its own repeat: each person still cards by their name
        if not all(slugs) or any(s in stage for s in slugs) or not self.recall.due(key, "mentioned", now):
            return
        names = [fpeople.text_field(p, "shown_as") or " ".join(str(p.get("name") or "").split()) for p, _, _ in place]
        heard_as = next((h for _, _, h in place if h), None)
        text = (f'Heard "{heard_as}": ' if heard_as else "") + " or ".join(names) + "."
        self.recall.note(key, "mentioned", now)
        card_id = await self.show(NOTICE, text, people=[{"slug": s, "name": n} for s, n in zip(slugs, names,
                                                                                                strict=True)],
                                  heard_as=heard_as)
        self.recall.shown(key, card_id)
        log("person_tie", session=self.sid, id=card_id, people=len(slugs))

    # the talk card (w14) ---------------------------------------------------------------------------------------

    def start_talks(self) -> None:
        """A personal session's talks: its talk cards, when FAMILIAR_TALK_EVERY is on and `serve` has a writer, and
        the talks he attended, when FAMILIAR_ATTENDED is on. What a revived session already showed and heard is read
        back, and a ticker looks each second for the talk he is in, and for a card due."""
        try:
            attend = fattended.mode() if self.realm == "personal" else "off"
        except ValueError:
            attend = "off"
        if self.hub.talk_writer is None and attend == "off":
            return
        try:
            talks = ftalks.for_session(self.realm, self.people, self.session.rows(CARDS), self.session.rows(UNSHOWN),
                                       attended=attend != "off")
            if talks is None:
                return
            if self.hub.talk_writer is not None and talks.every is not None:
                self.talk_writer = self.hub.talk_writer()
            self.capture = fcapture.CaptureClock.of_session(self.session.path)
            rows = self.session.rows(TRANSCRIPT)
            # (w12) revived: his words to the app, plain in their words or claimed by a label after them (their ids
            # kept in session.json, the list W14 Afterglow keeps), never the room's: not replayed, never in a record
            self.not_room |= {str(i) for i in self.meta.get(LEFT_OUT) or []} | {   # (d1) and a line no one's
                str(r.get("id")) for r in rows if r.get("final", True) and (
                    fhelp.read(str(r.get("text") or "")).mine or fwords.set_aside(r))}
            talks.replay([r for r in rows if str(r.get("id")) not in self.not_room], self.capture)
            if self.room is not None:                     # (w22 T1b) what the room said, before the records go on
                talks.room_restore(self.session.rows(EVENTS))
            if attend != "off":
                began = ftalks.wall_to_talk(self.meta.get("started_at"))
                _, out = record_clock(self.session)       # revived while off the record: since when, on the talk clock
                off = out[1] + fclock.now().timestamp() - dt.datetime.now().timestamp() if out and out[1] else None
                self.attendance = fattended.Attendance(self.sid, talks, self.talk_lines, confirm=attend == "on",
                                                       started_at=began.timestamp() if began else None, out_since=off)
                self.attended_cards = {c["id"]: c["attended"]["id"] for c in self.session.rows(CARDS)
                                       if c.get("kind") == fattended.KIND and isinstance(c.get("attended"), dict)
                                       and isinstance(c["attended"].get("id"), str)}
        except Exception as e:                        # the talks cost themselves, never the session
            log("talks_off", session=self.sid, error=type(e).__name__)
            self.talk_writer, self.attendance = None, None
            return
        self.talks = talks
        if self.talk_writer is not None:
            self.talk_writer.set_out(self.ai_out)
        self.tasks.append(asyncio.get_running_loop().create_task(self.talk_ticker()))

    async def talk_ticker(self) -> None:
        assert self.talks is not None
        while True:
            await asyncio.sleep(TICK_EVERY)
            if self.stopping:
                continue
            await self.talk_tick(fclock.now())

    async def talk_tick(self, at: dt.datetime) -> None:
        """One look for the talk he is in at `at`: his attended records, then a talk card when one is due. Each
        second (`talk_ticker`), and *(w16)* at once when he signals a talk's start or end (`set_mode`)."""
        if self.talks is None:
            return
        try:
            self.refresh_rules()
            found = self.talks.find(at)
        except Exception as e:
            self.talks_failed("talks_error", e)
            return
        if self.attendance is not None:
            try:
                for record, visit in self.attendance.tick(at, found, self.ai_out, away=self.producer is None):
                    await self.confirm_attended(record, visit)
            except Exception as e:                        # the records cost themselves, never the talk cards
                self.talks_failed("attended_error", e)
        try:
            if self.talk_writer is None or self.ai_out or (self.talk_task is not None and not self.talk_task.done()):
                return
            mark = self.strike_mark()                     # (d3; stack verifier, N3a) beside the lines it reads
            ask = self.talks.due(at, found)
        except Exception as e:
            self.talks_failed("talks_error", e)
            return
        if ask is not None:
            self.talk_task = asyncio.get_running_loop().create_task(self.write_talk(ask, mark))

    def refresh_rules(self) -> None:
        """(w15) A no-AIs gap or a Chatham House span newly in the session's events (W15 Rules) reaches the talk
        card: read again only when the events file changed."""
        if ftalks.frules is None:
            return
        try:
            stat = (self.session.path / EVENTS).stat()
        except OSError:
            return
        if (stat.st_size, stat.st_mtime_ns) != self.rules_seen:
            self.rules_seen = (stat.st_size, stat.st_mtime_ns)
            got = ftalks.session_rules(self.session.path)
            self.chatham = got[1] if got is not None else None   # (w13) unknown: no line names its speaker
            if got is not None and self.talks is not None:    # unknown (W15 Rules failed): the last known stand
                self.talks.rules(*got)

    def nameless(self) -> list[ftalks.Span] | None:
        """(w13) Where this session's lines name no speaker to a model (talk clock), read now: its Chatham House
        spans (W15 Rules, from its events) and the talks attended in it whose record is under the rule (as the pages
        read it: `chatham` anything but false). None when it cannot be known: no line is named."""
        try:
            self.refresh_rules()
            if self.chatham is None:
                return None
            held = fattended.chatham_talks(self.sid, only=self.attendance.record_ids(), seen=self.records_seen) \
                if self.attendance is not None else []
            return sorted({*self.chatham, *held}, key=lambda x: (x[0], x[1] is None, x[1] or 0.0))
        except Exception as e:
            self.talks_failed("names_withheld", e)
            return None

    def heard_clock(self) -> tuple[fcapture.CaptureClock | None, bool]:
        """(w13) The clock a line is timed by for the rule, and whether it watches the audio arrive. A session with no
        talks keeps none, so one is read from its files, again when its events change (a stretch off the record
        moves every later line). Nothing tells that one of audio the phone sent late."""
        if self.capture is not None:
            return self.capture, True
        try:
            stat = (self.session.path / EVENTS).stat()
            key: Any = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            key = None
        if self.clock_read is None or self.clock_read[0] != key:
            self.clock_read = (key, fcapture.CaptureClock.of_session(self.session.path))
        return self.clock_read[1], False

    def in_nameless(self, spans: list[ftalks.Span] | None, row: dict[str, Any]) -> bool:
        """(w13) Whether a line was heard in one of the stretches (`talks.heard_in`: it fails closed). While the
        capture clock is unsettled, or when nothing watches the audio arrive (no talks), its time may be early, so it
        counts from then to when it was emitted. With no clock at all it was heard in one. A session the phone began
        offline counts each line from where the phone's own Start places it (`talks.began_early`)."""
        if not spans:
            return ftalks.heard_in(spans, row, None)
        capture, watched = self.heard_clock()
        if capture is None:
            return True
        early = ftalks.began_early(self.meta)             # begun offline: its audio is older than its clock says
        if not watched or capture.unsettled():
            at, emitted = ftalks.line_time(row, capture), ftalks.wall_to_talk(row.get("emitted_at"))
            if at is None or emitted is None:
                return True
            try:
                return ftalks.overlaps(spans, ftalks.heard_from(row, capture, at.timestamp(), early),
                                       emitted.timestamp())
            except (TypeError, ValueError, OverflowError):
                return True
        return ftalks.heard_in(spans, row, capture, early)

    def names_now(self) -> list[ftalks.Span] | None:
        """(w13) The stretches read again (each line, and each second of a session with talks). One newly known may
        reach back to its talk's start, over lines the room's listener already holds under a speaker's name: they are
        held without it from here on, and the notes about voices given with them go, so no later request names anyone
        in it (a request already made cannot be unmade). The room's own record of what it fed follows, so a label
        that claims such a line later still finds it."""
        spans = self.nameless()
        if spans == self.nameless_seen:
            return spans
        self.nameless_seen = spans
        lines: list[tuple[float, str, str]] = []
        for tid, (row, shown, plain, notes) in list(self.named_fed.items()):
            if not self.in_nameless(spans, row):
                continue
            del self.named_fed[tid]
            try:
                start = float(row.get("audio_start") or 0.0)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(start):                  # it cannot be placed in what the listener holds
                continue
            lines += [(start, note, "") for note in notes]
            if shown.strip() and shown.strip() != plain.strip():
                lines.append((start, shown, plain))
                if tid in self.room_fed:
                    self.room_fed[tid] = (self.room_fed[tid][0], plain.strip())
        if lines:
            log("names_withheld", session=self.sid, lines=len(lines), known=spans is not None)
            # a card written from a named line may say the name, and his reaction to a card quotes it to the model:
            # no card or proposal so far is quoted again, nor one from a request under way now
            self.unquoted |= {str(m.get("id")) for m in self.history if m.get("type") in ("card", "proposal")}
            self.cut_keys |= set(self.listening)
            if self.listener is not None and not self.stopping:
                self.lis_q.put_nowait(("unname", lines))
        return spans

    def without_names(self, msg: dict[str, Any], line: Line) -> Line:
        """(w13) A line as the models may read it: with no speaker and no note about a voice when it was heard under
        the Chatham House rule, or when that cannot be known. What goes on under a name is remembered (`named_fed`).
        The transcript, its file and his own screens keep who spoke: he is in the room."""
        if not (line.get("speaker_name") or line.get("voices")):
            return line
        if self.in_nameless(self.names_now(), msg):
            return {k: v for k, v in line.items() if k not in NAME_KEYS}
        text = str(msg.get("text") or "") if line.get("text") else ""
        # fed twice (its notes alone when it was taken as his, then whole once it was given back): both are held
        _, shown, plain, notes = self.named_fed.pop(msg["id"], ({}, "", "", ()))
        if text:
            shown, plain = fspeakers.labeled(text, line.get("speaker_name")), text
        notes += tuple(str(n) for n in line.get("voices") or () if str(n) not in notes)
        self.named_fed[msg["id"]] = ({k: msg.get(k) for k in ("audio_start", "audio_end", "emitted_at")},
                                     shown, plain, notes)
        while len(self.named_fed) > NAMED_KEPT:
            del self.named_fed[next(iter(self.named_fed))]
        return line

    def rules_now(self) -> None:
        """(w15) The rules read again now (a leave may be a speaker's no-AIs request): what it covers leaves the
        talks' memory and this session's records before the next tick."""
        try:
            self.refresh_rules()
            if self.attendance is not None and ftalks.frules is not None:
                self.attendance.rules_now()
        except Exception as e:
            self.talks_failed("talks_error", e)

    def talks_failed(self, event: str, e: Exception) -> None:
        """(w14) A fault in the per-second talk work, logged once per kind and error, never each second."""
        key = f"{event}:{type(e).__name__}"
        if key not in self.talk_faults:
            self.talk_faults.add(key)
            log(event, session=self.sid, error=type(e).__name__)

    def talk_lines(self, a: float, b: float) -> list[dict[str, Any]]:
        """(w14) This session's final lines heard from `a` to `b` (talk clock epochs), for an attended talk's record."""
        waiting = set(self.held_line_ids())               # timed when the clock settles, then filed by heard_line
        return fattended.session_lines(self.session.path / TRANSCRIPT, self.sid, a, b, self.not_room | waiting,
                                       self.capture)

    async def confirm_attended(self, record: dict[str, Any], visit: dict[str, Any]) -> None:
        """(w14) He left a talk: one quiet card saying so, to keep or say not me."""
        if self.stopping or self.ai_out or self.attendance is None:
            return
        card = message("card", id=self.new_id("c"), **fattended.card_fields(record, visit), emitted_at=now_local())
        self.session.append(CARDS, card)
        self.attended_cards[card["id"]] = record["id"]
        self.attendance.carded(record, card["id"])
        self.reactable.add(card["id"])
        await self.publish(card)

    async def write_talk(self, ask: ftalks.Ask, mark: tuple[int, dt.datetime] | None = None) -> None:
        """One talk card: a `listener` request (trigger `talk`) whose calls are its writers', its rows, the card when
        it has a question and he stayed on the record throughout, what did not show in unshown.jsonl, its `done`.
        Whatever fails, the card asked for is settled once, so it is never asked for again at once.

        `mark`: the strikes as they stood when its lines were read (`talks.due`). *(d3; the stack verifier, N3a)* A
        strike from then on, the one `listener_thinking` may wait out on the lock, counts; with none given, now.
        *(d3; Astra on 9ea22921, item 7)* One that came while it waited sends its writers nothing: no call, settled
        as one struck while it was written."""
        assert self.talks is not None and self.talk_writer is not None
        mark = mark if mark is not None else self.strike_mark()   # (d3) a strike since may hold what it read
        rid = self.talk_rid = await self.listener_thinking(ftalks.TRIGGER, TALK_KEY)
        log("talk_due", session=self.sid, listener_id=rid, talk=ask.talk.key, n=ask.n, source=ask.source,
            minutes=ask.minutes, lines=len(ask.lines))
        went_out, settled = self.went_out, False
        if self.mode == "talk" and self.mixer.get("angle"):   # (w20) his mix, in talk mode alone
            ask = replace(ask, mix=self.mixer["angle"])
        try:
            try:
                if self.struck_after(mark):               # (d3; Astra on 9ea22921, item 7) its lines may hold it
                    written = ftalks.Written(reason="struck")
                else:
                    written = await self.talk_writer.write(ask, self.talks.every / 60.0)
            except Exception as e:
                log("talks_error", session=self.sid, error=type(e).__name__)
                written = ftalks.Written(reason="error", failed=True)
            if self.struck_after(mark):
                # (d3; Merge's verifier, train 91, item 6) written from lines a strike since took: no card, no words
                # kept, no searches; its numbers and spend stay, and the interval is settled
                written = replace(written, question=None, lines={}, unshown=[], reason="struck",
                                  rows=[fstrike.no_queries(r) for r in written.rows])
            rows = [{**r, "listener_id": rid, "card_id": None, "proposal_id": None} for r in written.rows]
            out = self.ai_out or self.went_out != went_out or written.reason == "off_record"
            held = ("stopped" if self.stopping or self.stopped else "off_record" if out
                    else "struck" if written.reason == "struck" else None)
            card: dict[str, Any] | None = None
            misses = list(written.unshown)
            if written.question is not None and held is None:
                card = message("card", id=self.new_id("c"), **ftalks.card_fields(ask, written),
                               emitted_at=now_local())
                for r in rows:
                    if r.get("ok") and r.get("agent") in written.lines:
                        r["card_id"] = card["id"]
            elif written.question is not None:             # held: each voice's words, kept, never shown
                model = rows[0]["model"] if rows else None
                gregorovich = "\n".join([f"FOR THE Q&A: {written.question}",
                                         *([f"GregorOvich: {written.lines['gregorovich']}"]
                                           if written.lines.get("gregorovich") else [])])
                misses.append({"step": ftalks.TRIGGER, "agent": "gregorovich", "model": model, "reason": held,
                               "text": gregorovich})
                if written.lines.get("phosphor"):
                    misses.append({"step": ftalks.TRIGGER, "agent": "phosphor", "model": model, "reason": held,
                                   "text": written.lines["phosphor"]})
            self.talks.done(ask, card, written.failed and held is None, fclock.now())
            settled = True
            usd = sum(float(r.get("usd") or 0) for r in rows)
            self.spend += usd
            if card is not None:
                self.session.append(CARDS, card)
            for r in rows:
                self.session.append(REQUESTS, r)
            if card is not None:
                self.reactable.add(card["id"])
                if self.attendance is not None:           # the talk's record keeps its cards, for its page
                    with contextlib.suppress(OSError):
                        self.attendance.talk_card(ask.talk, card)
                await self.publish(card)
            talk = {"key": ask.talk.key, "n": ask.n, "minutes": ask.minutes}
            self.record_unshown(rid, ftalks.TRIGGER, [{**m, "talk": talk} for m in misses])
            outcome = ("card" if card is not None
                       else "held" if held and (written.question is not None
                                                or written.reason in ("off_record", "struck"))
                       else "error" if written.failed else "pass" if written.reason == "nothing" else "dropped")
            reason = None if outcome in ("card", "held", "pass") else written.reason
            log("talk_card", session=self.sid, listener_id=rid, talk=ask.talk.key, n=ask.n, outcome=outcome,
                held=held if outcome == "held" else None, reason=reason, card_id=card["id"] if card else None,
                calls=len(rows), usd=round(usd, 6))
            self.listening.pop(TALK_KEY, None)
            await self.listener_done(rid, outcome, held if outcome == "held" else None, reason,
                                     card["id"] if card else None, None, rows)
            await self.broadcast_status()
        except Exception as e:                            # a full disk, a client gone: settled once, never again
            log("talks_error", session=self.sid, listener_id=rid, error=type(e).__name__)
            if not settled:
                self.talks.done(ask, None, True, fclock.now())
            if TALK_KEY in self.listening:
                self.listening.pop(TALK_KEY, None)
                with contextlib.suppress(Exception):
                    await self.listener_done(rid, "error", None, "error", None, None, [])
        finally:
            self.listening.pop(TALK_KEY, None)

    # what the listener is doing (w5) ---------------------------------------------------------------------------

    async def send_listener(self, msg: dict[str, Any]) -> None:
        """A `listener` message to the producer and every viewer attached now. It is not kept for late viewers;
        `listener_now` is what a client that attaches is sent."""
        if msg["state"] == "done":
            self.listener_last = msg
        async with self.lock:
            await self.fan_out(msg)

    def listener_now(self) -> list[dict[str, Any]]:
        """For a client that attaches: the newest `done`, then every request still under way ((w18) a deeper look's
        never: no `listener` message is sent for one)."""
        return (([self.listener_last] if self.listener_last else [])
                + [m for m in self.listening.values() if m.get("trigger") != DEEP])

    async def listener_thinking(self, trigger: str, key: int | None, jev: dict[str, Any] | None = None) -> str:
        """A request began: its `thinking`, with a new `r<n>` id; (w13) with `jev` `{moment, worth_a_glance}` when
        given (a gate request, in either mode: the phone shows a pending card under this id, F60)."""
        msg = message(LISTENER, id=self.new_id("r"), state="thinking", trigger=trigger, at=now_local())
        if jev is not None:
            msg["jev"] = jev
        self.meta["listener_ids"] = self.counters["r"]   # a restart never reuses an id a client was sent
        with contextlib.suppress(OSError):
            self.session.write_meta()
        if key is not None:
            self.listening[key] = msg
            keep_newest(self.listen_marks, key, self.strike_mark())   # (d3) for a Decision beside it, however late
        if trigger != DEEP:                               # (w18, the Captain) a look raises no thinking mark: unsent
            await self.send_listener(msg)
        return msg["id"]

    async def listener_done(self, rid: str, outcome: str, held: str | None, reason: str | None, card_id: str | None,
                            proposal_id: str | None, rows: list[dict[str, Any]]) -> None:
        await self.send_listener(message(
            LISTENER, id=rid, state="done", at=now_local(), outcome=outcome, held=held, reason=reason,
            card_id=card_id, proposal_id=proposal_id,
            calls=[{"model": r.get("model"), "usd": round(float(r.get("usd") or 0), 6),
                    "latency_s": float(r.get("latency_s") or 0), "tools": list(r.get("tools") or [])}
                   for r in rows],
            spend_usd=round(self.spend, 6)))

    async def apply_reply(self, reply: Reply) -> None:
        """One listener request ended: its rows (one per model call, `listener_id` its `listener` id; `card_id` or
        `proposal_id` on the row whose reply showed), its card or proposal, the spend, and its `done`. (w8) What showed
        nothing is recorded with its reason, and a typed line that got no answer is told so. (w13) Its typed lines'
        refs are `settling` until what settles them is made."""
        begun = self.listening.get(reply.key) if reply.key is not None else None
        app = None if begun is None else begun.get("trigger") == HELP    # (w13) an app question's, or the agent's
        tags = self.settle(reply.typed, app)              # (w13) whatever settles his lines carries their refs
        refs = set(refs_of(tags))
        self.settling |= refs
        cut = bool(self.cut_keys) and (reply.key in self.cut_keys or reply.replaces in self.cut_keys)
        before = len(self.history)
        self.cutting = cut                                # (w18) its cards reach the deeper look with no text
        try:
            await self._apply_reply(reply, tags)
        finally:
            self.cutting = False
            self.settling -= refs
            if cut:                                       # (w13) it read a name since taken back: never quoted
                self.unquoted |= {str(m.get("id")) for m in self.history[before:]
                                  if m.get("type") in ("card", "proposal")}

    def not_here(self, said: dict[str, Any] | None) -> dict[str, Any] | None:
        """(d1) A card or a line to say from the listener (or a look), without each sentence that says someone is at
        the event when it names a person the people file marks not coming (`People.not_here`): never "Dana is here".
        As it is otherwise, or when it cannot be read; one left with no words is then not valid (`invalid`)."""
        if said is None or self.people is None or not isinstance(said.get("text"), str):
            return said
        try:
            kept = self.people.not_here(said["text"])
        except Exception as e:  # noqa: BLE001 - the card as it came
            log("people_error", session=self.sid, error=repr(e))
            return said
        if kept == said["text"]:
            return said
        log("not_here", session=self.sid, words=len(said["text"].split()), kept=len(kept.split()))
        return {**said, "text": kept}

    async def _apply_reply(self, reply: Reply, tags: dict[str, Any]) -> None:
        rows = [{**r, "listener_id": None, "card_id": None, "proposal_id": None} for r in reply.rows]
        begun = self.listening.pop(reply.key, None) if reply.key is not None else None
        # (w8) its own, when it said it began: a request whose call never reached the model has no row to say it
        # (w13) a writer's reply whose call never reached the model has no row: its decision names the trigger
        trigger = str((begun or (rows[0] if rows else {}) or reply.decision or {}).get("trigger") or "pause")
        rid = begun["id"] if begun is not None else await self.listener_thinking(trigger, None)
        self.remember_ended(reply.key, rid)               # (w13) a Decision beside it may come after it ends
        for r in rows:
            r["listener_id"] = rid
        shown = (rows[reply.shown] if reply.shown is not None and 0 <= reply.shown < len(rows)   # (w6) as named
                 else next((r for r in reversed(rows) if r.get("ok", True)), None))  # else the last call that answered
        card, proposal, held = reply.card, reply.proposal, reply.held
        if proposal is not None and card is None and proposal_valid(proposal):
            # Nothing is spoken (Atin, Sat Dec 5: "remove speaking aloud"): the line the agent would have offered to
            # say is a card he reads, in every mode, with the spacing and off the record as for any card. A line he
            # typed to is answered with an `answer`, the room's with a `comment`; `would_say` lets a later phone
            # label it. No `proposal` message is sent any more.
            card, proposal = would_say_card(proposal, bool(reply.typed)), None
        offered = card or proposal                        # (w8) what the listener meant to show
        card, proposal = self.not_here(card), self.not_here(proposal)   # (d1) no one not coming is called here
        struck = self.struck_reply(reply)                 # (d3) it read a span struck since: nothing of it is kept
        if struck:
            card, proposal, held, offered = None, None, "struck", None
            reply = replace(reply, notice=None, unshown=(), typed=(), safety=None,
                            decision={**reply.decision, "text": None, "safety": None} if reply.decision else None)
            for r in rows:                                # (Merge's verifier, train 91, item 9) nor its web searches
                r.update(fstrike.no_queries(r))
        if card is not None and not card_valid(card):
            log("card_invalid", session=self.sid, card_kind=str(card.get("kind")),
                words=len(str(card.get("text", "")).split()))
            card, held = None, "invalid"
        if card is not None and self.ai_out:
            card, held = None, "off_record"               # the request was made before AI out; its card is not shown
        if (card is not None or proposal is not None) and trigger in ROOM_TRIGGERS and not reply.typed \
                and self.converse.holds():                # (w22 C) a guest's conversation is open: the room's hold
            card, proposal, held = None, None, "converse"
        if card is not None and card.get("deep") is True and (self.stopping or self.stopped):
            card, held = None, "stopped"                  # (w18) a look's card that ends as the stop has begun
        if proposal is not None and (card is not None or not proposal_valid(proposal)):
            log("proposal_invalid", session=self.sid, with_card=card is not None,
                words=len(str(proposal.get("text", "")).split()))
            proposal = None                               # a reply is nothing, one card or one proposal
            held = held if card is not None else "invalid"
        card_id = proposal_id = None
        replaced: str | None = None                       # (w13) the card this reply's card takes the place of
        if card is not None:
            voice = {"agent": card["agent"]} if card.get("agent") in fcanon.AGENTS else {}   # (w16) a direct answer's
            deep = ({"deep": True, **({"facet": card["facet"]} if card.get("facet") in fdeep.FACETS else {})}
                    if card.get("deep") is True else {})  # (w18) the deeper look's, shown as any card
            said = {"would_say": True} if card.get("would_say") is True else {}   # a line it would have said aloud
            if card.get("deep") is True and trigger == HIGHLIGHT and ref_valid(card.get("highlight")):
                deep["highlight"] = card["highlight"]     # (w22 H) a press's look: threaded under its `mark` card
            msg = message("card", id=self.new_id("c"), kind=card["kind"], text=card["text"].strip(), **tags,
                          **voice, **deep, **said, emitted_at=now_local())
            if reply.replaces is not None:                # (w13) the writer's card after a quick one that showed
                replaced = self.cards_by_key.get(reply.replaces)
                if replaced is not None:
                    msg["replaces"] = replaced
            elif begun is not None and begun.get("jev") is not None and not reply.typed:
                # (w13, F60) the card that ends a gate request takes the place of its pending card, named by the
                # request's `listener` id; never an answer to his typed line, which stands beside it
                msg["replaces"] = begun["id"]
            if reply.quick:                               # (w13) a stand-in the writer's card may still replace
                msg["quick"] = True
            card_id = msg["id"]
            if trigger == DIRECT:                         # (w16) known before it is sent: no rating nor list has it
                self.direct_ids.add(card_id)
            if trigger not in ROOM_TRIGGERS or reply.typed:   # (w18) not the room's, though the card may not say so
                self.unlisted.add(card_id)
            if shown is not None:
                shown["card_id"] = card_id
            self.session.append(CARDS, msg)
            for r in rows:
                self.session.append(REQUESTS, r)
            self.reactable.add(msg["id"])
            self.remember_settled(msg)
            await self.publish(msg)
            outcome, held = "card", None
            slot = reply.key if reply.key is not None else reply.replaces if replaced is not None else None
            if slot is not None:                          # (w13) the card a later reply may take the place of
                keep_newest(self.cards_by_key, slot, card_id)
        elif reply.notice is not None:                    # (w13) a card the server writes itself, outside any spacing
            for r in rows:
                self.session.append(REQUESTS, r)
            text = str(reply.notice).strip()
            if self.ai_out:
                outcome, held = "held", "off_record"
            elif not text or len(text.split()) >= CARD_MAX_WORDS:
                log("notice_invalid", session=self.sid, words=len(text.split()))
                outcome, held = "held", "invalid"
            else:
                card_id = await self.show(NOTICE, text)
                outcome, held = "card", None
        else:
            for r in rows:
                self.session.append(REQUESTS, r)
            outcome = ("error" if reply.error else "held" if held
                       else "pass" if reply.reason in (None, "nothing") else "dropped")
            held = held if outcome == "held" else None
        if (trigger in QUICK_TRIGGERS and not reply.typed and not self.ai_out
                and (outcome == "card" or proposal_id is not None)):
            self.nudge_deep("card" if outcome == "card" else "proposal")   # (w19) the quick tier found a moment
        direct = (reply.key if reply.key is not None else reply.replaces) if trigger == DIRECT else None
        if direct is not None:                            # (w16) a rating of it is not the room listener's
            self.direct_ids |= {i for i in (card_id, proposal_id) if i}
            if outcome in ("card", "proposal"):           # (K2) his question has its answer: nothing more is owed
                keep_newest(self.direct_settled, direct, outcome)
        misses = list(reply.unshown)
        if outcome == "held" and offered is not None:     # (w8) the server held it, not the listener
            misses.append({"step": (shown or {}).get("step"), "model": (shown or {}).get("model"), "reason": held,
                           "text": str(offered.get("text") or "").strip()})
            if held == "off_record" and trigger not in (HELP, DIRECT, DEEP, HIGHLIGHT):   # (w12, w16; w18; w22 H)
                self.tell_not_shown(held)
        self.record_unshown(rid, trigger, misses)
        if reply.decision is not None:                    # (w13) its decisions.jsonl row, ids as shown (never a typed
            # line's notice: that one is made below)
            shown_now = outcome in ("card", "proposal")
            took_place = {"replaces": replaced} if replaced is not None else {}
            self.record_decision(reply.decision, rid, card_id=card_id, proposal_id=proposal_id, shown=shown_now,
                                 held=None if shown_now else held if held is not None else reply.decision.get("held"),
                                 **took_place)
        reason = None
        if outcome in ("held", "pass", "dropped", "error"):
            reason = held or reply.reason or ("error" if outcome == "error" else None)
            if reply.typed and direct is not None and direct in self.direct_settled:
                pass                                      # (K2) a card or a notice already answered his question
            elif reply.typed:
                card_id = await self.unanswered(reply.typed, reason, tags, help=trigger == HELP,
                                                said=trigger == DIRECT)
                if direct is not None:                    # (K2) one notice for a question, shown now or owed
                    keep_newest(self.direct_settled, direct, "notice")
            elif outcome in ("held", "pass"):
                reason = None                             # `held` says it; NOTHING needs no reason
        usd = sum(float(r.get("usd") or 0) for r in rows)
        self.spend += usd
        log("request", session=self.sid, listener_id=rid, trigger=trigger, calls=len(rows), usd=round(usd, 6),
            outcome=outcome, held=held, reason=reason, card_id=card_id, proposal_id=proposal_id)
        if trigger != DEEP:                               # (w18) a look's end is no `listener` message either
            await self.listener_done(rid, outcome, held, reason, card_id, proposal_id, rows)
        await self.broadcast_status()

    # a typed line is never met with silence (w8) --------------------------------------------------------------------

    async def show(self, kind: str, text: str, *, direct: bool = False, **fields: Any) -> str:
        """A card the server writes itself, in the session's files and on every client. Returns its id. (w13) Its
        `fields` may be the `ref` and `refs` of the typed lines it settles (`settle`, `app_tags`). (w16) `direct`: it
        answers a direct question, one of `direct_ids` before it is sent."""
        msg = message("card", id=self.new_id("c"), kind=kind, text=text, emitted_at=now_local(), **fields)
        if direct:
            self.direct_ids.add(msg["id"])
        self.session.append(CARDS, msg)
        self.reactable.add(msg["id"])
        self.remember_settled(msg)
        await self.publish(msg)
        return msg["id"]

    async def show_on_record(self, kind: str, text: str, holds: Callable[[], bool] | None = None,
                             **fields: Any) -> str | None:
        """(w16; Astra on a1c1574b, item 1) `show`, for a card that waits when he is off the record: the record is
        looked at under the publishing lock, right before the card is written and sent (as `show_night` looks), so a
        LEAVE taken while the card waited its turn stops it. None, with nothing written or sent, off the record or
        once the session is stopping; the caller keeps what it meant to show. *(w18)* `holds`, when given, is looked
        at there too: what the card is about must still be so (the "Still in" card: his START still in force, so an
        END taken while it waited stops it, the Merge Captain on 63f9cf40, item 3)."""
        async with self.lock:
            if self.ai_out or self.stopping or self.stopped or (holds is not None and not holds()):
                return None
            msg = message("card", id=self.new_id("c"), kind=kind, text=text, emitted_at=now_local(), **fields)
            self.session.append(CARDS, msg)
            self.reactable.add(msg["id"])
            self.remember_settled(msg)
            await self.published(msg)
            return msg["id"]

    async def show_night(self, msg: dict[str, Any], ready: Callable[["Live"], bool],
                         drawn: Callable[[], None] | None = None) -> bool:
        """(w14) A night card (`familiar.night`): to the producer (the phone) first, then the viewers, each send only
        while `ready(self)` still holds, looked at under the publishing lock right before it, so a card never goes out
        after Off the record. Written to cards.jsonl the first time this session sends it; its id is the record's, the
        same on every try and in every session, and the app shows an id once. Held for the producer as every card is
        (`hold_for_producer`: a resume sends it again until the producer reports it `rendered`, never off the record).
        True when the producer was sent it; `drawn` is called once the producer reports it `rendered` (`rendered`),
        after this send or a later one, which is when it counts as shown."""
        async with self.lock:
            producer = self.producer
            if producer is None or not ready(self):
                return False
            if msg["id"] not in self.emitted:
                self.session.append(CARDS, msg)
                self.reactable.add(msg["id"])
                self.history.append(msg)
                self.emitted[msg["id"]] = msg.get("emitted_at") or ""
            self.hold_for_producer(msg)
            if drawn is not None:
                self.night_out[msg["id"]] = drawn
            if not await producer.send(msg):
                return False
            self.held_sent.add(msg["id"])                 # not again in this attach's catch-up
            for conn in [c for c in self.viewers if c is not producer]:
                if not ready(self):
                    break
                if not await conn.send(msg):
                    self.remove_viewer(conn, failed=True)
            return True

    async def unanswered(self, typed: tuple[str, ...] | list[str], reason: str | None,
                         tags: dict[str, Any] | None = None, help: bool = False, said: bool = False) -> str | None:
        """What Atin typed got no answer: a `notice` card says which line and why. Off the record nothing is sent: it
        waits for `ai_in`, in session.json, so a restart keeps it. Returns the notice's id, or None while it waits.
        (w12) `help`: app questions, said or typed. (w13) The notice carries the lines' refs: `tags` when the caller
        settled them, else settled here. (w16) `said`: a direct question said aloud ("Ask it again.")."""
        tags = self.settle(typed, help) if tags is None else tags
        line, earlier = (typed[-1] if typed else ""), max(0, len(typed) - 1)
        if self.ai_out:
            owed = {"typed": line, "earlier": earlier, "reason": reason, **tags, **({"help": True} if help else {}),
                    **({"said": True} if said else {})}
            self.meta.setdefault("notices_owed", []).append(owed)
            with contextlib.suppress(OSError):
                self.session.write_meta()
            return None
        log("typed_unanswered", session=self.sid, reason=reason, lines=len(typed), help=help)
        notice = await self.show(NOTICE, no_answer(line, reason, earlier, help=help, said=said), **tags)
        if said:                                          # (w16, K5) a rating of it is not the room listener's
            self.direct_ids.add(notice)
        return notice

    async def pay_notices(self) -> None:
        """Back on the record: what he typed before he left that got no answer, each with its reason."""
        owed = self.meta.pop("notices_owed", None)
        if not owed:
            return
        with contextlib.suppress(OSError):
            self.session.write_meta()
        refs = {r for o in owed for r in refs_of(o)}
        self.settling |= refs                             # (w13) still owed until each is paid
        try:
            for o in owed:                                # off again meanwhile: the rest are owed again
                earlier = int(o.get("earlier") or 0)
                await self.unanswered(("",) * earlier + (str(o.get("typed") or ""),), o.get("reason"),
                                      {k: o[k] for k in ("ref", "refs") if k in o}, help=bool(o.get("help")),
                                      said=bool(o.get("said")))
        finally:
            self.settling -= refs

    # a typed line's ref rides on what settles it (w13) ------------------------------------------------------------

    def expect(self, text: str, *refs: str | None, app: bool = False) -> None:
        """Typed line `text` is owed an answer: the card, proposal or notice that settles it will carry `refs` (one,
        or none; (w13) an app question typed in two lines, each with its ref, has both). (w13) `app`: an app
        question's, owed apart from the agent's, so the agent's answer to the same words never takes its refs."""
        self.typed_refs.setdefault(owed_key(text, app), []).append(tuple(r for r in refs if r))

    def settle(self, typed: tuple[str, ...] | list[str], app: bool | None = False) -> dict[str, Any]:
        """Typed lines are settled (answered, or told why not): the fields what settles them carries, `ref` and
        `refs` (`protocol.ref_fields`). Each line takes the oldest refs still owed a line of its text. (w13) `app`:
        an app question's answer or notice; None when it is not known whose (the agent's owed first)."""
        refs: list[str] = []
        for text in typed:
            for key in [owed_key(text, False), owed_key(text, True)] if app is None else [owed_key(text, app)]:
                owed = self.typed_refs.get(key)
                if owed:
                    refs += owed.pop(0)
                    if not owed:
                        del self.typed_refs[key]
                    break
        return ref_fields(refs)

    def lost(self, ref: str) -> bool:
        """(w13) A typed line's ref that nothing settled and nothing owes an answer any longer: no request, desk wait
        or held action has it, no notice for it is owed, and no reply for it is being settled. A restart loses the
        requests under way. A line to the agent with no listener is never answered, as before (w8)."""
        if self.says_by_ref[ref].get("to") != APP and self.listener is None:
            return False
        return not (ref in self.settling or ref in self.taking or ref in self.app_refs.values()
                    or any(ref in refs for owed in self.typed_refs.values() for refs in owed)
                    or any(ref in refs_of(o) for o in self.meta.get("notices_owed") or ()))

    def remember_settled(self, msg: dict[str, Any]) -> None:
        """A card, proposal or notice that settles typed lines: a repeat of one of their refs is answered with it."""
        for ref in refs_of(msg):
            self.settled_by_ref[ref] = msg

    def app_tags(self, ids: Any) -> dict[str, Any]:
        """(w13) The fields of a card the desk makes of his lines `ids` (w12): the refs of those typed with one, each
        given once."""
        return ref_fields(self.take_app_refs(ids))

    def take_app_refs(self, ids: Any, asked: bool = False) -> list[str]:
        """(w13) The refs of his typed lines `ids` to the app, in order, each given once. `asked`: an app question takes
        too the ref of a line he typed to the agent that it claimed ("How do I end?" then "App question."), so its
        answer is filed where he asked it, and the agent's answer, if one still comes, no longer settles it."""
        refs: list[str] = []
        for i in (str(i) for i in ids if i is not None):
            ref = self.app_refs.pop(i, None)
            if ref is None and asked and (ref := self.agent_refs.pop(i, None)) is not None:
                for text, owed in list(self.typed_refs.items()):
                    left = [r for r in owed if ref not in r]
                    if left:
                        self.typed_refs[text] = left
                    else:
                        del self.typed_refs[text]
            if ref:
                refs.append(ref)
        return refs

    def tell_not_shown(self, reason: str) -> None:
        """The listener's next request says that its last reply was not seen."""
        not_shown = getattr(self.listener, "not_shown", None)
        if not_shown is not None:
            not_shown(reason)

    def record_unshown(self, rid: str, trigger: str, misses: list[dict[str, Any]]) -> None:
        """unshown.jsonl: each reply that did not show, its reason and its text. Never in the server's log."""
        for miss in misses:
            try:
                self.session.append(UNSHOWN, {"at": now_local(), "listener_id": rid, "trigger": trigger, **miss})
            except OSError as e:                          # a full disk costs the record, never the session
                log("unshown_error", session=self.sid, error=repr(e))

    # his words to the app (w12) -------------------------------------------------------------------------------------

    async def desk_act(self, actions: list[Any]) -> None:
        """What his words to the app ask for: an app question asked, a feedback item logged and confirmed, or a notice
        that an app question came with no question. Off the record each waits for `ai_in`, in order; a session that
        stops while off logs its items unconfirmed and owes its questions a notice."""
        for action in actions:
            if self.ai_out and not self.stopping:
                if isinstance(action, fhelp.Mark):
                    await self.mark(action)                  # kept at once (its time is its line's); its card waits
                elif isinstance(action, TypedNote):
                    await self.note_typed(action)            # (w21) kept at once; its cards wait
                self.app_held.append(action)
            else:
                await self.desk_do(action)
        self.desk_schedule()

    async def desk_do(self, action: Any) -> None:
        if isinstance(action, fhelp.Note):
            await self.note(action)
        elif isinstance(action, TypedNote):               # (w21) a note about a person, typed in CHAT
            await self.note_typed(action)
        elif isinstance(action, fhelp.Ask):
            refs = self.take_app_refs(action.ids, asked=True)
            if refs:                                      # (w13) its answer, or the notice, settles it by its words:
                self.expect(action.question, *refs, app=True)   # every line's ref, when it was typed in two
            if self.stopping:
                await self.unanswered((action.question,), "stopped", help=True)
            elif self.listener is None or getattr(self.listener, "help", None) is None:
                await self.unanswered((action.question,), "unavailable", help=True)
            else:
                self.lis_q.put_nowait(("help", action))  # while out the worker holds it, in order with the rest
        elif isinstance(action, fhelp.Mark):
            await self.mark(action)
        elif isinstance(action, fhighlight.OffRecord):   # (w22 H) a press made off the record: its card, now
            await self.highlight_refused(action)
        elif isinstance(action, fwake.Direct):            # (w16) "hey Phosphor, ...": asked at once, no pause wait
            if self.converse.holds():                     # (w22 C) a guest's words to the agent: the conversation's
                log("direct_conversing", session=self.sid)
            elif self.stopping:
                await self.unanswered((action.question,), "stopped", said=True)
            elif self.listener is None or getattr(self.listener, "direct", None) is None:
                await self.unanswered((action.question,), "unavailable", said=True)
            else:                                         # the room's lines up to it, as a `more` reads them
                self.lis_q.put_nowait((DIRECT, replace(action, lines=tuple(self.lines_near("")))))
        elif isinstance(action, fhelp.Day):
            await self.day_do(action)
        elif isinstance(action, HeldDay):
            await self._day_show(action.card, action.ids)
        elif isinstance(action, fhelp.Alone):
            log("app_question_alone", session=self.sid, shown=not self.ai_out)
            if not self.ai_out:                           # stopping while off: no question, so nothing is owed
                await self.show(NOTICE, fhelp.ALONE_TEXT, **self.app_tags([action.id]))

    async def note(self, note: fhelp.Note) -> None:
        """A feedback item: its row in feedback.jsonl, then, on the record, its `feedback` card. His words go only to
        the session's files, never to the server's log."""
        self.reclaim([x.get("id") for x in note.lines])  # (w14) his: never given back, nor left given back
        try:
            self.session.append(FEEDBACK_ITEMS, fhelp.item_row(note, now_local()))
        except OSError as e:                              # a full disk: he is told it was not kept
            log("feedback_error", session=self.sid, error=repr(e))
            if not self.ai_out:
                await self.show(NOTICE, fhelp.NOT_LOGGED, **self.app_tags(x.get("id") for x in note.lines))
            return
        log("feedback_item", session=self.sid, source="typed" if note.typed else "spoken",
            words=len(note.words.split()))
        if not self.ai_out:
            await self.show(NOTED, fhelp.noted(note.words), **self.app_tags(x.get("id") for x in note.lines))

    async def mark(self, mark: fhelp.Mark) -> None:
        """A moment he marked: its row in marks.jsonl, once (off the record too), then, on the record, its `mark`
        card. His words go only to the session's files, never to the server's log."""
        line_id = mark.line.get("id")
        self.reclaim([line_id])                           # (w14) his: never given back, nor left given back
        at = self.said_at(mark.said)
        if line_id is None or line_id not in self.marks_kept:
            try:
                self.session.append(MARKS, fhelp.mark_row(mark, at))
            except OSError as e:
                log("mark_error", session=self.sid, error=repr(e))
                if not self.ai_out:
                    await self.show(NOTICE, fhelp.NOT_MARKED, **self.app_tags([line_id]))
                return
            if line_id is not None:
                self.marks_kept.add(line_id)
            log("mark", session=self.sid, source="typed" if mark.typed else "spoken", words=len(mark.words.split()),
                before=len(mark.before))
        if not self.ai_out:
            await self.show(MARK, fhelp.marked(mark.words, at), **self.app_tags([line_id]))

    async def highlight(self, conn: Conn, press: fhighlight.Press) -> None:
        """(w22 H) He pressed HIGHLIGHT; the phone sends it behind the audio recorded before the tap, and again on every
        link until a card carries its id. Taken once per id: one sent again is answered, to its sender alone, with the
        `mark` card it was answered with (`highlight_card`; nothing while that card still waits for the record). Off
        the record it keeps nothing, and its card waits for the record (`fhighlight.OffRecord`, `desk_do`). On the
        record: the quiet `mark` card at once, with `highlight` (the press's id) and `span` (the minute back from the
        tap), then the stretch it keeps (`highlight_keep`). Its place in the audio is the earliest known: the phone's
        `sample`, or where the audio here stands. A press made off the record is kept in session.json
        (`fhighlight.OFF_KEY`), so a revived session still knows it and owes its card."""
        if press.id in self.highlights_seen:
            card = self.highlight_card(press.id)
            log("highlight_again", session=self.sid, highlight=press.id, answered=card is not None)
            if card is not None:
                await conn.send(card)
            elif press.id in self.highlights_off and not self.ai_out:   # owed and on the record: its card now
                await self.highlight_refused(fhighlight.OffRecord(press.id, self.highlights_off[press.id]))
            return
        self.highlights_seen.add(press.id)
        at = press.at or dt.datetime.now().astimezone()
        place = min(x for x in (self.next_sample, press.sample) if x is not None)
        if self.ai_out:
            log("highlight", session=self.sid, highlight=press.id, via=press.via, kept=False, reason="off_record")
            self.highlights_off[press.id] = at
            self.meta[fhighlight.OFF_KEY] = [*(self.meta.get(fhighlight.OFF_KEY) or []),
                                             {"id": press.id, "at": at.isoformat()}]
            with contextlib.suppress(OSError):            # a full disk costs the record of it after a restart alone
                self.session.write_meta()
            self.app_held.append(fhighlight.OffRecord(press.id, at))
            return
        await self.show(MARK, fhighlight.kept_text(at), highlight=press.id, span=fhighlight.nominal(at))
        task = self.hub.spawn(self.highlight_keep(press, at, place / float(self.meta.get("sample_rate") or 16000),
                                                  self.went_out))
        self.highlights_keeping.add(task)                 # a stop waits for it (`wind_down`)
        task.add_done_callback(self.highlights_keeping.discard)

    async def highlight_keep(self, press: fhighlight.Press, at: dt.datetime, tap: float, went_out: int) -> None:
        """(w22 H) A press's stretch, once the line under way at the tap has arrived final (the newest final line ends
        past the tap; with no voice at the tap, once the audio transcribed is CUT_S past it), or WAIT_S after the
        transcriber reached the tap (CATCH_S after the press at most), or as he goes off the record or the session
        stops: its final lines of the room (`fhighlight.span`; never his words to
        the app), kept as one marks.jsonl row, then the deeper look asked about it, behind the lines already on their
        way to the listener. His words never reach the server's log."""
        try:
            tap_s = self.session_s(tap)
            began = time.monotonic()
            deadline: float | None = None                 # WAIT_S, once the transcriber has reached the tap
            while (self.newest_end() < tap and self.heard_to() < tap_s + fhighlight.CUT_S
                   and not self.ai_out and self.went_out == went_out and not self.heard_all and not self.stopped):
                now = time.monotonic()
                if deadline is None and self.heard_to() >= tap_s:
                    deadline = now + fhighlight.WAIT_S
                if (deadline is not None and now >= deadline) or now - began >= fhighlight.CATCH_S:
                    break
                await asyncio.sleep(0.1)
            lines = [m for m in self.history if m.get("type") == "transcript" and m.get("final", True)
                     and str(m.get("text") or "").strip() and str(m.get("id")) not in self.not_room]
            kept = fhighlight.span(lines, tap, self.session_s)
            self.session.append(MARKS, fhighlight.row(press, at, tap_s, tap, kept))
        except Exception as e:  # noqa: BLE001 - its card stands; the log says why nothing more came
            log("highlight_error", session=self.sid, highlight=press.id, error=repr(e))
            return
        look = self.listener is not None and getattr(self.listener, "highlight", None) is not None
        log("highlight", session=self.sid, highlight=press.id, via=press.via, kept=True, lines=len(kept.lines),
            back=round(kept.back, 1), ahead=round(kept.ahead, 1), look=look and not self.stopping)
        if look and not self.stopping:                    # while out the worker holds it, in order with the lines
            self.lis_q.put_nowait((HIGHLIGHT, fhighlight.Look(press.id, kept.start, kept.end)))

    async def highlight_refused(self, off: fhighlight.OffRecord) -> None:
        """(w22 H) Back on the record: the card of a press made off it, which kept nothing. Shown once: a resend that
        showed it already leaves nothing owed."""
        if self.highlights_off.pop(off.id, None) is None:
            return
        await self.show_on_record(MARK, fhighlight.refused_text(off.at), highlight=off.id)

    def newest_end(self) -> float:
        """(w22 H) Where the newest final transcript line ends, in stored audio seconds (-1 with none): the
        transcriber sends its lines in order, so every line under way before it has arrived."""
        for m in reversed(self.history):
            if m.get("type") == "transcript" and m.get("final", True):
                return float(m.get("audio_end") or 0.0)
        return -1.0

    def highlight_card(self, hid: str) -> dict[str, Any] | None:
        """(w22 H) The `mark` card a press was answered with (kept, or kept nothing), from this server's history or,
        in a revived session, the session's cards; None while it waits for the record."""
        for rows in (self.history, self.session.rows(CARDS)):
            for m in reversed(rows):
                if m.get("type") == "card" and m.get("kind") == MARK and m.get("highlight") == hid:
                    return m
        return None

    def desk_schedule(self) -> None:
        """A key said alone waits for the next line until its time is up: then it ends as it is."""
        if self.desk_handle is not None:
            self.desk_handle.cancel()
            self.desk_handle = None
        loop = asyncio.get_running_loop()
        due = self.desk.next_due(loop.time())
        if due is None or self.stopped:
            return
        self.desk_handle = loop.call_later(max(0.0, due - loop.time()) + 0.05,
                                           lambda: self.hub.spawn(self.desk_tick()))

    async def desk_tick(self) -> None:
        self.desk_handle = None
        if not self.stopped:
            actions, claimed = self.desk.due(asyncio.get_running_loop().time(), self.heard_to())
            await self.desk_act(actions)
            await self.take_claimed(claimed)              # (w16) with the lines matched with them

    async def desk_release(self) -> None:
        """Back on the record (or stopping): what his words to the app asked for while off, in order. Off again
        meanwhile: the rest wait for the next `ai_in`."""
        held, self.app_held = self.app_held, []
        for n, action in enumerate(held):
            if self.ai_out and not self.stopping:
                self.app_held = held[n:] + self.app_held
                return
            await self.desk_do(action)

    # people met and promises made (w14) ------------------------------------------------------------------------------

    def open_ledger(self) -> fledger.SessionLedger | None:
        """This session's ledger when FAMILIAR_MET or FAMILIAR_PROMISES is on: everyone met in the realm's sessions,
        and what this session already kept (a restart neither re-cards nor renumbers). Never fails a session."""
        cfg = self.hub.ledger_cfg
        if not cfg.on or self.hub.ledger_reader is None:
            return None
        try:
            weekend = fledger.Weekend.load(realm_root(self.realm), self.people)
            met_here = {str(r.get("slug")) for r in self.session.rows(fledger.MET_FILE) if r.get("slug")}
            numbers = [str(r.get("key") or "").rpartition("/")[2] for r in self.session.rows(fledger.PROMISES_FILE)]
            # The ceiling goes on from the cards it showed: their wall times on the loop's clock (time.monotonic).
            wall, mono = dt.datetime.now().timestamp(), time.monotonic()
            shown = []
            for c in self.session.rows(CARDS):
                if c.get("kind") == "remember" and ("met" in c or "promises" in c):
                    with contextlib.suppress(Exception):
                        shown.append(mono - (wall - dt.datetime.fromisoformat(str(c["emitted_at"])).timestamp()))
            glow = fafterglow.settings()                  # (w22) the ledger's boundaries are the afterglow's
            ledger = fledger.SessionLedger(cfg, self.sid, weekend, met_here=met_here, cards=sorted(shown),
                                           promises_so_far=max((int(n) for n in numbers if n.isdigit()), default=0),
                                           quiet=glow.quiet, settle=glow.settle,
                                           upto=float(self.meta.get(fledger.UPTO) or 0.0),
                                           kept=self.session.rows(fledger.PROMISES_FILE))
        except Exception as e:  # noqa: BLE001 - a bad row costs the ledger, never the session
            log("ledger_error", session=self.sid, error=repr(e))
            return None
        left_out = {str(i) for i in self.meta.get(LEFT_OUT) or []}   # (w22) a revived session's conversation under way
        for m in self.session.rows(TRANSCRIPT):
            with contextlib.suppress(Exception):
                text = str(m.get("text") or "")
                if m.get("final", True) and str(m.get("id")) not in left_out and not fhelp.read(text).mine:
                    ledger.recall(str(m["id"]), text, dt.datetime.fromisoformat(str(m["emitted_at"])),
                                  (float(m.get("audio_start") or 0), float(m.get("audio_end") or 0)))
        for c in self.session.rows(CARDS):                # a met card counts as that person's card (w4 recall)
            for m in c.get("met") or [] if isinstance(c.get("met"), list) else []:
                with contextlib.suppress(Exception):
                    at = dt.datetime.fromisoformat(str(c.get("emitted_at"))).timestamp()
                    self.recall.note(str(m.get("slug")), "introduced", at)
        return ledger

    def overlay(self, person: dict[str, Any]) -> dict[str, Any]:
        """A file person's entry with what they said to Atin, when the file has nothing but their name (w14)."""
        return self.ledger.weekend.overlay(person) if self.ledger is not None else person

    async def show_met(self, text: str) -> None:
        """(w14) A final line that names a stranger Atin met: their person card, under the w4 rules."""
        if self.ledger is None:
            return
        try:
            named = self.ledger.weekend.named(text)
        except Exception as e:  # noqa: BLE001
            log("people_error", session=self.sid, error=repr(e))
            return
        for entry, heard in named:
            now = dt.datetime.now().timestamp()
            self.named_at[entry.slug] = now               # (w21) for the notes in the agents' turns
            shown = self.recall.take(entry.slug, heard, now)
            if shown is None and self.noted_due(entry.slug):   # (w21) the note is why: once a session
                shown = "mentioned"
                self.recall.note(entry.slug, shown, now)
            if shown is None:
                continue
            card = self.ledger.weekend.card(entry, shown)
            msg = message("card", id=self.new_id("c"), kind="person", text=card["text"],
                          person={**card["person"], **self.note_fields(entry.slug)},
                          heard=shown, heard_as=None, photo_url=None, emitted_at=now_local())
            if msg["person"].get("notes"):
                self.noted_carded.add(entry.slug)
            self.recall.shown(entry.slug, msg["id"])      # (d1) his rating of it brings the repeat to 10 minutes
            self.session.append(CARDS, msg)
            self.reactable.add(msg["id"])
            await self.publish(msg)
            log("person_card", session=self.sid, id=msg["id"], heard=shown, met=True)

    # notes on people (w21) -----------------------------------------------------------------------------------------

    def note_fields(self, slug: str) -> dict[str, Any]:
        """(w21) What a person card's `person` carries of their notes (`notes`, `notes_count`); nothing when off."""
        if self.notes is None or not slug:
            return {}
        try:
            return fnotes.person_fields(self.notes, slug)
        except Exception as e:  # noqa: BLE001 - a store that cannot be read costs the notes, never the card
            log("notes_error", session=self.sid, error=repr(e))
            return {}

    def noted_due(self, slug: str) -> bool:
        """(w21) Whether a person named has notes that no card of theirs in this session carried yet: then they are
        carded for them, once a session, even inside the w4 recall."""
        if self.notes is None or not slug or slug in self.noted_carded:
            return False
        try:
            return bool(self.notes.notes(slug))
        except Exception:  # noqa: BLE001
            return False

    def read_note(self, text: str, say_id: str) -> TypedNote | None:
        """(w21) A typed line that is a note about a person (`notes.read_typed`), with everyone its name may be.
        (w21 repair 2) A name nobody is known by is a new person only when `new_ok` ("Note on/about" and two or more
        capitalised words); otherwise the line is a note only about someone already known. Never a note on an agent
        (Familiar's own voices, or anyone the people file lists as an agent): such a line is the agents'. None: not a
        note, and the desk reads it as before w21."""
        if self.notes is None:
            return None
        try:
            note = fnotes.read_typed(text)
            if note is None or set(fledger.folded(note.name)) & set(AGENTS):
                return None
            weekend = self.ledger.weekend if self.ledger is not None else None
            found = fnotes.resolve(note.name, self.people, weekend, self.notes)
        except Exception as e:  # noqa: BLE001 - a note that cannot be read is a line to the agent, as before
            log("notes_error", session=self.sid, error=repr(e))
            return None
        if any(w.person is not None and fpeople.is_agent(w.person) for w in found):
            return None                                   # (w21 repair 2) words for an agent are the agents'
        if not found and not note.new_ok:
            return None
        return TypedNote(say_id, note, found)

    async def note_typed(self, action: TypedNote) -> None:
        """(w21) A note typed in CHAT. One person found: kept, and answered with their card; none: kept under a new
        `note-` slug, and answered so; several: kept nowhere, and answered by an `answer` card that asks which, then
        each one's card with `note_pick` (his words, for its NOTE key). The card that settles the line carries its
        ref. Off the record (`desk_act`) the note is kept at once and its cards wait for `ai_in`; a stop while off
        shows none. Only the note's id reaches the log."""
        assert self.notes is not None
        found = action.found
        who = found[0] if len(found) == 1 else fnotes.for_new(action.note.name) if not found else None
        if who is not None and action.row is None:
            try:
                action.row = await asyncio.to_thread(self.notes.add, slug=who.slug, name=who.name,
                                                     text=action.note.text, source="chat", session_id=self.sid,
                                                     say_id=action.id)
            except OSError as e:                          # a full disk: he is told it was not kept
                log("note_error", session=self.sid, error=repr(e))
                if not self.ai_out:
                    await self.show(NOTICE, NOTE_NOT_KEPT, **self.app_tags([action.id]))
                return
            log("note", session=self.sid, id=action.row["id"], source="chat")
        if self.ai_out or action.shown:
            return
        action.shown = True
        weekend = self.ledger.weekend if self.ledger is not None else None
        try:
            if who is not None:
                await self.show_note_card(fnotes.card(who, self.notes, self.people, weekend),
                                          **self.app_tags([action.id]))
                return
            await self.show(ANSWER, fnotes.which_text(action.note.name, len(found)), **self.app_tags([action.id]))
            for w in found[:fnotes.PICK_MAX]:
                await self.show_note_card(fnotes.card(w, self.notes, self.people, weekend),
                                          note_pick={"text": action.note.text})
        except Exception as e:  # noqa: BLE001 - the note is kept; a card that cannot be made costs itself
            log("notes_error", session=self.sid, error=repr(e))

    async def show_note_card(self, card: dict[str, Any], **fields: Any) -> str:
        """(w21) A person card that answers a note he typed: in the session's files and on every client, noted as
        that person's card (w4 recall), and never the room's (the deeper look does not list it)."""
        slug = str(card["person"]["slug"])
        msg = message("card", id=self.new_id("c"), kind="person", text=card["text"], person=card["person"],
                      heard=card["heard"], heard_as=None, photo_url=card["photo_url"], emitted_at=now_local(), **fields)
        self.unlisted.add(msg["id"])
        self.recall.note(slug, card["heard"], dt.datetime.now().timestamp())
        self.recall.shown(slug, msg["id"])                # (d1)
        if msg["person"].get("notes"):
            self.noted_carded.add(slug)
        self.session.append(CARDS, msg)
        self.reactable.add(msg["id"])
        self.remember_settled(msg)
        await self.publish(msg)
        return msg["id"]

    async def show_noted(self, text: str) -> None:
        """(w21) A final line that says the whole name (two words or more, any case) of someone only noted (a `note-`
        slug): their card, under the w4 recall, and once a session for their notes. Never for a name the people file
        or the people met have (the file wins); notes never loosen anyone else's matching."""
        if self.notes is None:
            return
        try:
            names = {slug: name for slug, name in self.notes.names().items() if slug.startswith(fnotes.SLUG)}
            hits = fnotes.names_in(text, names) if names else []
            weekend = self.ledger.weekend if self.ledger is not None else None
            hits = [slug for slug in hits if not fnotes.resolve(names[slug], self.people, weekend, None)]
        except Exception as e:  # noqa: BLE001
            log("notes_error", session=self.sid, error=repr(e))
            return
        for slug in hits:
            now = dt.datetime.now().timestamp()
            self.named_at[slug] = now
            shown = self.recall.take(slug, "mentioned", now)
            if shown is None and self.noted_due(slug):
                shown = "mentioned"
                self.recall.note(slug, shown, now)
            if shown is None:
                continue
            card = fnotes.card(fnotes.Who(slug, names[slug], fnotes.KIND), self.notes, None, None, shown)
            msg = message("card", id=self.new_id("c"), kind="person", text=card["text"], person=card["person"],
                          heard=shown, heard_as=None, photo_url=None, emitted_at=now_local())
            if msg["person"].get("notes"):
                self.noted_carded.add(slug)
            self.recall.shown(slug, msg["id"])            # (d1)
            self.session.append(CARDS, msg)
            self.reactable.add(msg["id"])
            await self.publish(msg)
            log("person_card", session=self.sid, id=msg["id"], heard=shown, noted=True)

    async def notes_for(self, text: str, carried: Any = ()) -> tuple[str, list[str]]:
        """(w21) The notes block of a request's user turn (the listener's, the composer's, the deeper look's): the
        notes of the people `text` names by their whole name or named in the last NOTES_NAMED_S, then of the people
        met today, then of the people file's roster, each note once a conversation (`carried`). The people are
        gathered here, on the loop; the store is read in a thread. ("", []) when nothing is new."""
        if self.notes is None:
            return "", []
        now = dt.datetime.now().timestamp()
        order = [s for t, s in sorted(((t, s) for s, t in self.named_at.items() if now - t <= NOTES_NAMED_S),
                                      reverse=True)]
        today = fclock.today()
        met = [e.slug for e in list(self.ledger.weekend.entries.values()) if any(
            str(n.get("when") or "").startswith(today) for n in e.notes)] if self.ledger is not None else []
        roster = [str(p["slug"]) for p in (self.people.people if self.people is not None else [])
                  if p.get("slug") and not fpeople.kept_apart(p)]
        notes, done = self.notes, list(carried)

        def build() -> tuple[str, list[str]]:
            return fnotes.block(notes, [*fnotes.names_in(text, notes.names()), *order, *met, *roster], done)

        return await asyncio.to_thread(build)

    def ledger_heard(self, msg: dict[str, Any]) -> None:
        """A final line of the room's, for the ledger; *(w22)* its boundary watch starts with the first one."""
        assert self.ledger is not None
        loop = asyncio.get_running_loop()
        span = (float(msg.get("audio_start") or 0.0), float(msg.get("audio_end") or 0.0))
        if self.ledger.heard(msg["id"], msg["text"], loop.time(), fclock.now(), span):
            self.ledger_schedule()                        # (w14) an introduction or a promise: read it shortly
        if self.ledger_watching is None:
            self.ledger_watching = loop.create_task(self.ledger_watch())
            self.tasks.append(self.ledger_watching)

    async def ledger_watch(self) -> None:
        """(w22) Every tick, one look for a conversation that broke up (never off the record, whose boundary is read
        once he is back). An error is logged once and never ends the watch."""
        failed = False
        while True:
            await asyncio.sleep(TICK_EVERY)
            if self.ledger is None or self.ai_out or self.stopping or self.stopped:
                continue
            try:
                done = self.stt_cuts_done if self.stt is not None else self.stt_cuts
                now = asyncio.get_running_loop().time()
                queued = self.ledger.tick(self.glow_clock(), now, self.stt_q.empty(), done)
                if queued or (self.ledger.bound and self.ledger_handle is None):   # or one a revive left to read
                    self.ledger_schedule()
            except Exception as e:  # noqa: BLE001 - the ledger never costs the session
                if not failed:
                    failed = True
                    log("ledger_error", session=self.sid, error=repr(e))

    def ledger_schedule(self) -> None:
        """The window's read, at the time it falls due (a few seconds after its last cue; *(w22)* at once for a
        conversation that broke up)."""
        if self.ledger_handle is not None:
            self.ledger_handle.cancel()
            self.ledger_handle = None
        due = self.ledger.due_at() if self.ledger is not None else None
        if due is None or self.stopping or self.stopped:
            return
        loop = asyncio.get_running_loop()
        self.ledger_handle = loop.call_later(max(0.0, due - loop.time()) + 0.05, self._ledger_fire)

    def _ledger_fire(self) -> None:
        self.ledger_handle = None
        if self.ledger_task is None or self.ledger_task.done():
            self.ledger_task = self.hub.spawn(self.ledger_run())

    async def ledger_run(self, *, force: bool = False) -> None:
        """One read of the window: its request (none while off the record), its rows, and at most one card, held by
        the ceiling or by the session (`off_record`). `force`: at the stop, whatever is open is read now."""
        ledger, reader = self.ledger, self.hub.ledger_reader
        if ledger is None or reader is None or self.stopped or (self.ai_out and not force):
            return
        loop = asyncio.get_running_loop()
        window = ledger.take(loop.time(), force=force)
        if window is not None and window.boundary:        # (w22) less what has been claimed as his words since
            window = fledger.without(window, self.not_room)
        try:
            if window is not None:
                await self._ledger_read(ledger, reader, window)
        finally:
            if not force and ledger.due_at() is not None:
                self.ledger_schedule()

    async def _ledger_read(self, ledger: fledger.SessionLedger, reader: fledger.Reader, window: fledger.Window) -> None:
        """A window's request and what it comes to. Every window taken leaves a `ledger.jsonl` row, read or not."""
        loop = asyncio.get_running_loop()
        text, row, error, card_id = None, None, None, None
        outcome = fledger.Outcome([], [], None, None, [], reason="off_record")
        mark = self.strike_mark()                         # (Merge's verifier at 9ea22921, N3d) a strike while it is out
        try:
            if not self.ai_out:                           # no request is made off the record, even at the stop
                try:
                    text, row, error = await asyncio.wait_for(asyncio.to_thread(
                        reader, self.realm, self.meta["agent"], fledger.prompt(window, ledger.cfg.selves),
                        self.ledger_out), fledger.CALL_WITHIN + 10)
                except Exception as e:  # noqa: BLE001 - a failed read costs its items, never the session
                    error = repr(e)
                silence = "off_record" if self.ai_out else None
                if self.struck_after(mark):               # (N3d) its window may hold the span: no rows, no card, no
                    log("ledger_struck", session=self.sid)   # reply kept; its request's numbers and spend stay
                    outcome = fledger.Outcome([], [], None, None, [], reason="struck")
                else:
                    outcome = ledger.apply(window, text, loop.time(), window.when or window.new[0].when, now_local(),
                                           error=error, silence=silence)
                if outcome.card is not None:
                    card_id = await self.show_ledger_card(outcome.card)
                    for r in outcome.met_rows + outcome.promise_rows:
                        if r.get("held") is None:
                            r["card_id"] = card_id
        except Exception as e:  # noqa: BLE001 - a reply the code cannot use costs its items, never the session
            log("ledger_error", session=self.sid, error=repr(e))
            outcome = fledger.Outcome(outcome.met_rows, outcome.promise_rows, None, outcome.held, outcome.dropped,
                                      reason="error", reply=text or "")
        try:
            fledger.write_rows(self.session.path, outcome, window, now_local(), ledger.cfg.model)
            if row is not None:
                self.session.append(REQUESTS, {**row, "card_id": card_id})
            if window.boundary:                           # (w22) a revived session reads on from here
                self.meta[fledger.UPTO] = max(float(self.meta.get(fledger.UPTO) or 0.0),
                                              max(h.end for h in window.new))
                self.session.write_meta()
        except OSError as e:                              # a full disk costs the record, never the session
            log("ledger_error", session=self.sid, error=repr(e))
        log("ledger", session=self.sid, met=len(outcome.met_rows), promises=len(outcome.promise_rows),
            card_id=card_id, held=outcome.held, dropped=[d["reason"] for d in outcome.dropped],
            reason=outcome.reason or (error and "error"), usd=round(float((row or {}).get("usd") or 0), 6),
            boundary=window.boundary or None, lines=len(window.new))
        if row is not None:
            self.spend += float(row.get("usd") or 0)
            await self.broadcast_status()
        if outcome.held == "gap":
            self.release_schedule()

    async def show_ledger_card(self, card: dict[str, Any]) -> str:
        """A ledger card: shown, its people noted as carded (w4 recall), and the items it shows late recorded as
        released (`ledger.jsonl`), so their rows read as shown."""
        card_id = await self.show("remember", card["text"], met=card["met"], promises=card["promises"])
        for m in card["met"]:
            self.recall.note(m["slug"], "introduced", dt.datetime.now().timestamp())
        late = card.get("late") or {}
        if late.get("met") or late.get("promises"):
            try:
                fledger.append_jsonl(self.session.path / fledger.READS_FILE,
                                     {"at": now_local(), "released": card_id, **late})
            except OSError as e:
                log("ledger_error", session=self.sid, error=repr(e))
            log("ledger_released", session=self.sid, card_id=card_id, met=len(late.get("met") or []),
                promises=len(late.get("promises") or []))
        return card_id

    def release_schedule(self) -> None:
        """Held items show once the gap has passed (on the record; `come_in` releases them when he is back)."""
        if self.release_handle is not None:
            self.release_handle.cancel()
            self.release_handle = None
        due = self.ledger.release_due() if self.ledger is not None else None
        if due is None or self.stopping or self.stopped or self.ai_out:
            return
        loop = asyncio.get_running_loop()
        self.release_handle = loop.call_later(max(0.0, due - loop.time()) + 0.05,
                                              lambda: self.hub.spawn(self.ledger_release()))

    async def ledger_release(self, *, force: bool = False) -> None:
        """The held items' card, when the ceiling allows it (`force`, at the stop: the gap aside); none off the
        record."""
        self.release_handle = None
        if self.ledger is None or self.ai_out or self.stopped:
            return
        try:
            card = self.ledger.release(asyncio.get_running_loop().time(), force=force)
            if card is not None:
                await self.show_ledger_card(card)
        except Exception as e:  # noqa: BLE001 - a held card costs itself, never the session
            log("ledger_error", session=self.sid, error=repr(e))
        if not force:
            self.release_schedule()

    async def ledger_finish(self) -> None:
        """At the stop: a read under way ends, then whatever window is still open is read, *(w22)* the conversation
        under way among them: End is its boundary."""
        if self.ledger_handle is not None:
            self.ledger_handle.cancel()
            self.ledger_handle = None
        if self.ledger is not None:
            try:
                self.ledger.close("end")
            except Exception as e:  # noqa: BLE001
                log("ledger_error", session=self.sid, error=repr(e))
        if self.ledger_task is not None and not self.ledger_task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.ledger_task), FINISH_TIMEOUT)
            except Exception as e:  # noqa: BLE001
                log("ledger_error", session=self.sid, error=repr(e))
        async def every_window() -> None:                 # a burst is read in turn: every window still open
            while self.ledger is not None and self.ledger.due_at() is not None:
                before = self.ledger.taken
                await self.ledger_run(force=True)
                if self.ledger.taken == before:
                    return
        try:
            await asyncio.wait_for(every_window(), FINISH_TIMEOUT)
        except Exception as e:  # noqa: BLE001
            log("ledger_error", session=self.sid, error=repr(e))
        if self.release_handle is not None:
            self.release_handle.cancel()
            self.release_handle = None
        await self.ledger_release(force=True)             # what the gap still holds shows before `stopped`

    # speech on accept ----------------------------------------------------------------------------------------------

    def restore_proposals(self) -> None:
        """A revived session's proposals as the files left them: each one a client was sent stays reactable and the
        ones that spoke are remembered. (Atin, Dec 5) The server sends no `speak`: a proposal left open by an older
        server is not reopened and no speech is owed, and the card's `say_aloud` lines are remembered as before."""
        events = self.session.rows(EVENTS)
        unsent = unsent_proposals(self.session)
        self.spoken = {e["proposal_id"] for e in events if e.get("kind") == "speak" and "proposal_id" in e}
        self.aloud = {str(e["line_id"]): str(e.get("card_id")) for e in events      # (w16, F61) cards said aloud
                      if e.get("kind") == "speak" and "line_id" in e}
        self.spoken |= set(self.aloud)
        self.pending_speak = []
        for prop in self.session.rows(PROPOSALS):
            pid = prop.get("id")
            if isinstance(pid, str) and pid not in unsent:
                self.reactable.add(pid)

    def claim_proposal(self, pid: str) -> dict[str, Any] | None:
        """Take an open proposal out of play, with no I/O: whoever holds the claim closes it, exactly once."""
        prop = self.proposals.pop(pid, None)
        handle = self.expiries.pop(pid, None)
        if handle is not None:
            handle.cancel()
        return prop

    async def close_proposal(self, pid: str, reason: str) -> bool:
        """Close an open proposal once, with its reason. False when it was not open."""
        if self.claim_proposal(pid) is None:
            return False
        await self.event("proposal_closed", proposal_id=pid, reason=reason, sent=True)
        return True

    async def close_all(self, reason: str) -> None:
        """Claim every open proposal before any I/O, then record each close: nothing that races the writes (a react,
        an expiry timer) can close one of them another way."""
        claimed = [pid for pid in list(self.proposals) if self.claim_proposal(pid) is not None]
        for pid in claimed:
            await self.event("proposal_closed", proposal_id=pid, reason=reason, sent=True)

    async def react(self, conn: Conn, target_id: str, verdict: str, via: str | None, ref: str | None = None) -> None:
        if ref is not None and ref in self.reacts_by_ref:
            # (w7) Sent again (the client has had no answer): answered with the event recorded for it, to this client
            # alone; nothing is recorded or carried twice.
            await conn.send(self.reacts_by_ref[ref])
            return
        if target_id not in self.reactable:
            await conn.send(error(UNKNOWN_ID, f"no card or proposal {target_id!r} was sent in this session",
                                  **({"ref": ref} if ref is not None else {})))
            return
        # The outcome is decided on arrival and the proposal claimed before any await: a keep is timely or not by
        # when it was received, and nothing racing it (an expiry, a second react, a stop) can close it too.
        # Only `keep` accepts (Say it) and only `dismiss` closes: a rating or a stop on a proposal never speaks it.
        prop = self.proposals.get(target_id) if verdict in ("keep", "dismiss") else None
        outcome = None
        if prop is not None:
            if verdict == "dismiss":
                outcome = "dismissed"
            elif self.stopping or self.stopped:
                outcome = None                            # a stopping session speaks nothing; `stopped` closes it
            elif dt.datetime.now().astimezone() <= dt.datetime.fromisoformat(prop["expires_at"]):
                outcome = "accepted"
            else:
                outcome = "expired"
            if outcome is not None:
                self.claim_proposal(target_id)
        # (w7) From the look-up above to here there is no await, so two sends of one ref never both get this far. A
        # write that fails raises, with the ref still unknown: the client gets no answer and its next send is recorded.
        detail = {"target_id": target_id, "verdict": verdict, "via": via, **({"ref": ref} if ref is not None else {})}
        recorded = self.record("react", **detail)
        if verdict != "dismiss":                          # (d1) a person he rated may card again after 10 minutes
            self.recall.engage(target_id)
        if ref is not None:
            self.reacts_by_ref[ref] = recorded
        await self.send_event(recorded, detail)
        if target_id in self.glows:
            self.keep_glow(target_id, verdict, via)
        if outcome is not None:                           # (Dec 5) an accepted proposal is closed, never spoken
            await self.event("proposal_closed", proposal_id=target_id, reason=outcome, sent=True)
        if target_id in self.attended_cards and self.attendance is not None:
            try:                                          # (w14) his answer to a confirmation: keep, or not me
                self.attendance.kept(self.attended_cards[target_id], verdict, fclock.now())
            except OSError as e:
                log("attended_error", session=self.sid, error=type(e).__name__)
            return                                        # about the record, never the room: not the listener's
        about = self.about(target_id)
        if (self.listener is not None and not self.stopping and not app_card(about)
                and target_id not in self.glows           # (w14) an afterglow is not the listener's card either
                and target_id not in self.direct_ids      # (w16) nor a direct question's answer
                and target_id not in self.digest_ids      # (w18) nor the conversation digest's card
                and (about or {}).get("kind") != fpages.CARD_KIND    # (w14) a talk page's card is the server's
                and (about or {}).get("kind") not in NIGHT_KINDS):   # (w14) nor Phosphor's night cards
            if about and target_id in self.unquoted:      # (w13) written before names were taken back: not quoted
                about = {k: v for k, v in about.items() if k != "text"}
            self.lis_q.put_nowait(("react", (target_id, verdict, via, about)))

    def about(self, target_id: str) -> dict[str, str] | None:
        """What a react is about, for the listener's next request (w5): the card's kind (`person` included) or `say`
        for a proposal or the line spoken from it, and its text. The model never sees ids, and a person card is never
        in its conversation."""
        for m in reversed(self.history):
            if m.get("id") == target_id and m.get("type") in ("card", "proposal"):
                return {"kind": str(m.get("kind") or "say") if m["type"] == "card" else "say",
                        "text": str(m.get("text") or "")}
        return None

    async def say_aloud(self, conn: Conn, card_id: str, ref: str | None) -> None:
        """(w16, F61) His press of SAY OUT LOUD on one of the session's cards: its own text as written, and nothing
        else, goes out as a `speak` to every client (`id` a line of its own, `card` the card's, `ref` his press's) for
        its phone to voice now. Speech only ever starts on that press. Refused to the sender alone (a `say_aloud`
        with `error`) with the switch off, from any client but the session's phone, for a card it never sent or of
        another kind, off the record and while stopping. In talk mode too: a press is an ask (the Captain, Dec 3,
        2:05 PM, F63). Never owed: a phone not there to take it at once never says it."""
        card = self.sent_card(card_id)
        reason = ("off" if not self.hub.say_cards else "producer" if conn is not self.producer
                  else "stopped" if self.stopping or self.stopped else "off_record" if self.ai_out
                  else ("unknown_id" if card is None
                                                 else "not_aloud" if card.get("kind") not in ALOUD_KINDS
                                                 or not spoken_text(str(card.get("text") or "")) else None))
        said = {"ref": ref} if ref is not None else {}
        if reason is not None or card is None:
            log("say_aloud_refused", session=self.sid, id=card_id, reason=reason)
            await conn.send(message(SAY_ALOUD, id=card_id, error=reason, **said))
            return
        agent = card["agent"] if card.get("agent") in fcanon.AGENTS else self.meta["agent"]
        text = spoken_text(str(card["text"]))   # the words the card shows; never a URL or a hidden citation
        speak = message("speak", id=self.new_id("a"), card=card_id, agent=agent, text=text, emitted_at=now_local(),
                        **said)
        async with self.lock:
            self.history.append(speak)
            for c in self.recipients():
                if not await c.send(speak) and c is not self.producer:
                    self.remove_viewer(c, failed=True)
        self.aloud[speak["id"]] = card_id
        self.spoken.add(speak["id"])                      # its phone's `spoken` receipt is taken
        await self.event("speak", card_id=card_id, line_id=speak["id"], at=speak["emitted_at"])

    async def catch_up(self, conn: Conn) -> None:
        """A producer that resumed missed what happened while it was away: (w14) the cards held for it, then the
        proposals still open (a closed one is simply not among them) and the session's mode, both before any owed
        speech so it is voiced in the right mode; *(w14)* and the newest energy reading with his answer to it, if
        any; *(w13)* and where the session's voices stand now. *(w15, review R6)* The no-AIs asks no answer has met,
        each the same event as when it was raised (`asks_due`)."""
        async with self.lock:
            await self.send_held(conn)
            for ask in self.asks_due():
                if ask["id"] in self.held_sent or ask["id"] in self.asks_sending:
                    continue                              # sent to it since it attached, or its own send comes next
                sent = await conn.send(ask)
                if sent:
                    self.held_sent.add(ask["id"])
                self.took_ask(ask, sent)
            now = dt.datetime.now().astimezone()
            for prop in list(self.proposals.values()):
                if dt.datetime.fromisoformat(prop["expires_at"]) > now:
                    await conn.send(prop)
            newest = next(reversed(self.energy_shown.values()), None)   # (w14) the newest reading and his answer
            if newest is not None:
                await conn.send(fenergy.wire(newest))
                if str(newest["id"]) in self.energy_answers:
                    await conn.send(self.energy_answers[str(newest["id"])])
            # (w13) Every correction of the session's voices at once, so the lines the phone kept follow one it was
            # away for. Sent to it alone and not written: the events it sums up are in events.jsonl already.
            voices = self.voices.now()
            if voices is not None:
                await conn.send(message("event", id=self.new_id("v"), kind="speakers", at=now_local(), **voices))
            await conn.send(self.status_msg())
            if self.strikes:                              # (d3; Merge, train 91, item 4) a phone away at a strike, or
                for row in self.session.rows(EVENTS):     # back after a restart, strikes its own copy now (after the
                    if row.get("kind") == fstrike.EVENT:  # status that turns it on); a second time changes nothing
                        await conn.send(row)
            for m in self.listener_now():
                await conn.send(m)

    async def deliver_pending(self, conn: Conn) -> None:
        """Speech accepted while the producer was away, once, to the producer that resumed before the proposal's
        `expires_at` and (w16, CO1) within `--proposal-ttl` of the keep (`owed_until`); later it is stale and
        dropped."""
        while self.pending_speak:
            if self.silent():                             # checked before every dispatch: a boundary met mid-delivery
                self.pending_speak.clear()                # cancels the rest
                return
            speak, expires_at = self.pending_speak.pop(0)
            period = self.silence                         # the uninterrupted on-the-record casual period
            if dt.datetime.now().astimezone() > dt.datetime.fromisoformat(expires_at):
                log("speak_stale", session=self.sid, id=speak["id"])
            elif await conn.send(speak):
                self.session.append(DELIVERIES, {"proposal_id": speak["id"], "delivered_at": now_local()})
            else:
                if period == self.silence and not self.silent():  # a cancelled send is never owed again
                    self.pending_speak.insert(0, (speak, expires_at))
                return

    def silent(self) -> bool:
        """No speech may go out now: talk mode, off the record, or stopping; (w20) or his `spoken` `never`."""
        return (self.mode != "casual" or self.ai_out or self.stopping or self.stopped
                or self.mixer.get("spoken") == fmixer.NEVER)

    async def archive_clock(self) -> None:
        """(w18) While the session is open, its files go to the archive every `EVERY_S` of wall time from its start
        (or its revival), read off the wall clock so a pause of the machine counts (`familiar.archive_live`); its stop
        sends the last copy (`end_session`). Never awaited by anything live: each copy is the shipper's own task."""
        archive = self.hub.archive
        if archive is None:
            return
        due = time.time() + farchive_live.EVERY_S
        while True:
            await asyncio.sleep(max(0.0, min(farchive_live.LOOK_S, due - time.time())))
            if self.stopping or self.stopped:
                return
            if time.time() >= due:
                due = time.time() + farchive_live.EVERY_S
                archive.ship(self.session.path, self.sid, "open")

    async def talk_signal_clock(self) -> None:
        """(w16) Looks at the programme every few seconds while the session lives (`talk_signal_look`). A look that
        fails costs itself, never the session."""
        wait = min(ftalk_signal.FIRST_S, ftalk_signal.EVERY_S)   # a session opened in a talk gets its card at once
        while True:
            await asyncio.sleep(wait)
            wait = ftalk_signal.EVERY_S
            if self.stopping or self.stopped:
                continue
            try:
                await self.talk_signal_look(fclock.now())
            except Exception as e:
                log("talk_signal_error", session=self.sid, error=repr(e))

    async def talk_signal_look(self, at: dt.datetime) -> None:
        """(w16) One card for each talk that has started and is still on (`familiar.talk_signal`), once a talk, on
        the record only (off the record it waits: it comes when he is back while the talk is on; the record is looked
        at as the card goes out, `show_on_record`); a card sent with no
        phone attached is kept for its return (`publish`). *(w18)* The clock never ends talk mode: a talk he started
        (START on its card) and has not ended gets one "Still in" card 5 minutes after its end as the programme has it
        now (`talk_still`), and nothing else changes. *(w22 T1)* While the room says a talk is on (or one is being
        introduced), a slot that opens gets no card yet (for 10 minutes at most, when the room hears no talk begin
        since it opened: `room_talk.overdue`), and the clock asks no "Still in": the room's own cards say when a talk
        begins and ends (`room_look`)."""
        carded = self.talk_cards()
        programme = await asyncio.to_thread(fprogramme.current)
        self.room_programme = programme
        carded.update(ftalk_signal.ends(programme.items, carded))   # a talk moved since its card: its end now
        self.room_bound(programme)
        holding = self.room_holds(starting=True)
        due = ftalk_signal.due(programme.items, at, carded)
        held = [t for t in due if holding and not froom.overdue(t, at, self.room_starts)]   # 10 min at most
        for talk in held:
            if talk.id not in self.room_held:             # logged once a talk: why no card came at its slot
                self.room_held.add(talk.id)
                log("talk_signal", session=self.sid, step="held", talk=talk.id, room=self.room.state)
        for talk in [t for t in due if t not in held]:
            carded[talk.id] = talk.until
            card = await self.show_on_record(NOTICE, ftalk_signal.text(talk), signal=ftalk_signal.signal(talk))
            if card is None:      # a LEAVE landed during the read, between two cards or while this one waited its
                carded.pop(talk.id, None)                       # turn to go out: its card comes when he is back
                break
            log("talk_signal", session=self.sid, step="carded", talk=talk.id, card=card)
        if self.mode == "talk" and self.talk_said is not None:
            self.talk_until = carded.get(self.talk_said) or self.talk_until
            if self.talk_until is not None and ftalk_signal.over(self.talk_until, at) and not self.room_holds():
                await self.talk_still(programme)
        await self.room_look()

    async def talk_still(self, programme: fprogramme.Programme) -> None:
        """(w18) The talk he started is 5 minutes past its end and its START is still in force: one `notice` asks
        whether he is still in it ("Still in <talk>? Tap END when it's over."), with that talk's `signal`, so the
        phone draws END under it. Once a talk a session (a revived one reads its cards file); on the record only (off
        the record it comes when he is back, while the START holds). The mode stays: only his END, or his START of
        another talk, ends it (Atin, Dec 3: "I should be able to mark when a talk starts and ends")."""
        talk = self.talk_said
        if self.talk_stilled is None:
            self.talk_stilled = ftalk_signal.stilled(self.session.rows(CARDS))
        if talk is None or talk in self.talk_stilled:
            return
        found = next((s for s in programme.items if s.id == talk), None)
        if found is not None:
            title, signal = ftalk_signal.name(found), ftalk_signal.signal(found)
        else:                                             # gone from the programme: named as its card named it
            sig = next((c["signal"] for c in reversed(self.session.rows(CARDS)) if isinstance(c.get("signal"), dict)
                        and c["signal"].get("talk") == talk), {})
            title = str(sig.get("title") or "")
            signal = {"talk": talk, "title": title,
                      "ends_at": self.talk_until.isoformat() if self.talk_until is not None else sig.get("ends_at")}
        self.talk_stilled.add(talk)
        card = await self.show_on_record(NOTICE, ftalk_signal.still_text(title), signal=signal,
                                         holds=lambda: self.mode == "talk" and self.talk_said == talk)
        if card is None:                                  # off the record, or stopping: asked when he is back; or
            self.talk_stilled.discard(talk)               # his END (or another START) came while it waited: never
            return
        log("talk_signal", session=self.sid, step="still in", talk=talk, card=card)

    # the room decides when a talk begins and ends (w22 T1) ------------------------------------------------------------

    def start_room(self, loop: asyncio.AbstractEventLoop) -> None:
        """(w22 T1) The session's room (`familiar.room_talk`): a revived session takes its word up from its last
        `room_talk` event, and who set the mode in force from its last `mode` event."""
        self.room, self.room_q = froom.Room(), asyncio.Queue()
        self.room_reader = froom.reader(self.hub.room_listener)
        if self.room_reader is not None:
            self.room_reader.set_out(self.ai_out)         # a session revived off the record reads nothing yet
        t = self.room_t()
        events = self.session.rows(EVENTS)
        self.room.restore(events, t, fclock.now(), froom.at_from(self.meta.get("room_tapped_at")),
                          froom.at_from(self.meta.get("room_bound_end_at")))
        last = next((e for e in reversed(events) if e.get("kind") == "mode"), None)
        self.mode_by = "room" if last is not None and last.get("by") == "room" else "tap"
        if self.mode == "talk":
            self.mode_t = t
        self.room_quiet_from(events, t)
        try:
            self.room_end_rehold(events, t)
        except Exception as e:                            # costs the held end, never the session
            log("room_talk_error", session=self.sid, error=repr(e))
        fprogramme.room_says(self.sid, froom.words(self.room))
        self.tasks.append(loop.create_task(self.room_worker()))
        log("room_talk", session=self.sid, step="started", mode=froom.mode(), reader=getattr(
            self.room_reader, "by", None), state=self.room.state)

    def room_quiet_from(self, events: list[dict[str, Any]], t: float) -> None:
        """(w22 T1) A revived session keeps the room's quiet after his last tap (the verifier of d6991621, item 8):
        his newest tap under `QUIET_S` ago, placed that long before `t`: his newest `mode` event (not the room's, not
        the clock's), or `session.json`'s `room_tapped_at` when newer (a tap that changed no mode writes no event)."""
        his = next((e for e in reversed(events) if e.get("kind") == "mode" and e.get("by") not in ("room", "clock")),
                   None)
        if self.room is None:
            return
        ages = []
        for when in (his.get("at") if his is not None else None, self.meta.get("room_tapped_at")):
            with contextlib.suppress(TypeError, ValueError):
                if when:
                    ages.append((dt.datetime.now().astimezone() - dt.datetime.fromisoformat(str(when))).total_seconds())
        age = min((a for a in ages if a >= 0), default=None)
        if age is not None and age < froom.QUIET_S:
            self.room.tapped_t = t - age

    def room_end_rehold(self, events: list[dict[str, Any]], t: float) -> None:
        """(w22 T1, `on`) A revived session takes up an end the room held (Astra on 6f109394, item 2: it lived in memory
        only, and a revive during the 7 minutes left him in talk mode for good): the room's last word is a close on
        applause or thanks, no `mode` event came after it, he is in talk mode naming a talk, and no tap of his came
        after its cue (`room_tapped_at`). Held again from `t`, the revive: the 7 minutes without talk count from there
        (the room heard nothing while it was down; late is the safe side). The slot bound's end (`bound`) is held
        again as live holds it: only from the next applause or thanks the room hears (-18)."""
        room = self.room
        if room is None or not froom.switches() or room.state != "between":
            return
        said = [i for i, e in enumerate(events) if e.get("kind") == froom.EVENT and e.get("state") in froom.STATES]
        while said and events[said[-1]].get("record_only") is True:
            # Recorded only, never acted on live: an introduction that cancelled a reopen (its talk not begun: the
            # close above it held on), or the end a new talk's start confirmed, its talk's own event lost to a restart
            # between the two (nothing to hold: the talk above it is what live held; Astra on 97821f90, item 3).
            said.pop()
        last = said[-1] if said else None
        if last is None or events[last].get("state") != "between" or events[last].get("by") not in ("applause",
                                                                                                    "thanks"):
            return
        bound = events[last].get("bound") is True         # the slot bound's end never switches on the clock, after a
        #                                                   revive too (Astra on 6cd37167, item 1): held for a real end
        if any(e.get("kind") == "mode" for e in events[last + 1:]):
            return
        close = events[last]
        with contextlib.suppress(TypeError, ValueError):
            # Live, a tap drops an end held when the close was decided, never one decided after it (a START of the
            # same talk between the cue and that read): against `decided_at` where it has one (Astra on 094a03fc, 3).
            tapped, cue = self.meta.get("room_tapped_at"), close.get("decided_at") or close.get("at")
            if tapped and cue and dt.datetime.fromisoformat(str(tapped)) >= dt.datetime.fromisoformat(str(cue)):
                return
        self.talk_cards()                                 # the START in force (his or the room's), taken up
        if self.mode != "talk" or self.talk_said is None or room.since_t is None:
            return
        change = froom.Change("between", room.since_t, room.since or fclock.now(), str(close["by"]), "talk",
                              bound=bound)
        self.room_end_owed = (change, self.talk_said, None if bound else t)
        log("room_talk", session=self.sid, step="end_held_again", talk=self.talk_said)

    def room_t(self) -> float:
        """(w22 T1) Now on the room's clock: seconds of the session's stored audio."""
        return self.next_sample / float(self.meta.get("sample_rate") or 16000)

    def room_line(self, msg: dict[str, Any]) -> None:
        """(w22 T1) A final line of the room's (Atlas's): its cues, and the window the reads read."""
        if self.room is not None:
            at = ftalks.line_time(msg, self.capture) or fclock.now()
            self.room_heard(str(msg.get("text") or ""), float(msg.get("audio_end") or 0.0), at, window=True)

    def room_heard(self, text: str, t: float, at: dt.datetime, window: bool) -> None:
        """(w22 T1) A line of the room's: its cues go to the room, and a read is queued when one is due. Never while
        off the record or stopping. A failure costs the line's cues, never the line."""
        if self.room is None or self.room_q is None or self.ai_out or self.stopping:
            return
        try:
            for change in self.room.heard(text, t, at, self.room_programme, window):
                self.room_q.put_nowait(replace(change, taps=self.room_taps))
            self.room_bound_end_kept()
            if window:
                self.room_newest = max(t, self.room_newest or t)
                self.room_read_due(t)
        except Exception as e:
            log("room_talk_error", session=self.sid, error=repr(e))

    def room_bound_end_kept(self) -> None:
        """(w22 T1, `on`) The real end the room heard after the slot bound's end (`Room.bound_end_t`), kept in
        `session.json` (`room_bound_end_at`, talk clock) as it is heard or dropped, so a revive holds the bound's end
        from it as live does (Astra on 094a03fc, item 2). Written only when it changes."""
        room = self.room
        if room is None:
            return
        kept = room.at_of(room.bound_end_t).isoformat(timespec="seconds") \
            if room.bounded and room.bound_end_t is not None else None
        if self.meta.get("room_bound_end_at") == kept:
            return
        if kept is None:
            self.meta.pop("room_bound_end_at", None)
        else:
            self.meta["room_bound_end_at"] = kept
        try:
            self.session.write_meta()
        except OSError as e:                              # this server's room still has it
            log("meta_unwritten", session=self.sid, error=type(e).__name__)

    def room_read_due(self, t: float) -> None:
        """(w22 T1) A read queued at `t` when one is due there and none is queued or under way."""
        if self.room_reading or self.room is None or self.room_q is None or self.room_reader is None \
                or self.ai_out or self.stopping or not self.room.due(t):
            return
        self.room_reading = True
        self.room_q.put_nowait(t)

    async def room_worker(self) -> None:
        """(w22 T1) The room's changes and reads, one at a time and in order. Each costs itself, never the session."""
        assert self.room_q is not None
        try:
            while True:
                item = await self.room_q.get()
                try:
                    if isinstance(item, froom.Change):
                        await self.room_act(item)
                    else:
                        await self.room_read(float(item))
                except Exception as e:
                    log("room_talk_error", session=self.sid, error=repr(e))
                    if not isinstance(item, froom.Change) and self.room is not None:
                        with contextlib.suppress(Exception):   # a read that threw waits its interval like any
                            self.room.schedule(float(item))     # other, never queued again at once by the catch-up
                finally:
                    if not isinstance(item, froom.Change):
                        self.room_reading = False
                        if self.room_newest is not None:  # lines that came while it read (a burst, a phone's
                            self.room_read_due(self.room_newest)   # backlog): one read at the newest, if due
        finally:
            fprogramme.room_says(self.sid, None)          # the models hear nothing of a room no session hears

    def room_over_ceiling(self) -> bool:
        """(w22 T1) Whether the room's reads cost `MAX_USD_HOUR` in the last hour: no more until they cost less."""
        now = time.monotonic()
        self.room_spent = [(a, usd) for a, usd in self.room_spent if now - a < 3600]
        return sum(usd for _, usd in self.room_spent) >= froom.MAX_USD_HOUR

    async def room_read(self, t: float) -> None:
        """(w22 T1) One read (trigger `room_talk`): a `listener` request whose one call is the reader's, its row in
        requests.jsonl (what it said of the room, never the room's words), the spend, and what it changes. A read
        that ran across his leave changes nothing."""
        room = self.room
        assert room is not None
        if self.ai_out or self.stopping or self.room_over_ceiling():
            room.schedule(t)
            return
        went_out = self.went_out
        rid = await self.listener_thinking(froom.TRIGGER, None)
        if self.ai_out or self.went_out != went_out or self.stopping or self.stopped:   # his leave during that await:
            held = "stopped" if self.stopping or self.stopped else "off_record"        # no request goes out
            await self.listener_done(rid, "held", held, None, None, None, [])
            room.schedule(t)
            return
        read = await asyncio.to_thread(self.room_reader.read, room.window(t), t)
        held = "stopped" if self.stopping or self.stopped else \
            "off_record" if self.ai_out or self.went_out != went_out else None
        row = {**read.row(now_local()), "step": "read", "listener_id": rid, "card_id": None, "proposal_id": None}
        with contextlib.suppress(OSError):
            self.session.append(REQUESTS, row)
        self.spend += read.usd
        self.room_spent.append((time.monotonic(), read.usd))
        outcome = "held" if held else "pass" if read.ok else "error"
        await self.listener_done(rid, outcome, held, None if read.ok or held else read.reason, None, None, [row])
        if held is not None:
            room.schedule(t)
            return
        with contextlib.suppress(Exception):              # the programme as it stands (a session's first minutes
            self.room_programme = await asyncio.to_thread(fprogramme.current)   # come before the clock's first look)
        changes, taps = room.read(read, self.room_programme), self.room_taps
        for change in changes:
            await self.room_act(replace(change, taps=taps))
        self.room_bound_end_kept()
        await self.room_end_settle()

    async def room_act(self, change: froom.Change) -> None:
        """(w22 T1) The room's word moved: the `room_talk` event, the models' clock note, and (not for his own tap)
        what the session does about it (`room_offer`). A change the room has moved past while it waited for the
        worker (a newer one already recorded: his tap, a read's own change) is dropped, never recorded after it."""
        if self.room is not None and not self.room.take(change):
            log("room_talk", session=self.sid, step="stale", state=change.state, by=change.by, talk=change.talk)
            return
        if change.state == "talk" and change.by not in ("tap", froom.RESUMED) and not change.record_only:
            # (a reopened talk began before; -24: a talk begun on reads alone is the record's: it lapses no START,
            # caps no held slot, and drops no held end)
            self.room_starts = [*self.room_starts[-19:], change]
            # (on) A talk begun while an end was held (the next speaker, or a co-author called up after mid-talk
            # applause): the end switches nothing, his talk mode stays, and the new talk is offered ("Now in"), as is
            # any talk begun while a talk is in force (the verifier of 83735234, FEI).
            self.room_end_owed = None
        if change.by == "tap":
            self.room_end_owed = None                     # his tap wins
        if self.room is not None:
            fprogramme.room_says(self.sid, froom.words(self.room))
        said = await self.event(froom.EVENT, **change.event())
        if self.talks is not None:                        # (w22 T1b) records, pages and talk cards follow the room
            self.talks.room_event(said)
        log("room_talk", session=self.sid, step="change", state=change.state, was=change.was, by=change.by,
            talk=change.talk, t=round(change.t, 1))
        if change.by == "tap" or change.record_only:      # (K4b) an end the next talk's start confirmed, or a
            return                                        # reopen an introduction cancelled: the record only
        if change.taps != self.room_taps and change.state == "between":
            # A tap of his came after the room heard an end (while it waited for the worker, or while its event went
            # out): his word speaks for the talk he is in, and the end goes no further; the record keeps it (Astra
            # on dd83abe9: a same-talk START during a close's publish, the close then owed and switching him later).
            # A start goes on: owed in his quiet, offered after it, as for a start made after his tap (a tap that
            # changed nothing, a repeat START or END while casual, never moves the room: the verifier of a86d4d4c,
            # R22g, which lost the next talk's "Now in").
            log("room_talk", session=self.sid, step="tapped_over", state=change.state, by=change.by)
            return
        await self.room_offer(change)

    async def room_offer(self, change: froom.Change) -> None:
        """(w22 T1) A start or end the room heard: within `QUIET_S` of his tap, owed (`room_look` offers it after, if
        the room still says it); else its card, or under `on` the switch."""
        if self.room is None or self.stopping:
            return
        if self.room.quiet(self.room_t()):
            self.room_owed = change
            log("room_talk", session=self.sid, step="quiet", state=change.state)
            return
        self.room_owed = None
        if change.by == froom.RESUMED:                    # the same talk went on: he never left it (an end held
            self.room_end_owed = None                     # for this is dropped; no card of a talk begun)
            log("room_talk", session=self.sid, step="resumed", talk=change.talk)
        elif change.state == "talk":
            await self.room_started(change)
        elif change.state == "between":
            await self.room_ended(change)

    async def room_started(self, change: froom.Change) -> None:
        """(w22 T1) The room heard a talk begin. In it already (his START names that talk): nothing. Else a `notice`
        with a START of its own (`signal` `room-<n>`, good until the room hears a later talk begin): "A talk has
        started: <talk>. START?", or "Now in <talk>?" while his START names another; under `on` the room switches
        to it as well, and the card says so. Its slot's "Scheduled now" card is not shown after it."""
        in_force = self.talk_said if self.mode == "talk" else None
        if in_force is not None and change.talk is not None and self.talk_ref(in_force) == change.talk:
            return
        carded, shown = self.talk_cards(), self.room_cards()
        room_id, now = froom.next_id(shown), fclock.now()
        # (on) The room switches him into talk mode (or names the talk when his talk mode names none), never from one
        # talk to another: with a talk in force, a talk it hears begin is an offer, as under `offer` (the Captain,
        # Dec 5, 9:47 AM: an introduction inside a talk, a co-author called up, must not relabel his talk unasked).
        switch = froom.switches() and in_force is None
        text = froom.switched_text(change.title, True) if switch else \
            froom.now_text(change.title) if in_force is not None else froom.offer_text(change.title)
        shown[room_id], carded[room_id] = change.talk, now + dt.timedelta(seconds=froom.HOLD_S)
        slot = change.talk is not None and change.talk not in carded
        if slot:
            found = self.room_programme.by_id(change.talk) if self.room_programme is not None else None
            carded[change.talk] = found.until if found is not None else None
        card = await self.show_on_record(
            NOTICE, text, signal=froom.signal(room_id, change.title, now, change.talk),
            holds=lambda: self.room is not None and self.room.in_talk() and self.room.since_t == change.t)
        if card is None:                                  # off the record, or the room moved on while it waited
            shown.pop(room_id, None)
            carded.pop(room_id, None)
            if slot:
                carded.pop(change.talk, None)
            if not self.stopping and self.ai_out:
                self.room_owed = change                   # offered when he is back, if the room still says it
            return
        if switch:
            # (on) The card went out (a slow link can take a while): a tap of his, his leave, or the room moving on
            # meanwhile wins, and the room switches only if it still may then (the verifier of d6991621, item 5).
            room = self.room
            if room is None or room.quiet(self.room_t()) or not room.in_talk() or room.since_t != change.t \
                    or self.ai_out or self.stopping or self.stopped:
                log("room_talk", session=self.sid, step="switch_held", card=card, room_id=room_id, talk=change.talk)
                return
            await self.set_mode("talk", room_id, by="room")
        log("room_talk", session=self.sid, step="offered" if not switch else "switched", card=card, room_id=room_id,
            talk=change.talk)

    async def room_ended(self, change: froom.Change, settled: bool = False) -> None:
        """(w22 T1) The room heard a talk end. With his START in force: "Still in <talk>?" with END (`talk_still`),
        or under `on` the room switches to casual and says so; an end heard by reads alone (no applause, no thanks:
        a panel or a discussion reads as conversation) only asks. Talk mode that names no talk is asked about after
        an hour of conversation instead (`room_look`). Under `on` the switch waits (`room_end_owed`, `room_end_settle`)
        until the room has heard no talk for `PENDING_S` since the close (mid-talk applause, then the room turned to
        itself, may close a talk that goes on: the verifier of f0f537b8, on item 2, and of 83735234, FEI and FE2a)."""
        if self.mode != "talk" or self.talk_said is None:
            return
        # (on) An end from the programme's clock (`Room.bound`), heard by no cue, asks, as an end by reads alone: a
        # reopened talk that truly runs past the next slot's start is never switched out of on the clock (the
        # verifier of 91c567f8, finding 1: 7 minutes read as conversation after it, an exercise, switched him
        # mid-talk). (-18) It is held too, from the next applause or thanks the room hears (`Room.bound_end_t`): the
        # talk's real end then switches him as any heard end does (the verifier of c2d6ec8a, END1 and END2).
        if froom.switches() and change.by != "read" and (settled or not change.bound):
            if not settled:
                closed_t = change.decided_t if change.decided_t is not None else self.room_t()
                self.room_end_owed = (change, self.talk_said, closed_t)
                log("room_talk", session=self.sid, step="end_held", talk=self.talk_said)
                return
            title = next((str(c["signal"].get("title") or "") for c in reversed(self.session.rows(CARDS))
                          if isinstance(c.get("signal"), dict) and c["signal"].get("talk") == self.talk_said), "")
            await self.set_mode("casual", self.talk_said, by="room")
            await self.show_on_record(NOTICE, froom.switched_text(title, False))
            return
        if froom.switches() and change.bound and not settled:
            self.room_end_owed = (change, self.talk_said, None)   # no clock yet: waits for the room to hear an end
            log("room_talk", session=self.sid, step="end_held_for_cue", talk=self.talk_said)
        programme = self.room_programme or await asyncio.to_thread(fprogramme.current)
        await self.talk_still(programme)

    async def room_end_settle(self) -> None:
        """(w22 T1, `on`) An end held until the room has heard no talk for `PENDING_S` (`Room.no_talk_since`: since
        the close, and since its newest read of a talk): then, while the room still says it and his mode is still the
        talk it ends, the switch to casual goes. Nothing else settles it: not an introduction, not the next slot's
        start (a talk that goes on, or one interrupted, keeps his talk mode; the verifier of 83735234, FEI and FE2a),
        and never off the record (the room hears nothing then). Dropped when the room moves on (a reopen, a talk
        begun: offered, never switched), at a tap of his, or once his mode is no longer that talk's."""
        held, room = self.room_end_owed, self.room
        if held is None or room is None:
            return
        change, talk, closed_t = held
        if room.state != "between" or room.since_t != change.t or self.mode != "talk" or self.talk_said != talk:
            self.room_end_owed = None
            return
        if closed_t is None:                              # (-18) the slot bound's end: from the real end heard since
            closed_t = room.bound_end_t if room.bounded else None
            if closed_t is None:
                return
        t = self.room_t()
        if self.ai_out or not room.no_talk_since(closed_t, t):
            return
        if room.quiet(t) and not self.stopping:
            # Kept through his quiet and settled at the first look after it, as live owes an end decided in the
            # quiet and offers it then (a revive's hold, after a START of the same talk before the read that
            # closed it: Astra on 78dbb77d, item 1). A tap of his after the hold drops it (`room_tap_again`).
            return
        self.room_end_owed = None
        if self.stopping:
            return
        await self.room_ended(change, settled=True)

    def room_tap_again(self) -> None:
        """(w22 T1) A tap of his, before anything of it is awaited, whatever it changes (one that changes no mode too:
        an END after the room's own switch to casual reached the phone late) is his word: the room is quiet for
        `QUIET_S` and nothing it held (a reopen, an end, an offer) goes on (the verifier of f0f537b8 and Astra, on
        item 3). The quiet is kept in `session.json` (`room_tapped_at`), so a revive keeps it after a tap that wrote no
        `mode` event (Astra on 98e9db7c, item 3)."""
        self.room_owed = self.room_end_owed = None
        self.room_taps += 1                               # a change the room made before it is never offered
        if self.room is not None:
            self.room.tapped_t, self.room.closed = self.room_t(), None
            self.meta["room_tapped_at"] = now_local()
            try:
                self.session.write_meta()
            except OSError as e:                          # the quiet still holds for this server's session
                log("meta_unwritten", session=self.sid, error=type(e).__name__)

    async def room_look(self) -> None:
        """(w22 T1) At each look of the talk clock: a start or end his tap's quiet held back, once it has passed and
        while the room still says it; and talk mode naming no talk, asked about once a run after `NO_TALK_S` of
        conversation the room heard."""
        room = self.room
        if room is None or self.stopping:
            return
        t = self.room_t()
        owed = self.room_owed
        if owed is not None and not room.quiet(t) and not self.ai_out:
            if room.state == owed.state and room.since_t == owed.t:
                await self.room_offer(owed)
            else:
                self.room_owed = None
        await self.room_end_settle()                      # a held end in a room too quiet to read
        if self.mode == "talk" and self.talk_said is None and self.mode_t is not None and not self.room_asked \
                and room.talking_since is not None and room.hearing(t) and not room.quiet(t) \
                and t - max(room.talking_since, self.mode_t) >= froom.NO_TALK_S:
            self.room_asked = True
            card = await self.show_on_record(NOTICE, froom.NO_TALK_TEXT,
                                             holds=lambda: self.mode == "talk" and self.talk_said is None)
            if card is None:
                self.room_asked = False
            else:
                log("room_talk", session=self.sid, step="no_talk_asked", card=card)

    async def room_tapped(self, stay: str) -> None:
        """(w22 T1) His tap changed the mode: the room says what he said, at once (`by` `tap`), and is quiet for
        `QUIET_S`; nothing it owed is offered."""
        if self.room is None:
            return
        self.room_owed = None
        talk = self.talk_ref(self.talk_said) if stay == "talk" else None
        found = self.room_programme.by_id(talk) if talk is not None and self.room_programme is not None else None
        change = self.room.tap(stay, self.room_t(), fclock.now(), talk, ftalk_signal.name(found) if found else "")
        if change is not None:
            await self.room_act(change)

    def room_bound(self, programme: fprogramme.Programme) -> None:
        """(w22 T1) A reopened talk ends at the next slot's start (`Room.bound`) before the clock looks at the slots,
        so that slot's card is never held for the talk the room took it for, whether or not a line came since; its
        change goes to the room's worker like any other. Never off the record or stopping (the room hears nothing)."""
        if self.room is None or self.room_q is None or self.ai_out or self.stopping:
            return
        try:
            for change in self.room.bound(self.room_t(), programme):
                self.room_q.put_nowait(replace(change, taps=self.room_taps))
        except Exception as e:
            log("room_talk_error", session=self.sid, error=repr(e))

    def room_holds(self, starting: bool = False, hearing_only: bool = False) -> bool:
        """(w22 T1) Whether the room, hearing (a read answered in the last `HEARING_S`), says a talk is on, so the
        clock's cards wait: a slot's "Scheduled now" (`starting`: also while an introduction waits for its reads)
        and the clock's "Still in". `hearing_only`: whether it is hearing at all."""
        room = self.room
        if room is None or not froom.on() or not room.hearing(self.room_t()):
            return False
        return hearing_only or room.in_talk() or (starting and room.start is not None)

    def room_cards(self) -> dict[str, str | None]:
        """(w22 T1) The room cards this session showed (`room-<n>` -> the programme talk it named), read from its
        cards file the first time (a revived session)."""
        if self.room_shown is None:
            self.room_shown = froom.room_ids(self.session.rows(CARDS))
        return self.room_shown

    def talk_cards(self) -> dict[str, dt.datetime | None]:
        """(w16) The talks this session carded, each with its end (as carded, then as the programme has it at each
        look). Read from its cards file the first time (a revived session), when a START still in force is taken up
        again: talk mode whose last `mode` event names its talk and until when (and whether NEVER was his mode before
        it, `never`)."""
        if self.talk_carded is None:
            self.talk_carded = ftalk_signal.carded(self.session.rows(CARDS))
            if self.talk_carded and self.mode == "talk" and self.talk_said is None:
                last = next((e for e in reversed(self.session.rows(EVENTS)) if e.get("kind") == "mode"), None)
                said, until = (last.get("talk"), ftalk_signal.when(last.get("until"))) if last is not None \
                    and last.get("mode") == "talk" else (None, None)
                if isinstance(said, str) and until is not None:
                    self.talk_said, self.talk_until, self.talk_never = said, until, last.get("never") is True
        return self.talk_carded

    def talk_revived(self) -> None:
        """(w16, Astra on 5733b04e) A revived session takes up the START in force at once, before any message: a
        NEVER sent before the first look must find it to clear it. And in his attended record: the stop closed his
        visit (`stopped`), so the talk he started, when it is still on, is his again by his word from where that visit
        ended. Never for a session asked to end (it reopens only to take its audio), nor for a talk the clock moved
        his START to before w18 (not his word; *(w18)* the clock moves no START now)."""
        if not ftalk_signal.on():
            return
        self.talk_cards()
        modes = [e for e in self.session.rows(EVENTS) if e.get("kind") == "mode"]
        last = modes[-1] if modes else None
        taps = [e["tapped_at"] for e in modes if isinstance(e.get("tapped_at"), str)]
        if taps and self.mode_at is None:                 # the taps that made them: none taken twice if sent again
            self.mode_at, self.mode_taps = taps[-1], taps[-MODE_TAPS:]
        if self.talk_said is None or self.talks is None or self.meta.get("end_asked"):
            return
        if last is None or last.get("by") in ("clock", "room") or self.talks.signalled is not None:   # (w22 T1)
            # the room's switch is the room's, never his START in the record, revived or not
            return
        now = fclock.now()
        ref = self.talk_ref(self.talk_said)               # (w22 T1) a room card's: the talk it named, if any
        found = next((t for t in self.talks.day.on(now) if t.ref == ref), None)
        if found is not None:
            said = self.attendance.said_before(found) if self.attendance is not None else None
            if said is None:                              # no visit of it yet: from the event that started it
                said = min(now, ftalks.wall_to_talk(last.get("at")) or now).timestamp()
            self.talks.signal(found, said)

    def talk_tapped(self, at: dt.datetime | None) -> dt.datetime:
        """(w16, Astra on 5733b04e) When he tapped, on the talk clock: the tap's own time (`at`, the phone's) when it
        came and is not after now, else now. A tap kept offline and sent late is his at the moment he made it."""
        now = fclock.now()
        if at is None:
            return now
        return min(now, at + (now - dt.datetime.now().astimezone()))   # the phone's clock is the wall's

    def talk_signalled(self, mode: str, talk: str | None = None,
                       at: dt.datetime | None = None, own: bool = True) -> tuple[dict[str, Any], bool]:
        """(w16) The mode changed, or his tap named a talk: what the `mode` event says of it. `talk` is the talk of
        the card whose START or END key he tapped (none from the Menu, or an older phone); `at` when he tapped
        (`talk_tapped`).

        Talk mode that names a talk this session carded, still on (or under 5 minutes over) when he tapped, is his
        START for it (`talk`, `until`: that talk's scheduled end; *(w18)* the clock never ends it, `talk_still`)
        and, when it is a talk of the programme, he is in it from his tap by his own word (`SessionTalks.signal`: his
        attended record's visit begins there; off the record it begins when he is back, `Attendance.tick`; a talk
        over since his tap, the phone away, is written whole, `talk_was`). Talk mode that names none is the Menu's
        Spoken lines NEVER: it holds until he changes it, whatever talk is on (Merge's verifier on 31639640). Casual is
        his END when a talk was started, or when the talk named is the one he is found in (`talk_left`).

        The event's fields (`talk`, `until`), and whether his word changed where he is (the records look at once).
        *(w22 T1)* `own` false: the room switched it (`on`), which is not his word: his attended record is untouched."""
        self.talk_until = self.talk_said = None
        if not ftalk_signal.on():
            return {}, False
        tapped, said, moved = self.talk_tapped(at), {}, False
        if mode != "talk":
            return self.talk_left(talk, tapped) if own else ({"talk": talk} if talk is not None else {}, False)
        if self.talk_on(talk, tapped):
            self.talk_until, self.talk_said, said["talk"] = self.talk_cards()[talk], talk, talk
            ref = self.talk_ref(talk)                     # (w22 T1) a room card's: the talk it named, if any
            found = next((t for t in self.talks.day.on(tapped) if t.ref == ref), None) \
                if self.talks and own else None
            if found is not None and found.on(fclock.now()):
                self.talks.signal(found, tapped.timestamp())
                moved = True
            elif found is not None:                       # it ended since his tap: the record is written whole
                self.talk_past = (found, tapped)          # (`talk_was`, by `set_mode`)
            said["until"] = self.talk_until.isoformat()
        return said, moved

    def talk_left(self, talk: str | None, tapped: dt.datetime, only: bool = False) -> tuple[dict[str, Any], bool]:
        """(w16) His END in his attended record, at his tap: the visit in the talk he started ends there, or the one
        in the talk named when he is found in it; a visit already closed at the talk's end is moved back to his tap
        (`Attendance.left_earlier`). `only`: the END names a talk whose START is not in force, so it ends that talk
        and no other. The event's `talk`, and whether his word changed where he is."""
        said: dict[str, Any] = {"talk": talk} if talk is not None else {}
        if self.talks is None:
            return said, False
        ref = self.talk_ref(talk)                         # (w22 T1) a room card's: the talk it named, if any
        was = self.talks.signalled[0] if self.talks.signalled is not None else None
        if only and was is not None and was.ref != ref:
            was = None
        there = self.attendance.current[0] if self.attendance is not None and self.attendance.current else None
        if was is not None or (ref is not None and there is not None and there.ref == ref
                               and (self.talks.signalled is None or not only)):
            self.talks.signal(None, tapped.timestamp())
            if self.attendance is not None:
                self.attendance.leave(tapped.timestamp())
            said.setdefault("talk", (was or there).ref)
            return said, True
        if ref is not None and self.attendance is not None:
            self.attendance.left_earlier(ref, tapped.timestamp())
        return said, False

    def talk_on(self, talk: str | None, at: dt.datetime) -> bool:
        """(w16) Whether `talk` is a talk this session carded that a START can name at `at`: still on, or within the
        5 minutes after its end in which its card still offers START (one grace on both sides; the verifier of
        5733b04e, item 12). *(w22 T1)* A room card's START holds until the room hears a later talk begin (its newest
        card's alone), and a scheduled talk's, past its clock, until the room hears a talk begin after the one it
        heard for that slot (`room_talk.start_good`), while the room is hearing."""
        end = self.talk_cards().get(talk) if talk is not None and ftalk_signal.on() else None
        if end is None:
            return False
        if froom.is_id(talk):
            return not ftalk_signal.over(end, at) and talk == froom.newest(self.room_cards())
        if not ftalk_signal.over(end, at):
            return True
        found = self.room_programme.by_id(talk) if self.room_programme is not None else None
        return found is not None and self.room_holds(hearing_only=True) and froom.start_good(found, self.room_starts)

    def talk_ref(self, talk: str | None) -> str | None:
        """(w22 T1) The programme talk a START names: a room card's, the talk its introduction named (None when it
        named none); else the talk itself."""
        return self.room_cards().get(talk) if froom.is_id(talk) else talk

    async def talk_was(self, talk: ftalks.Talk, tapped: dt.datetime) -> None:
        """(w16) He started `talk` at `tapped` and it has ended since: its visit, written whole (`Attendance.late`)."""
        if self.attendance is None or self.stopping:
            return
        try:
            for record, visit in self.attendance.late(talk, tapped.timestamp(), self.ai_out):
                await self.confirm_attended(record, visit)
        except Exception as e:                            # the records cost themselves, never the mode
            self.talks_failed("attended_error", e)

    async def set_mode(self, mode: str, talk: str | None = None, at: dt.datetime | None = None,
                       tap: str | None = None, by: str = "tap") -> None:
        """The session's mode, from the phone's `mode` message; *(w18)* never from the clock. *(w16)* `talk`: the
        talk of the card whose START or END key sent it; `at`: when he tapped, when the message said (else now);
        `tap`: that time as the phone sent it, kept as `mode_at` and told in a `status` whatever the tap changed, so
        the phone knows this tap was taken (Astra on 5733b04e: a `status` from before it must not confirm it); a tap
        this session took already (`mode_taps`) changes nothing, sent again in whatever order.

        The same mode again (a tap sent again after a dropped link) changes nothing, unless it starts another carded
        talk a START can name, ends the talk he is found in, or is talk mode that names no talk while a START is in
        force (the Menu's NEVER, chosen during a talk he started). Talk mode that names a talk no START could name
        when he tapped changes nothing either: NEVER is the Menu's, never a card's. *(w18)* A START tapped in time and
        delivered after its talk is over (the phone away) is taken as any START: the clock would not have ended it. An
        END that names a talk whose START is not in force (he started another since, or chose NEVER since) is his
        record's alone. And an END on a talk he started from NEVER returns him to NEVER, not to casual (the verifier
        of 5733b04e, item 10): the mode he was in before START.

        *(w22 T1)* `by`: `tap` (his message; the room hears it at once, `room_tapped`) or `room` (FAMILIAR_ROOM_TALK
        `on`: the room switched it, and the `mode` event says `by` `room`). `status.mode_by` says which. With the
        room's switch on, one END always returns him to casual: never to NEVER."""
        if tap is not None and tap in self.mode_taps:     # a tap taken already, sent again (its `status` was lost):
            await self.broadcast_status()                 # nothing twice, whichever tap it is (Astra on a1c1574b: a
            return                                        # START sent again after its END must not start it again)
        if tap is not None:
            self.mode_at, self.mode_taps = tap, [*self.mode_taps[-(MODE_TAPS - 1):], tap]
        if by == "tap":
            # (w22 T1) His word, whatever it changes, and before any await: nothing the room held (an end, an offer, a
            # reopen) acts on the mode this tap sets while its event goes out (Astra on 98e9db7c, item 2).
            self.room_tap_again()
        again, moved = False, False
        try:
            self.talk_cards()                             # a revived session's START in force, before it is compared
            signals = ftalk_signal.on()
            if mode == "talk" and talk is not None and signals and not self.talk_on(talk, self.talk_tapped(at)):
                again = True                              # a START no card can make now: nothing
            elif mode == "casual" and talk is not None and signals and self.mode == "talk" \
                    and talk != self.talk_said:
                _, moved = self.talk_left(talk, self.talk_tapped(at), only=True)
                again = True                              # an END of a talk not in force: his record alone
            elif mode == self.mode:
                again = talk == self.talk_said or (mode == "casual" and talk is None)
        except Exception as e:
            log("talk_signal_error", session=self.sid, error=repr(e))
            again = mode == self.mode
        if again:
            if moved and not self.stopping:
                await self.talk_tick(fclock.now())
            if tap is not None:
                await self.broadcast_status()
            return
        # END on a talk he started from NEVER: talk mode with no talk again. *(w22 T1)* Not with the room's switch
        # on: one END always leaves talk mode for casual, whoever started it and whether or not a talk was named
        # since (Captain's ruling, Dec 5, 1:16 AM: "Never two ENDs").
        one_end = froom.on()
        back = not one_end and mode == "casual" and self.talk_never and self.talk_said is not None \
            and talk == self.talk_said
        stay = "talk" if back else mode
        changed, self.mode, before = stay != self.mode, stay, self.talk_said
        never = not one_end and (self.talk_never if before is not None else (not changed and mode == "talk"))
        said, moved, self.talk_past = {}, False, None
        try:
            said, moved = self.talk_signalled(mode, talk, at, own=by == "tap")
        except Exception as e:                            # the programme's files never cost a change of mode
            log("talk_signal_error", session=self.sid, error=repr(e))
        self.talk_never = never and self.talk_said is not None
        if back:
            said = {"ended": said.get("talk") or before}
        elif self.talk_never:
            said["never"] = True                          # a START taken in NEVER: where his END returns
        if tap is not None:
            said["tapped_at"] = tap
        if by == "room":
            said["by"] = "room"                           # (w22 T1) the room switched it
        if changed or self.talk_said != before:
            self.mode_by = by
            if stay == "talk" and changed:
                self.mode_t, self.room_asked = self.room_t(), False
        if changed:
            self._tell_listener()
            if stay == "talk":
                self.silence += 1
                self.pending_speak.clear()                # talk mode: owed speech is cancelled, not delivered later
        if changed or moved or self.talk_said != before:   # the last `mode` event says what is in force (a revive)
            # Written before any await: a tap landing while the proposals close (one event each) writes its own
            # after this one, never before (Astra on 6f109394, item 1: a stale talk event restored at a revive).
            await self.event("mode", mode=stay, **{k: v for k, v in said.items() if v})
        if changed and stay == "talk" and self.mode == "talk":
            await self.close_all("talk_mode")
        if by == "tap" and (changed or self.talk_said != before):
            await self.room_tapped(stay)                  # (w22 T1) his word is the room's at once
        if moved and not self.stopping:
            await self.talk_tick(fclock.now())            # his word reaches the talk's record now, not a tick later
        if self.talk_past is not None:
            past, self.talk_past = self.talk_past, None
            await self.talk_was(*past)
        if changed or self.talk_said != before or tap is not None:   # `status`: the talk whose START is in force
            await self.broadcast_status()

    async def set_decide(self, by: str) -> None:
        """(w13) Who decides from now on (`decide`): the listener answers what is in force; the event records that."""
        if by == self.decide_asked:
            return
        self.decide_asked = by
        self._tell_listener()
        await self.event("decide", by=self.decide_by)
        await self.broadcast_status()

    async def on_spoken(self, conn: Conn, msg: dict[str, Any]) -> None:
        """The producer's receipt that it voiced a speak: only the producer sends it, always with both times."""
        if conn.role != "producer" or conn is not self.producer:
            await conn.send(error(BAD_MESSAGE, "only the audio producer reports `spoken`"))
            return
        started, ended = spoken_time(msg.get("started_at")), spoken_time(msg.get("ended_at"))
        if started is None or ended is None or ended < started:
            await conn.send(error(BAD_MESSAGE, "`spoken` needs started_at and ended_at, local ISO 8601 times with "
                                               "their offsets, the end not before the start"))
            return
        pid = msg.get("id")
        if pid not in self.spoken:
            await conn.send(error(UNKNOWN_ID, f"no speak {pid!r} went out in this session"))
            return
        said = {"card_id": self.aloud[pid], "line_id": pid} if pid in self.aloud else {"proposal_id": pid}   # F61
        await self.event("spoken", **said, started_at=msg["started_at"], ended_at=msg["ended_at"])

    # audio ---------------------------------------------------------------------------------------------------------

    def schedule_ack(self) -> None:
        if self.ack_handle is None and not self.stopped:
            loop = asyncio.get_running_loop()
            self.ack_handle = loop.call_later(ACK_DELAY, lambda: self.hub.spawn(self.flush_ack()))

    async def flush_ack(self) -> None:
        self.ack_handle = None
        n = self.next_sample
        await asyncio.get_running_loop().run_in_executor(None, _fsync, self.session.path / "audio.pcm")
        self.acked = max(self.acked, n)
        if self.producer is not None and await self.producer.send(message("ack", samples=n)):
            self.producer_acked = n
        if asyncio.get_running_loop().time() - self.last_status >= STATUS_EVERY:
            await self.broadcast_status()

    async def on_audio(self, conn: Conn, first: int, pcm: bytes) -> None:
        if self.stopping or self.stopped:
            return                                        # a finalized session takes no more audio
        if self.ai_out:
            return                                        # unstored and unheard
        if self.realm == "company" and not self.consented:
            if not self.consent_warned:
                self.consent_warned = True
                await conn.send(error(CONSENT_REQUIRED, "a company session takes no audio before consent"))
            return
        n = self.next_sample
        end = first + len(pcm) // 2
        if first > n:
            await conn.send(message("need", from_sample=n))
            return
        if end > n:
            pcm = pcm[(n - first) * 2:]
            if self.strikes:                              # (d3) audio sent late from inside a span struck: silence
                pcm = fstrike.zero_new(pcm, n, self.strikes, int(self.meta.get("sample_rate") or 16000))
            self.session.append_audio(pcm, sync=False)
            self.next_sample = end
            self.backlog.arrived(asyncio.get_running_loop().time(), n, end)
            self.arrivals.append((time.time(), end))      # (d3) when each stretch of audio came: a strike's start
            if self.stt is not None:
                self.stt_q.put_nowait((pcm, n))
            gap = self.capture.received(end, fclock.now().timestamp()) if self.capture is not None else None
            if gap is not None:                           # (w14) the phone recorded nothing for a while (a killed app)
                try:                                      # written for every reader, sent to no one; never stops audio
                    self.record(fcapture.GAP_EVENT, samples=gap[0], seconds=gap[1])
                    log("capture_gap", session=self.sid, samples=gap[0], seconds=gap[1])
                except OSError as e:
                    log("capture_gap_unwritten", session=self.sid, error=type(e).__name__)
            if self.capture_held:
                self.settle_lines()                       # (w14) settled: the lines it held are timed now
        self.schedule_ack()

    # controls ------------------------------------------------------------------------------------------------------

    async def consent(self, note: str | None) -> None:
        self.consented = True
        self.consent_warned = False
        await self.event("consent", **({"note": note} if note else {}))
        await self.broadcast_status()

    def _tell_listener(self) -> None:
        if self.meter is not None:                        # (w14) a reading waiting on its model gives up off the record
            self.meter.set_out(self.ai_out)
        if self.glow is not None:
            self.glow.set_out(self.ai_out)                # (w14) an afterglow call under way gives up while out
        self.ledger_out.set() if self.ai_out else self.ledger_out.clear()
        setter = getattr(self.listener, "set_out", None)
        if setter is not None:
            setter(self.ai_out)
        if self.talk_writer is not None:                  # (w14) a talk card's call waiting out a backoff gives up
            self.talk_writer.set_out(self.ai_out)
        if self.room_reader is not None:                  # (w22 T1) a room read queued for a thread sends nothing
            self.room_reader.set_out(self.ai_out)         # once he is off the record (checked before its call)
        set_mode = getattr(self.listener, "set_mode", None)   # (w6) talk mode asks no composer for a line
        if set_mode is not None:
            set_mode(self.mode)
        set_decide = getattr(self.listener, "set_decide", None)   # (w13) who decides; without it, the model
        try:
            by = set_decide(self.decide_asked) if set_decide is not None else DECIDE_BY[0]
        except Exception as e:                            # never stops off the record, a switch or a start
            log("listener_error", session=self.sid, error=repr(e))
            by = self._deciding()                         # the switch did not happen: what is still in force,
            self.decide_asked = by                        # and it is not tried again behind his back
        self.decide_by = by if by in DECIDE_BY else DECIDE_BY[0]
        self._tell_cards()

    def _tell_cards(self) -> None:
        """(w18) His `cards`, to the listener; `normal` changes nothing there. (w19) And his `deep`, the deeper look's
        own dial."""
        for name, value in (("set_cards", self.cards), ("set_deep", self.deep_dial),
                            *((f"set_{k}", v) for k, v in self.mixer.items())):   # (w20) the Mixer's four
            setter = getattr(self.listener, name, None)
            if setter is not None:
                try:
                    setter(value)
                except Exception as e:                    # never stops off the record, a switch or a start
                    log("listener_error", session=self.sid, error=repr(e))

    async def set_prefs(self, cards: str | None = None, deep: str | None = None, **mixer: Any) -> None:
        """(w18) His `cards` and (w19) his `deep` from now on (the producer's `prefs`; None, or a value not known,
        leaves one as it is): kept in session.json, so a resume or a revived session keeps them, told to the listener,
        and recorded as one `prefs` event with those that changed. (w20) `mixer`: the Mixer's four the same way, with
        FAMILIAR_MIXER on (`familiar.mixer`); `spoken` `never` also closes the lines offered and cancels speech owed,
        as talk mode does."""
        changed: dict[str, Any] = {}
        if cards in CARDS_PREFS and cards != self.cards:
            self.cards = self.meta["cards"] = changed["cards"] = cards
        if deep in DEEP_PREFS and deep != self.deep_dial:
            self.deep_dial = self.meta["deep"] = changed["deep"] = deep
        for name, value in (fmixer.taken(mixer) if self.hub.mixer else {}).items():
            if value != self.mixer.get(name):
                self.mixer[name] = self.meta[name] = changed[name] = value
        if not changed:
            return
        try:
            self.session.write_meta()
        except OSError as e:                              # the setting still holds for this server's session
            log("meta_unwritten", session=self.sid, error=type(e).__name__)
        self._tell_cards()
        if changed.get("spoken") == fmixer.NEVER:         # (w20) no line is offered from now on: none open stays,
            self.silence += 1                             # and owed speech is cancelled, not delivered later
            self.pending_speak.clear()
            await self.close_all(SPOKEN_NEVER)
        try:
            await self.event("prefs", **changed)
        except OSError as e:                              # a full disk costs the record, never the setting
            log("event_unwritten", session=self.sid, kind="prefs", error=type(e).__name__)

    def nudge_deep(self, reason: str) -> None:
        """(w19) The quick tier signalled a moment (a card of the room's listener shown, a line it offered to say): the
        deeper look comes soon when FAMILIAR_DEEP_TRIGGER is on (`listener.Engine.deep_nudge`)."""
        nudge = getattr(self.listener, "deep_nudge", None)
        if nudge is not None:
            try:
                nudge(reason)
            except Exception as e:                        # never stops a card
                log("listener_error", session=self.sid, error=repr(e))

    def deep_held(self) -> str | None:
        """(w18) Why the deeper look may not begin now, beside off the record (which neither feeds nor ticks it): the
        session is stopping, End was asked (`familiar stop`, or an ended recording's upload: what is left is its
        audio coming in), or a no-AIs ask waits for his answer."""
        if self.stopping or self.stopped:
            return "stopped"
        if self.meta.get("end_asked"):
            return "end_asked"
        if self.meta.get("ended") is True:
            return "ended"
        return "no_ais_ask" if self.asks else None

    def seed_deep(self) -> None:
        """(w18) What the session showed and spent before this listener began (a revived session's): the deeper look
        repeats none of its cards that are the room's (`tell_shown`), and its looks of the last hour count toward the
        ceiling. Nothing is read when the look is off."""
        if getattr(getattr(self.listener, "engine", None), "deep", None) is None:
            return
        try:
            for row in self.session.rows(CARDS)[-fdeep.CARDS_KEPT:]:
                self.tell_shown(row, False)
            spent = getattr(self.listener, "deep_spent", None)
            if spent is not None:
                spent([r for r in self.session.rows(REQUESTS) if r.get("trigger") in (DEEP, HIGHLIGHT)])   # (w22 H)
        except Exception as e:                            # never stops a start
            log("listener_error", session=self.sid, error=repr(e))

    def _deciding(self) -> str:
        """(w13) Who the listener says decides now; the model when it cannot say."""
        state = getattr(self.listener, "decide_state", None)
        try:
            by = (state() or {}).get("decide_by") if state is not None else None
        except Exception as e:
            log("listener_error", session=self.sid, error=repr(e))
            by = None
        return by if by in DECIDE_BY else DECIDE_BY[0]

    async def go_out(self, viewer: bool = False, *, reason: str | None = None, by: str | None = None,
                     heard: str | None = None, requested_at: dt.datetime | None = None) -> None:
        """Off the record. (w15) For his LEAVE on a no-AIs card (`reason` no_ais) the event also says who heard the
        request (or `schedule`), the words, when it was asked and the talk. (w16) `viewer`: a viewer took it off."""
        if self.ai_out:
            if reason == frules.NO_AIS and not viewer and self.out_reason != frules.NO_AIS:
                await self.leave_while_out(by, heard, requested_at)
            return
        self.ai_out = True                                # first, and synchronously: the next frame is discarded
        self.out_reason = reason
        self.end_asks(answered=reason == frules.NO_AIS)   # (review R6) any leave ends every ask held
        detail = ({"reason": frules.NO_AIS} | self.no_ais_detail(by or "tap", heard, requested_at)
                  if reason == frules.NO_AIS else {})
        if detail:
            self.heard_upto = self.next_sample
            self.watch.clear()
        if viewer:                                        # (w16) the phone hears on until it knows: its words drop
            self.viewer_pauses = [*self.viewer_pauses[-49:], (time.time(), None)]
            self.keep_viewer_pauses()
        if self.glow_tracker is not None and self.glow_pause_at is None:
            self.glow_pause_at = self.next_sample / self.meta["sample_rate"]   # (w14) a conversation boundary
        self.silence += 1
        self.went_out += 1
        self.energy_boundary("off_record")
        self.pending_speak.clear()                        # off the record: owed speech is cancelled
        self.out_since = asyncio.get_running_loop().time()
        paused = getattr(self.listener, "paused_at", None)   # (w13) the words up to here are ones he has obliged
        if paused is not None:
            try:
                paused(self.next_sample / self.meta["sample_rate"])
            except Exception as e:                        # never stops going off the record
                log("listener_error", session=self.sid, error=repr(e))
        self._tell_listener()                             # a request backing off to retry gives up now
        if self.stt is not None:
            self.stt_q.put_nowait(CUT)                    # the words before the pause are transcribed now
            self.stt_cuts += 1
        if self.ledger is not None:                       # (w22) a conversation boundary for the ledger too
            self.ledger.pause(self.next_sample / self.meta["sample_rate"], self.stt_cuts)
        await self.event("ai_out", samples=self.next_sample, **detail)
        self.rules_now()                                  # (w15) a no-AIs leave holds at once, memory and records
        # (w12) A key said alone keeps waiting: the words just before the pause, transcribed now, may be its own. What
        # it asks for once filled or out of time is held until he is back.
        await self.close_all("off_record")
        await self.converse.close("off_record")          # (w22 C) a guest's conversation ends with the record
        await self.more_cut("off_record")                 # (w13) one still being written is kept for a repeat
        await self.broadcast_status()

    async def leave_while_out(self, by: str | None, heard: str | None, requested_at: dt.datetime | None) -> None:
        """(w15; the Merge Captain's verification of 09eea77a, item 3) His LEAVE on a no-AIs card that lands while the
        session is already off without a reason (a viewer's plain pause, crossing it): the session takes the reason
        and records his LEAVE as an `ai_out` of its own, so only his tap brings it back (a viewer's `ai_in` is ignored),
        a revive keeps the reason, and its gap runs from here. The off stretch itself still runs from the first
        `ai_out` (every reader pairs an `ai_out` with the next `ai_in`)."""
        self.out_reason = frules.NO_AIS
        detail = {"reason": frules.NO_AIS} | self.no_ais_detail(by or "tap", heard, requested_at)
        if by == "schedule" and (key := ask_key(detail)) is not None:
            self.schedule_asked.add(key)                  # answered, as a LEAVE on the record answers it
        self.end_asks(answered=True)
        self.heard_upto = self.next_sample
        self.watch.clear()
        await self.event("ai_out", samples=self.next_sample, **detail)
        self.rules_now()
        await self.broadcast_status()

    def no_ais_detail(self, by: str, heard: str | None, requested_at: dt.datetime | None,
                      talk: frules.Talk | None = None) -> dict[str, Any]:
        """(w15) A no-AIs request's fields, on its card's event (`no_ais_ask`), his LEAVE's `ai_out` and his STAY's
        `no_ais_stay`: who heard it, the words, when it was asked and the talk it is about (`talk.until`: the phone
        confirms BACK ON THE RECORD before it)."""
        at = requested_at or dt.datetime.now().astimezone()
        if talk is None and by == "schedule":             # his answer to the schedule's card: the marked talk
            talk = next((t for t in self.marked_at(at) if t.no_ais), None)
        talk = talk or self.talk_at(at)
        detail: dict[str, Any] = {"by": by if by in frules.BYS else "tap",
                                  "talk": talk.as_dict() if talk is not None else None}
        if heard:
            detail["heard"] = heard[:frules.HEARD_MAX]
        if requested_at is not None:
            detail["requested_at"] = requested_at.astimezone().isoformat(timespec="milliseconds")
        return detail

    def asked_off_record(self, asked: dt.datetime | None) -> bool:
        """(w15, the Captain's fix 2) Whether the request a no-AIs answer names was made off the record: its time
        (else now) inside a span the server knows, from an `ai_out` to its `ai_in` in the session's events (one still
        open included) or a viewer's pause (`viewer_pauses`), widened by VIEWER_EDGE_S before and ASK_LAG_S after.
        Events that cannot be read: off, so no words are kept."""
        wall = (asked or dt.datetime.now().astimezone()).timestamp()
        spans = list(self.viewer_pauses)
        try:
            spans += off_walls(self.session.rows(EVENTS))
        except (OSError, ValueError) as e:
            log("rules_error", session=self.sid, error=repr(e))
            return True
        return any(a - VIEWER_EDGE_S <= wall <= (math.inf if b is None else b + ASK_LAG_S) for a, b in spans)

    def answer_heard(self, msg: dict[str, Any], asked: dt.datetime | None) -> str | None:
        """(w15, the Captain's fix 2) The words a no-AIs answer carries (his LEAVE's `ai_out`, his STAY), or None when
        the request was made off the record (`asked_off_record`: a phone away while a viewer paused heard it): then
        they are not stored, logged, echoed or put in an event. The answer itself is honoured all the same. *(the Merge
        Captain's verification of 09eea77a, item 2)* An `at` sent but not usable (`requested_at`: unreadable, no
        offset, over a minute ahead) is no time to check: the words are dropped, never checked against now."""
        heard = heard_words(msg)
        unusable = msg.get("at") is not None and asked is None
        if heard is None or not (unusable or self.asked_off_record(asked)):
            return heard
        log("no_ais_heard_dropped", session=self.sid, kind=str(msg.get("type")))
        return None

    def talk_at(self, at: dt.datetime) -> frules.Talk | None:
        try:
            return frules.talk_at(at, self.people)
        except Exception as e:                            # the schedule is a help here, never a failure
            log("rules_error", session=self.sid, error=repr(e))
            return None

    async def rules_clock(self) -> None:
        """(w15) Every half minute: a talk under way that its description marks as without AIs raises the card,
        once."""
        while True:
            try:
                await self.rules_look()
            except Exception as e:                        # the clock never stops for one bad look
                log("rules_error", session=self.sid, error=repr(e))
            await asyncio.sleep(RULES_EVERY)

    def marked_now(self) -> list[frules.Talk]:
        return [] if self.stopping else self.marked_at(dt.datetime.now().astimezone())

    def marked_at(self, at: dt.datetime) -> list[frules.Talk]:
        if self.people is None:
            return []
        try:
            return frules.marked_at(at, self.people)
        except Exception as e:
            log("rules_error", session=self.sid, error=repr(e))
            return []

    async def rules_look(self) -> None:
        """(w15) One look at the schedule. A talk under way that is marked without AIs raises the card on the phone
        (`no_ais_ask`, `by` schedule), once per talk, on the record only: out by his own pause, it is raised as he
        comes back (`come_in` looks at once), if the talk is still on. *(review R6)* Only with a phone attached (one
        that resumes looks at once), and the talk counts as asked once a phone took the card (`took_ask`); while
        its card is held it is not raised again."""
        for talk in self.marked_now():
            if (talk.no_ais and talk.key not in self.schedule_asked and not self.ai_out and not self.stopping
                    and self.producer is not None and not any(ask_key(a) == talk.key for a in self.asks.values())):
                await self.ask(self.no_ais_detail("schedule", None, None, talk))

    async def ask(self, detail: dict[str, Any]) -> None:
        """(w15) The card on the phone: event `no_ais_ask`. *(review R6)* Held until his answer, any `ai_out`, or its
        time is up (`ask_until`), and sent again, the same event, to a producer that resumes (`catch_up`): one raised
        into a dead link (a Wi-Fi handoff) or while the phone was away still reaches him."""
        msg = self.record("no_ais_ask", None, None, **detail)
        self.asks[msg["id"]] = msg                        # held at once, so an answer or a leave meanwhile ends it
        self.asks_sending.add(msg["id"])                  # a catch-up meanwhile leaves it to this send
        try:
            taken = await self.publish(msg)
        finally:
            self.asks_sending.discard(msg["id"])
        log("event", session=self.sid, kind="no_ais_ask", **_metadata(detail))
        self.took_ask(msg, taken)

    def took_ask(self, msg: dict[str, Any], taken: bool) -> None:
        """(review R6) A producer took an ask still held: a schedule's talk counts as asked from now on. One ended
        meanwhile was settled by what ended it (`end_asks`)."""
        if taken and msg["id"] in self.asks and msg.get("by") == "schedule" and (key := ask_key(msg)) is not None:
            self.schedule_asked.add(key)

    def end_asks(self, *, answered: bool) -> None:
        """(review R6) Every held ask ends. His answer (a STAY, or a LEAVE) counts each schedule's talk asked; his own
        pause does not, so a card he never answered is raised again when he is back in the talk (`come_in`)."""
        for msg in self.asks.values():
            if msg.get("by") == "schedule" and (key := ask_key(msg)) is not None:
                if answered:
                    self.schedule_asked.add(key)
                else:
                    self.schedule_asked.discard(key)
        self.asks.clear()

    def asks_due(self) -> list[dict[str, Any]]:
        """(review R6) The asks still held, in order, after dropping those whose time is up (`ask_until`); none off
        the record or stopping (an `ai_out` answers them all)."""
        if self.ai_out or self.stopping:
            return []
        now = dt.datetime.now().astimezone()
        for key, msg in list(self.asks.items()):
            until = ask_until(msg)
            if until is not None and until <= now:
                del self.asks[key]
        return list(self.asks.values())

    def recorded_s(self) -> float:
        """(R7 offline; the Merge Captain, 12:51 PM) The most the phone can have recorded in this session, in seconds:
        the wall time since its own Start (the server's `started_at`, earlier by `talks.began_early` for a session
        begun offline). Read for a STAY only. *(the Merge Captain's verification of 09eea77a, item 4)* Never less the
        time off the record: the server's view of it is longer than the phone's when his BACK, tapped offline, arrives
        late, so subtracting it refused a true figure. Bounded by the session still, never tighter than the truth."""
        began = _wall(self.meta.get("started_at"))
        if began is None:
            return 0.0
        return max(0.0, time.time() - began + ftalks.began_early(self.meta))

    async def stay(self, by: str, heard: str | None, asked: dt.datetime | None, samples: Any = None) -> None:
        """(w15) His STAY on a no-AIs card: logged (`no_ais_stay`), nothing else changes. *(review R6)* It answers
        every ask held. *(R7)* On the phone's own card (`by` phone) the request is behind him: the watch never reads a
        line stored before now again (`heard_upto`, kept on the event as `samples`, as a LEAVE keeps it), and a
        request the transcript hears within ANSWERED_S of the one he answered is that one, however late its audio
        comes. *(R7 offline)* The phone sends its STAY ahead of its backlog, with `samples`, what it had recorded at
        his tap: the mark is the larger of that and what is stored (`stay_upto`), so no line of the backlog before his
        tap is read for a request again."""
        self.end_asks(answered=True)
        upto = self.next_sample
        if by == "phone":
            upto = stay_upto(samples, self.next_sample, float(self.meta.get("sample_rate") or 16000),
                             self.recorded_s())
            self.heard_upto = max(self.heard_upto, upto)
            self.watch.clear()
            self.stayed.append(asked or dt.datetime.now().astimezone())
        await self.event("no_ais_stay", samples=upto, **self.no_ais_detail(by, heard, asked))

    async def come_in(self) -> None:
        """Back on the record (`ai_in`): his tap only."""
        if not self.ai_out:
            return
        # (w8) A reply that ended while off is held, even when no tick has taken it yet: taken until none is left,
        # and nothing awaits between the last look and the switch, so none can end in between. *(audit T1)* A failure
        # there is logged and never keeps him off the record after his tap.
        try:
            while await self.collect():
                pass
        except Exception as e:  # noqa: BLE001 - his tap always takes him back on the record
            log("come_in_error", session=self.sid, error=repr(e), where=raised_at(e))
        self.ai_out = False
        self.out_reason = None
        self.watch.clear()
        back = time.time()                                # (w16) a viewer's pause ends here
        if any(b is None for _, b in self.viewer_pauses):
            self.viewer_pauses = [(a, back if b is None else b) for a, b in self.viewer_pauses]
            self.keep_viewer_pauses()
        if self.stt is not None and self.out_since is not None:
            self.stt_q.put_nowait((BACK_IN, asyncio.get_running_loop().time() - self.out_since))
        self.out_since = None
        self._tell_listener()
        self.glow_back()
        await self.event("ai_in", samples=self.next_sample)
        if self.capture is not None:                      # (w14) the stretch off the record is in the lines' times
            self.capture.pauses = record_clock(self.session)[0]
        self.off_spans = None                             # (w12) a span closed: the session's clock reads it
        await self.pay_notices()
        await self.desk_release()
        await self.release_words()                        # (w16) the phone's lines that came while off
        if self.ledger is not None:
            self.ledger_schedule()                        # (w14) a window that fell due while off is read now
            await self.ledger_release()                   # and what the record held shows now (or after the gap)
        if self.held:
            self.lis_q.put_nowait(("flush", None))        # deliver what was held, once, before any new request
        await self.broadcast_status()
        await self.rules_look()                           # (w15) back inside a marked talk not yet asked: its card

    async def say(self, text: str, ref: str | None = None, about: dict[str, str] | None = None,
                  conn: Conn | None = None, sample: int | None = None) -> None:
        """Atin typed to the agent. (w13) `ref`: the client's own id for this line, so a resend is never asked again;
        `about`: the card he typed it on, given to the listener as the line's subject. (w12) A typed line to the app
        (an app question, a feedback item, or the words a key said alone waited for) is never the agent's: its event
        says so (`to` `app`), and no request of the room's carries it. (w13) What the desk makes of it carries its
        ref. *(d3; Astra on f5fcb1bc, item 3)* A line sent again whose ref a strike took (a phone that missed the strike
        event sends its unanswered lines again on its next link, before the event it is sent again then) is taken
        nowhere: the event that follows takes it off the phone's queue."""
        if ref is not None and ref in self.struck_refs:
            log("strike_dropped", session=self.sid, source="say")
            return
        if ref is not None and ref in self.says_by_ref:
            # (w13) Sent again (its client had no answer): never asked again. That client alone is sent the event
            # recorded for it and, once it is settled, the card, proposal or notice that settled it. One that nothing
            # answers any longer (`lost`: a restart lost its request) is settled now by a notice, as every client
            # sees a notice, so the phone never waits for it forever. Still on its way: the event alone.
            if conn is not None:
                said = self.says_by_ref[ref]
                await conn.send(said)
                if ref in self.settled_by_ref:
                    await conn.send(self.settled_by_ref[ref])
                elif self.lost(ref):
                    log("say_lost", session=self.sid)
                    await self.unanswered((str(said.get("text") or text),), "lost", ref_fields([ref]))
            return
        if self.hub.strike and (ask := fstrike.typed(text)) is not None:
            # (d3) typed: no `say` kept; the offer answers it. *(5b)* Anchored on the phone's place when he typed
            # (`sample`), so a backlog or a resend strikes his minute, not the one the server holds now.
            placed = sample / float(self.meta.get("sample_rate") or 16000) if sample is not None else None
            await self.offer_strike(ask, placed, None, ref=ref, conn=conn, until=placed)
            return
        at, say_id = now_local(), self.new_id("e")         # its id first: a feedback item's lines carry it
        noted = self.read_note(text, say_id)              # (w21) a note about a person: his to the app, not the desk's
        if noted is not None:
            actions, mine, claimed = [noted], True, []
        else:
            actions, mine, claimed = self.desk.typed(text, say_id, at, self.said(), asyncio.get_running_loop().time(),
                                                     self.next_sample / float(self.meta.get("sample_rate") or 16000))
        detail = {"text": text, **({"ref": ref} if ref is not None else {}), **({"about": about} if about else {}),
                  **({"sample": sample} if sample is not None else {}),   # (d3; Astra on 9ea22921, item 2) his place
                  **({"to": APP} if mine else {})}
        recorded = self.record("say", at, say_id, **detail)   # no await before its ref is kept: a resend never gets in
        if about and about.get("id"):                     # (d1) a person he asked about may card again sooner
            self.recall.engage(str(about["id"]))
        if ref is not None:
            self.says_by_ref[ref] = recorded
            self.taking.add(ref)                          # until it is owed: a resend meanwhile is not told `lost`
            if mine:
                self.app_refs[say_id] = ref
            else:
                self.agent_refs[say_id] = ref
        try:
            await self.send_event(recorded, detail)
            if say_id in self.struck_ids:                 # (d3; Astra on 1a756d96, item 2) a strike took it as it was
                return                                    # taken (its tap on another link): asked nowhere, owed nothing
            await self.desk_act(actions)
            await self.take_claimed(claimed)              # (w16) with the lines matched with them
            if mine or self.listener is None or say_id in self.struck_ids:
                return
            self.expect(text, ref)
        finally:
            self.taking.discard(str(ref))
        if self.stopping:                                 # (w8) no request will take it now: told so at once
            await self.unanswered((text,), "stopped")
            return
        self.lis_q.put_nowait(("said", Typed(text, about, say_id)))   # (d3; Astra on 1a756d96, 2) with its id

    # tell me more about a card (w13) --------------------------------------------------------------------------------

    async def more(self, conn: Conn, card_id: str) -> None:
        """Atin asked for more about one of the session's cards (the agent's own words only). Answered to the sender
        alone, once per card: a repeat while it is being written waits for it, a repeat after gets the answer sent.
        Off the record nothing goes to a model."""
        card = self.sent_card(card_id)
        if self.stopping or self.stopped:
            await conn.send(more_error(card_id, "stopped"))
        elif card is None:
            await conn.send(more_error(card_id, "unknown_id"))
        elif card.get("kind") not in MORE_KINDS:
            await conn.send(more_error(card_id, "no_more"))
        elif self.ai_out:
            await conn.send(more_error(card_id, "off_record"))
        elif isinstance(card.get(fconv.CARD_KEY), dict):  # (w18) the conversation digest's: its rows as they read
            text, why = await asyncio.to_thread(fconv.more_now, card[fconv.CARD_KEY], card_id)   # now, no model
            await conn.send(message(MORE, id=card_id, text=text, emitted_at=now_local()) if text
                            else more_error(card_id, why or "error"))
        elif card_id in self.more_answers:
            await conn.send(self.more_answers[card_id])
        elif card_id in self.more_waiting:
            if conn not in self.more_waiting[card_id]:
                self.more_waiting[card_id].append(conn)
        elif getattr(self.listener, "more", None) is None:
            await conn.send(more_error(card_id, "no_listener"))
        else:
            self.more_waiting[card_id] = [conn]
            about = {"id": card_id, "kind": str(card["kind"]), "text": str(card.get("text") or "")}
            task = asyncio.get_running_loop().create_task(self.write_more(about))
            self.tasks.append(task)                       # cancelled at finalize with the session's other tasks
            task.add_done_callback(lambda t: self.tasks.remove(t) if t in self.tasks else None)

    def sent_card(self, card_id: str) -> dict[str, Any] | None:
        """A card this session published, by id, or None."""
        return next((m for m in reversed(self.history) if m.get("type") == "card" and m.get("id") == card_id), None)

    async def write_more(self, about: dict[str, str]) -> None:
        """One `more`, as its own task beside the listener's queue and the audio: the listener's answer, its rows and
        spend, its more.jsonl row, then the clients waiting for it."""
        assert self.listener is not None
        card_id = about["id"]
        mark = self.strike_mark()                         # (d3) the lines near its card may be a span struck meanwhile
        try:
            got = await asyncio.wait_for(self.listener.more(about, self.lines_near(card_id)), more_deadline())
        except asyncio.TimeoutError:
            got = More(error="late")
        except Exception as e:                            # never a `more` without its answer
            log("more_error", session=self.sid, error=repr(e))
            got = More(error="error")
        rows = [{**r, "listener_id": None, "card_id": None, "proposal_id": None, "more_id": card_id}
                for r in got.rows]
        for r in rows:
            try:
                self.session.append(REQUESTS, r)
            except OSError as e:                          # a full disk costs the record, never the answer
                log("more_write_error", session=self.sid, error=repr(e))
        usd = sum(float(r.get("usd") or 0) for r in rows)
        self.spend += usd
        if card_id in self.struck_cards:                  # (d3) its card was struck while it was written: kept nowhere
            log("more", session=self.sid, card_id=card_id, ok=False, reason="struck", calls=len(rows))
            for conn in self.more_waiting.pop(card_id, []):
                await conn.send(more_error(card_id, UNKNOWN_ID))
            return
        if self.struck_after(mark):                       # (d3; with Merge's verifier's N3g) its card stays, but what
            log("more", session=self.sid, card_id=card_id, ok=False, reason="struck", calls=len(rows))   # it read may
            for conn in self.more_waiting.pop(card_id, []):   # be struck: kept nowhere, and a repeat asks again from
                await conn.send(more_error(card_id, "error"))   # the record as it now stands
            return
        text = got.text.strip() if got.error is None and got.text and got.text.strip() else None
        why = None if text else got.error if got.error in NO_ANSWER else "error"
        log("more", session=self.sid, card_id=card_id, ok=text is not None, reason=why, calls=len(rows),
            usd=round(usd, 6))
        row = {"at": now_local(), "id": card_id, **({"text": text} if text else {"error": why})}
        answer = more_answer(row)
        if more_kept(row):                                # (w13) the model's own answer; a failure that may pass is
            try:                                          # not kept, so a repeat asks again
                self.session.append(MORE_ANSWERS, row)
            except OSError as e:
                log("more_write_error", session=self.sid, error=repr(e))
            self.more_answers[card_id] = answer
        for conn in self.more_waiting.pop(card_id, []):  # none while off: going off answered them
            await conn.send(answer)
        if usd:
            await self.broadcast_status()

    async def more_cut(self, reason: str) -> None:
        """Off the record or stopping: whoever waits for a `more` still being written is answered `reason` now. Off
        the record its answer is still kept for a repeat once he is back."""
        for card_id, conns in list(self.more_waiting.items()):
            waiting, conns[:] = list(conns), []
            for conn in waiting:
                await conn.send(more_error(card_id, reason))

    def lines_near(self, card_id: str) -> list[tuple[float, str]]:
        """The final transcript lines a `more` reads: up to MORE_LINES around the card (at most MORE_AFTER after it),
        or the session's last ones when the card is not among its messages. Only the room's: never a line of his to
        the app (w12, `not_room`: a feedback item, an app question, "my day"), as Leave's lines leave them out.
        *(w16)* The last ones end with the phone's lines that no line of Atlas's carries yet (their audio still on
        its way), so what is asked at once on the phone's words reads the room up to them."""
        lines = [(i, (float(m.get("audio_start") or 0), str(m["text"]))) for i, m in enumerate(self.history)
                 if m.get("type") == "transcript" and m.get("final", True) and str(m.get("text") or "").strip()
                 and str(m.get("id")) not in self.not_room]
        at = next((i for i, m in enumerate(self.history)
                   if m.get("id") == card_id and m.get("type") in ("card", "proposal")), None)
        ahead = [s for s in self.match.ahead() if s.id not in self.not_room]
        if at is None:
            return ([line for _, line in lines] + [(s.start, s.text) for s in ahead])[-MORE_LINES:]
        # (w16) The phone's words before the card, Atlas's lines for them included (they came after it, the audio
        # behind), are what it was made from.
        made = str(self.history[at].get("emitted_at") or "")
        early = {s.id for s in self.match.lines[fwords.ATLAS] if not s.decided
                 and any((self.match.by_id.get(i) or s).at <= made for i in s.links)}
        before = [line for i, line in lines if i < at or self.history[i].get("id") in early]
        before += [(s.start, s.text) for s in ahead if s.at <= made]
        after = [line for i, line in lines if i > at and self.history[i].get("id") not in early]
        after += [(s.start, s.text) for s in ahead if s.at > made]
        before.sort(key=lambda x: x[0])
        after = sorted(after, key=lambda x: x[0])[:MORE_AFTER]
        return before[-(MORE_LINES - len(after)):] + after

    # the room's energy (w14) -------------------------------------------------------------------------------------

    def energy_heard(self, line: dict[str, Any]) -> None:
        """A final line of the room's (`to_room`: never his words to the app, w12): the meter hears it and, when a
        reading is due, one begins (never off the record, never while the session has it off, before consent, or
        while one is under way)."""
        if self.meter is None:
            return
        self.meter.heard(line["audio_start"], line["audio_end"], line["text"], line.get("id"))
        self.energy_next()

    def energy_next(self) -> None:
        """Begin the next reading when one is due. Called on each final line and when a reading ends, so lines that
        arrived while one was under way (a burst after a dropout) still bring the next."""
        if self.meter is None or not self.energy_on or self.ai_out or self.stopping or self.stopped \
                or not self.consented:
            return
        if self.energy_task is not None and not self.energy_task.done():
            return
        window = self.meter.due(take=False)
        if window is None:
            return
        # A backlog (audio sent after a dropout, or a transcript far behind its audio) is not the room now: the
        # reading waits until it is in, then reads the newest window, once.
        stored = self.next_sample / self.backlog.rate
        if self.energy_behind(window) or self.backlog.catching_up(asyncio.get_running_loop().time()):
            if not self.energy_deferred:
                self.energy_deferred = True
                log("energy_deferred", session=self.sid, window_end=round(window.end, 1), audio_end=round(stored, 1))
            if self.energy_recheck is None:
                self.energy_recheck = asyncio.get_running_loop().call_later(ENERGY_SETTLE_S, self.energy_again)
            return
        self.energy_deferred = False
        self.meter.begin(window)
        self.energy_task = asyncio.get_running_loop().create_task(self.read_energy(window))

    def energy_again(self) -> None:
        self.energy_recheck = None
        self.energy_next()

    def energy_behind(self, window: fenergy.Window) -> bool:
        """(w14) The window ends more than a reading's interval before the stored audio: not the room now."""
        assert self.meter is not None
        return self.next_sample / self.backlog.rate - window.end > self.meter.cfg.every_s

    def energy_boundary(self, why: str) -> None:
        """Off the record, or the readings switched off: a reading under way stays held (`why`) whatever follows."""
        self.energy_gen += 1
        self.energy_break = why

    async def read_energy(self, window: fenergy.Window) -> None:
        """One reading: measured and read off the loop, then kept in energy.jsonl and, unless the session went off the
        record, stopped or switched it off meanwhile, sent to every client as an `energy` message."""
        try:
            await self._read_energy(window)
        finally:
            if self.energy_task is asyncio.current_task():
                self.energy_task = None
        self.energy_next()

    async def _read_energy(self, window: fenergy.Window) -> None:
        assert self.meter is not None
        gen = self.energy_gen
        try:
            row = await asyncio.get_running_loop().run_in_executor(None, self.meter.read, window, self.meta["agent"])
        except Exception as e:                            # a reading never takes the session down
            log("energy_error", session=self.sid, error=repr(e)[:200])
            return
        rid = self.new_id("en")                           # only a reading that came back takes an id
        held = ("stopped" if self.stopping or self.stopped else self.energy_break if gen != self.energy_gen
                else "off_record" if self.ai_out else "off" if not self.energy_on
                else "behind" if self.energy_behind(window) else None)
        row = {"id": rid, "at": now_local(), **row, "shown": bool(row.get("ok")) and held is None}
        if held is not None:
            row["held"] = held
        if row["shown"]:
            row["emitted_at"] = now_local()
        try:
            self.session.append(fenergy.ENERGY_FILE, row)
        except OSError as e:
            log("energy_write_failed", session=self.sid, error=repr(e))
            return
        log("energy", session=self.sid, id=rid, shown=row["shown"], held=held, by=row.get("by"),
            level=row.get("level"), word=row.get("word"), reason=str(row.get("reason"))[:200] if row.get("reason")
            else None, usd=row.get("usd"))
        if row["shown"]:
            self.energy_shown[rid] = row
            await self.publish(fenergy.wire(row))

    async def set_energy(self, on: bool) -> None:
        """Atin switched the session's energy readings on or off (event `energy_switch`). Off, no reading begins and
        one under way is not shown."""
        if on != self.energy_on:
            self.energy_on = on
            if not on:
                self.energy_boundary("off")
            self.meta["energy"] = on
            self.session.write_meta()
            await self.event(ENERGY_SWITCH, on=on)
        await self.broadcast_status()

    async def energy_feedback(self, conn: Conn, reading_id: str, feedback: str, ref: str | None) -> None:
        """His answer to reading `reading_id`: more or less energy than it said (or right). Recorded once per `ref`,
        acknowledged by its event as a `react` is (w7), and kept in the realm's scale, which the next readings use."""
        if ref is not None and ref in self.energy_by_ref:
            await conn.send(self.energy_by_ref[ref])
            return
        reading = self.energy_shown.get(reading_id)
        if reading is None:
            await conn.send(error(UNKNOWN_ID, f"no energy reading {reading_id!r} was sent in this session",
                                  **({"ref": ref} if ref is not None else {})))
            return
        detail = {"reading_id": reading_id, "feedback": feedback, **({"ref": ref} if ref is not None else {})}
        try:                                              # kept in his scale first: an answer acknowledged is kept
            self.hub.scale(self.realm).answer({
                "at": now_local(), "session_id": self.sid, "reading_id": reading_id,
                "by": reading.get("reader") or reading.get("by"), "raw": reading.get("raw_level"),
                "shown": reading.get("level"), "feedback": feedback})
        except OSError as e:                              # unanswered: the phone sends it again on its next link
            log("energy_scale_write_failed", session=self.sid, error=repr(e)[:200])
            return
        recorded = self.record(ENERGY_FEEDBACK, **detail)
        self.energy_answers[reading_id] = recorded
        if ref is not None:
            self.energy_by_ref[ref] = recorded
        await self.send_event(recorded, detail)

    async def finish_energy(self) -> None:
        """A reading under way when the session stops is waited for a few seconds (its row is kept, held `stopped`),
        then given up: a reading that can no longer be shown never holds up the stop."""
        if self.energy_recheck is not None:
            self.energy_recheck.cancel()
            self.energy_recheck = None
        task = self.energy_task
        if task is None or task.done():
            return
        _, pending = await asyncio.wait({task}, timeout=ENERGY_STOP_WAIT_S)
        for t in pending:
            t.cancel()

    # his day (w14) ---------------------------------------------------------------------------------------------------

    async def threshold(self, resumed: bool = False) -> None:
        """A new personal session opens with the Threshold when one is due (PROTOCOL.md, w14); never fails a start.
        `resumed` (a resume, a `start` repeated, or the first line heard from 04:00 in a session on the record all
        night): only the morning's, as W14 Night's Morning Star has it, so a session left open overnight still opens
        its morning with one."""
        if self.realm != "personal":
            return
        try:
            at = fclock.now()
            if myday.part_of_day(at) == "morning":
                self.morning_seen = myday.day_of(at)      # a line heard later this morning need not look again
            part = await asyncio.to_thread(myday.threshold_due, at)
            if resumed and part != "morning":
                part = None
            card = await asyncio.to_thread(myday.threshold_card, at) if part is not None else None
        except Exception as e:  # noqa: BLE001 - a bad schedule or my-day file costs the card, never the session
            log("threshold_error", session=self.sid, error=repr(e))
            return
        if card is None or self.stopping or self.ai_out:
            log("threshold_none", session=self.sid, due=part)
            return
        cid = await self.show(DAY, card["text"], day=card["day"])
        log("threshold", session=self.sid, id=cid, part=card["day"]["part"], items=len(card["day"]["items"]),
            morning_star=card["day"]["morning_star"] is not None)

    async def day_do(self, action: fhelp.Day) -> None:
        """(w14) His words about his day, from the Desk (held while off the record, so on the record here unless the
        session is stopping). Each is read in its own task, one at a time across the server (`Hub.day_lock`), in
        order. A stop reads nothing new (`day_refused`); the read under way ends first (`day_settle`)."""
        if self.realm != "personal":                      # his day is personal: a client meeting never reads it
            log("my_day_company", session=self.sid)
            if action.typed and self.ai_out:              # off, then End; (w13) by its ref, asked with no words too
                await self.unanswered((day_line(myday.ask_words(action.words)),), "personal",
                                      self.app_tags(action.ids))
            elif action.typed:
                await self.show(NOTICE, fhelp.DAY_PERSONAL, **self.app_tags(action.ids))
            return
        if self.stopping:
            await self.day_refused(action)
            return
        task = self.hub.spawn(self.my_day(action))
        self.day_tasks[task] = action
        task.add_done_callback(lambda t: self.day_tasks.pop(t, None))

    async def day_refused(self, action: fhelp.Day) -> None:
        """(w14) Words about his day that the stop came before: never read. Typed with words, he is told so: on the
        record by a day card, off it by a notice owed in session.json (as an app question is, w12). (w13) Typed with
        none (he asked what his day is), he is shown it on the record, as no read is needed, and owed the notice off
        it. Each carries the line's ref."""
        words = myday.ask_words(action.words)
        log("my_day_stopped", session=self.sid, typed=action.typed, words=bool(words), off=self.ai_out)
        if not action.typed:
            return
        if self.ai_out:
            await self.unanswered((day_line(words),), "stopped", self.app_tags(action.ids))
            return
        at = fclock.now()
        await self._day_show(myday.day_card(at, reason="asked") if not words else
                             {"text": myday.not_changed("the session ended before it was read"),
                              "day": {**myday.day_card(at)["day"], "reason": "unclear"}}, action.ids)

    async def day_settle(self) -> None:
        """(w14) At a stop: reads still queued are refused; the read under way ends first (its card before `stopped`,
        its request in session.json's spend), for at most DAY_SETTLE_S. One still out after that is dropped: when its
        reply comes, nothing is changed, shown or counted."""
        queued = [(t, self.day_tasks[t]) for t in self.day_tasks if t is not self.day_running and not t.done()]
        for task, _ in queued:                            # all at once, before any refusal is sent: never one twice
            task.cancel()
        for _, action in queued:
            await self.day_refused(action)
        if queued:
            await asyncio.wait([t for t, _ in queued])
        running = self.day_running
        if running is None or running.done():
            return
        done, _ = await asyncio.wait([running], timeout=DAY_SETTLE_S)
        if done:
            return
        if self.day_finish is not None and not self.day_finish.done():
            await asyncio.wait([running])                 # its reply is in: the change, card and row end now
            return
        action = self.day_tasks.get(running)
        running.cancel()
        await asyncio.wait([running])
        log("my_day_abandoned", session=self.sid)
        if action is not None:
            await self.day_refused(action)                # typed: told it was not read (w8: never silence)

    async def my_day(self, action: fhelp.Day) -> None:
        """His words about his day, one read at a time across the server, in order."""
        async with self.hub.day_lock:
            self.day_running = asyncio.current_task()
            try:
                await self._my_day(action)
            finally:
                self.day_running, self.day_finish = None, None

    async def _day_may_read(self, action: fhelp.Day) -> bool:
        """(w14) Right before a read: on the record and not stopping. Off the record it waits for him with the Desk's
        other actions; at a stop it is refused."""
        if self.stopped:
            return False
        if self.stopping:
            await self.day_refused(action)
            return False
        if self.ai_out:
            log("my_day_held", session=self.sid)
            self.app_held.append(action)
            return False
        return True

    async def _my_day(self, action: fhelp.Day) -> None:
        """None (he asks): a day card. Else the model reads his words against the programme and his picks, the
        change is made, and a day card says what changed and what is left of today. A said line the model finds is
        not his shows nothing, nor does a failed read of one; one a "My day." said alone took (`waited`) shows his day
        instead, and the line goes back to the room."""
        words, typed = myday.ask_words(action.words), action.typed
        try:
            if not await self._day_may_read(action):
                return
            at = fclock.now()
            if not words:
                card = await asyncio.to_thread(myday.day_card, at, reason="asked")
                await self._day_show(card, action.ids)
                return
            items = await asyncio.to_thread(myday.programme)
            reader = self.hub.day_reader
            if not await self._day_may_read(action):     # off or stopping while the programme was read
                return
            reply, row = (None, None)
            if reader is not None:
                try:
                    reply, row = await asyncio.to_thread(reader, words, typed, at, self.meta["agent"], items)
                except Exception as e:  # noqa: BLE001 - a failed read is said, never silent
                    log("my_day_error", session=self.sid, error=repr(e))
            # The reply is in: the change, its card and its row go together, even past the stop's wait.
            self.day_finish = asyncio.ensure_future(self._day_finish(action, words, at, items, reply, row))
            await asyncio.shield(self.day_finish)
        except Exception as e:  # noqa: BLE001 - never takes the session down
            log("my_day_error", session=self.sid, error=repr(e))
            await self.day_untold(action)

    async def _day_finish(self, action: fhelp.Day, words: str, at: dt.datetime, items: list[Any],
                          reply: dict[str, Any] | None, row: dict[str, Any] | None) -> None:
        typed, told = action.typed, False
        try:
            outcome = await asyncio.to_thread(myday.apply_reply, reply, words=words, typed=typed, at=at, items=items,
                                              via="typed" if typed else "spoken", session_id=self.sid)
            log("my_day", session=self.sid, outcome=outcome.kind, typed=typed, waited=action.waited is not None,
                refused=len(outcome.change.refused) if outcome.change else 0)
            if outcome.kind == "none" or outcome.kind == "failed" and not typed:
                card = None                               # the room's words, or a read that failed on a said line
                if action.waited is not None:             # what a lone "My day." took: he asked for his day
                    card = await asyncio.to_thread(myday.day_card, at, reason="asked")
                    await self.give_back(action.waited)
            elif outcome.kind == "change":
                card = await asyncio.to_thread(myday.day_card, at, reason="changed", lead=outcome.text)
            elif outcome.kind == "answer":
                card = {"text": outcome.text, "day": {**myday.day_card(at)["day"], "reason": "answer"}}
            else:
                why = "no model to read it" if self.hub.day_reader is None else outcome.text or \
                    "could not tell what to change"
                card = {"text": myday.not_changed(why), "day": {**myday.day_card(at)["day"], "reason": "unclear"}}
            cid = await self._day_show(card, action.ids) if card is not None else None
            told = True
            if row is not None:
                row["card_id"] = cid
                self.spend += float(row.get("usd") or 0.0)
                with contextlib.suppress(OSError):
                    self.session.append(REQUESTS, row)
        except Exception as e:  # noqa: BLE001 - never takes the session down
            log("my_day_error", session=self.sid, error=repr(e))
            if not told:
                await self.day_untold(action)

    async def day_untold(self, action: fhelp.Day) -> None:
        """(w13) Typed words about his day that a failure left with no card: a notice says so (w8: never silence), by
        the line's ref."""
        if action.typed and not self.stopped:
            await self.unanswered((day_line(myday.ask_words(action.words)),), "error", self.app_tags(action.ids))

    async def _day_show(self, card: dict[str, Any], ids: tuple[str, ...] = ()) -> str | None:
        """A `day` card, on the record. Off the record nothing shows: it waits with the Desk's other actions for his
        return (a stop while off leaves it unshown; the change is in my-day.json all the same). (w13) `ids`: the
        lines it answers, whose refs it carries."""
        if self.stopped:
            return None
        if self.ai_out:
            if not self.stopping:
                self.app_held.append(HeldDay(card, ids))
            return None
        return await self.show(DAY, card["text"], day=card["day"], **self.app_tags(ids))

    # the afterglow (w14) ----------------------------------------------------------------------------------------

    def start_afterglow(self) -> None:
        """The afterglow cards this session showed (still keepable, whatever the switch says) and the quiet watch.
        The writer and the conversation under way exist only while afterglows are on: off, nothing is tracked,
        written or asked."""
        cards = self.session.rows(CARDS)
        self.glows = {c["id"]: c for c in cards if c.get("kind") == AFTERGLOW and isinstance(c.get("id"), str)}
        for cid, card in self.glows.items():
            with contextlib.suppress(OSError, ValueError):
                self.glow_kept[cid] = fafterglow.is_kept(self.realm, self.glow_day, self.sid, card)
        self.glow_switch()
        self.tasks.append(asyncio.get_running_loop().create_task(self.glow_watch()))

    def glow_clock(self) -> float:
        """Seconds of session audio the speech-to-text has taken in: stored audio less what its engine still holds
        uncut (Whisper keeps up to 12 s), so audio not yet listened to is never quiet."""
        engine = getattr(self.stt, "engine", None)
        held = getattr(engine, "buffered_samples", 0)
        held = held if isinstance(held, int) else 0
        return max(0, self.next_sample - held) / self.meta["sample_rate"]

    @property
    def glow_day(self) -> str:
        return fafterglow.session_day(self.session.path)

    def glow_mark(self, off: bool) -> float:
        """The switch's change, kept in session.json: no line heard before now is ever taken up again, also by a
        revived session. Returns now, in audio seconds."""
        now = self.next_sample / self.meta["sample_rate"]
        self.meta["afterglow_upto"] = max(float(self.meta.get("afterglow_upto") or 0.0), now)
        self.meta["afterglow_off"] = off
        with contextlib.suppress(OSError):
            self.session.write_meta()
        return now

    def glow_switch(self) -> None:
        """Follow the switch (`familiar afterglow on|off`). On: the writer is made once, and the conversation under
        way starts: at the session's start (a revived session's after the last one closed), else from now. Off: the
        conversation under way is let go, and so is any closed one not yet written. Each change is kept in
        session.json, so a revived session never takes up what was heard while off."""
        on = fafterglow.enabled()
        first = self.glow_ticks == 0
        if not first and on == (self.glow_tracker is not None):
            return
        self.glow_ticks += 1
        if not first:
            self.glow_gen += 1
            for conv, _ in self.glow_queue:
                log("afterglow_skipped", session=self.sid, reason="switched_off", boundary=conv.boundary,
                    span_s=round(conv.span, 1), words=conv.words)
            self.glow_queue = []
            self.glow_closing = []
        if not on:
            self.glow_tracker = None
            self.glow_pause_at = None
            if not first or not self.meta.get("afterglow_off"):
                self.glow_mark(off=True)
            if not first:
                log("afterglow_switch", session=self.sid, on=False)
            return
        if self.glow is None and not self.glow_failed:
            try:
                self.glow = self.hub.afterglow_factory(self.info())
            except Exception as e:  # noqa: BLE001 - a writer that cannot be made costs the afterglow, never the session
                log("afterglow_unavailable", session=self.sid, error=repr(e))
            self.glow_failed = self.glow is None
            if self.glow is not None:
                self.glow.set_out(self.ai_out)
        if self.glow is None:
            return
        upto = (self.glow_mark(off=False) if not first or self.meta.get("afterglow_off")
                else float(self.meta.get("afterglow_upto") or 0.0))
        left_out = {str(i) for i in self.meta.get("afterglow_left_out") or []}    # (w12) his words to the app: never
        room = [r for r in self.session.rows(TRANSCRIPT)   # (d1) nor a line no one's (`echo`, `stock`)
                if str(r.get("id")) not in left_out and not fwords.set_aside(r)
                and not fhelp.read(str(r.get("text") or "")).mine]
        self.glow_tracker = fafterglow.Tracker.resume(self.glow.s, upto, room, self.session.rows(CARDS))
        if self.ai_out and self.glow_pause_at is None:   # revived (or switched on) while off: nothing was stored
            self.glow_pause_at = self.next_sample / self.meta["sample_rate"]   # since the pause, so it is here
        self.glow_flush()
        if not first:
            log("afterglow_switch", session=self.sid, on=True)

    async def glow_watch(self) -> None:
        """Every tick, one look (`glow_tick`). An error is logged once and never ends the watch."""
        while True:
            await asyncio.sleep(TICK_EVERY)
            try:
                self.glow_tick()
            except Exception as e:  # noqa: BLE001
                if not self.glow_error:
                    self.glow_error = True
                    log("afterglow_error", session=self.sid, error=repr(e))

    def glow_tick(self) -> None:
        """Follow the switch; close the conversation under way if it has broken up (quiet on the audio clock, the
        speech-to-text caught up; never off the record); then write the next closed one, if none is being written."""
        if self.stopping or self.stopped:
            return
        self.glow_switch()
        self.glow_settle()
        tracker = self.glow_tracker
        if (tracker is not None and not self.ai_out and not self.glow_closing
                and tracker.due(self.glow_clock(), asyncio.get_running_loop().time(), self.stt_q.empty())):
            self.glow_enqueue(tracker.take("quiet"))
        self.glow_next()

    def glow_flush(self) -> None:
        """Conversations a line's audio gap closed: each is closed now, and written in turn."""
        if self.glow_tracker is not None:
            for conv in self.glow_tracker.drain():
                self.glow_enqueue(conv)
            self.glow_next()

    def glow_back(self) -> None:
        """Back on the record: the conversation under way when he went off broke up there. It closes once the
        speech-to-text has given out the words it held at the pause (its cut), so a quick off and on loses none of
        them, and is written then."""
        at, self.glow_pause_at = self.glow_pause_at, None
        if at is not None and self.glow_tracker is not None:
            self.glow_closing.append((at, self.stt_cuts))
            self.glow_settle()

    def glow_left_out(self, lines: list[dict[str, Any]]) -> None:
        """(w14, w12) Lines the desk took as his to the app after they were heard (claimed by a label after them, or a
        question said again): out of the conversation under way, and their ids kept in session.json
        (`afterglow_left_out`), so a revived session never takes them up again."""
        try:
            self.glow_tracker.forget(lines)
            ids = [str(x["id"]) for x in lines if x.get("id")]
            kept = [str(i) for i in self.meta.get("afterglow_left_out") or []]
            if any(i not in kept for i in ids):
                self.meta["afterglow_left_out"] = kept + [i for i in ids if i not in kept]
                self.session.write_meta()
        except Exception as e:  # noqa: BLE001 - the afterglow never costs the transcript
            log("afterglow_error", session=self.sid, error=repr(e))

    def glow_given_back(self, line_id: str) -> None:
        """(w14) A line given back to the room ("My day." found it was not his): the afterglow's again, also on a revive
        (until a label claims it, which leaves it out again)."""
        kept = [str(i) for i in self.meta.get("afterglow_left_out") or []]
        if line_id in kept:
            self.meta["afterglow_left_out"] = [i for i in kept if i != line_id]
            with contextlib.suppress(OSError):
                self.session.write_meta()

    def glow_settle(self) -> None:
        """Close each off-the-record boundary whose cut is done (with no speech-to-text, at once), in order. The
        speech-to-text works its queue in order, so every line it gives before then was said before the pause."""
        while self.glow_closing and self.glow_tracker is not None and (
                self.stt is None or self.stt_cuts_done >= self.glow_closing[0][1]):
            at, _ = self.glow_closing.pop(0)
            self.glow_enqueue(self.glow_tracker.take("off_record", through=at))
        self.glow_next()

    def glow_enqueue(self, conv: fafterglow.Conversation | None) -> None:
        if conv is not None and self.glow_closed(conv):
            self.glow_queue.append((conv, self.glow_gen))

    def glow_next(self) -> None:
        """Write the oldest closed conversation, one at a time, never while off the record or stopping."""
        if (self.glow is None or self.ai_out or self.stopping or self.stopped or not self.glow_queue
                or (self.glow_task is not None and not self.glow_task.done())):
            return
        conv, gen = self.glow_queue.pop(0)
        self.glow_task = self.hub.spawn(self.afterglow(conv, self.glow.s.deadline, gen))

    async def end_afterglow(self) -> None:
        """At any stop: an afterglow still being written is waited for (its own deadline bounds it), so its request
        row and spend are the session's; what it says is held `stopped`, since no client can keep a card of an ended
        session (the app lets the session go at End). The conversations not yet written, and the one under way,
        close with the session, unwritten, for the same reason."""
        if self.glow is not None and self.glow_task is not None and not self.glow_task.done():
            with contextlib.suppress(Exception):
                await asyncio.wait_for(asyncio.shield(self.glow_task), self.glow.s.deadline + 5)
        rest = [conv for conv, _ in self.glow_queue]
        self.glow_queue = []
        tracker = self.glow_tracker
        if tracker is not None and tracker.lines:
            rest.append(fafterglow.Conversation(tracker.lines, list(tracker.people.values()), "end"))
        for conv in rest:
            log("afterglow_skipped", session=self.sid, reason="ended", boundary=conv.boundary,
                span_s=round(conv.span, 1), words=conv.words)

    def glow_closed(self, conv: fafterglow.Conversation) -> bool:
        """A conversation broke up, closed once: recorded (a restart never takes its lines up again), and whether it is
        to be written. Under the ceiling's floor it is skipped, with no request."""
        assert self.glow is not None and self.glow_tracker is not None
        self.meta["afterglow_upto"] = self.glow_tracker.upto
        with contextlib.suppress(OSError):
            self.session.write_meta()
        skipped = conv.short(self.glow.s)
        if skipped is not None:
            log("afterglow_skipped", session=self.sid, reason=skipped, boundary=conv.boundary,
                span_s=round(conv.span, 1), words=conv.words)
        return skipped is None

    async def afterglow(self, conv: fafterglow.Conversation, within: float, gen: int) -> None:
        """One conversation to write (`glow_closed` said so): at most one card. Phosphor (by default) writes it, and
        what it says shows as an `afterglow` card or, NOTHING included, is recorded in unshown.jsonl. A reply that
        lands off the record waits for him to be back; one whose switch changed since it began shows nothing (held
        `switched_off`), nor one that lands at a stop (held `stopped`). Never raises."""
        assert self.glow is not None
        try:
            if gen != self.glow_gen:
                return
            if self.glow_struck(conv):                    # (d3) struck while it waited (`strike_glow` drops these)
                log("afterglow_skipped", session=self.sid, reason="struck", boundary=conv.boundary,
                    span_s=round(conv.span, 1), words=conv.words)
                return
            rid = await self.listener_thinking(fafterglow.TRIGGER, None)
            # (d3; Astra on 9ea22921, item 7) struck while it waited its turn on the lock: its lines go to no model
            out = (fafterglow.Outcome(None, None, "struck") if self.glow_struck(conv)
                   else await self.glow.compose(conv, within))
            while self.ai_out and not (self.stopping or self.stopped) and gen == self.glow_gen:
                await asyncio.sleep(0.1)                  # its card shows once he is back on the record
            rows = [{**out.row, "listener_id": rid, "card_id": None, "proposal_id": None}] if out.row else []
            card_id, held, reason = None, None, out.reason
            if self.glow_struck(conv):                    # (d3; the stack's verifier, N3b) a strike while it was
                held = reason = "struck"                  # written took lines it read: no card, no words kept
                rows = [fstrike.no_queries(r) for r in rows]
            elif out.fields is not None and (gen != self.glow_gen or self.stopping or self.stopped):
                held = reason = "switched_off" if gen != self.glow_gen else "stopped"
            if out.fields is not None and held is None:
                msg = message("card", id=self.new_id("c"), kind=AFTERGLOW, **out.fields, emitted_at=now_local())
                card_id = msg["id"]
                if rows:
                    rows[-1]["card_id"] = card_id
                self.session.append(CARDS, msg)
                self.reactable.add(card_id)
                self.glows[card_id] = msg
                await self.publish(msg)
                outcome = "card"
            else:
                outcome = ("pass" if reason == "nothing" else "held" if held or reason == "off_record"
                           else "error" if reason in ("error", "late", "refusal", "network", "overloaded")
                           else "dropped")
                if outcome == "held":
                    held = reason
                model = rows[-1]["model"] if rows else self.glow.backend.model
                if held != "struck":                      # (d3) a struck one's words are kept nowhere
                    self.record_unshown(rid, fafterglow.TRIGGER, [{
                        "step": fafterglow.TRIGGER, "model": model, "reason": reason or "error",
                        "text": (out.text or "").strip()[:8000], **({"error": out.error} if out.error else {})}])
            for r in rows:
                self.session.append(REQUESTS, r)
            usd = sum(float(r.get("usd") or 0) for r in rows)
            self.spend += usd
            log("afterglow", session=self.sid, listener_id=rid, boundary=conv.boundary, outcome=outcome,
                reason=None if outcome == "card" else reason, card_id=card_id, span_s=round(conv.span, 1),
                words=conv.words, people=len(conv.people), usd=round(usd, 6))
            await self.listener_done(rid, outcome, held, None if outcome == "card" else reason, card_id, None, rows)
            await self.broadcast_status()
        except Exception as e:  # noqa: BLE001 - an afterglow never takes the session down
            log("afterglow_error", session=self.sid, error=repr(e))

    def keep_glow(self, card_id: str, verdict: str, via: str | None) -> None:
        """LIKE (or a reason to like, or the lens's keep) puts an afterglow into the day's memory; a later don't-like
        takes it out (a swipe, `dismiss`, only clears a display). Only a change is written."""
        kept = self.glow_kept.get(card_id, False)
        want = True if verdict in fafterglow.KEEP_VERDICTS else False if verdict in fafterglow.UNKEEP_VERDICTS else kept
        if want == kept:
            return
        try:
            fafterglow.record(self.realm, self.glow_day, self.sid, self.glows[card_id], want, verdict, via)
        except OSError as e:
            log("afterglow_keep_error", session=self.sid, error=repr(e))
            return
        self.glow_kept[card_id] = want
        log("afterglow_kept" if want else "afterglow_unkept", session=self.sid, card_id=card_id, verdict=verdict)

    def rendered(self, msg_id: str, conn: Conn | None = None) -> None:
        """A client drew `msg_id`. (w14) From the producer, a message held for it is delivered: never sent again; a
        night card's render is the night clock's word it was shown (`show_night`). A viewer's render never counts."""
        if conn is not None and conn is self.producer:
            self.held_cards.pop(msg_id, None)
            drawn = self.night_out.pop(msg_id, None)
            if drawn is not None:
                try:
                    drawn()
                except Exception as e:  # noqa: BLE001 - a render is recorded whatever the night clock does with it
                    log("night_error", session=self.sid, error=repr(e))
        self.session.append(RENDERS, {"id": msg_id, "emitted_at": self.emitted.get(msg_id), "rendered_at": now_local()})

    # the server's End (w12) ---------------------------------------------------------------------------------------

    def end_msg(self) -> dict[str, Any]:
        return message(END, session_id=self.sid, reason=SERVER_STOP)

    async def ask_end(self) -> bool:
        """`familiar stop` on a session whose phone may hold audio it has not sent: the request is kept (session.json
        `end_asked` and an `end_asked` event, once), then `end` goes to the producer if one that ends when asked is
        attached. Every producer that attaches later is sent it again (`Hub.attach_producer`). True when it went."""
        msg = self.mark_end_asked()
        conn = self.producer
        sent = conn is not None and conn.accepts_end and await conn.send(self.end_msg())
        if msg is not None:
            await self.send_event(msg, {"reason": SERVER_STOP})
        return sent

    def mark_end_asked(self) -> dict[str, Any] | None:
        """The request to end kept, with no pause (session.json `end_asked` and its `end_asked` event row, once): (w17)
        a phone handing over marks the other's session before anything else can run. Returns the event to send, or
        None when it was already asked."""
        if self.meta.get("end_asked"):
            return None
        self.meta["end_asked"] = {"at": now_local(), "reason": SERVER_STOP}
        self.session.write_meta()
        return self.record("end_asked", reason=SERVER_STOP)

    # lifecycle -----------------------------------------------------------------------------------------------------

    async def finalize(self, reason: str | None = None) -> None:
        """Stop the session: drain the engines, write the last rows and session.json, leave the hub. *(audit T2)* Each
        feature's step runs on its own (`stop_step`): one that raises is logged `stop_step_error` and the stop goes on.
        The session's own end (`end_session`) runs in a `finally`, so whatever fails before it the phone is told
        `stopped`, the session leaves the hub and lets its hold go, and `stopped_at` is written when the disk allows: a
        session is never left stopping for ever."""
        if self.stopped or self.stopping:
            return
        self.stopping = True
        with self.stop_step("converse"):                  # (w22 C) a guest's conversation ends as the stop begins
            await self.converse.close("stopped")
        stop_deep = getattr(self.listener, "stop_deep", None)
        if stop_deep is not None:                         # (w18) a deeper look under way is closed as the stop begins
            with self.stop_step("deep"):
                stop_deep()
        # (w12) Its producer's own `stop` (no reason) of a session asked to end: the phone has sent all it recorded,
        # so the session never reopens (`reopens`).
        by = STOPPED_BY if reason is None and self.meta.get("end_asked") else None
        if self.meta.get("end_asked") and reason != SERVER_STOP:
            # (w12) Asked to end from the server: every stop of it is that stop, its phone's or the server's own.
            log("stop_as_asked", session=self.sid, reason=reason)
            reason = SERVER_STOP
        try:
            await self.wind_down()
        finally:
            await self.end_session(reason, by)

    @contextlib.contextmanager
    def stop_step(self, step: str) -> Iterator[None]:
        """(audit T2) One step of a stop: an exception in it is logged `stop_step_error` with the step's name (a full
        disk, a torn row, a bug in one feature), and the stop goes on to the next."""
        try:
            yield
        except Exception as e:  # noqa: BLE001 - one step's failure never leaves the session stopping
            log("stop_step_error", session=self.sid, step=step, error=repr(e), where=raised_at(e))

    async def wind_down(self) -> None:
        """(audit T2) `finalize`'s feature steps, in order, each on its own: drain the engines, then settle what the
        desk, the phone's words, his day, the listener, the talks, the afterglow, the energy meter and the ledger
        hold."""
        self.silence += 1
        self.pending_speak.clear()
        with self.stop_step("close_all"):
            await self.close_all("stopped")               # decided when stop starts, before the engines drain
        if self.ack_handle is not None:
            self.ack_handle.cancel()
            self.ack_handle = None
        if self.grace_handle is not None:
            self.grace_handle.cancel()
            self.grace_handle = None
        for t in self.tasks:
            t.cancel()
        with self.stop_step("strike"):                    # (d3; Astra on 9ea22921, item 11) one not yet written: again
            finish_strikes(self.session)
        with self.stop_step("more"):
            await self.more_cut("stopped")                # (w13) a `more` still being written ends with the session
        if self.stt_task is not None:
            with self.stop_step("stt"):
                self.stt_q.put_nowait(None)
                await self._wait(self.stt_task)
                assert self.stt is not None
                try:
                    for line in await asyncio.wait_for(self.stt.finish(), FINISH_TIMEOUT):
                        await self.emit_guarded(line)
                except Exception as e:
                    log("stt_finish_error", session=self.sid, error=repr(e))
        # (w22 H) Every line is in: a press still waiting for its stretch keeps it now, before the files close.
        self.heard_all = True
        for task in list(self.highlights_keeping):
            with self.stop_step("highlight"):
                await self._wait(task)
        # (w12) A key said alone ends as it is; what his words to the app asked for while off is done now (its items
        # logged unconfirmed while still off, its questions owed a notice), before the listener's queue closes.
        with self.stop_step("desk"):
            actions, claimed = self.desk.close()
            await self.desk_act(actions)
            await self.take_claimed(claimed)              # (w14) a line an item said alone takes leaves the talks
        with self.stop_step("words"):
            for words in self.words_held:                 # (w16) the phone's lines held off the record: never taken
                why = "off_record" if self.said_off(words) else "stopped"   # (w15) said in the pause: no words kept
                self.words_row(self.words_entry(self.new_id("w"), words, why))
        self.words_held = []
        with self.stop_step("desk_release"):
            await self.desk_release()
        with self.stop_step("day"):
            await self.day_settle()                       # (w14) his day's reads still running end before the stop
        if self.desk_handle is not None:
            self.desk_handle.cancel()
            self.desk_handle = None
        if self.lis_task is not None:
            with self.stop_step("listener"):
                self.lis_q.put_nowait(None)
                await self._wait(self.lis_task)
        self.unsaid += [arg for kind, arg in self.held if kind == "said"]   # (w8) typed while off, never asked
        self.unasked += [arg for kind, arg in self.held if kind == "help"]
        self.undirected += [arg for kind, arg in self.held if kind == DIRECT]
        self.held = []
        finish = getattr(self.listener, "finish", None)
        if finish is not None:
            # A request already in flight when the session stopped still gets its card and spend row, once.
            try:
                for reply in await asyncio.wait_for(finish(), FINISH_TIMEOUT):
                    await self.take_guarded(reply)
            except Exception as e:
                log("listener_finish_error", session=self.sid, error=repr(e))
        if self.talk_task is not None and not self.talk_task.done():
            # (w14) A talk card being written: its rows are kept if it ends soon; its card is never shown now.
            with self.stop_step("talks"):
                try:
                    await asyncio.wait_for(asyncio.shield(self.talk_task), TALK_FINISH_S)
                except Exception as e:                    # too slow (TimeoutError), or it failed
                    self.talk_task.cancel()
                    log("talk_abandoned", session=self.sid, error=type(e).__name__)
                    if self.talk_rid is not None and self.listening.pop(TALK_KEY, None) is not None:
                        await self.listener_done(self.talk_rid, "held", "stopped", None, None, None, [])
        if self.room is not None:                         # (D3) a talk naming none, its hallway waiting on reads,
            with self.stop_step("room"):                  # ends where they began (Astra on fa90e0c8, item 1)
                for change in self.room.alone_stop():
                    await self.room_act(change)
        with self.stop_step("settle_lines"):
            self.settle_lines(force=True)                 # (w14) nothing waits past the end
        if self.attendance is not None:                   # (w14) the talk he is in ends with the session
            try:
                self.attendance.stop(fclock.now())
            except Exception as e:
                log("attended_error", session=self.sid, error=type(e).__name__)
        with self.stop_step("afterglow"):
            await self.end_afterglow()
        if self.unsaid:
            unsaid, self.unsaid = self.unsaid, []
            with self.stop_step("unsaid"):
                await self.unanswered(unsaid, "stopped")
        if self.unasked:
            unasked, self.unasked = self.unasked, []
            with self.stop_step("unasked"):
                await self.unanswered([a.question for a in unasked], "stopped", help=True)
        if self.undirected:                               # (w16) direct questions held while off, never asked
            undirected, self.undirected = self.undirected, []
            for d in undirected:
                with self.stop_step("undirected"):
                    await self.unanswered((d.question,), "stopped", said=True)
        with self.stop_step("energy"):
            await self.finish_energy()
        if self.ledger is not None:
            with self.stop_step("ledger"):
                await self.ledger_finish()                # (w14) the last words' promises are kept too
        if getattr(self.listener, "decide_state", None) is not None:   # (w13) a look's spend rides in the next
            with self.stop_step("status"):
                await self.broadcast_status()             # status: the last one carries the session's whole spend
        with self.stop_step("close_all"):
            await self.close_all("stopped")

    async def end_session(self, reason: str | None, by: str | None) -> None:
        """(audit T2) The session's own end, run whatever came before it: the `stopped` event, audio.pcm on disk,
        `stopped_at` and the spend in session.json, out of the hub, the hold let go, and `stopped` to its phone. Each
        write on its own, so a full disk costs the rows it cannot write and never the rest."""
        with self.stop_step("stopped_event"):
            await self.event("stopped", **({"reason": reason} if reason else {}), **({"by": by} if by else {}))
        with self.stop_step("fsync"), contextlib.suppress(OSError):
            await asyncio.get_running_loop().run_in_executor(None, _fsync, self.session.path / "audio.pcm")
        self.meta["stopped_at"] = now_local()
        with self.stop_step("energy_spend"):
            readings = self.session.rows(fenergy.ENERGY_FILE)
            if readings:                                  # (w14) the energy readings' own spend, shadow included
                self.meta["energy_spend"] = {"usd": round(sum(float(r.get("usd") or 0) for r in readings), 6),
                                             "readings": len(readings),
                                             "shown": sum(1 for r in readings if r.get("shown"))}
        spend = None
        with self.stop_step("spend"):                     # a torn requests row costs the summary, never stopped_at
            spend = spend_summary(self.session.rows(REQUESTS), self.meta["started_at"], self.meta["stopped_at"])
        with self.stop_step("session_json"):
            self.session.stop(spend)
        if self.hub.archive is not None and not self.hub.closing:
            with self.stop_step("archive"):               # (w18) its files to the archive now, off the live loop
                self.hub.archive.ship(self.session.path, self.sid, "stopped")
        self.stopped = True
        self.hub.live.pop(self.sid, None)
        fsessions.release(self.hold)                      # (w12) no server holds it now
        self.hold = None
        self.ended.set()
        if self.producer is not None:                     # (w12) with the reason when the stop was not its own
            with self.stop_step("send_stopped"):
                await self.producer.send(message("stopped", session_id=self.sid,
                                                 **({"reason": reason} if reason else {})))

    async def _wait(self, task: asyncio.Task) -> None:
        try:
            await asyncio.wait_for(task, FINISH_TIMEOUT)
        except asyncio.TimeoutError:
            task.cancel()
            log("engine_timeout", session=self.sid)
        except Exception as e:
            log("engine_error", session=self.sid, error=repr(e))


def load_people() -> fpeople.People | None:
    """The people file FAMILIAR_PEOPLE names, read when a session opens; a file that cannot be read shows no one."""
    if not os.environ.get("FAMILIAR_PEOPLE"):
        return None
    try:
        people = fpeople.from_env()
    except Exception as e:
        log("people_unavailable", error=repr(e))
        return None
    if people is not None and people.skipped:
        log("people_skipped", entries=people.skipped)    # (W9) entries with no name: their own cards only
    return people


def more_deadline() -> float:
    """(w13) Seconds after which the server answers a `more` late: FAMILIAR_ANSWER_DEADLINE (its default when the
    setting is bad) and MORE_SLACK, past the listener's own bound."""
    try:
        return fcanon.answer_within() + MORE_SLACK
    except ValueError:
        return fcanon.ANSWER_WITHIN + MORE_SLACK


def more_answer(row: dict[str, Any]) -> dict[str, Any]:
    """(w13) The `more` message for a more.jsonl row: its text, or its error."""
    if row.get("text"):
        return message(MORE, id=row["id"], text=row["text"], emitted_at=row["at"])
    return more_error(row["id"], str(row.get("error") or "error"))


def more_kept(row: dict[str, Any]) -> bool:
    """(w13) Whether a more.jsonl row is an answer kept for every repeat: its text, or the model's own refusal or
    nothing to add (`MORE_KEPT`). A row an older server kept for a failure that may pass is not."""
    return bool(row.get("text")) or row.get("error") in MORE_KEPT


def more_error(card_id: str, reason: str) -> dict[str, Any]:
    """(w13) A `more` with no text, and why: a reason of NO_ANSWER or of MORE_REFUSED."""
    return message(MORE, id=card_id, error=reason)


def load_history(session: Session) -> list[dict[str, Any]]:
    """Every transcript, card, event, proposal and speak message of a session on disk, in the order they were emitted.
    A proposal that never reached a client is not part of it; a `speak` is rebuilt from its event and its proposal."""
    rows = []
    for name, kind in ((TRANSCRIPT, "transcript"), (CARDS, "card")):
        for r in session.rows(name):
            rows.append({"type": kind, **r})
    unsent = unsent_proposals(session)
    proposals = {p["id"]: p for p in session.rows(PROPOSALS) if "id" in p}
    rows += [{**p, "type": "proposal"} for pid, p in proposals.items() if pid not in unsent]
    for e in session.rows(EVENTS):
        prop = proposals.get(e.get("proposal_id")) if e.get("kind") == "speak" else None
        if prop is not None:                              # on the wire the speak went out just before its event
            rows.append(message("speak", id=prop["id"], agent=prop["agent"], text=prop["text"], emitted_at=e["at"]))
        rows.append({"type": "event", **e})
    rows += [fenergy.wire(r) for r in session.rows(fenergy.ENERGY_FILE) if r.get("shown")]   # (w14)
    # A stable sort: rows with the same millisecond keep file order, and events keep the order they were written.
    return sorted(rows, key=lambda m: m.get("emitted_at") or m.get("at") or "")


SPOKEN_NEVER = "spoken_never"   # (w20) a proposal's close reason with his `spoken` `never`: never sent
SILENT_CLOSES = ("talk_mode", "off_record", "stopped", SPOKEN_NEVER)   # reasons a proposal can close with unsent


def listener_count(session: Session) -> int:
    """The highest `r<n>` a session's request rows name, so a revived session's next listener id is new."""
    ids = [str(r.get("listener_id") or "") for r in session.rows(REQUESTS)]
    return max((int(i[1:]) for i in ids if i[:1] == "r" and i[1:].isdigit()), default=0)


def unsent_proposals(session: Session) -> set[str]:
    """Proposals that never reached a client. A close says so with `sent` (false: never offered; true: offered). A
    session from before that marker is read from its events: an open proposal, or one accepted, dismissed or
    expired, was sent; one closed by talk, off the record or stop counts as sent only if the session was casual and
    on the record at its emission (a stop also needs a sign a client had it: a render, a react, or a second before
    the close). Ambiguous rows are unsent: a proposal is never shown that might not have been offered."""
    events = session.rows(EVENTS)
    closes = {e.get("proposal_id"): e for e in events if e.get("kind") == "proposal_closed"}
    touched = ({e.get("target_id") for e in events if e.get("kind") == "react"}
               | {r.get("id") for r in session.rows(RENDERS)})
    unsent: set[str] = set()
    for prop in session.rows(PROPOSALS):
        pid, close = prop.get("id"), closes.get(prop.get("id"))
        if not isinstance(pid, str) or close is None:
            continue
        if "sent" in close:
            if close["sent"] is False:
                unsent.add(pid)
            continue
        if close.get("reason") not in SILENT_CLOSES:
            continue
        born = _wall(prop.get("emitted_at"))
        if born is None or not _offered(session, events, born):
            unsent.add(pid)
        elif close.get("reason") == "stopped" and pid not in touched:
            ended = _wall(close.get("at"))
            if ended is None or ended - born < 1.0:
                unsent.add(pid)
    return unsent


def _offered(session: Session, events: list[dict[str, Any]], born: float) -> bool:
    """Whether a proposal emitted at `born` (epoch seconds) went to clients: casual, on the record, not stopped. An
    event in the same millisecond that would have kept it back counts as before it."""
    mode, out = session.meta.get("mode") or MODES[0], False
    for e in events:
        at = _wall(e.get("at"))
        if at is None or at > born:
            break
        kind = e.get("kind")
        if kind == "mode" and e.get("mode") in MODES and (at < born or e["mode"] != "casual"):
            mode = e["mode"]
        elif kind == "ai_out":
            out = True
        elif kind == "ai_in" and at < born:
            out = False
        elif kind == "stopped":
            return False
    return mode == "casual" and not out


def owed_speech(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Accepted speech the producer never took, as (proposal id, speak time): a `speak` event marked
    `delivered: false` with no silence boundary (talk mode, off the record, stop) after it. A late delivery is
    recorded per id in deliveries.jsonl, which the caller subtracts."""
    owed: dict[str, str] = {}
    for e in events:
        kind = e.get("kind")
        if kind == "speak" and e.get("delivered") is False and isinstance(e.get("proposal_id"), str):
            owed[e["proposal_id"]] = str(e.get("at"))
        elif kind in ("ai_out", "stopped") or (kind == "mode" and e.get("mode") == "talk") or (
                kind == "prefs" and e.get("spoken") == fmixer.NEVER):   # (w20) his `spoken` `never` cancels it too
            owed.clear()
    return list(owed.items())


def out_reason(session: Session) -> str | None:
    """(w15) The reason of the `ai_out` that left the session out (`no_ais`), or None: on the record, or out by tap."""
    reason: str | None = None
    for e in session.rows(EVENTS):
        if e.get("kind") == "ai_out":
            reason = e.get("reason") if e.get("reason") == frules.NO_AIS else None
        elif e.get("kind") == "ai_in":
            reason = None
    return reason


def ask_key(e: dict[str, Any]) -> str | None:
    """(w15) The key (`rules.Talk.key`) of the talk an event names, or None."""
    talk = e.get("talk")
    if not isinstance(talk, dict) or not talk.get("starts_at"):
        return None
    return f"{talk['starts_at']} {talk.get('title') or ''}"


def rules_marks(session: Session) -> set[str]:
    """(w15) The talks a revived session already raised the no-AIs card for by the schedule, so it is not raised
    twice: one he answered (a STAY, or a LEAVE) or whose card is still held, never one his own pause ended
    unanswered (`Live.end_asks`)."""
    asked: set[str] = set()
    held: set[str] = set()
    for e in session.rows(EVENTS):
        kind = e.get("kind")
        if kind == "no_ais_ask" and e.get("by") == "schedule" and (k := ask_key(e)) is not None:
            held.add(k)
        elif kind == "no_ais_stay" or kind == "ai_out" and e.get("reason") == frules.NO_AIS:
            asked, held = asked | held, set()
        elif kind == "ai_out":
            held = set()
    return asked | held


def held_asks(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """(w15, review R6) The asks a session still holds for its phone, by id, from its events: each `no_ais_ask` that
    no answer met after it (a `no_ais_stay`, or any `ai_out`). A revived session holds them again; `Live.asks_due`
    drops those whose time is up."""
    held: dict[str, dict[str, Any]] = {}
    for e in events:
        if e.get("kind") == "no_ais_ask" and isinstance(e.get("id"), str):
            held[e["id"]] = {"type": "event", **e}
        elif e.get("kind") in ("no_ais_stay", "ai_out"):
            held.clear()
    return held


def ask_until(e: dict[str, Any]) -> dt.datetime | None:
    """(w15, review R6) Until when a held ask is still asked: its talk's `until`; with no talk (a speech request heard
    between talks), TALK_LEN after the request was made (as a talk with no end runs). None: it cannot be read, and it
    is held until an answer."""
    talk = e.get("talk") if isinstance(e.get("talk"), dict) else {}
    until = frules._aware(talk.get("until"))
    if until is not None:
        return until
    made = frules._aware(e.get("requested_at") or e.get("at"))
    return made + frules.TALK_LEN if made is not None else None


def ended_out(session: Session) -> bool:
    """Whether the session's last `ai_out`/`ai_in` event left it out."""
    out = False
    for e in session.rows(EVENTS):
        if e.get("kind") == "ai_out":
            out = True
        elif e.get("kind") == "ai_in":
            out = False
    return out


def day_fresh(card: dict[str, Any]) -> bool:
    """(w14) A `day` card is fresh while the part of the day it was shown in lasts, on the conference's clock (W14 Day:
    its "Next:" names times in that part): the day and part of its `day.at` are now's. One that cannot be read is
    fresh."""
    day = card.get("day") if isinstance(card.get("day"), dict) else {}
    try:
        shown = dt.datetime.fromisoformat(str(day["at"]))
        at = fclock.now()
        return myday.day_of(shown) == myday.day_of(at) and myday.part_of_day(shown) == myday.part_of_day(at)
    except Exception:
        return True


def _wall(at: Any) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(at)).timestamp()
    except ValueError:
        return None


def record_clock(session: Session) -> tuple[list[tuple[int, float]], tuple[int, float | None] | None]:
    """The session's off-the-record spans from its events (`capture.off_record`)."""
    return fcapture.off_record(session.rows(EVENTS), session.samples())


def paused_spans(events: list[dict[str, Any]], after: int) -> list[dict[str, str | None]]:
    """Every off-the-record span that began at or after sample `after`, in order, as `{from, to}`: the local times of
    its `ai_out` and `ai_in` events (`to` None while still off). An `ai_out` without `samples` counts as after."""
    spans: list[dict[str, str | None]] = []
    out: dict[str, str | None] | None = None
    for e in events:
        if e.get("kind") == "ai_out" and out is None:
            n = e.get("samples")
            out = {"from": str(e.get("at")), "to": None}
            if not isinstance(n, int) or n >= after:
                spans.append(out)
        elif e.get("kind") == "ai_in" and out is not None:
            out["to"] = str(e.get("at"))
            out = None
    return spans


def off_walls(events: list[dict[str, Any]]) -> list[tuple[float, float | None]]:
    """(w15, the Captain's fix 2) Every off-the-record span of a session's events (`paused_spans`), in wall seconds:
    (its `ai_out`, its `ai_in` or None while open). A time that cannot be read holds more, never less."""
    walls: list[tuple[float, float | None]] = []
    for span in paused_spans(events, 0):
        began = _wall(span["from"])
        walls.append((-math.inf if began is None else began, None if span["to"] is None else _wall(span["to"])))
    return walls


@dataclass(frozen=True)
class HeldDay:
    """(w14) A `day` card made while he was off the record: shown, in order with the Desk's other actions, at his
    return. (w13) `ids`: the lines it answers, whose refs it carries."""

    card: dict[str, Any]
    ids: tuple[str, ...] = ()


def keyed_of(session: Session) -> tuple[str, str] | None:
    """(w21 repair 2) A saved session's id and realm, as its own record (`session.json`) gives them; None when the
    record names no realm Familiar knows."""
    realm = session.meta.get("realm")
    return (str(session.meta["session_id"]), realm) if realm in REALMS else None


@dataclass
class TypedNote:
    """(w21) A typed line that is a note about a person (CHAT): its `say` event's id, the note as read, everyone its
    name may be, the row once kept, and whether its cards have shown."""

    id: str
    note: fnotes.Typed
    found: list[fnotes.Who]
    row: dict[str, Any] | None = None
    shown: bool = False


NOTE_NOT_KEPT = "Could not keep the note: the server could not write it. Type it again in a moment."


def day_line(words: str) -> str:
    """(w13) A typed "my day" line as a notice quotes it: his words, or (none) the key."""
    return f"my day: {words}" if words else "my day"


def place_forms(place: list[Any]) -> set[str]:
    """(d1) The words that show the name at one place of a line was heard: `people.forms` of everyone it may be."""
    return {w for person, _, heard_as in place for w in fpeople.forms(person, heard_as)}


def engaged_cards(events: list[dict[str, Any]]) -> set[str]:
    """(d1) The cards he rated (a `react` of any verdict but `dismiss`) or typed about (a `say` with `about`): their
    person's repeat is 10 minutes again, not an hour."""
    out: set[str] = set()
    for e in events:
        if e.get("kind") == "react" and e.get("verdict") != "dismiss" and e.get("target_id"):
            out.add(str(e["target_id"]))
        elif e.get("kind") == "say" and isinstance(e.get("about"), dict) and e["about"].get("id"):
            out.add(str(e["about"]["id"]))
    return out


def app_card(about: dict[str, str] | None) -> bool:
    """(w12) A card about his words to the app (an answer, a confirmation, or a notice that may quote him): never the
    agent's, so a rating of it is not carried to the listener."""
    kind, text = (about or {}).get("kind"), (about or {}).get("text", "")
    # (w16) nor a talk's START card, which is the clock's (Merge's verifier on 31639640)
    return kind in (HELP, NOTED, MARK, DAY) or kind == NOTICE and (fhelp.app_notice(text) or ftalk_signal.is_card(text)
                                                                  or froom.is_card(text))   # (w22 T1)


ROOM_KINDS = ("comment", "question", "fact", "remember")   # (w18) the kinds the room's listener (and a look) writes
ROOM_FIELDS = frozenset({"type", "id", "kind", "text", "emitted_at", "replaces", "quick", "deep", "facet",
                         "highlight"})            # (w22 H) a press's look writes about the room's lines too
ROOM_TRIGGERS = ("pause", "interval", "gate", DEEP, HIGHLIGHT)   # (w18) the requests the room's speech starts
# (w19) The room listener's own looks: a card of one shown on his phone, or a line one offers to say, nudges the deeper
# look. A gate's never does: its writer is Opus already, and a look there would be a second Opus call on one moment.
QUICK_TRIGGERS = ("pause", "interval")


def deep_lists(msg: dict[str, Any], *refused: Container[str]) -> bool:
    """(w18) A card the deeper look may list (and, a look's own, tell the room of): an allow-list of the room's own,
    so a new kind stays out until it is named here. A card of the room's listener or of a look (a kind it writes, with
    no field beyond those such a card carries: never an answer to a line he typed, which carries `ref`, nor a direct
    question's, which carries `agent`), a person card (a name heard) or a talk card. `refused`: ids the server knows
    are not the room's though the card cannot say so (`direct_ids`; `unlisted`, an answer to a typed line sent with no
    `ref`). Never his words to the app, a notice, an afterglow, a ledger card or any other."""
    cid = msg.get("id")
    if any(cid in ids for ids in refused) or "agent" in msg:
        return False
    kind = msg.get("kind")
    if kind in ("person", ftalks.KIND):
        return True
    return kind in ROOM_KINDS and set(msg) <= ROOM_FIELDS


def held_says(session: Session, to: str | None = None) -> list[dict[str, Any]]:
    """What Atin typed since the stretch off the record began (its first `ai_out`; his LEAVE inside a viewer's pause
    is a second one), if the session ended out: held, not yet given to the listener. (w12)
    `to` None: his lines to the agent; `APP`: his lines to the app (each `say` event, for its id and time; (w13)
    its ref, and the card it is about)."""
    held: list[dict[str, Any]] = []
    out = False
    for e in session.rows(EVENTS):
        if e.get("kind") == "ai_out":
            if not out:                                   # (verification of b3d09204, v7) only a stretch's first:
                held = []                                 # his LEAVE inside a viewer's pause is a second `ai_out`
            out = True
        elif e.get("kind") == "ai_in":
            held, out = [], False
        elif e.get("kind") == "stopped" and to == APP:
            held = []                                     # (w12) settled at that stop: logged, or owed a notice
        elif e.get("kind") == "say" and isinstance(e.get("text"), str) and e.get("to") == to:
            held.append(e)
    return held if ended_out(session) else []


def refs_of(fields: dict[str, Any]) -> list[str]:
    """(w13) The refs a card, proposal or owed notice carries (`protocol.ref_fields`): `refs`, else `ref`, else none."""
    return [str(r) for r in fields.get("refs") or ([fields["ref"]] if fields.get("ref") else [])]


def typed_line(say: dict[str, Any]) -> str:
    """(w13) A `say` event's line as the listener is given it: with the card it is about, when there is one; (d3;
    Astra on 1a756d96, item 2) and its id, which a strike that takes it names."""
    about = read_about(say.get("about")) if say.get("about") is not None else None
    return Typed(say["text"], about, str(say["id"]) if say.get("id") is not None else None)


def held_struck(kind: str, arg: Any, start: float, end: float, gone: frozenset[str]) -> bool:
    """(d3; Astra on 1a756d96, item 2) Whether a thing held for the room's listener (off the record, or owed a notice
    at the stop) is of a span struck at his tap: a line heard in it; a line he typed in it (its `say` event's id, as
    the strike's plan took it: one typed after the span stays); an app or a direct question one of whose lines it
    took; or a reaction to a card or proposal it took, which may quote it."""
    if kind == "heard":
        return fstrike.within([(start, end)], float(arg.get("audio_start") or 0.0),
                              float(arg.get("audio_end") or arg.get("audio_start") or 0.0))
    if kind == "said":
        return getattr(arg, "id", None) in gone
    if kind in ("help", DIRECT):
        return not gone.isdisjoint(str(i) for i in getattr(arg, "ids", ()) or ())
    if kind == "react":
        return str(arg[0]) in gone
    return False


def settled_refs(session: Session) -> dict[str, dict[str, Any]]:
    """(w13) The card, proposal or notice that settled each typed line's ref, from the files: a proposal that reached
    a client, then the cards (a talk-mode answer is the card)."""
    unsent = unsent_proposals(session)
    found: dict[str, dict[str, Any]] = {}
    for name, kind in ((PROPOSALS, "proposal"), (CARDS, "card")):
        for m in session.rows(name):
            if kind == "proposal" and m.get("id") in unsent:
                continue
            for ref in refs_of(m):
                found[str(ref)] = {"type": kind, **m}
    return found


def session_mode(session: Session) -> str:
    """The mode a session is in: its starting mode, then each `mode` event."""
    mode = session.meta.get("mode") or MODES[0]
    for e in session.rows(EVENTS):
        if e.get("kind") == "mode" and e.get("mode") in MODES:
            mode = e["mode"]
    return mode


def session_decide_by(session: Session, default: str) -> str:
    """(w13) Who a session asks to decide: its start's `decide_by` (else `default`), then each `decide` event."""
    by = session.meta.get("decide_by")
    by = by if by in DECIDE_BY else default
    for e in session.rows(EVENTS):
        if e.get("kind") == "decide" and e.get("by") in DECIDE_BY:
            by = e["by"]
    return by


def ended_by_grace(session: Session) -> bool:
    """The session was finalized because its producer never came back within the grace period, or *(w12)* as the
    server shut down (a deploy is not an operator's stop: every phone is away by then). Only a private-canon session
    can be reopened this way: a finished wave-1 public session keeps its receipt."""
    if session.meta.get("canon") != CANON:
        return False
    stops = [e for e in session.rows(EVENTS) if e.get("kind") == "stopped"]
    return bool(stops) and stops[-1].get("reason") in REOPENS


def stopped_by_producer(session: Session) -> bool:
    """(w12) Asked to end, its last stop was its producer's own `stop`: the phone had sent all it recorded."""
    stops = [e for e in session.rows(EVENTS) if e.get("kind") == "stopped"]
    return bool(stops) and stops[-1].get("by") == STOPPED_BY


def reopens(session: Session, accepts_end: bool) -> bool:
    """A stopped session a returning producer takes up again: (w12) one asked to end from the server, for a producer
    that ends when asked (it is sent `end` and sends what it recorded), unless its phone already stopped it (a lost
    `stopped`: nothing is left to take); else one closed after the grace period."""
    if session.meta.get("end_asked"):
        return accepts_end and session.meta.get("canon") == CANON and not stopped_by_producer(session)
    return ended_by_grace(session)


def stopped_msg(session_id: str, meta: dict[str, Any]) -> dict[str, Any]:
    """`stopped` to a producer that came back to a session that stays stopped: (w12) with the reason when it was asked
    to end from the server."""
    return message("stopped", session_id=session_id, **({"reason": SERVER_STOP} if meta.get("end_asked") else {}))


def session_with_start_id(start_id: str) -> Session | None:
    """The newest session on disk opened by a `start` with this start_id (a retry comes within minutes, so only the
    last two days of each realm are searched)."""
    for realm in REALMS:
        days = sorted((realm_root(realm) / "sessions").glob("*"), reverse=True)[:2]
        for day in days:
            for meta in sorted(day.glob(f"*/{SESSION_JSON}"), reverse=True):
                with contextlib.suppress(OSError, ValueError):
                    if json.loads(meta.read_text()).get("start_id") == start_id:
                        return Session.open(meta.parent)
    return None


def disk_status(session: Session) -> dict[str, Any]:
    m = session.meta
    usd = sum(float(r.get("usd") or 0) for r in session.rows(REQUESTS))
    return message("status", session_id=m["session_id"], realm=m["realm"], agent=m["agent"], canon=m["canon"],
                   mode=session_mode(session),
                   decide_by=session_decide_by(session, DECIDE_BY[0]), jev=False,
                   input=m["input"], ai_out=ended_out(session), spend_usd=round(usd, 6), samples=session.samples(),
                   consent=any(e.get("kind") == "consent" for e in session.rows(EVENTS))
                   if m["realm"] == "company" else None, ai_out_reason=out_reason(session),
                   **({"spend": disk_spend(session, usd)} if fmixer.on() else {}))   # (w20)


def disk_spend(session: Session, usd: float) -> dict[str, float]:
    """(w20) `status` `spend` of a session shown from disk: its spend over its wall time, to its stop or to now."""
    m = session.meta
    try:
        end = m.get("stopped_at") or dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
        got = spend_summary([{"usd": usd}], m["started_at"], end)
    except (KeyError, TypeError, ValueError):
        return {"usd": round(usd, 6), "usd_per_hour": 0.0}
    return {"usd": got["usd"], "usd_per_hour": got["usd_per_hour"]}


class Hub:
    """All live sessions and connections, and the rules of the protocol."""

    def __init__(self, stt_factory: Any, listener_factory: Any, *, proposal_ttl: float = PROPOSAL_TTL,
                 talk_writer: Any = None, energy: str = "off", energy_cfg: fenergy.Config | None = None,
                 afterglow_factory: Any = None, typed_proposal_ttl: float = TYPED_PROPOSAL_TTL):
        for name, ttl in (("proposal_ttl", proposal_ttl), ("typed_proposal_ttl", typed_proposal_ttl)):
            if not proposal_ttl_valid(ttl):
                raise ValueError(f"{name} must be above 0 and at most {PROPOSAL_TTL_MAX:g} s, not {ttl!r}")
        self.stt_factory = stt_factory
        self.listener_factory = listener_factory
        self.talk_writer = talk_writer                    # (w14) makes a session's talk card writer, or None
        self.afterglow_factory = afterglow_factory     # (w14) SessionInfo -> afterglow.Composer, or None
        self.proposal_ttl = float(proposal_ttl)
        self.typed_proposal_ttl = float(typed_proposal_ttl)   # (w16) a proposal that answers a typed line
        self.decide_default = decide_by_default()        # (w13) for a start that names no decide_by
        self.one_phone = one_phone_on()                   # (w17) a start while another phone records is refused
        self.busy_refusals: dict[tuple[str, str], int] = {}   # (w17) refusals by (session recording, phone refused)
        self.scan_skipped: set[str] = set()               # (w17) sessions the one-phone scan could not read, logged
        self.phone_words = fwords.enabled()               # (w16) FAMILIAR_PHONE_WORDS: off, `words` are dropped
        self.mixer = fmixer.on()                          # (w20) FAMILIAR_MIXER: off, its four `prefs` are ignored
        self.strike = fstrike.on()                        # (d3) FAMILIAR_STRIKE: off, an ask to strike is a line as any
        self.say_cards = say_cards_enabled()              # (w16, F61) FAMILIAR_SAY_CARDS: off, `say_aloud` is refused
        self.room_listener = "off"                        # (w22 T1) `serve --listener`: which reader the room reads by
        if energy not in fenergy.MODES:
            raise ValueError(f"energy must be one of {', '.join(fenergy.MODES)}, not {energy!r}")
        self.energy_mode = energy                         # (w14) `serve --energy`
        self.energy_cfg = energy_cfg or fenergy.Config()
        self.scales: dict[str, fenergy.Scale] = {}
        self.day_reader: Any = None                       # (w14) reads his "my day" words (myday.reader)
        self.day_lock = asyncio.Lock()                    # (w14) one read of his day at a time, in order
        self.ledger_cfg = fledger.Config()                # (w14) off until `serve` reads FAMILIAR_MET/PROMISES
        self.ledger_reader: fledger.Reader | None = None
        self.leave_desk: fleave.Desk | None = None        # (w13 My Card) the app's leave desk (`build_app`)
        self.recovering: set[tuple[str, str]] = set()     # (w13 My Card) cards left a restart is writing: (sid, ref)
        self.live: dict[str, Live] = {}
        self.conns: set[Conn] = set()
        self.closing = False                              # (w12) told to stop: it takes no new connection or session
        self.latest_watchers: set[Conn] = set()
        self._tasks: set[asyncio.Task] = set()
        # (w18) FAMILIAR_ARCHIVE_LIVE with a destination: each session to the archive at its stop and every 90 minutes
        # while it is open, off the live loop; None when off or with no FAMILIAR_ARCHIVE_DEST
        self.archive = farchive_live.Shipper.from_env(log)

    def scale(self, realm: str) -> fenergy.Scale:
        """(w14) His energy scale in `realm`, one per realm for every session of this server."""
        if realm not in self.scales:
            self.scales[realm] = fenergy.Scale.for_realm(realm)
        return self.scales[realm]

    def spawn(self, coro: Any) -> asyncio.Task:
        """A task of the hub's own (a stop, a timer's close, an ack flush): kept until it ends, and *(audit T2)* logged
        `task_error` if it ends in an exception."""
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        t.add_done_callback(log_task_failure)
        return t

    # dispatch ------------------------------------------------------------------------------------------------------

    async def on_text(self, conn: Conn, data: str) -> None:
        try:
            msg = json.loads(data)
        except ValueError:
            await conn.send(error(BAD_MESSAGE, "not JSON"))
            return
        if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
            await conn.send(error(BAD_MESSAGE, "a message is a JSON object with a `type`"))
            return
        kind = msg["type"]
        if self.closing and kind in (START, RESUME, WATCH):
            await conn.close(code=1001)                   # (w12) stopping: the next server takes it
            return
        try:
            if kind == START:
                await self.on_start(conn, msg)
            elif kind == RESUME:
                await self.on_resume(conn, msg)
            elif kind == WATCH:
                await self.on_watch(conn, msg)
            elif kind in (CONSENT, AI_OUT, AI_IN, MODE, SAY, RENDERED, REACT, SPOKEN, STOP, MORE, BADGE, ENERGY_SWITCH,
                          ENERGY_FEEDBACK, DECIDE, LEAVE, NO_AIS_STAY, WORDS, SAY_ALOUD, HIGHLIGHT):
                await self.on_control(conn, kind, msg)
            elif kind == MYDAY:
                await self.on_myday(conn, msg)
            elif kind == NOTE:                            # (w21) a note about a person: session or not
                await self.on_note(conn, msg)
            elif kind == FEEDBACK_MSG:                    # (w22 D3) the FEEDBACK key: session or not
                await self.on_feedback(conn, msg)
            elif kind == CONVERSE:                        # (w22 C) a guest's conversation, opened or ended
                if conn.live is None or conn.live.stopped:
                    await conn.send(error(BAD_MESSAGE, "`converse` needs a session: start, resume or watch first"))
                else:
                    await conn.live.converse.on_converse(conn, msg)
            elif kind == PREFS:                           # (w18) his settings for the session
                await self.on_prefs(conn, msg)
            elif kind == STRIKE_TAP and self.strike:      # (d3) his tap on STRIKE; off, an unknown type as before
                await self.on_strike(conn, msg)
            else:
                await conn.send(error(BAD_MESSAGE, f"unknown message type {kind!r}"))
        except Exception as e:
            log("handler_error", type=kind, error=repr(e))
            # (w13) A `say` it could not take is refused by its ref, so the phone can offer to ask again. (A `react`
            # is not: its client sends it again until it is recorded, w7.)
            answers = {"ref": msg["ref"]} if kind == SAY and ref_valid(msg.get("ref")) else {}
            await conn.send(error(BAD_MESSAGE, "the server could not handle that message", **answers))

    async def on_strike(self, conn: Conn, msg: dict[str, Any]) -> None:
        """(d3) His tap on an offer's STRIKE key: the phone's, in its open session."""
        live, oid = conn.live, msg.get("id")
        if live is None or live.stopped or conn is not live.producer:
            await conn.send(error(BAD_MESSAGE, "`strike` is the phone's, in its open session"))
            return
        if not isinstance(oid, str) or not oid:
            await conn.send(error(BAD_MESSAGE, "`strike` needs the id of an offer"))
            return
        await live.take_strike(conn, oid)

    async def on_myday(self, conn: Conn, msg: dict[str, Any]) -> None:
        """(w14) His day, for the phone's Menu: `pick` and `drop` lists of ids change it (as `familiar myday pick`
        does, via `phone`), `threshold` switches the Threshold; the answer, to this client alone, is his day now.
        (w16) The rules are `myday.menu`'s, which `POST /myday` shares."""
        sid = conn.live.sid if conn.live is not None and conn.live.realm == "personal" else None
        try:
            state = await asyncio.to_thread(myday.menu, msg, sid)
        except myday.BadMenu as e:
            await conn.send(error(BAD_MESSAGE, str(e)))
            return
        await conn.send(message(MYDAY, **state))

    async def on_note(self, conn: Conn, msg: dict[str, Any]) -> None:
        """(w21) A note about a person (the NOTE key): kept in the realm's notes.jsonl and answered, to the sender
        alone, with that person's `person` card carrying their notes and the message's `ref`. No model is asked, so it
        works off the record and on a link with no session (the phone sends its queued notes on one of their own: the
        default realm, `session_id` null). A `ref` already kept is answered again and kept no second time. Nothing goes
        to a session's feed: the agents read the store on their next turn. With FAMILIAR_NOTES off: logged
        `note_ignored`, answered with nothing. Only the note's id reaches the log."""
        if not fnotes.on():
            log("note_ignored")
            return
        ref, text, name, slug, at = (msg.get(k) for k in ("ref", "text", "name", "slug", "at"))
        tags = {"ref": ref} if ref_valid(ref) else {}
        problem = None
        if ref is not None and not ref_valid(ref):
            problem = "a note's `ref` is 1 to 64 of A-Z, a-z, 0-9, _ and -"
        elif not isinstance(text, str) or not fnotes.clean_text(text):
            problem = "a note needs its `text`"
        elif not isinstance(slug, (str, type(None))) or not isinstance(name, (str, type(None))):
            problem = "a note's `slug` and `name` are strings"
        elif not (slug or "").strip() and not fledger.folded(fnotes.clean_name(name)):
            problem = "a note needs the person's `slug` or `name`"
        elif (slug or "").strip() and not NOTE_SLUG_FORM.fullmatch(slug.strip()):
            problem = "a note's `slug` is a people file's, a met- or a note- slug"
        elif at is not None and not isinstance(at, str):
            problem = "a note's `at` is ISO 8601 with its offset"
        if problem is not None:
            await conn.send(error(BAD_MESSAGE, problem, **tags))
            return
        # (w21 repair) The realm is the session's the note was keyed in, from the session's own record, on every
        # kind of link: the live session's; *(repair 2)* else the session this link last named (watched or resumed
        # from disk, after a restart or a stop: `conn.keyed`); else, for a `ref` some realm already kept (sent again
        # on a link of its own), that realm; with none, the default realm.
        keyed = conn.live
        live = keyed if keyed is not None and not keyed.stopped else None
        sid, realm = (keyed.sid, keyed.realm) if keyed is not None else conn.keyed or (None, REALMS[0])
        if sid is None and ref:
            for other in REALMS:
                if await asyncio.to_thread(fnotes.store(other).by_ref, ref) is not None:
                    realm = other
                    break
        people = keyed.people if keyed is not None else load_people()   # the file is one for every realm
        weekend = live.ledger.weekend if live is not None and live.ledger is not None else \
            fledger.Weekend.load(realm_root(realm), people)
        notes = fnotes.store(realm)
        notes.use_people(people)
        slug = (slug or "").strip()
        who = fnotes.known(slug, people, weekend, notes)
        if who is None and fledger.folded(fnotes.clean_name(name)):
            found = fnotes.resolve(str(name), people, weekend, notes)
            who = found[0] if len(found) == 1 else fnotes.for_new(str(name))
        if who is None:                                   # a slug the server does not know, and no name: as given
            who = fnotes.Who(slug, slug, fnotes.KIND)
        try:                                              # (w21 repair) the ref looked up and the note kept in one step
            row, again = await asyncio.to_thread(notes.keep, slug=who.slug, name=who.name, text=text, source="key",
                                                 session_id=sid,
                                                 at=fnotes.local_at(at), ref=ref)
        except OSError as e:                              # the phone keeps it and sends it again
            log("note_error", error=repr(e))
            await conn.send(error(BAD_MESSAGE, "the server could not keep the note; it is sent again", **tags))
            return
        if again:                                         # sent again: kept once, answered again, about whom it kept
            who = fnotes.known(row["slug"], people, weekend, notes) or fnotes.Who(
                row["slug"], str(row.get("name") or row["slug"]), fnotes.KIND)
        card = fnotes.card(who, notes, people, weekend)
        await conn.send(message("card", id=f"c-{row['id']}", kind="person", text=card["text"], person=card["person"],
                                heard=card["heard"], heard_as=None, photo_url=card["photo_url"],
                                emitted_at=now_local(), note_id=row["id"], **tags))
        log("note", id=row["id"], source="key", again=again, realm=realm, session=sid)

    async def on_feedback(self, conn: Conn, msg: dict[str, Any]) -> None:
        """(w22 D3) The FEEDBACK key: his words for the Captain, and the card he wrote them on (`about`), kept once per
        `ref` and answered, to the sender alone, with a `feedback` card carrying that `ref`. No model is asked and no
        line of the room's is involved, so it works off the record, after a stop and on a link with no session (the
        phone sends its items on one of their own, as its notes). It is kept in the session `session_id` names, else
        this link's, else in the default realm's own `feedback.jsonl`. His words never reach the log."""
        ref, text, about, at, named = (msg.get(k) for k in ("ref", "text", "about", "at", "session_id"))
        tags = {"ref": ref} if ref_valid(ref) else {}
        if isinstance(about, dict) and isinstance(about.get("text"), str):   # a long card is cut, never refused
            about = {**about, "text": about["text"].strip()[:ABOUT_TEXT_MAX]}
        card = read_about(about) if about is not None else None
        problem = None
        if not tags:
            problem = f"`feedback` needs a `ref` ({REF_WORDS})"
        elif not isinstance(text, str) or not text.strip():
            problem = "`feedback` needs its `text`"
        elif about is not None and card is None:
            problem = f"a feedback item's `about` is {ABOUT_WORDS}"
        elif not isinstance(at, (str, type(None))) or not isinstance(named, (str, type(None))):
            problem = "a feedback item's `at` and `session_id` are strings"
        if problem is not None:
            await conn.send(error(BAD_MESSAGE, problem, **tags))
            return
        session = None
        if named:
            try:
                session = await asyncio.to_thread(Session.find, named)
            except (OSError, ValueError, KeyError) as e:  # a session that cannot be read never costs him the item
                log("feedback_error", step="session", error=repr(e))
        if session is None and conn.live is not None:
            session = conn.live.session
        at = fnotes.local_at(at) or now_local()
        try:
            before = await asyncio.to_thread(fhelp.lines_before, session.path, at) if session is not None else []
        except (OSError, ValueError) as e:                # the lines around it are context only
            log("feedback_error", step="before", error=repr(e))
            before = []
        row = fhelp.item_row(fhelp.key_item(text.strip(), before), at, fhelp.KEY_SOURCE, card, ref)
        path = (session.path if session is not None else realm_root(REALMS[0])) / FEEDBACK_ITEMS
        try:
            kept, again = await asyncio.to_thread(fhelp.keep_item, path, row)
        except (OSError, ValueError) as e:                # no ref on the error: the phone keeps it and sends it again
            log("feedback_error", step="write", error=repr(e))
            await conn.send(error(BAD_MESSAGE, "the server could not keep the feedback item; it is sent again"))
            return
        sid = session.session_id if session is not None else None
        log("feedback_item", session=sid, source=fhelp.KEY_SOURCE, words=len(str(kept.get("text") or "").split()),
            about=(kept.get("about") or {}).get("kind"), again=again)
        await conn.send(message("card", id=f"fb-{ref}", kind=NOTED, text=fhelp.noted(str(kept.get("text") or "")),
                                emitted_at=now_local(), ref=ref))

    async def on_audio(self, conn: Conn, data: bytes) -> None:
        if conn.live is None or conn.role != "producer":
            await conn.send(error(BAD_MESSAGE, "audio needs a started or resumed session"))
            return
        try:
            first, pcm = fopus.unpack(data) if conn.codec == fopus.OPUS else unpack_frame(data)
        except ValueError as e:
            # (w16) `audio`: a frame this link could not read. An Opus phone sends PCM from then on (a new link).
            log("audio_refused", session=conn.live.sid, codec=conn.codec, error=str(e))
            await conn.send(error(BAD_MESSAGE, str(e), audio=True))
            return
        await conn.live.on_audio(conn, first, pcm)

    async def on_start(self, conn: Conn, msg: dict[str, Any]) -> None:
        if conn.live is not None:
            await conn.send(error(BAD_MESSAGE, "this connection already has a session"))
            return
        err = validate_start(msg)
        if err is None:
            try:
                fcanon.check_start_canon(msg)  # a present canon must be the string private: null and "" are refused
            except fcanon.Refused as exc:
                err = error(exc.code, str(exc))
        if err is None:
            try:
                fcanon.check_start_agent(msg)  # only an absent agent is GregorOvich: null, "" and any other are refused
            except fcanon.Refused as exc:
                err = error(exc.code, str(exc))
        if err is not None:
            log("start_refused", code=err["code"])
            await conn.send(err)
            await conn.close()
            return
        conn.accepts_end = msg.get("accepts_end") is True   # (w12) any other value is absent
        conn.keep_wait = keep_wait_of(msg.get("keep_wait"))   # (w16, CO4)
        conn.ended = msg.get("ended") is True                # (w17)
        conn.codec = fopus.chosen(msg.get("codec"))           # (w16) Opus when asked for and decodable
        start_id = msg.get("start_id")
        if start_id is not None and await self.restart(conn, start_id):
            log_link("start", msg)
            return
        phone = phone_of(msg)                             # (w17) absent: the iPhone
        ended = conn.ended                                # (w17) an ended recording's upload: it records nothing
        on_disk: list[dict[str, Any]] = []
        if self.one_phone and not ended:
            busy = self.recording_elsewhere(phone, [])    # this server's sessions first: a retry reads no disk
            if busy is None:
                on_disk = await self.weigh_disk()
                if conn.ws.closed:
                    return
                # (w17) From here to the hand-over below nothing awaits: no other start or return comes between.
                busy = self.recording_elsewhere(phone, on_disk)
            if busy is not None:
                await self.refuse_busy(conn, phone, *busy)
                return
        log_link("start", msg)                            # (w17) after the refusal: a refused phone retries each second
        realm = msg["realm"]
        session = Session.create(realm, fcanon.check_start_agent(msg), msg.get("canon") or default_canon(realm),
                                 str(msg.get("input") or "unknown"), sample_rate=int(msg.get("sample_rate") or 16000),
                                 mode=msg.get("mode") or MODES[0],
                                 decide_by=msg["decide_by"] if "decide_by" in msg else self.decide_default)
        keep = {"start_id": start_id, "phone": phone if "phone" in msg else None, "ended": True if ended else None}
        if began_at_valid(msg.get("began_at")):
            keep["began_at"] = msg["began_at"]            # (w12) the phone's own Start time
        elif msg.get("began_at") is not None:
            log("began_at_ignored", session=session.session_id, type=type(msg["began_at"]).__name__)
        keep = {k: v for k, v in keep.items() if v is not None}
        if "energy" in msg:                               # (w14) a start may switch the energy readings off
            keep["energy"] = msg["energy"]
        if keep:
            session.meta.update(keep)
            session.write_meta()
        live = Live(self, session, consented=realm != "company")
        try:
            live.start_engines()
        except Exception as e:
            log("engines_failed", session=live.sid, error=repr(e))
            live.hub.live[live.sid] = live
            await live.finalize("engines failed")
            await conn.send(error(BAD_MESSAGE, f"the session's engines could not start: {e}"))
            await conn.close()
            return
        self.live[live.sid] = live
        live.attached(conn)
        conn.live, conn.role = live, "producer"
        conn.keyed = (live.sid, live.realm)               # (w21 repair 2)
        handed = self.hand_over(live, phone, on_disk) if self.one_phone and not ended else []
        self.two_starts(live)
        m = live.meta
        await conn.send(message("started", session_id=live.sid, realm=realm, agent=m["agent"], canon=m["canon"],
                                mode=live.mode, decide_by=live.decide_by, next_sample=0, codec=conn.codec))
        log("producer_codec", session=live.sid, codec=conn.codec)
        await live.event("started", realm=realm, agent=m["agent"], canon=m["canon"], mode=live.mode, input=m["input"],
                         codec=conn.codec, **({"began_at": m["began_at"]} if "began_at" in m else {}),
                         **({"phone": m["phone"]} if "phone" in m else {}))
        if conn.cards is not None or conn.deep_dial is not None or conn.mixer:   # (w18-20) his `prefs`, before
            await live.set_prefs(conn.cards, conn.deep_dial, **conn.mixer)        # the start
        await live.broadcast_status()
        await live.threshold()                            # (w14) the first card of a part of the day
        await offer_pages(self, live)                    # (w14) a talk page's card the phone has not drawn yet
        for watcher in list(self.latest_watchers):
            if watcher.live is not live:                  # "latest" follows the newest session, live or not
                await self.attach_viewer(watcher, live)
        for other, event in handed:                       # (w17) what the hand-over kept, to each session's viewers
            await other.send_event(event, {"reason": SERVER_STOP})

    async def weigh_disk(self) -> list[dict[str, Any]]:
        """(w17) The recent open sessions on disk (`sessions.recent_open`), read off the loop. One that cannot be read
        is left out and logged `phone_scan_skipped`, once a server; never the start's failure."""
        try:
            rows, skipped = await asyncio.to_thread(fsessions.recent_open)
        except Exception as exc:                          # noqa: BLE001
            log("phone_scan_skipped", session=None, error=repr(exc))
            return []
        for path, why in skipped:
            if path not in self.scan_skipped:
                self.scan_skipped.add(path)
                log("phone_scan_skipped", session=Path(path).name, error=why)
        return rows

    def recording_elsewhere(self, phone: dict[str, str],
                            on_disk: list[dict[str, Any]]) -> tuple[str, dict[str, str]] | None:
        """(w17) The newest session another phone records now, as (session id, its phone), or None. Recording: in this
        server, live and not asked to end nor an upload, its producer attached or away under PHONE_GONE_S; on disk only
        (a restart: its phone not back yet), open or stopped as a server shut down (a deploy, the keeper's SIGTERM),
        and its audio written under PHONE_GONE_S ago (one closed after the grace period had its phone away that long).
        A phone never blocks itself."""
        now, wall = asyncio.get_running_loop().time(), time.time()
        found = [(x.sid, phone_of(x.meta)) for x in self.live.values() if x.may_record() and not x.gone(now)]
        found += [(r["session_id"], phone_of(r["meta"])) for r in on_disk if r["session_id"] not in self.live
                  and (r["meta"].get("stopped_at") is None or r["stopped_by"] == SHUTDOWN_REASON)
                  and r["written"] is not None
                  and wall - r["written"] < PHONE_GONE_S]
        others = sorted((f for f in found if f[1]["id"] != phone["id"]), key=lambda f: f[0], reverse=True)
        return others[0] if others else None

    async def refuse_busy(self, conn: Conn, phone: dict[str, str], sid: str, other: dict[str, str]) -> None:
        """(w17) `phone_busy`, then close. Logged at a phone's first refusal and every BUSY_LOG_EVERY-th after."""
        refused = self.busy_refusals[sid, phone["id"]] = self.busy_refusals.get((sid, phone["id"]), 0) + 1
        if refused == 1 or refused % BUSY_LOG_EVERY == 0:    # a refused phone tries again about once a second
            log("phone_busy", session=sid, phone=phone["id"], other_phone=other["id"], refused=refused)
        await conn.send(error(PHONE_BUSY, f"Your {other['name']} is recording. End it there first.",
                              phone=other, session_id=sid))
        await conn.close()

    def hand_over(self, live: Live, phone: dict[str, str],
                  on_disk: list[dict[str, Any]]) -> list[tuple[Live, dict[str, Any]]]:
        """(w17) A start just admitted under FAMILIAR_ONE_PHONE: every session of another phone that might still record
        is asked to end, with no pause, before anything else runs. In this server (each one's phone gone, or the start
        was refused) its request is kept (`mark_end_asked`): its phone is sent `end` when it comes back, and sends the
        rest. On disk only (closed by the server, or open after a crash), it is sealed as `familiar stop` seals it, its
        `stopped_at` kept when it has one. One that cannot be read or written is logged and skipped. Never this
        phone's own, nor an ended recording's upload. Returns the events kept, for the sessions' viewers."""
        handed = []
        for other in list(self.live.values()):
            if other is live or not other.may_record() or phone_of(other.meta)["id"] == phone["id"]:
                continue
            try:
                event = other.mark_end_asked()
            except Exception as exc:                      # noqa: BLE001
                log("phone_take_over_skipped", session=other.sid, by=live.sid, error=repr(exc))
                continue
            if event is not None:
                handed.append((other, event))
            log("phone_took_over", session=other.sid, by=live.sid, phone=phone["id"],
                other_phone=phone_of(other.meta)["id"], state="asked")
        for row in on_disk:
            sid = row["session_id"]
            if sid in self.live or phone_of(row["meta"])["id"] == phone["id"]:
                continue
            try:
                found = Session.open(Path(row["path"]))
                if found.meta.get("end_asked") or fsessions.held_by_server(found.path / AUDIO):
                    continue
                self.seal(found, keep_stopped_at=True)
            except Exception as exc:                      # noqa: BLE001
                log("phone_take_over_skipped", session=sid, by=live.sid, error=repr(exc))
                continue
            log("phone_took_over", session=sid, by=live.sid, phone=phone["id"],
                other_phone=phone_of(row["meta"])["id"], state="sealed")
        return handed

    def reconcile(self, live: Live) -> tuple[dict[str, Any] | None, list[tuple[Live, dict[str, Any] | None]]]:
        """(w17) A producer attaches again (a resume, a repeated start, a session revived or reopened) under
        FAMILIAR_ONE_PHONE: the newest session that records wins. When another phone's newer session records, this one
        is asked to end (its phone is sent `end` with its answer and sends the rest); when only older ones do, they are
        asked to end. With no pause. An ended recording's upload (`ended`) is left alone and asks no other to end.
        Returns this session's kept event, if any, and the others asked."""
        if not live.may_record():
            return None, []
        now = asyncio.get_running_loop().time()
        mine = phone_of(live.meta)["id"]
        rivals = [x for x in self.live.values() if x is not live and x.may_record() and not x.gone(now)
                  and phone_of(x.meta)["id"] != mine]
        if any(x.sid > live.sid for x in rivals):
            newest = max(rivals, key=lambda x: x.sid)
            log("phone_took_over", session=live.sid, by=newest.sid, phone=phone_of(newest.meta)["id"],
                other_phone=mine, state="asked", at="return")
            return live.mark_end_asked(), []
        displaced = []
        for other in rivals:
            displaced.append((other, other.mark_end_asked()))
            log("phone_took_over", session=other.sid, by=live.sid, phone=mine,
                other_phone=phone_of(other.meta)["id"], state="asked", at="return")
        return None, displaced

    def two_starts(self, live: Live) -> None:
        """(w12) A session started within TWO_STARTS_S of another start that is still live: one `two_starts` line per
        such pair, with both ids and the gap in seconds (no words)."""
        live.begun = asyncio.get_running_loop().time()
        for other in list(self.live.values()):
            if other is live or other.begun is None or other.stopping or other.stopped:
                continue
            gap = live.begun - other.begun
            if 0 <= gap <= TWO_STARTS_S:
                log("two_starts", session=live.sid, other=other.sid, gap_s=round(gap, 3))

    async def on_resume(self, conn: Conn, msg: dict[str, Any], answer: str = "resumed") -> None:
        if conn.live is not None:
            await conn.send(error(BAD_MESSAGE, "this connection already has a session"))
            return
        conn.keyed = None                                 # (w21 repair 2) set again by the session it finds
        conn.accepts_end = msg.get("accepts_end") is True   # (w12) any other value is absent
        conn.keep_wait = keep_wait_of(msg.get("keep_wait"))   # (w16, CO4)
        conn.ended = msg.get("ended") is True                # (w17)
        conn.codec = fopus.chosen(msg.get("codec"))           # (w16) Opus when asked for and decodable
        log_link("resume", msg)
        sid = msg.get("session_id")
        live = self.live.get(sid) if isinstance(sid, str) else None
        if live is not None and live.stopping:
            # (w12) Back while its session is finalized (the grace period ran out, or a stop): it waits for the files,
            # then is answered as for a session stopped on disk (`reopens`). Attached now, what it has not sent would
            # be dropped (a finalizing session takes no audio) and then told `stopped`.
            if not await self.after_finalize(conn, live):
                return
            live = self.live.get(sid)
        if live is None and isinstance(sid, str):
            found = Session.find(sid)
            if found is not None and found.meta.get("stopped_at") is None and found.meta.get("canon") != CANON:
                # A session left open from before the one canon (wave 1's public canon): never revived under another
                # canon. Its files stay as they are. A finished one is only acknowledged, below.
                log("resume_refused", session=sid, canon=str(found.meta.get("canon")))
                await conn.send(error(CANON_REFUSED, f"session {sid} was opened with canon "
                                                     f"{found.meta.get('canon')!r}; the only canon is private"))
                await conn.close()
                return
            if found is not None and found.meta.get("stopped_at") is not None and reopens(found, conn.accepts_end):
                # The producer was away past the grace period but kept recording: its tail belongs to this session.
                # (w12) So does the tail of one asked to end from the server: it is sent `end` and sends it.
                found.meta["stopped_at"] = None
                found.meta.pop("spend", None)
                found.meta.pop("energy_spend", None)      # (w14) set again at its next stop
                found.write_meta()
                log("session_reopened", session=sid, samples=found.samples(),
                    end_asked=bool(found.meta.get("end_asked")))
            if found is not None and found.meta.get("stopped_at") is None:
                live = self.revive(found)
                await self.join_disk_viewers(live)
                await self.join_latest_viewers(live)
            elif found is not None:
                conn.keyed = keyed_of(found)              # (w21 repair 2) its notes go to this session's realm
                # It finished while this producer was away: tell it so, as if `stop` had just been answered.
                await conn.send((self.started_msg(found.meta, found.samples()) if answer == "started"
                                 else message("resumed", session_id=sid, next_sample=found.samples()))
                                | {"codec": conn.codec})
                await self.strikes_again(conn, found)
                await conn.send(stopped_msg(sid, found.meta))
                return
        if live is not None and live.stopping:
            await conn.close(code=1013)                   # (w12) finalized again meanwhile: it tries again
            return
        if live is None or live.stopped:
            await conn.send(error(UNKNOWN_SESSION, f"no open session {sid!r}"))
            return
        await self.attach_producer(conn, live, answer)
        await live.threshold(resumed=True)                # (w14) the morning's, at its first resume from 04:00

    async def after_finalize(self, conn: Conn, live: Live) -> bool:
        """(w12) A producer back while its session is finalized waits until the files are written (`Live.ended`). False,
        its link closed so that it tries again, when the server is stopping, the link is gone, or the finalize takes
        over RESUME_WAIT."""
        log("resume_while_stopping", session=live.sid)
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(live.ended.wait(), RESUME_WAIT)
        if self.closing or not live.stopped or conn.ws.closed:
            log("resume_put_off", session=live.sid, stopping=self.closing, finalized=live.stopped)
            await conn.close(code=1001 if self.closing else 1013)
            return False
        return True

    async def strikes_again(self, conn: Conn, found: Session) -> None:
        """(d3; Astra on 1a756d96, item 5) A phone back at a session that stays stopped (its End reached the server, a
        lost `stopped`, or a stop by hand) is sent its strikes again before `stopped`, as a resume of an open one is
        (`Live.catch_up`): the `status` that turns them on, then every `strike` event. A phone whose link dropped
        between his tap and the event strikes its own copy then. None with FAMILIAR_STRIKE off."""
        if not self.strike or not found.meta.get("strikes"):
            return
        events = [r for r in found.rows(EVENTS) if r.get("kind") == fstrike.EVENT]
        if events:
            await conn.send(disk_status(found) | {"strike": True})
            for row in events:
                await conn.send(row)

    async def restart(self, conn: Conn, start_id: str) -> bool:
        """A `start` repeated with the start_id of a session it already opened (its `started` was lost): the producer
        takes that session up again, answered `started` with its next_sample. False when no session has that id."""
        live = next((x for x in self.live.values() if x.meta.get("start_id") == start_id), None)
        if live is None:
            found = session_with_start_id(start_id)
            if found is None:
                return False
            if found.meta.get("stopped_at") is not None and not reopens(found, conn.accepts_end):
                await conn.send(self.started_msg(found.meta, found.samples()) | {"codec": conn.codec})
                await self.strikes_again(conn, found)
                await conn.send(stopped_msg(found.session_id, found.meta))
                return True
            await self.on_resume(conn, {"session_id": found.session_id, "accepts_end": conn.accepts_end,
                                        "keep_wait": conn.keep_wait, "codec": conn.codec,
                                        "ended": conn.ended},   # (w17) an ended upload stays one
                                 answer="started")
            return True
        if live.stopping:
            # (w12) Being finalized: as a `resume`, it waits for the files and is answered as for one stopped on disk.
            await self.on_resume(conn, {"session_id": live.sid, "accepts_end": conn.accepts_end,
                                        "keep_wait": conn.keep_wait, "codec": conn.codec, "ended": conn.ended},
                                 answer="started")
            return True
        await self.attach_producer(conn, live, "started")
        await live.threshold(resumed=True)                # (w14) its Start was seen: only the morning's, as a resume
        return True

    @staticmethod
    def started_msg(meta: dict[str, Any], next_sample: int) -> dict[str, Any]:
        return message("started", session_id=meta["session_id"], realm=meta["realm"], agent=meta["agent"],
                       canon=meta["canon"], mode=meta.get("mode") or MODES[0],
                       decide_by=meta.get("decide_by") or DECIDE_BY[0], next_sample=next_sample)

    async def attach_producer(self, conn: Conn, live: Live, answer: str) -> None:
        """`conn` becomes the session's producer (a resume, or a repeated start), answered with its next_sample."""
        old = live.producer
        if live.grace_handle is not None:
            live.grace_handle.cancel()
            live.grace_handle = None
        if old is not None and old is not conn:
            live.producer = None
            old.live = None
            await live.event("disconnect", reason="superseded")
            await old.close(code=4000)
        live.attached(conn)
        conn.live, conn.role = live, "producer"
        conn.keyed = (live.sid, live.realm)               # (w21 repair 2)
        live.consent_warned = False
        if live.capture is not None:                      # (w14) how its audio arrives now tells a backlog from a gap
            live.capture.resumed(live.next_sample)
        # The pauses it may have missed while away, in wall time: it cuts them from its own file by its own clock.
        spans = paused_spans(live.session.rows(EVENTS), live.producer_acked)
        if answer == "started":
            said = (self.started_msg(live.meta, live.next_sample) | {"mode": live.mode, "paused_spans": spans}
                    | {"decide_by": live.decide_now()[0]})   # a refused key may have turned Jev off since
        else:
            said = message("resumed", session_id=live.sid, next_sample=live.next_sample, paused_spans=spans)
        if conn.ended and live.meta.get("ended") is not True:   # (w17) ended on its phone: only its upload is left
            live.meta["ended"] = True
            live.session.write_meta()
        # (w17) One phone at a time: decided with no pause before the answer, so nothing comes between.
        kept, displaced = self.reconcile(live) if self.one_phone else (None, [])
        said["codec"] = conn.codec                        # (w16) what its audio frames are on this link
        log("producer_codec", session=live.sid, codec=conn.codec)
        asked = bool(live.meta.get("end_asked"))
        # (w12) Asked to end from the server: `end` again, right after the answer and before anything else.
        await conn.send(said, *([live.end_msg()] if asked and conn.accepts_end else []))
        if kept is not None:
            await live.send_event(kept, {"reason": SERVER_STOP})
        for other, event in displaced:                    # (w17) an older one still recording: `end` to its phone
            if event is not None:
                self.spawn(other.send_event(event, {"reason": SERVER_STOP}))
            self.spawn(other.ask_end())
        if asked and not conn.accepts_end:
            # (w12) A producer that cannot end when asked (the 0.7 app) is stopped now, as before: what it has not sent
            # stays on the phone.
            await live.event("reconnect", codec=conn.codec)
            log("end_unsupported", session=live.sid, audio_left_on_phone=True)
            self.spawn(live.finalize(SERVER_STOP))
            return
        await live.event("reconnect", codec=conn.codec)   # (w16) the codec in the session's own record
        if conn.cards is not None or conn.deep_dial is not None or conn.mixer:   # (w18-20) his `prefs`, before
            await live.set_prefs(conn.cards, conn.deep_dial, **conn.mixer)        # the resume
        await live.catch_up(conn)
        await live.deliver_pending(conn)
        await live.broadcast_status()
        try:                                             # (w15, review R6) a marked talk begun while it was away
            await live.rules_look()
        except Exception as e:                           # the schedule's card never costs a resume
            log("rules_error", session=live.sid, error=repr(e))
        await offer_pages(self, live, again=True)        # (w14) a talk page's card the phone has not drawn yet

    def revive(self, session: Session) -> Live:
        """A session left open on disk (the server crashed): take it up again where its audio ends. *(d3; Astra on
        9ea22921, item 11)* A strike it kept as not yet written is written first, before anything reads its files."""
        finish_strikes(session)
        consented = session.realm != "company" or any(e.get("kind") == "consent" for e in session.rows(EVENTS))
        live = Live(self, session, consented=consented)
        live.history = load_history(session)
        for m in live.history:
            live.emitted[m["id"]] = m.get("emitted_at") or m.get("at") or ""
        live.counters = {"t": len(session.rows(TRANSCRIPT)), "c": len(session.rows(CARDS)),
                         "e": len(session.rows(EVENTS)), "p": len(session.rows(PROPOSALS)),
                         "r": max(listener_count(session), int(session.meta.get("listener_ids") or 0)),
                         "en": 0,                 # (w14) set from energy.jsonl when the engines start
                         "v": 0,                  # (w13) the voices told at a resume: in no file, so from 1 again
                         "a": sum(1 for e in session.rows(EVENTS) if e.get("kind") == "speak" and "line_id" in e)}
        words_rows = session.rows(PHONE_WORDS)            # (w16) what the phone's words and Atlas's lines decided
        live.counters["w"] = sum(1 for r in words_rows if r.get("row") == "words")
        for kind, n in (session.meta.get(fstrike.STRUCK_ROWS) or {}).items():   # (d3) rows a strike removed: their
            if kind in live.counters and isinstance(n, int):                    # ids are never given again
                live.counters[kind] += n
        live.words_refs = {str(r["ref"]) for r in words_rows if r.get("row") == "words" and r.get("ref")}
        live.match = fwords.restore(words_rows, session.rows(TRANSCRIPT),
                                    {str(i) for i in session.meta.get(LEFT_OUT) or []},
                                    given_back={str(i) for i in session.meta.get(GIVEN_BACK) or []})
        live.heard = fwords.Heard.restore(words_rows)   # (d1) what the phone heard, for Atlas's names
        live.not_room |= {str(r.get("id")) for r in session.rows(TRANSCRIPT) if fwords.set_aside(r)}   # (d1) no one's
        live.viewer_pauses = [(float(a), None if b is None else float(b))   # (w16) its words still drop
                              for a, b in session.meta.get(VIEWER_PAUSES) or [] if isinstance(a, (int, float))]
        live.mode = session_mode(session)
        live.decide_asked = session_decide_by(session, self.decide_default)   # (w13)
        live.reactable = {c["id"] for c in session.rows(CARDS) if "id" in c}
        live.direct_ids = direct_ids_in(session)          # (w16, K5) its direct answers' ratings stay its own
        live.digest_ids = {str(c["id"]) for c in session.rows(CARDS) if "id" in c and c.get(fconv.CARD_KEY)}   # (w18)
        live.reacts_by_ref = {str(e["ref"]): {**e, "type": "event"} for e in session.rows(EVENTS)
                              if e.get("kind") == "react" and e.get("ref")}
        live.says_by_ref = {str(e["ref"]): {**e, "type": "event"} for e in session.rows(EVENTS)   # (w13)
                            if e.get("kind") == "say" and e.get("ref")}
        live.settled_by_ref = settled_refs(session)
        live.struck_refs = {str(r) for e in session.rows(EVENTS) if e.get("kind") == fstrike.EVENT   # (Astra on
                            for r in e.get("refs") or []}                                         # f5fcb1bc, 3)
        live.more_answers = {str(r["id"]): more_answer(r) for r in session.rows(MORE_ANSWERS)
                             if r.get("id") and more_kept(r)}
        live.restore_proposals()
        live.spend = sum(float(r.get("usd") or 0) for r in session.rows(REQUESTS))
        live.ai_out = ended_out(session)                  # a pause, and what was typed during it, survive a restart
        live.out_reason = out_reason(session) if live.ai_out else None   # (w15) and its reason, until his tap
        live.schedule_asked = rules_marks(session)
        _, out = record_clock(session)
        if live.ai_out and out is not None and out[1] is not None:  # its wall seconds keep counting from ai_out
            live.out_since = asyncio.get_running_loop().time() - max(0.0, dt.datetime.now().timestamp() - out[1])
        live.held = [("said", typed_line(e)) for e in held_says(session)]
        for e in held_says(session):                      # (w13) still owed, by their refs
            live.expect(e["text"], e.get("ref"))
        now = asyncio.get_running_loop().time()           # (w12) his lines to the app typed while off, asked again
        start = _wall(session.meta.get("started_at"))
        for e in held_says(session, APP):
            if e.get("ref") and e.get("id") is not None:  # (w13) what the desk makes of it carries its ref
                live.app_refs[str(e["id"])] = str(e["ref"])
            wall = _wall(e.get("at"))
            said = wall - start if wall is not None and start is not None else 0.0
            noted = live.read_note(e["text"], str(e.get("id"))) if e.get("id") is not None else None
            if noted is not None:                         # (w21) a note: kept when typed; its cards wait for ai_in
                noted.row = live.notes.kept(live.sid, str(e["id"])) if live.notes is not None else None
                live.app_held.append(noted)
                continue
            actions, _, _ = live.desk.typed(e["text"], e.get("id"), str(e.get("at") or ""), said, now)
            live.app_held += actions
        live.app_held += live.desk.close()[0]
        live.marks_kept = {str(m["line"]["id"]) for m in session.rows(MARKS)   # kept while off: only the card waits
                           if isinstance(m.get("line"), dict) and m["line"].get("id") is not None}
        carded = {str(c["highlight"]) for c in session.rows(CARDS) if c.get("kind") == MARK and c.get("highlight")}
        offs = fhighlight.offs(session.meta)              # (w22 H) presses made off the record: their cards still owed
        live.highlights_seen = {str(m["highlight"]) for m in session.rows(MARKS) if m.get("highlight")} | carded
        live.highlights_seen |= set(offs)
        live.highlights_off = {hid: at for hid, at in offs.items() if hid not in carded}
        if live.ai_out:                                   # still off: shown at his return (on it: at its next resend)
            live.app_held += [fhighlight.OffRecord(hid, at) for hid, at in live.highlights_off.items()]
        live.start_engines()
        try:
            live.talk_revived()                           # (w16) the START in force, before any message
        except Exception as e:
            log("talk_signal_error", session=live.sid, error=repr(e))
        self.live[live.sid] = live
        log("session_revived", session=live.sid, samples=live.next_sample)
        return live

    async def join_disk_viewers(self, live: Live) -> None:
        """A session revived from disk: viewers that were shown it from disk now follow it live. They already hold
        its history, so only what comes next is sent."""
        for conn in list(self.conns):
            if conn.disk_sid == live.sid and conn.live is None:
                await self.attach_viewer(conn, live, replay=False)

    async def join_latest_viewers(self, live: Live) -> None:
        """A session its phone takes up again from disk (reopened after a restart or the grace period, or revived):
        every viewer that follows `latest` and is on no live session (shown a session from disk, or left on one as it
        stopped) follows it live, as if it had just sent `watch latest`. A viewer of one session by its id, or on a
        live session, stays where it is."""
        for conn in list(self.latest_watchers):
            if conn.live is None or conn.live.stopped or conn.live.stopping:
                await self.attach_viewer(conn, live)

    async def on_watch(self, conn: Conn, msg: dict[str, Any]) -> None:
        if conn.live is not None:
            await self.detach(conn)
        conn.disk_sid = None
        conn.keyed = None                                 # (w21 repair 2) set again by the session it is shown
        sid = msg.get("session_id") or "latest"
        if sid == "latest":
            conn.follows_latest = True
            self.latest_watchers.add(conn)
            live = max(self.live.values(), key=lambda s: s.sid, default=None)
            session = Session.latest()                    # the newest session of all, open in memory or not
            if session is not None and (live is None or session.meta["session_id"] > live.sid):
                await self.send_disk(conn, session)
            elif live is not None:
                await self.attach_viewer(conn, live)
            return
        live = self.live.get(sid) if isinstance(sid, str) else None
        if live is not None:
            conn.follows_latest = False
            self.latest_watchers.discard(conn)
            await self.attach_viewer(conn, live)
            return
        session = Session.find(sid) if isinstance(sid, str) else None
        if session is None:
            await conn.send(error(UNKNOWN_SESSION, f"no session {sid!r}"))
            return
        conn.follows_latest = False
        self.latest_watchers.discard(conn)
        await self.send_disk(conn, session)

    async def attach_viewer(self, conn: Conn, live: Live, *, replay: bool = True) -> None:
        await self.detach(conn)
        conn.disk_sid = None
        async with live.lock:
            for m in live.history if replay else ():
                await conn.send(m)
            live.viewers.add(conn)
            conn.live, conn.role = live, "viewer"
            conn.keyed = (live.sid, live.realm)           # (w21 repair 2)
        log("viewer_connect", session=live.sid, viewers=len(live.viewers))
        await conn.send(live.status_msg())
        for m in live.listener_now():
            await conn.send(m)

    async def send_disk(self, conn: Conn, session: Session) -> None:
        if session.meta.get("stopped_at") is None:
            conn.disk_sid = session.meta["session_id"]
        conn.keyed = keyed_of(session)                    # (w21 repair 2) a saved session's realm, from its record
        for m in load_history(session):
            await conn.send(m)
        await conn.send(disk_status(session))

    async def detach(self, conn: Conn) -> None:
        if conn.live is not None and conn.role == "viewer":
            live = conn.live
            live.remove_viewer(conn)
            conn.live, conn.role = None, None

    async def on_prefs(self, conn: Conn, msg: dict[str, Any]) -> None:
        """(w18) The phone's settings, sent at connect and on change: `cards` (`fewer`, `normal`, `more`), the quick
        listener's, and (w19) `deep` (`off`, `fewer`, `normal`, `more`), the deeper look's. Taken from the session's
        producer; sent before its `start` or `resume`, kept on the link and taken when it becomes one. Each is taken on
        its own: one missing or unknown leaves that one as it is. Nothing is answered: no value known, a viewer's, or
        one for a session that has stopped changes nothing."""
        cards, deep = msg.get("cards"), msg.get("deep")
        live = conn.live
        sid = live.sid if live is not None else None
        cards = cards if cards in CARDS_PREFS else None
        deep = deep if deep in DEEP_PREFS else None
        mixer = fmixer.taken(msg) if self.mixer else {}   # (w20) the Mixer's four, with FAMILIAR_MIXER on
        if cards is None and deep is None and not mixer:
            log("prefs_ignored", session=sid, reason="unknown", cards=str(msg.get("cards"))[:20],
                deep=str(msg.get("deep"))[:20],
                **{k: str(msg.get(k))[:40] for k in fmixer.KEYS if k in msg})
            return
        if live is not None and conn.role == "viewer":
            log("prefs_ignored", session=sid, reason="viewer")
            return
        for name, value in (("cards", cards), ("deep", deep), *((k, mixer.get(k)) for k in fmixer.KEYS)):
            if name in msg and value is None:             # (w19) the others are taken all the same; (w20) with
                log("prefs_ignored", session=sid,         # FAMILIAR_MIXER off, each of the four is ignored
                    reason="unknown" if self.mixer or name not in fmixer.KEYS else "mixer_off",
                    **{name: str(msg.get(name))[:40]})
        conn.cards = cards or conn.cards
        conn.deep_dial = deep or conn.deep_dial
        conn.mixer.update(mixer)
        if live is not None and not live.stopped and conn is live.producer:
            await live.set_prefs(cards, deep, **mixer)

    async def on_control(self, conn: Conn, kind: str, msg: dict[str, Any]) -> None:
        live = conn.live
        if kind == RENDERED and live is not None:
            # Taken even after the session stopped: its last lines and cards are emitted while it finalizes, so
            # their renders reach the server after `stopped`.
            if isinstance(msg.get("id"), str):
                live.rendered(msg["id"], conn)
                try:                                      # (w14) a page card is carded once the phone draws it
                    if conn is live.producer:             # the phone's own render; a watching panel's is not
                        await fpages.rendered(live.sid, msg["id"])
                except Exception as exc:                  # noqa: BLE001 (a page's file never stops a render)
                    log("pages_error", step="rendered", error=repr(exc))
            return
        # (w7) A refused `react` is answered by its ref, so its sender knows which one was refused; (w13) so is a
        # `say`, (w14) an `energy_feedback`, (w13 My Card) a `leave`, (w16, F61) and a `say_aloud`.
        by_ref = (REACT, SAY, ENERGY_FEEDBACK, LEAVE, SAY_ALOUD)
        answers = {"ref": msg["ref"]} if kind in by_ref and ref_valid(msg.get("ref")) else {}
        if kind == HIGHLIGHT and ref_valid(msg.get("id")):   # (w22 H) a press is refused by its own id, as `ref`
            answers = {"ref": msg["id"]} if live is not None else {}   # with no session yet the phone sends it again
        if kind == WORDS and (live is None or live.stopped or conn is not live.producer or not self.phone_words):
            if live is not None and not live.stopped and conn is not live.producer:   # (w16) a session's words are
                await conn.send(error(BAD_MESSAGE, "only the session's producer sends `words`"))   # its producer's;
            return             # to a stopped one, too late to matter; switched off, unread, as before w16
        if live is None or live.stopped:
            await conn.send(error(BAD_MESSAGE, f"`{kind}` needs a session: start, resume or watch first", **answers))
            return
        if kind == CONSENT:
            await live.consent(msg.get("note") if isinstance(msg.get("note"), str) else None)
        elif kind == WORDS:                               # (w16) the phone's own words
            words = fwords.read(msg)
            if words is None:
                await conn.send(error(BAD_MESSAGE, "`words` needs text, audio_start and audio_end (seconds of the "
                                                   "session's audio, start <= end), an optional ref "
                                                   f"({REF_WORDS}) and an optional said_at"))
                return
            await live.phone_words(words)
        elif kind == AI_OUT:
            # (w15) Never refused: a reason it does not know leaves all the same, without one. With `no_ais` it is
            # his LEAVE on the card a speaker's request (or a marked talk) raised. (w16) A viewer's leave is kept as
            # one, so the phone's words heard until it knows are dropped. (fix 2) A request made off the record keeps no
            # words (`answer_heard`).
            reason = frules.NO_AIS if msg.get("reason") == frules.NO_AIS else None
            asked = requested_at(msg.get("at"))
            await live.go_out(viewer=conn is not live.producer, reason=reason,
                              by=msg.get("by") if msg.get("by") in frules.BYS else "tap",
                              heard=live.answer_heard(msg, asked), requested_at=asked)
        elif kind == NO_AIS_STAY:
            # (w15) His STAY on that card: logged (`Live.stay`). Never refused; fields it cannot read are left out.
            asked = requested_at(msg.get("at"))
            await live.stay(msg.get("by") if msg.get("by") in frules.BYS else "tap", live.answer_heard(msg, asked),
                            asked, msg.get("samples"))
        elif kind == AI_IN:
            if live.ai_out and live.out_reason == frules.NO_AIS and conn is not live.producer:
                log("ai_in_ignored", session=live.sid, reason=frules.NO_AIS)   # (w15, the Captain's fix 5) coming
                return                                    # back from his no-AIs LEAVE is his tap only, never a viewer's
            await live.come_in()
        elif kind == BADGE:
            agents = msg.get("agents")
            if not isinstance(agents, list) or not agents or any(a not in AGENTS for a in agents) \
                    or not isinstance(msg.get("shown"), bool):
                await conn.send(error(BAD_MESSAGE, f"`badge` needs agents (of {', '.join(AGENTS)}) and shown"))
                return
            await live.event("badge", agents=list(dict.fromkeys(agents)), shown=msg["shown"])
        elif kind == MODE:
            if msg.get("mode") not in MODES:
                await conn.send(error(MODE_INVALID, f"mode must be talk or casual, not {msg.get('mode')!r}"))
                return
            talk = msg.get("talk")                        # (w16) the talk of the card whose START or END sent it
            at = msg.get("at")                            # (w16) the tap's own time, the phone's: echoed as `mode_at`
            tap = at if conn is live.producer and isinstance(at, str) and 0 < len(at) <= 40 else None
            await live.set_mode(msg["mode"], talk if isinstance(talk, str) and 0 < len(talk) <= 200 else None,
                                at=requested_at(at), tap=tap)
        elif kind == HIGHLIGHT:                           # (w22 H) his press: the stretch before it is kept
            press = fhighlight.read(msg)
            if press is None:                             # refused by its id as `ref`: the phone lets it go
                await conn.send(error(BAD_MESSAGE, f"`highlight` needs {fhighlight.ID_WORDS}", **answers))
                return
            await live.highlight(conn, press)
        elif kind == DECIDE:                              # (w13)
            if msg.get("by") not in DECIDE_BY:
                await conn.send(error(DECIDE_INVALID,
                                      f"by must be one of {', '.join(DECIDE_BY)}, not {msg.get('by')!r}"))
                return
            await live.set_decide(msg["by"])
        elif kind == REACT:
            target, verdict, via, ref = msg.get("id"), msg.get("verdict"), msg.get("via"), msg.get("ref")
            if not isinstance(target, str) or verdict not in VERDICTS or (via is not None and via not in VIAS) \
                    or (ref is not None and not ref_valid(ref)):
                await conn.send(error(BAD_MESSAGE, f"`react` needs an id, a verdict ({', '.join(VERDICTS)}), "
                                                   f"an optional via ({', '.join(VIAS)}) and an optional ref (1 to 64 "
                                                   "of A-Z, a-z, 0-9, _ and -)", **answers))
                return
            await live.react(conn, target, verdict, via, ref)
        elif kind == SPOKEN:
            await live.on_spoken(conn, msg)
        elif kind == ENERGY_SWITCH:
            if not isinstance(msg.get("on"), bool):
                await conn.send(error(BAD_MESSAGE, "`energy_switch` needs `on`: true or false"))
                return
            await live.set_energy(msg["on"])
        elif kind == ENERGY_FEEDBACK:
            rid, feedback, ref = msg.get("id"), msg.get("feedback"), msg.get("ref")
            if not isinstance(rid, str) or feedback not in fenergy.FEEDBACK or (ref is not None and not ref_valid(ref)):
                await conn.send(error(BAD_MESSAGE, "`energy_feedback` needs an id, a feedback (more, less or "
                                                   "right) and an optional ref (1 to 64 of A-Z, a-z, 0-9, _ and -)",
                                      **answers))
                return
            await live.energy_feedback(conn, rid, feedback, ref)
        elif kind == SAY and msg.get("converse") is not None:   # (w22 C) a guest's turn: the conversation's, never
            await live.converse.turn(conn, msg)           # his typed line, nor the room listener's
        elif kind == SAY:
            text, ref, about = msg.get("text"), msg.get("ref"), msg.get("about")
            card = read_about(about) if about is not None else None
            if not isinstance(text, str) or not text.strip() or (ref is not None and not ref_valid(ref)) \
                    or (about is not None and card is None):
                await conn.send(error(BAD_MESSAGE, f"`say` needs non-empty text, an optional ref ({REF_WORDS}) and an "
                                                   f"optional about ({ABOUT_WORDS})", **answers))
                return
            sample = msg.get("sample")                    # (d3, 5b) the recording's length when he typed: optional
            placed = sample if isinstance(sample, int) and not isinstance(sample, bool) and sample >= 0 else None
            await live.say(text.strip(), ref, card, conn, sample=placed)
        elif kind == LEAVE:                               # (w13 My Card)
            ref, at, with_hint, tz_name = msg.get("ref"), fleave.when(msg.get("at")), msg.get("with"), msg.get("tz")
            sample = msg.get("sample")
            if not ref_valid(ref) or at is None or not (with_hint is None or isinstance(with_hint, str)) \
                    or not (tz_name is None or isinstance(tz_name, str)) or not (
                        sample is None or (isinstance(sample, int) and not isinstance(sample, bool) and sample >= 0)):
                await conn.send(error(BAD_MESSAGE, f"`leave` needs a ref ({REF_WORDS}), `at` (ISO 8601 with its "
                                                   "offset), an optional with, tz and sample (a whole number of "
                                                   "samples)", **answers))
                return
            await live.leave(conn, ref, at, " ".join((with_hint or "").split())[:LEAVE_WITH_CHARS],
                             fleave.zone(tz_name), sample)
        elif kind == MORE:
            card_id = msg.get("id")
            if not isinstance(card_id, str) or not card_id:
                await conn.send(error(BAD_MESSAGE, "`more` needs the id of one of the session's cards"))
                return
            await live.more(conn, card_id)
        elif kind == SAY_ALOUD:                           # (w16, F61)
            card_id, ref = msg.get("id"), msg.get("ref")
            if not isinstance(card_id, str) or not card_id or (ref is not None and not ref_valid(ref)):
                await conn.send(error(BAD_MESSAGE, "`say_aloud` needs the id of one of the session's cards and an "
                                                   f"optional ref ({REF_WORDS})", **answers))
                return
            await live.say_aloud(conn, card_id, ref)
        elif kind == STOP:
            if conn.role != "producer":
                await conn.send(error(BAD_MESSAGE, "only the audio producer stops a session"))
                return
            # A task of the hub's own: losing this socket mid-stop must not cancel the finalization. The producer
            # that returns (or already did) is told `stopped` when it ends.
            live.hub.spawn(live.finalize())

    # connections ---------------------------------------------------------------------------------------------------

    async def drop(self, conn: Conn) -> None:
        self.conns.discard(conn)
        self.latest_watchers.discard(conn)
        live = conn.live
        if live is None:
            return
        if conn.role == "viewer":
            live.remove_viewer(conn)
        elif conn.role == "producer" and live.producer is conn and not live.stopped and not live.stopping:
            live.producer = None
            live.away_since = asyncio.get_running_loop().time()   # (w17) gone once away PHONE_GONE_S
            await live.event("disconnect")
            loop = asyncio.get_running_loop()
            live.grace_handle = loop.call_later(grace_s(), lambda: self.spawn(live.finalize(GRACE_REASON)))

    async def stop_from_server(self, sid: str) -> tuple[int, dict[str, Any]]:
        """(w12) `familiar stop`, by the session's state (PROTOCOL.md, the stop route). Its phone may hold audio it has
        not sent, so the server asks it to end rather than ending it: a connected producer that ends when asked is sent
        `end` (answered once its files are written, or 202 `ending` after STOP_WAIT); one away is asked when it comes
        back (202 `asked`); one that cannot end when asked (0.7) is finalized at once, as before (`stopped` or
        `stopping`, with `audio_left_on_phone`). A session no server holds (closed after the grace period, or open
        only on disk) is sealed (200 `sealed`). Nothing changes for one stopping, stopped or unknown (404)."""
        name = sid if start_id_valid(sid) else f"<{len(sid)} chars>"
        live = self.live.get(sid)
        if live is None or live.stopping or live.stopped:
            found = Session.find(sid) if live is None and start_id_valid(sid) else None
            if found is not None and (found.meta.get("stopped_at") is None or ended_by_grace(found)):
                if fsessions.held_by_server(found.path / AUDIO):
                    # (w12) Another server on this machine (the same FAMILIAR_HOME) holds it open: never sealed here.
                    log("stop_from_server", session=sid, state="held")
                    return 409, {"ok": False, "session_id": sid, "state": "held", "stopped_at": None}
                return 200, self.seal(found)
            state = "stopping" if live is not None else "unknown" if found is None else "stopped"
            log("stop_from_server", session=name, state=state)
            return 404, {"ok": False, "session_id": sid, "state": state,
                         "stopped_at": found.meta.get("stopped_at") if found is not None else None}
        conn = live.producer
        body = {"ok": True, "session_id": sid, "reason": SERVER_STOP, "producer": conn is not None}
        if conn is None or conn.accepts_end:
            await live.ask_end()
            state = "asked" if conn is None else "ending"
            log("stop_from_server", session=sid, state=state, producer=conn is not None)
            if conn is None:
                return 202, {**body, "state": state}
            try:
                await asyncio.wait_for(live.ended.wait(), STOP_WAIT)
            except asyncio.TimeoutError:
                return 202, {**body, "state": state}
            return 200, {**body, "state": "stopped", "stopped_at": live.meta.get("stopped_at")}
        log("stop_from_server", session=sid, state="stopping", producer=True, audio_left_on_phone=True)
        task = self.spawn(live.finalize(SERVER_STOP))    # the hub's own: a client that gives up never cancels it
        body["audio_left_on_phone"] = True
        try:
            await asyncio.wait_for(asyncio.shield(task), STOP_WAIT)
        except asyncio.TimeoutError:
            return 202, {**body, "state": "stopping"}
        return 200, {**body, "state": "stopped", "stopped_at": live.meta.get("stopped_at")}

    def seal(self, session: Session, keep_stopped_at: bool = False) -> dict[str, Any]:
        """(w12) `familiar stop` on a session no server holds open (closed after the grace period, or open only on
        disk after a crash; never one another server holds): the request kept as for a live one, then a `stopped`
        event with the reason and `stopped_at`. Its phone, if it comes back, is answered as for any session asked to
        end (`reopens`). Written without a pause, so no `resume` comes between."""
        n, at = len(session.rows(EVENTS)), now_local()
        session.meta["end_asked"] = {"at": at, "reason": SERVER_STOP}
        session.append(EVENTS, message("event", id=f"e{n + 1}", kind="end_asked", at=at, reason=SERVER_STOP))
        kept = keep_stopped_at and session.meta.get("stopped_at")   # (w17) a hand-over keeps a stop time it has
        session.append(EVENTS, message("event", id=f"e{n + 2}", kind="stopped", at=kept or at, reason=SERVER_STOP))
        if not kept:
            session.meta["stopped_at"] = at
            session.meta["spend"] = spend_summary(session.rows(REQUESTS), session.meta["started_at"], at)
        session.write_meta()
        log("stop_from_server", session=session.session_id, state="sealed", producer=False)
        if self.archive is not None and not self.closing:   # (w18) a stop too: its files to the archive now
            self.archive.ship(session.path, session.session_id, "stopped")
        return {"ok": True, "session_id": session.session_id, "state": "sealed", "reason": SERVER_STOP,
                "producer": False, "stopped_at": session.meta["stopped_at"]}

    async def shutdown(self) -> None:
        self.closing = True                               # (w12) nothing new from here on (ws_handler, on_text)
        for conn in list(self.conns):
            await conn.close(code=1001)
        await asyncio.gather(*(live.finalize(SHUTDOWN_REASON) for live in list(self.live.values())),
                             return_exceptions=True)
        await asyncio.gather(*list(self._tasks), return_exceptions=True)      # stops already under way
        if self.archive is not None:                      # (w18) a copy under way is cut at once, its group with it:
            await self.archive.close()                    # the next server never waits on it (the nightly takes it)


# --- the web app -------------------------------------------------------------------------------------------------

async def ws_handler(request: web.Request) -> web.WebSocketResponse:
    hub: Hub = request.app["hub"]
    if hub.closing:
        # (w12) A server stopping takes no new connection: a phone back now reaches the next server, never a session
        # being finalized here.
        raise web.HTTPServiceUnavailable(text="the server is stopping")
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=8 * 1024 * 1024)
    await ws.prepare(request)
    conn = Conn(ws, request.remote)
    if hub.closing:
        await conn.close(code=1001)
        return ws
    hub.conns.add(conn)
    try:
        async for m in ws:
            if m.type == WSMsgType.TEXT:
                await hub.on_text(conn, m.data)
            elif m.type == WSMsgType.BINARY:
                await hub.on_audio(conn, m.data)
            elif m.type == WSMsgType.ERROR:
                log("ws_error", error=repr(ws.exception()))
    finally:
        await hub.drop(conn)
    return ws


async def panel_handler(request: web.Request) -> web.StreamResponse:
    if PANEL.exists():
        return web.FileResponse(PANEL, headers={"Cache-Control": "no-store"})
    return web.Response(text="<!doctype html><title>Familiar</title><p>The panel is not built yet.",
                        content_type="text/html", headers={"Cache-Control": "no-store"})


async def photo_handler(request: web.Request) -> web.StreamResponse:
    """GET /people/<slug>/photo: the person's first photo, read under the people file's folder (PROTOCOL.md, w4)."""
    people = load_people()
    path = people.photo_path(request.match_info["slug"]) if people is not None else None
    if path is None:
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={"Content-Type": fpeople.PHOTO_TYPES[path.suffix.lower()],
                                           "Cache-Control": "no-store"})


def research_list(people: fpeople.People | None) -> list[dict[str, Any]]:
    """(Dec 6) Everyone in the people file as a person card's `person` and `photo_url` (`People.card`), with `group`:
    `speaker` (everyone the file does not list as an attendee or an agent: speakers, organisers, likely attendees)
    first, then `attendee`, then `agent`, each by name. An entry that cannot be carded is left out."""
    rows: list[tuple[int, str, dict[str, Any]]] = []
    for person in people.people if people is not None else []:
        try:
            card = people.card(person)
        except Exception as e:  # noqa: BLE001  one bad entry costs its own row only
            log("people_error", slug=str(person.get("slug"))[:80], error=repr(e))
            continue
        order = 2 if fpeople.is_agent(person) else 1 if fpeople.is_attendee(person) else 0
        rows.append((order, str(card["person"]["name"]).casefold(),
                     {"group": ("speaker", "attendee", "agent")[order], "person": card["person"],
                      "photo_url": card["photo_url"]}))
    return [row for _, _, row in sorted(rows, key=lambda r: r[:2])]


async def research_handler(request: web.Request) -> web.Response:
    """GET /people/all (Dec 6): the whole people file as person payloads, for the phone's ALL RESEARCH list
    (PROTOCOL.md, HTTP). `{people: []}` when no people file is set."""
    rows = await asyncio.to_thread(lambda: research_list(load_people()))
    response = web.json_response({"people": rows}, headers={"Cache-Control": "no-store"})
    response.enable_compression()
    return response


async def dossier_handler(request: web.Request) -> web.Response:
    """GET /people/<slug>/dossier (w7): the opening of that speaker's dossier in FAMILIAR_DOSSIERS, for the phone's
    full card. 404 when no folder is set or it holds no dossier of that slug."""
    folder = (os.environ.get("FAMILIAR_DOSSIERS") or "").strip()
    opening = (await asyncio.to_thread(fresearch.dossier_opening, Path(folder), request.match_info["slug"])
               if folder else None)
    if opening is None:
        raise web.HTTPNotFound()
    return web.json_response(opening, headers={"Cache-Control": "no-store"})


async def stop_handler(request: web.Request) -> web.Response:
    """POST /sessions/<session_id>/stop (w12): `familiar stop`. Only from this machine: a request from any other
    address, or one a browser or a proxy sent (Origin, Forwarded, X-Forwarded-For), is refused (403)."""
    if request.remote not in LOOPBACK or any(h in request.headers for h in ("Origin", "Forwarded", "X-Forwarded-For")):
        log("stop_refused", remote=request.remote)
        return web.json_response({"ok": False, "state": "refused", "error": "a session is stopped only from the "
                                  "server's own machine"}, status=403)
    hub: Hub = request.app["hub"]
    status, body = await hub.stop_from_server(request.match_info["sid"])
    return web.json_response(body, status=status)


LEAVE_WITH_CHARS = 120     # (w14) a `with` name longer than this is cut


def _leave_refused(status: int, reason: str, **extra: Any) -> web.Response:
    return web.json_response({"reason": reason, **extra}, status=status, headers={"Cache-Control": "no-store"})


async def _leave_body(request: web.Request) -> dict[str, Any] | None:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


async def leave_contact_handler(request: web.Request) -> web.Response:
    """GET /leave (w14): Atin's contact card and the event's label, for the phone's QR code."""
    if not fleave.on():
        return _leave_refused(404, "off")
    config = await asyncio.to_thread(fleave.load_config)
    card = fleave.contact(config)
    if card is None:
        return _leave_refused(404, "no_contact")
    return web.json_response({"contact": card, "event": fleave.event_label(config)},
                             headers={"Cache-Control": "no-store"})


async def leave_compose_handler(request: web.Request) -> web.Response:
    """POST /leave (w14): one line about the session's last conversation, for Atin to read, edit and approve."""
    hub: Hub = request.app["hub"]
    desk: fleave.Desk = request.app["leave"]
    if not fleave.on():
        return _leave_refused(404, "off")
    body = await _leave_body(request)
    sid = body.get("session_id", "latest") if body is not None else None
    with_hint = body.get("with") if body is not None else None
    minutes = body.get("minutes", fleave.MINUTES) if body is not None else None
    tz_name = body.get("tz") if body is not None else None
    if (not isinstance(sid, str) or not (with_hint is None or isinstance(with_hint, str))
            or not (tz_name is None or isinstance(tz_name, str))
            or isinstance(minutes, bool) or not isinstance(minutes, int)
            or not 1 <= minutes <= fleave.MINUTES_MAX):
        return _leave_refused(400, "bad_request")
    tz = fleave.zone(tz_name)                             # a zone the server does not know: the line's own clock
    if fleave.contact(await asyncio.to_thread(fleave.load_config)) is None:
        return _leave_refused(404, "no_contact")          # no card to leave: nothing is written, nothing spent
    session = await asyncio.to_thread(fleave.find_session, sid, list(hub.live))
    if session is None:
        return _leave_refused(404, "unknown_session")
    live = hub.live.get(session.session_id)
    if live is not None:
        await live.hear_now(fleave.HEAR_S)                # the words said just before the tap, transcribed now
    try:                                                  # a live session's own flag, else its events say
        answer = await asyncio.to_thread(desk.compose, session, minutes=minutes, tz=tz,
                                         with_hint=" ".join((with_hint or "").split())[:LEAVE_WITH_CHARS],
                                         off_record=live.ai_out if live is not None else None,
                                         now=dt.datetime.now().astimezone() if live is not None else None,
                                         out=live.out_flag if live is not None else None,
                                         mine=live.app_ids() if live is not None else frozenset(),
                                         given_back=frozenset(live.given_back) if live is not None else frozenset())
    except fleave.Busy:
        return _leave_refused(409, "busy")
    except fleave.Ceiling as e:
        return _leave_refused(429, "ceiling", retry_after=e.retry_after)
    if live is not None and live.ai_out and answer["body"]:   # off the record as it came back: nothing returned
        answer.update({"body": "", "with": "", "reason": "off_record", "line": f"{answer['head']}: "})
    return web.json_response(answer, headers={"Cache-Control": "no-store"})


async def leave_shown_handler(request: web.Request) -> web.Response:
    """POST /leave/shown (w14): the line a code was shown with, kept in the session's `leave.jsonl`; never while the
    session is off the record."""
    hub: Hub = request.app["hub"]
    if not fleave.on():
        return _leave_refused(404, "off")
    body = await _leave_body(request)
    fields = [body.get(k, "") if body is not None else None
              for k in ("session_id", "line", "composed", "with", "ref")]
    rev = body.get("rev", 0) if body is not None else None
    if (not all(isinstance(f, str) for f in fields) or not fields[0] or not fields[1].strip()
            or (fields[4] and not ref_valid(fields[4]))
            or isinstance(rev, bool) or not isinstance(rev, int) or not 0 <= rev <= 1_000_000
            or (fields[4] and rev < 1)):                  # an opening's showings are told apart only by `rev`
        return _leave_refused(400, "bad_request")
    sid, line, composed, with_, ref = fields
    session = await asyncio.to_thread(fleave.find_session, sid, list(hub.live))
    if session is None:
        return _leave_refused(404, "unknown_session")
    live = hub.live.get(session.session_id)
    args = (session, " ".join(line.split()), " ".join(composed.split()), " ".join(with_.split())[:LEAVE_WITH_CHARS],
            ref, rev)
    if live is not None:
        # The flag's check and the write are one step on the loop, where going off the record happens: no await
        # between them, so a pause cannot land in between (Astra, Dec 3). One small append.
        if live.ai_out:
            return _leave_refused(409, "off_record")
        kept, row = fleave.record_shown(*args)
    else:                                                 # an ended session's record cannot change any more
        if await asyncio.to_thread(fleave.off_now, session):
            return _leave_refused(409, "off_record")
        kept, row = await asyncio.to_thread(fleave.record_shown, *args)
    if row is None:
        return _leave_refused(409, "stale")               # a newer showing of this opening is already kept
    return web.json_response({"ok": True, "at": row["at"], "duplicate": kept == "duplicate"},
                             headers={"Cache-Control": "no-store"})


LEAVE_WAIT_S = 120.0   # (w13 My Card) a card left waits at most this long for the desk (one line at a time)


async def compare_handler(request: web.Request) -> web.Response:
    """GET /compare?session=<id> (w13): the compare page (`familiar compare`) of a session of this server, live or not.
    Like the panel and the photos, served on the tailnet only, with no other check. 404 with a plain sentence when
    there is no such session or it has no decisions."""
    from familiar import compare as fcompare  # only this page needs it: the server starts without it

    sid = request.query.get("session") or ""
    try:
        session = Session.find(sid) if start_id_valid(sid) else None   # an id, never a pattern or a path
    except (OSError, ValueError):
        session = None
    if session is None:
        return web.Response(status=404, text=f"There is no session {sid!r} on this server.\n",
                            headers={"Cache-Control": "no-store"})
    try:
        body = await asyncio.to_thread(lambda: fcompare.page(fcompare.report(session.path)))
    except (FileNotFoundError, ValueError):
        return web.Response(status=404, text=f"Session {sid} has no decisions to compare.\n",
                            headers={"Cache-Control": "no-store"})
    return web.Response(text=body, content_type="text/html", headers={"Cache-Control": "no-store"})


async def health_handler(request: web.Request) -> web.Response:
    hub: Hub = request.app["hub"]
    return web.json_response({"ok": True, "sessions": sorted(hub.live), "at": now_local()})


async def offer_pages(hub: "Hub", live: "Live", *, again: bool = False) -> None:
    """(w14) The talk pages' cards owed to this phone; never stops a start or a resume."""
    try:
        await fpages.offer(hub, live, again=again)
    except Exception as exc:                              # noqa: BLE001
        log("pages_error", step="offer", error=repr(exc))


async def keep_card_left(desk: fleave.Desk, session: Session, ref: str, at: dt.datetime, through: float,
                         with_hint: str, tz: ZoneInfo | None, paused: Callable[[], bool], deadline: float,
                         out: threading.Event, mine: frozenset[str] = frozenset(),
                         given_back: frozenset[str] = frozenset()) -> bool:
    """(w13 My Card) The line for one card left, written as `POST /leave` writes it (the desk one line at a time: it
    waits its turn until `deadline`; past it, or at the hour's ceiling, the head alone, no call) and kept: True. Off
    the record at any time since he left it (`paused`), nothing is kept and the card is settled so (False). A failure
    raises and leaves it noted: the phone sends it again, or the next start writes it."""
    written: dict[str, Any] | None = None
    while written is None and not paused():
        try:
            written = await asyncio.to_thread(
                desk.compose, session, with_hint=with_hint, tz=tz, now=at, through=through, off_record=out.is_set(),
                out=out, mine=mine, given_back=given_back)
        except fleave.Busy:
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(1.0)
        except fleave.Ceiling:
            break
    if written is None and not paused():
        label = fleave.event_label(await asyncio.to_thread(fleave.load_config))
        written = {"line": f"{fleave.head(at, label, tz)}: ", "body": "", "with": with_hint, "reason": None}
    if paused() or written is None or written["reason"] == "off_record":
        fleave.settle_pending(session, ref, "off_record")
        return False
    line = fleave.shown_line(written["line"])
    # The check above and this write are one step on the loop: a pause cannot land between them.
    fleave.record_shown(session, line, line if written["body"] else "", written.get("with") or with_hint, ref, 1, at)
    return True


async def finish_cards_left(app: web.Application) -> None:
    """(w13 My Card, Captain 1:59 PM) At start: a card left in a session that has ended, its line never kept (the
    server stopped in the seconds after End: a restart, a deploy), is written now from the session's files, as it
    would have been; unless he went off the record after he left it. A session still open is its phone's, which sends
    its cards again on its next link."""
    hub: Hub = app["hub"]
    desk = hub.leave_desk
    if desk is None or not fleave.on():
        return
    try:
        found = await asyncio.to_thread(fleave.unwritten)
    except Exception as e:  # noqa: BLE001 - never stops a start
        log("leave_recover_failed", error=f"{type(e).__name__}: {e}")
        return
    for session, cards in found:
        hub.recovering.update((session.session_id, ref) for ref in cards)
        hub.spawn(write_unwritten(hub, desk, session, cards))


async def write_unwritten(hub: Hub, desk: fleave.Desk, session: Session, cards: dict[str, dict[str, Any]]) -> None:
    """(w13 My Card) One ended session's cards left still to write, one at a time, as `finish_cards_left` found
    them."""
    sid = session.session_id
    rate = float(session.meta.get("sample_rate") or 16000)
    never = threading.Event()                             # an ended session goes off the record no more
    latest = functools.cache(lambda: fleave.last_paused(session))   # its events.jsonl read once for all its cards
    for ref, row in cards.items():
        try:
            at, place = fleave.when(row.get("at")), row.get("place")
            if at is None or not isinstance(place, int) or isinstance(place, bool):
                fleave.settle_pending(session, ref, "unreadable")
                continue
            if fleave.paused_after(session, at) or fleave.paused_since_noted(session, ref, latest):   # (d4)
                fleave.settle_pending(session, ref, "off_record")
                kept = False
            else:
                kept = await keep_card_left(desk, session, ref, at, place / rate, str(row.get("with") or ""),
                                            fleave.zone(row.get("tz")), lambda: False,
                                            time.monotonic() + LEAVE_WAIT_S, never)
            log("leave_recovered", session=sid, ref=ref, kept=kept)
        except Exception as e:  # noqa: BLE001 - logged; it stays noted, for the next start
            log("leave_failed", session=sid, error=f"{type(e).__name__}: {e}", recovered=True)
        finally:
            hub.recovering.discard((sid, ref))


def origin_check_on() -> bool:
    return os.environ.get(ORIGIN_CHECK, "").strip().lower() in ("on", "1", "true")


def _origin_key(origin: str) -> str:
    return origin.strip().rstrip("/").lower()


def own_hosts() -> set[str]:
    """The server's own names: loopback, FAMILIAR_TAILNET_HOST (serve.sh: Atlas's tailnet name, the one its TLS cert
    holds) and FAMILIAR_HOSTS, without case or a trailing dot."""
    raw = [*LOOPBACK_NAMES, os.environ.get("FAMILIAR_TAILNET_HOST", ""), *os.environ.get(HOSTS, "").split(",")]
    return {n.strip().strip("[]").rstrip(".").lower() for n in raw if n.strip()}


def _here(request: web.Request) -> URL | None:
    """The request's Host as the client named it (scheme, host, port), or None when it cannot be read."""
    try:
        here = URL(f"{request.scheme}://{request.host}")
    except (ValueError, TypeError):
        return None
    return here if here.host else None


def foreign_host(request: web.Request) -> str | None:
    """The request's Host when it is none of the server's own names (a rebound one), else None."""
    here = _here(request)
    if here is not None and (here.host or "").rstrip(".").lower() in own_hosts():
        return None
    return request.headers.get("Host", "")


def foreign_origin(request: web.Request) -> str | None:
    """The request's Origin when it is a page of another site: neither absent (the apps, the e2e clients, curl), the
    server's own (the panel, his talk pages: one of its own names, `own_hosts`, on the port of the request's Host),
    nor named in FAMILIAR_ORIGINS. `null` (a sandboxed frame, a file) and anything unreadable count as foreign."""
    origin = request.headers.get("Origin")
    if origin is None:
        return None
    if _origin_key(origin) in {_origin_key(o) for o in os.environ.get(ORIGINS, "").split(",") if o.strip()}:
        return None
    here = _here(request)
    try:
        page = URL(origin.strip())
        same = (here is not None and page.scheme in ("http", "https") and bool(page.host)
                and page.host.rstrip(".").lower() in own_hosts() and page.port == here.port
                and page.path in ("", "/") and not page.query_string)
    except (ValueError, TypeError):
        same = False
    return None if same else origin


def is_json(request: web.Request) -> bool:
    """Content-Type application/json, its parameters readable (aiohttp's parser raises on some a page can send)."""
    if request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
        return False
    try:
        request.charset                                   # noqa: B018 - parsed here, so never in the handler
    except Exception:  # noqa: BLE001 - one it cannot read is refused
        return False
    return True


# A host that forwards packets (an exit node, say) may accept a packet for its tailnet address on another interface,
# so a neighbour on the local network could reach that address with one route. So the server answers loopback and
# the tailnet (Tailscale's 100.64.0.0/10 and fd7a:115c:a1e0::/48) alone.
TAILNET_NETS = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


def loopback_only(hosts: list[str]) -> bool:
    """Every address it listens on is loopback (a name such as localhost included)."""
    def loopback(host: str) -> bool:
        try:
            return ipaddress.ip_address(host.strip("[]")).is_loopback
        except ValueError:
            return host.lower() == "localhost"
    return all(loopback(h) for h in hosts)


def tailnet_or_loopback(remote: str | None) -> bool:
    try:
        ip = ipaddress.ip_address((remote or "").split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or any(ip in net for net in TAILNET_NETS)


# (K5, Atin's approval, Dec 3) Tailnet nodes that are not his devices reach the port, and any of them could watch his
# room or drive a session. With FAMILIAR_ALLOW_PEERS set (comma-separated IPs or CIDRs, IPv4 or IPv6; serve.sh names
# his devices' tailnet addresses), a peer that is neither loopback nor on the list is refused before anything else.
# Unset, empty or `off`: every peer, as before.
ALLOW_PEERS = "FAMILIAR_ALLOW_PEERS"
PeerNet = ipaddress.IPv4Network | ipaddress.IPv6Network


@functools.lru_cache(maxsize=8)
def _peer_nets(raw: str) -> tuple[PeerNet, ...] | None:
    if raw.strip().lower() in ("", "off"):
        return None
    nets = []
    for entry in (e.strip() for e in raw.split(",")):
        if not entry:
            continue
        try:
            nets.append(ipaddress.ip_network(entry))
        except ValueError as e:
            raise ValueError(f"{ALLOW_PEERS}: {entry!r} is not an IP address or a network ({e}); give comma-separated "
                             "IPs or CIDRs, such as 100.100.10.1,100.64.0.0/10, or leave it empty to let every "
                             "peer in") from None
    return tuple(nets) if nets else None


def allowed_peers() -> tuple[PeerNet, ...] | None:
    """The networks FAMILIAR_ALLOW_PEERS names, or None when it is unset, empty or `off` (every peer is let in). A
    malformed entry (a name, a network with host bits set) raises ValueError naming it."""
    return _peer_nets(os.environ.get(ALLOW_PEERS, ""))


def peer_allowed(remote: str | None, nets: tuple[PeerNet, ...] | None) -> bool:
    """Whether a peer address may reach the server: always when there is no list, else loopback (127.0.0.0/8, ::1)
    or an address on the list. One that cannot be read is refused."""
    if nets is None:
        return True
    try:
        ip = ipaddress.ip_address((remote or "").split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or any(ip in net for net in nets)


@web.middleware
async def peer_guard(request: web.Request, handler: Callable) -> web.StreamResponse:
    """(K5) First of all, on every route and the socket: with FAMILIAR_ALLOW_PEERS set, a peer neither loopback nor on
    the list is refused (403, logged `peer_refused` with its address and the path alone)."""
    try:
        nets = allowed_peers()
    except ValueError:                                    # `serve` refuses it at start; anywhere else, loopback alone
        nets = ()
    if not peer_allowed(request.remote, nets):
        log("peer_refused", remote=str(request.remote)[:64], path=request.path[:200])
        return web.json_response({"reason": "peer_not_allowed", "error": "this device is not one this server answers"},
                                 status=403, headers={"Cache-Control": "no-store"})
    return await handler(request)


@web.middleware
async def remote_guard(request: web.Request, handler: Callable) -> web.StreamResponse:
    """Before anything else, on every route and the socket: a client off loopback and the tailnet is refused."""
    if not tailnet_or_loopback(request.remote):
        log("remote_refused", remote=str(request.remote)[:64], path=request.path[:200])
        return web.json_response({"reason": "not_tailnet", "error": "only loopback and the tailnet reach this server"},
                                 status=403, headers={"Cache-Control": "no-store"})
    return await handler(request)


@web.middleware
async def cross_site_guard(request: web.Request, handler: Callable) -> web.StreamResponse:
    """(Captain 2:49 PM) Before any route: the Origin check on the WebSocket upgrade and every POST, and JSON alone
    on the POSTs that read a body (JSON_POSTS). *(The cross-site verifier of 165ceee0)* With the check on, a Host that
    is none of the server's own names is refused first, on every request (403, `host_refused`)."""
    host = foreign_host(request)
    if host is not None:
        on = origin_check_on()
        log("host_refused" if on else "host_foreign", path=request.path, host=host[:200], remote=request.remote)
        if on:
            return web.json_response({"reason": "unknown_host", "error": "this server answers only to its own names "
                                      "(FAMILIAR_TAILNET_HOST, FAMILIAR_HOSTS, loopback)"}, status=403,
                                     headers={"Cache-Control": "no-store"})
    if request.method == "POST" or request.path == "/ws":
        origin = foreign_origin(request)
        if origin is not None:
            on = origin_check_on()
            log("origin_refused" if on else "origin_foreign", path=request.path, origin=origin[:200],
                remote=request.remote)
            if on:
                return web.json_response({"reason": "foreign_origin", "error": "a page from another site is refused; "
                                          "only the server's own pages and the apps reach it"}, status=403,
                                         headers={"Cache-Control": "no-store"})
    if request.method == "POST":
        resource = request.match_info.route.resource
        if resource is not None and resource.canonical in JSON_POSTS and not is_json(request):
            log("post_refused", path=request.path, content_type=request.headers.get("Content-Type", "")[:100])
            return web.json_response({"reason": "json_only", "error": "this route takes a body of Content-Type "
                                      "application/json alone"}, status=415, headers={"Cache-Control": "no-store"})
    return await handler(request)


async def no_framing(request: web.Request, response: web.StreamResponse) -> None:
    """(The cross-site verifier of 165ceee0) On every answer, whatever the switch: no page of the server is framed by
    another (a decoy over OFF THE RECORD would turn his AI back on with one click), and none of its answers is an
    image or script for another site's page (a person's photo)."""
    response.headers["X-Frame-Options"] = "DENY"
    policy = response.headers.get("Content-Security-Policy", "")
    if "frame-ancestors" not in policy:
        response.headers["Content-Security-Policy"] = "; ".join(p for p in (policy.strip().rstrip(";"),
                                                                            "frame-ancestors 'none'") if p)
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")


def build_app(hub: Hub, leave: fleave.Desk | None = None) -> web.Application:
    app = web.Application(middlewares=[peer_guard, remote_guard, cross_site_guard])
    app.on_response_prepare.append(no_framing)
    app["hub"] = hub
    app["leave"] = leave if leave is not None else fleave.Desk()
    hub.leave_desk = app["leave"]                         # (w13 My Card) a session's cards left use the same desk
    app.on_startup.append(finish_cards_left)              # (w13 My Card) and those a stopped server never kept
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/", panel_handler)
    app.router.add_get("/healthz", health_handler)
    app.router.add_get("/people/all", research_handler)   # (Dec 6) the whole people file, for ALL RESEARCH
    app.router.add_get("/people/{slug}/photo", photo_handler)
    app.router.add_get("/people/{slug}/dossier", dossier_handler)
    fnotes.add_routes(app)                                # (w21) GET /people and /people/<slug>/notes
    fpages.add_routes(app)                                # (w14) talk pages
    fprogramme.add_routes(app)                            # (w16) GET /schedule, and the watch for a changed file
    myday.add_routes(app)                                 # (w16) GET and POST /myday, behind FAMILIAR_MYDAY_PHONE
    fchat.add_routes(app)                                 # (w22 CH) POST /chat, the free chat, behind FAMILIAR_CHAT
    app.router.add_post("/sessions/{sid}/stop", stop_handler)   # (w12) loopback only
    app.router.add_get("/leave", leave_contact_handler)
    app.router.add_post("/leave", leave_compose_handler)
    app.router.add_post("/leave/shown", leave_shown_handler)
    app.router.add_get("/compare", compare_handler)       # (w13)
    return app


def tls_context(cert: Path | None, key: Path | None) -> ssl.SSLContext | None:
    if cert is None and key is None:
        return None
    if cert is None or key is None:
        raise ValueError("--tls-cert and --tls-key go together")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    return ctx


async def serve(args: argparse.Namespace) -> int:
    stt_mode, listener_mode = ("fake", "fake") if args.stub else (args.stt, args.listener)
    ttl = getattr(args, "proposal_ttl", None)
    ttl = PROPOSAL_TTL if ttl is None else ttl
    typed_ttl = getattr(args, "typed_proposal_ttl", None)
    typed_ttl = TYPED_PROPOSAL_TTL if typed_ttl is None else typed_ttl
    for flag, value in (("--proposal-ttl", ttl), ("--typed-proposal-ttl", typed_ttl)):
        if not proposal_ttl_valid(value):                 # refused before anything slow, never replaced
            print(f"familiar serve: {flag} must be above 0 and at most {PROPOSAL_TTL_MAX:g} s, not {value!r}",
                  file=sys.stderr)
            return 2
    hosts = [args.host] if isinstance(args.host, str) else list(args.host or ["127.0.0.1"])
    if any(not h.strip() for h in hosts):                 # (the verifier of c7504956) an empty --host is every address
        log("empty_host", hosts=hosts, error="an empty --host listens on every address: not started (a $(Tailscale "
            "ip -4) that printed nothing: is Tailscale up?)")
        return 2
    try:                                                  # (K5) a malformed FAMILIAR_ALLOW_PEERS fails here
        peers = allowed_peers()
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    log("allow_peers", on=peers is not None, peers=[str(n) for n in peers] if peers else None)
    try:
        decide_by_default()                              # (w13) a bad FAMILIAR_DECIDE_BY fails here, not at a start
        if fjev.enabled() and fjev.load_key():            # and Jev's own settings, when Jev is on and has its key
            from familiar import gate
            fjev.thresholds()
            gate.quick_effort()
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    if listener_mode == "live":
        try:                                              # (w6) a bad setting fails here, not at a start
            research = fcanon.research_config(fcanon.listener_config())
            answer_by, answer_within = fcanon.answer_by(), fcanon.answer_within()
        except ValueError as e:
            print(f"familiar serve: {e}", file=sys.stderr)
            return 2
        log("research", search=research.search if research else None,
            dossiers=len(research.dossiers) if research else 0, deadline_s=research.deadline if research else None)
        log("answers", by=answer_by, within_s=answer_within)
    try:                                                  # (w14) the leave-behind's settings, checked at start
        leave_model, leave_limit = fleave.model_config().model, fleave.per_hour()
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    log("leave", on=fleave.on(), model=fleave.FAKE if args.stub else leave_model, per_hour=leave_limit)
    energy_mode = getattr(args, "energy", None) or "off"
    if energy_mode not in fenergy.MODES:                  # (w14) from $FAMILIAR_ENERGY, which argparse does not check
        print(f"familiar serve: --energy must be one of {', '.join(fenergy.MODES)}, not {energy_mode!r}",
              file=sys.stderr)
        return 2
    try:                                                  # (w14) a bad energy setting fails here, not at a start
        energy_cfg = fenergy.config() if energy_mode != "off" else fenergy.Config()
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    if energy_mode != "off":
        log("energy_config", mode=energy_mode, by=energy_cfg.by, shadow=energy_cfg.shadow, every_s=energy_cfg.every_s,
            window_s=energy_cfg.window_s, max_usd_hour=energy_cfg.max_usd_hour,
            jev=energy_mode == "live" and fenergy.jev_driver() is not None)
    try:                                                  # (w14) people met and promises made
        ledger_cfg = fledger.config(None if listener_mode == "live" else fledger.FAKE)
        if args.stub:
            ledger_cfg = fledger.Config(ledger_cfg.met, ledger_cfg.promises, fledger.FAKE, ledger_cfg.effort,
                                        ledger_cfg.selves)
        fclock.check()
        ftalks.check()                                    # (w14) the talk card's settings
        fattended.check()
        fdeep.check()                                     # (w18) the deeper look's settings
        log("mixer", on=fmixer.check())                   # (w20) FAMILIAR_MIXER: a bad value stops serve here
        fnotes.check()                                    # (w21) FAMILIAR_NOTES
        log("room_talk", mode=froom.check(), on=froom.on(),   # (w22 T1) FAMILIAR_ROOM_TALK: a bad value stops here
            reader=listener_mode if froom.on() else None)
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    log("ledger", met=ledger_cfg.met, promises=ledger_cfg.promises, model=ledger_cfg.model if ledger_cfg.on else None)
    log("notes", on=fnotes.on())                          # (w21)
    try:
        fpages.check()                                    # (w14) a bad FAMILIAR_PAGES* setting stops serve at start
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    try:
        ssl_ctx = tls_context(args.tls_cert, args.tls_key)  # a bad TLS call fails before the model warms
    except (OSError, ssl.SSLError, ValueError) as e:
        print(f"familiar serve: TLS: {e}", file=sys.stderr)
        return 2
    try:                                                  # (w14) a bad FAMILIAR_AFTERGLOW_* fails here, not later
        glow = fafterglow.factory(listener_mode)
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    log("afterglow", on=fafterglow.enabled(), writer=listener_mode if glow else None)
    try:
        hub = Hub(engines.stt_factory(stt_mode), engines.listener_factory(listener_mode), proposal_ttl=ttl,
                  talk_writer=ftalks.writer_factory(listener_mode), energy=energy_mode, energy_cfg=energy_cfg,
                  afterglow_factory=glow, typed_proposal_ttl=typed_ttl)
    except engines.NotBuilt as e:
        print(f"familiar serve: {e}; use --stub, or --stt/--listener fake|off", file=sys.stderr)
        return 1
    hub.room_listener = listener_mode                     # (w22 T1) Haiku with the live listener, else the fake
    try:
        fclock.check()
        myday.check()                                     # (w14) FAMILIAR_THRESHOLD_GAP; (w16) FAMILIAR_MYDAY_PHONE
        fprogramme.check()                                # (w16) FAMILIAR_PROGRAMME, FAMILIAR_SCHEDULE_PHONE, _GZIP
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    hub.day_reader = myday.reader(listener_mode)
    hub.ledger_cfg, hub.ledger_reader = ledger_cfg, fledger.reader(ledger_cfg)
    night_clock = None
    if not args.stub:
        try:                                              # (w14) a bad night setting fails here, not at 6 PM
            fnight.check_settings()
        except ValueError as e:
            print(f"familiar serve: {e}", file=sys.stderr)
            return 2
        night_clock = fnight.NightClock(hub)
    digest_clock = None
    try:                                                  # (w18) the conversation digest: a bad setting fails here
        if fconv.enabled() and listener_mode in ("live", "fake"):
            digest_settings = fconv.settings("fake" if args.stub else listener_mode)
            if args.stub:
                digest_settings = replace(digest_settings, model=fconv.FAKE)
            digest_clock = fconv.DigestClock(hub, digest_settings)
    except ValueError as e:
        print(f"familiar serve: {e}", file=sys.stderr)
        return 2
    log("digest", on=digest_clock is not None,
        model=digest_clock.s.model if digest_clock else None,
        every_min=round(digest_clock.s.every_s / 60, 2) if digest_clock else None)
    warmer = engines.stt_warmer(stt_mode)
    warm_s = 0.0
    if warmer is not None:                                # the model loads before anything is reported ready
        log("warming", stt=stt_mode)
        warm_s = await asyncio.get_running_loop().run_in_executor(None, warmer)
        log("warmed", stt=stt_mode, warm_s=warm_s)
    voices = engines.stt_voices(stt_mode)
    if voices is not None:                                # (w13) FAMILIAR_VOICES is set: said once, on or off and why
        log("voices", **voices)
    if hub.archive is not None:                           # (w18) said once: where each session goes, and how often
        log("archive_live", step="on", dest=hub.archive.dest, every_s=farchive_live.EVERY_S)
    # (The verifier of a23dd534) The names it answers to, from the start; and why a phone using the tailnet name would
    # be refused, before the first refusal.
    log("names", names=sorted(own_hosts()), origin_check=origin_check_on(),
        origins=[o.strip() for o in os.environ.get(ORIGINS, "").split(",") if o.strip()])
    if not os.environ.get("FAMILIAR_TAILNET_HOST", "").strip():
        log("tailnet_host_unset", warning="FAMILIAR_TAILNET_HOST is unset, so its own names are loopback and "
            "FAMILIAR_HOSTS alone: with FAMILIAR_ORIGIN_CHECK on, a client using the tailnet name is refused "
            "(unknown_host)")
    runner = web.AppRunner(build_app(hub, fleave.Desk(fake=args.stub)), access_log=None)
    await runner.setup()
    # (Captain 3:20 PM) Each `--host` and no other address, all on one port (the first's, when it is 0); loopback
    # alone when none (the verifier of b6b5aa9c, 5: never every address unless asked).
    port, sites = args.port, []
    for address in hosts:
        site = web.TCPSite(runner, address, port, ssl_context=ssl_ctx)
        sites.append(site)
        try:
            await site.start()
        except OSError as e:                              # an address not this machine's (Tailscale down): no start
            log("bind_failed", host=address, port=port, error=f"{type(e).__name__}: {e}")
            await runner.cleanup()
            return 2
        port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
    if os.environ.get("FAMILIAR_TAILNET_HOST") and loopback_only(hosts):  # (the verifier of ce4c7a46, 1)
        log("loopback_only", warning=f"listening on {', '.join(hosts)} alone while the ready file names "
            f"{os.environ['FAMILIAR_TAILNET_HOST']}: nothing reaches it by that name; give --host 127.0.0.1 --host "
            "<its tailnet address> (serve.sh does)")
    named = next((h for h in hosts if h not in ("0.0.0.0", "::", "")), "127.0.0.1")
    host = os.environ.get("FAMILIAR_TAILNET_HOST") or (f"[{named}]" if ":" in named else named)
    http, wss = ("https", "wss") if ssl_ctx else ("http", "ws")
    ready = {"url": f"{http}://{host}:{port}", "ws": f"{wss}://{host}:{port}/ws", "pid": os.getpid(),
             "warm_s": warm_s}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    if args.ready_file:
        tmp = Path(str(args.ready_file) + ".tmp")
        tmp.write_text(json.dumps(ready))
        os.replace(tmp, args.ready_file)
    pages_task = None
    # (w14) pages as talks end; when off, only so that pages made earlier still come down when they must
    if fpages.mode() != "off" or fpages.states() or fpages.strikes_owed():   # (d3; 8d99d6f8, 3) a strike owed
        if args.stub and not os.environ.get(fpages.MODEL_ENV):
            os.environ[fpages.MODEL_ENV] = "fake"
        pages_task = hub.spawn(fpages.maker(hub))
    log("serving", stt=stt_mode, listener=listener_mode, energy=energy_mode, **ready)
    if night_clock is not None:
        night_clock.start()
    if digest_clock is not None:
        digest_clock.start()
    await stop.wait()
    log("stopping", sessions=sorted(hub.live))
    if pages_task is not None:                            # (w14) a loop without end: stopped, never waited on
        pages_task.cancel()
    hub.closing = True
    for site in sites:                                    # (w12) the port closes before any session is finalized,
        await site.stop()                                 # on every address
    if night_clock is not None:
        await night_clock.stop()
    if digest_clock is not None:                          # (w18) a digest being written is let go, never waited for
        await digest_clock.stop()
    await hub.shutdown()
    await runner.cleanup()
    return 0


def serve_main(args: argparse.Namespace) -> int:
    return asyncio.run(serve(args))
