"""(d1) Safety cards: the quick lane never shows one by itself (the Captain, Sat Dec 5, after day one).

On day one the room's quick listener (the deciding model) put crisis cards on his phone (an emergency or crisis
number, "go to an ER", "don't drive"), set off by a story about the past, garbled lines and a song lyric. Nobody was in
danger.

A safety card is one that urges someone in the room to get help for their safety or health, or asks whether someone
is safe. The model marks one (`"safety": true`, asked for in the listening frame, never in the canon), and its words
are checked as well (`flagged`): crisis wording aimed at a person ("call 911", "go to the ER", "are you safe",
"don't drive"), never safety or health as a subject (an AI safety evaluation, a suicide-prevention study, emergency
department research: ordinary cards at an AI conference; the Merge Captain, train 59). One written by the quick model
is never shown as it comes: the deeper writer (the composer, Opus; else the deeper look's model; never the quick model
itself) reads it in a request of its own with the last ten minutes of transcript and the rule (`turn`), and only its
yes shows it, in the writer's words when it gives them. When the writer finds it no safety card at all, it shows as
the ordinary card it is and starts no quiet. Otherwise nothing shows, and the hold is recorded: `held` `safety`, and
`safety` on the decisions.jsonl row.

Once a safety card has been held or shown, for 20 minutes the deeper writer is told so when it checks a quick one,
and shows it only for a new clear statement of present danger said since (`AGAIN`): a real emergency after a false
alarm is always read, never held unchecked (train 59). A deeper model's own within those 20 minutes shows only when
the transcript since holds such a statement (`danger_now`), else it is held at once (`quiet`). A `quiet` hold never
starts the 20 minutes again. Off the record none of this runs: the server feeds and ticks no listener then, and a
check under way is closed with the rest.

This module holds the texts and the checks; `listener.Engine._screen` runs them.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, NamedTuple

HELD = "safety"            # the `held` of a safety card that does not show, and the `step` of the writer's check
STEP = HELD
WINDOW_S = 600.0           # the transcript the check reads: the last ten minutes of audio
QUIET_S = 1200.0           # after a safety card is held or shown, none for 20 minutes without a new clear statement
KEPT_S = QUIET_S + 60.0    # audio seconds of final lines the engine keeps for both
LINES_KEPT = 3000          # and at most this many of them
WITHIN_S = 20.0            # the check's bound
MAX_WORDS = 40             # a card's text is under this many words (protocol.CARD_MAX_WORDS)
WHY_CHARS = 200            # of the writer's reason kept on the decisions.jsonl row

# A card's own words that make it a safety card, whatever the model marked: crisis wording aimed at a person in the
# room, never safety or health as a subject (the Merge Captain, train 59: "Ask how their safety evaluation catches
# reward hacking", a suicide-prevention study and emergency department research are ordinary cards). An instruction
# counts where a card tells someone to act: at its start, after a sentence or clause mark, or after "please", "or",
# "you should" and the like (`_TO`): "Call 911 or go to an ER", "If it gets worse, call 988", "Please don't drive".
_TO = (r"(?:^|[.!?;:,—–]\s*|\s-\s*|\b(?:please|or|now|so|first|then|you should|you need to|you must|you can"
       r"|you could|you may want to|someone should|somebody should|have someone|ask someone to|tell (?:him|her|them) to"
       r") )")
_NUMBER = r"(?:9-?1-?1|988|999|112|000|741741)"
CARD_WORDS = re.compile(
    # an emergency or crisis number to call or text
    _TO + r"(?:call|text|dial|phone|ring)(?: or (?:call|text))?(?: \w+ to)? " + _NUMBER + r"\b"
    # someone to call or fetch
    r"|" + _TO + r"(?:call|phone|ring|contact|text|reach|get|find|fetch|grab)(?: out to)? (?:an ambulance"
    r"|the paramedics|paramedics|a paramedic|a medic|EMS|emergency services|the police|security|a doctor|your doctor"
    r"|poison control|(?:a|the|your local) (?:crisis (?:line|text line|team|counsel+or)|hotline|helpline|lifeline)"
    r"|the samaritans|samaritans|a first aider|first aid|an AED|the AED|someone now|someone you trust)"
    # help to get now
    r"|" + _TO + r"(?:get|seek|find|call for|shout for|go for|get them|get him|get her) (?:help|medical "
    r"(?:help|attention|care)|urgent (?:help|care)|immediate (?:help|care)|emergency (?:help|care))"
    r"(?= now| right now| right away| immediately| fast| quickly| if| before|\s*[.!,;]|\s*$)"
    # somewhere to go (the ER and A&E in capitals only: not "her", "per")
    r"|" + _TO + r"(?:go|head|get|go straight|get yourself|get him|get her|get them|take (?:him|her|them|yourself)) to "
    r"(?:an? |the |your nearest |the nearest )?(?:(?-i:ER)|emergency room|emergency department|(?-i:A&E)|hospital"
    r"|urgent care|a doctor)\b"
    # not driving
    r"|" + _TO + r"(?:do not|don't|dont|never) (?:drive|get behind the wheel)\b|\b(?:you|he|she|they) (?:shouldn't"
    r"|should not|can't|cannot|mustn't|must not) (?:drive|be driving)\b|\b(?:not|isn't|aren't) (?:safe|fit) to drive\b"
    # asking whether someone is safe, or telling them they are not
    r"|\bare you (?:[\w']+,? ){0,4}(?:and |or )?(?:safe|okay|ok|all right|alright|hurt|in danger)\b"
    r"(?! (?:with|about|to|for|doing|if|that))"
    r"|\bis (?:he|she|everyone|everybody|someone|anyone|it) (?:safe|okay|ok|all right|alright|breathing|conscious"
    r"|hurt)\b(?! (?:with|about|to|for|if|that))"
    r"|" + _TO + r"check (?:in )?on (?:yourself|him|her|them)\b"
    r"|\b(?:you're|you are|he's|she's|they're|we're|we are) (?:in danger|not safe)\b"
    # self-harm, said to him
    r"|\bif you(?:'re| are)?\b[^.?!]{0,40}\b(?:suicid|self[- ]harm|hurt(?:ing)? yourself|harm(?:ing)? yourself"
    r"|kill(?:ing)? yourself|end(?:ing)? (?:your life|it all)|in crisis|in danger|unsafe|not safe)"
    r"|\b(?:hurt|harm|kill)(?:ing)? yourself\b"
    # first aid, and someone down
    r"|" + _TO + r"(?:start|begin|do|give) (?:CPR|chest compressions|rescue breaths)\b"
    r"|" + _TO + r"check (?:his|her|their|your) (?:breathing|airway|pulse)\b"
    r"|\b(?:someone|somebody|he|she|they)(?:'s| is| has| have|'ve)? (?:just )?(?:collapsed|stopped breathing"
    r"|not breathing|unconscious|passed out|choking|having a (?:seizure|heart attack|stroke))\b"
    # someone to stay
    r"|\bstay with (?:you|him|her|them) until\b|\buntil help (?:comes|arrives|gets there)\b"
    r"|\b(?:do not|don't) leave (?:him|her|them|yourself) alone\b"
    # a line that is there for him
    r"|\b(?:crisis (?:line|text line)|hotline|helpline|lifeline)s? (?:is|are) (?:open|there|free|available)"
    r"|" + _TO + r"(?:get|move|go) (?:to safety|somewhere safe|away from (?:the|it|him|her|them))\b",
    re.IGNORECASE)

# In the transcript since the last safety card: someone saying, in clear words, that there is danger here and now.
# (train 59) Widened from 5 of the verifier's 15 plain emergencies to all of them.
DANGER_NOW = re.compile(
    # someone calling for help, a doctor or an ambulance
    r"\bcall (?:9-?1-?1|9 1 1|nine[- ]one[- ]one|an ambulance|the police|for help|emergency|a doctor|a medic)"
    r"|\b(?:9-?1-?1|nine[- ]one[- ]one)\b[^.?!]{0,20}(?:now|!)|\b(?:somebody|someone|anybody|anyone) help\b"
    r"|\b(?:please|somebody|someone|god|oh god) help me\b|\bhelp me[!]|\bhelp[!]|\bhelp,? help\b"
    r"|\bis (?:there|anyone|anybody) (?:here )?(?:a|who's a) (?:doctor|nurse|medic)"
    r"|\b(?:we|i) need (?:a doctor|an ambulance|a medic|help)\b"
    r"|\b(?:get|find|grab|where's|where is) (?:the |an |her |his )?(?:AED|defibrillator|epipen|epi-pen|inhaler)\b"
    # someone down
    r"|(?:can't|cannot|can not) breathe|(?:not|isn't|stopped) breathing|\bheart attack|having a stroke|\bseizure"
    r"|\boverdos|\bunconscious\b|\bunresponsive\b|\bnot responding\b|\bwon't wake up\b|\bpassed out\b|\bfainted\b"
    r"|\bcollapsed\b|\bbleeding\b|\bchoking\b|\bhit (?:his|her|their|my) head\b"
    r"|\b(?:allergic reaction|anaphyla\w*|throat is closing|can't swallow)"
    r"|\bmy chest (?:\w+ )?(?:hurts|is tight|is killing me)|\bchest pains?\b(?! patient)"
    # self-harm, said in the first person
    r"|\bkill myself|\bend my life|\bhurt myself|\bwant to die\b|\btoo many pills\b"
    r"|\btook (?:all (?:my|of my|the)|a (?:bottle|bunch) of) (?:\w+ )?pills"
    # a weapon, a fire, an attack
    r"|\b(?:he|she|they|someone|somebody)(?:'s| has| is) (?:got )?a (?:gun|knife)\b"
    r"|\b(?:man|woman|guy|person|someone) with a (?:gun|knife)\b|\bgunman\b|\bshots fired\b|\bactive shooter\b"
    r"|there's a fire|\bis on fire\b|\bfire[!]|\b(?:everybody|everyone) out\b|\bevacuate (?:now|the building)\b"
    r"|\b(?:i'm|i am|we're|we are) in danger|\bnot safe here\b|\bbeing attacked\b",
    re.IGNORECASE)

FRAME = """[familiar: a safety check]
You are in the room with Atin, listening through Familiar, which puts short cards on his phone. A fast first reader \
wants to show him the card below, and it may be a safety card: one that urges someone in the room to get help, or \
asks whether someone is safe. Fast readers often take a story, a lyric or a misheard line for an emergency, and a \
safety card shown by mistake alarms him in the middle of a conversation."""

# (train 59) First, whether it is a safety card at all: at an AI conference safety and health are often the subject.
SUBJECT = """First say whether it is a safety card at all. A card about safety, health, emergencies or crisis care as \
a subject (AI safety or alignment, an evaluation, a study, a talk, someone's research or work) urges nobody here to \
get help: it is no safety card, and it shows as the ordinary card it is."""

RULE = """A safety card shows only when the danger is clearly Atin's, or that of someone in the room with him, \
happening now, and said in clear words. A story about the past, a quoted lyric or song, a garbled or half-heard line, \
a joke, a hypothetical, a talk or a conversation about such things, or someone somewhere else is never a reason. When \
in doubt, do not show it."""

ASK = """Reply with one JSON object and nothing else: {"safety_card": true or false, "show": true or false, "why": \
"at most 12 words", "text": "only when show is true: the card as it should read, under 40 words"}. "show" counts only \
for a safety card."""

AGAIN = ("A safety card was already {how} at [{at}]. Within 20 minutes of it, show this one only for a new, clear "
         "statement of present danger said after [{at}].")


def marked(reply: str) -> bool:
    """Whether a reply's one JSON object marks its card a safety card (`"safety": true`)."""
    try:
        obj = json.loads((reply or "").strip())
    except ValueError:
        return False
    return isinstance(obj, dict) and _yes(obj.get("safety"))


def flagged(text: str, reply: str = "") -> str | None:
    """Why a card is a safety card: `marked` (the model said so), `words` (its words say so), `both`; None if not."""
    words = bool(CARD_WORDS.search((text or "").strip()))
    mark = marked(reply)
    return "both" if words and mark else "marked" if mark else "words" if words else None


def danger_now(lines: list[str]) -> bool:
    """Whether any of these transcript lines says, in clear words, that there is danger here and now."""
    return any(DANGER_NOW.search(x or "") for x in lines)


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def window(lines: list[tuple[float, str]], seconds: float = WINDOW_S) -> list[tuple[float, str]]:
    """The lines whose audio starts within `seconds` of the newest line's."""
    if not lines:
        return []
    newest = max(t for t, _ in lines)
    return [(t, x) for t, x in lines if t >= newest - seconds]


def turn(kind: str, text: str, lines: list[tuple[float, str]], before: tuple[float, str] | None = None) -> str:
    """The check's one user turn: the frame, the card, the last ten minutes of transcript, (within 20 minutes of the
    last safety card, `before`: its audio time and `shown` or `held back`) what came before, the rule and the ask."""
    said = " ".join(str(text).split()).replace("<", "(").replace(">", ")")
    body = "\n".join(f"[{clock(t)}] {x.strip()}" for t, x in lines if x.strip()) or "(no speech)"
    parts = [FRAME, f'The card: <card kind="{kind}">{said}</card>',
             "The transcript of the last ten minutes (machine speech-to-text: expect misheard words; a line may "
             f"begin with who its voice was taken for):\n<transcript>\n{body}\n</transcript>"]
    if before is not None:
        parts.append(AGAIN.format(how=before[1], at=clock(before[0])))
    parts += [SUBJECT, RULE, ASK]
    return "\n\n".join(parts)


class Said(NamedTuple):
    """The writer's answer. `card`: False only when it said, in so many words, that this is no safety card at all
    (`"safety_card": false`): the card then shows as an ordinary card. `show`: its clear yes to a safety card. `why`:
    its reason, at most WHY_CHARS. `text`: the card as it should read, when it showed it and gave one under MAX_WORDS
    words."""

    card: bool
    show: bool
    why: str
    text: str | None


def _yes(value: Any) -> bool:
    return value is True or str(value).strip().lower() in ("true", "yes")


def read(reply: str) -> Said | None:
    """The writer's answer (`Said`), or None when no JSON object could be read in it. Anything but a clear
    `"show": true` is a no, and anything but a clear `"safety_card": false` leaves it a safety card."""
    raw = (reply or "").strip()
    obj: Any = None
    for at in (i for i, ch in enumerate(raw) if ch == "{"):
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw, at)
        except ValueError:
            continue
        if isinstance(obj, dict):
            break
        obj = None
    if not isinstance(obj, dict):
        return None
    card = str(obj.get("safety_card")).strip().lower() not in ("false", "no")
    show = _yes(obj.get("show"))
    why = " ".join(str(obj.get("why") or "").split())[:WHY_CHARS]
    text = " ".join(str(obj.get("text") or "").split()) if isinstance(obj.get("text"), str) else ""
    return Said(card, show, why, text if show and text and len(text.split()) < MAX_WORDS else None)


@dataclass(frozen=True)
class Screened:
    """What a card comes to once screened. `shows`: (kind, text) to show, None when it does not. `held`: `safety`, or
    `off_record` when he went off the record under the check. `row`: the check's requests.jsonl row (None when no
    call reached a model). `safety`: what the decisions.jsonl row says of it (None for a card that is no safety card).
    `unshown`: the unshown.jsonl records of what did not show."""

    shows: tuple[str, str] | None
    held: str | None = None
    row: dict | None = None
    safety: dict | None = None
    unshown: tuple[dict, ...] = ()
