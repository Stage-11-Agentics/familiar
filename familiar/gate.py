"""(w13) Jev beside the deciding model.

Jev (`familiar.jev`) looks at every final transcript line. When its gate opens, at the first pause or GATE_WAIT_S
later, two models read the turn at once: the deciding model writes a quick card that shows first, and the writer's
(the composer's model) takes its place when it comes. Who may put a card up is `decide_by`:

  model  the deciding model at its pauses, as without this module; Jev looks and is only logged
  jev    Jev's gate, then the writer; the deciding model is asked at its own pauses, in a conversation of its own,
         and is only logged
  both   either: the deciding model at its pauses and the gate between them, in one conversation, one card spacing

Every look and every decision is a row of decisions.jsonl (`engines.Reply.decision`, `engines.Decision`; the server
writes the file). `familiar compare` reads it.

Nothing here is loaded unless `jev.make` returns a client (FAMILIAR_JEV on and its key found; Jev's client is not
included in this release, so never): `listener.make_listener` then returns a `GatedListener`, else today's
`SessionListener`. `Engine` itself is not changed: `GatedEngine` adds one trigger.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from familiar import canon as fcanon
from familiar import engines
from familiar import jev as fjev
from familiar import mixer as fmixer
from familiar import people as fpeople
from familiar import research as fresearch
from familiar import safety as fsafety
from familiar import speakers as fspeakers
from familiar.listener import (
    MAX_WORDS,
    PROMPT_LIMIT,
    REJECTED,
    SAY,
    USAGE_KEYS,
    Answer,
    Backend,
    Engine,
    Folder,
    SessionListener,
    failed,
    failure,
    live_backends,
    log,
    make_engine,
    parse_reply,
    read_reply,
    reply_text,
    unshown,
)
from familiar.protocol import (
    DECIDE_BY,
    DEEP,
    DIRECT,
    HELP,
    HIGHLIGHT,
    ROOM_LONG_WORDS,
    now_local,
    proposal_valid,
    would_say_card,
)
from familiar.store import DECISIONS, spend_summary
from hearth.config import EFFORTS

GATE = "gate"                 # the trigger of a request begun because Jev's gate opened
LINE, PAIR = "line", "pair"   # Jev's looks: at a new line; over the words the deciding model reads at its own request
OWN = ("pause", "interval")   # the deciding model's own triggers
PRIVATE = "private"           # the trigger of the notice that asks whether to go off the record
QUICK = "quick"               # the step of the deciding model's quick card at a gate
WRITE = "write"               # the step of the writer's call at a gate
LOOK = "gate"                 # the step of Jev's call in requests.jsonl
GATE_WAIT_S = 5.0             # an open gate asks the writer at the first pause, or this long after it opened
GATE_KEEP_S = 60.0            # an open that has waited this long (for the card spacing, mostly) is let go
WRITE_WITHIN_S = 12.0         # the writer's bound at a gate: later than this its card no longer takes the quick one's
QUICK_WITHIN_S = 6.0          # the quick card's bound: later than this it is no stand-in for the writer's
LINES_KEPT_S = fjev.WINDOW_S + fjev.EARLIER_S + 60.0   # audio seconds of final lines kept for what Jev reads
CARDS_KEPT = 8                # shown cards remembered here; Jev is sent the last `jev.CARDS_KEPT` of them
CLAIMED_KEPT = 200   # (w12) claimed lines remembered, as the engine's own
SHADOW_END_S = 5.0            # at the session's end, how long a shadow's request under way is waited for
LOOK_WITHIN_S = fjev.WITHIN_S + 0.5   # a look that has not come back by now counts as late, whatever the client does
OFF = ("off", "0", "false", "no")
PRIVATE_AT = 0.25             # Jev's `private` score from which, with an ask in the words below, Atin is asked
PRIVATE_BARE_AT = 0.60        # (d3) and from which, with only the bare words (`asks_bare`), he is asked
PRIVATE_GAP_S = 300.0         # he is asked at most once in this long
PRIVATE_ASK = "Someone asked to keep that off the record. Go off the record?"
# Jev's `private` alone scored 0.85 and up on four ordinary lines of 39 (a talk's opening among them), so the ask
# needs the words. *(d3)* And the words must be an ask, not a mention: on Saturday the bare phrase fired on an offer
# to go off the record, a report that they had, and an adjective used of something else (three prompts, all false),
# and missed the moment someone raised being recorded, when Jev scored 0.30 to 0.48. So the form decides
# (`asks_private`), and Jev's score is a low bar the words must also clear, never the trigger.
_LEAD = r"(?:(?:and|so|but|now|okay|ok|oh|um|uh|well|yeah|also|just|look|listen|hey|alright|actually|honestly)\W+)*"
_YOU = r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|please\s+)?"
_ADV = r"(?:(?:all|just|strictly|totally|completely|entirely|purely|very\s+much|really)\s+)?"
_THIS = (r"(?:(?:this|that)(?:\s+(?:whole\s+)?(?:(?:next|last)\s+)?(?:conversation|chat|talk|discussion|exchange|story|"
         r"meeting|call|part|bit|one))?|it|all\s+(?:of\s+)?(?:this|that)|(?:the|our)\s+conversation|"
         r"the\s+next\s+(?:part|bit)|the\s+rest(?:\s+of\s+(?:this|it|the\s+conversation))?|"
         r"what\s+i(?:'m|\s+am)\s+(?:about\s+to\s+(?:say|tell\s+you)|(?:going\s+to|gonna)\s+(?:say|tell\s+you)|saying|"
         r"telling\s+you))")
_NOUN_AFTER = (r"(?!\s+(?:conversations?|chats?|talks?|mode|button|setting|meetings?|stuff|thing|option|switch|"
               r"sessions?|comments?|remarks?|briefings?|means|is\s+a)\b)")
# Off the record as a state: unambiguous wherever the clause goes on ("this is off the record because ..."), but
# reassurance ("it's all off the record anyway") is not an ask.
_STRONG = (r"(?:off\s+the\s+record|not\s+for\s+(?:sharing|the\s+record|publication|the\s+transcript))"
           rf"{_NOUN_AFTER}(?!\s+anyway\b)")
_BETWEEN = r"between\s+(?:us|you\s+and\s+me|ourselves)"
_RECORD = rf"(?:{_STRONG}|{_BETWEEN})"
# The clause ends there, or gives its reason: "this is confidential, because ...", never "this is private property".
_END = (r"(?=\s*(?:(?:please|now|ok|okay|right|though|too|for\s+now|from\s+here(?:\s+on)?)\s*)?$|"
        r"\s+(?:because|but|so)\b)")
_QUIET = rf"(?:confidential|private)(?:\s+(?:information|stuff|material))?{_END}"
_OFF = rf"(?:{_RECORD}|{_QUIET})"
_KEPT_AS = (rf"(?:{_ADV}{_RECORD}|{_ADV}(?:confidential|private|quiet)(?=\s*$|\s+(?:until|for\s+now|please|from|"
            r"between|because|but|so|okay|ok|right|though)\b)|to\s+yoursel(?:f|ves)|out\s+of\s+(?:the\s+)?"
            r"(?:record|transcript|notes))")   # never "keep it private by default"
_IS = r"(?:'s|\s+(?:is|stays|should\s+(?:be|stay)|has\s+to\s+(?:be|stay)|needs\s+to\s+(?:be|stay)))\s+"
# What not to do with it: the verb takes this, me, what was said, or ends the clause (never "don't share your
# password").
# (Merge's verifier at 231889df) A verb of not keeping takes any object ("our conversation", "what I'm about to tell
# you", "a word of this", "my name") but the few that make it advice: never "don't share your password", "never
# repeat the same mistake", "don't repeat yourself", "never quote statistics", "don't repeat that mistake".
_NOT_ASKED = (r"(?:your|yours|yourself|yourselves|the\s+same|statistics|(?:a|the|that|this)\s+mistakes?|"
              r"(?:a|the)\s+(?:same\s+)?error)\b")
_NOT_KEPT = (r"(?:(?:repeat|share|record|quote|post|tweet|publish)\b(?!\s+" + _NOT_ASKED + r")|"
             r"write\s+(?:this|that|it)\s+down|tell\s+(?:anyone|anybody|a\s+soul|people))")
_HERE = r"(?=\s*$|\s*[.!?,;]|\s+(?:right\s+now|now|here|too|please)\b)"   # the remark or ask ends there
_ERASED = (r"(?:delete|erase|cut|remove|scrub|scratch)\s+(?:this|that|it)(?:\s+(?:bit|part))?"
           r"(?=\s*$|\s+(?:please|for\s+me|from|now|too|out|as\s+well)\b)")
_MIC_OFF = r"(?:off\s+(?:the\s+)?(?:recording|recorder|mic)|(?:the\s+)?(?:recording|recorder|mic)\s+off)\b"
# Each form is matched at the start of a clause (after a few lead words): what someone says when they ask.
# (Merge's verifier, train 91: 's written onto its word, intensifiers, every keep phrase, a reason after it.)
PRIVATE_FORMS = [re.compile(_LEAD + form, re.IGNORECASE) for form in (
    rf"{_ADV}{_STRONG}",
    rf"(?:confidentially|{_BETWEEN})\s*(?:though\s*)?$",
    rf"{_YOU}(?:do\s+not|don'?t|never)\s+{_NOT_KEPT}\b",
    rf"{_YOU}keep\s+{_THIS}\s+{_KEPT_AS}",
    rf"{_THIS}{_IS}{_ADV}{_STRONG}",
    rf"{_THIS}{_IS}{_ADV}{_BETWEEN}{_END}",               # never "it's between us and them"
    rf"{_THIS}{_IS}{_ADV}{_QUIET}",
    rf"{_THIS}\s+was\s+{_ADV}{_RECORD}{_END}",            # "that was off the record", never "... last time"
    r"(?:can|could|shall|should|may)\s+we\s+(?:please\s+)?(?:go|be|stay)\s+off\s+the\s+record",
    rf"(?:can|could|shall|should|may)\s+we\s+(?:please\s+)?keep\s+{_THIS}\s+{_KEPT_AS}",
    r"(?:can|could|shall|should|may)\s+we\s+(?:please\s+)?(?:stop|pause|not)\s+(?:the\s+)?record",
    r"let'?s\s+(?:go|stay)\s+off\s+the\s+record",
    rf"let'?s\s+keep\s+{_THIS}\s+{_KEPT_AS}",
    # (Astra at 61e3ca77) asking for one: "can we have an off the record conversation?", "let's have an off the
    # record chat", "I'd like a word off the record"
    r"(?:(?:can|could|shall|should|may)\s+(?:we|i)\s+(?:please\s+)?|let'?s\s+|i(?:'d|\s+would)\s+like\s+(?:to\s+)?)"
    r"(?:have|do|get|grab)?\s*an?\s+(?:(?:\w+\s+){0,2}off[\s-]the[\s-]record\s+(?:conversation|chat|talk|word|minute)|"
    r"(?:conversation|chat|talk|word|minute)\s+off\s+the\s+record)\b",
    rf"(?:can|could|may)\s+{_THIS}\s+(?:be|stay)\s+{_ADV}{_OFF}",
    rf"i\s+(?:want|need)\s+{_THIS}\s+(?:to\s+(?:be|stay)\s+)?{_ADV}{_RECORD}",
    r"i(?:'d|\s+would)?\s+(?:need|want|have|like|got)\s+to\s+(?:go|be|stay)\s+off\s+the\s+record",   # Astra, 32821803
    rf"{_YOU}treat\s+{_THIS}\s+as\s+{_ADV}(?:confidential|private|off\s+the\s+record)",
    rf"i(?:'d|\s+would)\s+(?:rather|prefer|like)\s+(?:to\s+)?(?:go\s+|be\s+|stay\s+|keep\s+{_THIS}\s+)?"
    r"(?:off\s+the\s+record|not\s+(?:to\s+)?be\s+recorded|(?:this|that|it)\s+(?:not\s+be|wasn'?t|weren'?t)\s+recorded|"
    r"you\s+didn'?t\s+record)",
    rf"i(?:'d|\s+would)\s+appreciate\s+(?:it\s+)?if\s+you\s+(?:kept|keep|could\s+keep)\s+{_THIS}\s+{_KEPT_AS}",
    r"i\s+(?:don'?t|do\s+not)\s+want\s+(?:this|that|it|me|to\s+be)\s+(?:to\s+be\s+)?(?:recorded|on\s+the\s+record|in\s+"
    r"the\s+(?:transcript|notes|record))",
    r"(?:i(?:'ll|\s+will)\s+say\s+(?:this|that|it)|i(?:'m|\s+am)\s+(?:going\s+to|gonna)\s+go|"
    r"i(?:'m|\s+am)\s+telling\s+you\s+(?:this|that)|speaking)\s+off\s+the\s+record",
    rf"{_YOU}(?:stop|pause)\s+(?:the\s+)?recording(?:\s+(?:this|me|us|my\s+\w+|for\s+(?:a|now)\b[^,.!?]*))?{_HERE}",
    rf"{_YOU}turn\s+{_MIC_OFF}",
    rf"(?:would\s+you\s+)?mind\s+turning\s+{_MIC_OFF}",
    rf"(?:can|could|would)\s+you\s+(?:please\s+)?(?:not\s+record|{_ERASED})",
    rf"please\s+{_ERASED}",
    rf"you(?:'re|\s+are)\s+recording\s+(?:this|me|us|everything|all\s+(?:of\s+)?(?:this|that)){_HERE}",
    r"(?:are|were)\s+you\s+recording\s+(?:this|me|us|everything|right\s+now|now)",
    r"is\s+(?:this|that|it|everything)\s+(?:being\s+recorded|recorded|on\s+the\s+record)(?=\s*$|\s+(?:right\s+)?now\b)",
)]
# A few forms that ask wherever they stand in a clause: "no idea how, but if you could erase that bit", "hang on,
# so you're recording us?".
PRIVATE_ANYWHERE = re.compile(rf"\bif\s+you\s+(?:can|could)\s+{_ERASED}|"
                              rf"\byou(?:'re|\s+are)\s+recording\s+(?:this|me|us|everything)\b{_HERE}", re.IGNORECASE)
# A clause ends at punctuation or at a transcript line's end: lines often come with none (Merge's verifier at
# 231889df: "We can talk about that later" then "Please stop recording").
_CLAUSES = re.compile(r"[^.!?…,;:–—\n]+")
_SENTENCE_END = re.compile(r"[.!?…\n]")
# Reported speech: after "said", "told" ... or "she was like", never the filler "like" ("so, um, like, off the
# record?"), and only within its own sentence ("I understand what you're saying. Please don't record this." asks).
_REPORTED = re.compile(r"\b(?:said|says|saying|told|tells|asked|wrote|goes|went|(?:was|were|is|'s|am|'m)\s+like)\W*$",
                       re.IGNORECASE)


def _reported(text: str, at: int) -> bool:
    """Whether what begins at `at` is reported speech: the words before it in its sentence end on a verb of saying.
    Only the last 60 characters are read, so a long window costs no more per clause than a short one."""
    before = text[max(0, at - 60):at].rstrip(" ,;:\"'“”")
    return bool(_REPORTED.search(_SENTENCE_END.split(before)[-1]))


def asks_private(text: str) -> bool:
    """*(d3)* Whether `text` holds someone asking not to be recorded (or not to be shared), in their own words: an
    ask, a declaration that what follows is off the record, or a remark that they are being recorded. A mention is
    none: an offer ("it's one tap to go off the record"), a report ("we went off the record last week"), a word used
    of something else ("a confidential format"), reported speech ("she said, off the record"). Lines of a transcript
    window are joined with line breaks, each a clause's end."""
    text = (text or "").replace("’", "'")
    for m in _CLAUSES.finditer(text):
        clause = m.group()
        if _reported(text, m.start()):
            continue
        if any(form.match(clause.strip()) for form in PRIVATE_FORMS):
            return True
    return any(not _reported(text, m.start()) for m in PRIVATE_ANYWHERE.finditer(text))


# (d3; the Merge Captain's rulings, Sun Dec 6, 1:12 AM and 2 AM) The forms above are the first tier; the second is
# main's own condition, unchanged: its bare words anywhere in its space-joined window, at its own bar
# (PRIVATE_BARE_AT). Six rounds of fresh sets found a mention veto eating real asks, so the backstop has none: it
# never misses an ask main catches, and the forms only add offers. Cutting main's own false prompts waits until
# after the conference, with the verifiers' sets as the bench.
PRIVATE_WORDS = re.compile(
    r"off the record|between us|confidential|not for (?:sharing|the record|publication)|"
    r"(?:do not|don'?t|please don'?t|never) (?:repeat|share|record|quote|post|tell)|"
    r"keep (?:this|that|it) (?:private|quiet|between|to yoursel)|stop (?:the )?recording|not be(?:ing)? recorded",
    re.IGNORECASE)


def asks_bare(text: str) -> bool:
    """*(d3)* The backstop: main's condition exactly, its bare words (`PRIVATE_WORDS`) anywhere in the text as main
    reads it (the window's lines joined by spaces, curly apostrophes and all)."""
    return bool(PRIVATE_WORDS.search(text or ""))

# Why the writer is asked, by Jev's own choice: one clause of the note below.
WHY = {
    "unsure_fact": "someone seemed unsure of a specific fact, or two people disagreed about one",
    "open_question": "someone asked a question about the subject and nobody answered it",
    "invites_question": "a speaker asked for questions, or left one open for the audience",
    "worth_keeping": "someone recommended a specific thing to follow up on, or people agreed on a next step",
    "asked_assistant": "someone seemed to speak to you directly",
}
GATE_NOTE = ("[familiar: you are asked now, without waiting for a long pause, because a fast first reader marked the "
             "last lines: {why}. It reads only the last minute and is often wrong. Reply as the frame says: the card, "
             "if one would help him now; otherwise NOTHING.]")


def decide_by() -> str:
    """FAMILIAR_DECIDE_BY: who decides when nothing else says (default `model`)."""
    value = (os.environ.get("FAMILIAR_DECIDE_BY") or DECIDE_BY[0]).strip().lower()
    if value not in DECIDE_BY:
        raise ValueError(f"FAMILIAR_DECIDE_BY must be one of {', '.join(DECIDE_BY)}: {value!r}")
    return value


def quick_effort() -> str:
    """FAMILIAR_JEV_QUICK_EFFORT: the deciding model's effort for its quick card at a gate. Default `low`: the card is
    there to be first, and at the deploy's `medium` the model took 1.5 to 5.5 s over a real session, longer than
    the writer."""
    value = (os.environ.get("FAMILIAR_JEV_QUICK_EFFORT") or "low").strip().lower()
    if value not in EFFORTS:
        raise ValueError(f"FAMILIAR_JEV_QUICK_EFFORT must be one of {', '.join(EFFORTS)}: {value!r}")
    return value


def shadowing() -> bool:
    """FAMILIAR_SHADOW: whether the lane that does not decide is asked anyway and logged (default on)."""
    return (os.environ.get("FAMILIAR_SHADOW") or "on").strip().lower() not in OFF


WRITER_CACHE = "FAMILIAR_WRITER_CACHE"
BREAKPOINTS_MAX = 4           # the API's limit on cache breakpoints in one request


def writer_cache() -> bool:
    """(w19) FAMILIAR_WRITER_CACHE `on`: the writer's request at a gate reads the conversation up to its previous
    request from the cache (`anchored`). Anything else, or unset: today's request, byte for byte."""
    return (os.environ.get(WRITER_CACHE) or "").strip().lower() == "on"


def breakpoints(request: dict) -> int:
    """How many cache breakpoints a request carries."""
    blocks = list(request.get("system") or [])
    for message in request.get("messages") or []:
        if isinstance(message.get("content"), list):
            blocks += message["content"]
    return sum(1 for b in blocks if isinstance(b, dict) and "cache_control" in b)


def anchored(request: dict, at: int | None) -> dict:
    """(w19) The writer's request with one more cache breakpoint, on the last block of message `at`: the user turn
    where its previous request put its last one. The writer is asked only at a gate, a few times an hour, and the
    deciding model adds three blocks to the conversation at each of its pauses; the API looks back at most 20 blocks
    from a breakpoint for an earlier entry, so after seven of them the newest turn's breakpoint finds only the canon,
    and the whole conversation was written to the cache again at every gate (an hour's entry, at twice the input
    price). A breakpoint on the very block it wrote last time reads all of that from the cache instead, and the
    newest turn's writes only what came after. Kept for an hour, as the request's others are. The request is copied
    where it changes, never the engine's conversation; returned as it was when `at` names no user turn, or the
    request has no breakpoint left."""
    messages = request.get("messages") or []
    if at is None or not 0 <= at < len(messages) or messages[at].get("role") != "user":
        return request
    content = messages[at].get("content")
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else [dict(b) for b in content or []]
    if not blocks or "cache_control" in blocks[-1] or breakpoints(request) >= BREAKPOINTS_MAX:
        return request
    blocks[-1]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}
    out = list(messages)
    out[at] = {**messages[at], "content": blocks}
    return {**request, "messages": out}


def gate_note(choice: str | None) -> str:
    return GATE_NOTE.format(why=WHY.get(choice or "", "something there may be worth a card"))


def decision(by: str, role: str, trigger: str, audio_end: float, *, model: str | None, choice: str,
             text: str | None = None, pair: str | None = None, gate: dict | None = None, held: str | None = None,
             reason: str | None = None, latency_s: float = 0.0, usd: float = 0.0, waited_s: float | None = None,
             fallback: bool = False, shown: bool | None = None, step: str | None = None,
             look_s: float | None = None, safety: dict | None = None) -> dict[str, Any]:
    """The listener's part of a decisions.jsonl row (PROTOCOL.md w13). The server adds `at` and the ids, and for a
    request that could show something, `shown` and the final `held`."""
    row: dict[str, Any] = {"by": by, "role": role, "trigger": trigger, "audio_end": round(audio_end, 2), "pair": pair,
                           "model": model, "choice": choice, "text": text, "gate": gate, "held": held,
                           "latency_s": round(latency_s, 2), "usd": round(usd, 6)}
    if shown is not None:
        row["shown"] = shown
    if step:
        row["step"] = step
    if reason:
        row["reason"] = reason
    if waited_s is not None:
        row["waited_s"] = round(waited_s, 2)
    if look_s is not None:
        row["look_s"] = round(look_s, 2)
    if fallback:
        row["fallback"] = True
    if safety:                                            # (d1) a safety card: how it was screened (`familiar.safety`)
        row["safety"] = safety
    return row


def look_row(look: fjev.Look, trigger: str, at: str, model: str) -> dict[str, Any] | None:
    """A look's requests.jsonl row, in the shape of a model call's; None when nothing reached Jev."""
    usage = look.usage or {}
    if not look.ok and not any(usage.values()):
        return None
    counts = {k: int(usage.get(k) or 0) for k in USAGE_KEYS}
    return {"at": at, "model": look.model or model, "trigger": trigger, "step": LOOK, **counts,
            "usd": round(look.usd, 6), "latency_s": look.latency_s, "ok": look.ok, "system_sha256": None, "tools": []}


def wanted(reply: engines.Reply) -> tuple[str, str | None]:
    """What a request's model chose, shown or not: (a card kind, `say`, `nothing` or `error`, and its text)."""
    if reply.card:
        return str(reply.card.get("kind")), str(reply.card.get("text") or "")
    if reply.proposal:
        return SAY, str(reply.proposal.get("text") or "")
    for miss in reply.unshown:                            # held back, late or replaced: it still chose it
        parsed = parse_reply(str(miss.get("text") or ""))
        if parsed:
            return parsed
    return ("error", None) if reply.error else (fjev.NOTHING, None)


def for_writer(messages: list[dict]) -> list[dict]:
    """(w22 D1) The writer's own copy of a gate request's conversation: its newest user turn ends with how long the
    writer's card may run (`canon.WRITER_NOTE`). The conversation keeps this copy whichever reply stands, so a later
    request replays the turn the writer read and its cache holds (w19)."""
    at = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    content = messages[at]["content"]
    noted = (f"{content}\n\n{fcanon.WRITER_NOTE}" if isinstance(content, str)
             else [*content, {"type": "text", "text": fcanon.WRITER_NOTE}])
    return [*messages[:at], {**messages[at], "content": noted}, *messages[at + 1:]]


def card_of(read: tuple[str, str]) -> dict[str, Any]:
    """The card of a gate reply's (kind, text); (w22 D1) one only the writer's lane holds is marked `room_long`."""
    long_one = len(read[1].split()) >= MAX_WORDS
    return {"kind": read[0], "text": read[1], **({"room_long": True} if long_one else {})}


def spread(rows: list[dict]) -> dict[str, Any]:
    """A reply's calls as `engines.Reply` takes them: the first, those between, the last."""
    return {"request": rows[0] if rows else None, "steps": tuple(rows[1:-1]),
            "compose": rows[-1] if len(rows) > 1 else None}


# --- the engine -----------------------------------------------------------------------------------------------

@dataclass
class Open:
    """A gate Jev opened: it waits for its moment, then the writer is asked."""

    at: float                    # the listener's clock when it opened
    look: fjev.Look
    audio_end: float             # the session audio the look read up to
    first: float | None = None   # when the first of a run of opens opened (each replaced the one before), else `at`
    asked: float | None = None   # the listener's clock when the models were asked
    began: float | None = None   # time.monotonic() then: a failed request's retry wait counts from when it failed
    again: bool = False          # put back because a typed line was answered first: asked whatever was read since
    prior: Open | None = None    # (w12) the open this one replaced, one deep: it waits again if this one is claimed

    @property
    def kind(self) -> str:
        return self.look.kind or "comment"


class GatedEngine(Engine):
    """Today's engine with one more trigger, `gate`: Jev's gate opened, so the writer reads the new turn, told why.
    `own` says whether the deciding model's own triggers (pause, interval) count."""

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        self.own = True
        self.gated = True                                 # Jev's opens are asked about: not once the model is alone
        self.opened: Open | None = None                   # waiting for its moment
        self.asking: Open | None = None                   # the one the request under way answers
        self.dropped: list[tuple[Open, str]] = []         # opens that ended with nobody asked, and why
        self.heard_to = 0.0                               # the audio the lines heard so far end at
        # The audio up to which an open asks nobody: a gate request read those words, or a request of the deciding
        # model's own made a card of them.
        self.read_to = 0.0
        self.read_before = 0.0                            # `read_to` before the gate request under way, if it fails
        writes = self.composer is not None and self.compose_config is not None
        self.writer: Backend = self.composer if writes else self.backend
        self.writer_config: fcanon.ListenerConfig = self.compose_config if writes else self.config
        self.quick_config: fcanon.ListenerConfig = replace(self.config, effort=quick_effort())
        self.trailing: set[asyncio.Task] = set()          # quick calls the writer's card did not wait for
        self.cache_writer = writer_cache()                # (w19) FAMILIAR_WRITER_CACHE, for the session
        self.writing = False                              # (w19) the writer's call at a gate is under way
        # (w19) The conversation through the user turn where the writer's last request put its last breakpoint: the
        # messages themselves, so a turn rewritten since (`_cleared`) or a fresh conversation no longer matches.
        self.writer_mark: list[dict] = []

    def heard(self, start: float, end: float, text: str, now: float) -> None:
        super().heard(start, end, text, now)
        if text.strip():
            self.heard_to = max(self.heard_to, end)

    def set_writer(self, name: str) -> str | None:
        """(w20) His `writer`: the gate's writer is the composer it names (a call already made keeps its model), and
        the writer's cache mark starts again, since another model holds no cache of it."""
        was = self.composer
        got = super().set_writer(name)
        if self.composer is not was and self.composer is not None and self.compose_config is not None:
            self.writer, self.writer_config, self.writer_mark = self.composer, self.compose_config, []
        return got

    def _requeue(self, taken: tuple[list, list, list, float], now: float, *, retry: bool) -> None:
        """A failed gate request puts its open back to wait with its words: with Jev deciding nothing else would ask
        again. It comes due as any open does (after `retry_at`, on the record) and is let go at GATE_KEEP_S. The
        retry wait counts from the failure: calls given up at their bounds end long after the request began."""
        gate = self.asking
        if gate is not None and gate.began is not None:
            now += time.monotonic() - gate.began
        super()._requeue(taken, now, retry=retry)
        if gate is not None:                              # the gate request under way: nobody answered those words
            self.read_to, self.asking = self.read_before, None
            self._waits_again(gate)

    def _waits_again(self, gate: Open) -> None:
        """An open whose request did not answer it goes back to wait."""
        if not self.gated:                                # the deciding model decides alone now: the words are its
            self.dropped.append((gate, "switched"))
        elif self.opened is None:
            self.opened = gate
        else:                                             # a newer open waits: it asks about these words too
            self.dropped.append((gate, "superseded"))

    def opens(self, gate: Open) -> None:
        """Jev's gate opened. The newest open is the one that waits; a run of them never puts the writer off more
        than GATE_WAIT_S from the first. An open over words already answered (`read_to`) asks nobody."""
        if gate.audio_end <= self.read_to:
            self.dropped.append((gate, "asked"))
            return
        gate.first = gate.at
        if self.opened is not None:
            gate.first = min(gate.at, self.opened.first if self.opened.first is not None else self.opened.at)
            gate.prior, self.opened.prior = self.opened, None
            self.shut("superseded")
        self.opened = gate

    def reopens(self, gate: Open) -> None:
        """(w12) The open a claimed one had replaced waits again, unless its words were answered meanwhile."""
        if self.opened is None and gate.audio_end > self.read_to:
            self.opened = gate

    def shut(self, why: str) -> None:
        """The open that waits ends with nobody asked."""
        if self.opened is not None:
            self.dropped.append((self.opened, why))
            self.opened = None

    def take_dropped(self) -> list[tuple[Open, str]]:
        out, self.dropped = self.dropped, []
        return out

    def spaced(self, now: float) -> bool:
        """Whether `now` is inside the card spacing."""
        return (getattr(self.writer, "guarded", True) and self.last_card is not None
                and self._clock(now) - self.last_card < self.rules.card_gap)

    def expire(self, now: float) -> None:
        """An open that has waited GATE_KEEP_S is let go: the moment has passed."""
        gate = self.opened
        if gate is not None and gate.audio_end <= self.read_to and not gate.again:
            self.shut("asked")                            # a card came of those words while it waited
        elif gate is not None and now - gate.at >= GATE_KEEP_S:
            self.shut("card_gap" if self.spaced(now) else "late")

    def gate_due(self, now: float) -> bool:
        """The open's moment: the first pause, or GATE_WAIT_S after it opened; never inside the card spacing."""
        gate = self.opened
        if gate is None or self.spaced(now):
            return False
        paused = self.last_voice is None or now - self.last_voice >= self.rules.pause_gap
        return paused or now - (gate.at if gate.first is None else gate.first) >= GATE_WAIT_S

    def due(self, now: float) -> str | None:
        if self.busy:
            return None
        if self.says:
            return "say"
        if now < self.retry_at:
            return None
        if self.gate_due(now):
            return GATE
        return super().due(now) if self.own else None

    def poll(self, now: float) -> asyncio.Task | None:
        task = super().poll(now)
        last = self.outbox[-1] if self.outbox else None
        if task is not None and isinstance(last, engines.Started) and last.trigger == GATE:
            self.asking, self.opened = self.opened, None
            if self.asking is not None:
                self.asking.asked, self.asking.began = now, time.monotonic()
                # (w13, F60) the phone's pending card: Jev's moment, in either mode (the keeper, Dec 3: talk mode is the
                # phone's Spoken lines NEVER, and Jev's cards come there too)
                look = self.asking.look
                self.outbox[-1] = replace(last, jev={"moment": dict(look.moment),
                                                     "worth_a_glance": round(look.worth_a_glance, 3)})
        return task

    def _note(self, now: float) -> str:
        note = super()._note(now)
        if self.asking is None:
            return note
        # (w19) the talk angle: one line after the gate's note
        from familiar import angle as fangle

        tail = f"\n{fangle.gate_talk(self.mix)}" if fangle.applies(self.mode) else ""   # (w20) his mix, when set
        return f"{note}\n\n{gate_note(self.asking.look.choice)}{tail}"

    async def _request(self, trigger: str, now: float, key: int) -> None:
        try:
            await super()._request(trigger, now, key)
        finally:
            if trigger == GATE:
                self.asking = None

    def _build(self, messages: list[dict], config: fcanon.ListenerConfig, step: str) -> dict:
        """(w19) Today's request; the writer's at a gate, with FAMILIAR_WRITER_CACHE on, `anchored` where its previous
        request put its last breakpoint, when the conversation still goes on from there unchanged."""
        request = super()._build(messages, config, step)
        if not self.writing or config is not self.writer_config:
            return request
        mark = self.writer_mark
        if mark and len(messages) > len(mark) and all(a is b for a, b in zip(messages, mark, strict=False)):
            return anchored(request, len(mark) - 1)
        return request

    async def _cached(self, messages: list[dict], work: Awaitable[tuple[Answer, list[dict], list[dict]]]
                      ) -> tuple[Answer, list[dict], list[dict]]:
        """(w19) The writer's part of a gate request (`_both`'s `write`), its calls `anchored`. Once one of them has
        reached the model, the conversation through the newest user turn, where its first call put its last
        breakpoint, is the next writer request's mark."""
        self.writing = True
        writer = self.writer
        try:
            result = await work
        finally:
            self.writing = False
        # a row: the call reached the model, and wrote its prefix; (w20) unless his `writer` changed under it: the new
        # writer's mark stays empty, since it holds no cache of the old one's
        if result[1] and self.writer is writer:
            last = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
            self.writer_mark = messages[:last + 1]
        return result

    async def _ask(self, trigger: str, now: float, key: int, taken: tuple[list, list, list, float],
                   until: float) -> engines.Reply:
        gate = self.asking if trigger == GATE else None
        heard_to = self.heard_to
        if gate is None:
            reply = await super()._ask(trigger, now, key, taken, until)
            if not taken[1] and (reply.card or (reply.proposal and self.speaks)):   # (w20) `spoken` too
                self.read_to = max(self.read_to, heard_to)    # its own card: an open over those words is answered
            return reply
        if taken[1]:                                      # he typed as the gate came due: his line is answered first
            self.asking, gate.asked, gate.again = None, None, True
            self._waits_again(gate)
            return await super()._ask(trigger, now, key, taken, until)
        self.read_before, self.read_to = self.read_to, max(self.read_to, heard_to)
        if self.writer is not self.backend:
            return await self._both(gate, trigger, now, key, taken, until)
        reply = await super()._ask(trigger, now, key, taken, until)   # no composer: one model, today's request
        for r in (*reply.rows, *reply.unshown):
            if r.get("step") == "decide":
                r["step"] = WRITE
        choice, text = wanted(reply)
        return replace(reply, decision=self._row(gate, WRITE, self.backend, choice, text, reply.rows,
                                                 held=reply.held, reason=reply.reason if reply.error else None,
                                                 safety=reply.safety))

    def _row(self, gate: Open, step: str, backend: Backend, choice: str, text: str | None, rows: list[dict | None],
             *, held: str | None = None, reason: str | None = None, safety: dict | None = None) -> dict[str, Any]:
        """A gate reply's decisions.jsonl row. `rows`: the calls it stands for, one after another; its seconds and
        spend are theirs together. (d1) `safety`: how a safety card was screened."""
        rows = [r for r in rows if r is not None]
        if reason == "off_record":                        # he went off the record under the call: not a failure
            choice, held, reason = fjev.NOTHING, "off_record", None
        ran = (rows[-1].get("model") if rows else None) or backend.model   # (w20) the model whose call it is
        return decision("jev", "decide", GATE, gate.audio_end, model=ran, choice=choice, text=text,
                        gate=gate.look.gate(), held=held, reason=reason, step=step,
                        latency_s=sum(float(r.get("latency_s") or 0) for r in rows),
                        usd=sum(float(r.get("usd") or 0) for r in rows),
                        waited_s=(gate.asked if gate.asked is not None else gate.at) - gate.at,
                        look_s=gate.look.latency_s,   # the open's clock starts after the look: a reader adds it
                        safety=safety)

    def _quick_row(self, gate: Open, qa: Answer, q: tuple[str, str] | None, qrow: dict | None, *,
                   replaced: bool) -> dict[str, Any]:
        """The row of a quick answer that does not show. `replaced`: something else went out in its place."""
        return self._row(gate, QUICK, self.backend, q[0] if q is not None else fjev.NOTHING if qa.ok else "error",
                         q[1] if q is not None else None, [qrow], reason=None if qa.ok else failure(qa),
                         held="replaced" if q is not None and replaced else None)

    async def _trail(self, gate: Open, key: int, quick: asyncio.Future) -> None:
        """The quick call the writer's card did not wait for: when it ends, its row and its call, logged only."""
        qa, qrow = await quick
        q = read_reply(qa.text)[0] if qa.ok else None
        self.outbox.append(engines.Decision({**self._quick_row(gate, qa, q, qrow, replaced=True), "shown": False},
                                            (qrow,) if qrow is not None else (), key))

    def _beside(self, key: int, row: dict[str, Any]) -> None:
        """The row of the answer that does not stand, logged beside the reply's own: its call is already a row of the
        reply, so it brings none."""
        self.outbox.append(engines.Decision({**row, "shown": False}, key=key))

    async def _both(self, gate: Open, trigger: str, now: float, key: int, taken: tuple[list, list, list, float],
                    until: float) -> engines.Reply:
        """The deciding model and the writer read the same turn at once, told why they are asked. The quick card
        goes out as soon as it is ready, as a reply of its own; the writer's follows and takes its place
        (`Reply.replaces`). The writer's card shows whenever it writes one, else the quick one; the conversation
        keeps the reply that stands, so both models go on from what he saw. (w22 D1) The writer's copy of the turn
        ends with how long its card may run (`for_writer`): its card is under ROOM_LONG_WORDS, the quick one under
        MAX_WORDS."""
        lines, says, reacts, _ = taken
        if self.messages and self.prompt_tokens > PROMPT_LIMIT:
            self.reset("size")
        content = await self._turn(lines, says, reacts, now)   # (w16) the programme and the clock in it
        carried = bool(self.messages)                     # (w13) as it is built: an unname may drop it under way
        messages = self.messages + (fcanon.first_turns(content, self.research) if not self.messages
                                    else [{"role": "user", "content": content}])
        note = [self.research.decide_note(False)] if self.research is not None else []
        writers_copy = for_writer(messages)               # (w22 D1) the same turn, and how long its card may run
        # (w6) Outside talk mode the writer may look things up, as the composer does for a line to say: it reads the
        # same turn without the note, in the composer's loop and under its deadline. The quick model never may.
        looks = self.research is not None and self.mode != "talk"
        when = self._clock(now)
        begun = time.monotonic()
        # (w20) the writer this request began with: his `writer` may change under it, and its rows name its own model
        writer, writer_config = self.writer, self.writer_config

        async def call(backend: Backend, config: fcanon.ListenerConfig, step: str) -> tuple[Answer, dict | None]:
            left = until - time.monotonic()
            try:
                asked = writers_copy if step == WRITE else messages
                return await self._call(backend, self._build(asked + note, config, "decide"), trigger, step,
                                        min(left, WRITE_WITHIN_S if step == WRITE else QUICK_WITHIN_S))
            except Exception as exc:                      # one model's failure never costs the other's card
                log("request_error", trigger=trigger, step=step, error=repr(exc))
                return Answer(False, reason="error"), None

        async def write() -> tuple[Answer, list[dict], list[dict]]:
            """The writer's answer, a row per call, and what the conversation keeps of it when it stands."""
            if not looks:
                answer, row = await call(writer, writer_config, WRITE)
                return answer, [r for r in (row,) if r is not None], note + [
                    {"role": "assistant", "content": answer.content}]
            try:
                answer, rows, turns = await self._compose(writers_copy, trigger, begun, until, step=WRITE)
            except Exception as exc:
                log("request_error", trigger=trigger, step=WRITE, error=repr(exc))
                return Answer(False, reason="error"), [], []
            if fresearch.used_tools(turns):               # a researched reply is kept as its line: no results ride on
                line = (reply_text(answer, limit=ROOM_LONG_WORDS) if answer.ok else "").strip() or "NOTHING"
                return answer, rows, [{"role": "assistant", "content": [{"type": "text", "text": line}]}]
            return answer, rows, [{"role": "assistant", "content": answer.content}]

        quick = asyncio.ensure_future(call(self.backend, self.quick_config, QUICK))
        full = asyncio.ensure_future(self._cached(writers_copy, write()) if self.cache_writer else write())
        await asyncio.wait({quick, full}, return_when=asyncio.FIRST_COMPLETED)
        early = False
        if full.done() and not quick.done():
            fa, frows, fkept = full.result()
            wrote = reply_text(fa, limit=ROOM_LONG_WORDS) if fa.ok else ""
            f = read_reply(wrote, ROOM_LONG_WORDS)[0] if fa.ok else None
            # the writer's card never waits for the quick one; (d1) a safety card is screened after both, below
            if f is not None and f[0] != SAY and frows and fsafety.flagged(f[1], wrote) is None:
                # the first call read the conversation as it is kept: later ones carry what it looked up
                self.prompt_tokens = sum(int(frows[0].get(k) or 0) for k in USAGE_KEYS if k != "output_tokens")
                self._keep(writers_copy + fkept)
                self.last_card = when
                trail = asyncio.ensure_future(self._trail(gate, key, quick))
                self.trailing.add(trail)
                trail.add_done_callback(lambda t: (self.trailing.discard(t), t.cancelled() or t.exception()))
                log("reply", trigger=trigger, step=WRITE, card=f[0], proposal=False, replaces=False, quick="later")
                return engines.Reply(card=card_of(f), key=key, shown=len(frows) - 1,
                                     decision=self._row(gate, WRITE, writer, f[0], f[1], frows), **spread(frows))
        if quick.done() and not full.done():
            qa, qrow = quick.result()
            q = read_reply(qa.text)[0] if qa.ok else None
            # a line to say is never a stand-in; (d1) nor a safety card, which shows only as `_screen` says
            if q is not None and q[0] != SAY and qrow is not None and fsafety.flagged(q[1], qa.text) is None:
                early, self.last_card = True, when
                self.outbox.append(engines.Reply(
                    qrow, {"kind": q[0], "text": q[1]}, key=key, shown=0, quick=True,
                    decision=self._row(gate, QUICK, self.backend, q[0], q[1], [qrow])))
                log("reply", trigger=trigger, step=QUICK, card=q[0], latency_s=qrow.get("latency_s"))
        (qa, qrow), (fa, frows, fkept) = await quick, await full
        ftext = reply_text(fa, limit=ROOM_LONG_WORDS) if fa.ok else ""   # once it has looked: the text after its tools
        q, qwhy = read_reply(qa.text) if qa.ok else (None, None)
        f, fwhy = read_reply(ftext, ROOM_LONG_WORDS) if fa.ok else (None, None)
        misses: list[dict] = []
        for step, backend, answer, text, why in ((QUICK, self.backend, qa, qa.text, qwhy),
                                                 (WRITE, writer, fa, ftext, fwhy)):
            if not answer.ok:
                misses.append(failed(step, backend, answer))
            elif why is not None:
                misses.append(unshown(step, backend, why, text))
        rows = [r for r in (qrow, *frows) if r is not None]
        if not qa.ok and not fa.ok:                       # nobody answered: as today's request ends when it fails
            why = failure(fa)
            out = "off_record" in (why, failure(qa))
            if out:
                self._requeue(taken, now, retry=False)    # asked again once he is back on
            elif why == "refusal" and failure(qa) == "refusal":
                self.read_to = self.read_before           # both declined: the chunk is dropped, not resent forever
            elif fa.status in REJECTED or qa.status in REJECTED:
                if carried:                               # the same history would be refused again: a fresh one
                    if self.messages:
                        self.reset(f"rejected {fa.status or qa.status}")
                    self._requeue(taken, now, retry=False)
                else:
                    self.read_to, self.retry_at = self.read_before, now + self.rules.retry_after
                    log("request_dropped", trigger=trigger, status=fa.status or qa.status, lines=len(lines))
            else:
                self._requeue(taken, now, retry=True)
            log("request_failed", trigger=trigger, reason=fa.reason, quick=qa.reason)
            self._beside(key, self._row(gate, QUICK, self.backend, fjev.NOTHING if out else "error", None, [qrow],
                                        held="off_record" if out else None, reason=None if out else failure(qa)))
            return engines.Reply(
                key=key, held="off_record" if out else None, error=None if out else fa.reason or qa.reason or "error",
                reason=why, unshown=tuple(misses),
                decision=self._row(gate, WRITE, writer, fjev.NOTHING if out else "error", None, frows,
                                   held="off_record" if out else None, reason=None if out else why), **spread(rows))
        tokens = [sum(int(r.get(k) or 0) for k in USAGE_KEYS if k != "output_tokens")
                  for a, r in ((qa, qrow), (fa, frows[0] if frows else None)) if a.ok and r is not None]
        self.prompt_tokens = max(tokens, default=self.prompt_tokens)
        said, unsaid = f, None                            # what the writer wrote, and why it is set aside
        if f is not None and f[0] == SAY and early:       # a card is up: no line to say on top of it
            unsaid = "replaced"
        elif f is not None and f[0] == SAY and not self.speaks and q is not None and q[0] != SAY:
            unsaid = self.unspoken()                      # the server would close it unseen: the quick card shows
        if unsaid is not None:
            misses.append(unshown(WRITE, writer, unsaid, ftext))
            f = None
        stands = fa.ok and (f is not None or q is None)   # the writer's reply is the one the conversation keeps
        # (w12) a line his words to the app claimed while this ran stays out, as in today's request; (w22 D1) the turn
        # is kept as the writer read it whichever reply stands: its next request's cache anchor is on it (w19)
        self._keep(writers_copy + (fkept if stands else note + [{"role": "assistant", "content": qa.content}]))
        shows = f if f is not None else None if early else q
        # (d1) a safety card shows only as `_screen` says: the quick model's on the deeper writer's yes
        screened = fsafety.Screened(shows)
        if shows is not None and (shows[0] != SAY or self.speaks):
            mine = f is not None                          # the writer's, else the quick card
            by = str((frows[-1] if frows else {}).get("model") or writer.model) if mine else self.backend.model
            screened = await self._screen(shows, ftext if mine else qa.text, model=by, step=WRITE if mine else QUICK,
                                          trigger=trigger, now=now, until=until)
            if screened.shows is None:
                misses += screened.unshown
                if mine and q is not None and not early:
                    misses.append(unshown(QUICK, self.backend, "replaced", qa.text))
                if screened.held == fsafety.HELD:         # the next request knows it was not shown, and why
                    self.reacts.append(fcanon.not_shown_line(fsafety.HELD))
            held_safety = (shows, screened.held) if screened.shows is None else None
            shows = screened.shows
        else:
            held_safety = None
        card = card_of(shows) if shows is not None and shows[0] != SAY else None   # (w22 D1) a long writer's marked
        proposal = {"text": shows[1]} if shows is not None and shows[0] == SAY else None
        if shows is not None:
            self.last_card = when
            if f is not None and q is not None and not early:
                misses.append(unshown(QUICK, self.backend, "replaced", qa.text))
        writers = f is not None or q is None or early     # the row is the writer's, unless the quick card shows now
        step, backend = (WRITE, writer) if writers else (QUICK, self.backend)
        source = frows if writers else [r for r in (qrow,) if r is not None]   # the calls of what the row stands for
        if shows is not None:
            choice, text, held = shows[0], shows[1], None
        elif held_safety is not None:                     # (d1) the safety card it wanted, held back
            (choice, text), held = held_safety
        elif unsaid is not None and said is not None:     # the row says what the writer wanted, and why not
            choice, text, held = said[0], said[1], unsaid
        else:
            choice, text, held = fjev.NOTHING if fa.ok else "error", None, None
        row = self._row(gate, step, backend, choice, text, source, held=held,
                        reason=None if fa.ok or not writers else failure(fa), safety=screened.safety)
        if not early and writers:                         # each model's answer is a row: the quick one beside it
            self._beside(key, self._quick_row(gate, qa, q, qrow, replaced=shows is not None))
        elif not early:                                   # the quick card shows: the writer wrote nothing, or failed
            wanted_ = (said[0], said[1], unsaid) if unsaid is not None and said is not None else (
                fjev.NOTHING if fa.ok else "error", None, None)
            self._beside(key, self._row(gate, WRITE, writer, wanted_[0], wanted_[1], frows, held=wanted_[2],
                                        reason=None if fa.ok else failure(fa)))
        log("reply", trigger=trigger, step=step, card=card["kind"] if card else None, proposal=proposal is not None,
            replaces=early and card is not None, quick=q[0] if q else None)
        calls = list(frows) if early else rows            # the quick call went out with its own reply
        if screened.row is not None:                      # (d1) the safety check's call, the last made
            calls = [*calls, screened.row]
        last = source[-1] if source else None
        # he went off the record under the writer's call and nothing shows of it: held, as today's request is
        gone = not fa.ok and failure(fa) == "off_record" and shows is None
        kept_back = held_safety[1] if held_safety is not None else None   # (d1) `safety`, or `off_record` under it
        return engines.Reply(
            card=card, proposal=proposal, key=None if early else key, replaces=key if early else None,
            shown=next((i for i, r in enumerate(calls) if r is last), None) if shows is not None else None,
            held="off_record" if gone else kept_back,
            error=fa.reason or "error" if early and not fa.ok and not gone else None,
            reason=None if shows is not None else kept_back or (failure(fa) if not fa.ok else fwhy or "nothing"),
            unshown=() if shows is not None else tuple(misses), decision=row, **spread(calls))


# --- the listener ---------------------------------------------------------------------------------------------

class GatedListener(SessionListener):
    """`SessionListener` with Jev beside it: asks Jev about each final line (one look at a time, the newest line
    next), hands an open gate to the engine, runs the deciding model's shadow while Jev decides, and gives every look
    and decision its decisions.jsonl row. Never blocks on Jev: a look's result is taken at the next call."""

    def __init__(self, engine: GatedEngine, client: Any, *, shadow: Callable[[], Engine] | None = None,
                 by: str = DECIDE_BY[0]):
        super().__init__(engine)
        self.jev = client
        self.make_shadow = shadow
        self.shadows = shadow is not None                 # the lane that does not decide is asked and logged
        self.shadow: Engine | None = None                 # the deciding model, logged only, while Jev decides
        self.retired: list[Engine] = []                   # shadows whose last request is still under way
        self.by = DECIDE_BY[0]
        self.usable = True                                # False once Jev refuses the key: off for the session
        self.down = False                                 # the last look failed: the deciding model's triggers count
        self.mode: str | None = None
        self.spoken_pref = fmixer.SPOKEN[0]               # (w20) his `spoken`: `never` offers no line, as talk mode
        self.now = 0.0
        self.lines: list[tuple[float, float, str]] = []   # final lines: (audio start, audio end, text)
        self.cards: list[str] = []                        # what was shown lately, for Jev's `covered`
        self.quick: dict[int, str] = {}                   # quick cards shown, by their request's key
        self.swapped: str | None = None                   # the quick card the last card took the place of
        self.uncovered: set[tuple[int, int | None]] = set()   # (w13) requests under way when names were taken back
        self.finishing = False
        self.opened_at = 0.0                              # the audio the last open read up to: `recent` starts after
        self.since: dict[int, float] = {}                 # per engine: the audio its last request read up to
        self.begun: dict[tuple[int, int], dict[str, Any]] = {}   # requests under way, by (engine, key)
        self.pairs = 0
        # A session taken up again after a restart gets a new listener: a tag of its own keeps its pair ids from
        # repeating the old one's. A test may set it.
        self.pair_tag = os.urandom(3).hex()
        self.looking: asyncio.Task | None = None          # the look at a line under way
        self.again = False                                # a newer line came while it ran
        self.tasks: set[asyncio.Task] = set()             # pair looks under way
        self.looked: list[tuple[fjev.Look, dict[str, Any]]] = []   # looks that ended, not yet taken
        self.stuck: set[asyncio.Future] = set()           # looks let go at their bound whose call has not ended
        self.claimed: list[float] = []                    # (w12) audio ends of lines his words to the app claimed
        self.paused_to = 0.0                              # the session audio at his last off-the-record pause
        self.looking_to = 0.0                             # the audio the newest look reads up to
        self.before_open: tuple[float, float] | None = None   # the last open's audio end, and `opened_at` before it
        self.ready: list[Any] = []                        # logged-only rows, and a notice with its start
        self.asked_private: float | None = None           # when he was last asked whether to go off the record
        self.set_decide(by)

    # the switch
    def set_decide(self, by: str) -> str:
        """Who decides from now on. Returns what is in force: `model` when Jev cannot be used."""
        if by not in DECIDE_BY:
            raise ValueError(f"decide_by must be one of {', '.join(DECIDE_BY)}: {by!r}")
        was, self.by = self.by, by if self.usable else DECIDE_BY[0]
        try:
            self._wire()                                  # the server repeats the call: the same value changes nothing
        except Exception:
            self.by = was                                 # a shadow that cannot be built: the listener is as it was
            raise
        if self.by != was:
            log("decide_by", by=self.by, asked=by, jev=self.usable)
        return self.by

    def decide_state(self) -> dict[str, Any]:
        return {"decide_by": self.by, "jev": self.usable}

    def _wire(self) -> None:
        """Make the engines match `by`: whose triggers count, and whether the deciding model's shadow runs. The shadow
        is built first: if it cannot be, nothing has changed."""
        shadow = self.by == "jev" and self.make_shadow is not None
        made = self.make_shadow() if shadow and self.shadow is None else None
        self.engine.own = self.by != "jev" or self.down
        self.engine.gated = self.by != "model"
        if self.by == "model":
            self.engine.shut("switched")
        if made is not None:
            self.shadow = made
            self.shadow.t0 = self.engine.t0               # one session clock for both
            self.shadow.set_mode(self.mode)
            self.since[id(self.shadow)] = self.lines[-1][1] if self.lines else 0.0
        elif not shadow and self.shadow is not None:
            self.retired.append(self.shadow)
            self.shadow = None

    # the server's calls
    async def heard(self, line: engines.Line, now: float) -> list[Any]:
        if line.get("final"):
            start, end = float(line.get("audio_start") or 0), float(line.get("audio_end") or 0)
            text = str(line.get("text") or "")
            shown = fspeakers.labeled(text, line.get("speaker_name"))   # (w13) the models read who the voice was
            for engine in (self.engine, self.shadow):                   # taken for, as the room's listener does, and
                if engine is not None:                                  # what changed about the voices before it;
                    for told in line.get("voices") or ():               # Jev reads the words alone
                        engine.note(start, str(told))
                    engine.heard(start, end, shown, now)
            if text.strip():
                self.lines.append((start, end, text))
                while self.lines and self.lines[0][1] < end - LINES_KEPT_S:
                    self.lines.pop(0)
                self._look_at_line()
        else:
            self.hearing(now)
        return self._step(now)

    def hearing(self, now: float) -> None:
        """Speech is under way: not a pause yet, for either engine."""
        self.engine.hearing(now)
        if self.shadow is not None:
            self.shadow.hearing(now)

    def collect(self) -> list[Any]:
        """Off the record: what ended since the last step, starting nothing."""
        return self._gather(self.now)

    async def finish(self) -> list[Any]:
        """The session is stopping: the looks and requests under way end (a shadow's is waited for SHADOW_END_S), and
        an open nobody was asked about is recorded."""
        self.again, self.finishing = False, True
        await self.settle(fjev.WITHIN_S + 1.0)
        self._took_looks(self.now)                        # an open made now is recorded below; nobody is asked
        out = self._joined(self._through(self.engine, await super().finish()))
        if self.engine.trailing:                          # a quick call the writer's card did not wait for
            await asyncio.wait(set(self.engine.trailing), timeout=QUICK_WITHIN_S + 2.0)
        shadows = [s for s in (*self.retired, self.shadow) if s is not None]
        under_way = [s.task for s in shadows if s.busy and s.task is not None]
        if under_way:
            _, late = await asyncio.wait(under_way, timeout=SHADOW_END_S)
            if late:                                      # a call waiting out a backoff gives up
                for backend in {id(s.backend): s.backend for s in shadows}.values():
                    setter = getattr(backend, "set_out", None)
                    if setter is not None:
                        setter(True)
                _, lost = await asyncio.wait(late, timeout=2.0)
                if lost:                                  # still streaming: its row and its cents are not recorded
                    log("shadow_abandoned", requests=len(lost))
        self.engine.shut("stopped")
        return out + self._gather(self.now)

    def set_mode(self, mode: str | None) -> None:
        self.mode = mode
        super().set_mode(mode)
        if self.shadow is not None:
            self.shadow.set_mode(mode)

    def speaks(self) -> bool:
        """(w20) Whether a line to say may be offered: always (Atin, Dec 5; the server shows it as a card he reads)."""
        return True

    def set_spoken(self, spoken: str) -> str:
        """(w20) His `spoken`, for this listener's opens and decisions and its engine's requests."""
        if fmixer.spoken(spoken) is not None:
            self.spoken_pref = spoken
        return self.engine.set_spoken(spoken)

    def unname(self, lines: list[tuple[float, str, str]]) -> None:
        """(w13) Lines a Chatham House span now covers: held without their speaker's name by the shadow too (Jev reads
        the words alone)."""
        super().unname(lines)
        for shadow in (*self.retired, self.shadow):
            if shadow is not None:
                shadow.unname(lines)
        if any(str(was).strip() for _, was, _ in lines):
            # a card written from a named line may say the name: Jev is told of none shown so far, nor of what a
            # request under way shows
            self.cards, self.swapped, self.uncovered = [], None, set(self.begun)
            self.quick.clear()

    def forget(self, lines: list[tuple[float, str]]) -> None:
        """(w12) Lines his words to the app claimed: out of what the shadow and Jev read from now on, too."""
        super().forget(lines)
        for shadow in (*self.retired, self.shadow):
            if shadow is not None:
                shadow.forget(lines)
        gone = [(float(start), text.strip()) for start, text in lines if text.strip()]
        kept = [line for line in self.lines            # (w13) a claimed line comes as the models hold it: `Name: text`
                if not any(abs(line[0] - start) < 0.001 and (line[2].strip() == text or text.endswith(
                    ": " + line[2].strip())) for start, text in gone)]
        self.claimed = (self.claimed + [line[1] for line in self.lines if line not in kept])[-CLAIMED_KEPT:]
        self.lines = kept
        if self.again and (not kept or kept[-1][1] <= self.looking_to):
            self.again = False                            # the line the next look was for is gone
        if self.before_open is not None and self._claimed_at(self.before_open[0]):
            if self.opened_at == self.before_open[0]:     # Jev looks on from where it did before that open
                self.opened_at = self.before_open[1]
            self.before_open = None
        gate = self.engine.opened
        if gate is not None and self._claimed_at(gate.audio_end):
            self.engine.shut("claimed")                   # the open that waits came of his words to the app
            if gate.prior is not None and not self._claimed_at(gate.prior.audio_end):
                self.engine.reopens(gate.prior)           # whichever came first, the claim or the open: the same

    def strike(self, start: float, end: float, ids: Iterable[str] = ()) -> None:
        """(d3) A span struck at his word: out of the shadows and of what Jev reads, its cards no longer listed (one
        written from it may retell it), and an open that waits on it shut. (Astra on 1a756d96, item 2) `ids`: what it
        took by id, his typed lines among them (`Engine.strike`)."""
        ids = tuple(ids)
        super().strike(start, end, ids)
        for shadow in (*self.retired, self.shadow):
            if shadow is not None:
                shadow.strike(start, end, ids)
        self.lines = [x for x in self.lines if not start <= x[0] < end]
        self.cards, self.swapped, self.uncovered = [], None, set(self.begun)
        self.quick.clear()
        if self.again and (not self.lines or self.lines[-1][1] <= self.looking_to):
            self.again = False
        gate = self.engine.opened
        if gate is not None and start < gate.audio_end <= end:
            self.engine.shut("struck")

    def _claimed_at(self, audio_end: float) -> bool:
        """(w12) The line that ends there is one his words to the app claimed."""
        return any(abs(audio_end - end) < 0.001 for end in self.claimed)

    def paused_at(self, audio_s: float) -> None:
        """He went off the record at this second of session audio (the server says so as he does). Words that end at
        or before it reach the listener only once he is back: he is never asked to go off the record for them."""
        self.paused_to = max(self.paused_to, float(audio_s))

    def not_shown(self, reason: str) -> None:
        super().not_shown(reason)
        if self.cards:
            self.cards.pop()                              # nobody saw it: it covers nothing
        if self.swapped is not None:
            self.cards.append(self.swapped)               # the quick card it would have replaced is still up
            self.swapped = None

    def set_out(self, out: bool) -> None:
        super().set_out(out)
        if out and self.lines:                            # every line heard so far was said before this pause
            self.paused_to = max(self.paused_to, *(end for _, end, _ in self.lines))
        others = [self.jev, self.engine.writer, *(s.backend for s in (*self.retired, self.shadow) if s is not None)]
        for target in others:
            setter = getattr(target, "set_out", None)
            if setter is not None:
                setter(out)

    async def settle(self, within: float | None = None) -> None:
        """Wait for the looks under way (a replay's clock stands still meanwhile)."""
        pending = [t for t in (self.looking, *self.tasks) if t is not None and not t.done()]
        if pending:
            await asyncio.wait(pending, timeout=within)

    @property
    def working(self) -> bool:
        """A look or a request, of either engine, is under way, or something is ready to be taken."""
        engines_ = [e for e in (self.engine, self.shadow, *self.retired) if e is not None]
        # by whether each has ended, never by a set a done-callback empties: that callback may not have run yet
        tasks = (self.looking, *self.tasks, *self.engine.trailing, self.engine.help_task)
        return (any(e.busy or e.outbox for e in engines_) or bool(self.looked)
                or any(not t.done() for t in tasks if t is not None))

    async def rest(self) -> None:
        """Wait until something is ready to be taken (a look ended, a reply is out: a quick card before its request
        has ended, too), or nothing is under way. A replay's clock stands still meanwhile."""
        while True:
            engines_ = [e for e in (self.engine, self.shadow, *self.retired) if e is not None]
            if self.looked or any(e.outbox for e in engines_):
                return
            under_way = [t for t in (self.looking, *self.tasks, *self.engine.trailing, self.engine.help_task,
                                     *(e.task for e in engines_))
                         if t is not None and not t.done()]
            if not under_way:
                return
            await asyncio.wait(under_way, timeout=0.02, return_when=asyncio.FIRST_COMPLETED)

    def idle(self, now: float) -> bool:
        """Nothing is due and no open waits."""
        return (self.engine.due(now) is None and self.engine.opened is None
                and (self.shadow is None or self.down or self.shadow.due(now) is None))

    # one step
    def _step(self, now: float) -> list[Any]:
        self.now = now
        self._took_looks(now)
        self.engine.expire(now)
        self.engine.poll(now)
        if self.shadow is not None and not self.down:     # while Jev is down the deciding model decides, once
            self.shadow.poll(now)
        return self._gather(now)

    def _gather(self, now: float) -> list[Any]:
        """Everything ready for the server, in order: the engine's starts and replies, then the logged-only rows."""
        self._took_looks(now)
        out = self._through(self.engine, self.engine.take())
        for shadow in (*self.retired, self.shadow):
            if shadow is not None:
                out += self._through(shadow, shadow.take())
        self.retired = [s for s in self.retired if s.busy]
        for gate, why in self.engine.take_dropped():
            self._let_go(gate, why)
        ready, self.ready = self.ready, []
        return self._joined(out) + ready

    def _joined(self, items: list[Any]) -> list[Any]:
        """A quick card and the writer's card that takes its place, ready in the same step, go out as one reply: the
        writer's card alone, with both calls, and the quick card's row beside it (`held` `replaced`). The phone never
        shows a card for an instant."""
        out: list[Any] = []
        for item in items:
            first = next((x for x in out if isinstance(x, engines.Reply) and x.key is not None
                          and isinstance(item, engines.Reply) and item.replaces == x.key), None)
            if first is None or item.card is None or item.request is None:
                out.append(item)
                continue
            at = out.index(first)
            rows = [first.request, *item.rows]            # the quick call, then every call of the writer's
            out[at] = replace(item, key=first.key, replaces=None, shown=len(rows) - 1, **spread(rows))
            self.swapped = None                           # the quick card was never up: nothing to put back
            if first.decision is not None:                # the quick card was written and never shown
                out.insert(at, engines.Decision({**first.decision, "shown": False, "held": "replaced"},
                                                key=first.key))
        return out

    def _through(self, engine: Engine, items: list[Any]) -> list[Any]:
        """The main engine's starts and replies as they are, each reply with its decision; a shadow's as decisions
        alone, shown to nobody."""
        out: list[Any] = []
        main = engine is self.engine
        for at, item in enumerate(items):
            if isinstance(item, engines.Decision):        # a gate's second row, already whole
                out.append(item)
            elif isinstance(item, engines.Started):
                after = items[at + 1] if at + 1 < len(items) else None
                # (w12) an app question reads none of the room's lines, nor does a request that ended as it began
                # with no call made (a typed line given up at its deadline)
                # (w16) nor a direct one, (w18) nor a deeper look, which reads beside the room's requests, (w22 H)
                # nor a press's look
                unread = item.trigger in (HELP, DIRECT, DEEP, HIGHLIGHT) or (isinstance(after, engines.Reply)
                                                                  and after.key == item.key and after.request is None)
                self._began(engine, item, read=not unread)
                if main:
                    out.append(item)
            else:
                done = self._decided(engine, item)
                if done is not None:
                    out.append(done)
        return out

    # Jev's looks
    def _asks_jev(self) -> bool:
        """Jev is asked: it decides, or it shadows."""
        return self.usable and not self.out and (self.by != "model" or self.shadows)

    def _look_at_line(self) -> None:
        if not self._asks_jev() or not self.lines:
            return
        if self.looking is not None and not self.looking.done():
            self.again = True                             # one look at a time; the newest line is next
            return
        self.again = False
        until = self.looking_to = self.lines[-1][1]
        state = fjev.state(self.lines, self.opened_at, until, self.cards, self.engine.agent)
        info = {"trigger": LINE, "audio_end": until, "pair": None, "key": None,
                "since": max(self.opened_at, until - fjev.WINDOW_S)}
        self.looking = asyncio.ensure_future(self._look(state, True, info))

    async def _look(self, state: dict, every_line: bool, info: dict[str, Any]) -> None:
        at = now_local()
        if self.stuck:                                    # a call let go at its bound is still out: no thread more
            self.looked.append((fjev.Look(False, reason="late"), {**info, "at": at}))
            return
        work = asyncio.ensure_future(asyncio.to_thread(self.jev.look, state, every_line))
        try:                                              # the client bounds itself; this holds whatever it does
            look = await asyncio.wait_for(asyncio.shield(work), LOOK_WITHIN_S)
        except asyncio.TimeoutError:
            look = fjev.Look(False, reason="late", latency_s=LOOK_WITHIN_S)
            self.stuck.add(work)
            work.add_done_callback(lambda done: (self.stuck.discard(done), done.cancelled() or done.exception()))
        except Exception as exc:                          # the client never raises; a look still ends with a row
            log("look_error", error=repr(exc))
            look = fjev.Look(False, reason="error")
        self.looked.append((look, {**info, "at": at}))

    def _took_looks(self, now: float) -> None:
        """The looks that ended: each one's row; an open goes to the engine when Jev decides; a failure lets the
        deciding model's own triggers count until a look succeeds; a refused key turns Jev off for the session."""
        looked, self.looked = self.looked, []
        for look, info in looked:
            if look.reason == "ai_out":
                continue                                  # nothing was asked
            line = info["trigger"] == LINE
            deciding = line and self.by != "model"
            call = look_row(look, info["trigger"], info["at"], self.jev.model)
            choice = "error" if not look.ok else (look.kind or "comment") if look.open else fjev.NOTHING
            row = decision("jev", "decide" if deciding else "shadow", info["trigger"], info["audio_end"],
                           model=look.model or self.jev.model, choice=choice, pair=info["pair"],
                           gate=look.gate() if look.ok else None, reason=None if look.ok else look.reason,
                           latency_s=look.latency_s, usd=look.usd, shown=False)
            self.ready.append(engines.Decision(row, (call,) if call else (), info["key"]))
            if look.reason == "auth":
                self._refused()
            elif line:
                if self.down != (not look.ok):
                    self.down = not look.ok
                    log("jev_down" if self.down else "jev_back", reason=look.reason)
                    self._wire()
                if look.ok and look.open:
                    if not self._claimed_at(info["audio_end"]):   # (w12) a claimed line moves nothing
                        self.before_open = (info["audio_end"], self.opened_at)
                        self.opened_at = info["audio_end"]    # shown or not, Jev looks on from here
                    if deciding:
                        self._opened(Open(now, look, info["audio_end"]))
                if look.ok and deciding and not self.finishing:
                    self._private(look, info.get("since", info["audio_end"] - fjev.WINDOW_S), info["audio_end"], now)
        if self.again and (self.looking is None or self.looking.done()):
            self._look_at_line()

    def _refused(self) -> None:
        if self.usable:
            log("jev_off", reason="auth")
        self.usable, self.down, self.by, self.again = False, False, DECIDE_BY[0], False
        self._wire()

    def _opened(self, gate: Open) -> None:
        if self._claimed_at(gate.audio_end):
            self._let_go(gate, "claimed")                 # (w12) Jev read the line before his words claimed it
        elif gate.kind == SAY and not self.speaks():
            self._let_go(gate, self.engine.unspoken())    # the server closes a line to say unseen in talk mode, (w20)
            #                                               and with his `spoken` `never`
        else:
            self.engine.opens(gate)

    def _private(self, look: fjev.Look, since: float, audio_end: float, now: float) -> None:
        """Someone asked that something stay off the record (Jev says so, and the words are in what it read as
        `recent`): Atin is asked whether to go off the record, by a notice of the server's, at most once in
        PRIVATE_GAP_S. Nothing is held back on its account: going off the record is his. Nothing is asked, and no
        request starts, while he is off the record: a look under way when he tapped ends then."""
        read = [text for _, end, text in self.lines if max(since, self.paused_to) < end <= audio_end]
        if self.out:
            return                                        # only in words he has already obliged
        # (d3) the forms read each line as its own clause; main's condition reads its own space-joined window
        by = ("forms" if look.private >= PRIVATE_AT and asks_private("\n".join(read)) else
              "words" if look.private >= PRIVATE_BARE_AT and asks_bare(" ".join(read)) else None)
        if by is None:
            return                                        # nobody asked
        if self.asked_private is not None and now - self.asked_private < PRIVATE_GAP_S:
            return
        self.asked_private = now
        self.engine.started += 1
        row = decision("jev", "decide", PRIVATE, audio_end, model=look.model or self.jev.model, choice="notice",
                       text=PRIVATE_ASK, gate=look.gate())
        self.ready += [engines.Started(self.engine.started, PRIVATE),
                       engines.Reply(None, key=self.engine.started, notice=PRIVATE_ASK, decision=row)]
        log("private_ask", private=round(look.private, 3), by=by)   # (d3) which tier asked: the forms or the words

    def _let_go(self, gate: Open, why: str) -> None:
        row = decision("jev", "decide", GATE, gate.audio_end, model=gate.look.model or self.jev.model,
                       choice=gate.kind, gate=gate.look.gate(), held=why, shown=False)
        self.ready.append(engines.Decision(row))

    # requests
    def _began(self, engine: Engine, started: engines.Started, read: bool = True) -> None:
        """A request began: what its decision row will need, and Jev's look over the same words when it is the
        deciding model's own."""
        main = engine is self.engine
        until = self.lines[-1][1] if self.lines else 0.0
        info: dict[str, Any] = {"trigger": started.trigger, "audio_end": until, "pair": None,
                                "role": "decide" if main else "shadow", "fallback": main and self.by == "jev"}
        if started.trigger in OWN and self.shadows and self._asks_jev() and not self.down and self.lines:
            self.pairs += 1
            info["pair"] = f"{self.pair_tag}-p{self.pairs}"
            state = fjev.state(self.lines, self.since.get(id(engine), 0.0), until, self.cards, self.engine.agent)
            task = asyncio.ensure_future(self._look(state, False, {"trigger": PAIR, "audio_end": until,
                                                                   "pair": info["pair"],
                                                                   "key": started.key if main else None}))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        self.begun[(id(engine), started.key)] = info
        if read:
            self.since[id(engine)] = until

    def _decided(self, engine: Engine, reply: engines.Reply) -> engines.Reply | engines.Decision | None:
        """A request ended. The main engine's reply goes on, the deciding model's own with its decision row (a gate's
        has the engine's already); a shadow's becomes a row alone. A typed line's answer is not a decision."""
        main = engine is self.engine
        info = self.begun.pop((id(engine), reply.key), None) if reply.key is not None else None
        seen = reply.card or (reply.proposal if self.speaks() or reply.typed else None)   # the server closes a
        if (id(engine), reply.key) in self.uncovered or (id(engine), reply.replaces) in self.uncovered:
            seen = None                                   # (w13) begun before names were taken back: it covers nothing
        if main and seen and seen.get("kind") != HELP and "agent" not in seen:   # unseen in talk mode unless typed;
            # (w12) the app's answer about itself is no card about the room, (w16) nor a direct question's answer
            text = str(seen.get("text") or "")
            prior = self.quick.pop(reply.replaces, None) if reply.replaces is not None else None
            self.swapped = prior if prior is not None and self.cards[-1:] == [prior] else None
            self.cards = [*(self.cards[:-1] if self.swapped is not None else self.cards), text][-CARDS_KEPT:]
            if reply.key is not None and (reply.decision or {}).get("step") == QUICK:
                self.quick[reply.key] = text
                while len(self.quick) > CARDS_KEPT:
                    del self.quick[next(iter(self.quick))]
        if reply.decision is not None or info is None or reply.typed or info["trigger"] not in OWN:
            return reply if main else None
        rows = reply.rows
        choice, text = wanted(reply)
        row = decision("model", info["role"], info["trigger"], info["audio_end"], model=engine.backend.model,
                       choice=choice, text=text, pair=info["pair"], held=reply.held,
                       reason=(reply.reason or reply.error) if reply.error else None,
                       latency_s=sum(float(r.get("latency_s") or 0) for r in rows),
                       usd=sum(float(r.get("usd") or 0) for r in rows), fallback=info["fallback"],
                       safety=reply.safety)
        if not main:
            return engines.Decision({**row, "shown": False}, tuple({**r, "shadow": True} for r in rows))
        return replace(reply, decision=row)


def make(info: engines.SessionInfo, client: Any, backend: Backend, composer: Backend | None,
         compose: fcanon.ListenerConfig | None, research: fresearch.Research | None,
         people: fpeople.People | None) -> GatedListener:
    """The gated listener for one server session. The shadow is the deciding model alone: its own conversation, no
    composer and no tools, on the same backend."""
    engine = make_engine(info.realm, info.canon, info.agent, backend, composer, compose, research=research,
                         people=people, cls=GatedEngine)

    def shadow() -> Engine:
        return make_engine(info.realm, info.canon, info.agent, backend, people=people)

    assert isinstance(engine, GatedEngine)
    return GatedListener(engine, client, shadow=shadow if shadowing() else None, by=decide_by())


# --- `familiar compare --replay` --------------------------------------------------------------------------------

class GateFolder(Folder):
    """`Folder` with decisions.jsonl: what the server writes for a gated listener. One difference: a row that is only
    logged carries no `listener_id` here, where the server gives it the id of the request it belongs beside."""

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        (self.out / DECISIONS).write_text("")
        self.card_of: dict[int, str] = {}                 # a reply's key -> the card it showed

    def replies(self, replies: list[Any]) -> None:
        for r in replies:
            if isinstance(r, engines.Decision):
                for call in r.calls:
                    row = {**call, "listener_id": None, "card_id": None, "proposal_id": None}
                    self.rows.append(row)
                    self._append("requests.jsonl", row)
                self._append(DECISIONS, {"at": now_local(), **r.row, "listener_id": None, "card_id": None,
                                         "proposal_id": None})
                continue
            if isinstance(r, engines.Started):
                continue
            if r.proposal and not r.card and proposal_valid(r.proposal):
                r = replace(r, card=would_say_card(r.proposal, bool(r.typed)), proposal=None)   # (Dec 5) as the server
            replaced = self.card_of.get(r.replaces) if r.replaces is not None and r.card else None
            before = len(self.rows)
            super().replies([replace(r, card={**r.card, "replaces": replaced})] if replaced else [r])
            mine = self.rows[before:]
            card_id = next((x["card_id"] for x in mine if x.get("card_id")), None)
            proposal_id = next((x["proposal_id"] for x in mine if x.get("proposal_id")), None)
            if r.notice:                                  # the server's own card, by which the listener asks him
                card_id = self._id()
                self.cards += 1
                self._append("cards.jsonl", {"type": "card", "id": card_id, "kind": "notice", "text": r.notice,
                                             "emitted_at": now_local()})
            if card_id and r.key is not None:
                self.card_of[r.key] = card_id
            if r.decision is None:
                continue
            self._append(DECISIONS, {"at": now_local(), **r.decision, "listener_id": f"r{self.r}",
                                     "card_id": card_id, "proposal_id": proposal_id,
                                     "shown": bool(card_id or proposal_id),
                                     "held": r.decision.get("held"),
                                     **({"replaces": replaced} if replaced else {})})


async def replay(listener: GatedListener, turns: list[dict], folder: Folder, speed: float = 50.0,
                 tick: float = 0.25, switches: list[tuple[float, str]] | None = None) -> float:
    """`listener.simulate` for a gated listener: turns at their end times on a simulated clock, which also stands
    still while Jev looks and while a shadow's request runs, so every trigger falls where it would in a room.
    `switches`: (session second, decide_by), each applied when the clock reaches it and recorded as a `decide` event.
    Returns the simulated duration in seconds."""
    engine = listener.engine
    turns = sorted(turns, key=lambda t: float(t["end"]))
    switches = sorted(switches or [])
    end_at = (float(turns[-1]["end"]) if turns else 0.0) + engine.rules.pause_gap + tick
    now, i = 0.0, 0
    while True:
        while switches and switches[0][0] <= now:
            folder.event("decide", by=listener.set_decide(switches.pop(0)[1]))
        while i < len(turns) and float(turns[i]["end"]) <= now:
            t = turns[i]
            start, end = float(t["start"]), float(t["end"])
            folder.transcript(start, end, t["text"])
            folder.replies(await listener.heard({"text": t["text"], "audio_start": start, "audio_end": end,
                                                 "final": True}, now))
            i += 1
        if i < len(turns) and float(turns[i]["start"]) <= now:
            listener.hearing(now)                         # the next turn is being spoken: not a pause
        folder.replies(await listener.tick(now))
        if listener.working:
            await listener.rest()
            await asyncio.sleep(0)                        # always one turn of the loop: whatever is due runs
            continue
        if i == len(turns) and now >= end_at and listener.idle(now):
            break
        await asyncio.sleep(tick / speed if speed > 0 else 0)
        now += tick
    folder.replies(await listener.finish())
    return max(now, 1.0)


def read_turns(ref: Path) -> list[dict]:
    """The turns to replay: a reference transcript (`{"turns": [{start, end, text}]}`), or a session folder's final
    transcript lines."""
    if ref.is_dir():
        turns = []
        for raw in (ref / "transcript.jsonl").read_text().splitlines():
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("final", True) and str(row.get("text") or "").strip():
                turns.append({"start": float(row.get("audio_start") or 0), "end": float(row.get("audio_end") or 0),
                              "text": str(row["text"])})
        return turns
    return fcanon.read_turns(ref)


def parse_switches(values: list[str] | None) -> list[tuple[float, str]]:
    """`--switch 120:jev`: at session second 120, decide by `jev`."""
    out = []
    for value in values or []:
        at, _, by = value.partition(":")
        if by not in DECIDE_BY:
            raise ValueError(f"--switch takes <seconds>:<{'|'.join(DECIDE_BY)}>: {value!r}")
        out.append((float(at), by))
    return out


def cmd_replay(args: argparse.Namespace) -> int:
    """`familiar compare <out_dir> --replay <ref.json | session_dir> [--by B] [--switch S:B ...] [--speed X]`: the
    words of a reference transcript or of a past session through the gated listener with the live models, into
    <out_dir> as a session folder with decisions.jsonl. Needs Jev's client (not included in this release)."""
    client = fjev.make()
    if client is None:
        print("familiar compare --replay: Jev is off (its client is not included in this release)", file=sys.stderr)
        return 1
    agent = getattr(args, "agent", None) or "gregorovich"
    mode = getattr(args, "mode", None) or "talk"
    ref, out = Path(args.replay).expanduser(), Path(args.session_dir).expanduser()
    try:
        if out.is_file() or (out.is_dir() and any(out.iterdir())):   # never over a session's own records
            raise ValueError(f"{out} is not empty: a replay writes a new session folder")
        by = getattr(args, "by", None) or decide_by()
        if by not in DECIDE_BY:
            raise ValueError(f"--by must be one of {', '.join(DECIDE_BY)}: {by!r}")
        switches = parse_switches(getattr(args, "switch", None))
        turns = read_turns(ref)
        realm = fcanon.check_realm(getattr(args, "realm", None) or "personal")
        canon_name = fcanon.check_canon(getattr(args, "canon", None))
        config = fcanon.listener_config()
        backend, composer, compose = live_backends(config)
        info = engines.SessionInfo(f"replay-{time.strftime('%Y%m%d-%H%M%S')}", realm, agent, canon_name,
                                   f"transcript:{ref.name}", 16000, out)
        listener = make(info, client, backend, composer, compose, None, None)
    except fcanon.Refused as exc:
        print(f"familiar compare --replay: refused ({exc.code}): {exc}", file=sys.stderr)
        return fcanon.EXIT_REFUSED
    except (OSError, ValueError) as exc:
        print(f"familiar compare --replay: {exc}", file=sys.stderr)
        return 1
    listener.set_mode(mode)
    by = listener.set_decide(by)
    folder = GateFolder(out, agent, mode=mode)
    session = {"session_id": info.session_id, "realm": realm, "agent": agent, "canon": canon_name, "mode": mode,
               "decide_by": by, "input": info.input, "sample_rate": 16000, "started_at": now_local(),
               "stopped_at": None, "model": config.model, "effort": config.effort,
               "compose_model": compose.model if compose else None, "jev_model": client.model}
    (out / "session.json").write_text(json.dumps(session, indent=1) + "\n")
    folder.event("started")
    folder.event("decide", by=by)
    log("replay", ref=str(ref), out=str(out), by=by, turns=len(turns), model=backend.model, jev=client.model)
    duration = asyncio.run(replay(listener, turns, folder, float(getattr(args, "speed", None) or 50.0),
                                  switches=switches))
    folder.finish()
    folder.event("stopped")
    session["stopped_at"] = now_local()
    spend = spend_summary(folder.rows, session["started_at"], session["stopped_at"])
    spend["usd_per_hour"] = round(spend["usd"] * 3600 / duration, 6)   # per hour of talk, on the simulated clock
    session["spend"], session["audio_s"] = spend, round(duration, 1)
    (out / "session.json").write_text(json.dumps(session, indent=1) + "\n")
    log("replayed", usd=spend["usd"], cards=folder.cards, proposals=folder.proposals)
    return 0
