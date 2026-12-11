"""The session's names for its voices (w13).

Speech-to-text gives a line its voice: an enrolled voice's slug (`atin`) or `s2`, `s3` ... (`familiar.diarize`). This
module holds what the server adds: the name each voice is shown under, and which line was given which voice, so a
later correction is told to every client as one `speakers` event (PROTOCOL.md):

- two voices found to be one (`why: "same_voice"`): every line of the voice that went is given to the one that stays;
- a voice that says who it is (`why: "introduced"`): the voice is that person from then on, and on every line it
  already spoke.

Who a voice is. Only a voice of the session (`s<n>`) can be named, never an enrolled one, and only by its own words
(`says_who`): the capitalised words right after its own `I'm`, `I am` or `my name is`, where that phrase opens its
sentence after nothing but a greeting (`Hi Atin, I'm ...`). Anything else before it (`he said I'm ...`, `let's say
I'm ...`, `imagine I'm ...`) names no one: the rule lists what may come before, not what may not. The words are a
person of the people file when the file settles them on one person and they are that person's whole name; a first
name alone names the voice by that first name, and no person; words the file does not hold name the voice as said
after `my name is`, and no one after `I'm`. A possessive (`I'm Bob Smith's assistant`) names no one, nor do two
different names in one line. The first name a voice gives stands. A person shown on a card, or named by someone
else, names no voice: a wrong name is worse than `Speaker 2`.

`transcript.jsonl` keeps each line as it was first told; the session's `speakers` events, in order, bring it up to
date (`resolved`).
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from familiar import people as fpeople

SESSION_VOICE = re.compile(r"s(\d+)")
FIRST_PERSON = re.compile(r"\b(?:i['’]?m|i am|my name is|my name['’]s)(?=\s)", re.I)
SENTENCE = re.compile(r"[.!?…]+[\"”’)\]]*\s+")
# What may stand between the start of a sentence and the speaker's own `I'm ...`: a greeting, a filler, thanks, and
# after one of those the name of whoever is greeted. Anything else may make the words someone else's or a supposition.
OPENERS = frozenset(("hi hello hey so well and oh ah yes yeah yep no ok okay um uh hm mm thanks thank you nice good "
                     "great lovely to meet morning afternoon evening everyone everybody all there folks by the way "
                     "sorry anyway right alright cool sure also too pleasure welcome again").split())
# The openers after which a capitalised word is the name of whoever is greeted, and capitalised words that never are.
GREETINGS = frozenset("hi hello hey thanks thank you morning afternoon evening welcome sorry meet pleasure".split())
NOT_NAMES = frozenset(("if imagine suppose supposing say pretend because maybe when then like what let lets but or "
                       "while since though assume assuming picture think").split())
# What a listener says while someone else has the floor: it neither takes the turn nor gives it back.
BACKCHANNEL = frozenset(("mm hmm hm mhm mmhmm mmhm uh huh uhhuh wow really ha haha hah heh exactly totally true yup "
                         "nope interesting amazing seriously wait whoa gosh damn jeez gotcha absolutely definitely "
                         "indeed wild crazy lol aha ooh ohh hmmm").split())
UNKNOWN = "?"      # in `Names.mid`: a line no voice was told for said more than a greeting
# What may be answered with a name: a question about who the one spoken to is (an introduction is the other way in).
ASKS = re.compile(r"\byour\s+(?:\w+\s+)?names?\b|\byou\s+are\s*\?|"
                  r"\bwho\s+are\s+you(?:\s+(?:again|then|exactly|both|two|all|guys|folks))?\s*(?:[?.!,;:]|$)|"
                  r"\bintroduce\s+(?:yourself|yourselves|ourselves)\b|\bintroductions\b|\bcall\s+you\b", re.I)
# "And you?" asks whatever the line before it asked: after "I'm Atin." it asks a name, after "I'm for the Giants." it
# does not (`Names.hear`)
BOUNCE = re.compile(r"\band\s+you(?:rself)?\s*\?", re.I)
QUOTES = re.compile(r"[\"“”«»‘]")   # speech-to-text itself marked what follows as someone's words
# After the name, in the same sentence: the words were someone else's (`I'm Mara, he said`).
ATTRIBUTED = re.compile(r"\b(?:he|she|they|someone|somebody|it)\s+(?:said|says|goes|went|told|replied|answered|asked|"
                        r"wrote|writes|was like)\b|\b(?:said|says|replied|answered|asked)\s+(?:the|a|an|this|that|"
                        r"my|our)\b", re.I)
WORD = re.compile(r"\s*([^\W\d_][^\s,;:!?()\"“”—–]*)")
INITIALS = re.compile(r"(?:[^\W\d_]\.)+")
NAME_WORDS = 5
# Lower-case words inside a name (`Oriane de Valcourt`, `Noor von Hessling`): taken only between two capitalised words.
PARTICLES = frozenset("de da del della di dos das du van von der den la le bin ibn al el".split())
ASIDE = re.compile(r"\([^)]*\)|\"[^\"]*\"|“[^”]*”")
TITLES = frozenset({"dr", "mr", "mrs", "ms", "prof", "professor", "doctor", "sir"})
GOES_ON = frozenset({"from", "and", "i", "im", "ive"})  # what may follow a name given without a pause after it
SAME_VOICE, INTRODUCED, RESUMED, APART = "same_voice", "introduced", "resumed", "apart"
WITHDRAWN = "withdrawn"


def _fold(text: str) -> str:
    """Lower case, accents and punctuation dropped, letters of any script kept: how two spellings are compared."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", plain.lower()).split())


def _plain(name: Any) -> str:
    """A name of the people file as it is said: without what the file adds to it (`Selma Orr (Sel)`, `Mara
    Quillfeather, @mara on X`, `... / Anthropic`), by the people matcher's own rule."""
    return " ".join(fpeople.said_name(str(name or "")).split())


def _core(name: str) -> str:
    """A name as compared for being the same whole name: as it is said (`_plain`), folded, and without initials
    between its first and last word (`Petra J. Brandt` is `Petra Brandt`)."""
    words = ASIDE.sub(" ", _plain(name)).split()
    if len(words) > 2:
        words = [words[0], *(w for w in words[1:-1] if len(w.rstrip(".")) > 1 and not INITIALS.fullmatch(w)), words[-1]]
    return _fold(" ".join(words))


def _opens(before: str) -> bool:
    """Whether `before`, the words ahead of the speaker's `I'm ...`, leave the phrase the speaker's own: sentence by
    sentence, only greetings and fillers (`OPENERS`), and right after a greeting (`GREETINGS`) the capitalised name
    of whoever is greeted (`Hi Atin,`, `Thank you, Mara Lopez.`). Whisper capitalises the first word of every
    sentence, so a capital alone is no name: `Okay. If I'm ...` and `Yeah. Imagine I'm ...` are suppositions."""
    for sentence in SENTENCE.split(before):
        greeted = False                                      # the word before was a greeting, or a greeted name
        for raw in re.findall(r"[^\s,;:()\"“”‘’'—–-]+(?:['’][^\s,;:()\"“”—–-]+)?", sentence):
            word = _fold(raw)
            if not word:
                continue
            if word in OPENERS:
                greeted = word in GREETINGS
            elif not (greeted and raw[0].isupper() and raw != "I" and raw[:2] not in ("I'", "I’")
                      and word not in NOT_NAMES):
                return False
    return True


def _more(text: str) -> int:
    """How much `text` says beyond greetings and a listener's noises (`Mm-hmm.`, `Oh wow.`, `Really?`): 0 nothing,
    1 a word, 2 a line of its own. What a turn is counted by (`Names.hear`)."""
    if _opens(text):
        return 0
    outside = [w for w in _fold(text).split() if len(w) > 1 and w not in OPENERS and w not in BACKCHANNEL]
    return min(len(outside), 2)


def _name_said(rest: str) -> tuple[str, bool, int] | None:
    """The name at the start of `rest`, what follows `I'm` or `my name is`: up to five words in a row, capitalised
    (initials and particles such as `de` or `von` may stand between two of them, a title before them is passed
    over), ended by any punctuation. With it, whether the clause ends with the name or goes on as an introduction
    does (`from`, `and`, `I ...`), and where in `rest` the name ends. None when there is no name, when the words
    are someone's possessive (`Bob Smith's assistant`, `Mira' assistant`), or when a title stands before one word
    alone (`Dr. Brandt`)."""
    words: list[str] = []
    ends: list[int] = []
    at = 0
    closed = titled = False
    while len(words) < NAME_WORDS:
        m = WORD.match(rest, at)
        if m is None:
            break
        raw = m.group(1)
        word = raw.rstrip(".")
        if INITIALS.fullmatch(raw) or (words and len(word) == 1 and word.isupper() and word != "I"):
            words.append(raw)                                # an initial, with its dot or without
        elif not words and not titled and word.lower() in TITLES:
            titled, at = True, m.end()
            continue
        elif words and raw in PARTICLES:
            words.append(raw)
        elif not word or not word[0].isupper() or len(word) == 1 or word[:2] in ("I'", "I’"):
            break
        elif re.search(r"['’]s?$", word):
            return None
        else:
            words.append(word)
            closed = raw.endswith(".")
        at = m.end()
        ends.append(at)
        if closed:
            break
    while words and (INITIALS.fullmatch(words[-1]) or len(words[-1]) == 1 or words[-1] in PARTICLES):
        words.pop()                                          # a name ends on a word, not on an initial or a `de`
        ends.pop()
        closed = False
    if not words or (titled and len(words) == 1):
        return None
    after = rest[ends[-1]:].lstrip()
    goes_on = _fold(after.split(None, 1)[0]).replace(" ", "") if after else ""
    return " ".join(words), closed or not after or after[0] in ",.!?;:—–\"”’)" or goes_on in GOES_ON, ends[-1]


def _own(text: str, phrase: re.Match[str]) -> bool:
    """Whether `phrase` (an `I'm`) is the speaker's own, by what stands before it in the line: nothing but greetings
    (`_opens`), in its own sentence and in every sentence before it. A list of what may come before, not of what
    may not: any other words may be a story (`He walks up and says. I'm ...`, `Then Bob said. Hi, I'm ...`, `He
    introduced himself. I'm ...`), and the one who tells it is the one whose voice is heard."""
    before = text[:phrase.start()]
    return not QUOTES.search(before) and _opens(before)      # a quotation mark: speech-to-text heard a quote


def _named(phrase: re.Match[str], text: str, people: Any) -> tuple[str, str | None] | None:
    """Who `phrase` in `text` would say the speaker is, were it the speaker's own (see `says_who`)."""
    found = _name_said(text[phrase.end():])
    if found is None:
        return None
    said, closed, end = found
    if ATTRIBUTED.search(SENTENCE.split(text[phrase.end() + end:], maxsplit=1)[0]):
        return None
    if people is not None:
        try:
            hits = [(p, heard) for p, how, heard in people.named_as(f"my name is {said}") if how == "introduced"]
        except Exception:                                    # the people file's trouble costs the person, not the line
            hits = []
        if len(hits) == 1:
            person, heard_as = hits[0]
            name = _plain(person.get("name"))
            core = _core(name)
            # another way the file says the name sounds counts as the whole name only when it is as many words
            whole = {core} | {c for c in map(_core, [*fpeople.sounds_like(person), heard_as or ""])
                              if c and len(c.split()) == len(core.split())}
            if core and _core(said) in whole:
                if not closed:                               # `I'm Ronan Varga pilled`: the clause must end
                    return None
                shown = " ".join(fpeople.text_field(person, "shown_as").split())
                return shown or name, str(person.get("slug") or "") or None
            first = name.split()[0] if name else ""
            if (len(name.split()) > 1 and len(said.split()) == 1 and closed and _fold(said) == _fold(first)
                    and _fold(first) not in fpeople.ORDINARY):
                return first, None                           # a first name alone, as the file spells it
    if phrase.group(0).lower().startswith("my") and closed:
        return said, None
    return None


def _asks(text: str) -> bool:
    """Whether `text` is a line a name may answer: it asks the one spoken to who they are (`What's your name?`, `And
    you are?`), or it is its speaker's own introduction (`I'm Atin.`, which the next voice may answer in kind)."""
    return bool(ASKS.search(text)) or any(
        _own(text, phrase) and _name_said(text[phrase.end():]) is not None for phrase in FIRST_PERSON.finditer(text))


def says_who(text: str, people: Any = None) -> tuple[str, str | None] | None:
    """Who the speaker of `text` says they are, as (name, people-file slug or None); None when they do not say.

    The name is the capitalised words right after the speaker's own `I'm`, `I am` or `my name is`, and the phrase is
    their own only where it opens the line after nothing but greetings (`_own`: a story told before it, in its
    sentence or in one before, makes the words someone else's) and no `he said` follows the name. It is a
    person of the people file when the file settles those words on one person and they are that person's whole
    name as it is said (initials and what the file adds in brackets or after a comma aside, or as the file says the
    whole name sounds), where the clause ends with the name (`I'm Ronan Varga pilled` names no one); a first name
    alone names the voice by that first name and no person, only where the clause ends with it and it is not also
    an ordinary word (`I'm Frank about it`, `I'm Dean of ...` name no one). Words the file does not hold name the
    voice as said after `my name is`, where the clause ends with them, and name no one after `I'm`: `I'm Canadian`
    is not a name. Two different names in one line name no one, whichever of the two phrases is the speaker's own
    (`I'm Grace Lin, and I'm Will Harper`: two people's words in it)."""
    own: list[tuple[str, str | None]] = []
    every: list[tuple[str, str | None]] = []                # the names of phrases that are not the speaker's own too
    for phrase in FIRST_PERSON.finditer(text):
        who = _named(phrase, text, people)
        if who is None:
            continue
        if who not in every:
            every.append(who)
        if who not in own and _own(text, phrase):
            own.append(who)
    return own[0] if len(own) == 1 and len(every) == 1 else None


def naming(text: str) -> list[tuple[int, int]]:
    """Where in `text` its speaker may be saying who they are: each sentence holding `I'm`, `I am` or `my name is`
    before something that reads as a name, as (start, end) in `text`. Wider than `says_who` on purpose: speech-to-text
    hears each of these again by its sound alone before the line may name its voice (`Diarizer.own_words`)."""
    out: list[tuple[int, int]] = []
    for phrase in FIRST_PERSON.finditer(text):
        said = _name_said(text[phrase.end():])
        if said is None:
            continue
        start = max((m.end() for m in SENTENCE.finditer(text[:phrase.start()])), default=0)
        named = phrase.end() + len(text[phrase.end():phrase.end() + said[2]].rstrip(".!?…"))
        ends = SENTENCE.search(text, named)                  # past the name: `Dr. Mara Quill`, `Petra J. Brandt`
        place = (start, ends.start() if ends else len(text))
        if place not in out:
            out.append(place)
    return out


class Names:
    """The names and lines of one session's voices."""

    def __init__(self, people: Any = None) -> None:
        self.people = people
        self.names: dict[str, str] = {}    # voice id -> the name it is shown under
        self.person: dict[str, str] = {}   # voice id -> the people-file slug of who it said it is ("" for a plain name)
        self.lines: dict[str, str] = {}    # line id -> voice id
        self.moved: dict[str, str] = {}    # line id -> voice id, for each line an event gave to another voice
        self.told = False                  # whether a `speakers` event ever changed a name or a line of the session
        self.mid: set[str] = set()         # the voices in the middle of a turn: they have said more than a greeting
        self.spoken: set[str] = set()      # the voices that have ever said more than a greeting
        self.asked = False                 # the last line of its own asked who someone is, or was an introduction
        self.unsure: set[str] = set()      # voices whose own words and the voice model disagreed: never named again
        self.apart: list[tuple[str, str]] = []   # joins not made, for the server's log (`take_apart`)
        self.said: dict[str, tuple[str, str]] = {}   # the lines that gave a name: id -> (its voice then, the name)
        self.top = 0                       # the highest `s<n>` ever used, voices since joined into another included

    def _used(self, *ids: Any) -> None:
        for voice in ids:
            m = SESSION_VOICE.fullmatch(str(voice or ""))
            if m:
                self.top = max(self.top, int(m.group(1)))

    def highest(self) -> int:
        """The highest `s<n>` the session has ever used (0 for none): a number is never given to a second voice."""
        return self.top

    def _joined(self, gone: str, stays: str) -> None:
        """What a voice said of itself goes with it into the voice it turned out to be."""
        if gone in self.person and stays not in self.person and SESSION_VOICE.fullmatch(stays):
            self.person[stays] = self.person[gone]
        self.person.pop(gone, None)

    def _one_person(self, gone: str, stays: str, known: dict[str, str] | None = None) -> bool:
        """Whether what `gone` said of itself can be true of `stays` too: `stays` gave no name of its own (and is
        not an enrolled voice), or the same person of the people file, the same name, or a first name alone that
        begins the other's whole name."""
        if SESSION_VOICE.fullmatch(stays) and stays not in self.person:
            return True
        mine, theirs = self.person.get(gone), self.person.get(stays)
        if mine and theirs:
            return mine == theirs
        a = _fold(self.names.get(gone, "")).split()
        b = _fold(self.names.get(stays) or (known or {}).get(stays) or "").split()
        return bool(a and b) and (a == b or (len(a) == 1 and b[0] == a[0]) or (len(b) == 1 and a[0] == b[0]))

    def restore(self, transcript: Iterable[dict[str, Any]], events: Iterable[dict[str, Any]]) -> None:
        """A revived session: its lines' voices and their names as its files left them. The rows first, then the
        `speakers` events in order: a voice is renamed or joined only with an event that was kept (`unsay`), so the
        events are the last word on every name a row does not carry itself."""
        for row in transcript:
            if row.get("speaker") and row.get("id"):
                self.lines[str(row["id"])] = str(row["speaker"])
                self.names[str(row["speaker"])] = str(row.get("speaker_name") or row["speaker"])
                self._used(row["speaker"])
        for e in events:
            if e.get("kind") != "speakers":
                continue
            moved = {str(k): str(v) for k, v in (e.get("lines") or {}).items()}
            named = {str(k): str(v) for k, v in (e.get("names") or {}).items()}
            self.lines.update(moved)
            self.moved.update(moved)
            self.told = True
            self.names.update(named)
            self._used(e.get("speaker"), e.get("was"), *moved.values(), *named)
            if e.get("why") == INTRODUCED and e.get("speaker"):
                self.person[str(e["speaker"])] = str(e.get("person") or "")
            elif e.get("why") == SAME_VOICE and e.get("was") and e.get("speaker"):
                self._joined(str(e["was"]), str(e["speaker"]))
                if str(e["was"]) in self.unsure and SESSION_VOICE.fullmatch(str(e["speaker"])):
                    self.unsure.add(str(e["speaker"]))
            elif e.get("why") == APART:
                self.unsure.update(v for v in (str(e.get("speaker") or ""), str(e.get("was") or ""))
                                   if SESSION_VOICE.fullmatch(v))
            elif e.get("why") == WITHDRAWN:                 # the name went with the line that gave it: not a person
                self.person.pop(str(e.get("speaker") or ""), None)
        live = set(self.lines.values())
        self.names = {k: v for k, v in self.names.items() if k in live}
        if self.lines:                 # whoever was speaking may still be: no name before a told line of its own
            self.mid = {UNKNOWN}
            self.spoken = set(live)

    def _detail(self, why: str, speaker: str, lines: dict[str, str] | None = None, **more: Any) -> dict[str, Any]:
        return {"why": why, "speaker": speaker, "names": dict(self.names), "lines": lines or {}, **more}

    def same(self, merged: dict[str, str], known: dict[str, str] | None = None) -> list[dict[str, Any]]:
        """Voices found to be one, as {id that went: id that stays}: the details of the `speakers` events to send.
        `known` gives the names of voices that stay, for one that has no line of its own yet."""
        out: list[dict[str, Any]] = []
        for gone, stays in merged.items():
            if gone == stays:
                continue
            self._used(gone, stays)
            if gone in self.mid:
                self.mid.discard(gone)
                self.mid.add(stays)
            if gone in self.spoken:
                self.spoken.add(stays)
            numbered = SESSION_VOICE.fullmatch(stays)
            unsure = gone in self.unsure or stays in self.unsure
            if (unsure and not numbered) or (gone in self.person and not unsure
                                             and not self._one_person(gone, stays, known)):
                # The voice that went said who it is, and the one that stays is an enrolled voice or said another
                # name: the words and the voice model cannot both be right, so neither is shown. The lines keep
                # their voices, and each of the two that is a voice of the session shows under its number, for good.
                was = dict(self.names)
                for voice in (gone, stays):
                    its = SESSION_VOICE.fullmatch(voice)
                    if its:
                        self.unsure.add(voice)
                        self.person.pop(voice, None)
                        if voice in self.names:
                            self.names[voice] = f"Speaker {its.group(1)}"
                self.apart.append((gone, stays))
                if self.names != was:
                    out.append(self._detail(APART, stays, {}, was=gone))
                    self.told = True
                continue
            moved = {line: stays for line, voice in self.lines.items() if voice == gone}
            self.lines.update(moved)
            self.moved.update(moved)
            name = self.names.pop(gone, None)
            if moved and stays not in self.names:
                self.names[stays] = (known or {}).get(stays) or (f"Speaker {numbered.group(1)}" if numbered else stays)
            # of two names for one person, the one a people-file person stands behind, then the longer
            fuller = name and ((bool(self.person.get(gone)), len(name.split()))
                               > (bool(self.person.get(stays)), len(self.names.get(stays, "").split())))
            if unsure:                                       # what was unsure of one is unsure of both: its number
                self.unsure.add(stays)
                self.person.pop(stays, None)
                if stays in self.names:
                    self.names[stays] = f"Speaker {numbered.group(1)}"
            elif gone in self.person and (stays not in self.person or fuller) and numbered and name:
                self.names[stays] = name
                if stays in self.person:
                    self.person[stays] = self.person[gone]
            if not unsure:
                self._joined(gone, stays)
            self.person.pop(gone, None)
            self.unsure.discard(gone)
            if moved or name is not None:
                out.append(self._detail(SAME_VOICE, stays, moved, was=gone))
                self.told = True
        return out

    def hear(self, line_id: str, speaker: str | None, name: str | None, text: str,
             own: bool = True) -> tuple[dict[str, str], list[dict]]:
        """One line as speech-to-text told it. Returns the fields its `transcript` message carries (`speaker`,
        `speaker_name`; none when the voice was not told) and the details of the `speakers` events to send first.
        `own` false: speech-to-text gave the line that voice but does not vouch that its words are the voice's
        (a stretch too short to tell, handed to the voice beside it; an `I'm ...` not heard in that voice), so it
        shows under the voice and its words say nothing of who the voice is. Nor do they in the middle of a turn
        (`mid`): a name is given at its start, and a story told in one line (`He walks up and says.`) may be quoted
        in the next. A turn ends when another voice says a line of its own; a listener's `Mm-hmm.` or `Really?`
        ends no one's, and a line no voice was told for may be anyone's story, so until a told line of its own
        comes it leaves every voice in the middle of a turn. And a voice that has spoken before is named only in
        answer (`asked`): the line of its own before its turn asked who someone is or was an introduction, since
        any other line (`Oh my God.`, `Go on.`) may stand between a story and its quote. A voice's first words
        need no asking."""
        text = str(text or "")
        asks = _asks(text) or (self.asked and BOUNCE.search(text) is not None
                               and not _more(BOUNCE.sub(" ", text)))   # a bare "And you?" asks what was asked
        more = 2 if asks else _more(text)
        if not speaker:
            if more:                                         # anyone's words: a story's frame, for all that is known
                self.mid.add(UNKNOWN)
            return {}, []
        events: list[dict[str, Any]] = []
        self._used(speaker)
        self.names.setdefault(speaker, name or speaker)
        opens_turn = not self.mid & {speaker, UNKNOWN}       # nothing but greetings from it since another's line
        answers = speaker not in self.spoken or self.asked   # its first words, or what the line before asked for
        if more == 2:
            self.mid, self.asked = {speaker}, asks           # a line of its own: the turn is this voice's now
        elif more:
            self.mid.add(speaker)                            # a word (`Quote.`): its own turn goes on, no one's ends
        if more:
            self.spoken.add(speaker)
        if own and opens_turn and answers and SESSION_VOICE.fullmatch(speaker) and speaker not in self.person \
                and speaker not in self.unsure:
            try:
                who = says_who(text, self.people)
            except Exception:                                # trouble reading a name costs the name, never the line
                who = None
            if who is not None:
                self.person[speaker] = who[1] or ""
                self.names[speaker] = who[0]
                extra = {"person": who[1]} if who[1] else {}
                events.append(self._detail(INTRODUCED, speaker, **extra))
                self.told = True
                self.said[line_id] = (speaker, who[0])
        self.lines[line_id] = speaker
        return {"speaker": speaker, "speaker_name": self.names[speaker]}, events

    def take_apart(self) -> list[tuple[str, str]]:
        """The joins `same` did not make since the last call, as (the voice that went, the voice that stays)."""
        apart, self.apart = self.apart, []
        return apart

    def now(self) -> dict[str, Any] | None:
        """Every correction of the session at once, as the detail of one `speakers` event (`why: "resumed"`) for a
        client that kept lines and may have been away for an event: each line an event moved, with the voice it has
        now, and every voice's name now. Applied to lines as first told, or as any earlier event left them, it gives
        what the events in order give. None when no event ever changed anything."""
        if not self.told:
            return None
        return {"why": RESUMED, "speaker": "", "names": dict(self.names), "lines": dict(self.moved)}

    def withdraw(self, line_id: str) -> list[dict[str, Any]]:
        """The line `line_id` turned out to be his words to the app (a label after it claimed it, or it was a question
        to the app itself): never the room's, so it names no one. If it gave its voice a name and the voice (or the
        one it was joined into since) still goes by it, the voice is "Speaker N" again and may say who it is: the
        detail of the `speakers` event to send (`why: "withdrawn"`). Nothing otherwise."""
        given = self.said.pop(str(line_id), None)
        if given is None:
            return []
        voice = self.lines.get(str(line_id)) or given[0]
        its = SESSION_VOICE.fullmatch(voice)
        if its is None or voice not in self.person or self.names.get(voice) != given[1]:
            return []
        self.person.pop(voice)
        self.names[voice] = f"Speaker {its.group(1)}"
        self.told = True
        return [self._detail(WITHDRAWN, voice)]

    def unsay(self, speaker: str, name: str) -> dict[str, str]:
        """The `introduced` event of `speaker` could not be kept, so the name is not given: the voice is `name` again,
        as before it, and may say who it is again. A name stands only with its event, which is what lets `restore`
        trust the files. Returns the fields its line carries."""
        self.person.pop(speaker, None)
        self.names[speaker] = name
        return {"speaker": speaker, "speaker_name": name}


def labeled(text: str, name: Any = None) -> str:
    """A line's text as the listener reads it: `Name: text` when its voice was told. The server keeps the same words
    for a line the listener may be told to forget (w12), so the two always agree."""
    words = str(text or "")
    return f"{name}: {words.strip()}" if name and words.strip() else words


def note(detail: dict[str, Any], before: dict[str, str]) -> str | None:
    """A `speakers` event in words, for the listener's transcript; `before` is the names as they stood before it.
    None when it changes nothing the listener has read: a voice that gives its name on its first line, or a voice
    with no line of its own that another is joined into."""
    names = detail.get("names") or {}
    voice = str(detail.get("speaker") or "")
    now = names.get(voice, voice)
    if detail.get("why") == INTRODUCED:
        if voice not in before:
            return None
        return f"(the voice labeled {before[voice]} above gave its name: it is {now} from here on)"
    if detail.get("why") == WITHDRAWN:
        if voice not in before or before[voice] == now:
            return None
        return (f"(the name {before[voice]} above came from words that were Atin's to the app, not the room's: "
                f"that voice is {now} from here on)")
    was = str(detail.get("was") or "")
    if detail.get("why") == APART:
        lost = [f"{before[v]} is {names[v]}" for v in (was, voice)
                if v in before and names.get(v, before[v]) != before[v]]
        if not lost:
            return None
        return ("(a name above is no longer sure, the voice model heard two voices as one: "
                f"{' and '.join(lost)} from here on)")
    if was not in before:
        return None
    if voice not in before:
        return f"(the voice labeled {before[was]} above is {now} from here on)"
    return f"(the voices labeled {before[was]} and {before[voice]} above are one voice: {now})"


def notes(details: Iterable[dict[str, Any]], before: dict[str, str]) -> list[str]:
    """One line's `speakers` events in words for the listener, in order, each read against the names as the one
    before it left them: a voice joined into another and then named is followed through both."""
    out: list[str] = []
    names = dict(before)
    for detail in details:
        said = note(detail, names)
        if said:
            out.append(said)
        names = {k: v for k, v in names.items() if k != detail.get("was")} | dict(detail.get("names") or {})
    return out


def resolved(transcript: Iterable[dict[str, Any]], events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """A session's transcript rows with `speaker` and `speaker_name` as the session's `speakers` events leave them."""
    names = Names()
    rows = [dict(r) for r in transcript]
    names.restore(rows, events)
    for row in rows:
        voice = names.lines.get(str(row.get("id") or ""))
        if voice is not None:
            row["speaker"], row["speaker_name"] = voice, names.names.get(voice, voice)
    return rows
