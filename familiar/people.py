"""A name heard, a person shown (PROTOCOL.md, T3 and T4): the people file, the introductions that name someone in it,
and the names mentioned outside one.

The people file (FAMILIAR_PEOPLE, or `listen --people`) is a JSON object with a `people` list, or a `data.js` of the
form `window.PEOPLE = {...};`. An introduction is one of `I'm <name>`, `I am <name>`, `my name
is <name>`, `this is <name>`, `meet <name>`, case and punctuation ignored. `<name>` is a person's full name, or their
first name when no one else in the file shares it; the exact spelling of a name wins over its accent-folded form, and
a first name followed by any word but those PROTOCOL.md lists is the start of a longer name, in any case. `this is`
and `meet` count only at the start of a clause or after lead-ins that begin it (`and`, `so`, `oh`...); no
introduction crosses a sentence boundary. A first name two people share shows nothing.

A mention (T4) is a full name, or the first and last words of a longer one, that no one else in the file has; or a
first name no one else shares, written with a capital, not opening its line or sentence, after no article, before no
capitalised word but `I` and its contractions, and not one of ORDINARY. Either may be possessive. `Recall` keeps a
session's person cards: an introduced card once per person, a mentioned card only when no card of that person went
out in the last RESHOW_S seconds ((d1) the server's: REPEAT_S, back to RESHOW_S once he rated the person's newest
card). A person with `"speakable": false` is never carded from speech, though their name
still counts when deciding whether a name is shared; `shown_as`, when present, is the name a card shows. Pure: no
network, no model; the caller passes the clock.

A name said with a letter off (w5) counts too, in an introduction or a mention, only where no name matches exactly at
that place: a multi-word full name, or the first and last words of a longer one, said in as many words, each written
with a capital and the word after them not (`I` and its contractions aside); each word equal to the name's (folded),
or, for a name word of NEAR_LETTERS or more letters, the same but for one letter changed into one that speech-to-text
confuses with it by sound (SOUND_ALIKE: m and n, b and p, d and t, f and v, s and z, either way; no letter added,
dropped or swapped); at least one word equal; and exactly one person in the file that near (`Marlow Brentice` for
`Marlow Prentice`). Near two or more, it names no one and still takes its words. Its card carries `heard_as`, the words
as they were heard.

When a person speaks at the conference (w6), the file gives `speaking` (one line, e.g. "Sat Dec 5, 12:10–12:40 PM,
Stage 1") and `talks` ({date, start, day, time, stage, kind, title, url}; `date` and `start` the conference's local date
and 24-hour time, `time` the span as printed). A card carries `speaking` as it is and each talk as two instants
(`starts_at`, and `ends_at` from `end` or the end of `time`) with its `stage` and `title`, so a viewer can say on its
own clock whether the talk is still to come.

A person's `sounds_like` (w6) is a list of what the ear writes for their name (`Myra` for Mira, `Bastien` for Bastian),
curated by hand for that person. An entry heard, only where no name matches exactly or with a letter off at that place,
counts like the name, in an introduction or not, and its card carries `heard_as`: the same words, each word written
with a capital where the entry writes it with one, the word after them not (`I` and its contractions aside). A
one-word entry also stands in for any one word of the person's multi-word name (`Renn Orr` for Wren Orr when
`Renn` is an entry, `Hugo NASA`). An entry two people's lists share, or one that is someone else's first name, is a
tie (the lead, Nov 30, 10:24 PM: "show both cards rather than one guess"): each of the two is carded, `mentioned`,
each with its `heard_as`, and an introduction of it introduces neither; shared by three or more, it names no one and
still takes its words.
Outside an introduction a one-word entry also counts only as a first name alone would, written with a capital and
after no article. Either may open its line or sentence only when it is that whole sentence (w6): `Wren.`, `Bastien.`,
`NASA`; never `NASA spread fast` or `Myra, hi`.

An entry whose `kind` is `attendee` (w12: an attendee list the operator supplies) is named only by their full name said
exactly, every word (case, punctuation and accents ignored), and only where no one else's name heard at that place
(exactly, with a letter off or as a `sounds_like` entry) covers as many of its words or more, and none starts inside it
and runs on past its end; a shorter name gives way (`Corwin Kole` is the attendee, not the one-word `Corwin`). Never by
a first name alone, in an introduction or not, by first and last words, with a letter off, or by their own
`sounds_like`. Their name is read without asides in brackets or double quotes and without anything after a comma, `/`
or `|` (`Halvard Ystad (Hal)`, `Rafferty Roux, @handle on X`); one of a single word names no one, nor does one
whose slug is someone else's. Attendees are left out of everyone else's indexes (a first name or name they share with
someone else is not shared; they join no tie), out of the listener's roster and the Whisper names prompt. Said
exactly, an attendee's name is a name like any other: it takes its words (a first name inside it is not read alone)
and ends an introduction.

An entry whose `kind` is `agent` (w14: an AI agent attending) is named only by its full name said exactly, every word
(case, punctuation and accents ignored: `Claude Code` and `claude code` alike, but see `capital`), never by a first
word alone, `docs_name`, a letter off or `sounds_like`, never right after `a`, `an` or `the` (`the herald`, `a
bracken`), and only where the name itself is greeted or described and the name, or its description's last word,
closes its clause. Greeted: `Hi`, `Hey`, `Hello` or
`Thanks` right before it, nothing between, and punctuation or the line's end right after it (`Hey Trellis.`; never `Hey,
Trellis`, `Hey Trellis's founder`, `Hey Claude Code users` or `Trellis, can you hear me?`). Described: one of
AGENT_WORDS right before it and the name then followed by punctuation, the line's end or a word of NEXT_PHRASE (`the
agent Bracken.`, `the agent Trellis at lunch`; never `an AI Claude Code plugin`); or after it, past at most a comma and
`is`, `was` or `'s`, `a`, `an` or `the` and then AGENT_WORDS followed by punctuation or the line's end (`Trellis is an
AI agent.`, `Trellis, the bot.`, `Lichen's a bot`; never `Trellis is AI.`, `Claude Code is the agent loop`, `Ethos, the
AI Act`). Such a word anywhere else, in the line or the one before, names no agent, and nor does a name that opens a
longer name or a title (`Hey Tarn Sato`, `the AI Slate Talk`). An agent whose `capital` is true, or absent with a
one-word name in EVERYDAY_AGENT_NAMES, matches only where every word of its name is written with a capital (`Hey
Herald`, never `the AI herald`). It is matched apart, after everyone else: it takes no one's words and is in no one
else's index, the roster or the names prompt, and no word another name took (a person's, said exactly, with a letter
off, as a `sounds_like` that counts or as a first name alone; a stranger met's, `apart`) is read as an agent's. A person
in the file with the agent's name (said, folded) always wins: that agent is never named. Two agents with one name name
no one. `Recall` shows an agent's card at most once a session (`once`); the card says it is an AI agent attending.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote
from zoneinfo import ZoneInfo

from familiar.research import link_text, web_address

Person = dict[str, Any]

INTRODUCTIONS = (("im",), ("i", "am"), ("my", "name", "is"), ("this", "is"), ("meet",))
FIRST_PERSON = {("im",), ("i", "am"), ("my", "name", "is")}
# What may stand just before `this is` or `meet` when no punctuation does, and still leave it an introduction.
LEAD_INS = frozenset({"and", "but", "so", "now", "well", "oh", "ok", "okay", "hi", "hello", "hey", "yes", "um", "uh",
                      "everyone", "everybody", "all", "folks", "please", "also", "then", "actually"})
# What may follow a first name without making it the start of a longer name (PROTOCOL.md): the end, a comma, one of
# these words, or the three words `by the way`. Any other word is taken as a surname not in the file.
AFTER_NAME = frozenset({"speaking", "here", "and", "from", "at", "with"})
AFTER_NAME_PHRASE = ("by", "the", "way")
# Ordinary capitalised words that are also someone's first name: alone, they name no one (PROTOCOL.md, w4).
ORDINARY = frozenset({"christian", "dean"})
ARTICLES = frozenset({"a", "an", "the"})
# `I` and its contractions, apostrophe gone: the only capitalised words that may follow a first name alone.
I_FORMS = frozenset({"I", "Im", "Id", "Ill", "Ive"})
# What ends a sentence before a word (it then opens one), and what opens a quote or an aside (taken the same way).
SENTENCE_END = frozenset(".!?…:\n")
OPENERS = frozenset("\"“”‘'([{«")
TITLES = frozenset({"mr", "mrs", "ms", "dr", "prof", "st"})  # `Dr. Saoirse` does not open a sentence
RESHOW_S = 600.0  # a mentioned card re-shows only when no card of that person went out in the last 10 minutes
# (d1, the Captain, Dec 5) In `serve`, the same person's repeat is an hour, unless he rated or asked about their last
# card: then the 10 minutes above. Day one re-carded people again and again from the same talk.
REPEAT_S = 3600.0
# (d1) What says, in a card's sentence, that someone is at the event: a card that names a person the people file marks
# not coming loses each such sentence (day one: two cards called a speaker who had cancelled "here" and "on the
# attendee list").
PRESENT = re.compile(
    r"\b(?:is|are|was|were|be|been|'s|’s)\s+(?:also\s+|actually\s+|probably\s+|likely\s+)?(?:here|present|attending"
    r"|in\s+attendance|in\s+the\s+room|on\s+site|at\s+(?:the\s+)?(?:conference|event|venue))\b"
    r"|\bhere\s+(?:today|tonight|this\s+(?:week|weekend))\b|\bin\s+attendance\b|\bin\s+the\s+room\b"
    r"|\b(?:attendee|attendees|guest|speaker|speakers)(?:'|’)?\s+list\b"
    r"|\b(?:find|catch|meet|ask|grab|corner)\s+(?:him|her|them)\b", re.I)
SENTENCES = re.compile(r"(?<=[.!?…])\s+")
NOT_COMING = "not coming"  # (d1) the `status` phrase (case aside) that says a person is not at the event
HEARD = ("introduced", "mentioned")
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MAX_CARD_WORDS = 39  # a card's text is under 40 words
DASHES = frozenset("—–")
INITIAL_MARK = "."  # the period of a middle initial (`Petra J. Brandt`) may stand inside a name
POSSESSIVE = "'s"  # a possessive `'s` is a mark of its own: the name before it is spoken of, never introduced
# Lowercase words that may stand inside a longer name an introduction could not settle (`Mara van Dijk`).
PARTICLES = frozenset({"van", "von", "de", "der", "den", "da", "das", "do", "dos", "di", "del", "della", "du", "la",
                       "le", "ter", "ten", "bin", "ibn", "al", "el", "y"})
APOSTROPHES = "'’`"
NEAR_LETTERS = 5  # a name word this long or longer may be said with one sound-alike letter (w5); a shorter one, exactly
TALK_ZONE = ZoneInfo("America/Los_Angeles")  # the conference's clock: a talk's `date` and `start` are its local time
CLOCK_24 = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")
# The end of a printed span, `12:00–12:30 PM` or `11:30 AM–12:00 PM`: the last time in it, with its AM or PM.
SPAN_END = re.compile(r"(\d{1,2}):(\d{2})\s*([AaPp])\.?\s*[Mm]\.?\s*$")

ATTENDEE = "attendee"  # (w12) a `kind` that is named only by the exact full name, and is off the roster
ASIDE = re.compile(r"\([^)]*\)|\[[^\]]*\]|\"[^\"]*\"|“[^”]*”")  # (w12) a nickname or note inside an attendee's name
NAME_END = re.compile(r"[,/|]")  # (w12) what ends an attendee's name as said: `Rafferty Roux, @handle on X`
SOUNDS_LIKE = "sounds_like"  # (w6) a person's list of what the ear writes for their name
# (w12) The kinds of a person's `links`: any other kind is `other`.
LINK_KINDS = frozenset({"x", "site", "profile", "schedule", "bluesky", "linkedin", "github", "scholar", "substack",
                        "youtube", "lesswrong", "huggingface", "other"})
MAX_LINKS = 40  # (w12) a card carries at most this many of a person's links
ALONE_AFTER = SENTENCE_END  # (w6) what may follow a first name or one-word entry that opens its sentence: its end
TIE_MAX = 2  # (w6) an entry heard that may be this many people shows each one's card; more, no one's
AGENT = "agent"  # (w14) a `kind` named only by the exact full name, and only when the talk is about or to it
AGENT_WORDS = frozenset({"agent", "agents", "ai", "ais", "bot", "bots"})  # (w14) next to a name, it describes an agent
GREETINGS = frozenset({"hi", "hey", "hello", "thanks"})  # (w14) right before an agent's name, it addresses the agent
# (w14) After `the agent <Name>`, a word that starts the next phrase, so the name has closed its own (`the agent Trellis
# at lunch`); after a greeting or a description's last word only punctuation or the line's end closes it.
NEXT_PHRASE = frozenset({"at", "in", "on", "from", "with", "for", "to", "by", "about", "and", "or", "but"})
COPULAS = frozenset({"is", "was"})  # (w14) `Trellis is an AI agent`
# (w14) One-word agent names that are everyday words: such an agent matches only as written with a capital (`capital`)
# (w14) The attending agents' one-word names that are common English words (a dictionary's lowercase entries): absent
# `capital`, they count only as written with a capital. Everett is a proper name, tamsu no word.
EVERYDAY_AGENT_NAMES = frozenset({"herald", "slate", "bracken", "lichen", "heron", "tarn", "silt", "trellis", "ethos"})
AGENT_LISTED = "AI agent attending"  # (w14) an agent's `listed_as` when the file gives none
AGENT_LINE = f"An {AGENT_LISTED}."  # (w14) what an agent's card says it is

Token = tuple[str, str, str]  # (raw word, exact spelling, accent-folded spelling); a mark is (mark, "", "")
Span = list[int]  # the token indexes of a name's words, in order
EXACT, NEAR, SOUNDS = "exact", "near", "sounds"  # how a name was matched at a place


class Found(NamedTuple):
    """A name said at a place: everyone it may name (more than one: no one), its tokens, and how it matched."""

    people: list[Person]
    span: Span
    how: str


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _lex(text: str) -> list[Token]:
    """The words and marks of `text`. A word is `(raw, exact, folded)`: raw as written, exact casefolded with accents
    kept, folded with accents gone; a mark (punctuation, a line break) is `(mark, "", "")`. A possessive `'s` is the
    mark POSSESSIVE (`Saoirse's`, `BRANDT'S`); any other apostrophe inside a word vanishes (`I'm` is `im`), and one
    outside a word is a mark (an opening quote: `'Will you come?'`); hyphens separate words."""
    text = unicodedata.normalize("NFC", str(text))
    possessive = rf"(?<=[^\W_])[{APOSTROPHES}][sS](?![^\W_])"
    text = re.sub(rf"(?<=[^\W_])(?!{possessive})[{APOSTROPHES}](?=[^\W_])", "", text)
    out: list[Token] = []
    for m in re.finditer(rf"{possessive}|[^\W_]+|[^\w\s-]|\n", text):
        word = m.group()
        if word[0] in APOSTROPHES and len(word) == 2:
            out.append((POSSESSIVE, "", ""))
        elif re.match(r"[^\W_]", word):
            exact = word.casefold()
            out.append((word, exact, _fold(exact)))
        else:
            out.append((word, "", ""))
    return out


def _is_word(t: Token) -> bool:
    return bool(t[1])


def words(text: str) -> list[str]:
    """Lowercase words with accents and punctuation gone (`I'm` is `im`)."""
    return [t[2] for t in _lex(text) if _is_word(t)]


# Letters speech-to-text confuses by sound (the lead's ruling, Nov 30): the only change a name said with a letter off
# may carry, either way.
SOUND_ALIKE = frozenset(frozenset(pair) for pair in ("mn", "bp", "dt", "fv", "sz"))


def _sound_alike(a: str, b: str) -> bool:
    """Whether `a` is `b`, or `b` with exactly one letter changed into its SOUND_ALIKE partner."""
    if a == b:
        return True
    if len(a) != len(b):
        return False
    diff = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    return len(diff) == 1 and frozenset(diff[0]) in SOUND_ALIKE


def _near_name(said: tuple[str, ...], form: tuple[str, ...]) -> bool:
    """Whether the folded words said are a name form with a letter off (w5): each word equal to the form's, or one
    sound-alike letter from it when the form's word has NEAR_LETTERS or more letters; at least one word equal."""
    return (len(said) == len(form) and any(s == f for s, f in zip(said, form, strict=True))
            and all(s == f or (len(f) >= NEAR_LETTERS and _sound_alike(s, f)) for s, f in zip(said, form, strict=True)))


def _span(toks: list[Token], i: int, n: int) -> Span | None:
    """The n words said together from token i: nothing between them but an initial's period (`W.`)."""
    out: Span = []
    k = i
    while len(out) < n:
        if k >= len(toks):
            return None
        if _is_word(toks[k]):
            out.append(k)
        elif not (out and toks[k][0] == INITIAL_MARK and k == out[-1] + 1 and len(toks[out[-1]][0]) == 1
                  and k + 1 < len(toks) and _is_word(toks[k + 1])):
            return None
        k += 1
    return out


def _name_words(name: str) -> list[list[Token]]:
    """A name's words, split at spaces only (`Jean-Luc` is one word of two tokens)."""
    return [ws for ws in ([t for t in _lex(w) if _is_word(t)] for w in name.split()) if ws]


def is_attendee(person: Person) -> bool:
    """(w12) Whether the people file lists the person as an attendee (`"kind": "attendee"`, case aside)."""
    kind = person.get("kind")
    return isinstance(kind, str) and kind.strip().casefold() == ATTENDEE


def is_agent(person: Person) -> bool:
    """(w14) Whether the people file lists the entry as an AI agent attending (`"kind": "agent"`, case aside)."""
    kind = person.get("kind")
    return isinstance(kind, str) and kind.strip().casefold() == AGENT


def capital(person: Person) -> bool:
    """(w14) Whether an agent's name matches only where every word of it is written with a capital: the entry's
    `capital` when true or false, else whether its name is one word of EVERYDAY_AGENT_NAMES."""
    value = person.get("capital")
    if isinstance(value, bool):
        return value
    said = words(str(person.get("name") or ""))
    return len(said) == 1 and said[0] in EVERYDAY_AGENT_NAMES


def kept_apart(person: Person) -> bool:
    """(w12, w14) Whether the entry is matched apart from everyone else (an attendee or an agent): it is in no one
    else's index, and not on the listener's roster or in the Whisper names prompt."""
    return is_attendee(person) or is_agent(person)


def _said_name(name: str) -> str:
    """(w12) An attendee's name as it is said: asides in brackets or quotes dropped (`Juniper "June" Solberg`,
    `Halvard Ystad (Hal)`), and nothing after a comma or slash (`Tidewrack / Felix` is `Tidewrack`)."""
    return NAME_END.split(ASIDE.sub(" ", name), maxsplit=1)[0]


said_name = _said_name  # (w13) the voices' names compare a whole name as the cards do (`familiar.speakers`)


def _unique(ps: list[Person]) -> list[Person]:
    out: list[Person] = []
    for p in ps:
        if all(p is not q for q in out):
            out.append(p)
    return out



def _slug(name: str) -> str:
    return "-".join(words(name))


def sounds_like(person: Person) -> list[str]:
    """A person's `sounds_like` entries (w6): the list's non-empty strings, spaces collapsed; anything else is
    ignored, so a malformed list never costs anyone their card."""
    entries = person.get(SOUNDS_LIKE)
    if not isinstance(entries, list):
        return []
    return [" ".join(e.split()) for e in entries if isinstance(e, str) and e.strip()]


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _photo(person: Person) -> str | None:
    photos = _list(person.get("photos"))
    first = photos[0] if photos else None
    src = first.get("src") if isinstance(first, dict) else first
    return src if isinstance(src, str) and src else None        # (W9) a src of another type counts as missing


def _wall(date: str, hour: int, minute: int) -> dt.datetime | None:
    """`date` (YYYY-MM-DD) at hour:minute on the conference's clock, or None when either is not a real time."""
    try:
        return dt.datetime.combine(dt.date.fromisoformat(date), dt.time(hour, minute), TALK_ZONE)
    except (TypeError, ValueError):
        return None


def _span_end(talk: dict[str, Any]) -> tuple[int, int] | None:
    """A talk's end as (hour, minute): its `end` (24-hour) when given, else the last time of its printed `time`."""
    m = CLOCK_24.match(str(talk.get("end") or ""))
    if m:
        return int(m[1]), int(m[2])
    m = SPAN_END.search(str(talk.get("time") or ""))
    if not m or not 1 <= int(m[1]) <= 12:
        return None
    return int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0), int(m[2])


def talks(person: Person) -> list[dict[str, Any]]:
    """A person's talks as a card carries them (w6), in order of start: {starts_at, ends_at, stage, title}, the times
    ISO 8601 with the conference's offset (`ends_at` None when the file gives no end after the start). A talk without
    a real `date` and 24-hour `start` is left out. (w7) A talk also carries `description` and `url` when the file gives
    them (non-empty strings), for the phone's full card."""
    out = []
    for talk in _list(person.get("talks")):
        if not isinstance(talk, dict):
            continue
        m = CLOCK_24.match(str(talk.get("start") or ""))
        start = _wall(str(talk.get("date") or ""), int(m[1]), int(m[2])) if m else None
        if start is None:
            continue
        hm = _span_end(talk)
        end = _wall(start.date().isoformat(), *hm) if hm else None
        item = {"starts_at": start.isoformat(), "ends_at": end.isoformat() if end and end > start else None,
                "stage": text_field(talk, "stage").strip(), "title": text_field(talk, "title").strip()}
        item.update({k: v.strip() for k in ("description", "url") if isinstance(v := talk.get(k), str) and v.strip()})
        out.append(item)
    return sorted(out, key=lambda t: dt.datetime.fromisoformat(t["starts_at"]))


def _text(person: Person, key: str) -> str:
    value = person.get(key)
    return " ".join(value.split()) if isinstance(value, str) else ""


def text_field(entry: dict[str, Any], key: str) -> str:
    """(W9) A field as the file writes it when it is a string, else empty: a list or a number counts as missing."""
    value = entry.get(key)
    return value if isinstance(value, str) else ""


def site_profile(person: Person) -> dict[str, Any] | None:
    """(w7) The person's own profile on the conference's ticket site, as the full card shows it: {line, about, links,
    url} (about keeps its paragraphs; links are the strings among them), or None when the entry has none. (w13) Also
    `line_md` and `about_md`, the same words with inline markdown links, when the file has them (it sets them only
    where a link exists); the phone draws them in place of the plain ones."""
    raw = person.get("site_profile")
    if not isinstance(raw, dict):
        return None

    def paragraphs(key: str) -> str:
        text = raw.get(key) if isinstance(raw.get(key), str) else ""
        return "\n\n".join(" ".join(p.split()) for p in text.split("\n\n") if p.strip())

    links = [x.strip() for x in _list(raw.get("links")) if isinstance(x, str) and x.strip()]
    out = {"line": _text(raw, "line"), "about": paragraphs("about"), "links": links, "url": _text(raw, "url")}
    marked = {"line_md": " ".join(_text(raw, "line_md").split()), "about_md": paragraphs("about_md")}
    out |= {k: v for k, v in marked.items() if v}
    return out if any(out.values()) else None


def links(person: Person) -> list[dict[str, str]]:
    """(w12) A person's `links` as a card carries them, in the file's order: {kind, url, label}. An entry counts only
    when it is an object whose `url`, trimmed, is an http or https address with a host; `kind` is trimmed and
    lower-cased, and `other` when it is not one of LINK_KINDS (or not a string); `label`, spaces collapsed, is left out
    when empty or not a string. The same url twice keeps the first; at most MAX_LINKS. Anything else is ignored, so a
    malformed list never costs anyone their card."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in _list(person.get("links")):
        if len(out) == MAX_LINKS:
            break
        url = entry.get("url") if isinstance(entry, dict) else None
        if not isinstance(url, str) or not web_address(url := url.strip()) or url in seen:
            continue
        kind = entry.get("kind").strip().lower() if isinstance(entry.get("kind"), str) else ""
        item = {"kind": kind if kind in LINK_KINDS else "other", "url": url}
        label = " ".join(entry["label"].split()) if isinstance(entry.get("label"), str) else ""
        out.append({**item, "label": label} if label else item)
        seen.add(url)
    return out


def x_bio(person: Person) -> str:
    """(w12) The person's bio on X, from the file's `x_bio` {handle, bio, read}: the bio trimmed, its lines kept as
    paragraphs joined by a blank line, spaces in each collapsed; empty when there is none or it is of the wrong type."""
    raw = person.get("x_bio")
    bio = raw.get("bio") if isinstance(raw, dict) else None
    if not isinstance(bio, str):
        return ""
    return "\n\n".join(" ".join(line.split()) for line in bio.splitlines() if line.strip())


def status(person: Person) -> tuple[str | None, str]:
    """(w7) What the people file says about whether the person is coming: (`status`, `status_note`). `status` is a
    short phrase shown as written (`not coming`, `unconfirmed`), None when the entry has none (they are coming);
    `status_note` one sourced sentence, empty when none."""
    phrase, note = _text(person, "status"), _text(person, "status_note")
    return phrase or None, note


def not_coming(person: Person) -> bool:
    """(d1) Whether the people file says the person is not coming (their `status` holds `not coming`, case aside)."""
    return NOT_COMING in " ".join((status(person)[0] or "").casefold().split())


def tie_key(slugs: Iterable[str]) -> str:
    """(d1) The recall's key for one heard name that several people fit: their slugs, sorted, joined by `+`."""
    return "+".join(sorted(slugs))


def forms(person: Person, heard_as: str | None = None) -> set[str]:
    """(d1) The words that show a name was heard, folded: the first and last words of the person's name, each word
    of their `sounds_like` entries, and the words as heard (`heard_as`); none of a single letter."""
    name = words(_said_name(str(person.get("name") or "")))
    out = {name[0], name[-1]} if name else set()
    for entry in sounds_like(person) + ([heard_as] if heard_as else []):
        out.update(words(entry))
    return {w for w in out if len(w) > 1}


def _speaking(person: Person) -> str | None:
    line = person.get("speaking")
    return line.strip() or None if isinstance(line, str) else None


class People:
    """The people of one file, indexed for introductions and mentions."""

    def __init__(self, people: list[Person], root: Path | None = None, skipped: int = 0):
        self.people = people
        self.root = root  # the people file's folder: photo srcs are read relative to it
        self.skipped = skipped  # (W9) entries of the file left out: not an object, or no name
        # (w12) Attendees, and (w14) agents, are indexed apart, and only by their names said exactly; everyone else's
        # matching never sees them, and a slug they share with anyone else stays that person's.
        named = [p for p in people if not kept_apart(p)]
        self.by_slug = {str(p.get("slug")): p for p in [p for p in people if kept_apart(p)] + named if p.get("slug")}
        # Names (full, and first-and-last of longer ones) by exact spelling (col 1) and folded (col 2); first names
        # folded. A key two people share names no one.
        self._full: dict[int, dict[tuple[str, ...], list[Person]]] = {1: {}, 2: {}}
        self._first: dict[tuple[str, ...], list[Person]] = {}
        # The folded forms of every multi-word name, by length, for a name said with a letter off (w5).
        self._near: dict[int, list[tuple[tuple[str, ...], Person]]] = {}
        for p in named:
            parts = _name_words(str(p.get("name", "")))
            if not parts:
                continue
            forms = [[t for w in parts for t in w]]
            if len(parts) > 2:
                forms.append(parts[0] + parts[-1])
            for col, index in self._full.items():
                for key in {tuple(t[col] for t in form) for form in forms}:
                    index.setdefault(key, []).append(p)
            self._first.setdefault(tuple(t[2] for t in parts[0]), []).append(p)
            if len(parts) > 1:
                for key in {tuple(t[2] for t in form) for form in forms}:
                    self._near.setdefault(len(key), []).append((key, p))
        # (w6) The `sounds_like` entries, folded: everyone whose list has the entry, and which of its words must be
        # heard with a capital (those the entry writes with one; of one person's entries that fold alike, the least).
        # A one-word entry also stands in for any one word of a multi-word name (`Renn Orr`, `Hugo NASA`).
        self._sounds: dict[tuple[str, ...], tuple[list[Person], tuple[bool, ...]]] = {}
        for p in named:
            entries = [ws for ws in (_name_words(e) for e in sounds_like(p))   # (w6) one letter is no entry
                       if len("".join(t[2] for w in ws for t in w)) > 1]
            parts = _name_words(str(p.get("name", "")))
            word_forms = [parts] + ([[parts[0], parts[-1]]] if len(parts) > 2 else []) if len(parts) > 1 else []
            said = [[t for w in ws for t in w] for ws in entries]
            said += [[t for w in form[:j] + one + form[j + 1:] for t in w]
                     for one in entries if len(one) == 1 for form in word_forms for j in range(len(form))]
            for toks in said:
                key, caps = tuple(t[2] for t in toks), tuple(t[0][:1].isupper() for t in toks)
                ps, had = self._sounds.get(key, ([], caps))
                self._sounds[key] = (_unique(ps + [p]), tuple(a and b for a, b in zip(had, caps, strict=True)))
        # (w12) Attendees' full names of two or more words as said, by exact spelling (col 1) and folded (col 2). One
        # word is a first name alone, and an attendee whose slug is someone else's would show that person's card and
        # photo: neither names anyone.
        self._attendees: dict[int, dict[tuple[str, ...], list[Person]]] = {1: {}, 2: {}}
        for p in people:
            parts = _name_words(_said_name(str(p.get("name", "")))) if is_attendee(p) else []
            if len(parts) < 2 or self.by_slug.get(str(p.get("slug")), p) is not p:
                continue
            for col, index in self._attendees.items():
                index.setdefault(tuple(t[col] for w in parts for t in w), []).append(p)
        self._attendee_lengths = sorted({len(k) for index in self._attendees.values() for k in index}, reverse=True)
        # (T5, the code audit of Dec 3) Attendees' first names, folded (their names as said). On the person-card paths
        # (`named_as(..., cards=True)`) a first name alone that an attendee also has names no one: attendee Talia saying
        # "I'm Talia" is not speaker Talia Quinterra's card. A voice's name and the talk's namings read first names as
        # before. Attendees are never carded by it themselves. One who is someone else in the file (by slug, or whole
        # name as said matching that person's name or its first and last words) is that person, and takes nothing from
        # them.
        self._attendee_first: dict[tuple[str, ...], list[Person]] = {}
        for p in people:
            parts = _name_words(_said_name(str(p.get("name", "")))) if is_attendee(p) else []
            if not parts or self.by_slug.get(str(p.get("slug")), p) is not p:
                continue
            if tuple(t[2] for w in parts for t in w) in self._full[2]:
                continue
            self._attendee_first.setdefault(tuple(t[2] for t in parts[0]), []).append(p)
        # (w14) Agents' full names as said, folded, of any length. An agent whose slug is someone else's names no one,
        # and nor does one with the name of a person in the file (as written or as said): the person always wins.
        people_names = {tuple(t[2] for w in _name_words(form) for t in w) for p in people if not is_agent(p)
                        for form in (str(p.get("name", "")), _said_name(str(p.get("name", ""))))}
        self._agents: dict[tuple[str, ...], list[Person]] = {}
        for p in people:
            parts = _name_words(str(p.get("name", ""))) if is_agent(p) else []
            key = tuple(t[2] for w in parts for t in w)
            if parts and self.by_slug.get(str(p.get("slug")), p) is p and key not in people_names:
                self._agents.setdefault(key, []).append(p)
        self._agent_lengths = sorted({len(k) for k in self._agents}, reverse=True)
        self._agent_starts = {k[0] for k in self._agents}
        # (w12) The folded first word of every name, first name, entry and attendee's name: a place whose word is not
        # one of them starts none of those (a name said with a letter off aside), and is passed over at once.
        self._starts = {k[0] for index in (self._full[2], self._first, self._sounds, self._attendees[2]) for k in index}
        self._lengths = sorted({len(k) for index in self._full.values() for k in index}, reverse=True)
        self._first_lengths = sorted({len(k) for k in self._first}, reverse=True)
        self._near_lengths = sorted(self._near, reverse=True)
        self._sounds_lengths = sorted({len(k) for k in self._sounds}, reverse=True)

    def _full_at(self, toks: list[Token], i: int) -> Found | None:
        """The name said from token i: the longest span that is anyone's name, exact spelling before folded at the
        same length. Everyone it may name: more than one means it names no one, and still takes its words. A
        one-word name is shared with anyone whose first name it is (`Juno` and `Juno Okafor`)."""
        if toks[i][2] not in self._starts:
            return None
        for n in self._lengths:
            span = _span(toks, i, n)
            if span is None:
                continue
            for col in (1, 2):
                ps = self._full[col].get(tuple(toks[k][col] for k in span))
                if ps:
                    return Found(_unique(ps + self._first.get(tuple(toks[k][2] for k in span), [])), span, EXACT)
        return None

    def _near_at(self, toks: list[Token], i: int) -> Found | None:
        """A multi-word name said from token i with a letter off (PROTOCOL.md, w5), for where `_full_at` finds none:
        the longest span whose words are all written with a capital, the word after it not (`I` and its contractions
        aside), that is near some name form. Everyone it is near: more than one means it names no one, and still takes
        its words."""
        if not toks[i][0][:1].isupper():
            return None
        for n in self._near_lengths:
            span = _span(toks, i, n)
            if span is None or not all(toks[k][0][:1].isupper() for k in span) or self._capital_after(toks, span):
                continue
            said = tuple(toks[k][2] for k in span)
            ps = [p for form, p in self._near[n] if _near_name(said, form)]
            if ps:
                return Found(_unique(ps), span, NEAR)
        return None

    def _sounds_at(self, toks: list[Token], i: int) -> Found | None:
        """A `sounds_like` entry said from token i (PROTOCOL.md, w6), for where neither `_full_at` nor `_near_at`
        finds a name: the longest, each word written with a capital where the entry writes it with one, the word after
        it not (`I` and its contractions aside). Everyone whose list has it, and anyone whose name or first name it
        is: more than one means it names no one, and still takes its words."""
        if toks[i][2] not in self._starts:
            return None
        for n in self._sounds_lengths:
            span = _span(toks, i, n)
            if span is None:
                continue
            key = tuple(toks[k][2] for k in span)
            entry = self._sounds.get(key)
            if entry is None:
                continue
            ps, caps = entry
            if any(cap and not toks[k][0][:1].isupper() for k, cap in zip(span, caps, strict=True)):
                continue
            if self._capital_after(toks, span):
                continue
            first = [] if " ".join(key) in ORDINARY else self._first.get(key, [])   # `Dean` alone names no one
            return Found(_unique(ps + self._full[2].get(key, []) + first), span, SOUNDS)
        return None

    def _attendee_at(self, toks: list[Token], i: int) -> Found | None:
        """(w12) An attendee's full name said exactly from token i: the longest, exact spelling before folded at the
        same length. Everyone it may name: more than one means it names no one, and still takes its words. Someone
        else's name that starts inside it and runs on past its end wins (`Morgan Rhys Talbot` is Rhys Talbot when
        Morgan Rhys is an attendee): none, then."""
        if toks[i][2] not in self._starts:
            return None
        for n in self._attendee_lengths:
            span = _span(toks, i, n)
            if span is None:
                continue
            for col in (1, 2):
                ps = self._attendees[col].get(tuple(toks[k][col] for k in span))
                if ps:
                    for k in span[1:]:
                        other = self._full_at(toks, k) or self._near_at(toks, k) or self._sounds_at(toks, k)
                        if other is not None and other.span[-1] > span[-1]:
                            return None
                    return Found(_unique(ps), span, EXACT)
        return None

    def _name_at(self, toks: list[Token], i: int) -> Found | None:
        """The name said from token i, exactly, else with a letter off, else as one of a person's `sounds_like`
        entries, and everyone it may name. (w12) An attendee's name said exactly from token i wins where it covers
        more words than that (`Corwin Kole` over the one-word name `Corwin`); else that name wins, or the
        attendee's where no one else's is heard."""
        found = self._full_at(toks, i) or self._near_at(toks, i) or self._sounds_at(toks, i)
        attendee = self._attendee_at(toks, i)
        if attendee is not None and (found is None or len(attendee.span) > len(found.span)):
            return attendee
        return found

    @staticmethod
    def _capital_after(toks: list[Token], span: Span) -> bool:
        """Whether the word just after a span is written with a capital and is not `I` or one of its contractions."""
        k = span[-1] + 1
        return k < len(toks) and _is_word(toks[k]) and toks[k][0][:1].isupper() and toks[k][0] not in I_FORMS

    def _first_at(self, toks: list[Token], i: int, cards: bool = False) -> tuple[list[Person], Span] | None:
        """The first name said from token i, the longest (`Jean-Luc` over `Jean`), and everyone it may name. (T5) With
        `cards` (the person-card paths), any attendee of that first name too, so a first name an attendee shares names
        no one there (and still takes its words). One that is an attendee's alone is no first name either way:
        attendees are carded by their full name only."""
        if toks[i][2] not in self._starts:
            return None
        for n in self._first_lengths:
            span = _span(toks, i, n)
            key = tuple(toks[k][2] for k in span) if span is not None else ()
            if span is not None and key in self._first:
                ps = self._first[key]
                return (_unique(ps + self._attendee_first.get(key, [])) if cards else ps), span
        return None

    @staticmethod
    def _introductory(toks: list[Token], i: int, floor: int) -> bool:
        """Whether toks[i] opens an introduction: the clause starts there, or only lead-ins stand between it and the
        clause's start or the end of the introduction before it (`and so this is`, `I'm Mara and this is`, not `did you
        also meet`)."""
        while i > floor and _is_word(toks[i - 1]):
            if toks[i - 1][2] not in LEAD_INS:
                return False
            i -= 1
        return True

    @staticmethod
    def _continues(toks: list[Token], k: int) -> bool:
        """Whether the word at toks[k] goes on a name before it: a word, not one of AFTER_NAME, not `by the way`."""
        if k >= len(toks) or not _is_word(toks[k]) or toks[k][2] in AFTER_NAME:
            return False
        return tuple(t[2] for t in toks[k:k + 3]) != AFTER_NAME_PHRASE

    @staticmethod
    def _name_part(toks: list[Token], k: int) -> bool:
        """Whether toks[k] may stand inside a longer name: a capitalised word or a particle (`van`, `de`)."""
        return k < len(toks) and _is_word(toks[k]) and (toks[k][0][:1].isupper() or toks[k][2] in PARTICLES)

    @staticmethod
    def _possessive(toks: list[Token], k: int) -> bool:
        return k < len(toks) and toks[k][0] == POSSESSIVE

    def _introductions(self, toks: list[Token], cards: bool = False) -> tuple[list[tuple[Person, int]], set[int]]:
        """The people the tokens introduce, each once, with the token index of their name; and the tokens an
        introduction took or held back from mentions: its name, or a name it could not settle (shared, or a first
        name going on into a longer name: `my name is Mara van Dijk`, held back to the end of that name and no
        further). A known name in the possessive (`meet Petra Brandt's assistant`) is no introduction and takes nothing:
        it is read as a mention. A name held back stays held back, possessive or not (`meet Mara van Dijk's
        assistant`)."""
        found: list[tuple[Person, int]] = []
        taken: set[int] = set()
        i = floor = 0
        while i < len(toks):
            j = None
            for phrase in INTRODUCTIONS:
                span = _span(toks, i, len(phrase))
                if span is None or span[-1] != i + len(phrase) - 1 or tuple(toks[k][2] for k in span) != phrase:
                    continue
                if phrase not in FIRST_PERSON and not self._introductory(toks, i, floor):
                    continue
                j = span[-1] + 1
                break
            if j is None or j >= len(toks) or not _is_word(toks[j]):
                i += 1
                continue
            hit: Person | None = None
            name: Span = []
            full = self._name_at(toks, j)
            if full and full.how == SOUNDS and len(full.span) == 1 and self._continues(toks, full.span[0] + 1):
                full, first_entry = None, full                     # (w6) a one-word entry goes on into a longer
            else:                                                  # name as a first name would: held back
                first_entry = None
            if full and self._tie(full):
                i = floor = full.span[-1] + 1                      # (w6) a tie introduces neither: read as mentions
                continue
            if first_entry is not None:
                name = self._held_back(toks, list(first_entry.span))
            elif full:
                ps, name, _ = full
                hit = ps[0] if len(ps) == 1 else None
            else:
                first = self._first_at(toks, j, cards)
                if first:
                    ps, name = first
                    if len(ps) == 1 and not self._continues(toks, name[-1] + 1):
                        hit = ps[0]
                    elif self._continues(toks, name[-1] + 1):      # hold back the longer name it goes on into
                        name = self._held_back(toks, name)
            if name and (full or hit is not None) and self._possessive(toks, name[-1] + 1):
                i = j                                              # a known name's possessive: read as a mention
                continue
            taken.update(name)
            if hit is not None and all(hit is not p for p, _ in found):
                found.append((hit, name[0]))
            if name:
                i = floor = name[-1] + 1
            else:
                i = j
        return found, taken

    def _held_back(self, toks: list[Token], name: Span) -> Span:
        """A name and the longer name it goes on into: the next word, then the name's own words (`Mara van Dijk`)."""
        k = name[-1] + 1
        name = name + [k]
        k += 1
        while self._continues(toks, k) and self._name_part(toks, k):
            name.append(k)
            k += 1
        return name

    def introduced(self, text: str) -> list[Person]:
        """The people a transcript line introduces, in the order the line names them (each at most once)."""
        return [p for p, _ in self._introductions(_lex(text))[0]]

    def _opens(self, toks: list[Token], i: int) -> bool:
        """Whether the word at toks[i] opens its line, sentence, quote or aside (marks before it are skipped)."""
        k = i - 1
        while k >= 0 and not _is_word(toks[k]):
            mark = toks[k][0]
            if mark in OPENERS or mark in DASHES:
                return True
            if mark in SENTENCE_END and not (mark == "." and k == i - 1 and k > 0 and toks[k - 1][2] in TITLES):
                return True
            k -= 1
        return k < 0

    def _alone(self, toks: list[Token], span: Span) -> bool:
        """A first name alone counts only under every condition PROTOCOL.md (w4) sets; (w6) opening its line or
        sentence, only when it is that whole sentence (`Wren.`)."""
        i = span[0]
        if not toks[i][0][:1].isupper() or " ".join(toks[k][2] for k in span) in ORDINARY:
            return False
        if self._opens(toks, i) and not self._ends_after(toks, span):
            return False
        if i > 0 and _is_word(toks[i - 1]) and toks[i - 1][2] in ARTICLES:
            return False
        return not self._capital_after(toks, span)

    @staticmethod
    def _tie(found: Found) -> bool:
        """(w6) Whether a `sounds_like` entry heard may be two people (up to TIE_MAX): each is shown, none chosen."""
        return found.how == SOUNDS and 1 < len(found.people) <= TIE_MAX

    def _entry_counts(self, toks: list[Token], span: Span) -> bool:
        """Whether a `sounds_like` entry heard outside an introduction counts (w6): one of two or more words always;
        one word only as a first name alone would (written with a capital, after no article), after no capitalised word
        that does not open its sentence (`I` aside), and, opening its line or sentence or heard all in capitals (an
        acronym), only when it is that whole sentence."""
        if len(span) > 1:
            return True
        i = span[0]
        if not toks[i][0][:1].isupper() or (i > 0 and _is_word(toks[i - 1]) and toks[i - 1][2] in ARTICLES):
            return False
        before = toks[i - 1] if i > 0 else ("", "", "")
        if _is_word(before) and before[0][:1].isupper() and before[0] not in I_FORMS and not self._opens(toks, i - 1):
            return False                                           # the end of someone else's name: `Glen Renn`
        whole = self._opens(toks, i) and self._ends_after(toks, span)
        acronym = len(toks[i][0]) > 1 and toks[i][0].isupper()     # `NASA` mid-sentence is the word, not the name
        return whole if acronym or self._opens(toks, i) else True

    @staticmethod
    def _ends_after(toks: list[Token], span: Span) -> bool:
        """(w6) Whether the line or sentence ends right after the span: with `_opens`, the span is its whole sentence
        (`Bastien.`, `NASA`)."""
        k = span[-1] + 1
        return k >= len(toks) or toks[k][0] in ALONE_AFTER

    def _mentions(self, toks: list[Token], taken: set[int],
                  cards: bool = False) -> tuple[list[tuple[Person, int]], set[int]]:
        """The people the tokens name outside an introduction (PROTOCOL.md, w4), each once, with the token index of
        their name; and (w14) the tokens a name took, naming someone or not (a name said exactly or with a letter off,
        a `sounds_like` entry that counts, a first name alone). A span someone's name takes, shared or not, is not read
        again for a shorter name."""
        found: list[tuple[Person, int]] = []
        names: set[int] = set()
        i = 0
        while i < len(toks):
            if not _is_word(toks[i]) or i in taken:
                i += 1
                continue
            hits: list[Person] = []
            full = self._name_at(toks, i)
            if full and not taken.intersection(full.span):
                ps, span, how = full
                if how != SOUNDS:
                    hits = ps[:1] if len(ps) == 1 else []
                    names.update(span)
                elif self._entry_counts(toks, span):
                    hits = ps if len(ps) <= TIE_MAX else []        # (w6) a tie: each person's card
                    names.update(span)
            else:
                first = self._first_at(toks, i, cards)
                span = first[1] if first and not taken.intersection(first[1]) else [i]
                if first and span is first[1] and self._alone(toks, span):
                    hits = first[0][:1] if len(first[0]) == 1 else []
                    names.update(span)
            found += [(hit, i) for hit in hits if all(hit is not p for p, _ in found)]
            i = span[-1] + 1
        return found, names

    def _agent_at(self, toks: list[Token], i: int) -> Found | None:
        """(w14) An agent's full name said exactly from token i, the longest, and every agent it may name (more than
        one: none)."""
        if toks[i][2] not in self._agent_starts:
            return None
        for n in self._agent_lengths:
            span = _span(toks, i, n)
            ps = self._agents.get(tuple(toks[k][2] for k in span)) if span is not None else None
            if span is not None and ps:
                return Found(ps, span, EXACT)
        return None

    @staticmethod
    def _closes(toks: list[Token], k: int, next_phrase: frozenset[str] = frozenset()) -> bool:
        """(w14) Whether a clause's name or description ends before token k: the line ends, or a mark that is not a
        possessive `'s` stands there, or a word of `next_phrase`."""
        return k >= len(toks) or (not _is_word(toks[k]) and toks[k][0] != POSSESSIVE) or toks[k][2] in next_phrase

    def _addressed(self, toks: list[Token], span: Span) -> bool:
        """(w14) Whether the name at `span` is spoken to: `Hi`, `Hey`, `Hello` or `Thanks` right before it, nothing
        between, and punctuation or the line's end right after it (`Hey Trellis.`, `Hey Claude Code, what ...`; not
        `Hey, Trellis`, `Hey Trellis's founder`, `Hey Claude Code users`)."""
        return span[0] > 0 and toks[span[0] - 1][2] in GREETINGS and self._closes(toks, span[-1] + 1)

    def _described(self, toks: list[Token], span: Span) -> bool:
        """(w14) Whether the name at `span` is said to be an agent: one of AGENT_WORDS right before it and the name
        closing its phrase (punctuation, the line's end or a word of NEXT_PHRASE after it: `the agent Bracken.`, `the
        agent Trellis at lunch`; not `an AI Claude Code plugin`); or after it, past at most a comma, then at most `is`,
        `was` or `'s`, then `a`, `an` or `the`, then AGENT_WORDS with punctuation or the line's end right after them
        (`Trellis is an AI agent.`, `This is Trellis, the bot.`, `Lichen's a bot`; not `Trellis is AI.`, `Claude Code is
        the agent loop`, `Ethos, the AI Act`)."""
        k = span[-1] + 1
        if span[0] > 0 and toks[span[0] - 1][2] in AGENT_WORDS and self._closes(toks, k, NEXT_PHRASE):
            return True
        if k < len(toks) and toks[k][0] == ",":
            k += 1
        if k < len(toks) and (toks[k][2] in COPULAS or toks[k][0] == POSSESSIVE):
            k += 1
        if not (k < len(toks) and toks[k][2] in ARTICLES):
            return False
        first = k = k + 1
        while k < len(toks) and toks[k][2] in AGENT_WORDS:
            k += 1
        return k > first and self._closes(toks, k)

    def _introduces(self, toks: list[Token], i: int) -> bool:
        """(w14) Whether an introduction (`I'm`, `this is`, `meet` ...) stands right before token i."""
        for phrase in INTRODUCTIONS:
            s = i - len(phrase)
            if s >= 0 and all(_is_word(t) for t in toks[s:i]) and tuple(t[2] for t in toks[s:i]) == phrase:
                return phrase in FIRST_PERSON or self._introductory(toks, s, 0)
        return False

    def _agents_named(self, toks: list[Token], apart: set[int]) -> list[tuple[Person, int, str]]:
        """(w14) The agents a line names, each once, with the token index of their name and how they were heard
        (`introduced` right after an introduction, else `mentioned`): each name greeted or described, closing its
        clause, never right after an article, as written with a capital where the agent asks it (`capital`), and none
        on a token in `apart` (another name's)."""
        found: list[tuple[Person, int, str]] = []
        i = 0
        while self._agents and i < len(toks):
            hit = self._agent_at(toks, i) if _is_word(toks[i]) else None
            if hit is None:
                i += 1
                continue
            agent = hit.people[0]
            if (len(hit.people) == 1 and not apart.intersection(hit.span) and all(agent is not p for p, _, _ in found)
                    and not (i > 0 and toks[i - 1][2] in ARTICLES)
                    and not (capital(agent) and not all(toks[k][0][:1].isupper() for k in hit.span))
                    and (self._addressed(toks, hit.span) or self._described(toks, hit.span))):
                found.append((agent, i, "introduced" if self._introduces(toks, i) else "mentioned"))
            i = hit.span[-1] + 1
        return found

    def named(self, text: str) -> list[tuple[Person, str]]:
        """Everyone a final line names, each once, in the order the line names them, with how they were heard:
        `introduced` when the line introduces them, else `mentioned`. A person whose entry has `"speakable": false`
        is left out, after their name has taken its words (it names no one else)."""
        return [(p, heard) for p, heard, _ in self.named_as(text)]

    def named_as(self, text: str, apart: Iterable[int] = (), *,
                 cards: bool = False) -> list[tuple[Person, str, str | None]]:
        """`named`, with the words as heard when the name was said with a letter off (w5) or as one of the person's
        `sounds_like` entries (w6), else None. (w14) `apart`: the indexes of tokens (`_lex(text)`, marks included)
        that a name outside the file took (a stranger met): no agent is read there. (T5) `cards`: the person-card
        paths (the listener's and the server's). There a first name alone that any attendee also has names no one,
        and still takes its words: attendee Talia saying "I'm Talia" is not speaker Talia Quinterra's card. Without it
        (a voice's name, the talk's namings) such a first name names as it always did."""
        return [hit for place in self.named_places(text, apart, cards=cards) for hit in place]

    def named_places(self, text: str, apart: Iterable[int] = (), *,
                     cards: bool = False) -> list[list[tuple[Person, str, str | None]]]:
        """(d1) `named_as`, one list per place in the line a name was heard, in order: two people at one place are a
        `sounds_like` tie (w6), one heard name that may be either."""
        toks = _lex(text)
        intro, taken = self._introductions(toks, cards)
        introduced = [p for p, _ in intro]
        mentions, names = self._mentions(toks, taken, cards)
        hits = [(p, k, "introduced") for p, k in intro]
        hits += [(p, k, "mentioned") for p, k in mentions if all(p is not q for q in introduced)]
        hits += self._agents_named(toks, taken | names | set(apart))
        hits.sort(key=lambda h: h[1])
        places: list[list[tuple[Person, str, str | None]]] = []
        at: int | None = None
        for p, k, heard in hits:
            if p.get("speakable") is False:
                continue
            hit = (p, heard, self._heard_as(toks, k, p))
            if places and k == at:
                places[-1].append(hit)
            else:
                places.append([hit])
                at = k
        return places

    def not_here(self, text: str) -> str:
        """(d1) A card's text that names someone the people file marks not coming (`not_coming`: their full name of
        two or more words, or its last word of four or more letters written with a capital: `Pike`), without each
        sentence that says someone is at the event (`PRESENT`): a card never says they are here or present. Any other
        text is returned as it is, as is this one when no sentence says so; empty when every sentence did."""
        if not PRESENT.search(text):
            return text
        folded = f" {' '.join(words(text))} "
        capitals = {t[2] for t in _lex(text) if _is_word(t) and t[0][:1].isupper()}
        for p in self.people:
            name = words(_said_name(str(p.get("name") or "")))
            if not name or not not_coming(p):
                continue
            if (len(name) > 1 and f" {' '.join(name)} " in folded) or (len(name[-1]) >= 4 and name[-1] in capitals):
                return " ".join(s for s in SENTENCES.split(text.strip()) if s and not PRESENT.search(s))
        return text

    def _heard_as(self, toks: list[Token], k: int, person: Person) -> str | None:
        """The words said from token k, when they name `person` only with a letter off or as one of their
        `sounds_like` entries (w6); else None."""
        found = self._name_at(toks, k)
        if found is None or found.how == EXACT or all(person is not q for q in found.people):
            return None
        return " ".join(toks[j][0] for j in found.span)

    def photo_path(self, slug: str) -> Path | None:
        """The file of a person's first photo: under the people file's folder, of a known type, and present."""
        person = self.by_slug.get(slug)
        src = _photo(person) if person else None
        if not src or self.root is None or not isinstance(src, str):
            return None
        try:
            path = (self.root / src).resolve()
            found = path.is_relative_to(self.root) and path.suffix.lower() in PHOTO_TYPES and path.is_file()
        except (OSError, ValueError):                   # (W9) a name too long to look up: no photo, never no card
            return None
        return path if found else None

    def card(self, person: Person, heard: str = "introduced", heard_as: str | None = None) -> dict[str, Any]:
        """A person card's fields, without id or emitted_at: {"kind": "person", "text": under 40 words,
        "person": {slug, name, one_line, look_for, openers, photo, speaking, talks}, "heard", "heard_as", "photo_url"}
        (`photo`: the first photo's src, or None; (w6) `speaking`: the file's line, or None, and `talks` as `talks()`
        gives them; `heard_as` (w5): the words as heard when the name was said with a letter off, else None;
        `photo_url`: `/people/<slug>/photo` when that file exists, else None). The name shown is the entry's
        `shown_as` when it has one. (w7) `person` also carries what the phone's full card shows: `listed_as`, `track`,
        `handles` and `lately` (strings, empty when the file has none), `site_profile` (`site_profile()`), and
        `status` and `status_note` (`status()`: a phrase such as `not coming` or `unconfirmed` and its sourced
        sentence; None and empty for everyone else). (w12) `person` also carries `links` (`links()`) and `x_bio`
        (`x_bio()`). `one_line`, `lately` and each opener pass as the file writes them, with any Markdown links
        `[name](url)` for the phone to show; the card's `text` shows each such link as its name. A field of the wrong
        type counts as missing. (w14) An agent's card says it is one: its `text` puts AGENT_LINE after the name unless
        `one_line` already says `AI agent` (any case), `one_line` and `listed_as` are AGENT_LINE and AGENT_LISTED when
        the file gives none, and `person` carries `"kind": "agent"` (no one else's card carries `kind`)."""
        assert heard in HEARD, heard
        name, one_line = text_field(person, "shown_as") or str(person["name"]), text_field(person, "one_line")
        agent = is_agent(person)
        says = AGENT_LINE if agent and "ai agent" not in " ".join(one_line.casefold().split()) else ""
        text = " ".join(f"{name}. {says} {link_text(one_line)}".split()[:MAX_CARD_WORDS])
        slug = str(person["slug"])
        return {"kind": "person", "text": text,
                "person": {"slug": slug, "name": name, "one_line": one_line or (AGENT_LINE if agent else ""),
                           "look_for": text_field(person, "look_for"),
                           "openers": [o for o in _list(person.get("openers")) if isinstance(o, str)],
                           "photo": _photo(person),
                           "speaking": _speaking(person), "talks": talks(person),
                           "listed_as": _text(person, "listed_as") or (AGENT_LISTED if agent else ""),
                           "track": _text(person, "track"),
                           "handles": _text(person, "handles"), "lately": _text(person, "lately"),
                           "site_profile": site_profile(person),
                           "status": status(person)[0], "status_note": status(person)[1],
                           "links": links(person), "x_bio": x_bio(person), **({"kind": AGENT} if agent else {})},
                "heard": heard, "heard_as": heard_as,
                "photo_url": f"/people/{quote(slug, safe='')}/photo" if self.photo_path(slug) else None}


class Recall:
    """The person cards one session has emitted, for the w4 rule: an `introduced` card at most once per person, a
    `mentioned` card only when no card of that person went out in the last RESHOW_S seconds; (w14) an agent's card at
    most once (`once`; rebuilt from cards.jsonl like the rest). Times are seconds on one clock the caller chooses
    (wall epoch for a server, session seconds for `familiar listen`). (d1) `repeat_s` is the mention's window in place
    of RESHOW_S (the server's is REPEAT_S, an hour), except after a card he rated or asked about (`engage`)."""

    def __init__(self, repeat_s: float = RESHOW_S) -> None:
        self.introduced: set[str] = set()
        self.last: dict[str, float] = {}
        self.repeat_s = repeat_s                   # (d1) a mention's repeat: RESHOW_S, or REPEAT_S in `serve`
        self.cards: dict[str, str] = {}            # (d1) slug -> the id of the newest card of that person
        self.engaged: set[str] = set()             # (d1) ids of cards he rated or asked about

    @classmethod
    def from_cards(cls, cards: Iterable[dict[str, Any]], repeat_s: float = RESHOW_S) -> Recall:
        """Rebuilt from a session's cards.jsonl rows, on the wall clock (their emitted_at). A person card from before
        w4 (no `heard`) counts as introduced. (d1) A `notice` that names a tie (`people`) is a mention of the tie
        (`tie_key`), never of either person."""
        recall = cls(repeat_s)
        for c in cards:
            tie = [str(p.get("slug")) for p in c.get("people") or [] if isinstance(p, dict) and p.get("slug")] \
                if c.get("kind") == "notice" and isinstance(c.get("people"), list) else []
            slugs = [(c.get("person") or {}).get("slug")] if c.get("kind") == "person" else \
                [tie_key(tie)] if tie else []
            try:
                at = dt.datetime.fromisoformat(str(c.get("emitted_at"))).timestamp()
            except ValueError:
                at = None
            for slug in slugs:
                if not slug or not isinstance(slug, str):
                    continue
                recall.note(slug, str(c.get("heard") or ("introduced" if c.get("kind") == "person" else "mentioned")),
                            at)
                if c.get("id"):
                    recall.shown(slug, str(c["id"]))
        return recall

    def shown(self, slug: str, card_id: str) -> None:
        """(d1) The card that went out for `slug` (after `take` or `note`): the one his rating may bring back sooner."""
        self.cards[slug] = card_id

    def engage(self, card_id: str) -> None:
        """(d1) He rated the card or asked about it: its person's repeat is RESHOW_S again."""
        self.engaged.add(card_id)

    def window(self, slug: str) -> float:
        """(d1) How long after a card of `slug` a mention cards them again: `repeat_s`, or RESHOW_S when he rated or
        asked about that card."""
        return RESHOW_S if self.cards.get(slug) in self.engaged else self.repeat_s

    def take(self, slug: str, heard: str, now: float, once: bool = False) -> str | None:
        """The `heard` of the card a line naming `slug` brings at `now`, noted as shown; None when it brings none. An
        introduction of someone already introduced counts as a mention of them. (w14) `once` (an agent): a card only
        when none of `slug` went out this session."""
        if heard == "introduced" and slug in self.introduced:
            heard = "mentioned"
        if not self.due(slug, heard, now, once):
            return None
        self.note(slug, heard, now)
        return heard

    def due(self, slug: str, heard: str, now: float, once: bool = False) -> bool:
        """Whether a card of `slug`, heard as `heard`, shows at `now`; (w14) with `once`, only when none has yet."""
        if once:
            return slug not in self.last
        if heard == "introduced":
            return slug not in self.introduced
        last = self.last.get(slug)
        return last is None or now - last >= self.window(slug)

    def note(self, slug: str, heard: str, at: float | None) -> None:
        """A card of `slug` went out at `at` (None: at a time unknown, which keeps a mention from re-showing)."""
        if heard == "introduced":
            self.introduced.add(slug)
        self.last[slug] = at if at is not None else float("inf")


def _parse(text: str) -> Any:
    """The file's JSON: the whole text, or the object assigned to `window.PEOPLE` in a data.js."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    m = re.search(r"window\s*\.\s*PEOPLE\s*=\s*", text)
    if not m:
        raise ValueError("neither JSON nor a data.js of the form `window.PEOPLE = {...};`")
    try:
        return json.JSONDecoder().raw_decode(text, m.end())[0]
    except ValueError as exc:
        raise ValueError(f"the object assigned to window.PEOPLE is not JSON: {exc}") from None


def load(path: Path | str | None) -> People | None:
    """The people file at `path` (JSON or data.js), or None when `path` is None or empty. Raises ValueError on a file
    that is missing, unreadable or neither form, or whose `people` list has no entry with a name. (W9) An entry that
    is not an object or has no name is left out (`skipped`): it costs its own card only. A slug that is not a string
    is made from the name."""
    if not path:
        return None
    try:
        data = _parse(Path(path).expanduser().read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read the people file {path}: {exc}") from None
    except ValueError as exc:
        raise ValueError(f"the people file {path} is {exc}") from None
    people = data.get("people") if isinstance(data, dict) else data
    if not isinstance(people, list):
        raise ValueError(f"the people file {path} has no `people` list")
    kept = [p for p in people if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip()]
    if people and not kept:
        raise ValueError(f"the people file {path} has no `people` entry with a name")
    return People([{**p, "slug": _slug_of(p)} for p in kept], root=Path(path).expanduser().resolve().parent,
                  skipped=len(people) - len(kept))


def _slug_of(person: Person) -> str:
    slug = person.get("slug")
    return slug if isinstance(slug, str) and slug.strip() else _slug(person["name"])


def from_env() -> People | None:
    """The people file FAMILIAR_PEOPLE names, or None when it is unset."""
    return load(os.environ.get("FAMILIAR_PEOPLE") or None)
