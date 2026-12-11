"""The plug points between the server and the engines other statements build, plus the fakes PROTOCOL.md names.

Speech to text (S2) lives in `familiar.stt` and exposes `make_stt(sample_rate: int) -> Stt`.
The listener (S3) lives in `familiar.listener` and exposes `make_listener(info: SessionInfo) -> Listener`.
The server owns ids, `emitted_at`, the session files and the rules (AI out, consent): an engine never writes a
session file and is never called while the session is out.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from familiar import canon as fcanon
from familiar.protocol import ANSWER, SAMPLE_RATE, now_local

# A transcript line as an engine returns it: {"text": str, "audio_start": float, "audio_end": float, "final": bool}.
# audio_start/audio_end are seconds of stored session audio. The server adds `type`, `id` and `emitted_at`.
Line = dict[str, Any]


@dataclass(frozen=True)
class Started:
    """A listener request began (PROTOCOL.md w5, `listener` `thinking`). `key` is the listener's own number for it;
    the `Reply` that ends it carries the same key. *(w13)* `jev`: on a gate request (either mode), the look that
    opened the gate, `{moment, worth_a_glance}`, for the phone's pending card (F60); else None."""

    key: int
    trigger: str
    jev: dict[str, Any] | None = None


@dataclass(frozen=True)
class Reply:
    """One listener request, and what it returned: nothing (the default), one card or one proposal.

    request: the deciding model call's requests.jsonl row without `card_id`, `proposal_id` and `listener_id`: at,
    model, trigger (pause|interval|say), input_tokens, output_tokens, cache_read_input_tokens,
    cache_creation_input_tokens, usd, system_sha256 (*(w5)* also step, latency_s, ok). None when no call reached the
    model.
    compose: *(w5)* the composing call's row, in the same shape, when the deciding call chose to show something and
    the composer was asked; None otherwise. The card or proposal is the reply of the last call with `ok` true.
    steps: *(w6)* the composer's earlier calls' rows, in order, when its reply took more than one call (a dossier read
    between them, or a paused web search); `compose` is then the last.
    shown: *(w6)* the index in `rows` of the call whose reply is the card or proposal (the deciding call's when the
    composer failed and its reply shows), or None: the listener names it, so a fallback is never credited to a
    composer call that did not answer.
    card: {"kind": comment|question|fact|remember, *(w8)* answer, "text": under 40 words} or None; *(w22 D1)* longer
    in the lanes of `protocol.card_words`, with that lane's mark (`long`, `deep` or `room_long`).
    proposal: {"text": under 40 words}, a line the agent asks to say aloud, or None. The server decides whether it
    reaches anyone (casual mode, on the record) and voices it only on Atin's accept; the listener never knows the mode.
    key: the `Started` this reply ends, or None (the server then reports the request as begun and ended at once).
    held: why the listener held back what the model chose to show (`card_gap`; *(w6)* `late`, a composed reply not
    ready by the deadline), or why the request was abandoned (`off_record`); None otherwise.
    error: why the request failed (network, refusal, error), or None.
    again: *(w8)* the row of the call that asked once more for the answer to a typed line, or None. It is the last.
    typed: *(w8)* the lines Atin typed that this reply settles, so one that shows nothing becomes a notice; empty for
    any other request, and when the lines are still to be asked (they went back into the next request).
    reason: *(w8)* why nothing showed, one of `protocol.UNSHOWN_REASONS` (or, for a failed call, `network`,
    `overloaded`); None when something did.
    unshown: *(w8)* every model reply of the request that did not show as it came: {step, model, reason, text}, and
    `error` for a failed call. Text only, never thinking.
    decision: *(w13)* the listener's part of this request's `decisions.jsonl` row (by, role, trigger, audio_end, pair,
    model, choice, text, gate, latency_s, usd, waited_s, fallback, step), or None. The server adds the ids, `shown`
    and the final `held`.
    replaces: *(w13)* the key of an earlier reply of this listener: this is the second answer of that request (the
    writer's, after the deciding model's quick card). When it carries a card and that reply's card was shown, this
    card takes its place (`card.replaces`). Its own `key` is None.
    notice: *(w13)* the text of a card the server writes itself (kind `notice`), by which the listener asks Atin
    something ("Someone asked to keep that off the record. Go off the record?"); outside the card spacing. None
    otherwise, and never with a card or a proposal.
    quick: *(w13)* this card is the deciding model's quick card at a gate, sent before the writer has answered: a
    stand-in the writer's card may take the place of (`card.quick`). False on every other reply, a quick card that
    shows as the request's only answer included.
    checked: *(d1)* the row of the safety check's call (`familiar.safety`: the deeper writer asked whether a safety
    card of the quick model's may show), the last of `rows`; None when there was none.
    safety: *(d1)* what the decisions.jsonl row says of a safety card (`safety` there), or None.
    """

    request: dict[str, Any] | None
    card: dict[str, Any] | None = None
    proposal: dict[str, Any] | None = None
    compose: dict[str, Any] | None = None
    key: int | None = None
    held: str | None = None
    error: str | None = None
    steps: tuple[dict[str, Any], ...] = ()
    shown: int | None = None
    again: dict[str, Any] | None = None
    typed: tuple[str, ...] = ()
    reason: str | None = None
    unshown: tuple[dict[str, Any], ...] = ()
    decision: dict[str, Any] | None = None
    replaces: int | None = None
    notice: str | None = None
    quick: bool = False
    checked: dict[str, Any] | None = None
    safety: dict[str, Any] | None = None

    @property
    def rows(self) -> list[dict[str, Any]]:
        """Every model call's row, in the order the calls were made."""
        return [r for r in (self.request, *self.steps, self.compose, self.again, self.checked) if r is not None]


class Typed(str):
    """(w13) A line Atin typed, as the server hands it to the listener: the line itself wherever a line is expected
    (a reply's `typed`, a notice's quote), with `about`, the card he typed it on (`{id, kind, text}`), or None. Only
    the user turn reads `about`, to name that card as the line's subject. (d3; Astra on 1a756d96, item 2) `id`: its
    `say` event's id, by which a strike that took the line takes it from wherever it waits; None when not known."""

    about: dict[str, str] | None
    id: str | None

    def __new__(cls, text: str, about: dict[str, str] | None = None, id: str | None = None) -> "Typed":
        line = super().__new__(cls, text)
        line.about = about
        line.id = id
        return line


@dataclass(frozen=True)
class More:
    """(w13) The answer to a `more`: its text, or why there is none (`error`, a `protocol.NO_ANSWER` key), and the
    requests.jsonl row of each model call it made (trigger `more`), without `listener_id`, `card_id` and
    `proposal_id`."""

    text: str | None = None
    error: str | None = None
    rows: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class Decision:
    """*(w13)* A look or a decision that is only logged: a row of `decisions.jsonl` that no `Reply` carries (Jev's look
    at a line, its look over the words Haiku reads, a shadow's answer, a gate that was dropped). It shows nothing.

    row: the listener's part of the row (as `Reply.decision`).
    calls: the requests.jsonl rows of the model calls it made, without ids; the server adds them to the session's
    spend.
    key: the `Started` of the listener request it belongs beside, when there is one, so the server can give the row
    that request's `listener_id`; None otherwise.
    *(w16)* row empty: its calls alone, no decisions.jsonl row (a direct question's quick call that ended after its
    answer went out); unshown: what of it did not show, as `Reply.unshown`.
    """

    row: dict[str, Any]
    calls: tuple[dict[str, Any], ...] = ()
    key: int | None = None
    unshown: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    realm: str
    agent: str
    canon: str
    input: str
    sample_rate: int
    path: Path


class Stt(Protocol):
    async def feed(self, pcm: bytes, first_sample: int) -> list[Line]:
        """Stored audio in session order (first_sample is its index). Returns lines ready to emit, maybe none."""

    async def finish(self) -> list[Line]:
        """The session stopped: return whatever is still pending, as final lines."""

    def resume(self, audio_end: float) -> None:
        """Optional. The session was revived from disk: its transcript already holds the lines up to `audio_end`
        seconds of stored audio, so the engine must not emit them again."""

    async def cut(self) -> list[Line]:
        """Optional. The stream breaks here (AI out): return what is pending now, as final lines. The audio fed next
        is stored right after it but was not spoken right after it, so no line may join the two."""

    async def flush(self) -> list[Line]:
        """Optional (w14). LEAVE was tapped: return what is being said now, as final lines, though it may be
        unfinished. The stream goes on; no pause follows."""

    def resume_clock(self, samples: int, pauses: list[tuple[int, float]], out_samples: int | None) -> None:
        """Optional. A revived session's record clock: `samples` stored so far; each closed off-the-record span as
        (samples stored before it, wall seconds it lasted); `out_samples`, the samples stored before a span still
        open, or None. Called after `resume`."""


class Listener(Protocol):
    """`now` is a monotonic clock in seconds (a simulated one under `familiar listen`). Each call returns, in order,
    the `Started` notices of requests it began and the `Reply` of requests that ended (a listener that never reports
    a start returns only replies)."""

    async def heard(self, line: Line, now: float) -> list[Reply]:
        """A transcript line was emitted (final or not)."""

    async def said(self, text: str, now: float) -> list[Reply]:
        """Atin typed to the agent; the next request carries it. (w13) `text` may be a `Typed` naming the card he typed
        it on."""

    async def tick(self, now: float) -> list[Reply]:
        """Called about once a second while the session is in (pause detection lives here)."""

    def set_out(self, out: bool) -> None:
        """AI out began or ended (optional): a request that is waiting to retry must give up while out."""

    async def react(self, target_id: str, verdict: str, via: str | None, now: float,
                    about: dict[str, str] | None = None) -> list[Reply]:
        """Optional. Atin kept, dismissed, rated or stopped card, proposal or spoken line `target_id` (any verdict of
        PROTOCOL.md); the next request carries it, with `about` (w5: {kind, text} of what it was about, when known).
        Delivered like `said`: in order, held while out, never while stopping."""

    def collect(self) -> list[Reply]:
        """Optional (w5). Off the record: the replies of requests that ended since the last call, starting nothing."""

    def not_shown(self, reason: str) -> None:
        """Optional (w8). The server held back what the last reply would have shown: the next request says so."""

    def set_mode(self, mode: str) -> None:
        """Optional (w6). The session's mode (`talk`, `casual`), at start and at each switch."""

    def set_decide(self, by: str) -> str:
        """Optional (w13). Who decides from now on: `model`, `jev` or `both`. Returns what is in force (`model` when
        Jev cannot be used). A listener without it decides by `model`."""

    def decide_state(self) -> dict[str, Any]:
        """Optional (w13). {"decide_by": what is in force, "jev": whether Jev can be used}."""

    async def more(self, about: dict[str, str], lines: list[tuple[float, str]]) -> More:
        """Optional (w13). Atin asked for more about one of the session's cards (`about`: {id, kind, text}); `lines`
        are the final transcript lines around it, as (audio start, text). Answered beside the listener's requests,
        never in its conversation, and within FAMILIAR_ANSWER_DEADLINE."""


# --- fakes ------------------------------------------------------------------------------------------------------

class FakeStt:
    """`--stt fake`: one line, "fake words <n>", per 2 s of stored audio."""

    SECONDS = 2.0

    def __init__(self, sample_rate: int = SAMPLE_RATE):
        self.rate = sample_rate
        self.samples = 0
        self.emitted = 0

    def resume(self, audio_end: float) -> None:
        """A revived session: the transcript already holds the lines up to `audio_end` seconds."""
        self.emitted = int(audio_end // self.SECONDS)

    async def feed(self, pcm: bytes, first_sample: int) -> list[Line]:
        self.samples = max(self.samples, first_sample + len(pcm) // 2)
        out = []
        while (self.emitted + 1) * self.SECONDS * self.rate <= self.samples:
            self.emitted += 1
            out.append({"text": f"fake words {self.emitted}", "audio_start": (self.emitted - 1) * self.SECONDS,
                        "audio_end": self.emitted * self.SECONDS, "final": True})
        return out

    async def finish(self) -> list[Line]:
        return []


class ScriptStt:
    """`--stt script:<ref.json>`: the reference transcript's turns (`{"turns": [{"start", "end", "text"}]}`; (w13)
    a turn may name its voice with `voice` and `voice_name`, and voices found to be one with `same`), each
    one final line, on session time: seconds of stored audio plus wall seconds spent off the record (clip time, for a
    producer that streams in real time and skips what it does not record). A turn is emitted once session time
    reaches its `end`, its times less the off-the-record seconds before it; a turn that starts or ends while off the
    record is never emitted. *(w13 My Card)* `"lag"` in the script (seconds of work for each second of audio fed, 0 by
    default) makes it as slow as a real recognizer, so a backlog is transcribed well behind its arrival."""

    def __init__(self, ref: Path, sample_rate: int = SAMPLE_RATE):
        self.rate = sample_rate
        self.turns = sorted(fcanon.read_turns(ref), key=lambda t: float(t["end"]))
        data = json.loads(Path(ref).read_text())
        lag = data.get("lag") if isinstance(data, dict) else None
        self.lag = float(lag) if isinstance(lag, (int, float)) and not isinstance(lag, bool) and lag > 0 else 0.0
        self.next = 0                                      # index of the first turn not yet due
        self.samples = 0
        self.off: list[tuple[float, float]] = []          # off-the-record spans, in session time
        self.out_at: float | None = None
        self.flushed: set[int] = set()                     # (w14) turns a flush emitted before their end

    def _now(self) -> float:
        return self.samples / self.rate + sum(b - a for a, b in self.off)

    def _due(self) -> list[Line]:
        now, out = self._now(), []
        while self.next < len(self.turns) and float(self.turns[self.next]["end"]) <= now:
            t = self.turns[self.next]
            self.next += 1
            if id(t) in self.flushed:                      # emitted early by a flush
                continue
            start, end = float(t["start"]), float(t["end"])
            if (self.out_at is not None and end > self.out_at) or any(start < b and end > a for a, b in self.off):
                continue                                   # spoken (partly) off the record: never emitted
            before = sum(b - a for a, b in self.off if b <= start)
            line = {"text": str(t["text"]).strip(), "audio_start": round(start - before, 3),
                    "audio_end": round(end - before, 3), "final": True}
            if t.get("voice"):                             # (w13) a scripted voice: `voice` (its id), `voice_name`
                line["speaker"], line["speaker_name"] = str(t["voice"]), str(t.get("voice_name") or t["voice"])
                if t.get("voice_own") is False:            # ... its words not vouched for as that voice's
                    line["speaker_own"] = False
            if isinstance(t.get("same"), dict):            # (w13) voices found to be one before this turn
                line["same"] = {str(k): str(v) for k, v in t["same"].items()}
            out.append(line)
        return out

    def resume(self, audio_end: float) -> None:
        """Turn ends are on session time, transcript times on stored audio: the cursor is set by `resume_clock`."""

    def resume_clock(self, samples: int, pauses: list[tuple[int, float]], out_samples: int | None) -> None:
        """A revived session: rebuild session time (stored audio, closed pauses, a pause still open) and pass over
        every turn already due, each already emitted or suppressed."""
        self.samples = max(self.samples, samples)
        self.off, total = [], 0.0
        for before, seconds in pauses:
            start = before / self.rate + total
            self.off.append((start, start + max(0.0, seconds)))
            total += max(0.0, seconds)
        self.out_at = None if out_samples is None else out_samples / self.rate + total
        now = self._now()
        self.next = 0
        while self.next < len(self.turns) and float(self.turns[self.next]["end"]) <= now:
            self.next += 1

    async def feed(self, pcm: bytes, first_sample: int) -> list[Line]:
        if self.lag:
            await asyncio.sleep(self.lag * len(pcm) / 2 / self.rate)
        self.samples = max(self.samples, first_sample + len(pcm) // 2)
        return self._due()

    async def flush(self) -> list[Line]:
        """(w14) What is being said now: the turns due, then every turn already begun on the record, its words whole
        (the script knows them) and its end at now, as a recogniser finishes a turn cut short."""
        lines, now = self._due(), self._now()
        for t in self.turns[self.next:]:
            start = float(t["start"])
            if id(t) in self.flushed or start > now or self.out_at is not None or any(
                    start < b and now > a for a, b in self.off):
                continue
            self.flushed.add(id(t))
            before = sum(b - a for a, b in self.off if b <= start)
            lines.append({"text": str(t["text"]).strip(), "audio_start": round(start - before, 3),
                          "audio_end": round(now - before, 3), "final": True})
        return lines

    async def cut(self) -> list[Line]:
        """Off the record from here (session time), until `back_in`."""
        lines = self._due()
        self.out_at = self._now()
        return lines

    def back_in(self, seconds_out: float) -> None:
        """Back on the record after `seconds_out` wall seconds off it."""
        start = self._now() if self.out_at is None else self.out_at
        self.off.append((start, start + max(0.0, seconds_out)))
        self.out_at = None

    async def finish(self) -> list[Line]:
        return self._due()


class FakeListener:
    """`--listener fake`: no network. A request row at every trigger; a `comment` card on every third and, on every
    fourth that is not a third, a proposal to speak (in either mode: the server keeps talk mode silent).

    Triggers: every `say`, and `interval` after 45 s of new speech (by the lines' audio_end).

    (w13) With FAMILIAR_FAKE_ANSWER=1 every `say` is answered at once: an `answer` card, "fake answer: " and the
    line's first 8 words, settling that line; every third trigger still makes its `comment` card beside it (the
    phone's check opens one for its MORE). A `more` is answered at once, "fake more: " and the first 6 words of
    the card's text, with a zero-cost row. (w16) A line that opens "Say out loud:" is answered with a proposal of
    the first 8 words after the colon instead, settling that line.
    """

    INTERVAL = 45.0
    ANSWER_WORDS, MORE_WORDS = 8, 6
    ALOUD_WORDS = 30   # (F61) a line long enough to be seen while it is said
    ALOUD = re.compile(r"\s*say out loud\s*:(.*)", re.IGNORECASE | re.DOTALL)

    def __init__(self, info: SessionInfo | None = None):
        self.info = info
        self.triggers = 0
        self.last_audio = 0.0
        self.proposals = 0
        self.answers = os.environ.get("FAMILIAR_FAKE_ANSWER") == "1"   # (w13) every typed line answered
        canon = fcanon.load(fcanon.resolve_canon(info.realm if info else "personal", info.canon if info else None,
                                                 info.agent if info else fcanon.AGENTS[0]))
        self.system_sha256 = fcanon.system_sha256(canon)  # what a live request's system prompt would hash to

    def _row(self, trigger: str) -> dict[str, Any]:
        return {"at": now_local(), "model": "fake", "trigger": trigger, "input_tokens": 0, "output_tokens": 0,
                "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "usd": 0.0,
                "system_sha256": self.system_sha256}

    def _trigger(self, trigger: str) -> list[Reply]:
        self.triggers += 1
        row = self._row(trigger)
        card = proposal = None
        if self.triggers % 3 == 0:
            card = {"kind": "comment", "text": f"fake card {self.triggers // 3}"}
        elif self.triggers % 4 == 0:
            self.proposals += 1
            proposal = {"text": f"fake proposal {self.proposals}"}
        return [Reply(row, card, proposal)]

    async def heard(self, line: Line, now: float) -> list[Reply]:
        end = float(line.get("audio_end") or 0)
        if line.get("final") and end - self.last_audio >= self.INTERVAL:
            self.last_audio = end
            return self._trigger("interval")
        return []

    async def said(self, text: str, now: float) -> list[Reply]:
        if not self.answers:
            return self._trigger("say")
        self.triggers += 1
        aloud = self.ALOUD.match(text)
        if aloud is not None and aloud.group(1).strip():
            # (w16) A line to say aloud is offered, as the live model offers one: its words, settling the line.
            replies = [Reply(self._row("say"), None, {"text": " ".join(aloud.group(1).split()[:self.ALOUD_WORDS])},
                             typed=(text,))]
        else:
            words = " ".join(text.split()[:self.ANSWER_WORDS])
            replies = [Reply(self._row("say"), {"kind": ANSWER, "text": f"fake answer: {words}"}, typed=(text,))]
        if self.triggers % 3 == 0:
            replies.append(Reply(self._row("say"), {"kind": "comment", "text": f"fake card {self.triggers // 3}"}))
        return replies

    async def tick(self, now: float) -> list[Reply]:
        return []

    async def more(self, about: dict[str, str], lines: list[tuple[float, str]]) -> More:
        words = " ".join(str(about.get("text") or "").split()[:self.MORE_WORDS])
        row = {**self._row("more"), "step": "compose", "latency_s": 0.0, "ok": True, "tools": []}
        return More(text=f"fake more: {words}".strip(), rows=(row,))

    async def react(self, target_id: str, verdict: str, via: str | None, now: float,
                    about: dict[str, str] | None = None) -> list[Reply]:
        return []                                         # carried into the next request; the fake makes none


# --- loading ----------------------------------------------------------------------------------------------------

class NotBuilt(RuntimeError):
    """An engine's module is not on the run branch yet."""


def _factory(module: str, name: str) -> Callable[..., Any]:
    try:
        mod = importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name == module:
            raise NotBuilt(f"{module} is not built yet") from None
        raise
    fn = getattr(mod, name, None)
    if fn is None:
        raise NotBuilt(f"{module}.{name} is not built yet")
    return fn


def stt_factory(mode: str) -> Callable[[int], Stt] | None:
    """`--stt whisper|fake|off|script:<ref.json>` to a factory taking the sample rate, or None for off."""
    if mode == "off":
        return None
    if mode == "fake":
        return FakeStt
    if mode.startswith("script:"):
        ref = Path(mode[len("script:"):]).expanduser()
        fcanon.read_turns(ref)                             # a missing or malformed script fails at startup
        return lambda rate: ScriptStt(ref, rate)
    if mode == "whisper":
        return _factory("familiar.stt", "make_stt")
    raise ValueError(f"unknown stt mode {mode!r}")


def stt_warmer(mode: str) -> Callable[[], float] | None:
    """What `serve` runs before it reports ready, to load a model once: returns the seconds spent. Only
    `--stt whisper` has one."""
    return _factory("familiar.stt", "warm") if mode == "whisper" else None


def stt_voices(mode: str) -> dict[str, Any] | None:
    """(w13) After the warm-up: what `--stt whisper` will tell of voices (`familiar.stt.voices_state`: the folder,
    `on`, and the enrolled voices or `why` not). None for another mode, or with FAMILIAR_VOICES unset."""
    return _factory("familiar.stt", "voices_state")() if mode == "whisper" else None


def listener_factory(mode: str) -> Callable[[SessionInfo], Listener] | None:
    """`--listener live|fake|off` to a factory taking SessionInfo, or None for off."""
    if mode == "off":
        return None
    if mode == "fake":
        return FakeListener
    if mode == "live":
        return _factory("familiar.listener", "make_listener")
    raise ValueError(f"unknown listener mode {mode!r}")
