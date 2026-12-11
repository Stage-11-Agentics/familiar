"""(w16) Wake words: "Hey GregorOvich", "Hey Phosphor", "Hey Familiar" (PROTOCOL.md, w16).

Atin, Thu Dec 3, 10:00 AM, in the room: "if I say hey Grigorovich, or hey familiar or hey phosphor. Those should be
like wake words"; 10:01 AM: "Hey Familiar should be for app and system level stuff".

A final transcript line that addresses an agent by name is a direct question: the server answers it at once, without
waiting for a pause, in that agent's voice (its own canon), whatever agent the session runs. "Hey Familiar" is his
words to the app: an app question when it asks something, else a feedback item (`familiar/help.py`).

The name is a wake word only as an address: "hey" (or what Whisper writes for it) opens a clause, with fillers alone
before it, and the name is followed by a stop, a comma, the end of the line or a word that opens a question. A line
that names two of them ("I think hey Grigorevich, hey Fosper, and hey familiar.") is talk about the wake words, and a
wake after "said", "say", "goes" or a quotation mark is reported speech: neither is an address. Whisper's spellings
are matched by their consonants (Grigorovich, Grigorevich, Gregorovic, Gagorovic; Fosper, Fosfor), measured on the
real sessions' transcripts: `docs/research/w16-wake.md`.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass, field
from typing import Any

GREGOROVICH, PHOSPHOR, FAMILIAR = "gregorovich", "phosphor", "familiar"
SWITCH = "FAMILIAR_WAKE"                  # `off` (or `0`): no wake words; each line is the room's, as before w16


def on() -> bool:
    """Whether wake words are heard: FAMILIAR_WAKE unset, or anything but `off`, `0`, `false`, `no`."""
    return (os.environ.get(SWITCH) or "on").strip().lower() not in ("off", "0", "false", "no")
AGENTS = (GREGOROVICH, PHOSPHOR)          # the voices a direct question goes to; "familiar" is the app's
NAMES = {GREGOROVICH: "GregorOvich", PHOSPHOR: "Phosphor", FAMILIAR: "Familiar"}

# What Whisper writes for "hey" before a name ("Hate familiar should be ...", Dec 3).
GREETINGS = frozenset({"hey", "hay", "hi", "hate", "heh"})
# Words that may stand before "hey" in its clause.
FILLERS = frozenset("oh okay ok so um uh hmm well yeah yes alright right now".split())
# A clause that ends with one of these reports what someone said: "He said, hey Familiar ...".
REPORTING = frozenset("said say says saying goes went go like told tell tells yelled shouted called whispered wrote "
                      "write writes typed type types asked".split())
# A word right after the name (no stop between) that opens what he asks: "Hey Phosphor what is ...". Any other word
# straight after it ("Hey familiar should be for app ...") makes the name a subject, not an address.
OPENERS = frozenset("what what's whats how how's hows who who's whos whom where where's when why which can could "
                    "would will do does did tell give please remind help find show say i i'm im quick any "
                    "got".split())
# (review of 6924467, K4) A verb that opens a question only with a pronoun after it: "Hey Phosphor are we late",
# "Hey Familiar is it recording?", never "Hey familiar should be for app ...", "Hey Phosphor is great" or "Hey,
# Familiar is the app you built?" (a room's line about it, review of f08534c).
INVERTED = frozenset("am are is was were may should shall".split())
PRONOUNS = frozenset("i we you it he she they there this that these those".split())
# Of those, the ones that make what follows a question ("Hey Familiar, how do I end?" is an app question; "Hey
# Familiar, the cards are too small" is a feedback item).
ASKING = frozenset("what what's whats how how's hows who who's whos whom where where's when why which can could "
                   "would will do does did is are was should may am".split())
QUOTES = "\"'“”‘’"
WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")
SENTENCE = re.compile(r"[^.!?…]+(?:[.!?…]+[\"'”’)]*|$)")
STOPS = ".!?…,;:–—-"

# Each agent's name, as consonants (`skeleton`), and how far a heard name may be from it. Familiar's is an everyday
# word's neighbour ("family", "female"), so only its own consonants count, from one word.
SKELETONS = {GREGOROVICH: ("grgrvk", 1), PHOSPHOR: ("fsfr", 1), FAMILIAR: ("fmlr", 0)}
MIN_HEARD = {GREGOROVICH: 5, PHOSPHOR: 3, FAMILIAR: 4}
# (review of f08534c) Phosphor's consonants as Whisper writes them (Fosper, Fosfor, Phosphorus): f, s, f or p, r. One
# consonant off is otherwise a name of the room's ("Hey Fisher", "Hi Foster", "phosphate"), never his address.
SHAPES = {PHOSPHOR: re.compile(r"fs[fpv]rs?")}   # a heard name shorter than this, as consonants, is not it


def skeleton(word: str) -> str:
    """A word's consonants, as speech-to-text spells them several ways: `Grigorevich`, `Gregorovic` and
    `Gregorovitch` are all `grgrvk`; `Phosphor`, `Fosfor` are `fsfr`."""
    w = re.sub(r"[^a-z]", "", word.lower())
    w = re.sub(r"(.)\1+", r"\1", w)                       # doubled letters: once
    for a, b in (("ph", "f"), ("tch", "ch"), ("ch", "k"), ("ck", "k"), ("c", "k"), ("q", "k"), ("w", "v"),
                 ("z", "s"), ("x", "ks")):
        w = w.replace(a, b)
    return re.sub(r"[aeiouyh]", "", w)


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def name_of(heard: str, joined: bool = False) -> str | None:
    """The agent a heard name is, or None. `joined`: two words heard as one name ("Gregor Ovich"), never Familiar's
    ("family are")."""
    s = skeleton(heard)
    for agent, (target, off) in SKELETONS.items():
        if joined and agent == FAMILIAR:
            continue
        shape = SHAPES.get(agent)
        if (len(s) >= MIN_HEARD[agent] and s[:1] == target[:1] and _distance(s, target) <= off
                and (shape is None or shape.fullmatch(s))):
            return agent
    return None


@dataclass(frozen=True)
class Wake:
    """A wake word heard as an address: whose name (`agent`: gregorovich, phosphor or familiar), his words with it
    (what follows it in the line, else what came before it in its sentence; "" when it stands alone), and where in the
    line the wake starts."""

    agent: str
    words: str
    at: int


@dataclass(frozen=True)
class _Hit:
    agent: str
    start: int          # the greeting's first character
    end: int            # just past the name
    sentence: tuple[int, int]


def _plain(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def _hits(text: str) -> list[_Hit]:
    """Every greeting followed by an agent's name, address or not."""
    words = [(m.start(), m.end(), m.group().lower()) for m in WORD.finditer(text)]
    sentences = [(m.start(), m.end()) for m in SENTENCE.finditer(text) if m.group().strip()]
    out: list[_Hit] = []
    for i, (a, b, w) in enumerate(words):
        if w not in GREETINGS or i + 1 >= len(words):
            continue
        if text[b:words[i + 1][0]].strip(" ,"):
            continue                                      # "Hey. Phosphor ..." is no name after a greeting
        n1 = words[i + 1]
        agent, end = name_of(n1[2]), n1[1]
        if agent is None and i + 2 < len(words) and not text[n1[1]:words[i + 2][0]].strip(" -"):
            agent, end = name_of(n1[2] + words[i + 2][2], joined=True), words[i + 2][1]   # "Gregor Ovich"
        if agent is None:
            continue
        sentence = next((s for s in sentences if s[0] <= a < s[1]), (0, len(text)))
        out.append(_Hit(agent, a, end, sentence))
    return out


def _address(text: str, h: _Hit) -> bool:
    """Whether the hit is said to the agent: it opens a clause (fillers alone before it), is not reported, and the
    name is followed by a stop, the end, or a word that opens what he asks."""
    ss, _ = h.sentence
    before = text[ss:h.start]
    if before.rstrip().endswith(tuple(QUOTES)):
        return False                                      # 'He said "Hey Familiar ...'
    clause_at = max(before.rfind(c) for c in ",;:–—") + 1
    lead = [w.lower() for w in WORD.findall(before[clause_at:])]
    if any(w not in FILLERS for w in lead):
        return False                                      # "I think if I say hey Grigorovich"
    earlier = [w.lower() for w in WORD.findall(_plain(before[:clause_at]))]
    if earlier and earlier[-1] in REPORTING:
        return False                                      # "And he goes, hey Phosphor, ..."
    after = text[h.end:].lstrip(" ")
    if not after or after[0] in STOPS or after[0] in QUOTES:
        return True
    nxt = WORD.findall(_plain(after))[:2]
    if not nxt:
        return False
    if nxt[0].lower() in INVERTED:                        # (K4) "Hey Phosphor are we late?"; never "... should be"
        if len(nxt) < 2:
            return False
        return nxt[1].lower() in PRONOUNS                 # never "Phosphor is a great name, isn't it?"
    return nxt[0].lower() in OPENERS


def _tidy(text: str) -> str:
    words = text.strip().lstrip(STOPS + QUOTES + " ").rstrip(",;:-–— ").split()
    while words and words[0].strip(STOPS + QUOTES).lower() in FILLERS | GREETINGS:
        words.pop(0)
    return " ".join(words).lstrip(STOPS + QUOTES + " ").rstrip(",;:-–— ")


def read(text: str) -> Wake | None:
    """The wake word `text` (one final transcript line) opens with or holds as an address, or None. A line that names
    two different agents, or the same one twice in one sentence, talks about the wake words: None."""
    text = _plain(text or "")
    hits = _hits(text)
    if not hits or len({h.agent for h in hits}) > 1:
        return None
    if any(a.sentence == b.sentence for i, a in enumerate(hits) for b in hits[i + 1:]):
        return None                                       # "hey Familiar or hey Familiar": a mention
    h = next((h for h in hits if _address(text, h)), None)
    if h is None:
        return None
    after = _tidy(text[h.end:])
    if WORD.search(after):
        return Wake(h.agent, after, h.start)
    before = _tidy(text[h.sentence[0]:h.start])           # "What should I ask her, hey Phosphor?"
    if WORD.search(before):
        end = text[h.end:h.sentence[1]].strip()
        return Wake(h.agent, before + ("?" if end.startswith("?") and not before.endswith("?") else ""), h.start)
    return Wake(h.agent, "", h.start)


def asks(words: str) -> bool:
    """Whether his words to Familiar ask something (an app question) rather than say something (a feedback item)."""
    first = WORD.match(_plain(words.strip()))
    return words.rstrip(" \"'”)").endswith("?") or (first is not None and first.group().lower() in ASKING)


# --- the action, and its request -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Direct:
    """A direct question to an agent: whose voice answers (`agent`), his question, the line(s) it came in, and (set by
    the server as it asks) the room's lines just before it, as (audio start, text)."""

    agent: str
    question: str
    line: str
    ids: tuple[str, ...] = field(default=(), compare=False)
    lines: tuple[tuple[float, str], ...] = field(default=(), compare=False)
    said: float = field(default=0.0, compare=False)   # when the wake was said, in seconds on the session's clock
    alone: bool = field(default=False, compare=False)  # the name called alone, the question on the next line


RESTATE_S = 20.0        # a question to the same agent this soon after another, holding all its words, restates it
RESTATE_SHARE = 0.75    # called alone first: the earlier question's content words, this share of the later one's
MORE = frozenset("more other else another".split())     # words that ask past the first answer: never said again
# Words that say nothing of what is asked: a restatement is told from a follow-up by the rest (review of 6924467, K1:
# "who is the first speaker?" then "who is the second speaker?" is a new question). Names, ordinals, pronouns of
# others ("she", "he"), the question words and the prepositions ("where is lunch?" / "when is lunch?", "who is he?" /
# "who is he with?"), and "after", "next", "that" are kept: they are what a follow-up changes.
FUNCTION = frozenset("a an the is are was were be been being am do does did done can could would will should shall "
                     "may might must i i'm im me my you your it it's its and or but so um uh oh okay ok well like "
                     "just really please hey hi".split())
FOLDED = {"what's": "what", "whats": "what", "who's": "who", "whos": "who", "whom": "who", "where's": "where",
          "how's": "how", "hows": "how", "when's": "when", "why's": "why"}   # "Who's speaking next?" is "who ..."


def _content(question: str) -> set[str]:
    words = (x.lower().replace("’", "'") for x in WORD.findall(_plain(question)))
    return {w for w in (FOLDED.get(x, x) for x in words) if w not in FUNCTION}


def restates(later: Direct, earlier: Direct) -> bool:
    """Whether `later` says `earlier` again (Dec 3: "Hey Grigorovich, what's something I should ask the first
    speaker?", then 12 s later "Hey Grigorevich." "What's something I should ask the first speaker tomorrow?"): to
    the same agent, within `RESTATE_S` of it, with the same content words (`FUNCTION` words aside: "Who's speaking
    next?" again), or, when he called the name alone first and then asked (`Direct.alone`: calling again because
    nothing came, as on Dec 3), every content word of it and few more (the earlier's are `RESTATE_SHARE` of its
    own), none of them `MORE`. Its answer takes the earlier's place. Anything else is a question of its own: "who is
    speaking in room B?" then "who is speaking in room B tomorrow?", "where is lunch?" then "when is lunch?" (by
    their words alone the first of those is Dec 3's pair; the name said alone is what told them apart)."""
    if later.agent != earlier.agent or not 0.0 <= later.said - earlier.said <= RESTATE_S:
        return False
    before, after = _content(earlier.question), _content(later.question)
    if not before or not before <= after or (after - before) & MORE:
        return False
    return after == before or (later.alone and len(before) >= RESTATE_SHARE * len(after))


FRAME = """[familiar: a direct question]
Atin spoke to you by name, out loud, in the room ("hey {name}"). It is a direct question to you, not the room's talk: \
answer it now, in your own voice, as plainly and usefully as you can, the answer in the first sentence: under 40 \
words when that does it, longer when he asks for length or the question needs it, up to 250 words. His phone shows it \
whole. Never NOTHING unless he asked nothing.{schedule}

{room}"""
SCHEDULE = " Never say you lack the schedule: his day and the programme are below."   # only when they are

ASK = """{day}{lines}He said, by speech-to-text (expect misheard words, names especially): "{line}"
His question to you: "{question}"

Reply with exactly one JSON object and nothing else: {{"kind": "answer", "text": "..."}}; \
{{"kind": "question", "text": "..."}} when what he asks for is a question to ask someone; or {{"kind": "say", "text": \
"the line, under 40 words"}} when he asks you to say something out loud (it is offered to him to speak, in your \
voice)."""


def turn(d: Direct, name: str, room: str, day: str, stable: str = "") -> list[dict[str, Any]]:
    """The user turn of a direct question: the frame, where he is and the programme (`stable`: no clock words; one
    block, cached for the hour, the same text for every direct question of the session), then his day now, the
    room's last lines and his words."""
    lines = ""
    if d.lines:
        shown = "\n".join(f"[{_clock(t)}] {x}" for t, x in d.lines)
        lines = f"The room's last lines before he asked (speech-to-text):\n<transcript>\n{shown}\n</transcript>\n\n"
    schedule = SCHEDULE if stable.strip() or day.strip() else ""
    first = FRAME.format(name=name, room=room.strip() or "", schedule=schedule).strip() + (
        f"\n\n{stable.strip()}" if stable.strip() else "")
    return [{"type": "text", "text": first, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": ASK.format(day=day, lines=lines, line=d.line.strip(),
                                                question=d.question.strip())}]


def _clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def programme_text(at: dt.datetime, personal: bool = True) -> tuple[str, str]:
    """What a direct question knows of the programme: (the stable part, for the cached block; the part that moves
    with the clock, before his question). Both are W16 Schedule's (`familiar.programme.for_turn`, the one reader of
    the programme: the whole of it, then the time, what is on now and next and, in a personal session, his picks).
    None with FAMILIAR_PROGRAMME off, which keeps the programme out of every model request (Captain, 10:29 AM), or
    with no programme. It reads files: call it off the event loop."""
    try:
        from familiar import programme  # it reads the people file: only when asked
        stable, now = programme.for_turn(at, personal)
    except Exception:                                     # noqa: BLE001 - a programme not read costs it, never the ask
        return "", ""
    return stable.strip(), f"{now.strip()}\n\n" if now.strip() else ""
