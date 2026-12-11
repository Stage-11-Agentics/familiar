"""The listener: reads the transcript as it grows and, now and then, returns one card or one proposal to speak.
Silence is the default.

`Engine` holds the triggers: a request is due at a pause (1.5 s without speech) after at least 15 s of new speech,
after 45 s of new speech, or at once when Atin types. One request is in flight at a time; what is heard while it
runs goes into the next one. `SessionListener` wraps it as `engines.Listener` for the server: requests run in the
background and their replies come back from the next call, so the server never waits on the model.

The conversation is append-only: the first user turn carries the listening frame and the transcript so far, each
later one only what was said since and how Atin reacted to cards and proposals (`react`; it never starts a request),
and every assistant reply (thinking included) is replayed byte for byte. With
Hearth's breakpoints (the canon as the cached system block, a breakpoint on the newest user turn) every request
after the first reads the previous request's prefix from the cache.

Two models (PROTOCOL.md w5): the deciding model (FAMILIAR_MODEL, Haiku) reads every request. When it chooses a
proposal (with FAMILIAR_COMPOSE_FOR=all, a card too), the composer (FAMILIAR_COMPOSE_MODEL, Opus) reads the same
request, and its reply is what shows; it may answer NOTHING. A card is otherwise the deciding model's own reply. Both
read the one conversation: each assistant turn is the reply that was used, thinking included. A thinking block is
bound to the model that wrote it; the API drops, unbilled, a block the reading model cannot read (Haiku cannot read
Opus's; Opus reads Haiku's), and an append-only history keeps every block it can read valid. Each model has its own
cache, so a composer's first call writes its prefix and later ones read it.

The composer's research (w6, `familiar.research`): both models are handed the tools once, in a system message after the
first user turn; the deciding model may not call them. The composer may search the web (on Anthropic's side) or read a
speaker's dossier (run here, then it is asked again), and the turns of its reply, tool calls and results included,
are not kept: when it used a tool, the conversation keeps only its line, so a search's results never ride later
requests. A composed reply not ready by the deadline, counted from the request's start, shows nothing (`late`): the
moment it answered has passed; a composer call still running then is closed.

A line Atin types is always answered (w8): the card spacing never holds its reply, a reply that cannot be shown as it
is (too long, not one JSON object, NOTHING) is read leniently, asked for once more, then shortened, and the whole is
bounded from when he typed it. When there is still no answer the reply says why (`reason`) and the server shows that.
Every reply that shows nothing, typed or not, is returned with its reason and text (`unshown`).

A conversation the API rejects (a 400) or one whose prompt passes `PROMPT_LIMIT` tokens starts afresh
(`conversation_reset`), so one bad turn never silences a session and none crosses Haiku's higher price tier.

`familiar listen` drives the engine over a reference transcript on a simulated clock that waits for each request,
so triggers fall where they would at speed 1 whatever `--speed` is.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import contextvars
import copy
import datetime as dt
import json
import math
import os
import re
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from familiar import angle as fangle
from familiar import canon as fcanon
from familiar import clock as fclock
from familiar import deep as fdeep
from familiar import engines
from familiar import help as fhelp
from familiar import highlight as fhighlight
from familiar import jev as fjev
from familiar import ledger as fledger
from familiar import mixer as fmixer
from familiar import people as fpeople
from familiar import programme as fprogramme
from familiar import research as fresearch
from familiar import safety as fsafety
from familiar import speakers as fspeakers
from familiar import strike as fstrike
from familiar import wake as fwake
from familiar.protocol import (
    ANSWER,
    DIRECT,
    HELP,
    HIGHLIGHT,
    LONG_MAX_WORDS,
    now_local,
    proposal_valid,
    would_say_card,
)
from familiar.store import UNSHOWN, spend_summary
from hearth import archive as harchive
from hearth import canon as hcanon
from hearth import client as hclient

KINDS = ("comment", "question", "fact", "remember")
SAY = "say"  # a proposal: a line the agent asks to say aloud
MAX_WORDS = 40  # a card's or proposal's text is under this many words
PROPOSAL_TTL = 20.0  # seconds a proposal written by `familiar listen` waits for an accept (the server has its own)
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
PROMPT_LIMIT = 80_000  # (w6) prompt tokens past which the next request starts a fresh conversation (Haiku: 100K tier)
REJECTED = (400, 413)  # statuses that mean the request itself is refused: the same history would be refused again
TYPED_KINDS = ("question", SAY)  # (w8) kinds a reply to a typed line keeps; any other is shown as an `answer`
MIN_WHOLE = 12  # (w8) whole sentences of at least this many words stand for a longer answer; else it is cut
MIN_AGAIN_S = 1.5  # (w8) a typed line is not asked once more with less time than this left
FALLBACK_S = 4.0  # (w8) kept from the composer's time, so the deciding model can still be asked after it
UNSHOWN_CAP = 8000  # (w8) characters of a reply kept in unshown.jsonl
REQUEUE_CAP = {"lines": 200, "says": 20, "reacts": 50}  # what a failed request carries forward, newest kept
QUICK, WRITE = "quick", "write"  # (w16) a direct question's two calls, asked at once: the quick card, the writer's
DIRECT_QUICK_EFFORT = "low"      # (w16) the deciding model's effort for a direct question's quick card
DIRECT_QUICK_S = 6.0             # (w16) later than this the quick answer is no stand-in for the writer's
# (d3; Astra's review of the strike stack, item 1) How many spans were struck when the request of this task began
# (`Engine._marked`; None outside a request): a call it would make after another span is struck is never made
# (`Engine._call`), and its reply is held (`Engine._unstruck`). Each request's task sets its own.
STRUCK = "struck"
_STRIKES_AT: contextvars.ContextVar[int | None] = contextvars.ContextVar("familiar_strikes_at", default=None)
# (w18) Atin's `cards` (the phone's `prefs`): the rules that change from `Rules()` for each; `normal` changes none.
# `more`: a card may follow the last after 40 s (90), and the deciding model is asked after 10 s of speech at a pause
# (15) or 30 s without one (45). `fewer`: 4 minutes between cards. Each also ends the turn's clock note with a line
# (`canon.CARDS_NOTE`).
CARD_RULES: dict[str, dict[str, float]] = {
    "more": {"card_gap": 40.0, "min_speech_for_pause": 10.0, "interval": 30.0},
    "fewer": {"card_gap": 240.0},
}


def log(event: str, **fields) -> None:
    """One structured line on stderr."""
    print(json.dumps({"at": now_local(), "component": "listener", "event": event, **fields}), file=sys.stderr,
          flush=True)


# --- backends ------------------------------------------------------------------------------------------------

@dataclass
class Answer:
    ok: bool
    text: str = ""
    content: list[dict] | None = None
    usage: dict = field(default_factory=dict)
    reason: str | None = None  # why not ok: network, refusal, error; (w6) late or steps, the composer's bounds
    stop: str | None = None    # the API's stop_reason: end_turn, tool_use, pause_turn, max_tokens, ...
    status: int | None = None  # (w6) the HTTP status of a refused call (400, 401, ...), else None


class Backend(Protocol):
    model: str
    guarded: bool  # the card spacing guard applies to its cards

    def call(self, request: dict) -> Answer: ...


class _Out(BaseException):
    """Raised inside Hearth's backoff sleep when AI out begins: the retry is abandoned, not made."""


class _NoRetry(BaseException):
    """Raised inside Hearth's backoff sleep by a backend that does not wait out an overload (the composer)."""


class LiveBackend:
    """The model, through Hearth's client (streaming, overload retries). Blocking: run it off the event loop.

    While AI out is set no request starts, and a request waiting out an overload backoff is abandoned. With `retry`
    false an overload fails the call at once (`overloaded`): the composer does not wait 2, 8 and 20 s while the
    deciding model's reply could show (w5)."""

    guarded = True

    def __init__(self, client, model: str, *, retry: bool = True):
        self.client = client
        self.model = model
        self.retry = retry
        self.out = threading.Event()

    def set_out(self, out: bool) -> None:
        self.out.set() if out else self.out.clear()

    def _sleep(self, seconds: float, until: float | None = None) -> None:
        if not self.retry or (until is not None and time.monotonic() + seconds >= until):
            raise _NoRetry()                              # (w8) nor is there time in a bounded call for the retry
        if self.out.wait(seconds):
            raise _Out()

    def call(self, request: dict, within: float | None = None) -> Answer:
        """One call. With `within` (w6, the composer's deadline; w8, every call's) the stream is closed after that
        many seconds, and a stalled read gives up a few seconds later: the answer is then not ok, reason `late`."""
        if self.out.is_set():
            return Answer(False, reason="ai_out")
        client, timer, until = self.client, None, None
        if within is not None:
            until = time.monotonic() + within
            client = self._open()
            request = {**request, "timeout": within + STALL_S}
            timer = threading.Timer(max(0.0, within), client.abort)
            timer.daemon = True
            timer.start()
        try:
            result = hclient.run_turn(client, request, lambda _delta: None,
                                      sleep=lambda seconds: self._sleep(seconds, until))
        except _Out:
            return Answer(False, reason="ai_out")
        except _NoRetry:
            return Answer(False, reason="overloaded")
        except hclient.StoneError as exc:
            status = getattr(exc.__cause__, "status_code", None)
            return Answer(False, reason=f"error: {exc} ({exc.hint})", status=status)
        except Exception:                                 # the stream closed under it at the deadline
            if isinstance(client, _Abortable) and client.aborted:
                return Answer(False, reason="late")
            raise
        finally:
            if timer is not None:
                timer.cancel()
            if isinstance(client, _Abortable):
                self._closed(client)
        if isinstance(client, _Abortable) and client.aborted:
            return Answer(False, reason="late")
        usage = result.usage or {}
        if result.interrupted or result.content is None:
            return Answer(False, usage=usage, reason=result.reason or "interrupted")
        return Answer(True, text=result.text, content=result.content, usage=usage, stop=result.stop)

    def _open(self) -> _Abortable:
        """The client a bounded call streams through: one a timer (or, w18, going off the record) can close."""
        return _Abortable(self.client)

    def _closed(self, client: _Abortable) -> None:
        """A bounded call's client, done with."""


class DeepBackend(LiveBackend):
    """(w18) The deeper look's model: a LiveBackend that never waits out an overload, and whose look under way is
    closed when he goes off the record (its call ends `ai_out`): no look runs off the record."""

    def __init__(self, client, model: str):
        super().__init__(client, model, retry=False)
        self._streams: set[_Abortable] = set()
        self._lock = threading.Lock()

    def _open(self) -> _Abortable:
        client = super()._open()
        with self._lock:
            self._streams.add(client)
            if self.out.is_set():                         # out as it began: closed at once
                client.abort()
        return client

    def _closed(self, client: _Abortable) -> None:
        with self._lock:
            self._streams.discard(client)

    def set_out(self, out: bool) -> None:
        super().set_out(out)
        if out:
            self.abort_open()

    def abort_open(self) -> None:
        """(w19) Close the look under way (its call ends `late`), and later looks are free to begin: `deep` `off`."""
        with self._lock:
            streams = list(self._streams)
        for client in streams:
            client.abort()

    def call(self, request: dict, within: float | None = None) -> Answer:
        answer = super().call(request, within)
        if not answer.ok and answer.reason == "late" and self.out.is_set():
            return replace(answer, reason="ai_out")
        return answer


STALL_S = 3.0      # seconds without a byte, past a bounded call's deadline, after which its read gives up
WAIT_PAST_S = 1.0  # seconds the engine waits for a closed call to end before it goes on without it
DEEP_CLOSE_S = 0.25  # (w18) seconds a stop waits for a closed look to end before it goes on without it


class _Closed(Exception):
    """(w18) A bounded call closed before its request was made (`_Abortable.stream`): it ends as any closed one."""


class _Abortable:
    """A client whose open stream a timer can close from another thread (the composer's deadline, w6): the SDK's own
    `timeout` bounds each read, not the call, and a searching call keeps bytes flowing past it."""

    def __init__(self, client):
        self._client = client
        self.messages = self
        self._stream = None
        self._lock = threading.Lock()
        self.aborted = False

    @contextlib.contextmanager
    def stream(self, **request):
        if self.aborted:                                  # (w18) closed before it began: no request is made at all
            raise _Closed()
        with self._client.messages.stream(**request) as stream:
            with self._lock:
                self._stream = stream
                if self.aborted:
                    stream.close()
            try:
                yield stream
            finally:
                with self._lock:
                    self._stream = None

    def abort(self) -> None:
        """Close the stream, shutting its socket first: closing alone leaves a read blocked in the other thread until
        the next bytes come (seen on Atlas: a 1 s bound ended after 5 s)."""
        with self._lock:
            self.aborted = True
            if self._stream is None:
                return
            with contextlib.suppress(Exception):
                response = getattr(self._stream, "response", None)
                network = response.extensions.get("network_stream") if response is not None else None
                sock = network.get_extra_info("socket") if network is not None else None
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(Exception):
                self._stream.close()


class FakeBackend:
    """No network: every request is answered NOTHING, except every third, which is a `comment` card, and every
    fourth that is not a third, which is a proposal to speak."""

    guarded = False
    model = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def call(self, request: dict) -> Answer:
        self.calls += 1
        text = "NOTHING"
        if self.calls % 3 == 0:
            text = json.dumps({"kind": "comment", "text": f"fake card {self.calls // 3}"})
        elif self.calls % 4 == 0:
            text = json.dumps({"kind": SAY, "text": f"fake proposal {self.calls // 4}"})
        return Answer(True, text=text, content=[{"type": "text", "text": text}],
                     usage={"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                            "cache_creation_input_tokens": 0})


def load_key(path: Path | None = None) -> str:
    """ANTHROPIC_API_KEY from the key file (`export ANTHROPIC_API_KEY=...`), else the environment."""
    path = path or Path(os.environ.get("FAMILIAR_KEY_FILE") or "~/.gregorovich/familiar-key.env").expanduser()
    if path.exists():
        m = re.search(r"ANTHROPIC_API_KEY\s*=\s*['\"]?([^'\"\s]+)", path.read_text())
        if m:
            return m.group(1)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    raise RuntimeError(f"no ANTHROPIC_API_KEY in {path} or the environment")


def hour_cache(request: dict) -> dict:
    """The request with every cache breakpoint kept for an hour, not five minutes: a quiet stretch in a session
    (no request for more than 5 minutes) otherwise expires the prefix and the next request pays full price."""
    for block in request.get("system") or []:
        if "cache_control" in block:
            block["cache_control"] = {**block["cache_control"], "ttl": "1h"}
    for message in request.get("messages") or []:
        if isinstance(message.get("content"), list):
            for block in message["content"]:
                if "cache_control" in block:
                    block["cache_control"] = {**block["cache_control"], "ttl": "1h"}
    return request


# Prices Hearth does not carry yet, per MTok: (input, output, cache read) up to a prompt size, and above it.
# Claude Haiku 5.5: $0.10 / $0.50 for prompts of 100K tokens or fewer, $0.50 / $2.50 above; cache reads 0.1x input.
_OWN_PRICES: dict[str, tuple[tuple[float, float, float], int, tuple[float, float, float]]] = {
    "claude-haiku-5-5": ((0.10, 0.50, 0.01), 100_000, (0.50, 2.50, 0.05)),
}


def est_usd(model: str, usage: dict, priced: dict | None = None) -> float:
    """What one request cost: Hearth's price where it has the model, else Familiar's own table; 0.0 for the fake
    model or one priced nowhere. `priced` is `priced_usage` of `usage` (defaults to `usage`)."""
    priced = usage if priced is None else priced
    if model == "fake":
        return 0.0
    usd = harchive.est_cost(model, priced)
    if usd is not None:
        return float(usd)
    own = _OWN_PRICES.get(model)
    if own is None:
        return 0.0
    low, limit, high = own
    prompt = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                  "cache_creation_input_tokens"))
    inp, out, read = high if prompt > limit else low
    total = (int(priced.get("input_tokens") or 0) * inp + int(priced.get("output_tokens") or 0) * out
             + int(priced.get("cache_read_input_tokens") or 0) * read
             + int(priced.get("cache_creation_input_tokens") or 0) * inp * 1.25) / 1e6
    return round(total, 6)


def priced_usage(request: dict, usage: dict) -> dict:
    """The usage Hearth's est_cost should price. Hearth prices cache writes at the 5 minute rate (1.25x input), but
    a breakpoint with ttl 1h is billed at 2x input: move the writes into input_tokens at 2x, so the logged spend,
    the session spend and the checks' ledger match the bill."""
    ttls = [b["cache_control"].get("ttl", "5m") for b in request.get("system") or [] if "cache_control" in b]
    for message in request.get("messages") or []:
        if isinstance(message.get("content"), list):
            ttls += [b["cache_control"].get("ttl", "5m") for b in message["content"] if "cache_control" in b]
    writes = int(usage.get("cache_creation_input_tokens") or 0)
    if "1h" not in ttls or not writes:
        return usage
    return {**usage, "input_tokens": int(usage.get("input_tokens") or 0) + 2 * writes, "cache_creation_input_tokens": 0}


def said_nothing(text: str) -> bool:
    return text.strip("\"'`*. \n").upper() == "NOTHING"


def read_reply(text: str, limit: int = MAX_WORDS) -> tuple[tuple[str, str] | None, str | None]:
    """The one place every model reply to what was heard is read, live or recorded: (kind, text) and None, where kind
    is a card kind or `say` (a proposal); or None and why it shows nothing: `nothing` (it said NOTHING), or one of
    `protocol.UNREADABLE` (no text at all, not one JSON object, an unknown kind, no text in it, `too_long`).
    (w22 D1) `limit`: the words a card's text is under in the lane that asked (`protocol.ROOM_LONG_WORDS` for the gate
    writer's; MAX_WORDS for the quick model's). A line to say is under MAX_WORDS in every lane."""
    raw = (text or "").strip()
    if not raw:
        return None, "empty"
    if said_nothing(raw):
        return None, "nothing"
    try:
        obj = json.loads(raw)  # the whole reply is one object, nothing around it
    except ValueError:
        return None, "not_json"
    if not isinstance(obj, dict):
        return None, "not_json"
    kind, text_field = obj.get("kind"), obj.get("text")
    kind = "comment" if kind == ANSWER else kind          # (w8) the frame's kind for typed lines, untyped: a comment
    if kind not in (*KINDS, SAY):
        return None, "unknown_kind"
    body = " ".join(text_field.split()) if isinstance(text_field, str) else ""
    if not body:
        return None, "no_text"
    if len(body.split()) >= (MAX_WORDS if kind == SAY else limit):
        return None, "too_long"
    return (kind, body), None


def parse_reply(text: str) -> tuple[str, str] | None:
    """`read_reply` without its reason: (kind, text), or None when the reply shows nothing."""
    return read_reply(text)[0]


# A text field whose inner quotes were not escaped, in an object that is otherwise complete.
LOOSE_TEXT = re.compile(r'"text"\s*:\s*"(.+?)"\s*(?:,\s*"kind"\s*:\s*"\w*"\s*)?\}[\s`]*$', re.DOTALL)
LOOSE_KIND = re.compile(r'"kind"\s*:\s*"(\w+)"')


def _object(raw: str) -> dict | None:
    """The first JSON object in `raw` that has a text, whatever is around it."""
    for brace in re.finditer(r"\{", raw):
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw, brace.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("text"), str):
            return obj
    m = LOOSE_TEXT.search(raw)
    if m is None:
        return None
    kind = LOOSE_KIND.search(raw)
    return {"kind": kind[1] if kind else ANSWER, "text": m[1].replace('\\"', '"').replace("\\n", " ")}


def wants_lookup(text: str) -> bool:
    """(w8) A deciding reply to a typed line that hands it to the composer to look up (`{"kind": "research", ...}`)."""
    kind = LOOSE_KIND.search(text or "")
    return kind is not None and kind[1] == fresearch.RESEARCH


def read_answer(text: str, limit: int = MAX_WORDS) -> tuple[tuple[str, str] | None, str | None]:
    """(w8) A reply to a typed line, read leniently: the JSON object in it, whatever is around it and even with its
    inner quotes unescaped, or, with no object at all, its words. The kind is `question` or `say` when the reply says
    so, else `answer`. Returns (kind, text) and None; (kind, text) and `too_long`; or None and why, as `read_reply`.
    (d1) `limit`: the words it is under ((w22 D1) `protocol.LONG_MAX_WORDS` for an answer to what he typed or asked,
    whose line breaks are kept: at most one blank line between paragraphs)."""
    raw = (text or "").strip()
    if not raw:
        return None, "empty"
    obj = _object(raw)
    if obj is None:
        if "{" in raw:
            return None, read_reply(raw)[1] or "not_json"
        obj = {"text": raw}
    body = (_paragraphs(str(obj["text"])) if limit > MAX_WORDS else " ".join(str(obj["text"]).split()))
    if not body:
        return None, "no_text"
    if said_nothing(body) or said_nothing(raw.splitlines()[0]):
        return None, "nothing"
    kind = obj.get("kind")
    return (kind if kind in TYPED_KINDS else ANSWER, body), "too_long" if len(body.split()) >= limit else None


def _paragraphs(text: str) -> str:
    """(d1) A long answer's text: spaces collapsed within each line, its line breaks kept, at most one blank line."""
    lines = [" ".join(x.split()) for x in text.strip().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def shorten(body: str, limit: int = MAX_WORDS) -> str:
    """(w8) An answer under `limit` words (MAX_WORDS): its whole sentences that fit, when they come to MIN_WHOLE
    words or more, else its first words and an ellipsis."""
    words = body.split()
    if len(words) < limit:
        return body
    for n in range(limit - 1, MIN_WHOLE - 1, -1):
        if words[n - 1].rstrip("\"')\u201d\u2019").endswith((".", "?", "!")):
            return " ".join(words[:n])
    return " ".join(words[:limit - 1]).rstrip(",;:-") + "\u2026"


def as_answer(kind: str, text: str, lengthy: bool = False) -> tuple[str, str]:
    """(w22 D1) An answer to what he typed or asked, as it shows. One of MAX_WORDS words or more is read, never offered
    to be said nor put as a question for him: an `answer`, its line breaks kept, as is any he asked to have long
    (`lengthy`). A shorter one keeps its kind, on one line."""
    if len(text.split()) >= MAX_WORDS:
        return ANSWER, text
    return kind, text if lengthy else " ".join(text.split())


def failure(answer: Answer) -> str:
    """(w8) Why a call failed, as one of the reasons a notice has words for (`protocol.NO_ANSWER`)."""
    if answer.reason == "ai_out":
        return "off_record"
    if answer.status in (429, 529):
        return "overloaded"
    return answer.reason if answer.reason in ("refusal", "late", "overloaded", "network") else "error"


def unshown(step: str, backend: Backend, reason: str, text: str = "", error: str | None = None) -> dict:
    """(w8) One reply that did not show as it came (PROTOCOL.md, unshown.jsonl)."""
    return unshown_by(step, backend.model, reason, text, error)


def unshown_by(step: str, model: str, reason: str, text: str = "", error: str | None = None) -> dict:
    """`unshown`, by the model's name."""
    return {"step": step, "model": model, "reason": reason, "text": (text or "").strip()[:UNSHOWN_CAP],
            **({"error": error} if error else {})}


def failed(step: str, backend: Backend, answer: Answer) -> dict:
    """(w8) A call that failed, as an `unshown` record: `refusal`, `late`, `off_record` or `error`."""
    why = failure(answer)
    return unshown(step, backend, why if why in ("refusal", "late", "off_record") else "error", answer.text,
                   answer.reason)


def as_line(kind: str, text: str) -> list[dict]:
    """An assistant turn holding one reply as its JSON line alone."""
    line = json.dumps({"kind": kind, "text": text}, ensure_ascii=False)
    return [{"role": "assistant", "content": [{"type": "text", "text": line}]}]


def reply_text(answer: Answer, typed: bool = False, limit: int = MAX_WORDS) -> str:
    """The text a reply says: the text after its last tool block when it used a tool (a sentence before a search,
    "Let me check.", is not part of the reply), else all of it. (w8) `typed`: an answer to a typed line need not parse
    to be that text. (w22 D1) `limit`: the words a card's text is under in the lane that asked (`read_reply`)."""
    content = answer.content or []
    last = max((i for i, b in enumerate(content) if b.get("type") not in ("text", "thinking", "redacted_thinking")),
               default=-1)
    if last >= 0:
        after = "".join(b.get("text", "") for b in content[last + 1:] if b.get("type") == "text")
        if after.strip() if typed else read_reply(after, limit)[0] is not None:
            return after
    return answer.text


# --- the engine ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Rules:
    pause_gap: float = 1.5  # seconds without speech that count as a pause
    min_speech_for_pause: float = 15.0  # new speech a pause trigger needs
    interval: float = 45.0  # new speech that triggers a request without a pause
    card_gap: float = 90.0  # a live card closer than this to the previous one is held back
    retry_after: float = 10.0  # after a failed request
    answer_within: float = fcanon.ANSWER_WITHIN  # (w8) from a typed line to its answer, or the reason there is none
    decide_within: float = 60.0  # (w8) a deciding call with no typed line, so a hung one ends


class Engine:
    """Triggers, the append-only conversation, and one request at a time. `now` is any monotonic clock in seconds;
    finished requests wait in `outbox` as `engines.Reply` (the server adds ids and writes the files)."""

    def __init__(self, *, canon: hcanon.Canon, realm: str, canon_name: str, agent: str,
                 config: fcanon.ListenerConfig, backend: Backend, rules: Rules = Rules(),
                 composer: Backend | None = None, compose_config: fcanon.ListenerConfig | None = None,
                 compose_for: str = fcanon.COMPOSE_FOR[0], research: fresearch.Research | None = None,
                 room_text: str = "", answer_by: str = fcanon.ANSWER_BY[0]):
        self.canon, self.realm, self.canon_name, self.agent = canon, realm, canon_name, agent
        self.room_text = room_text                        # (w6) where Atin is and who is there, for the frame
        self.config, self.backend, self.rules = config, backend, rules
        self.base_rules = rules                           # (w18) the rules of `normal`; `cards` changes from these
        self.cards_pref = "normal"                        # (w18) his `cards`: fewer, normal or more
        self.deep: fdeep.State | None = None              # (w18) the deeper look, when FAMILIAR_DEEP is on
        self.deep_backend: Backend | None = None
        self.deep_config: fcanon.ListenerConfig | None = None
        self.deep_task: asyncio.Task | None = None
        self.deep_hold: Callable[[], str | None] | None = None   # (w18) the server's: why no look may begin now
        self.deep_stopping = False                        # (w18) the session is stopping: a look's card shows none
        self.deep_key: int | None = None                  # (w18) the `Started` key of the newest look
        self.deep_pref = "normal"                         # (w19) his `deep`: off, fewer, normal or more
        self.deep_closed: int | None = None               # (w19) the key of a look closed by `deep` `off`
        self.deep_now: float | None = None                # (w19) the engine's clock at the newest poll of the look
        self.highlights: list[fhighlight.Look] = []       # (w22 H) presses of HIGHLIGHT waiting for their look
        self.deep_span: fhighlight.Look | None = None     # (w22 H) the press of the look under way, if it is one
        self.composer, self.compose_config, self.compose_for = composer, compose_config, compose_for
        self.answer_by = answer_by                        # (w8) who writes the answer to a typed line
        # (w20) The Mixer (`familiar.mixer`): his `spacing` (None: as `cards` says), `writer` (None: the composer it was
        # made with), `angle` (None: the talk angle's words alone) and `spoken`; `writers` makes the composer of a
        # `writer` (`writer_backends`; None: no other can be made, so `writer` changes nothing)
        self.spacing: int | None = None
        self.writer_pref: str | None = None
        self.mix: dict[str, int] | None = None
        self.spoken_pref = fmixer.SPOKEN[0]
        self.writers: Callable[[str], tuple[Backend, fcanon.ListenerConfig] | None] | None = None
        # (w20) every composer this engine has written with: a call begun on one his `writer` since replaced may still
        # be under way, or about to try again, so each is told of off the record (`SessionListener.set_out`)
        self.composers: list[Backend] = [composer] if composer is not None else []
        on = composer is not None and compose_config is not None and research is not None and research.on
        self.research = research if on else None          # (w6) the composer's tools, fixed for the conversation
        self.mode: str | None = None                      # (w6) the session's mode when the server says it
        self.prompt_tokens = 0                            # (w6) the last deciding call's prompt, cache included
        self.messages: list[dict] = []
        self.lines: list[tuple[float, str]] = []  # heard since the last request: (audio start, text)
        self.forgotten: list[tuple[float, str]] = []   # (w12) lines his words to the app claimed: (start, text)
        self.unnamed: list[tuple[float, str, str]] = []   # (w13) lines held with no name now: (start, as held, now)
        self.tainted = False                              # (w13) names were taken back while a request was under way
        self.struck: list[tuple[float, float]] = []       # (d3) spans struck at his word: (audio start, end)
        self.struck_ids: set[str] = set()                 # (d3; Astra on 1a756d96, item 2) the ids they took
        self.says: list[str] = []
        self.typed_at: float | None = None  # (w8) time.monotonic() when the oldest of `says` began to wait
        self.asks: list[fhelp.Ask] = []     # (w12) app questions not yet asked, in order
        self.help_task: asyncio.Task | None = None  # (w12) the app question under way: beside the room's request
        self.directs: list[fwake.Direct] = []        # (w16) direct questions not yet asked, in order
        self.direct_tasks: set[asyncio.Task] = set()  # (w16) those under way: each at once, beside everything
        self.canons: dict[str, tuple[hcanon.Canon, str]] = {}   # (w16) each voice's canon and its sha256
        self.last_direct: dict[str, tuple[int, fwake.Direct]] = {}   # (w16) each voice's newest question, by key
        self.superseded: set[int] = set()            # (w16) direct questions said again since: shown no more
        self.ready: Callable[[], None] | None = None  # (w16) told when a direct answer is ready, so it goes out at
        #                                               once rather than at the server's next tick (up to 1 s)
        self.reacts: list[str] = []  # how Atin reacted since the last request, as user-turn lines
        self.speech = 0.0  # seconds of speech in `lines`
        self.t0: float | None = None
        self.last_voice: float | None = None  # `now` when speech was last under way
        self.last_card: float | None = None
        self.retry_at = 0.0
        self.task: asyncio.Task | None = None
        self.outbox: list[engines.Reply | engines.Started] = []
        self.started = 0  # requests begun: each one's key
        self.requests = 0  # model calls made
        self.usd = 0.0
        self.system_sha256 = fcanon.system_sha256(canon)
        self.wall = fclock.now                            # (w16) the clock its turns say (FAMILIAR_CLOCK when set)
        self.programme_version: str | None = None         # (w16) the programme this conversation carries
        self.clock_body = ""                              # (w16) what follows from the time, as it last carried it
        self._carried: tuple[str, str] | None = None      # (w16) the same two, of the turn being asked
        self.room_session: str | None = None              # (w22 T1) whose room's word the clock note carries (server)
        # (w21) His notes on people here, from the server (`Live.notes_for`), in the user turn: each note once a
        # conversation (`notes_carried`); the ids of the turn being asked wait in `_notes_taking` until it is kept.
        self.notes_for: Callable[..., Awaitable[tuple[str, list[str]]]] | None = None
        self.notes_carried: set[str] = set()
        self._notes_taking: list[str] = []
        # (d1) Safety cards (`familiar.safety`): the final lines of the last 20 minutes, (audio start, text) as the
        # requests hold them (claimed lines out, unnamed lines without the name), for the deeper writer's check; and
        # the last safety card held or shown: (the engine's clock, the newest line's audio start then, how).
        self.recent: list[tuple[float, str]] = []
        self.safety_last: tuple[float, float, str] | None = None

    def _clock(self, now: float) -> float:
        if self.t0 is None:
            self.t0 = now
        return now - self.t0

    # (w18) his `cards`, and the deeper look
    def set_cards(self, cards: str) -> str:
        """His `cards` from now on (`fewer`, `normal`, `more`): the rules of `CARD_RULES` and the turn's note. The same
        value again, or another, changes nothing; `normal` comes back to the rules as they stood when he left it.
        Returns what is in force."""
        if cards not in fdeep.CARDS or cards == self.cards_pref:
            return self.cards_pref
        if self.cards_pref == "normal" and self.spacing is None:
            self.base_rules = self.rules                  # as they stand: `normal` comes back to them
        self.cards_pref = cards
        self.rules = self._rules()
        return cards

    def _rules(self) -> Rules:
        """(w18) The rules of his `cards`; (w20) with his `spacing`, when set, as the card gap."""
        rules = replace(self.base_rules, **CARD_RULES.get(self.cards_pref, {}))
        return replace(rules, card_gap=float(self.spacing)) if self.spacing is not None else rules

    # (w20) the Mixer
    @property
    def speaks(self) -> bool:
        """Whether a line to say may be offered: always (Atin, Dec 5). Nothing is spoken any more, so talk mode (w6) and
        his `spoken` `never` (w20) no longer keep one back: the server shows a line it would say as a card he reads."""
        return True

    def unspoken(self) -> str:
        """Why no line to say may be offered now (`speaks` false): `talk_mode`, or `spoken_never`."""
        return "talk_mode" if self.mode == "talk" else "spoken_never"

    def set_spacing(self, seconds: int) -> int | None:
        """His `spacing` from now on (240, 90 or 40 s): the card gap, in place of the one `cards` implies. A value not
        known, or the same again, changes nothing. Returns what is in force (None: as `cards` says)."""
        if fmixer.spacing(seconds) is None or seconds == self.spacing:
            return self.spacing
        if self.spacing is None and self.cards_pref == "normal":
            self.base_rules = self.rules                  # as they stand: `normal` comes back to them
        self.spacing = seconds
        self.rules = self._rules()
        log("card_spacing", gap_s=self.rules.card_gap, cards=self.cards_pref)
        return seconds

    def set_writer(self, name: str) -> str | None:
        """His `writer` from now on (`opus`, `haiku`): the composer's model, for lines to say, typed answers and
        everything else the composer writes, from its next call (one already made keeps its model). A value not known,
        the same again, or none that can be made changes nothing. Returns what is in force (None: as it was made)."""
        if fmixer.writer(name) is None or name == self.writer_pref or self.writers is None:
            return self.writer_pref
        try:
            made = self.writers(name)
        except Exception as exc:                          # a writer that cannot be made leaves the one there is
            log("writer_error", writer=name, error=repr(exc))
            return self.writer_pref
        if made is None:
            return self.writer_pref
        backend, config = made
        out = getattr(self.backend, "out", None)          # off the record now: the new writer is too
        setter = getattr(backend, "set_out", None)
        if setter is not None and isinstance(out, threading.Event):
            setter(out.is_set())
        self.composer, self.compose_config, self.writer_pref = backend, config, name
        if all(b is not backend for b in self.composers):
            self.composers.append(backend)                # (w20, Astra 1) told of off the record from now on, always
        log("writer", writer=name, model=config.model, effort=config.effort)
        return name

    def set_angle(self, mix: dict[str, int]) -> dict[str, int] | None:
        """His `angle` from now on: the mix his talk-mode texts carry (`angle.mix_text`). Returns what is in force."""
        taken = fmixer.angle(mix)
        if taken is not None:
            self.mix = taken
        return self.mix

    def set_spoken(self, spoken: str) -> str:
        """His `spoken` from now on: `never` offers no line to say (no composer is asked for one), whatever the mode;
        `ask` as before. Returns what is in force."""
        if fmixer.spoken(spoken) is not None:
            self.spoken_pref = spoken
        return self.spoken_pref

    def attach_deep(self, state: fdeep.State, backend: Backend, config: fcanon.ListenerConfig) -> None:
        """(w18) The deeper look runs beside this engine's requests, on `backend` (FAMILIAR_DEEP_MODEL)."""
        self.deep, self.deep_backend, self.deep_config = state, backend, config

    def set_deep(self, dial: str) -> str:
        """(w19) His `deep` from now on (`off`, `fewer`, `normal`, `more`): how often the deeper look comes; `cards`
        no longer moves it. An unknown value, or the same again, changes nothing. `off`: no look begins, and one under
        way is closed (a call that streams ends at once) and its card, whenever it ends, is never shown (held
        `deep_off`). Returns what is in force."""
        if dial not in fdeep.DIALS or dial == self.deep_pref:
            return self.deep_pref
        self.deep_pref = dial
        closed = False
        if dial == fdeep.DIAL_OFF:
            if self.deep is not None:
                self.deep.nudged = None
            # (w22 H) a press's look runs on: he asked for it, whatever the dial says
            if self.deep_task is not None and not self.deep_task.done() and self.deep_span is None:
                self.deep_closed, closed = self.deep_key, True
                close = getattr(self.deep_backend, "abort_open", None)
                if close is not None:
                    close()
        log("deep_dial", dial=dial, closed=closed)
        return dial

    def deep_nudge(self, reason: str) -> None:
        """(w19) The quick tier signalled a moment (`deep.NUDGES`: a card of the room's listener on his phone, a line
        it offers to say, a line he typed): with FAMILIAR_DEEP_TRIGGER on, a look comes soon (`deep.State.due`). None
        while his `deep` is off; a Jev gate never calls this."""
        if self.deep is None or not self.deep.s.trigger or self.deep_pref == fdeep.DIAL_OFF:
            return
        self.deep.nudge(reason, self.deep_now)
        log("deep_nudge", reason=reason)

    def highlight(self, look: fhighlight.Look) -> bool:
        """(w22 H) He pressed HIGHLIGHT: the deeper look writes one card about the stretch he kept, at once, whatever
        his `deep` says (off included), outside the dial's gap (`_poll_deep`). False when no deeper look runs here
        (FAMILIAR_DEEP off)."""
        if self.deep is None or self.deep_backend is None or self.deep_config is None:
            log("highlight_look", outcome="off", highlight=look.id)
            return False
        self.highlights.append(look)
        return True

    def card_shown(self, msg: dict, told: bool = True, quoted: bool = True) -> None:
        """(w18) A card of the room's reached his phone (the server's `deep_lists`; never his words to the app): the
        deeper look lists it, so it repeats none. A look's own card
        is also told to the next request of the room's, so the quick tier repeats it neither (`told` false: a card of
        before a restart, listed only). A card written before names were taken back (`quoted` false: the server's
        unquoted cards, and those of a request under way then) may say a name: neither lists nor tells it."""
        if self.deep is None or not quoted:
            return
        self.deep.card(msg)
        if told and msg.get("deep") is True and str(msg.get("text") or "").strip():
            self.reacts.append(fcanon.deep_shown_line(str(msg.get("kind") or ""), str(msg["text"])))

    # inputs
    def heard(self, start: float, end: float, text: str, now: float) -> None:
        """A final transcript line (audio seconds), arriving at `now`."""
        self._clock(now)
        if text.strip():
            self.lines.append((start, text))
            self.speech += max(0.0, end - start)
            self.last_voice = now
            if self.deep is not None:                     # (w18) the deeper look reads what the room's does
                self.deep.heard(start, end, text)
            self.recent.append((start, text))             # (d1) for a safety card's check
            if self.recent[0][0] < start - fsafety.KEPT_S or len(self.recent) > fsafety.LINES_KEPT:
                self.recent = [x for x in self.recent if x[0] >= start - fsafety.KEPT_S][-fsafety.LINES_KEPT:]

    def note(self, at: float, text: str) -> None:
        """(w13) A line about the transcript itself (a voice renamed), carried by the next request; it is no speech
        and starts none."""
        if text.strip():
            self.lines.append((at, text))

    def hearing(self, now: float) -> None:
        """Speech is under way (a partial line, or voice): not a pause yet."""
        self._clock(now)
        self.last_voice = now

    def set_mode(self, mode: str | None) -> None:
        """(w6) The session's mode. (Dec 5) A line to say is offered in either mode: the server shows it as a card."""
        self.mode = mode

    def reset(self, why: str) -> None:
        """(w6) Start a fresh conversation: the next request opens with the frame (and the tools) again."""
        log("conversation_reset", reason=why, messages=len(self.messages), prompt_tokens=self.prompt_tokens)
        self.messages, self.prompt_tokens = [], 0
        self.programme_version, self.clock_body = None, ""   # (w16) the next frame carries the programme again
        self.notes_carried = set()                        # (w21) and the notes again

    def say(self, text: str) -> None:
        if text.strip():
            self.says.append(text)
            self.deep_nudge("typed")                      # (w19) he typed to the agent: a moment for the deeper look

    def help(self, ask: fhelp.Ask) -> None:
        """(w12) An app question, answered from the help text in a request of its own, never the room's conversation."""
        if ask.question.strip():
            self.asks.append(ask)

    def direct(self, d: fwake.Direct) -> None:
        """(w16) A direct question ("hey Phosphor, ..."), asked at once in a request of its own, in that agent's
        voice, never the room's conversation."""
        if d.question.strip():
            self.directs.append(d)

    def not_shown(self, reason: str) -> None:
        """(w8) The server held back what the last reply would have shown: the next request says so."""
        self.reacts.append(fcanon.not_shown_line(reason))

    def restart_clock(self) -> None:
        """(w8) Off or back on the record: a typed line that waits for it is bounded from when he is back."""
        self.typed_at = None

    def react(self, target_id: str, verdict: str, via: str | None = None, about: dict | None = None) -> None:
        """Atin kept, dismissed, rated or stopped a card, proposal or spoken line: the next request carries it, with
        what it was about (`about`: its kind and text) when the server knows; it does not start one. A rating replaces
        an earlier rating of the same id not yet sent (the last one counts)."""
        if verdict in fcanon.FEEDBACK:
            self.reacts = [r for r in self.reacts if not fcanon.is_rating_line(r, target_id)]
            if self.deep is not None:                     # (w18) the deeper look sees how he rated what was shown
                self.deep.rated(target_id, verdict)
        about = about or {}
        self.reacts.append(fcanon.react_line(target_id, verdict, via, about.get("kind"), about.get("text")))

    def forget(self, lines: list[tuple[float, str]]) -> None:
        """(w12) Lines heard that his words to the app then claimed ("How do I end a session?" before "App question."),
        each as (audio start, text): out of the lines not yet sent, and out of the conversation so far (the whole
        transcript line, its text replaced by `FORGOTTEN`), so no later request carries them. A request under way
        keeps them: its turn is cleared as it joins the conversation, and one that fails requeues without them."""
        gone = [(float(t), x.strip()) for t, x in lines if x.strip() and math.isfinite(float(t))]
        # (w13) a line held without its speaker's name by now is claimed as it is held, whichever form the claim has
        gone += [(t, now.strip()) for t, was, now in self.unnamed if now.strip() and _claimed((t, was), gone)]
        if not gone:
            return
        if self.deep is not None:                         # (w18) never in a deeper look either
            self.deep.forget(gone)
        self.forgotten = (self.forgotten + gone)[-200:]
        self.lines = [x for x in self.lines if not _claimed(x, gone)]
        self.recent = [x for x in self.recent if not _claimed(x, gone)]   # (d1) nor a safety card's check
        self.messages = self._cleared(self.messages)

    def strike(self, start: float, end: float, ids: Iterable[str] = ()) -> None:
        """(d3) A span struck at his word (audio seconds): its lines out of the lines not yet sent, the safety check's,
        the claimed and unnamed lists and the deeper look's (with the cards it lists), reactions not yet sent dropped
        (one may quote a struck card), and the conversation dropped whole, as `unname` drops it, since the model's own
        replies in it may retell them. A request under way finishes; the server holds its reply (`struck`), and
        (Merge's verifier, train 91, item 3) nothing of it joins the conversation (`tainted`, as `unname` does), and
        one that fails requeues none of the span's lines (`struck`). (Astra's review of the strike stack, item 1) It
        makes no further call (`_call`): its composer, a research step, a call asked once more, a safety check, a
        retry; whatever it built carried the conversation and lines as they stood before the strike.
        (Astra on 1a756d96, item 2) `ids`: what the strike took by id (its lines, cards and his typed lines, each
        `say` event's id as the strike's plan took it): a line he typed that waits for the next request, an app
        question or a direct question not yet asked, of those, goes too, and one a request under way carried is never
        requeued; a line typed after the span stays."""
        def inside(t: float) -> bool:
            try:
                return start <= float(t) < end
            except (TypeError, ValueError):
                return False

        def taken(x: object) -> bool:                     # (Astra on 1a756d96, item 2) its line, or its lines, struck
            own = getattr(x, "ids", None)
            return bool(set(own) & gone) if own is not None else getattr(x, "id", None) in gone
        gone = {str(i) for i in ids}
        self.struck.append((float(start), float(end)))
        self.struck_ids |= gone
        self.tainted = True
        self.lines = [x for x in self.lines if not inside(x[0])]
        self.recent = [x for x in self.recent if not inside(x[0])]
        self.forgotten = [x for x in self.forgotten if not inside(x[0])]
        self.unnamed = [x for x in self.unnamed if not inside(x[0])]
        self.says = [x for x in self.says if not taken(x)]
        self.asks = [x for x in self.asks if not taken(x)]
        self.directs = [x for x in self.directs if not taken(x)]
        if not self.says:
            self.typed_at = None                          # nothing typed waits: no `late` for it
        self.reacts = []
        if self.deep is not None:
            self.deep.lines = [x for x in self.deep.lines if not inside(x[0])]
            self.deep.shown = []
        self.reset("strike")

    @contextlib.contextmanager
    def _marked(self) -> Iterator[None]:
        """(d3) The request of this task, from its start to its reply: the spans struck so far, noted for `_call`."""
        token = _STRIKES_AT.set(len(self.struck))
        try:
            yield
        finally:
            _STRIKES_AT.reset(token)

    def _struck_since(self) -> bool:
        """(d3) Whether a span was struck since the request of this task began (False outside one, and always with
        nothing struck: FAMILIAR_STRIKE off)."""
        at = _STRIKES_AT.get()
        return at is not None and len(self.struck) > at

    def _unstruck(self, reply: engines.Reply) -> engines.Reply:
        """(d3) The reply of a request a span was struck under, as the server holds one (`Live.struck_reply`): it
        shows nothing and keeps nothing its models wrote (held `struck`); its calls' numbers and spend stay, without
        their web searches. Any other reply is returned as it is."""
        if not self._struck_since():
            return reply

        def bare(row: dict | None) -> dict | None:
            return None if row is None else fstrike.no_queries(row)
        log("reply_struck", key=reply.key, calls=len(reply.rows))
        return replace(reply, card=None, proposal=None, held=STRUCK, notice=None, unshown=(), typed=(), safety=None,
                       decision={**reply.decision, "text": None, "safety": None} if reply.decision else None,
                       request=bare(reply.request), steps=tuple(fstrike.no_queries(r) for r in reply.steps),
                       compose=bare(reply.compose), again=bare(reply.again), checked=bare(reply.checked))

    def unname(self, lines: list[tuple[float, str, str]]) -> None:
        """(w13) Lines held under a speaker's name that the Chatham House rule turned out to cover (a span that
        reaches back to its talk's start, known only after they were heard), each as (audio start, the line as held,
        its words alone); a note about a voice comes with no words and goes whole. From here on they are held without
        the name, so no later request names anyone in them. Lines not yet sent are rewritten. Where one already
        stands in the conversation, the model's own replies and thinking after it may say the name too, so the
        conversation is dropped whole and the next request opens a fresh one. A card it wrote may say the name as
        well, so his reactions not yet sent no longer quote their card. A request under way finishes (it cannot be
        unmade): its further calls go out with the lines unnamed, nothing of it joins the conversation, and one that
        fails requeues its lines without the names and its reactions without their quotes. (w18) A deeper look's card
        told to the room (`<also_shown>`) is a card too: one not yet sent goes, and one the conversation already holds
        drops the conversation, since the line it was written from may stand in no turn of it."""
        told = [(float(t), str(was).strip(), str(now)) for t, was, now in lines
                if str(was).strip() and math.isfinite(float(t))]
        if not told:
            return
        if self.deep is not None:                         # (w18) the deeper look holds them without the name too
            self.deep.unname(told)
        self.unnamed = (self.unnamed + told)[-UNNAMED_KEPT:]
        # a line his words to the app had claimed under its name stays claimed as its words alone
        self.forgotten = (self.forgotten + [(t, now.strip()) for t, was, now in told
                                            if now.strip() and _claimed((t, was), self.forgotten)])[-200:]
        self.lines = _plain(self.lines, told)
        self.recent = _plain(self.recent, told)           # (d1) a safety card's check reads them unnamed too
        self.reacts = _unquoted_all(self.reacts)
        self.tainted = True                               # a request under way; the next one begins untainted
        if (any(a is not b for a, b in zip(self._cleared(self.messages), self.messages, strict=True))
                or any(_DEEP_SHOWN in json.dumps(m) for m in self.messages if m.get("role") == "user")):
            self.reset("unnamed")

    def _keep(self, messages: list[dict]) -> None:
        """What a finished request leaves as the conversation: its turn and the reply that stands, (w12) with every
        line claimed while it ran out; (w13) nothing, when speakers' names were taken back while it ran (`unname`):
        its reply may say one, and the next request goes on from the conversation as it stands."""
        if self.tainted:
            log("turn_dropped", reason="unnamed", messages=len(self.messages))
            return
        self.messages = self._cleared(messages)
        if self._carried is not None:                     # (w16) what the conversation now holds of the programme
            self.programme_version, self.clock_body = self._carried
            self._carried = None
        self.notes_carried.update(self._notes_taking)     # (w21) and of his notes
        self._notes_taking = []

    def _cleared(self, messages: list[dict]) -> list[dict]:
        """(w12) The conversation with every line claimed so far written as `FORGOTTEN`, (w13) after every line that
        lost its speaker's name is written without it (so a line claimed under either form goes)."""
        if self.unnamed:
            plain = {f"[{fcanon.clock(t)}] {was}": f"[{fcanon.clock(t)}] {now.strip()}" if now.strip() else None
                     for t, was, now in self.unnamed}
            messages = [_forgetting(m, plain) for m in messages]
        if not self.forgotten:
            return messages
        shown = {f"[{fcanon.clock(t)}] {x}": f"[{fcanon.clock(t)}] {FORGOTTEN}" for t, x in self.forgotten}
        return [_forgetting(m, shown) for m in messages]

    # triggers
    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def due(self, now: float) -> str | None:
        if self.busy:
            return None
        if self.says:                                     # (w8) a typed line never waits out a failure before it
            return "say"
        if now < self.retry_at:
            return None
        if self.speech >= self.rules.interval:
            return "interval"
        if (self.speech >= self.rules.min_speech_for_pause and self.last_voice is not None
                and now - self.last_voice >= self.rules.pause_gap):
            return "pause"
        return None

    def poll(self, now: float) -> asyncio.Task | None:
        """Start a request if one is due (its `Started` goes in the outbox at once); returns its task. (w8) A typed
        line still waiting for the request ahead of it at its deadline ends there, with the reason."""
        if self.asks and (self.help_task is None or self.help_task.done()):   # (w12) never behind the room's
            self.started += 1
            self.outbox.append(engines.Started(self.started, HELP))
            self.help_task = asyncio.ensure_future(self._help(self.asks.pop(0), self.started))
        while self.directs:                               # (w16) at once, never behind any other request
            d = self.directs.pop(0)
            self.started += 1
            self.outbox.append(engines.Started(self.started, DIRECT))
            prev = self.last_direct.get(d.agent)
            again = prev[0] if prev is not None and fwake.restates(d, prev[1]) else None
            if again is not None:                         # said again: its answer takes the earlier one's place
                self.superseded.add(again)
            self.last_direct[d.agent] = (self.started, d)
            task = asyncio.ensure_future(self._direct(d, self.started, again))
            self.direct_tasks.add(task)
            task.add_done_callback(self.direct_tasks.discard)
        self._poll_deep(now)                              # (w18) beside the room's requests, never behind them
        if self.says and self.typed_at is None:
            self.typed_at = time.monotonic()
        if self.busy and self.typed_at is not None and time.monotonic() - self.typed_at > self.rules.answer_within:
            typed, self.says, self.typed_at = tuple(self.says), [], None
            self.started += 1
            self.outbox += [engines.Started(self.started, "say"),
                            engines.Reply(None, key=self.started, error="late", typed=typed, reason="late")]
            log("typed_unanswered", reason="late", waiting=True)
            return None
        trigger = self.due(now)
        if trigger is None:
            return None
        self.started += 1
        self.outbox.append(engines.Started(self.started, trigger))
        self.task = asyncio.ensure_future(self._request(trigger, now, self.started))
        return self.task

    def take(self) -> list[engines.Reply | engines.Started]:
        out, self.outbox = self.outbox, []
        return out

    async def drain(self) -> list[engines.Reply | engines.Started]:
        for task in (self.task, self.help_task, self.deep_task, *list(self.direct_tasks)):
            if task is not None:
                await task
        while pending := [t for t in self.direct_tasks if not t.done()]:   # (w16) a quick call trailing its answer
            await asyncio.wait(pending)
        return self.take()

    # one request
    def _note(self, now: float) -> str:
        last = "none yet" if self.last_card is None else fcanon.clock(self.last_card)
        note = f"[now {fcanon.clock(self._clock(now))}; your last card: {last}]"
        cards = fcanon.CARDS_NOTE.get(self.cards_pref)    # (w18) his `cards`; nothing for `normal`
        note = f"{note}\n{cards}" if cards else note
        # (w19) the talk angle: in talk mode, insight, adjacent ideas, counterpoints and questions over background;
        # after it, while a talk-mode note stands in the kept conversation, that the talk is over
        if fangle.applies(self.mode):                     # (w20) with his mix, when set
            return f"{note}\n{fangle.listener_note(self.mix)}"
        return f"{note}\n{fangle.LISTENER_EXIT}" if fangle.ended(self.mode, self.messages) else note

    def _programme(self) -> tuple[fprogramme.Programme, list]:
        """(w16) The programme now and, in a personal session, his picks; none with FAMILIAR_PROGRAMME off. Both
        read files: never on the loop."""
        return fprogramme.for_request(self.realm == "personal")

    async def _turn(self, lines: list, says: list, reacts: list, now: float) -> str:
        """One request's user turn. The first of a conversation opens with the frame, (w16) the conference's
        programme in it, where the cache keeps it for every later request; a later turn opens with the programme
        again only when a file changed it. With a programme, every turn ends with the time, and with what follows
        from it (what is on now and next, his picks) when that differs from what the conversation last carried."""
        block, time_line, body = "", "", ""
        try:
            programme, picks = await asyncio.to_thread(self._programme)
            if programme:
                block = programme.text(event=fprogramme.event())
                time_line, body = programme.clock(self.wall(), picks, room=self.room_session)
        except Exception as exc:                          # a programme that fails costs itself, never the request
            log("programme_error", error=repr(exc))
            block, time_line, body = "", "", ""
        fresh = not self.messages                         # read after the wait: a reset meanwhile makes this the first
        version = fprogramme.text_version(block) if block else None   # the text's, so a changed page re-sends nothing
        changed = not fresh and bool(block) and version != self.programme_version
        if fresh:
            frame = fcanon.listening_frame(self.realm, self.canon_name, self.agent,
                                           "\n\n".join(x for x in (self.room_text, block) if x))
        else:
            frame = f"{fcanon.PROGRAMME_AGAIN}\n{block}" if changed else ""
        clock, self._carried = "", None
        if block:
            again = fresh or changed or body != self.clock_body
            clock = f"{fprogramme.CLOCK_HEAD} {time_line}" + (f" {body}" if again and body else "")
            self._carried = (version, body)
        notes = await self._notes(" ".join([_line_text(x) for x in lines] + [str(getattr(x, "text", x)) for x in says]),
                                  () if fresh else self.notes_carried)
        note = "\n\n".join(x for x in (self._note(now), clock, notes) if x)
        return fcanon.user_turn(lines, says, note, frame, reacts)

    async def _notes(self, text: str, carried: Iterable[str]) -> str:
        """(w21) The block of his notes on people here (the server's `notes_for`): the people named in `text`, named
        lately, met today or on the roster, each note not yet `carried`. "" when there is none, or it cannot be read."""
        self._notes_taking = []
        if self.notes_for is None:
            return ""
        if self.research is not None and self.research.search:
            return ""                                     # (w21 repair) never in a conversation that carries web search
        try:
            block, self._notes_taking = await self.notes_for(text, carried)
        except Exception as exc:                          # notes that cannot be read cost themselves, never the request
            log("notes_error", error=repr(exc))
            return ""
        return block

    async def _request(self, trigger: str, now: float, key: int) -> None:
        """One request, from its trigger to its `Reply`: every request that started ends with one, whatever fails.
        (d3) A span struck while it runs: no further call, and its reply held (`_unstruck`)."""
        with self._marked():
            taken = (self.lines, self.says, self.reacts, self.speech)
            self.lines, self.says, self.reacts, self.speech = [], [], [], 0.0
            self.tainted = False
            typed, begun = tuple(taken[1]), time.monotonic()
            asked, self.typed_at = self.typed_at, None
            until = (begun if asked is None else asked) + self.rules.answer_within if typed \
                else begun + self.rules.decide_within
            try:
                reply = await self._ask(trigger, now, key, taken, until)
            except Exception as exc:                      # never a request without its end
                self._requeue(_settled(taken), now, retry=True)
                log("request_error", trigger=trigger, error=repr(exc))
                reply = engines.Reply(None, key=key, error=f"error: {type(exc).__name__}", typed=typed,
                                      reason="error",
                                      unshown=(unshown("decide", self.backend, "error", error=type(exc).__name__),))
            reply = self._unstruck(reply)
        self.tainted = False
        self.outbox.append(reply)

    def _requeue(self, taken: tuple[list, list, list, float], now: float, *, retry: bool) -> None:
        """What a failed request carried goes into the next one, ahead of what was heard since; (w6) at most
        `REQUEUE_CAP` of each, the newest kept, so a run of failures never grows the next request without bound."""
        lines, says, reacts, speech = taken
        lines = [x for x in _plain(lines, self.unnamed)                    # (w13) unnamed while it was under way
                 if not _claimed(x, self.forgotten)                        # (w12) claimed while it was under way
                 and not _in_spans(x[0], self.struck)]                     # (d3) struck while it was under way
        if self.tainted:                                                   # (w13) a card it reacts to may say a name
            reacts = _unquoted_all(reacts)                                 # (w18) and a deeper look's card too
        says = [x for x in says if getattr(x, "id", None) not in self.struck_ids]   # (d3; Astra on 1a756d96, 2)
        self.lines = (lines + self.lines)[-REQUEUE_CAP["lines"]:]
        self.says = (says + self.says)[-REQUEUE_CAP["says"]:]
        self.reacts = (reacts + self.reacts)[-REQUEUE_CAP["reacts"]:]
        self.speech = speech + self.speech
        if retry:                                         # AI out is not a failure: retry at once after ai_in
            self.retry_at = now + self.rules.retry_after

    def _build(self, messages: list[dict], config: fcanon.ListenerConfig, step: str) -> dict:
        """One call's request. With research on, every request carries the inline tools' beta, and all but the
        composer's own (the deciding model's; w8, one that asks again) `tool_choice` none: it reads the tools in the
        conversation and never calls one."""
        if self.tainted:                                  # (w13) a name it read was taken back while it ran: the
            messages = self._cleared(messages)            # calls it still makes carry the lines without it
        if self.research is None:
            return hour_cache(fcanon.build(self.canon, messages, config))
        choice = None if step == "compose" else fresearch.NO_TOOL_CHOICE
        return hour_cache(fcanon.build(self.canon, messages, config, (fresearch.BETA,), choice))

    async def _call(self, backend: Backend, request: dict, trigger: str, step: str, within: float | None = None,
                    searches: dict | None = None) -> tuple[Answer, dict | None]:
        """One model call: its answer and its requests.jsonl row (None when nothing reached the model). (w6) With
        `within`, a backend that can bound a call (`LiveBackend`) closes it after that many seconds, (w8) and no
        backend is waited for much past them. The row's `tools` holds the web searches begun in the call (`searches`:
        those of earlier calls of the same reply, whose results may come in this one); the dossier reads it asked for
        are added once run. (d3) None is made once a span is struck under the request (`_struck_since`): reason
        `struck`, and no row."""
        if within is not None and within <= 0:
            return Answer(False, reason="late"), None
        if self._struck_since():                          # (d3) what it built may carry the struck span: never sent
            log("call_struck", trigger=trigger, step=step)
            return Answer(False, reason=STRUCK), None
        at, t0 = now_local(), time.monotonic()
        if within is not None:                            # the call is closed at `within`; never wait much past it
            args = (request, within) if isinstance(backend, LiveBackend) else (request,)
            work = asyncio.ensure_future(asyncio.to_thread(backend.call, *args))
            work.add_done_callback(lambda t: t.cancelled() or t.exception())   # one left behind may still fail
            try:
                answer = await asyncio.wait_for(asyncio.shield(work), within + WAIT_PAST_S)
            except asyncio.TimeoutError:
                answer = Answer(False, reason="late")
        else:
            answer = await asyncio.to_thread(backend.call, request)
        latency = round(time.monotonic() - t0, 2)
        self.requests += 1
        usage = answer.usage or {}
        usd = est_usd(backend.model, usage, priced_usage(request, usage))
        self.usd += usd
        counts = {k: int(usage.get(k) or 0) for k in USAGE_KEYS}
        if not answer.ok and not any(counts.values()):
            return answer, None                            # nothing reached the model: no request, so no spend row
        row = {"at": at, "model": backend.model, "trigger": trigger, "step": step, **counts,
               "usd": round(usd, 6), "latency_s": latency, "ok": answer.ok, "system_sha256": self.system_sha256,
               "tools": fresearch.searches(answer.content, searches) if answer.ok else []}
        if usage.get("web_search_requests"):
            row["web_search_requests"] = int(usage["web_search_requests"])
        return answer, row

    async def _compose(self, messages: list[dict], trigger: str, begun: float, until: float | None = None, *,
                       step: str = "compose") -> tuple[Answer, list[dict], list[dict]]:
        """The composer's reply to `messages`, its research included (w6): a dossier read is run here and the composer
        asked again with the result; a paused web search is resumed. At most `fresearch.MAX_STEPS` calls, none begun
        with less than `fresearch.MIN_CALL_S` before the deadline, and one still running at the deadline is closed.
        (w8) `until` bounds it too, research or not. Returns the last answer (not ok, reason `late` or `steps`, when
        it stopped at a bound before replying), a row per call, and its turns so far (its replies and the dossier
        results), for the caller to keep or not. (w13) `step`: the step its rows are written under."""
        assert self.composer is not None and self.compose_config is not None
        composer, compose_config = self.composer, self.compose_config   # (w20) one reply, one writer, his switch or no
        turns: list[dict] = []
        rows: list[dict] = []
        searches: dict = {}
        research = self.research
        deadline = begun + research.deadline if research is not None else None
        if until is not None:
            deadline = until if deadline is None else min(deadline, until)
        for _ in range(fresearch.MAX_STEPS if research is not None else 1):
            within = None if deadline is None else deadline - time.monotonic()
            if within is not None and within < fresearch.MIN_CALL_S:
                return Answer(False, reason="late"), rows, turns
            request = self._build(messages + turns, compose_config, "compose")
            answer, row = await self._call(composer, request, trigger, step, within, searches)
            if row is not None:
                rows.append(row)
            if not answer.ok:
                return answer, rows, turns
            turns.append({"role": "assistant", "content": answer.content})
            calls = fresearch.client_calls(answer.content)
            if answer.stop == "tool_use" and calls and research is not None:
                results = []
                for block in calls:
                    result, use = research.run(block)
                    results.append(result)
                    if row is not None:
                        row["tools"].append(use)
                turns.append({"role": "user", "content": results})
            elif answer.stop != "pause_turn":
                return answer, rows, turns
        return Answer(False, reason="steps"), rows, turns

    # safety cards (d1) --------------------------------------------------------------------------------------------

    def _safety_writer(self) -> tuple[Backend, fcanon.ListenerConfig] | None:
        """(d1) The deeper writer a quick safety card is put to: the composer, else the deeper look's model; never one
        of the deciding model's own (his `writer` may be `haiku`). None when there is neither."""
        for backend, config in ((self.composer, self.compose_config), (self.deep_backend, self.deep_config)):
            if backend is not None and config is not None and backend.model != self.backend.model:
                return backend, config
        return None

    def _safety_mark(self, when: float, how: str) -> None:
        """(d1) A safety card was held or shown now: the 20 minutes start again, and what is heard after it is new."""
        self.safety_last = (when, self.recent[-1][0] if self.recent else -1.0, how)

    def _safety_held(self, shows: tuple[str, str], reply: str, model: str, step: str, when: float, info: dict,
                     row: dict | None = None, more: tuple[dict, ...] = ()) -> fsafety.Screened:
        if info.get("why") != "quiet":                    # (train 59) a quiet hold never starts the 20 minutes again
            self._safety_mark(when, "held back")
        log("safety", **{k: v for k, v in info.items() if k != "said"}, verdict="hold", kind=shows[0])
        return fsafety.Screened(None, fsafety.HELD, row, {**info, "verdict": "hold"},
                                (unshown_by(step, model, fsafety.HELD, reply or shows[1]), *more))

    async def _screen(self, shows: tuple[str, str], reply: str, *, model: str, step: str, trigger: str, now: float,
                      until: float | None = None) -> fsafety.Screened:
        """(d1) A card of the room's about to show, as `familiar.safety` says: one that is no safety card shows as it
        is. A safety card written by the quick model (`model` the deciding model's) shows only on the deeper writer's
        yes, asked in a request of its own (the canon verbatim as the system prompt; one user turn: the card, the last
        ten minutes of transcript, the rule), in the writer's words when it gives them; one a deeper model wrote shows.
        (train 59) When the writer finds it no safety card at all, it shows as it is and starts no quiet.
        Within 20 minutes of the last safety card held or shown, a quick one is still put to the writer, told what
        came before (a real emergency after a false alarm is never held unchecked); a deeper model's shows only when
        the transcript since holds a new clear statement of present danger, else it is held at once (`quiet`), and
        that hold never starts the 20 minutes again. `reply`: the model's reply the card was read from; `step`: the
        step of its call, for its unshown record; `until` (time.monotonic()) bounds the check with the request. Off the
        record nothing is asked: the server ticks no listener, and a check under way ends `off_record` (held as any
        reply then)."""
        flag = fsafety.flagged(shows[1], reply)
        if flag is None:
            return fsafety.Screened(shows)
        when = self._clock(now)
        info: dict = {"flag": flag, "by": model}
        before = None
        last = self.safety_last
        if last is not None and when - last[0] < fsafety.QUIET_S:
            before = (last[1], last[2])
            if fsafety.danger_now([x for t, x in self.recent if t > last[1]]):
                info["new"] = True
            elif model != self.backend.model:             # a deeper model's, with no writer above it to ask
                return self._safety_held(shows, reply, model, step, when, {**info, "why": "quiet"})
        if model != self.backend.model:                   # a deeper model wrote it: it shows
            self._safety_mark(when, "shown")
            log("safety", **info, verdict="show", why="deeper", kind=shows[0])
            return fsafety.Screened(shows, safety={**info, "verdict": "show", "why": "deeper"})
        made = self._safety_writer()
        if made is None:
            return self._safety_held(shows, reply, model, step, when, {**info, "why": "no_writer"})
        backend, config = made
        info["asked"] = backend.model
        turn = fsafety.turn(shows[0], shows[1], fsafety.window(self.recent), before)
        request = hour_cache(fcanon.build(self.canon, [{"role": "user", "content": turn}], config))
        within = fsafety.WITHIN_S if until is None else min(fsafety.WITHIN_S, until - time.monotonic())
        answer, row = await self._call(backend, request, trigger, fsafety.STEP, within)
        if answer.reason == STRUCK:                       # (d3) never asked: held with its request, no quiet begun
            log("safety", **info, verdict="hold", why=STRUCK, kind=shows[0])
            return fsafety.Screened(None, STRUCK, row, {**info, "verdict": "hold", "why": STRUCK})
        if not answer.ok:
            why = failure(answer)
            miss = failed(fsafety.STEP, backend, answer)
            if why == "off_record":                       # he went off the record under it: held as any reply then
                log("safety", **info, verdict="hold", why=why, kind=shows[0])
                return fsafety.Screened(None, "off_record", row, {**info, "verdict": "hold", "why": why},
                                        (unshown_by(step, model, "off_record", reply or shows[1]), miss))
            return self._safety_held(shows, reply, model, step, when, {**info, "why": why}, row, (miss,))
        text = reply_text(answer, typed=True)
        said = fsafety.read(text)
        why_said = {"said": said.why} if said is not None and said.why else {}
        if said is not None and not said.card:
            # (train 59) no safety card at all (safety or health as a subject): it shows as it is, and starts no quiet
            log("safety", **info, verdict="show", why="not_safety", kind=shows[0])
            return fsafety.Screened(shows, row=row, safety={**info, "verdict": "show", "why": "not_safety", **why_said})
        if said is None or not said.show:
            info = {**info, "why": "unreadable" if said is None else "writer_no", **why_said}
            return self._safety_held(shows, reply, model, step, when, info, row,
                                     (unshown_by(fsafety.STEP, backend.model, fsafety.HELD, text),))
        self._safety_mark(when, "shown")
        log("safety", **info, verdict="show", why="writer_yes", kind=shows[0], rewritten=said.text is not None)
        return fsafety.Screened((shows[0], said.text or shows[1]), row=row,
                                safety={**info, "verdict": "show", "why": "writer_yes", **why_said})

    async def _ask(self, trigger: str, now: float, key: int, taken: tuple[list, list, list, float],
                   until: float) -> engines.Reply:
        """The deciding model reads the new turn; when it chooses a proposal (or, with compose_for `all`, a card too),
        the composer reads the same request and its reply is what shows (it may answer NOTHING). Both read one
        append-only conversation: each assistant turn is the reply that was used, thinking included, so what is
        replayed is the same for both. (w6) A composer that used a tool is kept as its line alone. (w8) A request that
        carries a typed line goes on in `_answer`. `until` (time.monotonic()) bounds the deciding call."""
        lines, says, reacts, _ = taken
        typed = tuple(says)
        begun = time.monotonic()
        if self.messages and self.prompt_tokens > PROMPT_LIMIT:
            self.reset("size")                            # (w6) never near Haiku's 100K tier, nor a slow prompt
        content = await self._turn(lines, says, reacts, now)   # (w16) the programme and the clock in it
        carried = bool(self.messages)                     # (w13) as it is built: an unname may drop it under way
        messages = self.messages + (fcanon.first_turns(content, self.research) if not self.messages
                                    else [{"role": "user", "content": content}])
        # (w6) no tool in this reply; (w8) and, when he typed, never NOTHING
        note = [self.research.decide_note(bool(typed))] if self.research is not None else []
        request = self._build(messages + note, self.config, "decide")
        answer, row = await self._call(self.backend, request, trigger, "decide", until - time.monotonic())
        misses: list[dict] = []
        if typed and not answer.ok and failure(answer) in ("network", "error") and (answer.status or 500) >= 500:
            misses.append(failed("decide", self.backend, answer))   # (w8) he is waiting: once more (it left no row)
            answer, row = await self._call(self.backend, request, trigger, "decide", until - time.monotonic())
        latency = row["latency_s"] if row else None
        if answer.reason == STRUCK:                       # (d3) struck before it was sent: its other lines go on
            self._requeue(_settled(taken), now, retry=False)
            return engines.Reply(row, key=key, held=STRUCK)
        if not answer.ok:
            why = failure(answer)
            misses.append(failed("decide", self.backend, answer))
            ended = {"key": key, "reason": why, "unshown": tuple(misses)}
            if why == "refusal":
                log("refusal", trigger=trigger, latency_s=latency)  # the chunk is dropped, not resent forever
                return engines.Reply(row, error="refusal", typed=typed, **ended)
            if answer.status in REJECTED:                 # (w6) the same history would be refused again
                if carried:
                    if self.messages:
                        self.reset(f"rejected {answer.status}")
                    self._requeue(taken, now, retry=False)  # in a fresh conversation, at once
                    if typed:
                        self.typed_at = until - self.rules.answer_within   # (w8) still owed, on the same clock
                    return engines.Reply(row, error=answer.reason or "error", **ended)
                self.retry_at = now + self.rules.retry_after
                log("request_dropped", trigger=trigger, status=answer.status, lines=len(lines))
                return engines.Reply(row, error=answer.reason or "error", typed=typed, **ended)
            log("request_failed", trigger=trigger, reason=answer.reason, latency_s=latency)
            if why == "off_record":
                self._requeue(taken, now, retry=False)    # asked again, typed lines too, once he is back on
                return engines.Reply(row, held="off_record", **ended)
            self._requeue(_settled(taken), now, retry=True)
            return engines.Reply(row, error=answer.reason or "error", typed=typed, **ended)
        if row is not None:
            self.prompt_tokens = sum(int(row.get(k) or 0) for k in USAGE_KEYS if k != "output_tokens")
        if typed:
            return await self._answer(trigger, now, key, typed, messages, note, (answer, row), begun, until, misses)
        parsed, why = read_reply(answer.text)
        if why is not None:
            misses.append(unshown("decide", self.backend, why, answer.text))
        written = (answer.text, self.backend.model, "decide")   # (d1) the reply what shows is read from, by whom
        # (w6) A deciding reply with no text at all stopped where it would have called a tool it may not call: it wants
        # research, so the composer, which may do it, takes the request as it would a proposal.
        wants = self.research is not None and not answer.text.strip()
        speak = wants or bool(parsed and parsed[0] == SAY)
        when = self._clock(now)
        kept = note + [{"role": "assistant", "content": answer.content}]   # what the conversation keeps of the reply
        compose, steps, held, shown = None, [], None, 0 if row is not None else None
        if ((parsed or wants) and self.backend.guarded and self.last_card is not None
                and when - self.last_card < self.rules.card_gap):
            held = "card_gap"                             # cards and proposals share the spacing; no composer call
            if parsed:
                misses.append(unshown("decide", self.backend, held, answer.text))
        elif speak and not self.speaks:                   # (w6) talk mode, (w20) or his `spoken` `never`
            log("compose_skipped", trigger=trigger, reason=self.unspoken())   # the server closes it unseen anyway
        elif (self.composer is not None and self.compose_config is not None
              and (speak or (parsed and self.compose_for == "all"))):
            composed, rows, turns = await self._compose(messages, trigger, begun, until)
            compose, steps = (rows[-1], rows[:-1]) if rows else (None, [])
            late = self.research is not None and time.monotonic() - begun > self.research.deadline
            text = reply_text(composed) if composed.ok else ""
            if composed.ok and composed.stop in ("end_turn", None) and text.strip():   # None: not reported
                if parsed:                                # (w8) recorded only when the composer's shows nothing
                    misses.append(unshown("decide", self.backend, "replaced", answer.text))
                parsed, why = read_reply(text)
                written = (text, str((compose or {}).get("model") or getattr(self.composer, "model", "")), "compose")
                if why is not None or late:
                    misses.append(unshown("compose", self.composer, why or "late", composed.text))
                researched = fresearch.used_tools(turns)
                kept = ([{"role": "assistant", "content": [{"type": "text", "text": text.strip()}]}] if researched
                        else turns)               # a researched reply is kept as its line: no results ride on
                shown = 1 + len(steps)
                held = "late" if late and parsed else None
            elif composed.ok or composed.reason != "refusal":
                held = "late" if late or composed.reason == "late" else None   # else the deciding reply shows
                misses.append(failed("compose", self.composer, composed) if not composed.ok
                              else unshown("compose", self.composer, "not_json" if text.strip() else "empty", text))
                if held and parsed:
                    misses.append(unshown("decide", self.backend, held, answer.text))
            else:
                parsed, why = None, "refusal"             # the composer declined: nothing shows
                misses += [unshown("decide", self.backend, "replaced", answer.text),
                           failed("compose", self.composer, composed)]
            log("compose", trigger=trigger, wants_research=wants, ok=composed.ok, reason=composed.reason,
                stop=composed.stop, composed=parse_reply(text)[0] if parse_reply(text) else None,
                calls=len(rows), tools=[u.get("tool") for r in rows for u in r.get("tools", [])], held=held,
                latency_s=round(sum(r["latency_s"] for r in rows), 2))
        screened = fsafety.Screened(parsed)
        if held is None and parsed and (parsed[0] != SAY or self.speaks):   # (d1) a safety card, as `_screen` says
            screened = await self._screen(parsed, written[0], model=written[1], step=written[2], trigger=trigger,
                                          now=now, until=until)
            if screened.shows is None:
                held = screened.held
                misses += screened.unshown
                if held == fsafety.HELD:                  # the next request knows it was not shown, and why
                    self.reacts.append(fcanon.not_shown_line(fsafety.HELD))
            parsed = screened.shows
        card = proposal = None
        if held is None and parsed and parsed[0] == SAY:
            proposal = {"text": parsed[1]}
            self.last_card = when
        elif held is None and parsed:
            card = {"kind": parsed[0], "text": parsed[1]}
            self.last_card = when
        else:
            shown = None
        if held == "late":                                # the next request knows nobody saw it
            self.reacts.append(fcanon.not_shown_line("late"))
        self._keep(messages + kept)                      # (w12) a line claimed while it ran stays out
        log("reply", trigger=trigger, card=card["kind"] if card else None, proposal=proposal is not None,
            held=held, composed=compose is not None, latency_s=latency,
            **({"gap_s": self.rules.card_gap} if held == "card_gap" else {}))   # (w20) the gap that held it
        showed = card is not None or proposal is not None
        return engines.Reply(row, card, proposal, compose=compose, key=key, held=held, steps=tuple(steps),
                             shown=shown, reason=None if showed else held or why,
                             unshown=() if showed else tuple(misses), checked=screened.row, safety=screened.safety)

    async def _answer(self, trigger: str, now: float, key: int, typed: tuple[str, ...], messages: list[dict],
                      note: list[dict], decided: tuple[Answer, dict | None], begun: float, until: float,
                      misses: list[dict]) -> engines.Reply:
        """(w8) The rest of a request that carries a typed line, once the deciding model has replied. What shows is
        the first of these there is: the composer's reply (asked when the deciding model wants a tool, for a line to
        say aloud outside talk mode, and for every typed line with `answer_by` compose); the deciding model's; the
        reply of whichever fell short, asked once more (an over-long composed reply is, before the deciding model's
        stands in); the newest over-long reply, shortened. The card spacing never holds it, and a model that declines
        ends it. The conversation keeps a reply that was used as it came, else the line as it was shown. (w22 D1)
        Every reply is read under LONG_MAX_WORDS, whether or not he asked for length, and shows whole; one of MAX_WORDS
        words or more is an `answer` card marked `long` (`as_answer`), as is any he asked to have long
        (`canon.wants_long`)."""
        answer, row = decided
        lengthy = fcanon.wants_long(typed)                # (d1) "as long as you want", "in detail", "More?"
        limit, words = LONG_MAX_WORDS, fcanon.LONG_ANSWER_WORDS
        lookup = self.research is not None and wants_lookup(answer.text)   # it asks the composer to look it up
        read, lack = (None, None) if lookup else read_answer(answer.text, limit)   # lack: why it cannot show as it is
        usable = read if lack is None else None
        wants = lookup or (self.research is not None and not answer.text.strip())
        speak = (read is not None and read[0] == SAY and len(read[1].split()) < MAX_WORDS   # (w22 D1) a line
                 and self.speaks)                         # (w20) never with his `spoken` `never`
        said = [{"role": "assistant", "content": answer.content}] if answer.text.strip() else []
        picked: tuple[str, str] | None = None             # what shows: (kind, text)
        long = (read, "decide") if read is not None and lack else None   # the newest over-long reply, and its step
        kept: list[dict] = []
        compose, steps, again, came, reason, declined = None, [], None, "decide", lack, False
        looked = "late"                                   # (W9) why a look-up it handed over found nothing
        # who is asked once more, after which turns, and what was wrong
        backend, config, tail, fault = (self.backend, self.config, (note + said if said else []),
                                        fresearch.RESEARCH if lookup else lack)
        if lack is not None:
            misses.append(unshown("decide", self.backend, lack, answer.text))
        if self.composer is not None and self.compose_config is not None and (
                wants or speak or self.answer_by == "compose"):
            composed, rows, turns = await self._compose(messages, trigger, begun, until - FALLBACK_S)
            compose, steps = (rows[-1], rows[:-1]) if rows else (None, [])
            ended = composed.ok and composed.stop in ("end_turn", None)
            text = reply_text(composed, typed=True) if composed.ok else ""
            got, short = (read_answer(text, limit) if ended
                          else (None, "not_json" if composed.ok else failure(composed)))
            if short is None and got is not None:
                picked, came = got, "compose"
                kept = turns if parse_reply(text) == got and not fresearch.used_tools(turns) else as_line(*got)
            elif not composed.ok:
                misses.append(failed("compose", self.composer, composed))
                looked = short or looked
                declined = short == "refusal"
                if declined and usable is not None:
                    misses.append(unshown("decide", self.backend, "replaced", answer.text))
                reason = short if declined or usable is None else reason
            else:
                misses.append(unshown("compose", self.composer, short or "not_json", composed.text))
                looked = short or looked
                if got is not None:
                    long = (got, "compose")
                if ended and text.strip() and (usable is None or got is not None):
                    backend, config, tail, fault = self.composer, self.compose_config, turns, short
                reason = short if usable is None else reason
            log("compose", trigger=trigger, wants_research=wants, ok=composed.ok, reason=composed.reason,
                stop=composed.stop, composed=got[0] if got else None, calls=len(rows), held=None,
                tools=[u.get("tool") for r in rows for u in r.get("tools", [])],
                latency_s=round(sum(r["latency_s"] for r in rows), 2))
        if picked is None and not declined and (usable is None or (long is not None and long[1] == "compose")):
            left = until - time.monotonic()
            if left < MIN_AGAIN_S:
                reason = "late"
            else:
                kind = long[0][0] if long else ANSWER
                again_text = fcanon.ask_again(fault or "nothing", kind, words)
                request = self._build([*_asking(messages, tail, again_text), *note], config, "again")
                once, again = await self._call(backend, request, trigger, "again", left)
                got, reason = read_answer(once.text, limit) if once.ok else (None, failure(once))
                again_lookup = once.ok and wants_lookup(once.text)   # asked to answer, it asked to look up again
                if again_lookup:
                    got, reason = None, "unknown_kind"
                if not once.ok:
                    misses.append(failed("again", backend, once))
                    declined = reason == "refusal"
                elif reason is not None:
                    misses.append(unshown("again", backend, reason, once.text))
                if again_lookup:
                    reason = looked                       # (W9) his notice says why the look-up found nothing
                if got is not None and reason is None:
                    picked, came, kept = got, "again", as_line(*got)
                elif got is not None:
                    long = (got, "again")
        if picked is None and not declined and usable is not None:
            picked, came = usable, "decide"
            kept = note + said if parse_reply(answer.text) == usable else as_line(*usable)
        elif picked is None and not declined and long is not None:
            (kind, body), came = long                     # a cut line is read, never offered to be said aloud
            picked = (ANSWER if kind == SAY else kind, shorten(body, limit))
            kept = as_line(*picked)
        if picked is not None:
            picked = as_answer(*picked, lengthy)          # (d1) a long reply is read: never offered, never a question
        card = proposal = held = error = None
        if picked is None:
            kept = [{"role": "assistant", "content": [{"type": "text", "text": "NOTHING"}]}]
            if lookup:                                    # (W9) the hand-over, passed over too
                misses.insert(0, unshown("decide", self.backend, "replaced", answer.text))
            self.reacts.append(fcanon.not_shown_line("no_answer"))
            if reason == "off_record":
                held = reason
            elif reason in ("refusal", "late", "network", "overloaded", "error"):
                error = reason
        else:
            reason, self.last_card = None, self._clock(now)
            if picked[0] == SAY:
                proposal = {"text": picked[1]}
            else:                                         # (d1) `long`: shown whole, under LONG_MAX_WORDS
                long_one = lengthy or len(picked[1].split()) >= MAX_WORDS
                card = {"kind": picked[0], "text": picked[1], **({"long": True} if long_one else {})}
        self._keep(messages + kept)                      # (w12) a line claimed while it ran stays out
        log("answer", trigger=trigger, kind=picked[0] if picked else None, by=came if picked else None, reason=reason,
            asked_again=again is not None, latency_s=round(time.monotonic() - begun, 2), long=lengthy,
            words=len(picked[1].split()) if picked else 0)
        reply = engines.Reply(row, card, proposal, compose=compose, key=key, held=held, error=error,
                              steps=tuple(steps), again=again, typed=typed, reason=reason, unshown=tuple(misses))
        credited = {"decide": row, "compose": compose, "again": again}[came] if picked else None
        return replace(reply, shown=next((i for i, r in enumerate(reply.rows) if r is credited), None))


    async def more(self, about: dict[str, str], lines: list[tuple[float, str]]) -> engines.More:
        """(w13) More about a card Atin opened: 2 to 4 sentences from the composer (the deciding model when it is off),
        in a request of its own (the canon verbatim as the system prompt, one user turn: the card, the transcript
        lines near it, the ask), never the listener's conversation, and bounded by `answer_within`. Its row is
        trigger `more`, step `compose` (`decide` when the deciding model wrote it)."""
        composed = self.composer is not None and self.compose_config is not None
        backend, config = (self.composer, self.compose_config) if composed else (self.backend, self.config)
        try:                                              # (w16) a card may be about a talk
            block, clock = await asyncio.to_thread(fprogramme.for_turn, self.wall(), self.realm == "personal",
                                                   self.room_session)
        except Exception as exc:                          # a programme that fails costs itself, never the request
            log("programme_error", error=repr(exc))
            block, clock = "", ""
        if self.struck:                                   # (d3) its lines were read before a span was struck
            lines = [x for x in lines if not _in_spans(x[0], self.struck)]
        turn = fcanon.more_turn(about, lines, block, clock)
        request = hour_cache(fcanon.build(self.canon, [{"role": "user", "content": turn}], config))
        answer, row = await self._call(backend, request, "more", "compose" if composed else "decide",
                                       self.rules.answer_within)
        rows = (row,) if row is not None else ()
        if not answer.ok:
            log("more", ok=False, reason=answer.reason)
            return engines.More(error=failure(answer), rows=rows)
        text, why = read_more(reply_text(answer, typed=True))
        log("more", ok=True, reason=why, words=len(text.split()) if text else 0)
        return engines.More(text=text, error=why, rows=rows)

    # the deeper look (w18) --------------------------------------------------------------------------------------------

    def _poll_deep(self, now: float) -> None:
        """A look begins when one is due (`deep.State.due`, (w19) by his `deep`: never while it is off), none is under
        way, and the server holds none back (a speaker's request for no AIs waits for his answer). Off the record the
        server polls nothing. It waits out a request of the room's under way (a few seconds), and a card not yet taken
        to his phone (a tick), so the quick card of the same moment is on its list and never said twice. (w19) A
        look takes the nudge waiting, if any."""
        self.deep_now = now
        if self.deep is None or self.deep_backend is None or self.deep_config is None or self.deep_stopping:
            return
        if self.deep_pref == fdeep.DIAL_OFF and not self.highlights:   # (w22 H) a press's look comes all the same
            return
        if (self.deep_task is not None and not self.deep_task.done()) or self.busy:
            return
        if any(getattr(x, "card", None) for x in self.outbox):
            return
        if self.deep_hold is not None:
            try:
                held = self.deep_hold()
            except Exception as exc:                      # a hold it cannot read holds
                log("deep_hold_error", error=repr(exc))
                held = "error"
            if held:
                return
        while self.highlights:                            # (w22 H) a press first: no dial, gap or nudge
            look = self.highlights.pop(0)
            spent = self.deep.spent_hour(time.monotonic())
            if spent >= fhighlight.CEILING_TIMES * self.deep.s.max_usd_hour:
                log("highlight_look", outcome="held", reason="ceiling", highlight=look.id, usd_hour=round(spent, 4))
                continue
            self.started += 1
            self.deep_key, self.deep_span = self.started, look
            self.outbox.append(engines.Started(self.started, HIGHLIGHT))
            self.deep_task = asyncio.ensure_future(self._deep(HIGHLIGHT, now, self.started, span=look))
            return
        if self.deep_pref == fdeep.DIAL_OFF:
            return
        why = self.deep.due(now, self.last_voice, self.deep_pref)
        if why is None:
            return
        nudged = self.deep.take_nudge()
        self.started += 1
        self.deep_key = self.started
        self.outbox.append(engines.Started(self.started, fdeep.TRIGGER))
        self.deep_task = asyncio.ensure_future(self._deep(why, now, self.started, nudged if why == "nudge" else None))

    def stop_deep(self) -> None:
        """(w18) The session is stopping: no look begins from now, and one under way is closed (a call that streams
        ends at once; its reply is held `stopped`)."""
        self.deep_stopping = True
        close = getattr(self.deep_backend, "set_out", None)
        if close is not None:
            close(True)

    async def close_deep(self) -> None:
        """(w18) At the stop: `stop_deep`, then at most DEEP_CLOSE_S for the look under way to end (a closed stream
        ends at once, with its row). A call still connecting has no stream to close yet and would hold the stop until
        the provider answers (up to the look's deadline), for a reply that is held `stopped` anyway: it is cancelled,
        and its `Reply` is made here, held `stopped`, with no row (its thread ends on its own, and nothing of it is
        taken after)."""
        self.stop_deep()
        task = self.deep_task
        if task is None or task.done():
            return
        await asyncio.wait({task}, timeout=DEEP_CLOSE_S)
        if task.done():
            return
        task.cancel()
        self.deep_task = None
        backend = self.deep_backend
        log("deep", outcome="held", reason="stopped", abandoned=True)
        self.outbox.append(engines.Reply(None, key=self.deep_key, held="stopped",
                                         unshown=(unshown(fdeep.TRIGGER, backend, "stopped"),) if backend else ()))

    def deep_spent(self, rows: list[dict]) -> None:
        """(w18) A revived session's looks (its requests.jsonl rows of trigger `deep`): those of the last hour count
        toward the ceiling, as they did before the restart."""
        if self.deep is not None:
            self.deep.seed(rows, time.time(), time.monotonic())

    async def _deep(self, why: str, now: float, key: int, nudged: str | None = None,
                    span: fhighlight.Look | None = None) -> None:
        """One look, from its start to its `Reply`, whatever fails. (w22 H) `span`: a press of HIGHLIGHT's. (d3) A span
        struck while it runs: no further call, and its reply held (`_unstruck`)."""
        with self._marked():
            try:
                if span is not None:
                    reply = await self._ask_highlight(span, now, key)
                else:
                    reply = await self._ask_deep(why, now, key, nudged)
            except Exception as exc:                      # never a look without its end
                log("deep_error", error=repr(exc))
                reply = engines.Reply(None, key=key, error=f"error: {type(exc).__name__}", reason="error")
            reply = self._unstruck(reply)
        if span is not None and self.deep_span is span:
            self.deep_span = None
        self.outbox.append(reply)

    async def _ask_highlight(self, look: fhighlight.Look, now: float, key: int) -> engines.Reply:
        """(w22 H) A press's look: a look's request (`_ask_deep`: the canon, the cached frame, roster and programme,
        the clock, the mode, his notes, the cards shown), asked about the stretch he kept
        (`deep.State.highlight_turn`), and its card carries `highlight`, the press's id. It ignores his `deep` and
        the dial's gap; it counts toward the hour's spend. A stretch with no lines in it asks nothing. A failure gives
        nothing back to the cadence (it took none) and is not asked again: the press's row and card stand."""
        st, backend, config = self.deep, self.deep_backend, self.deep_config
        assert st is not None and backend is not None and config is not None
        cause = {"trigger": HIGHLIGHT, "highlight": look.id}
        notes = ""
        if self.notes_for is not None:
            try:
                notes, _ = await self.notes_for("", ())
            except Exception as exc:
                log("notes_error", error=repr(exc))
        try:
            block, clock_note = await asyncio.to_thread(fprogramme.for_turn, self.wall(), self.realm == "personal")
        except Exception as exc:
            log("programme_error", error=repr(exc))
            block, clock_note = "", ""
        earlier, inside = st.begin_highlight(now, look.start, look.end)
        if not inside:
            log("highlight_look", **cause, outcome="pass", reason="no_lines")
            return engines.Reply(None, key=key, reason="nothing")
        stable = fdeep.stable_text(self.room_text, block)
        volatile = st.highlight_turn(earlier, inside, look.start, look.end, mode=self.mode, clock_note=clock_note,
                                     now_wall=time.time(), notes=notes)
        request = hour_cache(fdeep.request(fcanon.build, self.canon, stable, volatile, config))
        answer, row = await self._call(backend, request, HIGHLIGHT, HIGHLIGHT, st.s.deadline)
        if row is not None:
            row["highlight"] = look.id
        usd = round(float(row["usd"]), 6) if row is not None else 0.0
        if row is None and not answer.ok:                 # no usage came back: its input, at the model's price
            usd = est_usd(backend.model, {"input_tokens": fdeep.input_estimate(request)})
        if usd:
            st.spent.append((time.monotonic(), usd))
        usd_hour = round(st.spent_hour(time.monotonic()), 4)
        latency = row["latency_s"] if row is not None else None
        if self.deep_stopping:                            # the session is ending: nobody would see it
            log("highlight_look", **cause, outcome="held", reason="stopped", usd=usd, usd_hour=usd_hour)
            return engines.Reply(row, key=key, held="stopped",
                                 unshown=(unshown(HIGHLIGHT, backend, "stopped", answer.text or ""),))
        if not answer.ok:
            reason = failure(answer)
            log("highlight_look", **cause, outcome="held" if reason == "off_record" else "error", reason=reason,
                usd=usd, usd_hour=usd_hour, latency_s=latency)
            miss = (failed(HIGHLIGHT, backend, answer),)
            if reason == "off_record":
                return engines.Reply(row, key=key, held="off_record", unshown=miss)
            return engines.Reply(row, key=key, error=answer.reason or "error", reason=reason, unshown=miss)
        text = reply_text(answer, typed=True)
        got, lack = fdeep.read(text)
        if got is None:
            log("highlight_look", **cause, outcome="pass" if lack == "nothing" else "dropped", reason=lack, usd=usd,
                usd_hour=usd_hour, latency_s=latency)
            return engines.Reply(row, key=key, reason=lack, unshown=(unshown(HIGHLIGHT, backend, lack, text),))
        facet, kind, body = got
        if len(body.split()) >= fdeep.MAX_WORDS:          # (w22 D1) a look's own limit
            body = shorten(body, fdeep.MAX_WORDS)
        # (d1) a safety card from a press's look is screened as a look's is (`_screen`)
        screened = await self._screen((kind, body), text, model=backend.model, step=HIGHLIGHT, trigger=HIGHLIGHT,
                                      now=now)
        if screened.shows is None:
            log("highlight_look", **cause, outcome="held", reason=screened.held, usd=usd, usd_hour=usd_hour,
                latency_s=latency, mode=self.mode)
            return engines.Reply(row, key=key, held=screened.held, reason=screened.held, unshown=screened.unshown,
                                 checked=screened.row, safety=screened.safety)
        kind, body = screened.shows
        log("highlight_look", **cause, outcome="card", facet=facet, words=len(body.split()), usd=usd,
            usd_hour=usd_hour, latency_s=latency, mode=self.mode)
        return engines.Reply(row, {"kind": kind, "text": body, "deep": True, "facet": facet, "highlight": look.id},
                             key=key, shown=0, checked=screened.row, safety=screened.safety)

    async def _ask_deep(self, why: str, now: float, key: int, nudged: str | None = None) -> engines.Reply:
        """The deeper model reads the window (`deep.State.begin`) in a request of its own: the canon verbatim as the
        system prompt, the frame, roster and programme as a cached block, then the clock, the mode, his `deep`, the
        cards shown with his ratings, the transcript and the ask. Its card is marked `deep` with its facet. A look
        that failed, or that he went off the record under, gives its speech back for a later look. The window and the
        cards are read after the programme, with no wait between them and the request: a claim or a Chatham House
        span taken while the programme is read is in it. A call that failed with no usage (closed, late, refused at
        the door) counts toward the hour's ceiling at an estimate of its input. (w19) Its row and log line say why it
        came (`due`: `interval`, `lull`, `floor` or `nudge`, and `nudge`: what nudged it); one he turned off (`deep`
        `off`) before or while it ran shows nothing (held `deep_off`), and no request is made if it had not begun."""
        st, backend, config = self.deep, self.deep_backend, self.deep_config
        assert st is not None and backend is not None and config is not None
        cause = {"trigger": why, **({"nudge": nudged} if nudged else {})}
        notes = ""                                        # (w21) the people named lately, met today, on the roster;
        if self.notes_for is not None:                    # read before the window, so nothing waits between them
            try:
                notes, _ = await self.notes_for("", ())
            except Exception as exc:
                log("notes_error", error=repr(exc))
        try:
            block, clock_note = await asyncio.to_thread(fprogramme.for_turn, self.wall(), self.realm == "personal",
                                                        self.room_session)
        except Exception as exc:                          # a programme that fails costs itself, never the look
            log("programme_error", error=repr(exc))
            block, clock_note = "", ""
        if self.deep_closed == key:                       # (w19) turned off while the programme was read
            log("deep", **cause, outcome="held", reason="deep_off", usd=0.0)
            return engines.Reply(None, key=key, held="deep_off", unshown=(unshown(fdeep.TRIGGER, backend, "deep_off"),))
        earlier, new, taken, before = st.begin(now)
        if not new:
            log("deep", **cause, outcome="pass", reason="no_lines")
            return engines.Reply(None, key=key, reason="nothing")
        stable = fdeep.stable_text(self.room_text, block)
        volatile = st.turn(earlier, new, mode=self.mode, dial=self.deep_pref, clock_note=clock_note,
                           now_wall=time.time(), mix=self.mix, notes=notes)
        request = hour_cache(fdeep.request(fcanon.build, self.canon, stable, volatile, config))
        answer, row = await self._call(backend, request, fdeep.TRIGGER, fdeep.TRIGGER, st.s.deadline)
        if row is not None:                               # (w19) why it came, on its requests.jsonl row
            row["due"] = why
            if nudged:
                row["nudge"] = nudged
        usd = round(float(row["usd"]), 6) if row is not None else 0.0
        usd_est = 0.0
        if row is None and not answer.ok:                 # no usage came back: its input, at the model's price
            usd_est = est_usd(backend.model, {"input_tokens": fdeep.input_estimate(request)})
        if usd or usd_est:
            st.spent.append((time.monotonic(), usd or usd_est))
        usd_hour = round(st.spent_hour(time.monotonic()), 4)
        latency = row["latency_s"] if row is not None else None
        if usd_est:
            log("deep_estimated", **cause, reason=answer.reason, usd_est=round(usd_est, 6), usd_hour=usd_hour)
        if self.deep_stopping:                            # the session is ending: nobody would see it
            log("deep", **cause, outcome="held", reason="stopped", usd=usd, usd_hour=usd_hour)
            return engines.Reply(row, key=key, held="stopped",
                                 unshown=(unshown(fdeep.TRIGGER, backend, "stopped", answer.text or ""),))
        if self.deep_closed == key:                       # (w19) he turned the deeper cards off while it ran
            log("deep", **cause, outcome="held", reason="deep_off", usd=usd, usd_hour=usd_hour)
            return engines.Reply(row, key=key, held="deep_off",
                                 unshown=(unshown(fdeep.TRIGGER, backend, "deep_off", answer.text or ""),))
        if not answer.ok:
            reason = failure(answer)
            if reason != "refusal":                       # a refused window is dropped, never asked again
                st.restore(taken, before, now, retry=reason != "off_record")
            log("deep", **cause, outcome="held" if reason == "off_record" else "error", reason=reason,
                usd=usd, usd_hour=usd_hour, latency_s=latency, dial=self.deep_pref, mode=self.mode)
            miss = (failed(fdeep.TRIGGER, backend, answer),)
            if reason == "off_record":
                return engines.Reply(row, key=key, held="off_record", unshown=miss)
            return engines.Reply(row, key=key, error=answer.reason or "error", reason=reason, unshown=miss)
        text = reply_text(answer, typed=True)
        got, lack = fdeep.read(text)
        if got is None:
            log("deep", **cause, outcome="pass" if lack == "nothing" else "dropped", reason=lack, usd=usd,
                usd_hour=usd_hour, latency_s=latency, dial=self.deep_pref, mode=self.mode)
            return engines.Reply(row, key=key, reason=lack, unshown=(unshown(fdeep.TRIGGER, backend, lack, text),))
        facet, kind, body = got
        if len(body.split()) >= fdeep.MAX_WORDS:          # (w22 D1) the look's own limit
            body = shorten(body, fdeep.MAX_WORDS)
        # (d1) within 20 minutes of a safety card held or shown, a look's safety card waits for new clear words too
        screened = await self._screen((kind, body), text, model=backend.model, step=fdeep.TRIGGER,
                                      trigger=fdeep.TRIGGER, now=now)
        if screened.shows is None:
            log("deep", **cause, outcome="held", reason=screened.held, usd=usd, usd_hour=usd_hour, latency_s=latency,
                dial=self.deep_pref, mode=self.mode)
            return engines.Reply(row, key=key, held=screened.held, reason=screened.held, unshown=screened.unshown,
                                 checked=screened.row, safety=screened.safety)
        kind, body = screened.shows
        log("deep", **cause, outcome="card", facet=facet, words=len(body.split()), usd=usd, usd_hour=usd_hour,
            latency_s=latency, dial=self.deep_pref, mode=self.mode)
        return engines.Reply(row, {"kind": kind, "text": body, "deep": True, "facet": facet}, key=key, shown=0,
                             checked=screened.row, safety=screened.safety)

    # an app question (w12) ------------------------------------------------------------------------------------------

    async def _help(self, ask: fhelp.Ask, key: int) -> None:
        """One app question, from its start to its `Reply`, whatever fails. (d3) A span struck while it runs: no
        further call (a retry), and its reply held (`_unstruck`)."""
        with self._marked():
            try:
                reply = await self._ask_help(ask, key)
            except Exception as exc:                      # never a request without its end
                log("help_error", error=repr(exc))
                reply = engines.Reply(None, key=key, error=f"error: {type(exc).__name__}", typed=(ask.question,),
                                      reason="error")
            reply = self._unstruck(reply)
        self.outbox.append(reply)

    async def _ask_help(self, ask: fhelp.Ask, key: int) -> engines.Reply:
        """(w12) The composer (Opus on the deploy; the deciding model when it is off) answers from the help text alone,
        in a one-turn conversation of its own with the canon as its system prompt, within FAMILIAR_ANSWER_DEADLINE. A
        network or server error is tried once more. NOTHING means the help does not cover it; an over-long answer is
        shortened. A call given up on going off the record is asked again once he is back."""
        backend, config = ((self.composer, self.compose_config)
                           if self.composer is not None and self.compose_config is not None
                           else (self.backend, self.config))
        until = time.monotonic() + self.rules.answer_within
        request = hour_cache(fcanon.build(
            self.canon, [{"role": "user", "content": fhelp.turn(ask.question, ask.line, ask.typed)}], config))
        rows: list[dict] = []
        misses: list[dict] = []
        answer, row = await self._call(backend, request, HELP, HELP, until - time.monotonic())
        if (not answer.ok and failure(answer) in ("network", "error") and (answer.status or 500) >= 500
                and until - time.monotonic() >= MIN_AGAIN_S):
            misses.append(failed(HELP, backend, answer))
            rows += [row] if row is not None else []
            answer, row = await self._call(backend, request, HELP, HELP, until - time.monotonic())
        rows += [row] if row is not None else []
        ended = {"key": key, "steps": tuple(rows[1:])}
        first = rows[0] if rows else None
        if not answer.ok:
            why = failure(answer)
            misses.append(failed(HELP, backend, answer))
            if why == "off_record":
                self.asks.insert(0, ask)                  # asked again, from the start, once he is back on
                return engines.Reply(first, held="off_record", unshown=tuple(misses), **ended)
            log("help_failed", reason=answer.reason)
            return engines.Reply(first, error=why, typed=(ask.question,), reason=why, unshown=tuple(misses), **ended)
        got, lack = read_answer(reply_text(answer, typed=True))
        if got is None:
            misses.append(unshown(HELP, backend, lack or "not_json", answer.text))
            log("help", kind=None, reason=lack)
            return engines.Reply(first, typed=(ask.question,), reason=lack, unshown=tuple(misses), **ended)
        text = got[1]
        if lack == "too_long":
            misses.append(unshown(HELP, backend, lack, answer.text))
            text = shorten(text)
        log("help", kind=HELP, words=len(text.split()))
        # `typed` too: should the answer be held (off the record before it came), he is told so once back
        return engines.Reply(first, {"kind": HELP, "text": text}, shown=len(rows) - 1, typed=(ask.question,),
                             unshown=tuple(misses), **ended)

    # a direct question (w16) ----------------------------------------------------------------------------------------

    def _voice(self, agent: str) -> tuple[hcanon.Canon, str, str]:
        """The canon a direct question to `agent` is answered on, verbatim (its own; the session's when that one
        cannot be read), its sha256, and whose it is."""
        if agent != self.agent and agent not in self.canons:
            try:
                canon = fcanon.load(fcanon.agent_canon_path(agent))
                self.canons[agent] = (canon, fcanon.system_sha256(canon))
            except fcanon.Refused as exc:
                log("direct_canon_off", agent=agent, error=str(exc))
        if agent in self.canons:
            return (*self.canons[agent], agent)
        return self.canon, self.system_sha256, self.agent

    def _read_direct(self, answer: Answer | None) -> tuple[tuple[str, str] | None, str | None]:
        """A direct question's reply, read as a typed line's (w8): its kind (`answer`, `question` or `say`) and text,
        (w22 D1) under LONG_MAX_WORDS, an over-long one shortened, as it shows (`as_answer`); or None and why."""
        if answer is None or not answer.ok:
            return None, None
        got, why = read_answer(reply_text(answer, typed=True), LONG_MAX_WORDS)
        if got is not None:
            got = as_answer(got[0], shorten(got[1], LONG_MAX_WORDS) if why == "too_long" else got[1])
        return got, why

    async def _direct(self, d: fwake.Direct, key: int, again: int | None = None) -> None:
        """One direct question, from its start to its last `Reply`, whatever fails. `again`: the key of the question
        it says again, whose card its first card takes the place of. (d3) A span struck while it runs: no quick card
        put up after it, no further call, and its reply held (`_unstruck`)."""
        early = [False]
        with self._marked():
            try:
                reply = await self._ask_direct(d, key, early, again)
            except Exception as exc:                      # never a request without its end
                log("direct_error", error=repr(exc))
                reply = None if early[0] else engines.Reply(None, key=key, error=f"error: {type(exc).__name__}",
                                                            typed=(d.question,), reason="error")
            if reply is not None:
                reply = self._unstruck(reply)
        if reply is not None:
            self._out(reply)

    async def _trail_direct(self, key: int, quick: asyncio.Future) -> None:
        """(K3) The quick call the writer's answer did not wait for: when it ends, its row, logged only (`replaced`,
        or how it failed), beside request `key`."""
        try:
            qa, qrow = await quick
        except Exception as exc:                          # its own failure is a log line, never the answer's
            log("direct_error", step=QUICK, error=repr(exc))
            return
        if qrow is None:
            return
        miss = failed(QUICK, self.backend, qa) if not qa.ok else unshown(QUICK, self.backend, "replaced", qa.text)
        self.outbox.append(engines.Decision({}, (qrow,), key, unshown=(miss,)))

    def _out(self, reply: engines.Reply) -> None:
        """(w16) A direct answer, out: to the outbox, and the server told (`ready`)."""
        self.outbox.append(reply)
        if self.ready is not None:
            try:
                self.ready()
            except Exception as exc:                      # the tick takes it all the same
                log("direct_ready_error", error=repr(exc))

    async def _ask_direct(self, d: fwake.Direct, key: int, early: list[bool],
                          again: int | None = None) -> engines.Reply | None:
        """(w16) A direct question, in a one-turn conversation of its own on the named agent's canon: the direct
        frame, where he is, his day (today's and tomorrow's programme), the room's last lines and his words. The
        deciding model at low effort (the quick card) and the writer (the composer, Opus on the deploy) are asked at
        once: the quick card shows the moment it is ready (`early`), and the writer's card takes its place
        (`Reply.replaces`). A line to say is never a stand-in: the writer's (else the quick one's) is offered in that
        agent's voice, or in talk mode shown as an `answer`. With no composer the deciding model alone answers, at its
        own effort. When nothing shows, a notice says why; a call given up on going off the record is asked again
        once he is back on."""
        canon, sha, agent = self._voice(d.agent)
        stable, day = await asyncio.to_thread(fwake.programme_text, fclock.now(), personal=self.realm == "personal")
        if self.struck:                                   # (d3) its lines were read before a span was struck
            d = replace(d, lines=tuple(x for x in d.lines if not _in_spans(x[0], self.struck)))
        messages = [{"role": "user", "content": fwake.turn(d, fwake.NAMES[agent], self.room_text, day, stable)}]
        until = time.monotonic() + self.rules.answer_within

        async def call(backend: Backend, config: fcanon.ListenerConfig, step: str,
                       bound: float) -> tuple[Answer, dict | None]:
            request = hour_cache(fcanon.build(canon, messages, config))
            try:
                answer, row = await self._call(backend, request, DIRECT, step, min(bound, until - time.monotonic()))
            except Exception as exc:                      # one call's failure never costs the other's card
                log("request_error", trigger=DIRECT, step=step, error=repr(exc))
                return Answer(False, reason="error"), None
            if row is not None:
                row.update(system_sha256=sha, agent=agent)
            return answer, row

        composed = self.composer is not None and self.compose_config is not None
        wb, wc = (self.composer, self.compose_config) if composed else (self.backend, self.config)
        writer = asyncio.ensure_future(call(wb, wc, WRITE, self.rules.answer_within))
        quick = (asyncio.ensure_future(call(self.backend, replace(self.config, effort=DIRECT_QUICK_EFFORT), QUICK,
                                            DIRECT_QUICK_S)) if composed else None)
        talk = not self.speaks                            # (w20) his `spoken` `never` too: no line to say

        def shown_as(got: tuple[str, str]) -> tuple[dict | None, dict | None]:
            if got[0] == SAY and not talk:
                return None, {"text": got[1], "agent": agent}
            card = {"kind": ANSWER if got[0] == SAY else got[0], "text": got[1], "agent": agent}
            if len(got[1].split()) >= MAX_WORDS:          # (w22 D1) shown whole, under LONG_MAX_WORDS
                card["long"] = True
            return card, None

        owed = (d.question,)                              # (K2) every reply that may show owes his question: held
        #                                                   off the record, the server owes its notice (once)
        if quick is not None:
            await asyncio.wait({quick, writer}, return_when=asyncio.FIRST_COMPLETED)
            if writer.done() and not quick.done():        # (K3) the writer's answer never waits for the quick one
                fa, frow = writer.result()
                f = self._read_direct(fa)[0]
                if f is not None and frow is not None and key not in self.superseded:
                    trail = asyncio.ensure_future(self._trail_direct(key, quick))
                    self.direct_tasks.add(trail)
                    trail.add_done_callback(self.direct_tasks.discard)
                    card, proposal = shown_as(f)
                    log("direct", step=WRITE, kind=f[0], latency_s=frow.get("latency_s"), quick="later")
                    return engines.Reply(frow, card, proposal, key=key, shown=0, typed=owed,
                                         replaces=again if card is not None else None)
            if quick.done() and not writer.done():
                qa, qrow = quick.result()
                q = self._read_direct(qa)[0]
                if (q is not None and q[0] != SAY and qrow is not None and key not in self.superseded
                        and not self._struck_since()):    # (d3) one written before a strike waits, to be held
                    early[0] = True                       # (said again: in the earlier answer's place)
                    self._out(engines.Reply(qrow, shown_as(q)[0], key=key, shown=0, replaces=again, typed=owed))
                    log("direct", step=QUICK, kind=q[0], latency_s=qrow.get("latency_s"))
        fa, frow = await writer
        qa, qrow = await quick if quick is not None else (None, None)
        f, fwhy = self._read_direct(fa)
        q, qwhy = self._read_direct(qa)
        misses: list[dict] = []
        for step, backend, answer, why in ((QUICK, self.backend, qa, qwhy), (WRITE, wb, fa, fwhy)):
            if answer is not None and not answer.ok:
                misses.append(failed(step, backend, answer))
            elif answer is not None and why not in (None, "too_long"):
                misses.append(unshown(step, backend, why, answer.text))
        gone = key in self.superseded                     # said again since: its answer shows nothing more
        if early[0]:                                      # the quick card is up: the writer's takes its place
            if frow is None:
                return None                               # nothing reached the writer: the quick card stands
            if gone:
                return engines.Reply(frow, key=None, replaces=key, held="superseded", unshown=tuple(misses))
            if f is None:
                log("direct", step=WRITE, kind=None, reason=fwhy or failure(fa))
                return engines.Reply(frow, key=None, replaces=key, error=None if fa.ok else failure(fa),
                                     reason=fwhy or (None if fa.ok else failure(fa)), unshown=tuple(misses),
                                     typed=owed)
            card, proposal = shown_as(f)
            log("direct", step=WRITE, kind=f[0], latency_s=frow.get("latency_s"), replaces=card is not None)
            return engines.Reply(frow, card, proposal, key=None, replaces=key if card is not None else None, shown=0,
                                 typed=owed)
        rows = [r for r in (qrow, frow) if r is not None]
        ended = {"key": key, "steps": tuple(rows[1:]), "typed": (d.question,)}
        if gone:
            log("direct", kind=None, reason="superseded")
            return engines.Reply(rows[0] if rows else None, held="superseded", unshown=tuple(misses),
                                 **{**ended, "typed": ()})
        pick = f if f is not None else q                  # the writer's when it wrote one, else the quick one
        row = frow if pick is f else qrow
        if pick is not None and row is not None:
            if pick is f and q is not None:
                misses.append(unshown(QUICK, self.backend, "replaced", qa.text if qa is not None else ""))
            card, proposal = shown_as(pick)
            log("direct", step=WRITE if pick is f else QUICK, kind=pick[0], latency_s=row.get("latency_s"))
            return engines.Reply(rows[0], card, proposal, shown=rows.index(row), unshown=tuple(misses),
                                 replaces=again if card is not None else None, **ended)
        first = rows[0] if rows else None
        if not fa.ok and (qa is None or not qa.ok):
            why = failure(fa)
            if "off_record" in (why, failure(qa) if qa is not None else None):
                self.directs.insert(0, d)                 # asked again, from the start, once he is back on
                return engines.Reply(first, held="off_record", unshown=tuple(misses),
                                     **{**ended, "typed": ()})
            log("direct_failed", reason=fa.reason)
            return engines.Reply(first, error=why, reason=why, unshown=tuple(misses), **ended)
        log("direct", kind=None, reason=fwhy or qwhy)
        return engines.Reply(first, reason=fwhy or qwhy or "nothing", unshown=tuple(misses), **ended)



def read_more(text: str) -> tuple[str | None, str | None]:
    """(w13) A reply to a `more`: its words, spaces collapsed (the text of a JSON object it wrote instead, if any);
    or None and why there are none, `empty` or `nothing`. (w22 D1) One of LONG_MAX_WORDS words or more is cut to
    whole sentences under it."""
    raw = (text or "").strip()
    obj = _object(raw) if "{" in raw else None
    body = " ".join(str(obj["text"] if obj is not None else raw).split())
    if not body:
        return None, "empty"
    if said_nothing(body):
        return None, "nothing"
    return shorten(body, LONG_MAX_WORDS), None


FORGOTTEN = "(Atin's words to the app, not the room's: left out)"
UNNAMED_KEPT = 4000                # (w13) lines remembered as unnamed: a talk's worth and more


def _line_text(line: object) -> str:
    """(w21) A transcript line's words, whatever it is held as: `(start, text)`, or text."""
    if isinstance(line, tuple) and len(line) > 1:
        return str(line[1])
    return str(line)


def _claimed(line: tuple[float, str], gone: list[tuple[float, str]]) -> bool:
    return any(abs(line[0] - t) < 0.001 and line[1].strip() == x for t, x in gone)


def _plain(lines: list[tuple[float, str]], told: list[tuple[float, str, str]]) -> list[tuple[float, str]]:
    """(w13) Lines as held, each one in `told` (audio start, as held, its words alone) held as its words alone, and
    left out when it has none (a note about a voice)."""
    out = []
    for start, text in lines:
        now = next((now for t, was, now in told if abs(start - t) < 0.001 and text.strip() == was), None)
        if now is None:
            out.append((start, text))
        elif now.strip():
            out.append((start, now))
    return out


_QUOTED = re.compile(r'^(<atin_reacted id="[^"]*"(?: kind="[^"]*")?) text="[^"]*"')


def _unquoted(line: str) -> str:
    """(w13) A reaction line (`canon.react_line`) without its quote of the card it is about."""
    return _QUOTED.sub(r"\1", line)


_DEEP_SHOWN = "<also_shown "                              # (w18) `canon.deep_shown_line`: a deeper look's card, told


def _unquoted_all(reacts: list[str]) -> list[str]:
    """(w13) Lines of reactions not yet sent, once names are taken back: each reaction without its quote; (w18) a
    deeper look's card told to the room is all quote (its text), so it goes."""
    return [_unquoted(r) for r in reacts if not r.startswith(_DEEP_SHOWN)]


def _forgetting(message: dict, shown: dict[str, str | None]) -> dict:
    """(w12) A user turn with each whole transcript line in `shown` (`[mm:ss] text`) replaced, never a part of one;
    (w13) a line that maps to nothing is left out."""
    if message.get("role") != "user":
        return message

    def out(text: str) -> str:
        return "\n".join(new for row in text.split("\n") if (new := shown.get(row, row)) is not None)

    content = message.get("content")
    if isinstance(content, str):
        new = out(content)
        return message if new == content else {**message, "content": new}
    if isinstance(content, list):
        blocks = [{**b, "text": out(b["text"])} if b.get("type") == "text" and isinstance(b.get("text"), str) else b
                  for b in content]
        return message if blocks == content else {**message, "content": blocks}
    return message


def _asking(messages: list[dict], tail: list[dict], text: str) -> list[dict]:
    """(w8) The conversation that asks once more: after the reply that fell short (`tail`), a user turn of `text`;
    with no reply to follow (it had no text), `text` joins the last user turn of that request alone (on a first
    request with research on, the tools' system message stands after it), since two user turns never stand together.
    The kept conversation is never changed."""
    at = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=None)
    if tail or at is None or any(m["role"] == "assistant" for m in messages[at:]):
        return [*messages, *tail, {"role": "user", "content": text}]
    last = copy.deepcopy(messages[at])
    blocks = last["content"] if isinstance(last["content"], list) else [{"type": "text", "text": last["content"]}]
    return [*messages[:at], {**last, "content": [*blocks, {"type": "text", "text": text}]}, *messages[at + 1:]]


def _in_spans(t: object, spans: list[tuple[float, float]]) -> bool:
    """(d3) Whether an audio time falls in one of the spans struck at his word."""
    try:
        at = float(t)                                     # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return any(start <= at < end for start, end in spans)


def _settled(taken: tuple[list, list, list, float]) -> tuple[list, list, list, float]:
    """(w8) What a failed request carried, without its typed lines: he is told they got no answer, so they are never
    asked again on their own."""
    lines, _, reacts, speech = taken
    return lines, [], reacts, speech


class SessionListener:
    """`engines.Listener` for the server: never blocks on the model. A request runs in the background; its reply
    comes back from the next call."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.out = False

    def forget(self, lines: list[tuple[float, str]]) -> None:
        """(w12) Lines his words to the app claimed after they were heard, as (audio start, text): in no later
        request."""
        self.engine.forget(lines)

    def unname(self, lines: list[tuple[float, str, str]]) -> None:
        """(w13) Lines heard under a speaker's name that a Chatham House span now covers: held without it."""
        self.engine.unname(lines)

    def strike(self, start: float, end: float, ids: Iterable[str] = ()) -> None:
        """(d3) A span struck at his word (audio seconds): in no later request, and the conversation begun anew.
        (Astra on 1a756d96, item 2) `ids`: what it took by id, his typed lines among them (`Engine.strike`)."""
        self.engine.strike(start, end, ids)

    async def heard(self, line: engines.Line, now: float) -> list[engines.Reply | engines.Started]:
        if line.get("final"):
            start, text = float(line.get("audio_start") or 0), str(line.get("text") or "")
            for told in line.get("voices") or ():         # (w13) a voice renamed, before the line that showed it
                self.engine.note(start, str(told))
            text = fspeakers.labeled(text, line.get("speaker_name"))   # (w13) who the voice was taken for
            self.engine.heard(start, float(line.get("audio_end") or 0), text, now)
        else:
            self.engine.hearing(now)
        return self._step(now)

    async def said(self, text: str, now: float) -> list[engines.Reply | engines.Started]:
        self.engine.say(text)
        return self._step(now)

    async def help(self, ask: fhelp.Ask, now: float) -> list[engines.Reply | engines.Started]:
        """(w12) An app question: started at once, beside any request of the room's."""
        self.engine.help(ask)
        return self._step(now)

    async def direct(self, d: fwake.Direct, now: float) -> list[engines.Reply | engines.Started]:
        """(w16) A direct question: started at once, beside any other request."""
        self.engine.direct(d)
        return self._step(now)

    async def react(self, target_id: str, verdict: str, via: str | None, now: float,
                    about: dict | None = None) -> list[engines.Reply | engines.Started]:
        self.engine.react(target_id, verdict, via, about)
        return self._step(now)

    def collect(self) -> list[engines.Reply | engines.Started]:
        """What ended since the last step, starting nothing (off the record)."""
        return self.engine.take()


    async def tick(self, now: float) -> list[engines.Reply | engines.Started]:
        return self._step(now)

    async def finish(self) -> list[engines.Reply | engines.Started]:
        """The session is stopping: wait for the request in flight (if any) and return its reply; (w8) lines typed
        that no request took end here, unanswered, reason `stopped`. (w18) No look begins now, and one under way is
        closed at once (the stop never waits for it, not even for one still connecting), held `stopped`."""
        await self.engine.close_deep()
        out = await self.engine.drain()
        for ask in self.engine.asks:                      # (w12) app questions no request took: told why, as typed
            self.engine.started += 1
            out += [engines.Started(self.engine.started, HELP),
                    engines.Reply(None, key=self.engine.started, held="stopped", typed=(ask.question,),
                                  reason="stopped")]
        self.engine.asks = []
        for d in self.engine.directs:                     # (w16) direct questions no request took: told why
            self.engine.started += 1
            out += [engines.Started(self.engine.started, DIRECT),
                    engines.Reply(None, key=self.engine.started, held="stopped", typed=(d.question,),
                                  reason="stopped")]
        self.engine.directs = []
        if self.engine.says:
            typed, self.engine.says = tuple(self.engine.says), []
            self.engine.started += 1
            out += [engines.Started(self.engine.started, "say"),
                    engines.Reply(None, key=self.engine.started, held="stopped", typed=typed,
                                  reason="stopped")]
        return out

    def set_mode(self, mode: str | None) -> None:
        self.engine.set_mode(mode)

    def set_cards(self, cards: str) -> str:
        """(w18) His `cards` (the phone's `prefs`): returns what is in force."""
        return self.engine.set_cards(cards)

    def set_deep(self, dial: str) -> str:
        """(w19) His `deep` (the phone's `prefs`), the deeper look's dial: returns what is in force."""
        return self.engine.set_deep(dial)

    # (w20) the Mixer's four (the phone's `prefs`): each returns what is in force
    def set_spacing(self, seconds: int) -> int | None:
        return self.engine.set_spacing(seconds)

    def set_writer(self, name: str) -> str | None:
        return self.engine.set_writer(name)

    def set_angle(self, mix: dict[str, int]) -> dict[str, int] | None:
        return self.engine.set_angle(mix)

    def set_spoken(self, spoken: str) -> str:
        return self.engine.set_spoken(spoken)

    def deep_nudge(self, reason: str) -> None:
        """(w19) The quick tier signalled a moment: with FAMILIAR_DEEP_TRIGGER on, the deeper look comes soon."""
        self.engine.deep_nudge(reason)

    async def highlight(self, look: fhighlight.Look, now: float) -> list[engines.Reply | engines.Started]:
        """(w22 H) A press of HIGHLIGHT, after the lines of its stretch: the deeper look writes about it at once."""
        self.engine.highlight(look)
        return self._step(now)

    def card_shown(self, msg: dict, told: bool = True, quoted: bool = True) -> None:
        """(w18) A card reached his phone: the deeper look keeps it in mind (none when `quoted` is false)."""
        self.engine.card_shown(msg, told, quoted)

    def stop_deep(self) -> None:
        """(w18) The session's stop has begun: no look begins, and one under way is closed."""
        self.engine.stop_deep()

    def deep_spent(self, rows: list[dict]) -> None:
        """(w18) A revived session's looks of the last hour count toward the ceiling."""
        self.engine.deep_spent(rows)

    async def more(self, about: dict[str, str], lines: list[tuple[float, str]]) -> engines.More:
        """(w13) Beside the requests, never queued behind them."""
        return await self.engine.more(about, lines)

    def not_shown(self, reason: str) -> None:
        self.engine.not_shown(reason)

    def set_out(self, out: bool) -> None:
        if out != self.out:                               # (w8) a mode switch never restarts a typed line's clock
            self.engine.restart_clock()
            self.out = out
        # (w18) a look too; (w20, Astra 1) and every composer of the session, not only his `writer` now: one a writer
        # switch replaced may still hold a call (an app answer's, a typed line's) that would try again off the record
        composers = getattr(self.engine, "composers", None)   # an engine of a test's own may keep none
        told = (self.engine.backend, self.engine.composer, *(composers if isinstance(composers, list) else ()),
                self.engine.deep_backend)
        for backend in {id(b): b for b in told if b is not None}.values():
            setter = getattr(backend, "set_out", None)
            if setter is not None:
                setter(out)

    def _step(self, now: float) -> list[engines.Reply | engines.Started]:
        self.engine.poll(now)
        return self.engine.take()


def make_engine(realm: str, canon_name: str, agent: str, backend: Backend, composer: Backend | None = None,
                compose_config: fcanon.ListenerConfig | None = None, compose_for: str | None = None,
                research: fresearch.Research | None = None, people: fpeople.People | None = None,
                cls: type[Engine] = Engine) -> Engine:
    """Refuses (`canon.Refused`) a bad realm, a canon other than private, an unknown agent, or a missing or malformed
    canon. The canon is the agent's own, for the composer too. (w6) The frame names FAMILIAR_EVENT and `people`.
    (w13) `cls`: the engine to build (`gate.GatedEngine` when Jev is on; Jev is not included in this
    release, so it is always this one)."""
    canon = fcanon.load(fcanon.resolve_canon(realm, canon_name, agent))
    return cls(canon=canon, realm=realm, canon_name=canon_name, agent=agent, config=fcanon.listener_config(),
               backend=backend, composer=composer, compose_config=compose_config,
               compose_for=compose_for or fcanon.compose_for(), research=research,
               room_text=fcanon.room(people, fcanon.event(), fledger.frame_note()),
               answer_by=fcanon.answer_by(),
               rules=Rules(answer_within=fcanon.answer_within()))


def _client():
    """The SDK client with its own retries off: Hearth owns the retries, and they stop while AI is out."""
    return hclient.make_client(load_key()).with_options(max_retries=0)


def live_backends(config: fcanon.ListenerConfig) -> tuple[LiveBackend, LiveBackend | None,
                                                           fcanon.ListenerConfig | None]:
    """The deciding backend, and the composer with its config (None when FAMILIAR_COMPOSE_MODEL turns it off)."""
    compose = fcanon.compose_config(config)
    client = _client()
    composer = LiveBackend(client, compose.model, retry=False) if compose else None   # fails fast on an overload
    return LiveBackend(client, config.model), composer, compose


def writer_backends(backend: LiveBackend, composer: Backend | None, compose: fcanon.ListenerConfig | None,
                    config: fcanon.ListenerConfig) -> Callable[[str], tuple[Backend, fcanon.ListenerConfig]]:
    """(w20) His `writer` (the phone's `prefs`): the composer of `opus` (Claude Opus 5.5 at FAMILIAR_COMPOSE_EFFORT) or
    `haiku` (Claude Haiku 5.5 at the deciding model's effort, `config`'s), each made once, on the deciding backend's
    client and failing fast on an overload as the composer does; the composer made from FAMILIAR_COMPOSE_MODEL when it
    is that model already. Every call row names its model, so `est_usd` prices it as that model."""
    made: dict[str, tuple[Backend, fcanon.ListenerConfig]] = {}

    def make(name: str) -> tuple[Backend, fcanon.ListenerConfig]:
        if name not in made:
            model = fmixer.MODELS[name]
            if composer is not None and compose is not None and compose.model == model:
                made[name] = (composer, compose)
            else:
                effort = fcanon.compose_effort() if name == "opus" else config.effort
                made[name] = (LiveBackend(backend.client, model, retry=False),
                              fcanon.ListenerConfig(model=model, effort=effort,
                                                    max_output_tokens=config.max_output_tokens))
        return made[name]
    return make


def make_listener(info: engines.SessionInfo) -> SessionListener:
    """The live listener for one server session (`--listener live`), with the composer's research (w6). (w13) With
    FAMILIAR_JEV on and its key found, the gated listener (`familiar.gate`); else this one, unchanged. Jev's client is
    not included in this release, so it is always this one."""
    config = fcanon.listener_config()
    backend, composer, compose = live_backends(config)
    try:
        research = fcanon.research_config(config) if composer is not None else None
    except ValueError as exc:                             # (w6) e.g. the dossier folder went away after `serve` began
        log("research_off", session=info.session_id, error=str(exc))
        research = None
    try:
        people = fpeople.from_env()                       # (w6) the roster in the frame
    except ValueError as exc:                             # the server shows no one either (`load_people`)
        log("roster_off", session=info.session_id, error=str(exc))
        people = None
    client = fjev.make()
    if client is not None:
        from familiar import gate  # (w13) loaded only when Jev is on
        listener: SessionListener = gate.make(info, client, backend, composer, compose, research, people)
    else:
        listener = SessionListener(make_engine(info.realm, info.canon, info.agent, backend, composer, compose,
                                               research=research, people=people))
    attach_deep(listener.engine, backend, info.session_id)
    listener.engine.writers = writer_backends(backend, composer, compose, config)   # (w20) his `writer`
    return listener


def attach_deep(engine: Engine, backend, session_id: str = "") -> bool:
    """(w18) With FAMILIAR_DEEP on, the deeper look beside the session's listener, on its own backend through the
    deciding backend's client (FAMILIAR_DEEP_MODEL at FAMILIAR_DEEP_EFFORT); a setting that cannot be read, or a
    backend with no client, leaves it off (logged). The deciding model's shadow (Jev) never gets one."""
    try:
        if not fdeep.on():
            return False
        s = fdeep.settings()
    except ValueError as exc:
        log("deep_off", session=session_id, error=str(exc))
        return False
    client = getattr(backend, "client", None)
    if client is None:
        log("deep_off", session=session_id, error="the listener's backend has no client")
        return False
    engine.attach_deep(fdeep.State(s), DeepBackend(client, s.model),
                       fcanon.ListenerConfig(model=s.model, effort=s.effort, max_output_tokens=s.max_output_tokens))
    log("deep_on", session=session_id, model=s.model, effort=s.effort, every_s=s.every, lull_s=s.lull,
        lull_min_s=s.lull_min, gap_s=s.gap, window_s=s.window, deadline_s=s.deadline, max_usd_hour=s.max_usd_hour,
        trigger=s.trigger)
    return True


# --- `familiar listen` ----------------------------------------------------------------------------------------

class Folder:
    """The session files of PROTOCOL.md for `familiar listen` (no audio)."""

    def __init__(self, out: Path, agent: str = "gregorovich", proposal_ttl: float = PROPOSAL_TTL,
                 people: fpeople.People | None = None, mode: str = "talk"):
        self.out = out
        self.agent, self.proposal_ttl, self.people, self.mode = agent, proposal_ttl, people, mode
        self.open: dict[str, dt.datetime] = {}               # proposal id -> expires_at, until it closes
        self.recall = fpeople.Recall()                       # on the simulated clock: session seconds
        out.mkdir(parents=True, exist_ok=True)
        self.n = 0
        self.r = 0                                            # listener requests ended: `listener_id` r<n>
        self.cards = 0
        self.proposals = 0
        self.rows: list[dict] = []
        for name in ("transcript.jsonl", "cards.jsonl", "proposals.jsonl", "events.jsonl", "requests.jsonl",
                     UNSHOWN):
            (out / name).write_text("")

    def _append(self, name: str, obj: dict) -> None:
        with open(self.out / name, "a") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _id(self) -> str:
        self.n += 1
        return f"m{self.n}"

    def _close(self, proposal_id: str, reason: str) -> None:
        if self.open.pop(proposal_id, None) is not None:     # every proposal closes exactly once
            self.event("proposal_closed", proposal_id=proposal_id, reason=reason)

    def expire(self) -> None:
        """Close the open proposals whose time is up."""
        now = dt.datetime.now().astimezone()
        for proposal_id, expires_at in list(self.open.items()):
            if expires_at <= now:
                self._close(proposal_id, "expired")

    def finish(self) -> None:
        """The session stops: close what is still open."""
        self.expire()
        for proposal_id in list(self.open):
            self._close(proposal_id, "stopped")

    def replies(self, replies: list[engines.Reply | engines.Started]) -> None:
        self.expire()
        for r in replies:
            if isinstance(r, engines.Started):
                continue
            if r.proposal and not r.card and proposal_valid(r.proposal):
                r = replace(r, card=would_say_card(r.proposal, bool(r.typed)), proposal=None)   # (Dec 5) as the server
            self.r += 1
            card_id = None
            if r.card:
                card_id = self._id()
                self.cards += 1
                self._append("cards.jsonl", {"type": "card", "id": card_id, **r.card, "emitted_at": now_local()})
                log("card", id=card_id, kind=r.card.get("kind"), words=len(str(r.card.get("text", "")).split()))
            proposal_id = None
            if r.proposal:
                proposal_id = self._id()
                self.proposals += 1
                at = dt.datetime.now().astimezone()
                self._append("proposals.jsonl", {
                    "type": "proposal", "id": proposal_id, "agent": self.agent, "text": r.proposal["text"],
                    "emitted_at": at.isoformat(timespec="milliseconds"),
                    "expires_at": (at + dt.timedelta(seconds=self.proposal_ttl)).isoformat(timespec="milliseconds")})
                log("proposal", id=proposal_id, words=len(str(r.proposal["text"]).split()))
                self.open[proposal_id] = at + dt.timedelta(seconds=self.proposal_ttl)
                if self.mode == "talk":                     # talk mode never offers a line: closed at once
                    self._close(proposal_id, "talk_mode")
            rows = [{**row, "listener_id": f"r{self.r}", "card_id": None, "proposal_id": None} for row in r.rows]
            shown = (rows[r.shown] if r.shown is not None and 0 <= r.shown < len(rows)
                     else next((row for row in reversed(rows) if row.get("ok", True)), None))
            if shown is not None:                           # the reply of the last call that answered is what showed
                shown["card_id"], shown["proposal_id"] = card_id, proposal_id
            for row in rows:
                self.rows.append(row)
                self._append("requests.jsonl", row)
            for miss in r.unshown:
                self._append(UNSHOWN, {"at": now_local(), "listener_id": f"r{self.r}",
                                       "trigger": rows[0].get("trigger") if rows else None, **miss})

    def transcript(self, start: float, end: float, text: str) -> None:
        self._append("transcript.jsonl", {"type": "transcript", "id": self._id(), "text": text,
                                          "audio_start": start, "audio_end": end, "final": True,
                                          "emitted_at": now_local()})
        # (T5) the card path: a first name alone that an attendee shares names no one here
        for person, named_as, heard_as in self.people.named_as(text, cards=True) if self.people is not None else []:
            heard = self.recall.take(person["slug"], named_as, end, once=fpeople.is_agent(person))
            if heard is None:
                continue                                    # PROTOCOL.md w4: introduced once, mentioned every 10 min
            try:
                card = self.people.card(person, heard, heard_as)
            except Exception as e:                          # a bad entry costs its own card, never the run
                log("people_error", slug=person["slug"], error=repr(e))
                continue
            card_id = self._id()
            self.cards += 1                                 # the completion count covers person cards too
            self._append("cards.jsonl", {"type": "card", "id": card_id, "kind": "person", "text": card["text"],
                                         "person": card["person"], "heard": heard, "heard_as": heard_as,
                                         "photo_url": card["photo_url"],
                                         "emitted_at": now_local()})
            log("person_card", id=card_id, heard=heard)

    def event(self, kind: str, **detail) -> None:
        self._append("events.jsonl", {"type": "event", "id": self._id(), "kind": kind, "at": now_local(), **detail})


async def simulate(listener: SessionListener, turns: list[dict], folder: Folder, speed: float,
                   tick: float = 0.25) -> float:
    """Feed turns at their end times on a simulated clock; the clock waits while a request runs, so triggers fall
    where they would at speed 1. Returns the simulated duration in seconds."""
    engine = listener.engine
    turns = sorted(turns, key=lambda t: float(t["end"]))
    end_at = (float(turns[-1]["end"]) if turns else 0.0) + engine.rules.pause_gap + tick
    now, i = 0.0, 0
    while True:
        while i < len(turns) and float(turns[i]["end"]) <= now:
            t = turns[i]
            start, end = float(t["start"]), float(t["end"])
            folder.transcript(start, end, t["text"])
            folder.replies(await listener.heard({"text": t["text"], "audio_start": start, "audio_end": end,
                                                 "final": True}, now))
            i += 1
        if i < len(turns) and float(turns[i]["start"]) <= now:
            engine.hearing(now)  # the next turn is being spoken: not a pause
        folder.replies(await listener.tick(now))
        if engine.busy:
            folder.replies(await engine.drain())
            continue
        if i == len(turns) and now >= end_at and engine.due(now) is None:
            break
        await asyncio.sleep(tick / speed)
        now += tick
    folder.replies(await engine.drain())
    return max(now, 1.0)


def cmd_listen(args: argparse.Namespace) -> int:
    """`familiar listen <ref.json> --out <dir> [--speed X] [--realm R] [--listener live|fake]`."""
    agent = getattr(args, "agent", None) or "gregorovich"
    mode = args.listener or "live"
    try:
        realm = fcanon.check_realm(args.realm)
        canon_name = fcanon.check_canon(getattr(args, "canon", None))
        if realm == "company":
            root = (fcanon.familiar_home() / "company").resolve()
            if not Path(args.out).expanduser().resolve().is_relative_to(root):
                raise fcanon.Refused("canon_refused", f"a company session writes only under {root}")
    except fcanon.Refused as exc:
        print(f"familiar listen: refused ({exc.code}): {exc}", file=sys.stderr)
        return fcanon.EXIT_REFUSED
    try:
        path = getattr(args, "people", None) or os.environ.get("FAMILIAR_PEOPLE")
        people = fpeople.load(path) if path else None
    except (OSError, ValueError) as exc:
        print(f"familiar listen: the people file cannot be read: {exc}", file=sys.stderr)
        return 1
    config = fcanon.listener_config()
    try:
        backend, composer, compose = (FakeBackend(), None, None) if mode == "fake" else live_backends(config)
        research = fcanon.research_config(config) if composer is not None else None
        engine = make_engine(realm, canon_name, agent, backend, composer, compose, research=research, people=people)
        engine.set_mode(getattr(args, "mode", None) or "talk")
    except fcanon.Refused as exc:
        print(f"familiar listen: refused ({exc.code}): {exc}", file=sys.stderr)
        return fcanon.EXIT_REFUSED
    ref, out = Path(args.ref), Path(args.out).expanduser()
    folder = Folder(out, agent, people=people, mode=getattr(args, "mode", None) or "talk")
    session = {"session_id": f"listen-{time.strftime('%Y%m%d-%H%M%S')}", "realm": realm, "agent": agent,
               "canon": canon_name, "mode": getattr(args, "mode", None) or "talk",
               "input": f"transcript:{ref.name}", "sample_rate": 16000,
               "started_at": now_local(), "stopped_at": None, "model": config.model, "effort": config.effort,
               "compose_model": compose.model if compose else None,
               "compose_effort": compose.effort if compose else None,
               "compose_for": engine.compose_for if compose else None,
               "research": ({"search": engine.research.search, "dossiers": len(engine.research.dossiers),
                             "deadline_s": engine.research.deadline} if engine.research else None)}
    (out / "session.json").write_text(json.dumps(session, indent=1) + "\n")
    folder.event("started")
    speed = float(args.speed or 1.0)
    log("listen", ref=str(ref), out=str(out), speed=speed, model=backend.model, effort=config.effort,
        compose_model=compose.model if compose else None)
    duration = asyncio.run(simulate(SessionListener(engine), fcanon.read_turns(ref), folder, speed))
    folder.finish()
    folder.event("stopped")
    session["stopped_at"] = now_local()
    spend = spend_summary(folder.rows, session["started_at"], session["stopped_at"])
    spend["usd_per_hour"] = round(spend["usd"] * 3600 / duration, 6)  # per hour of talk, on the simulated clock
    session["spend"] = spend
    (out / "session.json").write_text(json.dumps(session, indent=1) + "\n")
    log("done", requests=engine.requests, usd=round(engine.usd, 4), cards=folder.cards,
        proposals=folder.proposals)
    return 0
