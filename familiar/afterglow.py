"""Afterglow (w14, Phosphor's idea 9): about 90 seconds after a conversation breaks up, one card: the thing said that
glowed, the door left open (the question one move away that nobody asked), and who. Its LIKE means keep: only kept
afterglows enter the day's memory (`<realm>/days/<day>/kept.jsonl`), which the digest and Morning Star read.

A conversation is the final transcript lines since the last boundary. It breaks up on quiet: no final line for
`quiet` seconds of *session audio* (samples stored), once the speech-to-text has caught up. Audio time is the clock,
not the wall: a dropout freezes it (the phone re-sends what it kept, so an outage never looks like quiet), off the
record freezes it, and a check streams a long silence in a moment. A change of voices (W13 Diarize) will be another
boundary; `Tracker.take` is the one place a boundary closes a conversation. End closes the conversation under way
unwritten: the app lets a session go at End, so no client could show or keep its card.

The ceiling: at most one card per conversation (a conversation is closed by its card or by its boundary, whatever the
outcome); none for a conversation under `min_span` seconds of audio or `min_words` words; the composer may answer
NOTHING when nothing glowed; and an off switch (`familiar afterglow off`, read every second: off, nothing is tracked).

The card is written by Phosphor by default (FAMILIAR_AFTERGLOW_AGENT): "GregorOvich is the pause inside the
conversation. I am the glow after it." It is one request of its own, outside the listener's conversation, the agent's
canon verbatim as its system prompt and everything else in the user turn.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from familiar import canon as fcanon
from familiar.protocol import AGENTS, DISLIKED, LIKED, REALMS, now_local
from familiar.store import append_jsonl, read_jsonl

ENV = "FAMILIAR_AFTERGLOW"                 # on or off; unset is off in code, on in the deploy
SETTINGS = "settings.json"                 # $FAMILIAR_HOME/settings.json, key `afterglow`: the runtime switch
KEPT = "kept.jsonl"
KEEP_VERDICTS = frozenset({"keep", *LIKED})          # LIKE (and its reasons) means keep; the lens's click is `keep`
UNKEEP_VERDICTS = frozenset(DISLIKED)                # a later don't-like takes it back out (a swipe only clears)
LIMITS = {"glow": 16, "door": 14, "who": 5}          # words per field: the card's text stays under 40 words
TRIGGER = "afterglow"                                # requests.jsonl `trigger` and `step`, the `listener` trigger
LINES_CAP = 1500                                     # lines a conversation keeps (the newest) when quiet never comes
BUDGET_CHARS = 60_000                                # the transcript in a request, thinned evenly past it


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "component": "afterglow", "event": event, **fields}, ensure_ascii=False),
          file=sys.stderr, flush=True)


# --- settings --------------------------------------------------------------------------------------------------

def _number(name: str, default: float, low: float, high: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number: {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{name} must be from {low:g} to {high:g}: {raw!r}")
    return value


@dataclass(frozen=True)
class Settings:
    quiet: float = 90.0         # seconds of session audio with no final line: the conversation broke up
    min_span: float = 120.0     # a conversation shorter than this (audio seconds, first line to last) has no card
    min_words: int = 80         # nor one with fewer words
    settle: float = 10.0        # wall seconds since the last line, so a speech-to-text backlog is never quiet
    deadline: float = 30.0      # seconds a composition may take (a stop waits for one under way)
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    agent: str = "phosphor"     # whose canon writes it: an agent, or `session` for the session's own


def settings() -> Settings:
    """FAMILIAR_AFTERGLOW_* (every one optional). Raises ValueError on a bad value (`serve` refuses to start)."""
    agent = (os.environ.get("FAMILIAR_AFTERGLOW_AGENT") or Settings.agent).strip().lower()
    if agent != "session" and agent not in AGENTS:
        raise ValueError(f"FAMILIAR_AFTERGLOW_AGENT must be one of {', '.join((*AGENTS, 'session'))}: {agent!r}")
    effort = (os.environ.get("FAMILIAR_AFTERGLOW_EFFORT") or Settings.effort).strip()
    from hearth import config as hconfig
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_AFTERGLOW_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    return Settings(quiet=_number("FAMILIAR_AFTERGLOW_QUIET", Settings.quiet, 1, 3600),
                    min_span=_number("FAMILIAR_AFTERGLOW_MIN", Settings.min_span, 0, 7200),
                    min_words=int(_number("FAMILIAR_AFTERGLOW_MIN_WORDS", Settings.min_words, 0, 100_000)),
                    settle=_number("FAMILIAR_AFTERGLOW_SETTLE", Settings.settle, 0, 600),
                    deadline=_number("FAMILIAR_AFTERGLOW_DEADLINE", Settings.deadline, 1, 120),
                    model=(os.environ.get("FAMILIAR_AFTERGLOW_MODEL") or Settings.model).strip(),
                    effort=effort, agent=agent)


def settings_path() -> Path:
    return fcanon.familiar_home() / SETTINGS


def _read_settings() -> dict[str, Any]:
    try:
        data = json.loads(settings_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def switch() -> tuple[bool, str]:
    """Whether afterglows are on, and what says so: the runtime switch (`settings.json`, written by `familiar
    afterglow on|off`) when it holds one, else FAMILIAR_AFTERGLOW (`on`; unset or anything else is off)."""
    value = _read_settings().get("afterglow")
    if value in ("on", "off"):
        return value == "on", "settings"
    return (os.environ.get(ENV) or "").strip().lower() == "on", "env"


def enabled() -> bool:
    return switch()[0]


def set_switch(on: bool) -> Path:
    """The runtime switch, kept beside any other setting in the file; replaced atomically."""
    path = settings_path()
    data = _read_settings()
    data["afterglow"] = "on" if on else "off"
    data["afterglow_at"] = now_local()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)
    return path


# --- conversations ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Heard:
    start: float   # audio seconds of the session
    end: float
    text: str
    at: str        # emitted_at, local


@dataclass
class Conversation:
    lines: list[Heard]
    people: list[dict[str, Any]]
    boundary: str                     # `quiet`, `off_record`, `end` (and, once voices land, `voices`)

    @property
    def span(self) -> float:
        return max(0.0, self.lines[-1].end - self.lines[0].start) if self.lines else 0.0

    @property
    def words(self) -> int:
        return sum(len(h.text.split()) for h in self.lines)

    @property
    def from_at(self) -> str:
        return self.lines[0].at if self.lines else ""

    @property
    def to_at(self) -> str:
        return self.lines[-1].at if self.lines else ""

    def short(self, s: Settings) -> str | None:
        """Why it has no card by the ceiling (`short`, `few_words`), or None."""
        if self.span < s.min_span:
            return "short"
        if self.words < s.min_words:
            return "few_words"
        return None


@dataclass
class Tracker:
    """The conversation under way, on the session's audio clock. `upto` is the audio second every earlier line was
    taken through: a revived session starts after it."""

    s: Settings
    lines: list[Heard] = field(default_factory=list)
    people: dict[str, dict[str, Any]] = field(default_factory=dict)
    last_wall: float | None = None
    upto: float = 0.0
    closed: list[Conversation] = field(default_factory=list)   # closed by a line's gap, not yet taken by `drain`

    def heard(self, start: float, end: float, text: str, at: str, wall: float) -> None:
        """A final transcript line. One that starts `quiet` seconds of audio or more after the last line's end
        closes the conversation before it, there (`drain` gives it): however fast a backlog of audio arrives, the
        audio gap is the break-up, as `cut` reads it from the tape."""
        if not text.strip() or end <= self.upto:
            return
        if self.lines and float(start) - self.lines[-1].end >= self.s.quiet:
            closed = self.take("quiet")
            if closed is not None:
                self.closed.append(closed)
        self.lines.append(Heard(float(start), float(end), " ".join(text.split()), at))
        if len(self.lines) > LINES_CAP:
            self.lines = self.lines[-LINES_CAP:]
        self.last_wall = wall

    def person(self, card: dict[str, Any]) -> None:
        """A person card shown while the conversation is under way: who it may have been with, or who was named."""
        person = card.get("person") or {}
        slug = str(person.get("slug") or "")
        if not slug or not self.lines:
            return
        first = self.people.get(slug)
        heard = str(card.get("heard") or "mentioned")
        if first is None or (heard == "introduced" and first["heard"] != "introduced"):
            self.people[slug] = {"slug": slug, "name": str(person.get("name") or slug), "heard": heard,
                                 "at": str(card.get("emitted_at") or ""),
                                 "one_line": str(person.get("one_line") or "")}

    def due(self, audio_now: float, wall_now: float, stt_idle: bool = True) -> bool:
        """The conversation broke up: `quiet` seconds of audio since its last line, the speech-to-text caught up."""
        if not self.lines or not stt_idle:
            return False
        if self.last_wall is not None and wall_now - self.last_wall < min(self.s.settle, self.s.quiet):
            return False
        return audio_now - self.lines[-1].end >= self.s.quiet

    def forget(self, lines: list[dict[str, Any]]) -> None:
        """Lines a label claimed after they were heard (his words to the app, PROTOCOL.md w12: "How do I end?" then
        "App question."): out of the conversation under way, by when they were heard and what they said."""
        gone = {(str(x.get("at") or ""), " ".join(str(x.get("text") or "").split())) for x in lines}
        self.lines = [h for h in self.lines if (h.at, h.text) not in gone]

    def drain(self) -> list[Conversation]:
        """The conversations closed by a gap since the last look, oldest first."""
        out, self.closed = self.closed, []
        return out

    def take(self, boundary: str, through: float = 0.0) -> Conversation | None:
        """Close the conversation at a boundary: it is returned (None when nothing was said) and the next begins.
        `through`: no line ending at or before this audio second is taken up again (off the record's start)."""
        self.upto = max(self.upto, float(through))
        if not self.lines:
            return None
        conv = Conversation(self.lines, list(self.people.values()), boundary)
        self.upto = max(self.upto, self.lines[-1].end)
        self.lines, self.people, self.last_wall = [], {}, None
        return conv

    @classmethod
    def resume(cls, s: Settings, upto: float, transcript: list[dict[str, Any]],
               cards: list[dict[str, Any]]) -> "Tracker":
        """A revived session's conversation under way: its final lines after `upto` and the person cards since."""
        t = cls(s, upto=upto)
        for m in transcript:
            if m.get("final", True):
                t.heard(float(m.get("audio_start") or 0), float(m.get("audio_end") or 0), str(m.get("text") or ""),
                        str(m.get("emitted_at") or ""), time.monotonic())
        since = t.lines[0].at if t.lines else None
        for c in cards:
            if since is not None and c.get("kind") == "person" and str(c.get("emitted_at") or "") >= since:
                t.person(c)
        return t


def cut(transcript: list[dict[str, Any]], s: Settings, cards: list[dict[str, Any]] = ()) -> list[Conversation]:
    """The conversations a session's transcript holds, as the server would cut them on quiet (from the tape: no
    model, no wall clock; the last one closed by `end`). Person cards join the conversation they came in."""
    t, out = Tracker(s), []
    people = sorted((c for c in cards if c.get("kind") == "person"), key=lambda c: str(c.get("emitted_at") or ""))
    for m in sorted((m for m in transcript if m.get("final", True)), key=lambda m: float(m.get("audio_end") or 0)):
        at = str(m.get("emitted_at") or "")
        while people and str(people[0].get("emitted_at") or "") < at:   # a card follows the line that named them
            t.person(people.pop(0))
        t.heard(float(m.get("audio_start") or 0), float(m.get("audio_end") or 0), str(m.get("text") or ""), at, 0.0)
        out += t.drain()
    for c in people:
        t.person(c)
    last = t.take("end")
    return [c for c in [*out, last] if c is not None]


# --- the card --------------------------------------------------------------------------------------------------

def clock(at: str) -> str:
    """`3:40 PM` from a local ISO time; empty when it is not one."""
    try:
        return dt.datetime.fromisoformat(at).strftime("%-I:%M %p")
    except (TypeError, ValueError):
        return ""


def _seconds(at: str) -> str:
    try:
        return dt.datetime.fromisoformat(at).strftime("%-I:%M:%S %p")
    except (TypeError, ValueError):
        return "--:--"


def frame(conv: Conversation, quiet: float) -> str:
    """The user turn of the afterglow request: what to write, the names heard, the conversation's lines."""
    from familiar.digest import thin
    minutes = max(1, round(conv.span / 60))
    why = (f"about {round(quiet)} seconds of quiet followed it" if conv.boundary == "quiet"
           else "he went off the record after it" if conv.boundary == "off_record"
           else "he ended the session" if conv.boundary == "end" else "the voices in the room changed")
    names = "\n".join(f"- {p['name']} ({p['heard']}, {clock(p['at'])})"
                      + (f": {' '.join(p['one_line'].split()[:24])}" if p.get("one_line") else "")
                      for p in conv.people) or "(no name from the people file was heard)"
    lines = thin([f"[{_seconds(h.at)}] {h.text}" for h in conv.lines], BUDGET_CHARS)
    return f"""[familiar: afterglow]
A conversation Atin was in has just broken up: {why}. Below is what the microphone near him heard of it, from \
{clock(conv.from_at)} to {clock(conv.to_at)} (about {minutes} min; machine speech-to-text: expect misheard words; \
speakers are not labelled), and the names from the people file heard in it.

Write its afterglow: one card he reads after the handshake.
- glow: the one thing said that glowed, an idea, a phrase or a turn worth carrying out of the room, kept close to \
the words said, in {LIMITS['glow']} words or fewer.
- door: the door left open, the question one move away that nobody asked, as he could ask it next time he sees \
them, in {LIMITS['door']} words or fewer.
- who: who it was with, in {LIMITS['who']} words or fewer, from the introductions and the names heard; "someone \
unnamed" when no name was said. Never invent a name.
If nothing in it glowed (small talk, logistics, noise), reply NOTHING. Silence is the default.

Reply with exactly one line and nothing else: NOTHING, or one JSON object \
{{"glow": "...", "door": "...", "who": "..."}}.

<names_heard>
{names}
</names_heard>

<transcript>
{chr(10).join(lines)}
</transcript>"""


def _cap(text: str, words: int) -> str:
    parts = " ".join(str(text).split()).split()
    return " ".join(parts) if len(parts) <= words else " ".join(parts[:words]).rstrip(",;:-") + "…"


def read_reply(text: str) -> tuple[dict[str, str] | None, str | None]:
    """The composer's reply: ({glow, door, who}, None), each field cut to its words, or None and why (`empty`,
    `nothing`, `not_json`, `no_text`). Read leniently: the first JSON object with a glow, whatever is around it."""
    raw = (text or "").strip()
    if not raw:
        return None, "empty"
    if raw.strip("\"'`*. \n").upper() == "NOTHING":
        return None, "nothing"
    obj = None
    for brace in re.finditer(r"\{", raw):
        with contextlib.suppress(ValueError):
            got, _ = json.JSONDecoder().raw_decode(raw, brace.start())
            if isinstance(got, dict) and "glow" in got:
                obj = got
                break
    if obj is None:
        return None, "nothing" if raw.splitlines()[0].strip("\"'`*. ").upper() == "NOTHING" else "not_json"
    fields = {k: _cap(obj.get(k) if isinstance(obj.get(k), str) else "", n) for k, n in LIMITS.items()}
    if not fields["glow"] or not fields["door"]:
        return None, "no_text"
    if fields["who"].strip(". ").lower() in ("", "unknown", "none"):
        fields["who"] = ""
    return fields, None


def card_text(glow: str, door: str, who: str) -> str:
    """The card's plain text (under 40 words), for every client that reads only `text`."""
    return f"{glow} · Door: {door}" + (f" · With {who}" if who else "")


def card_fields(conv: Conversation, reply: dict[str, str]) -> dict[str, Any]:
    """What an afterglow `card` carries besides id, kind and emitted_at."""
    return {"text": card_text(reply["glow"], reply["door"], reply["who"]), "glow": reply["glow"],
            "door": reply["door"], "who": reply["who"],
            "people": [{k: p[k] for k in ("slug", "name", "heard")} for p in conv.people],
            "from": conv.from_at, "to": conv.to_at, "boundary": conv.boundary}


# --- composing -------------------------------------------------------------------------------------------------

@dataclass
class Outcome:
    fields: dict[str, Any] | None     # the card's fields, or None
    row: dict[str, Any] | None        # the model call's requests.jsonl row (without ids), or None when none was made
    reason: str | None                # why no card: nothing, not_json, no_text, empty, late, error, refusal, off_record
    text: str = ""                    # the reply's text, for unshown.jsonl
    error: str | None = None


@dataclass
class FakeAnswer:
    """The shape of `listener.Answer` the fake gives, so neither it nor a test loads the model's SDK."""

    ok: bool
    text: str = ""
    content: list[dict] | None = None
    usage: dict = field(default_factory=dict)
    reason: str | None = None
    stop: str | None = None
    status: int | None = None


class FakeBackend:
    """`--listener fake`: no network; every conversation glows with its own longest line."""

    model = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def call(self, request: dict) -> Any:
        self.calls += 1
        turn = request["messages"][-1]["content"]
        turn = turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)
        body = turn.split("<transcript>", 1)[-1]
        said = [re.sub(r"^\[[^\]]*\]\s*", "", x) for x in body.splitlines() if x.startswith("[")]
        glow = max(said, key=len, default="fake glow")
        text = json.dumps({"glow": glow, "door": f"fake door {self.calls}?", "who": "someone unnamed"})
        return FakeAnswer(True, text=text, content=[{"type": "text", "text": text}],
                          usage={"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                                 "cache_creation_input_tokens": 0})


class Composer:
    """One session's afterglow writer: its backend, the canon that writes (Phosphor's by default) and its config."""

    def __init__(self, backend: Any, canon: Any, config: fcanon.ListenerConfig, s: Settings, agent: str):
        self.backend, self.canon, self.config, self.s, self.agent = backend, canon, config, s, agent
        self.system_sha256 = fcanon.system_sha256(canon)

    def set_out(self, out: bool) -> None:
        setter = getattr(self.backend, "set_out", None)
        if setter is not None:
            setter(out)

    @property
    def live(self) -> bool:
        return not isinstance(self.backend, FakeBackend)

    def request(self, conv: Conversation) -> dict:
        request = fcanon.build(self.canon, [{"role": "user", "content": frame(conv, self.s.quiet)}], self.config)
        if not self.live:
            return request
        from familiar.listener import hour_cache  # loaded at serve's start (`factory`), never here first
        return hour_cache(request)

    def _usd(self, request: dict, usage: dict) -> float:
        if not self.live:
            return 0.0
        from familiar.listener import est_usd, priced_usage
        return est_usd(self.backend.model, usage, priced_usage(request, usage))

    def _why(self, answer: Any) -> str:
        """A failed call's reason, as the listener names it: `refusal`, `late`, `off_record`, else `error`."""
        if not self.live:
            return "error"
        from familiar.listener import failure
        why = failure(answer)
        return why if why in ("refusal", "late", "off_record") else "error"

    async def compose(self, conv: Conversation, within: float) -> Outcome:
        """One call, closed after `within` seconds. Never raises."""
        request = self.request(conv)
        at, t0 = now_local(), time.monotonic()
        try:
            args = (request, within) if self.live else (request,)
            work = asyncio.ensure_future(asyncio.to_thread(self.backend.call, *args))
            work.add_done_callback(lambda t: t.cancelled() or t.exception())
            answer = await asyncio.wait_for(asyncio.shield(work), within + 1.0)
        except asyncio.TimeoutError:
            answer = FakeAnswer(False, reason="late")
        except Exception as e:  # noqa: BLE001 - a failed afterglow costs its card, never the session
            log("compose_error", error=repr(e))
            return Outcome(None, None, "error", error=type(e).__name__)
        usage = answer.usage or {}
        counts = {k: int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                      "cache_creation_input_tokens")}
        row = None
        if answer.ok or any(counts.values()):
            row = {"at": at, "model": self.backend.model, "trigger": TRIGGER, "step": TRIGGER, **counts,
                   "usd": round(self._usd(request, usage), 6),
                   "latency_s": round(time.monotonic() - t0, 2), "ok": answer.ok,
                   "system_sha256": self.system_sha256, "tools": []}
        if not answer.ok:
            why = "late" if answer.reason == "late" else self._why(answer)
            return Outcome(None, row, why, answer.text, answer.reason)
        reply, why = read_reply(answer.text)
        if reply is None:
            return Outcome(None, row, why, answer.text)
        return Outcome(card_fields(conv, reply), row, None, answer.text)


def _canon(agent: str, realm: str):
    return fcanon.load(fcanon.resolve_canon(realm, None, agent))


def factory(listener_mode: str | None) -> Callable[[Any], Composer | None] | None:
    """The server's afterglow writer per session (`engines.SessionInfo` in): live with `--listener live`, the fake
    with `fake`, none with `off`. Raises ValueError on a bad FAMILIAR_AFTERGLOW_* value."""
    if listener_mode not in ("live", "fake"):
        return None
    s = settings()
    if listener_mode == "live":
        from familiar import listener  # noqa: F401  (the model's SDK loads now, never first inside a session)

    def make(info: Any) -> Composer | None:
        agent = info.agent if s.agent == "session" else s.agent
        try:
            canon = _canon(agent, info.realm)
        except fcanon.Refused as e:                       # Phosphor's canon missing here: the session's own writes it
            log("canon_fallback", session=info.session_id, agent=agent, error=str(e))
            agent = info.agent
            canon = _canon(agent, info.realm)
        listener = fcanon.listener_config()
        config = fcanon.ListenerConfig(model=s.model, effort=s.effort, max_output_tokens=listener.max_output_tokens)
        if listener_mode == "fake":
            return Composer(FakeBackend(), canon, config, s, agent)
        from familiar.listener import LiveBackend, _client
        from hearth import stones
        config = fcanon.ListenerConfig(model=stones.resolve(s.model), effort=s.effort,
                                       max_output_tokens=listener.max_output_tokens)
        return Composer(LiveBackend(_client(), config.model), canon, config, s, agent)
    return make


# --- the day's memory: kept afterglows -------------------------------------------------------------------------

def day_dir(realm: str, day: str) -> Path:
    if realm not in REALMS:
        raise ValueError(f"realm {realm!r} is not one of {REALMS}")
    return fcanon.familiar_home() / realm / "days" / day


def session_day(session_path: Path) -> str:
    """The day a session belongs to: its folder's (`<realm>/sessions/<day>/<id>`, the local date of its start), the
    day whose digest reads its sessions. An evening session's afterglow kept after midnight is that day's memory."""
    return session_path.parent.name


def record(realm: str, day: str, session_id: str, card: dict[str, Any], kept: bool, verdict: str,
           via: str | None) -> dict[str, Any]:
    """Append a keep (with what was kept) or an un-keep to the session's day. Raises OSError when it cannot."""
    row: dict[str, Any] = {"id": card["id"], "session_id": session_id, "kept": kept, "verdict": verdict, "via": via,
                           "at": now_local()}
    if kept:
        row.update({k: card.get(k) for k in ("emitted_at", "from", "to", "glow", "door", "who", "people",
                                             "carried_from")})
    d = day_dir(realm, day)
    d.mkdir(parents=True, exist_ok=True)
    append_jsonl(d / KEPT, row)
    return row


def _latest(realm: str, day: str) -> dict[tuple[str, str], dict[str, Any]]:
    """The last row of each (session, card) of the day: a keep or an un-keep."""
    last: dict[tuple[str, str], dict[str, Any]] = {}
    with contextlib.suppress(OSError, ValueError):
        for row in read_jsonl(day_dir(realm, day) / KEPT):
            if isinstance(row, dict) and "id" in row:
                last[(str(row.get("session_id")), str(row["id"]))] = row
    return last


def kept(realm: str, day: str) -> list[dict[str, Any]]:
    """The day's kept afterglows, oldest first: each row whose last word is a keep, with `kept_at` its time."""
    rows = [{**{k: v for k, v in r.items() if k not in ("kept", "at")}, "kept_at": r.get("at")}
            for r in _latest(realm, day).values() if r.get("kept") is True]
    return sorted(rows, key=lambda r: str(r.get("emitted_at") or ""))


def is_kept(realm: str, day: str, session_id: str, card: dict[str, Any]) -> bool:
    row = _latest(realm, day).get((session_id, str(card.get("id"))))
    return bool(row and row.get("kept") is True)


def kept_block(realm: str, day: str) -> str:
    """For the digest's user turn: the afterglows Atin kept today, or empty."""
    items = kept(realm, day)
    if not items:
        return ""
    rows = [f"- [{clock(str(k.get('emitted_at') or ''))}] with {k.get('who') or 'someone unnamed'}: glow: "
            f"{k.get('glow')} | door left open: {k.get('door')}" for k in items]
    return ("<kept_afterglows>\nAfter conversations today, these afterglows were his to keep, and he kept them "
            "(what glowed, and the question it left open). They are the day's memory by his choice: weigh them.\n"
            + "\n".join(rows) + "\n</kept_afterglows>")


# --- the command -----------------------------------------------------------------------------------------------

def add_parser(sub: Any) -> None:
    p = sub.add_parser("afterglow", help="(w14) the afterglow card: its switch, the day's kept, conversations cut")
    what = p.add_subparsers(dest="action", required=True)
    what.add_parser("on", help="afterglows on (the runtime switch, read every second)")
    what.add_parser("off", help="afterglows off")
    what.add_parser("status", help="whether afterglows are on, and what says so")
    k = what.add_parser("kept", help="the day's kept afterglows, as JSON")
    k.add_argument("--day", required=True, metavar="YYYY-MM-DD")
    k.add_argument("--realm", choices=REALMS, default="personal")
    c = what.add_parser("cut", help="the conversations a recorded session holds, cut on quiet (no model)")
    c.add_argument("session", help="a session id or folder")


def afterglow_main(args: argparse.Namespace) -> int:
    try:
        s = settings()
    except ValueError as e:
        print(f"familiar afterglow: {e}", file=sys.stderr)
        return 2
    if args.action in ("on", "off"):
        path = set_switch(args.action == "on")
        print(json.dumps({"afterglow": args.action, "settings": str(path)}))
        return 0
    if args.action == "status":
        on, source = switch()
        print(json.dumps({"afterglow": ("on" if on else "off") if source == "settings" else "unset",
                          "source": source if source == "settings" else
                          "no runtime switch: the server's own FAMILIAR_AFTERGLOW decides (the deploy's is on)",
                          "quiet_s": s.quiet,
                          "min_s": s.min_span, "min_words": s.min_words, "model": s.model, "agent": s.agent}))
        return 0
    if args.action == "kept":
        print(json.dumps({"day": args.day, "realm": args.realm, "kept": kept(args.realm, args.day)},
                         ensure_ascii=False))
        return 0
    from familiar.store import CARDS, TRANSCRIPT, Session
    folder = Path(args.session).expanduser()
    session = Session.open(folder) if (folder / "session.json").exists() else Session.find(args.session)
    if session is None:
        print(f"familiar afterglow cut: no session {args.session!r}", file=sys.stderr)
        return 1
    out = []
    for conv in cut(session.rows(TRANSCRIPT), s, session.rows(CARDS)):
        out.append({"from": conv.from_at, "to": conv.to_at, "span_s": round(conv.span, 1), "words": conv.words,
                    "lines": len(conv.lines), "boundary": conv.boundary, "card": conv.short(s) is None,
                    "skipped": conv.short(s), "people": [p["name"] for p in conv.people]})
    print(json.dumps({"session_id": session.session_id, "quiet_s": s.quiet, "conversations": out}))
    return 0
