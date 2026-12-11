"""(w18) The deeper look: a second tier beside the room's listener (Atin, after an evening session: "I'd like to
spend more intelligence ... Some of the stuff it was suggesting was a little too basic").

The quick listener (Haiku deciding, Opus composing lines to say) stays as it is. Beside it, every few minutes of new
speech and at a lull, one request to a stronger model (FAMILIAR_DEEP_MODEL, Opus 5.5) reads the last stretch of the
conversation and may put one card on his phone: the substantive point under what is being said, a sharp question he
could ask, a connection to a person or a talk in the people file or the programme, or a follow-up he will want. It
offers fewer, deeper cards than the quick tier, and NOTHING most of the time.

Each look is a request of its own, never the room's conversation: the session agent's canon verbatim as the system
prompt (cached), one user turn of two blocks: the frame, the roster and the programme (cached for an hour, the same
for every look until a file changes), then what changes (the clock, the mode, the cards already shown with his
ratings, the transcript window, the ask). It never runs off the record (the server feeds and ticks no listener then,
and a look under way is closed), nor while a speaker's request for no AIs waits for his answer, and in talk mode it
knows he is in the audience.

(w19) It has a dial of its own, the phone's `prefs` `deep` (Atin, Dec 4 morning: "some mechanism for dialing up or
down the stronger cards would be useful"): `off`, `fewer`, `normal` (also when the phone never sends one) or `more`;
`cards` tunes the quick listener alone. With FAMILIAR_DEEP_TRIGGER on, the quick tier calls a look ("Maybe Jev or
Haiku invokes Opus. That way Opus isn't on every line"): a card of the room's listener shown on his phone, a line it
offers to say aloud, or a line he types makes a look due (a nudge), within the dial's gap and once enough new speech
has come; with no nudge, a look still comes after a long stretch of speech (the floor). A gate Jev opened is no nudge:
its writer is Opus already. With the switch off, the looks come on the clock as before (`FACTOR`).

This module holds the settings, the state of one session's looks (the lines heard, the cards shown, the spend, a
nudge waiting) and the texts of a request. `listener.Engine` runs a look (`Engine._deep`) and the server shows its
card, marked `deep`.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from dataclasses import dataclass, field

from familiar.protocol import CARDS_PREFS, DEEP, DEEP_PREFS, FEEDBACK, HIGHLIGHT, ROOM_LONG_WORDS

ENV = "FAMILIAR_DEEP"                     # on: the deeper look runs in every live session; unset is off in code
TRIGGER_ENV = "FAMILIAR_DEEP_TRIGGER"     # (w19) on: the quick tier calls a look; unset is off in code
ON = ("on", "1", "true", "yes")
OFF = ("", "off", "0", "false", "no")
TRIGGER = DEEP                            # the `listener` trigger, and a requests.jsonl row's trigger and step
FACETS = {"point": "comment", "question": "question", "connection": "fact", "follow_up": "remember"}
CARDS = CARDS_PREFS                       # the phone's `prefs` `cards` (the quick listener's alone since w19)
DIALS = DEEP_PREFS                        # (w19) the phone's `prefs` `deep`: off, fewer, normal, more
DIAL_OFF = "off"
# How often a look comes on the clock (FAMILIAR_DEEP_TRIGGER off), by his `deep`: the speech it waits for, the lull's
# speech and the gap are multiplied by it.
FACTOR = {"fewer": 2.0, "normal": 1.0, "more": 0.5}
# (w19) What nudges a look: a card of the room's listener shown on his phone, a line it offers to say aloud, a line he
# types to the agent. A nudge waits at most NUDGE_KEEP_S for the gap and the new speech it needs, then lapses.
NUDGES = ("card", "proposal", "typed")
NUDGE_KEEP_S = 120.0


@dataclass(frozen=True)
class Dial:
    """(w19) When a look comes with FAMILIAR_DEEP_TRIGGER on, at one setting of his `deep` (seconds; speech is the
    new speech since the last look)."""

    floor: float                  # speech after which a look comes with no nudge
    gap: float                    # at least this between two looks' starts, whatever calls them
    after: float                  # speech a nudge needs
    lull_min: float | None        # speech a lull (FAMILIAR_DEEP_LULL with no voice) needs; None: no look at a lull


# (w19) The arithmetic is in PROTOCOL.md (The deeper look): at about $0.03 a look, the gap
# alone holds an hour to 6, 15 and 30 looks (about $0.18, $0.45, $0.90); one evening's talk would have made
# about 3.5, 7.6 and 17 an hour.
DIAL = {"fewer": Dial(floor=900.0, gap=600.0, after=120.0, lull_min=None),
        "normal": Dial(floor=600.0, gap=240.0, after=60.0, lull_min=180.0),
        "more": Dial(floor=180.0, gap=120.0, after=20.0, lull_min=60.0)}
LINES_KEPT = 1200                         # final lines held for the window (the newest)
CARDS_KEPT = 30                           # cards shown that are remembered for the next look
CARDS_SHOWN_S = 3600.0                    # a card shown longer ago than this is not listed
WINDOW_CHARS = 40_000                     # the transcript in a look, cut at the oldest past it
MAX_WORDS = ROOM_LONG_WORDS               # (w22 D1) a look's card's text is under this many words
ASKED_WORDS = MAX_WORDS - 10              # (w22 D1) what the frame asks a long one to keep to


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number: {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{name} must be from {low:g} to {high:g}: {raw!r}")
    return value


def _switch(name: str) -> bool:
    value = (os.environ.get(name) or "").strip().lower()
    if value not in ON + OFF:
        raise ValueError(f"{name} must be on or off: {value!r}")
    return value in ON


def on() -> bool:
    """FAMILIAR_DEEP: `on` (also `1`, `true`, `yes`); unset or `off` is off. Raises ValueError on anything else."""
    return _switch(ENV)


@dataclass(frozen=True)
class Settings:
    model: str = "claude-opus-5-5"
    effort: str = "high"          # more thought than the composer's `low`: the point of this tier
    every: float = 240.0          # seconds of new speech after which a look comes (the clock: trigger off)
    lull: float = 25.0            # seconds with no speech that make a lull
    lull_min: float = 90.0        # seconds of new speech a look at a lull needs (the clock: trigger off)
    gap: float = 90.0             # seconds at least between two looks' starts (the clock: trigger off)
    window: float = 900.0         # seconds of audio a look reads back
    deadline: float = 60.0        # seconds a look may take; a later reply shows nothing
    retry_after: float = 60.0     # after a look that failed
    max_usd_hour: float = 2.0     # the ceiling: no look begins once the looks of the last hour cost this much
    max_output_tokens: int = 16000
    trigger: bool = False         # (w19) FAMILIAR_DEEP_TRIGGER: the quick tier calls a look, by `DIAL`


def settings() -> Settings:
    """FAMILIAR_DEEP_* (each optional). Raises ValueError on a bad value (`serve` refuses to start). (w19) With
    FAMILIAR_DEEP_TRIGGER on, `DIAL` says when a look comes, and FAMILIAR_DEEP_EVERY, _LULL_MIN and _GAP are checked
    but not used."""
    from hearth import config as hconfig
    from hearth import stones
    effort = (os.environ.get("FAMILIAR_DEEP_EFFORT") or Settings.effort).strip()
    if effort not in hconfig.EFFORTS:
        raise ValueError(f"FAMILIAR_DEEP_EFFORT must be one of {', '.join(hconfig.EFFORTS)}: {effort!r}")
    model = (os.environ.get("FAMILIAR_DEEP_MODEL") or Settings.model).strip()
    if not model:
        raise ValueError("FAMILIAR_DEEP_MODEL must name a model")
    return Settings(model=stones.resolve(model), effort=effort,
                    every=_number("FAMILIAR_DEEP_EVERY", Settings.every, 30, 3600),
                    lull=_number("FAMILIAR_DEEP_LULL", Settings.lull, 3, 600),
                    lull_min=_number("FAMILIAR_DEEP_LULL_MIN", Settings.lull_min, 0, 3600),
                    gap=_number("FAMILIAR_DEEP_GAP", Settings.gap, 0, 3600),
                    window=_number("FAMILIAR_DEEP_WINDOW", Settings.window, 60, 7200),
                    deadline=_number("FAMILIAR_DEEP_DEADLINE", Settings.deadline, 5, 300),
                    max_usd_hour=_number("FAMILIAR_DEEP_MAX_USD_HOUR", Settings.max_usd_hour, 0, 100),
                    trigger=_switch(TRIGGER_ENV))


def check() -> None:
    """At `serve`'s start: a bad FAMILIAR_DEEP or FAMILIAR_DEEP_* stops it (exit 2), and so does a FAMILIAR_DEEP_MODEL
    with no price (a typo, or a model neither Hearth nor Familiar prices): its looks would cost nothing to the
    ceiling, which would never hold."""
    if on():
        model = settings().model
        from familiar.listener import est_usd  # here, not at the top: the listener imports this module
        if est_usd(model, {"input_tokens": 1_000_000}) <= 0:
            raise ValueError(f"FAMILIAR_DEEP_MODEL has no price, so the hour's ceiling cannot hold: {model!r}")


# --- the texts of a look --------------------------------------------------------------------------------------------

FRAME = """[familiar: the deeper look]
You are in the room with Atin, listening through Familiar. A microphone near him feeds a running transcript \
(machine speech-to-text: expect misheard words). A line may begin with who its voice was taken for: `Atin:`, a person \
who gave their name, or `Speaker 2:`; that is a guess from the sound of the voice. Nobody in the room can hear you.

A fast reader already puts quick cards on his phone as things are said: a fact, a question, a short comment. You are \
the slower, deeper look. Every few minutes you read the last stretch of the conversation and may put one card on his \
phone that only careful thought would find.

He heard everything in the transcript, and he knows his field: the textbook version of any subject in it is already \
in his head. A card that restates what was said, defines a term, gives the standard background, or tells him what \
the room just spent minutes on is worse than nothing. Write for someone sharper than the room, who wants the next \
move.

A deeper card is one of:
- point: the substantive point under what is being said: the assumption it rests on, the tension between two things \
said, the consequence nobody named, or where the argument is weakest.
- question: one sharp question he could ask now, in his own words, that the people there would be glad he asked. \
Never one already asked aloud in the transcript, nor one on a card already shown; never a question the talk has moved \
past.
- connection: a person or a talk from the event's people file or programme below that bears on this conversation: \
who here works on it, or which talk answers it, when and where. Only people and talks that are there.
- follow_up: something he will want after this conversation: a promise made, a person to write to, a thing to read \
or send, a next step agreed, with who and what.

The conversation side matters most: who he is talking with, what they care about, what to do next. In a talk he is in \
the audience: there, prefer the point and the question.

Most looks return NOTHING. Put a card only when someone who heard all of it would be glad of it.

Reply with exactly one line and nothing else: NOTHING, or one JSON object \
{"facet": "point" | "question" | "connection" | "follow_up", "text": "..."}. Put the point in the first sentence, to \
be read at a glance: plain and specific, no preamble, no quoting the transcript back. Most cards need 35 words or \
fewer; one whose thought needs it may run to """ + str(ASKED_WORDS) + """."""

MODE_LINE = {"talk": "Mode: talk. He is in the audience of a talk; nothing is said aloud.",
             "casual": "Mode: conversation. He is talking with people."}
# (w19) by his `deep` (until w19, his `cards`)
DIAL_LINE = {"more": "He asked for more of these deeper cards: when one is worth a glance, give it.",
             "fewer": "He asked for fewer of these deeper cards: only the one that is plainly worth it."}
ASK = "[familiar: your look now: one deeper card, or NOTHING.]"


def ask(mode: str | None, mix: dict[str, int] | None = None) -> str:
    """The look's ask: (w19) in talk mode with the talk angle on (FAMILIAR_TALK_ANGLE), the one that leans to an
    insight, an adjacent idea, a counterpoint or a question over background (`familiar.angle`); (w20) with his mix
    after it when one is set (the phone's `prefs` `angle`)."""
    from familiar import angle as fangle
    return fangle.deep_ask(mix) if fangle.applies(mode) else ASK


# (w22 H) A press of HIGHLIGHT: the look is asked about the stretch he kept, at once, whatever his `deep` dial says.
HIGHLIGHT_ASK = ("[familiar: he pressed HIGHLIGHT: the stretch in <atin_highlighted> caught his eye. Your look now: "
                 "one deeper card about it, the thing in it most worth his attention. NOTHING only when it holds no "
                 "words worth one.]")


def highlighted(lines: list[tuple[float, str]], start: float, end: float) -> str:
    """(w22 H) The stretch he highlighted, its lines timed as the transcript's are, between its start and end."""
    body = "\n".join(f"[{clock(t)}] {text.strip()}" for t, text in lines if text.strip())
    return f"<atin_highlighted from={clock(start)} to={clock(end)}>\n{body or '(nothing)'}\n</atin_highlighted>"


def stable_text(room_text: str, programme: str) -> str:
    """The cached block: the frame, then where he is and who may be there, then the programme."""
    return "\n\n".join(x for x in (FRAME, room_text, programme) if x)


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def block(lines: list[tuple[float, str]]) -> str:
    body = "\n".join(f"[{clock(t)}] {text.strip()}" for t, text in lines if text.strip())
    return f"<transcript>\n{body}\n</transcript>" if body else "<transcript>\n(nothing)\n</transcript>"


def _ago(seconds: float) -> str:
    minutes = int(max(0.0, seconds) // 60)
    return "just now" if minutes < 1 else f"{minutes} min ago"


# --- one session's looks ----------------------------------------------------------------------------------------------

@dataclass
class Shown:
    """A card on his phone, as a look lists it."""

    id: str
    at: float                     # wall seconds (time.time()) it was shown
    kind: str
    text: str
    deep: bool = False
    rating: str | None = None


@dataclass
class State:
    """What one session's looks need: the final lines heard (audio start, end, text), the speech since the last look,
    the cards shown, the spend of the last hour, when the last look began (the engine's clock), and (w19) the nudge
    waiting, as (what nudged, when on the engine's clock: None until the next `due` reads the clock)."""

    s: Settings
    lines: list[tuple[float, float, str]] = field(default_factory=list)
    speech: float = 0.0
    read_to: float = -1.0         # the audio start of the newest line the last look read
    last_start: float | None = None
    retry_at: float = 0.0
    shown: list[Shown] = field(default_factory=list)
    spent: list[tuple[float, float]] = field(default_factory=list)   # (time.monotonic(), usd) per call
    looks: int = 0
    nudged: tuple[str, float | None] | None = None

    # inputs
    def heard(self, start: float, end: float, text: str) -> None:
        if text.strip():
            self.lines.append((start, end, text))
            self.speech += max(0.0, end - start)
            if len(self.lines) > LINES_KEPT:
                del self.lines[:len(self.lines) - LINES_KEPT]

    def forget(self, gone: list[tuple[float, str]]) -> None:
        """Lines his words to the app claimed, as (audio start, text as fed): in no later look."""
        self.lines = [x for x in self.lines if not any(abs(x[0] - t) < 0.001 and x[2].strip() == g.strip()
                                                       for t, g in gone)]

    def unname(self, told: list[tuple[float, str, str]]) -> None:
        """Lines a Chatham House span covers, as (audio start, as held, words alone): held without the name; a note
        with no words goes. Cards shown so far may say a name too: they are no longer quoted."""
        out = []
        for start, end, text in self.lines:
            now = next((n for t, was, n in told if abs(start - t) < 0.001 and text.strip() == str(was).strip()), None)
            if now is None:
                out.append((start, end, text))
            elif str(now).strip():
                out.append((start, end, str(now)))
        self.lines = out
        if any(str(was).strip() for _, was, _ in told):
            self.shown = []

    def card(self, msg: dict, at: float | None = None) -> None:
        """A card shown on his phone that is the room's (the quick tier's, a person's, a talk's, a look's; the server
        passes no other, `server.deep_lists`)."""
        cid, kind = str(msg.get("id") or ""), str(msg.get("kind") or "")
        text = " ".join(str(msg.get("text") or "").split())
        if not cid or not text or any(c.id == cid for c in self.shown):
            return
        when = at if at is not None else _wall(msg.get("emitted_at"))
        self.shown.append(Shown(cid, when, kind, text, msg.get("deep") is True))
        self.shown = self.shown[-CARDS_KEPT:]

    def rated(self, target_id: str, verdict: str) -> None:
        for c in self.shown:
            if c.id == target_id:
                c.rating = verdict

    def seed(self, rows: list[dict], now_wall: float, now: float) -> None:
        """A revived session's looks (requests.jsonl rows of trigger `deep`, (w22 H) and a press's, `highlight`): those
        of the last hour go in the ledger, each at its time on this clock (`now` is time.monotonic() at `now_wall`)."""
        for r in rows:
            try:
                usd = float(r.get("usd") or 0.0)
                ago = now_wall - dt.datetime.fromisoformat(str(r.get("at"))).timestamp()
            except (TypeError, ValueError):
                continue
            if r.get("trigger") in (TRIGGER, HIGHLIGHT) and usd > 0 and 0.0 <= ago < 3600.0:
                self.spent.append((now - ago, usd))

    def nudge(self, reason: str, at: float | None = None) -> None:
        """(w19) The quick tier signalled a moment (`NUDGES`): with FAMILIAR_DEEP_TRIGGER on, a look is due once the
        dial's gap and new speech allow, within NUDGE_KEEP_S of `at` (the engine's clock; None: from the next `due`).
        A newer nudge takes the place of one still waiting."""
        if self.s.trigger and reason in NUDGES:
            self.nudged = (reason, at)

    def take_nudge(self) -> str | None:
        """(w19) A look begins: the nudge waiting, if any, is taken (its window holds that moment)."""
        nudged, self.nudged = self.nudged, None
        return nudged[0] if nudged is not None else None

    # the cadence
    def spent_hour(self, now: float) -> float:
        self.spent = [(t, u) for t, u in self.spent if now - t < 3600.0]
        return sum(u for _, u in self.spent)

    def due(self, now: float, last_voice: float | None, dial: str = "normal") -> str | None:
        """Why a look is due now, or None. `now` and `last_voice` are the engine's clock. On the clock (trigger off):
        `interval` or `lull`, by `FACTOR` of his `deep` (`dial`). (w19) With the trigger on, by `DIAL`: `nudge` (a
        nudge waiting, and the speech it needs), `floor` (a long stretch of speech) or `lull` where the dial keeps it.
        `off`: none."""
        if dial == DIAL_OFF:
            return None
        if self.s.trigger:
            why = self._called(now, last_voice, DIAL.get(dial, DIAL["normal"]))
        else:
            why = self._clocked(now, last_voice, FACTOR.get(dial, 1.0))
        if why is None or self.spent_hour(time.monotonic()) >= self.s.max_usd_hour:
            return None
        return why

    def _clocked(self, now: float, last_voice: float | None, f: float) -> str | None:
        """The clock, as before w19: after EVERY of new speech, or at a lull after LULL_MIN, never within GAP."""
        if now < self.retry_at:
            return None
        if self.last_start is not None and now - self.last_start < self.s.gap * f:
            return None
        if self.speech >= self.s.every * f:
            return "interval"
        if (self.speech >= max(1.0, self.s.lull_min * f) and last_voice is not None
                and now - last_voice >= self.s.lull):
            return "lull"
        return None

    def _called(self, now: float, last_voice: float | None, d: Dial) -> str | None:
        """(w19) The quick tier calls a look: a nudge once `after` of new speech has come, else the floor, else a lull
        where the dial keeps one; never within the dial's gap, nor before a failed look's retry. A nudge not taken
        within NUDGE_KEEP_S lapses."""
        if self.nudged is not None:
            reason, at = self.nudged
            if at is None:
                self.nudged = (reason, now)
            elif now - at > NUDGE_KEEP_S:
                self.nudged = None
        if now < self.retry_at:
            return None
        if self.last_start is not None and now - self.last_start < d.gap:
            return None
        if self.nudged is not None and self.speech >= max(1.0, d.after):
            return "nudge"
        if self.speech >= d.floor:
            return "floor"
        if (d.lull_min is not None and self.speech >= max(1.0, d.lull_min) and last_voice is not None
                and now - last_voice >= self.s.lull):
            return "lull"
        return None

    def begin(self, now: float) -> tuple[list[tuple[float, str]], list[tuple[float, str]], float, float]:
        """A look begins: the window it reads (earlier lines, and lines new since the last look), what it takes of
        the speech, and the read mark before it (`restore` puts both back when it fails)."""
        self.last_start, self.looks = now, self.looks + 1
        newest = self.lines[-1][1] if self.lines else 0.0
        window = [(t, x) for t, e, x in self.lines if e >= newest - self.s.window]
        while sum(len(x) for _, x in window) > WINDOW_CHARS and len(window) > 1:
            window.pop(0)
        earlier = [(t, x) for t, x in window if t <= self.read_to]
        new = [(t, x) for t, x in window if t > self.read_to]
        taken, before = self.speech, self.read_to
        self.speech = 0.0
        if window:
            self.read_to = max(self.read_to, window[-1][0])
        return earlier, new, taken, before

    def begin_highlight(self, now: float, start: float, end: float) -> tuple[list[tuple[float, str]],
                                                                            list[tuple[float, str]]]:
        """(w22 H) A press's look begins: the lines of its stretch (`start` to `end`, stored audio seconds, measured on
        Atlas's lines), and the window's lines before them, for context. A line is in the stretch when its middle is:
        the look may hold the phone's own lines (FAMILIAR_PHONE_WORDS), cut a little apart from Atlas's, so one begun
        a moment before `start` is still the stretch's, and one begun just before `end` that runs on past it is not.
        The cadence's speech and read mark are left as they are (a look on the clock still reads those lines); the
        dial's gap runs from this look, so no second look follows on the same moment. A stretch with no lines begins
        nothing: no request is made, so no gap is owed."""

        def middle(t: float, e: float) -> float:
            return (t + max(t, e)) / 2

        inside = [(t, x) for t, e, x in self.lines if start - 0.001 <= middle(t, e) <= end + 0.001]
        if not inside:                                    # (the verifier of 162abeca) nothing asked: no gap is owed
            return [], []
        self.last_start, self.looks = now, self.looks + 1
        earlier = [(t, x) for t, e, x in self.lines
                   if middle(t, e) < start - 0.001 and e >= start - self.s.window]
        while earlier and sum(len(x) for _, x in earlier + inside) > WINDOW_CHARS:
            earlier.pop(0)
        return earlier, inside

    def highlight_turn(self, earlier: list[tuple[float, str]], inside: list[tuple[float, str]], start: float,
                       end: float, *, mode: str | None, clock_note: str, now_wall: float, notes: str = "") -> str:
        """(w22 H) The volatile block of a press's look: as a look's (the clock, the mode, his notes, the cards shown),
        then the conversation before the stretch, the stretch as `<atin_highlighted from=… to=…>`, and its ask. His
        `deep` dial is not said: he asked for this one."""
        parts = [clock_note] if clock_note else []
        parts.append(MODE_LINE.get(mode or "casual", MODE_LINE["casual"]))
        if notes:
            parts.append(notes)
        parts.append("Cards already on his phone (never repeat or rephrase one; his rating says what he made of "
                     "it):\n" + self.listed(now_wall))
        if earlier:
            parts.append("The conversation before it, for context:\n" + block(earlier))
        parts.append("What he highlighted:\n" + highlighted(inside, start, end))
        parts.append(HIGHLIGHT_ASK)
        return "\n\n".join(parts)

    def restore(self, taken: float, before: float, now: float, *, retry: bool) -> None:
        """A look that showed nothing because it failed or he went off the record: its speech counts again."""
        self.speech += taken
        self.read_to = before
        if retry:
            self.retry_at = now + self.s.retry_after

    def listed(self, now_wall: float) -> str:
        """The cards shown lately, newest last, with his rating where he gave one."""
        rows = []
        for c in self.shown:
            if now_wall - c.at > CARDS_SHOWN_S:
                continue
            said = FEEDBACK.get(c.rating, c.rating.replace("_", " ")).lower() if c.rating else ""
            rated = f" (he rated it: {said})" if said else ""
            tier = " (a deeper look)" if c.deep else ""
            rows.append(f'- {_ago(now_wall - c.at)}, {c.kind}{tier}: "{c.text}"{rated}')
        return "\n".join(rows) if rows else "- none in the last hour"

    def turn(self, earlier: list[tuple[float, str]], new: list[tuple[float, str]], *, mode: str | None,
             dial: str, clock_note: str, now_wall: float, mix: dict[str, int] | None = None,
             notes: str = "") -> str:
        """The volatile block of a look's user turn. `dial`: his `deep` (w19; his `cards` before). `mix`: (w20) his
        angle, for the talk-mode ask. (w21) `notes`: his notes on the people here, when he has any."""
        parts = [clock_note] if clock_note else []
        parts.append(MODE_LINE.get(mode or "casual", MODE_LINE["casual"]) + (
            " " + DIAL_LINE[dial] if dial in DIAL_LINE else ""))
        if notes:
            parts.append(notes)
        parts.append("Cards already on his phone (never repeat or rephrase one; his rating says what he made of "
                     "it):\n" + self.listed(now_wall))
        if earlier:
            parts.append("The conversation before your last look, for context:\n" + block(earlier))
        parts.append(("New since your last look:\n" if earlier or self.looks > 1 else "The conversation:\n")
                     + block(new))
        parts.append(ask(mode, mix))
        return "\n\n".join(parts)


def _wall(value: object) -> float:
    try:
        return dt.datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return time.time()


def request(build, canon, stable: str, volatile: str, config) -> dict:
    """A look's request by `build` (canon.build: Hearth's, the canon verbatim as the cached system block): the user
    turn's stable block keeps its cache breakpoint; the volatile block, new every look, gets none."""
    content = [{"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
               {"type": "text", "text": volatile}]
    req = build(canon, [{"role": "user", "content": content}], config)
    last = req["messages"][-1]["content"][-1]
    last.pop("cache_control", None)
    return req


def input_estimate(request: dict) -> int:
    """A look's input tokens, roughly (4 characters a token over its system prompt and its turn): what a call that
    failed with no usage is counted at toward the hour's ceiling."""
    return len(json.dumps([request.get("system"), request.get("messages")], ensure_ascii=False)) // 4


def read(text: str) -> tuple[tuple[str, str, str] | None, str | None]:
    """A look's reply: (facet, card kind, text) and None, or None and why it shows nothing: `nothing`, `empty`,
    `not_json`, `unknown_kind` (a facet it does not know), `no_text`. The text may be over the card's length; the
    caller shortens it."""
    raw = (text or "").strip()
    if not raw:
        return None, "empty"
    if raw.strip("\"'`*. \n").upper() == "NOTHING":
        return None, "nothing"
    obj = None
    for at in (i for i, ch in enumerate(raw) if ch == "{"):
        try:
            got, _ = json.JSONDecoder().raw_decode(raw, at)
        except ValueError:
            continue
        if isinstance(got, dict):
            obj = got
            break
    if obj is None:
        return None, "nothing" if raw.splitlines()[0].strip("\"'`*. ").upper() == "NOTHING" else "not_json"
    facet = str(obj.get("facet") or obj.get("kind") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if facet not in FACETS:
        return None, "unknown_kind"
    body = " ".join(str(obj.get("text") or "").split())
    if not body:
        return None, "no_text"
    return (facet, FACETS[facet], body), None
