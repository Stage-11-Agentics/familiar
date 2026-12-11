"""People met and promises made (PROTOCOL.md, w14): a card for someone who introduces themself and is not known, a
card for each promise, and the weekend's record of both.

A final transcript line that sounds like an introduction ("I'm Wren", "my name is ...", "this is ...", "meet ...") or a
promise ("I'll send you that paper", "email me", "you should meet Jun") opens a window: a few seconds later, so the rest
of the sentence is in, one model request reads the lines around it and returns, as JSON, who introduced themself (the
name as written, what they said they do) and what was promised (who owes it, what, and to or from whom). Every item
carries the transcript's own words it rests on, and an item whose words are not in the transcript is left out: only
what a source says, and the source is the person, to Atin.

What is kept: `met.jsonl` and `promises.jsonl` in the session folder, so a restart, the nightly copy to Vela and the
CLI read the same rows. The people met are folded across every session of the realm (`Weekend`): a person entry that
grows each time they say more, and cards them like anyone in the people file afterwards when their name is heard
(their entries never go into the people file). A file person with nothing but a name gets what they said on their card.

*(w22 P1)* And every conversation is read once more, whole, at its boundary (the afterglow's: quiet on the audio clock,
off the record, End), whether or not a line in it sounded like anything: what its short windows missed is found there,
and what they kept already is never kept twice.

A card is rare and earned: at most one card per request (a meeting and a promise heard together share it), at least
CARD_GAP_S between two, at most CARDS_PER_HOUR in an hour; a held card's items are still kept and listed. Each half has
its own off switch (FAMILIAR_MET, FAMILIAR_PROMISES).
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable

from familiar import clock as fclock
from familiar import people as fpeople
from familiar.store import append_jsonl, read_jsonl

MET_FILE = "met.jsonl"              # one row per meeting heard: a new person, or more said by someone met
READS_FILE = "ledger.jsonl"         # one row per window read: its reply and what was left out, and why
PROMISES_FILE = "promises.jsonl"    # one row per promise heard
LEAVE_FILE = "leave.jsonl"          # (W14 Leave) the line Atin approved when he showed his contact card
MANUAL_DIR = "met"                  # `familiar met add`: <realm>/met/<YYYY-MM-DD>.jsonl, outside every session folder
MANUAL = "manual"                   # a manual row's `source`, and its `by` when no one is named
TRIGGER = "ledger"                  # the `trigger` and `step` of its requests.jsonl rows
MET_KIND = "met"                    # a minted person's `kind`
MET_SLUG = "met-"                   # a minted person's slug starts so; a file person keeps their own
ENV_MET, ENV_PROMISES = "FAMILIAR_MET", "FAMILIAR_PROMISES"
ENV_MODEL, ENV_EFFORT, ENV_SELF = "FAMILIAR_LEDGER_MODEL", "FAMILIAR_LEDGER_EFFORT", "FAMILIAR_SELF"
FAKE = "fake"                       # FAMILIAR_LEDGER_MODEL=fake: a reader that needs no model (tests, `--stub`)
DEFAULT_MODEL = "claude-opus-5-5"   # the W14 probe: Opus read every promise and its owner right, Haiku did not
ON, OFF = ("on", "1", "yes", "true"), ("off", "0", "no", "false", "")

SETTLE_S = 6.0          # seconds after the last cue line before the window is read: the rest of the sentence comes in
MAX_WAIT_S = 20.0       # a window is read at most this long after its first cue, however the talk runs on
CONTEXT_S = 90.0        # seconds of lines before a cue that go with it, as context
WINDOW_LINES = 40       # at most this many lines in one request
CARD_GAP_S = 15.0       # at least this long between two of its cards
CARDS_PER_HOUR = 12     # at most this many of its cards in any hour
CARD_WORDS = 39         # a card's text is under 40 words
ITEM_WORDS = 20         # what a person does, or what is promised, in at most this many words
QUOTE_WORDS = 40        # a quote of more words is not one
NAME_WORDS = 4          # a name of more words is not one
KNOWN_MAX = 60          # at most this many people met go with a request, the latest
CALL_WITHIN = 40.0      # seconds a request may take
MAX_OUTPUT = 4000       # tokens of reply, thinking included
DEFAULT_EFFORT = "low"
OWNERS = ("atin", "them")
BOUND_LINES = 200       # (w22) a boundary's read takes at most this many lines: a longer conversation is read in turn
BOUND_CONTEXT = 8       # (w22) lines of the read before that go with such a next part, as context
BOUND_MIN_WORDS = 12    # (w22) fewer words than this left unread, with no cue left over, is no read at a boundary
BOUND_PER_HOUR = 6      # (w22) at most this many boundaries' reads an hour: lines past it wait for the next one
KEPT_MAX = 30           # (w22) at most this many promises kept already go with a boundary's request, the latest
SAME_SHARE = 0.7        # (w22) two quotes of a meeting sharing this share of all their content words say the same
UPTO = "ledger_upto"    # (w22) session.json: the audio second boundary reads have reached

# What opens a window. Introductions need the name written with a capital (any script's), as speech-to-text writes a
# name: the phrase, then a letter that `str.isupper` calls a capital.
INTRO_CUE = re.compile(r"(?i:\b(?:i[’']?m|i am|my name(?:[’']s| is)|call me|this is|meet|name[’']s)\s+)(?=[^\W\d_])")
# (w22) A greeting by name: "Hi, Wren", "nice to meet you, Wren".
GREET_CUE = re.compile(r"(?i:\b(?:hi|hey|hello)\b[,!]?\s+|\b(?:nice|good|great|lovely) to meet you\b,?\s+)"
                       r"([^\W\d_][\w’'-]*)")
_APPS = r"(?:x|twitter|signal|telegram|whatsapp|linkedin|instagram|discord|bluesky|farcaster)"
PROMISE_CUE = re.compile(
    r"(?i)\b(?:"
    r"(?:i[’']ll|i will|i[’']m going to|i'?m gonna|i can|let me|i[’']d be happy to|happy to|we[’']ll|i promise to)"
    r"\s+(?:\w+\s+)?(?:send|email|e-mail|share|forward|introduce|intro|connect|loop|ping|text|dm|message|follow"
    r"|get back|put you|reach out|write|mail|pass|link|shoot|look into|dig up|find you)"
    r"|(?:email|e-mail|text|dm|message|ping|call|mail|write to|shoot)\s+me\b"
    r"|send me\b"
    r"|you should (?:meet|talk|speak|chat|connect|reach|check out|read|look|email|contact|come)"
    r"|you (?:two|guys|both) should (?:meet|talk|connect)"
    r"|(?:let[’']s|we should) (?:follow up|grab|get (?:coffee|lunch|dinner|a drink|together)|catch up|connect"
    r"|stay in touch|keep in touch|meet|talk more|continue)"
    r"|follow up|in touch|remind me"
    # (w22) handles swapped, and a photo sent
    r"|(?:add|follow|find|reach) me on\b"
    r"|(?:i[’']?m|i am|are you|you[’']re) on " + _APPS + r"\b"
    r"|(?:what[’']?s|what is|here[’']?s) (?:your|my) (?:handle|signal|number|email|e-mail|x|twitter|telegram|whatsapp"
    r"|linkedin|instagram)\b"
    r"|my (?:handle|signal) is\b"
    r"|(?:i|i[’']ve|i have) (?:just )?(?:sent|texted|dm[’']?e?d|messaged|emailed|followed|added) you\b"
    r"|(?:send|sent|sending|text|texted|airdrop|airdropped) (?:me |you |us )?(?:the|that|a|those|these) "
    r"(?:photo|photos|picture|pictures|pic|pics|selfie)\b"
    r")")

# One word that a name of one word must not be: months, days and words written with a capital that are not names.
NOT_A_NAME = frozenset({
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
    "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "god", "lord", "mom",
    "dad", "sir", "madam", "dude", "bro", "man", "guys", "everyone", "everybody", "nobody", "here", "there", "sorry",
    "good", "great", "fine", "okay", "ok", "yes", "no", "not", "so", "just", "really", "also", "the", "a", "an",
})
# (w22) Capitalised words a greeting is followed by that name no one (speech-to-text capitalises as it likes), and the
# agents he talks to.
NOT_GREETED = NOT_A_NAME | frozenset({
    "all", "folks", "team", "again", "and", "but", "what", "how", "who", "why", "when", "where", "this", "that",
    "thanks", "thank", "we", "you", "it", "is", "can", "could", "do", "did", "are", "welcome", "well", "oh", "um", "uh",
    "nice", "morning", "afternoon", "evening", "buddy", "friend", "friends", "gregorovich", "phosphor", "familiar",
    "siri", "claude",
})


# --- configuration -------------------------------------------------------------------------------------------------

def _switch(name: str) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if raw in ON:
        return True
    if raw in OFF:
        return False
    raise ValueError(f"{name} must be on or off: {raw!r}")


@dataclass(frozen=True)
class Config:
    met: bool = False
    promises: bool = False
    model: str = FAKE
    effort: str = DEFAULT_EFFORT
    selves: tuple[str, ...] = ("Atin",)   # Atin's own names: never minted, never the other party

    @property
    def on(self) -> bool:
        return self.met or self.promises


def config(default_model: str | None = None) -> Config:
    """FAMILIAR_MET and FAMILIAR_PROMISES (`on` or `off`, unset off), FAMILIAR_LEDGER_MODEL (default `default_model`,
    else Claude Opus 5.5; `fake` reads with no model), FAMILIAR_LEDGER_EFFORT (default low), FAMILIAR_SELF (Atin's
    names, comma separated; default Atin). Raises ValueError on a bad value (`serve` refuses to start)."""
    met, promises = _switch(ENV_MET), _switch(ENV_PROMISES)
    model = (os.environ.get(ENV_MODEL) or "").strip() or default_model or DEFAULT_MODEL
    effort = (os.environ.get(ENV_EFFORT) or DEFAULT_EFFORT).strip().lower()
    if effort not in ("low", "medium", "high", "max", "xhigh"):
        raise ValueError(f"{ENV_EFFORT} must be low, medium, high, xhigh or max: {effort!r}")
    selves = tuple(s.strip() for s in (os.environ.get(ENV_SELF) or "Atin").split(",") if s.strip()) or ("Atin",)
    return Config(met=met, promises=promises, model=model or FAKE, effort=effort, selves=selves)


FRAME_NOTE = ("When someone new introduces themself to Atin, or a promise or an ask is made (\"I'll send you "
              "that paper\", \"email me\", \"you should meet Jun\"), Familiar's server writes its own card for it: "
              "never write a card that only records a meeting or a promise.")


def frame_note(cfg: Config | None = None) -> str:
    """(w14) The listening frame's line when the ledger is on, so the listener never writes the same card; empty when
    it is off or its settings cannot be read (`serve` refuses those at start)."""
    try:
        cfg = cfg or config(FAKE)
    except ValueError:
        return ""
    return FRAME_NOTE if cfg.on else ""


# --- reading text --------------------------------------------------------------------------------------------------

def norm(text: str) -> str:
    """Lowercase words, accents and punctuation gone, one space between: what a quote is matched on."""
    return " ".join(fpeople.words(text))


def folded(name: str) -> tuple[str, ...]:
    return tuple(fpeople.words(name))


def cues(text: str) -> set[str]:
    """Which halves a line may concern: `met` (an introduction, *(w22)* or a greeting by name), `promises` (a promise
    or an ask, *(w22)* a handle swapped or a photo sent)."""
    out = set()
    if any(text[m.end()].isupper() for m in INTRO_CUE.finditer(text)) or _greets(text):
        out.add("met")
    if PROMISE_CUE.search(text):
        out.add("promises")
    return out


def _greets(text: str) -> bool:
    for m in GREET_CUE.finditer(text):
        word = m.group(1)
        head = re.split(r"[’']", word)[0]
        if word[0].isupper() and head != "I" and head.lower() not in NOT_GREETED:
            return True
    return False


def clock_label(when: dt.datetime) -> str:
    """`3:42 PM`."""
    return when.strftime("%I:%M %p").lstrip("0")


def day_label(when: dt.datetime) -> str:
    """`Fri 3:42 PM`."""
    return f"{when.strftime('%a')} {clock_label(when)}"


def cap_words(text: str, n: int) -> str:
    words = " ".join(str(text).split()).split()
    return " ".join(words[:n]) + ("\u2026" if len(words) > n else "")


def _stem(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if len(word) > len(end) + 2 and word.endswith(end):
            return word[:-len(end)]
    return word


STOP = frozenset({"a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "for", "with", "by", "from", "about",
                  "is", "are", "was", "be", "i", "im", "my", "me", "you", "your", "we", "our", "it", "its", "that",
                  "this", "who", "what", "as", "do", "does", "work", "works", "working", "he", "she", "they",
                  "his", "her", "their", "them", "will", "would", "some", "so", "but", "also", "just", "really"})


def grounded(text: str, source: str, share: float = 0.5) -> bool:
    """Whether at least `share` of `text`'s content words (stemmed) are in `source`: a paraphrase of what was said,
    not something else."""
    want = {_stem(w) for w in fpeople.words(text) if w not in STOP and len(w) > 2}
    if not want:
        return True
    have = {_stem(w) for w in fpeople.words(source)}
    return len(want & have) / len(want) >= share


# --- the request ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Heard:
    id: str
    text: str
    when: dt.datetime     # the clock's local time when the line came
    at: float             # the caller's monotonic seconds
    n: int = 0            # its number among the session's lines heard, from 1
    start: float = 0.0    # (w22) its audio seconds in the session
    end: float = 0.0


@dataclass(frozen=True)
class Window:
    """What one request reads: lines already read (context) and the new ones, and which halves to look for."""

    earlier: tuple[Heard, ...]
    new: tuple[Heard, ...]
    halves: frozenset[str]
    met: tuple[tuple[str, str], ...] = ()    # people met so far: (name, what they do)
    when: dt.datetime | None = None          # the clock's time of its first cue line: the card's time
    boundary: str = ""                       # (w22) a conversation read whole: `quiet`, `off_record`, `end`, `long`
    kept: tuple[str, ...] = ()               # (w22) the promises kept already from these lines

    @property
    def lines(self) -> tuple[Heard, ...]:
        return self.earlier + self.new


FRAME = """[familiar: people met and promises]
Below is a stretch of what Familiar heard near Atin (machine speech-to-text: expect misheard words and misspelt \
names; speakers are not labeled, so read who is speaking from the words). Atin's own name is {selves}. Find only \
what is asked for, and only what the words themselves say; when unsure, leave it out.
{asks}
Every item carries `quote`: the words from the transcript it rests on, copied exactly as written there (at most 30 \
words). Lines marked (earlier) were said just before: return nothing that rests only on them; they are there so you \
know who is speaking.

Reply with one JSON object and nothing else:
{shape}
with an empty list where there is nothing."""

ASK_MET = """
People who introduced themselves to Atin, by name, in conversation with him: someone saying "I'm Wren" or "my name \
is ...", someone introduced to him ("this is Wren", "meet Wren"), or someone greeted by name as they meet ("Hi, \
Wren", "nice to meet you, Wren"). For each: `name`, the name exactly as the \
transcript writes it; `does`, what they said they do, in their own words, shortened to at most 15 words (empty when \
they said nothing about it); `quote`, the introduction or greeting itself, with their name in it. Never Atin himself \
or an AI he talks to, never someone only mentioned, never a speaker introducing themself to an audience from a stage, \
nor someone thanked or called up there. Someone already met \
(below) who says more about what they do may be returned again, with the new part only (`quote` still the words \
with their name)."""

ASK_PROMISES = """
Promises and asks between Atin and someone he is talking with, made in these lines: "I'll send you that paper" \
(Atin owes it: owner "atin"); "I'll send you my deck" said to Atin (owner "them"); "email me" or "send me that" said \
to Atin (owner "atin": he was asked); "you should meet Jun" said to Atin (owner "atin": a suggestion for him). \
Nothing a speaker says from a stage to the room is a promise or an ask ("find me on LinkedIn", "follow me on X" at \
the end of a talk). \
Swapping ways to keep in touch counts too: a handle or number given or swapped (X, Signal, a phone number, an email: \
"add me on X", "I'm on Signal as wren.42") and a photo to be sent or just sent ("I just sent you that photo"); owner \
"atin" when he is to write, follow, add or send, "them" when they are; `what` such as "message Wren on Signal". One \
item for each thing owed: how it travels ("the paper, on Signal") is part of it, not a second one. For \
each: `person`, the other party's name as these lines write it, or "" when they never say it (never a guess from \
the people already met); `owner`; `what`, \
in at most 15 words, addressed to Atin and naming the person ("send Wren the paper on agent memory", "Wren will send \
you her deck", "meet Jun, as Wren suggested", "email Wren about the residency"). Never a plan of the speaker's own \
that does not involve Atin."""

BOUND_NOTE = """These lines are a stretch that has just ended (a conversation, or part of a long one), read again \
whole for what was missed while it ran. They may hold a talk or a panel heard from the audience: nothing a speaker \
says from a stage to the room is a meeting or a promise."""

KEPT_NOTE = "Kept already from these lines: never return one of these again, however it is worded."

SHAPE_MET = '"met": [{"name": "...", "does": "...", "quote": "..."}]'
SHAPE_PROMISES = '"promises": [{"person": "...", "owner": "atin" | "them", "what": "...", "quote": "..."}]'


def prompt(window: Window, selves: tuple[str, ...]) -> str:
    """The request's one user turn (the canon is the system prompt, verbatim)."""
    asks = (ASK_MET if "met" in window.halves else "") + (ASK_PROMISES if "promises" in window.halves else "")
    shape = "{" + ", ".join(s for h, s in (("met", SHAPE_MET), ("promises", SHAPE_PROMISES))
                            if h in window.halves) + "}"
    text = FRAME.format(selves=" or ".join(selves), asks=asks, shape=shape)
    if window.boundary:
        text += "\n\n" + BOUND_NOTE
    if window.met:
        text += "\n\n<already_met>\n" + "\n".join(f"- {n}" + (f": {d}" if d else "") for n, d in window.met) \
            + "\n</already_met>"
    if window.kept:
        text += f"\n\n{KEPT_NOTE}\n<already_kept>\n" + "\n".join(f"- {k}" for k in window.kept) + "\n</already_kept>"
    body = "\n".join(f"[{clock_label(h.when)}]{' (earlier)' if h in window.earlier else ''} {h.text.strip()}"
                     for h in window.lines)
    return f"{text}\n\n<transcript>\n{body}\n</transcript>"


def read_reply(text: str) -> dict[str, Any] | None:
    """The first JSON object in the reply with a `met` or `promises` list, or None."""
    raw = text or ""
    for brace in re.finditer(r"\{", raw):
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw, brace.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and (isinstance(obj.get("met"), list) or isinstance(obj.get("promises"), list)):
            return obj
    return None


# --- items ---------------------------------------------------------------------------------------------------------

@dataclass
class Met:
    name: str
    does: str
    quote: str
    slug: str = ""
    file: bool = False          # a person of the people file
    thin: bool = False          # a file person with nothing but a name
    new: bool = True            # first heard now (not someone met before)


@dataclass
class Promise:
    person: str
    owner: str
    what: str
    quote: str
    slug: str | None = None


def _text(obj: dict[str, Any], key: str) -> str:
    value = obj.get(key)
    return " ".join(value.split()) if isinstance(value, str) else ""


def _quoted(quote: str, window: Window) -> bool:
    """A quote rests on the window when its words are there, in order, and reach past the earlier lines (a quote
    said earlier and again in the new lines is the new lines')."""
    q = norm(quote)
    if not q or len(q.split()) > QUOTE_WORDS:
        return False
    earlier = norm(" ".join(h.text for h in window.earlier))
    whole = f" {norm(' '.join(h.text for h in window.lines))} "
    edge = len(f" {earlier} ") if earlier else 0           # where the new lines begin in `whole`
    at = whole.find(f" {q} ")
    while at != -1:
        if at + len(q) + 2 > edge:
            return True
        at = whole.find(f" {q} ", at + 1)
    return False


def _within(name: str, quote: str) -> bool:
    """The name, every word in order, is in the quote."""
    n = norm(name)
    return bool(n) and f" {n} " in f" {norm(quote)} "


def _after_name(quote: str, name: str) -> str:
    """What a quote says after the name it introduces (`I'm Wren Ito, I build tools` -> `I build tools`)."""
    m = re.search(r"\b" + r"\W+".join(re.escape(w) for w in name.split()) + r"\b", quote, re.IGNORECASE)
    rest = quote[m.end():] if m else quote
    return cap_words(rest.lstrip(" ,.;:!?-–—"), ITEM_WORDS)


def _list(reply: dict[str, Any], key: str) -> list[Any]:
    value = reply.get(key)
    return value if isinstance(value, list) else []


def _said(name: str, window: Window) -> bool:
    n = norm(name)
    return bool(n) and f" {n} " in f" {norm(' '.join(h.text for h in window.lines))} "


def _capitalised(words: list[str]) -> bool:
    """Every word of a name written with a capital, but a particle inside it (`Mara van Dijk`, `José de la Cruz`)."""
    return bool(words) and all(w[:1].isupper() or (0 < i < len(words) - 1 and w.lower() in fpeople.PARTICLES)
                               for i, w in enumerate(words) if w[:1].isalpha())


def _plausible_name(name: str, selves: tuple[str, ...]) -> bool:
    ws = name.split()
    if not ws or len(ws) > NAME_WORDS or not _capitalised(ws):
        return False
    f = folded(name)
    if not f or (len(f) == 1 and (f[0] in NOT_A_NAME or len(f[0]) < 2)):
        return False
    return all(f[0] != folded(s)[0] for s in selves if folded(s)) and f not in {folded(s) for s in selves}


def items(reply: dict[str, Any], window: Window,
          selves: tuple[str, ...]) -> tuple[list[Met], list[Promise], list[dict[str, Any]]]:
    """What the reply found that the window's own words bear out, and what was left out and why (for the record)."""
    mets: list[Met] = []
    promises: list[Promise] = []
    dropped: list[dict[str, Any]] = []
    said = " ".join(h.text for h in window.lines)
    for obj in _list(reply, "met") if "met" in window.halves else []:
        if not isinstance(obj, dict):
            continue
        name, does, quote = _text(obj, "name"), _text(obj, "does"), _text(obj, "quote")
        why = ("not_a_name" if not _plausible_name(name, selves) else "name_not_said" if not _said(name, window)
               else "quote_not_said" if not _quoted(quote, window)
               else "name_not_in_quote" if not _within(name, quote) else None)
        if why:
            dropped.append({"half": "met", "reason": why, "name": name, "quote": quote})
            continue
        if does and not grounded(does, said):
            does = _after_name(quote, name)               # a paraphrase the words do not bear out: their words instead
        if any(folded(m.name) == folded(name) for m in mets):
            continue
        mets.append(Met(name=name, does=cap_words(does, ITEM_WORDS), quote=quote))
    for obj in _list(reply, "promises") if "promises" in window.halves else []:
        if not isinstance(obj, dict):
            continue
        person, owner = _text(obj, "person"), _text(obj, "owner").lower()
        what, quote = _text(obj, "what"), _text(obj, "quote")
        why = ("no_what" if not what else "bad_owner" if owner not in OWNERS
               else "quote_not_said" if not _quoted(quote, window) else None)
        if why:
            dropped.append({"half": "promises", "reason": why, "person": person, "quote": quote})
            continue
        if person and (not _plausible_name(person, selves) or not _said(person, window)):
            person = ""                                   # a name the talk never said is nobody's
        if not grounded(what, f"{said} {' '.join(selves)}"):
            what = quote                                  # a paraphrase the words do not bear out: their words instead
        if any((p.owner, norm(p.person), norm(p.what)) == (owner, norm(person), norm(what)) for p in promises):
            continue
        promises.append(Promise(person=person, owner=owner, what=cap_words(what, ITEM_WORDS), quote=quote))
    return mets, promises, dropped


def card_text(mets: list[Met], promises: list[Promise], when: dt.datetime) -> str:
    """One card for what one request found: `Met Wren, 3:42 PM: builds memory tools.` and `Promise: ...`."""
    parts = []
    for m in mets:
        parts.append(f"Met {m.name}, {clock_label(when)}" + (f": {m.does.rstrip('.')}." if m.does else "."))
    for i, p in enumerate(promises):
        stamp = "" if mets or i else f", {clock_label(when)}"
        named = p.person and folded(p.person)[0] in fpeople.words(p.what)
        who = f" ({p.person})" if p.person and not named else ""
        parts.append(f"Promise{stamp}{who}: {p.what.rstrip('.')}.")
    return cap_words(" ".join(parts), CARD_WORDS)


# --- (w22) one promise, read twice ---------------------------------------------------------------------------------

# Words that say how something owed is passed on, never what it is; in a quote, who says so too.
PASSING = frozenset({"send", "email", "e-mail", "message", "text", "share", "forward", "get", "give", "mail", "dm",
                     "ping", "pass", "link", "shoot", "write", "follow", "add", "will", "ll", "atin", "you"})
QUOTE_PASSING = PASSING | {"ill", "ive"}
# Words that only hold a sentence together. Every other word of a promise, however short (`v2`), is part of the thing.
GLUE = frozenset({
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "for", "with", "by", "from", "about", "is", "are",
    "am", "was", "be", "i", "im", "ill", "ive", "id", "my", "me", "your", "youll", "we", "us", "our", "it", "its",
    "that", "this", "these", "those", "who", "what", "as", "do", "does", "he", "him", "his", "she", "her", "they",
    "theyll", "them", "their", "would", "can", "could", "shall", "should", "some", "so", "but", "also", "just",
    "really", "too", "then", "over", "out", "up", "oh", "yes", "yeah", "ok", "okay", "well", "let", "lets"})
WHEN = frozenset({"now", "soon", "later", "today", "tonight", "tomorrow"})
# Ways something travels: a wording that adds only these to another read of the same words is no second thing.
CARRIERS = frozenset({"signal", "whatsapp", "telegram", "imessage", "sms", "x", "twitter", "linkedin", "instagram",
                      "discord", "slack"})


def _content(text: str, without: Iterable[str] = ()) -> set[str]:
    gone = {_stem(w) for w in without}
    return {_stem(w) for w in fpeople.words(text) if w not in STOP and len(w) > 2} - gone


def _share(a: set[str], b: set[str]) -> float:
    """Of all the words of both, the share they have in common: one thing more or other on either side counts."""
    return len(a & b) / len(a | b) if a and b else 0.0


def contains(a: str, b: str) -> bool:
    """One quote's words, 3 or more, run inside the other's."""
    x, y = norm(a), norm(b)
    return min(len(x.split()), len(y.split())) >= 3 and (f" {x} " in f" {y} " or f" {y} " in f" {x} ")


def alike(a: str, b: str) -> bool:
    """Two quotes of a meeting that say the same: most of their content words in common."""
    return _share(_content(a, QUOTE_PASSING), _content(b, QUOTE_PASSING)) >= SAME_SHARE


def _named(text: str, without: Iterable[str] = ()) -> set[str]:
    """The words of a wording that name what is owed: all but `GLUE`, the passing verbs and the names in `without`."""
    gone = {_stem(w) for w in PASSING | set(without)}
    return {_stem(w) for w in fpeople.words(text) if w not in GLUE} - gone


def same_thing(a: str, b: str, without: Iterable[str] = ()) -> bool:
    """Whether two wordings name one thing owed: the very same words for it, whatever carries it (`GLUE`, the passing
    verbs, the names in `without`) and a time only one of them gives aside. A word one has and the other lacks (`paper`,
    `slides`; `deck`, `deck notes`) makes two things, however much else they share: a promise lost is worse than one
    kept twice."""
    x, y = _named(a, without), _named(b, without)
    whens = x & WHEN, y & WHEN
    if all(whens) and whens[0] != whens[1]:
        return False
    return bool(x - WHEN) and x - WHEN == y - WHEN


def same_quote(a: str, b: str) -> bool:
    """Two quotes of one promise: the same words, or the same thing in them."""
    x, y = norm(a), norm(b)
    return bool(x and y) and (x == y or same_thing(a, b))


def other_thing(a: str, b: str, without: Iterable[str] = ()) -> bool:
    """Whether two `what`s name two things: each a word the other lacks (`paper`, `slides`; `deck`, `notes`), times and
    ways of travel aside. One that only adds words to the other (`the paper`, `the paper on Signal`) does not."""
    x, y = (_named(t, without) - WHEN - CARRIERS for t in (a, b))
    return bool(x - y) and bool(y - x)


def same_person(a: str, b: str) -> bool:
    """Whether two names a promise carries may be one person's: either side silent, the same whole name, or a first
    name alone beside a name that begins with it."""
    x, y = folded(a), folded(b)
    return not x or not y or x == y or (x[0] == y[0] and 1 in (len(x), len(y)))


def repeats(p: "Promise", row: dict[str, Any], window: "Window | None" = None) -> bool:
    """Whether a promise found is one a row holds already: the same side owes it, no other person is named, the two
    `what`s do not name two things, and its words or what is owed are the row's; or, said at one place in `window`, one
    quote runs inside the other. Elsewhere a longer quote is another thing (`the deck`, then `the deck notes`)."""
    person = str(row.get("person") or "")
    if p.owner != row.get("owner") or not same_person(p.person, person):
        return False
    names = (*folded(p.person), *folded(person))
    if other_thing(p.what, str(row.get("what") or ""), names):    # whatever the quotes: `I'll send it to you`
        return False
    quote = str(row.get("quote") or "")
    if same_quote(p.quote, quote):
        return True
    if window is not None and contains(p.quote, quote):
        here = {h.id for h in _spoken_at(p.quote, window)[1]}
        if here & set(row.get("line_ids") or []) and here & {h.id for h in _spoken_at(quote, window, False)[1]}:
            return True
    return same_thing(p.what, str(row.get("what") or ""), names)


def _spoken_at(quote: str, window: "Window", reaching: bool = True) -> tuple["Heard", list["Heard"]]:
    """The first line a quote's words begin on and the lines it runs across; with `reaching`, the first time they are
    said that reaches into the new lines (the first new line it runs across is then the one given). Not found: the
    first new line, or with `reaching` false, none."""
    said: list[tuple[str, Heard]] = [(w, h) for h in window.lines for w in norm(h.text).split()]
    q = norm(quote).split()
    new = {h.id for h in window.new}
    for i in range(len(said) - len(q) + 1):
        if [w for w, _ in said[i:i + len(q)]] != q:
            continue
        across = list({h.id: h for _, h in said[i:i + len(q)]}.values())
        if not reaching:
            return across[0], across
        if any(h.id in new for h in across):
            return next(h for h in across if h.id in new), across
    return window.new[0], [window.new[0]] if reaching else []


# --- the weekend's people ------------------------------------------------------------------------------------------

def slug_for(name: str) -> str:
    return MET_SLUG + "-".join(folded(name))


@dataclass
class Entry:
    """One person met: a stranger minted from their own words, or a file person they said more about."""

    slug: str
    name: str
    file: bool
    notes: list[dict[str, Any]] = field(default_factory=list)   # {when, does, quote, session_id}

    def line(self) -> str:
        """`Met Fri 3:42 PM: builds memory tools for agents.`"""
        first = self.notes[0] if self.notes else {}
        when = _when(first.get("when"))
        does = next((n["does"] for n in self.notes if n.get("does")), "")
        head = f"Met {day_label(when)}" if when else "Met this weekend"
        return f"{head}: {does.rstrip('.')}." if does else f"{head}."

    def lately(self) -> str:
        """What they said at later meetings, newest last."""
        seen = {norm(self.notes[0].get("does", ""))} if self.notes else set()
        out = []
        for n in self.notes[1:]:
            d = n.get("does") or ""
            if d and norm(d) not in seen:
                seen.add(norm(d))
                w = _when(n.get("when"))
                out.append(f"{day_label(w)}: {d.rstrip('.')}." if w else f"{d.rstrip('.')}.")
        return " ".join(out)


def _when(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _note_order(note: dict[str, Any]) -> tuple[bool, float]:
    when = _when(note.get("when"))
    return when is None, when.timestamp() if when is not None else 0.0


def thin(person: dict[str, Any]) -> bool:
    """A file person with nothing but a name: no `one_line`, `lately`, `look_for` or site profile."""
    return not any(fpeople.text_field(person, k) for k in ("one_line", "lately", "look_for")) \
        and fpeople.site_profile(person) is None


_REALMS: dict[str, dict[str, Entry]] = {}   # a realm folder's entries, shared by the sessions open on it


class Weekend:
    """Everyone met in the realm's sessions, from their `met.jsonl` rows, and how a line names a stranger among them."""

    def __init__(self, file_people: fpeople.People | None = None):
        self.file = file_people
        self.entries: dict[str, Entry] = {}
        # Names of the people file, and their first names: a stranger with one of them is never carded by it. An
        # agent's name is not among them: it is named only when addressed or described, so a person who shares it is
        # carded as anyone met.
        self.taken: set[tuple[str, ...]] = set()
        self.firsts: set[tuple[str, ...]] = set()
        for p in file_people.people if file_people is not None else []:
            if fpeople.is_agent(p):
                continue
            parts = folded(fpeople._said_name(str(p.get("name") or "")))
            if parts:
                self.taken.add(parts)
                self.firsts.add(parts[:1])
            for heard in fpeople.sounds_like(p):
                self.taken.add(folded(heard))

    @classmethod
    def load(cls, root: Path, file_people: fpeople.People | None = None) -> Weekend:
        """The realm's people met. Sessions open at once share one store of entries (read from disk once per
        process), so someone met in one is known to the others at once, whichever opened first. The manual rows of
        `familiar met add` (another process) are read again at every load: a session opened after one knows it."""
        weekend = cls(file_people)
        key = str(root.resolve())
        shared = _REALMS.get(key)
        if shared is None:
            for path in sorted(root.glob(f"sessions/*/*/{MET_FILE}")):
                for row in read_jsonl(path):
                    weekend.add(row)
            _REALMS[key] = weekend.entries
        else:
            weekend.entries = shared
        for row in manual_rows(root):                     # read at every load: `familiar met add` is another process
            weekend.add(row)
        return weekend

    def add(self, row: dict[str, Any]) -> Entry | None:
        slug, name = str(row.get("slug") or ""), str(row.get("name") or "")
        if not slug or not name:
            return None
        entry = self.entries.setdefault(slug, Entry(slug=slug, name=name, file=bool(row.get("file"))))
        note = {"when": row.get("when"), "does": str(row.get("does") or ""), "quote": str(row.get("quote") or ""),
                "session_id": row.get("session_id")}
        if row.get("source") == MANUAL:                   # one manual note a day: a rewritten row replaces it
            note[MANUAL] = str(row.get("day") or "")
            entry.notes = [n for n in entry.notes if n.get(MANUAL) != note[MANUAL]]
        if not any(n.get("does") == note["does"] and n.get("quote") == note["quote"] for n in entry.notes):
            entry.notes.append(note)
        entry.notes.sort(key=_note_order)                 # the first meeting first, however the rows were read
        return entry

    def known(self) -> list[tuple[str, str]]:
        """(name, what they do) for everyone met, for a request's `already_met`."""
        return [(e.name, next((n["does"] for n in e.notes if n.get("does")), "")) for e in self.entries.values()]

    def resolve(self, name: str, said: Iterable[str] = ()) -> tuple[str, bool, bool]:
        """(slug, file, thin) for a name heard in an introduction: the file person it names when exactly one, else a
        stranger's slug (a first name alone is always a stranger's). `thin`: a file person with nothing but a name.
        (w14) An agent of that exact name when a line `said` (the meeting's quote, the window's new lines) names it as
        the people file does (addressed or described): its card already showed, so never thin."""
        if self.file is not None:
            agents = list({id(p): p for text in said for p, _, _ in self.file.named_as(text)
                           if fpeople.is_agent(p) and folded(str(p.get("name") or "")) == folded(name)}.values())
            if len(agents) == 1:
                return str(agents[0]["slug"]), True, False
            quiet = [p for p in self.file.people if p.get("speakable") is False
                     and folded(fpeople._said_name(str(p.get("name") or ""))) == folded(name)]
            if quiet:                                     # never carded from speech: kept, never a card
                return str(quiet[0]["slug"]), True, False
            # The whole name, as the file matches it (exact, a letter off, a `sounds_like`): a first name alone is a
            # stranger's, never the listed person who shares it.
            hits = [p for p, heard, _ in self.file.named_as(f"I'm {name}.") if heard == "introduced"
                    and (len(folded(name)) >= len(folded(fpeople._said_name(str(p.get("name") or ""))))
                         or folded(name) in {folded(s) for s in fpeople.sounds_like(p)})]
            if len(hits) == 1:
                return str(hits[0]["slug"]), True, thin(hits[0])
        return slug_for(name), False, False

    def matchable(self, entry: Entry) -> bool:
        f = folded(entry.name)
        if entry.file or not f or f in self.taken:
            return False
        return len(f) > 1 or (f not in self.firsts and f[0] not in NOT_A_NAME and len(f[0]) >= 3)

    def spans(self, text: str) -> set[int]:
        """(w14) The indexes of the tokens of `text` (`people._lex`, marks included) where any stranger met's whole
        name is said, in any case and anywhere, a sentence's start included, carded or not: the stranger always wins
        over an agent of that name, so no agent is read there. A file person's entry (an agent's own meeting
        included) blocks nothing here: the people file already decides who its names name."""
        toks = fpeople._lex(text)
        out: set[int] = set()
        for f in {folded(e.name) for e in self.entries.values() if not e.file} - {()}:
            for i, t in enumerate(toks):
                span = fpeople._span(toks, i, len(f)) if t[2] == f[0] else None
                if span is not None and tuple(toks[k][2] for k in span) == f:
                    out.update(span)
        return out

    def named(self, text: str) -> list[tuple[Entry, str]]:
        """The strangers met whose name a final line says, each once, `introduced` after an introduction's words
        (`I'm`, `I am`, `my name is`, `this is`, `meet`), else `mentioned`. Each word of the name is written with a
        capital and the word after it is not (`I` aside); a name of one word is read as a first name alone is
        (PROTOCOL.md, w4): not opening its sentence unless it is the whole sentence, after no `a`, `an`, `the`. A
        name in the possessive is a mention (`this is Wren's laptop`). A name that is the name, first name or
        `sounds_like` of anyone in the people file is never read: the file wins."""
        return [(e, heard) for _, e, heard, _ in self._found(text)]

    def _found(self, text: str) -> list[tuple[int, Entry, str, list[int]]]:
        """`named`, each with the token index it starts at and its span, in order."""
        toks = fpeople._lex(text)
        words = [k for k, t in enumerate(toks) if fpeople._is_word(t)]
        out: list[tuple[int, Entry, str, list[int]]] = []
        entries = sorted((e for e in self.entries.values() if self.matchable(e)),
                         key=lambda e: -len(folded(e.name)))
        used: set[int] = set()
        for e in entries:
            f = folded(e.name)
            for i in words:
                span = fpeople._span(toks, i, len(f))
                if span is None or used.intersection(span) or tuple(toks[k][2] for k in span) != f:
                    continue
                if not _capitalised([toks[k][0] for k in span]) or _capital_after(toks, span):
                    continue
                intro = _after_intro(toks, span[0]) and not (span[-1] + 1 < len(toks)
                                                             and toks[span[-1] + 1][0] == fpeople.POSSESSIVE)
                if len(f) == 1 and not intro and not _alone(toks, span):
                    continue
                used.update(span)
                out.append((span[0], e, "introduced" if intro else "mentioned", span))
                break
        return sorted(out, key=lambda h: h[0])

    def card(self, entry: Entry, heard: str) -> dict[str, Any]:
        """A person card for a stranger met, as `People.card` makes one: their name as heard, `one_line` the first
        meeting (`Met Fri 3:42 PM: ...`), `lately` what they said since; no photo, talks or links."""
        person = self.person(entry)
        card = fpeople.People([person]).card(person, heard)
        card["person"]["kind"] = MET_KIND
        return card

    @staticmethod
    def person(entry: Entry) -> dict[str, Any]:
        return {"slug": entry.slug, "name": entry.name, "kind": MET_KIND, "one_line": entry.line(),
                "lately": entry.lately(), "listed_as": "Met at the event"}

    def overlay(self, person: dict[str, Any]) -> dict[str, Any]:
        """A file person's entry with what they said to Atin, when the file has nothing but their name."""
        entry = self.entries.get(str(person.get("slug") or ""))
        if entry is None or not entry.notes or not thin(person):
            return person
        return {**person, "one_line": entry.line(), "lately": fpeople.text_field(person, "lately") or entry.lately()}


def _after_intro(toks: list[fpeople.Token], i: int) -> bool:
    before = [t[2] for t in toks[max(0, i - 3):i] if fpeople._is_word(t)]
    return any(tuple(before[-len(p):]) == p for p in fpeople.INTRODUCTIONS if len(before) >= len(p)) \
        or before[-2:] == ["my", "name"]                  # `my name's Wren`: the 's is a mark of its own


def _capital_after(toks: list[fpeople.Token], span: list[int]) -> bool:
    k = span[-1] + 1
    return (k < len(toks) and fpeople._is_word(toks[k]) and toks[k][0][:1].isupper()
            and toks[k][0] not in fpeople.I_FORMS)


def _alone(toks: list[fpeople.Token], span: list[int]) -> bool:
    i = span[0]
    k = i - 1
    opens = True
    while k >= 0:
        if fpeople._is_word(toks[k]):
            opens = False
            break
        if toks[k][0] in fpeople.SENTENCE_END or toks[k][0] in fpeople.OPENERS:
            break
        k -= 1
    if opens:
        end = span[-1] + 1
        return end >= len(toks) or toks[end][0] in fpeople.ALONE_AFTER
    return toks[k][2] not in fpeople.ARTICLES


# --- one session ---------------------------------------------------------------------------------------------------

@dataclass
class Outcome:
    """What one request came to: the rows to write, the card (or why it was held), and what was left out."""

    met_rows: list[dict[str, Any]]
    promise_rows: list[dict[str, Any]]
    card: dict[str, Any] | None           # {"text", "met": [{slug, name}], "promises": [keys]}
    held: str | None
    dropped: list[dict[str, Any]]
    reason: str | None = None              # why the reply gave nothing: not_json, error, ...
    reply: str = ""                        # the reply's text, for the record


class SessionLedger:
    """One session's half of the ledger: the window of recent lines, when a request is due, and what its reply
    comes to. Pure: the caller makes the model call and writes the rows. `now` is any monotonic clock in seconds.

    *(w22)* With `quiet` (the afterglow's, seconds of session audio) it also follows the conversation under way and
    queues a read of it whole at each boundary: `quiet` seconds with no line (a line's own audio gap, or `tick`), off
    the record (`pause`, closed by `tick` once he is back), End (`close`), and every BOUND_LINES lines of one that runs
    on; at most BOUND_PER_HOUR of those reads an hour (End's aside), a boundary past that closing nothing, so its lines
    go with the next read. `upto`: the audio second those reads reached before (a revived session's); `kept`: its
    promise rows."""

    def __init__(self, cfg: Config, session_id: str, weekend: Weekend, *, promises_so_far: int = 0,
                 cards: Iterable[float] = (), met_here: Iterable[str] = (), quiet: float | None = None,
                 settle: float = 0.0, upto: float = 0.0, kept: Iterable[dict[str, Any]] = ()):
        self.quiet = quiet
        self.settle = min(settle, quiet or 0.0)
        self.upto = upto
        self.kept: list[dict[str, Any]] = list(kept)
        self.talk: list[Heard] = []                  # the conversation under way
        self.tail: tuple[Heard, ...] = ()            # the last lines of its part read already, as context
        self.bound: deque[Window] = deque()          # conversations closed, waiting to be read
        self.pauses: list[tuple[float, int]] = []    # off the record at this audio second, after this many STT cuts
        self.bound_reads: deque[float] = deque(maxlen=BOUND_PER_HOUR)   # when the last of those reads were queued
        self.read_for: dict[str, frozenset[str]] = {}   # the halves short windows have read each line for
        self.taken = 0                               # windows taken
        self.cfg = cfg
        self.session_id = session_id
        self.weekend = weekend
        self.lines: deque[Heard] = deque(maxlen=200)
        self.read_upto = 0              # lines numbered below this were read by an earlier request
        self.count = 0                  # lines heard
        self.first_cue: float | None = None
        self.last_cue: float | None = None
        self.cue_from = 0               # the number of the window's first cue line
        self.halves: set[str] = set()
        self.promises = promises_so_far
        self.cards: deque[float] = deque(cards, maxlen=CARDS_PER_HOUR)
        self.met_here: set[str] = set(met_here)   # slugs met (carded or noted) in this session
        self.cue_when: dt.datetime | None = None
        # Items whose card the gap or the record held: ("met", Met, row) or ("promise", Promise, row), shown in one
        # card once the gap has passed or he is back on the record.
        self.pending: list[tuple[str, Any, dict[str, Any]]] = []
        self.pending_when: dt.datetime | None = None

    @property
    def allowed(self) -> set[str]:
        return {half for half, on in (("met", self.cfg.met), ("promises", self.cfg.promises)) if on}

    def strike(self, ids: set[str]) -> None:
        """(d3) Lines struck at his word, by id: out of the conversation under way, the lines read as context, and
        the windows waiting to be read (a window left with no new line is dropped)."""
        self.talk = [h for h in self.talk if h.id not in ids]
        self.tail = tuple(h for h in self.tail if h.id not in ids)
        bound = [replace(w, earlier=tuple(h for h in w.earlier if h.id not in ids),
                         new=tuple(h for h in w.new if h.id not in ids)) for w in self.bound]
        self.bound = deque(w for w in bound if w.new)
        self.pending = [p for p in self.pending if not (isinstance(p[2], dict) and ids.intersection(
            str(i) for i in p[2].get("line_ids") or []))]

    def heard(self, line_id: str, text: str, now: float, when: dt.datetime,
              span: tuple[float, float] | None = None) -> bool:
        """A final line (`span`: its audio seconds). True when there is a window to schedule: it opens or extends one
        (a cue in it, or one it completes with the line before (`I'm` | `Wren Ito.`), never one the line before held
        on its own), *(w22)* or it closed a conversation to be read."""
        if not text.strip():
            return False
        before = self.lines[-1].text if self.lines else ""
        queued = span is not None and self._gap(span[0], now)
        self.count += 1
        line = Heard(line_id, text, when, now, self.count, *(span or (0.0, 0.0)))
        self.lines.append(line)
        found = (cues(text) | (cues(f"{before} {text}") - cues(before) if before else set())) & self.allowed
        if found:
            self.halves |= found
            if self.first_cue is None:
                self.first_cue, self.cue_from, self.cue_when = now, self.count, when
            self.last_cue = now
        if self.quiet is not None and span is not None:
            self.talk.append(line)
            if len(self.talk) >= BOUND_LINES:
                queued = self.close("long", now=now) or queued
        return bool(found) or queued

    def recall(self, line_id: str, text: str, when: dt.datetime, span: tuple[float, float]) -> None:
        """(w22) A line a revived session heard before and no boundary's read has reached: the conversation's again."""
        if self.quiet is None or not text.strip() or span[1] <= self.upto:
            return
        self._gap(span[0])
        self.count += 1
        self.read_upto = self.count                  # no short window takes it up again
        self.talk.append(Heard(line_id, text, when, 0.0, self.count, *span))
        if len(self.talk) >= BOUND_LINES:
            self.close("long")

    def _gap(self, start: float, now: float | None = None) -> bool:
        """(w22) Closes the conversation under way when a line starts `quiet` seconds of audio or more after it."""
        if self.quiet is None or not self.talk or start - max(h.end for h in self.talk) < self.quiet:
            return False
        return self.close("quiet", now=now)

    def pause(self, at: float, cuts: int) -> None:
        """(w22) Off the record at audio second `at`; the words before it are all out once `cuts` STT cuts are done."""
        if self.quiet is not None:
            self.pauses.append((at, cuts))

    def tick(self, audio_now: float, now: float, stt_idle: bool, cuts_done: int) -> bool:
        """(w22) A look while on the record: the conversation before a pause closes once its words are all out; else
        the one under way closes after `quiet` seconds of session audio, the speech-to-text caught up. True when a
        read was queued."""
        if self.quiet is None:
            return False
        queued = False
        while self.pauses and cuts_done >= self.pauses[0][1]:
            queued = self.close("off_record", before=self.pauses.pop(0)[0], now=now) or queued
        if (not self.pauses and self.talk and stt_idle and now - self.talk[-1].at >= self.settle
                and audio_now - max(h.end for h in self.talk) >= self.quiet):
            queued = self.close("quiet", now=now) or queued
        return queued

    def close(self, boundary: str, before: float | None = None, now: float | None = None) -> bool:
        """(w22) The conversation under way (its lines that start before audio second `before`, when given) broke up:
        queued to be read, BOUND_LINES lines a read. With `now`, only while the hour's reads allow: the lines left stay
        the conversation's, for a later boundary; without it (End, a revival) all of them are. True when queued."""
        queued = False
        while now is None or len(self.bound_reads) < BOUND_PER_HOUR or now - self.bound_reads[0] >= 3600:
            lines = sorted((h for h in self.talk if before is None or h.start < before), key=lambda h: (h.start, h.n))
            if not lines:
                break
            part = lines[:BOUND_LINES]
            if self._queue("long" if len(lines) > len(part) else boundary, part):
                queued = True
                if now is not None:
                    self.bound_reads.append(now)
        return queued

    def _queue(self, boundary: str, lines: list[Heard]) -> bool:
        """(w22) Takes `lines` from the conversation under way and queues them to be read whole, in place of any short
        window still open on them. Not queued when short windows (read, or open and still to be) leave nothing worth it:
        under BOUND_MIN_WORDS words not yet read for every half on, and no cue among them that no open window will read.
        True when queued."""
        taken = {h.n for h in lines}
        self.talk = [h for h in self.talk if h.n not in taken]
        earlier, self.tail = self.tail, (tuple(lines[-BOUND_CONTEXT:]) if boundary == "long" else ())
        unread = [h for h in lines if not self.allowed <= self.read_for.get(h.id, frozenset())]
        first_open = None if self.first_cue is None else max(self.read_upto + 1, self.cue_from - 1)
        if sum(len(h.text.split()) for h in unread) < BOUND_MIN_WORDS and not any(
                cues(h.text) & self.allowed - self.read_for.get(h.id, frozenset())
                for h in unread if first_open is None or h.n < first_open):
            return False
        last = max(h.n for h in lines)
        stale = self.first_cue is not None and self.cue_from <= last
        self.read_upto = max(self.read_upto, last)   # no short window takes these lines up as new again
        if stale:
            if self.count > last:                    # lines after the boundary are in: the window stays open for them
                self.cue_from = last + 2
            else:
                self.first_cue, self.last_cue, self.cue_when, self.halves = None, None, None, set()
        self.bound.append(Window(earlier, tuple(lines), frozenset(self.allowed), when=lines[0].when,
                                 boundary=boundary))
        return True

    def _kept_from(self, window: Window) -> tuple[str, ...]:
        ids = {h.id for h in window.lines}
        out = [f"{'Atin owes' if r.get('owner') == 'atin' else 'owed to Atin'}: {r.get('what')}"
               for r in self.kept if ids & set(r.get("line_ids") or [])]
        return tuple(out[-KEPT_MAX:])

    def due_at(self) -> float | None:
        if self.bound:
            return 0.0
        if self.first_cue is None or self.last_cue is None:
            return None
        return min(self.last_cue + SETTLE_S, self.first_cue + MAX_WAIT_S)

    def take(self, now: float, *, force: bool = False) -> Window | None:
        """The window to read, when one is due at `now` (or, `force`, whenever one is open). *(w22)* A conversation
        closed at a boundary is due at once, and goes first."""
        if self.bound:
            self.taken += 1
            window = self.bound.popleft()
            return replace(window, met=tuple(self.weekend.known()[-KNOWN_MAX:]), kept=self._kept_from(window))
        due = self.due_at()
        if due is None or (not force and now < due):
            return None
        # New: from the line before the first cue (a sentence split across two lines), never one read before; before
        # them, up to CONTEXT_S of lines as context.
        # At most WINDOW_LINES from there: a burst (a backlog re-sent after a dropped connection) is read in turn, the
        # rest in a window of its own due at once.
        first_new = max(self.read_upto + 1, self.cue_from - 1)
        new = [h for h in self.lines if h.n >= first_new][:WINDOW_LINES]
        start = new[0].at - CONTEXT_S if new else now
        earlier = [h for h in self.lines if h.n < (new[0].n if new else first_new) and h.at >= start]
        earlier = earlier[-max(0, WINDOW_LINES - len(new)):] if len(new) < WINDOW_LINES else []
        window = Window(tuple(earlier), tuple(new), frozenset(self.halves), tuple(self.weekend.known()[-KNOWN_MAX:]),
                        when=self.cue_when or (new[0].when if new else None))
        rest = [h for h in self.lines if new and h.n > new[-1].n]
        if rest:
            self.read_upto, self.cue_from, self.cue_when = new[-1].n, rest[0].n + 1, rest[0].when
            self.first_cue = self.last_cue = now - SETTLE_S
        else:
            self.read_upto, self.first_cue, self.last_cue, self.halves = self.count, None, None, set()
            self.cue_when = None
        if new:
            self.taken += 1
            for h in window.new:                          # (w22) its context lines were never read for items
                self.read_for[h.id] = self.read_for.get(h.id, frozenset()) | window.halves
        return window if new else None

    def ceiling(self, now: float) -> str | None:
        """Why a card may not show at `now`: `gap` (another went out under CARD_GAP_S ago) or `hour`."""
        if self.cards and now - self.cards[-1] < CARD_GAP_S:
            return "gap"
        recent = [t for t in self.cards if now - t < 3600]
        return "hour" if len(recent) >= CARDS_PER_HOUR else None

    def apply(self, window: Window, reply_text: str | None, now: float, when: dt.datetime, at: str, *,
              error: str | None = None, silence: str | None = None) -> Outcome:
        """What a reply comes to. `silence`: why no card may show now whatever it found (`off_record`, `stopped`)."""
        if error is not None:
            return Outcome([], [], None, None, [], reason="error", reply=reply_text or "")
        reply = read_reply(reply_text or "")
        if reply is None:
            return Outcome([], [], None, None, [], reason="not_json", reply=reply_text or "")
        mets, promises, dropped = items(reply, window, self.cfg.selves)
        stamp = {"at": at, "when": when.isoformat(timespec="seconds"), "day": when.date().isoformat(),
                 "session_id": self.session_id, "line_ids": [h.id for h in window.new]}
        met_rows, carded_mets = [], []
        said = [h.text for h in window.new]

        def stamped(quote: str) -> dict[str, Any]:
            if not window.boundary:
                return stamp
            line, across = _spoken_at(quote, window)      # (w22) a whole conversation: each item at its own words
            return {**stamp, "when": line.when.isoformat(timespec="seconds"), "day": line.when.date().isoformat(),
                    "line_ids": [h.id for h in across]}

        for m in mets:
            m.slug, m.file, m.thin = self.weekend.resolve(m.name, [m.quote, *said])
            before = self.weekend.entries.get(m.slug)
            m.new = before is None
            if before is not None and any(norm(n.get("does", "")) == norm(m.does) for n in before.notes):
                continue                                  # nothing new about them
            again = False
            if window.boundary:                           # (w22) read twice: the same words, or nothing more
                if m.slug in self.met_here and before is not None and (not m.does or any(
                        norm(m.quote) == norm(q) or contains(m.quote, q) or alike(m.quote, q)
                        for q in (str(n.get("quote") or "") for n in before.notes))):
                    continue
                first = folded(m.name)                    # a first name alone, or the whole name after it
                again = any(folded(e.name)[:1] == first[:1] and 1 in (len(first), len(folded(e.name)))
                            for s, e in self.weekend.entries.items() if s in self.met_here and s != m.slug)
                if again and len(first) == 1:
                    continue
            row = {**stamped(m.quote), "name": m.name, "slug": m.slug, "file": m.file, "does": m.does,
                   "quote": m.quote, "card_id": None, "held": None}
            # A card when someone not known before is met here: a stranger, or a file person with only a name.
            if m.slug not in self.met_here and (not m.file or m.thin) and m.new and not again:
                carded_mets.append((m, row))
            else:
                row["held"] = "known"
            self.met_here.add(m.slug)
            self.weekend.add(row)
            met_rows.append(row)
        fresh = []                                        # (w22) never a promise already kept from these words
        for p in promises:
            # A boundary's read is held against every row of its stretch; a short window's only against rows of the
            # very lines its quote is on (a line two reads took), so a thing said again later is kept, as before.
            reach = {h.id for h in (window.lines if window.boundary else _spoken_at(p.quote, window)[1])}
            if any(repeats(p, r, window) for r in self.kept if reach & set(r.get("line_ids") or [])):
                dropped.append({"half": "promises", "reason": "kept_already", "person": p.person, "quote": p.quote})
            else:
                fresh.append(p)
        promises = fresh
        promise_rows = []
        for p in promises:
            self.promises += 1
            p.slug = next((e.slug for e in self.weekend.entries.values() if p.person and folded(e.name) ==
                           folded(p.person)), None)
            promise_rows.append({**stamped(p.quote), "key": f"{self.session_id}/{self.promises}", "person": p.person,
                                 "slug": p.slug, "owner": p.owner, "what": p.what, "quote": p.quote,
                                 "card_id": None, "held": None})
        self.kept += promise_rows
        shown = [("met", m, r) for m, r in carded_mets]
        shown += [("promise", p, r) for p, r in zip(promises, promise_rows, strict=True)]
        if not shown:
            return Outcome(met_rows, promise_rows, None, None, dropped, reply=reply_text or "")
        if window.boundary:                               # (w22) the card's time is its first item's
            when = min(dt.datetime.fromisoformat(r["when"]) for _, _, r in shown)
        held = silence or self.ceiling(now)
        if held is not None:
            for _, _, r in shown:
                r["held"] = held
            if held in ("gap", "off_record"):              # delayed, not dropped: shown when it clears
                self.pending += shown
                self.pending_when = self.pending_when or when
            return Outcome(met_rows, promise_rows, None, held, dropped, reply=reply_text or "")
        return Outcome(met_rows, promise_rows, self._card(now, when, shown), None, dropped, reply=reply_text or "")

    def _card(self, now: float, when: dt.datetime, shown: list[tuple[str, Any, dict[str, Any]]]) -> dict[str, Any]:
        """One card for what was held and what is new: `late` names the held ones, whose rows say `held`."""
        late = self.pending
        items_ = late + shown
        first = self.pending_when or when
        self.pending, self.pending_when = [], None
        self.cards.append(now)
        mets = [m for k, m, _ in items_ if k == "met"]
        promises = [p for k, p, _ in items_ if k == "promise"]
        return {"text": card_text(mets, promises, first),
                "met": [{"slug": m.slug, "name": m.name} for m in mets],
                "promises": [r["key"] for k, _, r in items_ if k == "promise"],
                "late": {"met": [m.slug for k, m, _ in late if k == "met"],
                         "promises": [r["key"] for k, _, r in late if k == "promise"]}}

    def release_due(self) -> float | None:
        """When the held items may show: once the gap since the last card has passed (None: nothing held)."""
        if not self.pending:
            return None
        return self.cards[-1] + CARD_GAP_S if self.cards else 0.0

    def release(self, now: float, *, force: bool = False) -> dict[str, Any] | None:
        """The held items' card, when the ceiling allows it at `now` (`force`, at the stop: the gap aside). Past the
        hour's ceiling they are dropped, as any card would be (their rows keep `held`)."""
        if not self.pending:
            return None
        held = self.ceiling(now)
        if held == "hour":
            self.pending, self.pending_when = [], None
            return None
        if held == "gap" and not force:
            return None
        return self._card(now, self.pending_when or dt.datetime.now(), [])


# --- readers: who reads a window -----------------------------------------------------------------------------------

# (realm, agent, user turn, AI out): (reply text, requests row, error). AI out, a threading.Event the session sets while
# off the record: a request waiting to retry gives up.
Reader = Callable[[str, str, str, threading.Event | None], tuple[str | None, dict[str, Any] | None, str | None]]
# (realm, agent, prompt) -> (reply text, requests.jsonl row or None, error or None). Blocking: run it off the loop.

FAKE_INTRO = re.compile(r"\b(?:I[’']m|I am|my name is)\s+([A-ZÀ-ÖØ-Þ][\w’'-]+(?:\s+[A-ZÀ-ÖØ-Þ][\w’'-]+)?)[.,!]?\s*"
                        r"(?:I\s+(.{3,80}?)(?:[.!?]|$))?")
FAKE_PROMISE = re.compile(r"(I[’']ll (?:send|email|introduce|share|forward) you[^.!?]*|email me[^.!?]*"
                          r"|you should meet [A-Z]\w+)", re.I)


def fake_reader(realm: str, agent: str, text: str,
                out: threading.Event | None = None) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """A reader that needs no model (FAMILIAR_LEDGER_MODEL=fake): `I'm <Name>. I <does>.` is a meeting, `I'll send
    you ...`, `email me ...` and `you should meet <Name>` are promises owed by Atin, read from the new lines only."""
    body = text.split("<transcript>", 1)[-1]
    new = [ln.split("] ", 1)[-1] for ln in body.splitlines() if ln.startswith("[") and "(earlier)" not in ln]
    met, promises = [], []
    for line in new:
        for m in FAKE_INTRO.finditer(line):
            does = m.group(2) or ""
            met.append({"name": m.group(1), "does": does, "quote": m.group(0).strip()})
        for m in FAKE_PROMISE.finditer(line):
            promises.append({"person": "", "owner": "atin", "what": m.group(1).strip(), "quote": m.group(1).strip()})
    return json.dumps({"met": met, "promises": promises}), None, None


def live_reader(cfg: Config) -> Reader:
    """A reader that asks FAMILIAR_LEDGER_MODEL with the session agent's canon as the system prompt, verbatim, and the
    window in the user turn; each call is a requests.jsonl row (`trigger` and `step` `ledger`)."""
    from familiar import canon as fcanon
    from familiar import listener as flistener

    state: dict[str, Any] = {}

    def read(realm: str, agent: str, text: str,
             out: threading.Event | None = None) -> tuple[str | None, dict[str, Any] | None, str | None]:
        if "client" not in state:
            state["client"] = flistener._client()
        backend = flistener.LiveBackend(state["client"], cfg.model)   # one per read: its session's AI out
        if out is not None:
            backend.out = out
        canon = state.get(agent) or fcanon.load(fcanon.resolve_canon(realm, agent=agent))
        state[agent] = canon
        config = fcanon.ListenerConfig(model=cfg.model, effort=cfg.effort, max_output_tokens=MAX_OUTPUT)
        request = flistener.hour_cache(fcanon.build(canon, [{"role": "user", "content": text}], config))
        for message in request["messages"]:               # (w22) no read sees this turn again: only the canon is
            for block in message["content"] if isinstance(message["content"], list) else []:      # cached, an hour
                block.pop("cache_control", None)
        at, t0 = _now_local(), time.monotonic()
        answer = backend.call(request, CALL_WITHIN)
        usage = {k: int((answer.usage or {}).get(k) or 0) for k in flistener.USAGE_KEYS}
        row = {"at": at, "model": cfg.model, "trigger": TRIGGER, "step": TRIGGER, **usage,
               "usd": flistener.est_usd(cfg.model, usage, flistener.priced_usage(request, usage)),
               "card_id": None, "proposal_id": None, "listener_id": None,
               "system_sha256": fcanon.system_sha256(canon), "latency_s": round(time.monotonic() - t0, 3),
               "ok": answer.ok, "tools": []}
        return (answer.text if answer.ok else None), row, (None if answer.ok else (answer.reason or "error"))

    return read


def reader(cfg: Config) -> Reader | None:
    if not cfg.on:
        return None
    return fake_reader if cfg.model == FAKE else live_reader(cfg)


def _now_local() -> str:
    from familiar.protocol import now_local
    return now_local()


# --- reading the record --------------------------------------------------------------------------------------------

def _sessions(home: Path, realm: str) -> list[Path]:
    root = home / realm / "sessions"
    return sorted(p for p in root.glob("*/*") if p.is_dir()) if root.exists() else []


def _released(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """The cards that showed held items later (`ledger.jsonl` rows with `released`): promise key and met slug to the
    card's id."""
    keys: dict[str, str] = {}
    slugs: dict[str, str] = {}
    for row in read_jsonl(path / READS_FILE):
        card_id = row.get("released")
        if card_id:
            keys.update({str(k): card_id for k in row.get("promises") or []})
            slugs.update({str(k): card_id for k in row.get("met") or []})
    return keys, slugs


def _shown(row: dict[str, Any], card_id: str | None) -> dict[str, Any]:
    if card_id and row.get("card_id") is None and row.get("held") in ("gap", "off_record"):
        return {**row, "card_id": card_id, "held": None}
    return row


def promise_rows(home: Path, realm: str, day: str | None = None, also: bool = False) -> list[dict[str, Any]]:
    """Every promise of the realm (of `day`, the clock's local date when it was heard), oldest first, each with its
    `realm`; and each line Atin approved when he left his card (`leave.jsonl`, `source` `leave`). *(w13 My Card)* A card
    left with the head alone (nothing heard, offline, past the ceiling) promised nothing: it is not one. *(w18)* And
    each follow-up of the session's conversation digest that neither holds (`source` `digest`). One that a ledger row
    or a card left, heard inside its conversation, holds already, whatever its day (`conversations.heard_in` and
    `cover`: the same side, the same person), is never a promise of its own: with `also` it is listed in that row's
    `also_heard`, else not at all (drafts read without)."""
    from familiar import conversations
    from familiar.leave import body, shown

    out = []
    for path in _sessions(home, realm):
        keys, _ = _released(path)
        every, here = [], []
        for row in read_jsonl(path / PROMISES_FILE):
            every.append({**_shown(row, keys.get(str(row.get("key")))), "realm": realm, "source": "heard"})
            if day is None or row.get("day") == day:
                here.append(every[-1])
        for n, row in enumerate(shown(path), 1):            # (W14 Leave) one card left: its newest showing
            line = str(row.get("line") or "").strip()
            at = str(row.get("at") or "")
            if not body(line):
                continue
            every.append({"key": f"{path.name}/leave-{row.get('ref') or n}", "when": at, "day": at[:10],
                          "session_id": path.name,
                          "person": str(row.get("with") or ""), "slug": None, "owner": "atin", "what": line,
                          "quote": line, "card_id": None, "held": None, "realm": realm, "source": "leave"})
            if day is None or at.startswith(day):
                here.append(every[-1])
        # (w18) The conversation digest's follow-ups: a promise of their own only where the ledger and the cards left
        # hold none for that person and side (the Merge Captain's cut on 5c5b350d); else also heard, under that row.
        digest = conversations.promise_rows(path, realm, day, every)
        if also:
            listed = {str(r.get("key")): r for r in here}
            for d in digest:
                if d.get("also") is not None and str(d["also"]) in listed:
                    listed[str(d["also"])].setdefault("also_heard", []).append(d)
        out += here + [d for d in digest if d.get("also") is None]
    return sorted(out, key=lambda r: str(r.get("when") or ""))


def met_rows(home: Path, realm: str, day: str | None = None) -> list[dict[str, Any]]:
    """Every meeting of the realm (of `day`), oldest first, each with its `realm`: the sessions' `met.jsonl` rows and
    the manual rows of `familiar met add` (`source` `manual`, with `by` and `note`). *(w18)* And the people a
    session's conversation digest heard named surely, not met already that session nor added by hand that day
    (`source` `digest`)."""
    from familiar import conversations

    out = []
    manual = [{**r, "realm": realm} for r in manual_rows(home / realm, day)]
    by_hand = {(str(r.get("day")), str(r.get("slug"))) for r in manual}
    for path in _sessions(home, realm):
        _, slugs = _released(path)
        here = [{**_shown(r, slugs.get(str(r.get("slug")))), "realm": realm} for r in read_jsonl(path / MET_FILE)
                if day is None or r.get("day") == day]
        # (w18) The people the conversation digest heard named, once each, past those met already.
        known = {str(r.get("slug")) for r in here}
        out += here + [r for r in conversations.met_rows(path, realm, day, known)
                       if (str(r.get("day")), str(r.get("slug"))) not in by_hand]
    out += manual
    return sorted(out, key=lambda r: str(r.get("when") or ""))


# --- `familiar met add` ---------------------------------------------------------------------------------------------

def manual_path(root: Path, day: str) -> Path:
    """The manual rows of one day in a realm folder."""
    return root / MANUAL_DIR / f"{day}.jsonl"


def manual_rows(root: Path, day: str | None = None) -> list[dict[str, Any]]:
    """The rows `familiar met add` wrote in a realm folder (of `day`), oldest day first."""
    paths = [manual_path(root, day)] if day else sorted((root / MANUAL_DIR).glob("*.jsonl"))
    return [r for path in paths for r in read_jsonl(path) if day is None or r.get("day") == day]


def file_people_named(people: fpeople.People | None, name: str) -> list[dict[str, Any]]:
    """The people file's entries a typed name names: the entry whose slug it is exactly; else every entry whose whole
    name it is (case, accents and punctuation aside; an attendee's also without asides), attendees and agents
    included. No speech rules."""
    everyone = people.people if people is not None else []
    typed, key = name.strip(), folded(name)
    by_slug = [p for p in everyone if str(p.get("slug") or "") == typed]
    if by_slug:
        return by_slug
    return [p for p in everyone if key and key in (folded(str(p.get("name") or "")),
                                                   folded(fpeople._said_name(str(p.get("name") or ""))))]


def add_manual(root: Path, name: str, slug: str, file: bool, when: dt.datetime, at: str, *, note: str | None = None,
               by: str | None = None, keep_when: bool = False) -> tuple[str, dict[str, Any], Path]:
    """A manual meeting (`familiar met add`) in the realm folder `root`: one row per slug per day, in that day's file.
    A slug the day's file has already is rewritten in place (the whole file to a temporary one, then put in its
    place): `at` new, `note` (and `does`) and `by` new where given, `when` new unless `keep_when`. Returns `added` or
    `updated`, the row and the file. A lock on the folder keeps two at once from both adding."""
    day = when.date().isoformat()
    path = manual_path(root, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read_jsonl(path)
        old = next((r for r in rows if r.get("slug") == slug), None)
        if old is None:
            row = {"at": at, "when": when.isoformat(timespec="seconds"), "day": day, "name": name, "slug": slug,
                   "file": file, "does": note or "", "quote": "", "card_id": None, "held": None, "session_id": None,
                   "line_ids": [], "source": MANUAL, "by": by or MANUAL, "note": note or ""}
            append_jsonl(path, row)
            return "added", row, path
        if note is None:
            note = str(old.get("note") or "")
        row = {**old, "at": at, "when": old.get("when") if keep_when else when.isoformat(timespec="seconds"),
               "by": by or old.get("by") or MANUAL, "note": note, "does": note}
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("".join(json.dumps(row if r is old else r, ensure_ascii=False) + "\n" for r in rows),
                       encoding="utf-8")
        os.replace(tmp, path)
        return "updated", row, path


READ_CAP = 8000  # characters of a reply kept in ledger.jsonl


def write_rows(session_path: Path, outcome: Outcome, window: Window | None = None, at: str = "",
               model: str = "") -> None:
    """The rows of one read: its record in ledger.jsonl (always), then its meetings and promises."""
    if window is not None:
        append_jsonl(session_path / READS_FILE, {
            "at": at, "model": model, "halves": sorted(window.halves), "line_ids": [h.id for h in window.new],
            "earlier_ids": [h.id for h in window.earlier], "reason": outcome.reason, "reply": outcome.reply[:READ_CAP],
            "met": len(outcome.met_rows), "promises": len(outcome.promise_rows), "dropped": outcome.dropped,
            "held": outcome.held, **({"boundary": window.boundary} if window.boundary else {})})
    for row in outcome.met_rows:
        append_jsonl(session_path / MET_FILE, row)
    for row in outcome.promise_rows:
        append_jsonl(session_path / PROMISES_FILE, row)


def without(window: Window, ids: set[str]) -> Window | None:
    """(w22) A boundary's window less the lines since claimed as his words to the app; None when none is left."""
    new = tuple(h for h in window.new if h.id not in ids)
    return replace(window, earlier=tuple(h for h in window.earlier if h.id not in ids), new=new) if new else None


def today() -> str:
    return fclock.today()
