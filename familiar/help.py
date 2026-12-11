"""(w12) App questions, feedback items and marks: Atin's own words to the app, never the room's (PROTOCOL.md, w12).

A final transcript line or a typed line that says "app question" asks about Familiar itself: the server has it answered
from `help.md` alone (by the composer, Opus on the deploy) as a `help` card, or a `notice` says why not. One that says
"feedback item" (typed, also "feedback:"), or by his own names "app request", "feature request" or "bug report" (the
same key; (w12) "App requests." too, as Whisper writes his "app request"), is a note for the Captain: logged with the
lines just before it to the session's `feedback.jsonl` and confirmed by a `feedback` card. `familiar feedback` lists
every item, newest first. One that says "mark that" keeps the moment: its time, the 90 seconds before it and his words
after it, in `marks.jsonl`, confirmed by a `mark` card ("Marked 3:42 PM"); `familiar marks` lists them. (w14) One that
says "my day" speaks to his day's schedule (`familiar/myday.py`): his words with it change it, or with none it is shown.
(d1) Typed, close forms count too where a sentence opens with one (`FORMS`): "log that as feedback" and "that's
feedback" for an item, "save this (conversation)", "mark this" and "keep this" for a mark. A typed line that holds
more than the close form keeps the key and goes to the agent as well.

The phrase is the key, and only as a label: it opens its sentence (after a few words such as "okay", "I have an" or
"that's a") or closes it after a comma, or is a sentence of its own. Said inside a sentence ("the killer app
question", "how do I log feedback items?") it is someone's words to the room, never to the app.

(w22 D3) The phone's FEEDBACK key sends a `feedback` message of its own, with no phrase to hear: his words, the card
they were written on (`about`) and its own `ref`. Its item is kept in the session's `feedback.jsonl`, or, with no
session, in the realm's own (`$FAMILIAR_HOME/<realm>/feedback.jsonl`), once per `ref`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import threading
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from familiar import wake as fwake
from familiar.protocol import EXIT_FAILED, EXIT_OK, REALMS
from familiar.store import FEEDBACK_ITEMS, MARKS, TRANSCRIPT, append_jsonl, familiar_home, read_jsonl

HELP_FILE = Path(__file__).with_name("help.md")
KEY_SOURCE = "key"     # (w22 D3) a feedback item's `source` when the FEEDBACK key sent it (else `spoken` or `typed`)
SOURCES = {KEY_SOURCE: "FEEDBACK key", "spoken": "said", "typed": "typed"}   # (w22 D3) as `familiar feedback` says it
_KEEPING = threading.Lock()   # (w22 D3) a key's `ref` looked up and its row written in one step
ASK, ITEM, MARK, DAY = "ask", "item", "mark", "day"
WAKE = "wake"          # (w16) a wake word said alone: "Hey Phosphor." takes the next line said
WAIT_S = 20.0          # a key said alone takes the next line said (typed: typed) within this many seconds
ASK_BACK_S = 10.0      # an app question said alone takes the line before instead when it asked something this recently
BEFORE_S = 120.0       # an item's "lines just before": said within this many seconds before it
BEFORE_LINES = 3
CARD_WORDS = 30        # words of his a `feedback` card quotes (with "Noted for the Captain:", under 40)
QUOTE_WORDS = 8        # words of a question a notice quotes
MARK_BEFORE_S = 90.0   # a mark keeps the final lines heard this many seconds before it
MARK_AFTER_S = 30.0    # `familiar marks` shows the final lines heard this many seconds after it (from the transcript)
MARK_AFTER_LINES = 3

# The words that may stand before a key in its clause (lower case, apostrophes straight): fillers, then an intro, an
# article and an adjective, each optional. "That's a" and the like say its words came before it.
_FILLER = r"(?:(?:oh|okay|ok|so|um|uh|hmm|hey|well|yeah|yes|alright|all right|right|now|and|also|just|familiar|" \
          r"gregorovich|phosphor)\s+)*"
_INTRO = r"(?:(?P<back>that's|that is|this is|it's|that's another|here's another)\s+|" \
         r"(?:i have|i've got|i got|here's|here is|there's|one more|got)\s+)?"
_ARTICLE = r"(?:(?:a|an|another|my|one more)\s+)?"
_ADJECTIVE = r"(?:(?:quick|small|little|new|next|last|short)\s+)?"
LEAD = re.compile(rf"^{_FILLER}{_INTRO}{_ARTICLE}{_ADJECTIVE}$")
FILLERS = re.compile(rf"^{_FILLER}$")
FILLER_WORDS = frozenset("oh okay ok so um uh hmm hey well yeah yes alright right now and also just".split())
# Each kind's keys, as word pairs. (Atin, Dec 3, 8:33 AM: "So that's an app request", and nothing was saved.) A
# feedback item goes by his own names too: "app request", "feature request" and "bug report" are the same key.
KEYS = {ASK: (("app", "question"),),
        ITEM: (("feedback", "item"), ("app", "request"), ("feature", "request"), ("bug", "report")),
        MARK: (("mark", "that"),), DAY: (("my", "day"),)}
# His own names are everyday words at a tech conference ("a bug report", "my feature request", "I have a feature
# request."), so they lead only after fillers ("So, app request.") or in a that's-frame ("So that's an app request.",
# "This is a bug report."); never after another article, a possessive or an intro (Captain, Dec 3).
NAMED = frozenset(KEYS[ITEM][1:])
NAMED_LEAD = re.compile(rf"^{_FILLER}(?:(?:that's|that is|this is|it's)\s+(?:(?:a|an|another)\s+)?)?$")
# (w12) Whisper writes his spoken "app request" as "App requests." (Atin, Thu Dec 3, 10:02 AM, twice, and nothing was
# logged): that, and only that, is the same key too, in the line's first sentence with nothing but these fillers
# before it (never "and", "also", "now" or "right") and nothing, a full stop or a colon after it ("App requests.",
# "So, app requests: the cards ..."). Never "feature requests" or "bug reports", never a later sentence ("What do we
# get most? App requests."), never "App requests, ...", "App requests - ...", "App requests!" or "App requests?": the
# room's (Merge Captain, Dec 3, after the verifier's probe found room talk claimed).
PLURAL = frozenset({("app", "requests")})
PLURAL_LEAD = re.compile(r"^(?:(?:oh|okay|ok|so|um|uh|hmm|hey|well|yeah|yes|alright|all right|just|familiar|"
                         r"gregorovich|phosphor)\s+)*$")
PLURAL_ENDS = ".:"     # never a dash: "App requests \u2013 location and camera." is a slide read aloud
OWN_LABEL = (MARK, DAY)   # keys that only fillers may lead, whose words are what follows them (or the next sentence)
DAY_ALONE = "mayday"      # (w14) what Whisper writes for "my day" now and then: the key only as its own label
DAY_PERSONAL = "Your day is kept in personal sessions only: nothing about it is read or changed here."
MARK_SPARE = re.compile(r"\s*(?:one|down|please|now)\b", re.I)   # "mark that one": not his words
# "Mark that was a great talk": Mark, the person, and a verb after "that" says so: never a mark.
MARK_VERBS = frozenset("is was were are has had have will would can could should did does do seems seemed looks "
                       "looked sounds sounded means meant made makes might may must shall isn't wasn't doesn't "
                       "didn't".split())
# (w12) What Whisper writes for "app question" now and then (docs/research/w12-help.md): these count only for a key that
# stands as its own label, nothing but fillers before it and a stop or a comma right after it ("At question, how ...").
# Never "a question" or "I have a question": those are what the room says at every Q&A.
SOUNDS_LIKE = {ASK: frozenset({"apps", "ap", "ab", "up", "at", "add", "ask"})}
# (d1) Typed close forms of the item and mark keys (the Captain, Sat Dec 5: on day one "log that as feedback" and
# "save this convo" logged nothing). Typed only, and only where the line or one of its sentences opens with one, after
# at most a greeting or a filler ("Oh, ", "Hey Familiar, ", "Please "), and followed by nothing, a stop, a comma, a
# colon or a dash: "Keep this short." and "That's feedback for the speaker." are lines to the agent. Each form looks
# back ("that"): with no words of its own, an item takes the line before it, as "That's a feedback item." does.
FORM_LEAD = re.compile(r"(?:(?:oh|okay|ok|so|hi|hey|hello|um|uh|hmm|well|yeah|yes|alright|please|and|also|just|"
                       r"familiar|gregorovich|phosphor)\b[\s,.!–—-]*)*", re.I)
FORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (ITEM, re.compile(r"log (?:that|this|it) as (?:a |an |some )?feedback(?: item)?", re.I)),
    (ITEM, re.compile(r"(?:that's|thats|that is|this is) (?:some |more )?feedback", re.I)),
    (MARK, re.compile(r"(?:save (?:this|that)|mark this|keep (?:this|that))(?: (?:conversation|convo|chat|exchange|"
                      r"thread|moment|one|bit|part|thought|idea|card|answer|page))?", re.I)),
)
FORM_TAIL = re.compile(r"(?:\s+(?:as (?:a |an |of )?(?:note|mark|memory|moment|keeper)|for later|for me|please|now|"
                       r"down))*", re.I)
# (d1) A typed line with a close form is the key alone only when it is nothing but the key and these words, with no
# question mark. Anything else in it, before the key or after ("What was that paper? Save this.", "Save this.
# Translate the last sentence."), keeps the key AND sends the line to the agent: no list of request words decides that.
ALONE_WORDS = FILLER_WORDS | frozenset("hi hello please thanks familiar gregorovich phosphor".split())
# (d1) A close form that is itself asked about ("Save this?", "That's feedback, right?") is no key: nothing is kept,
# and the line is the agent's. These words, or none, may stand between the form and its question mark.
TAG_WORDS = ALONE_WORDS | frozenset("no or not correct huh eh really is isn't it that".split())
# (d1) Whether what follows a close form asks or bids the agent ("log that as feedback, and tell me how you'd fix
# it"): then, with no colon or dash, the words before the key are the item's, or the mark has none.
BID_SKIP = frozenset("and then also but so now oh okay ok plus please".split())
BID_ASKING = frozenset("what what's whats who whom whose which when where why how".split())
BID_REQUESTS = frozenset("tell give find show remind help send get let let's lets look search explain summarize "
                         "summarise write list describe compare suggest answer gregorovich phosphor".split())
BID_MODALS = frozenset("can could would will should shall do does did is are was were am may might".split())
BID_SUBJECTS = frozenset("you i we he she they it there this that".split())
WORD = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?")
SENTENCE = re.compile(r"[^.!?\u2026]+(?:[.!?\u2026]+[\"'\u201d\u2019)]*|$)")
CLAUSE = re.compile(r"[^.!?\u2026,;:\u2013\u2014]+(?:[.!?\u2026,;:\u2013\u2014]+[\"'\u201d\u2019)]*|$)")
CLOSERS = ",;:-\u2013\u2014"
STOPS = ".!?\u2026,;:\u2013\u2014"
ENDS = STOPS + "-"     # what may follow a key as a label ("App question - how do I end?")


@dataclass(frozen=True)
class Key:
    """A key said as a label: its kind, the words that go with it in the line ("" when it stands alone), and whether
    those words, or the line to take when it stands alone, come before it. `alt`: the words after a key that looks
    back ("That's a feedback item, ...") with nothing before it in its line, for when the line before does not serve.
    `fallback`: the words before a key that ends its line ("... cohorts. Feedback item."), which may be the room's: it
    waits like a key said alone, and takes these only when no line of his comes."""

    kind: str
    words: str
    back: bool = False
    alt: str = ""
    fallback: str = ""
    plural: bool = False   # (w12) "App requests" (`PLURAL`) is among its labels: one beside it is the same label
    bid: bool = False      # (d1) a close form in a line that holds more than the key: the line is the agent's too


@dataclass(frozen=True)
class Heard:
    """What a line says to the app: an app question, a feedback item, a mark, any of them, or none."""

    ask: Key | None = None
    item: Key | None = None
    mark: Key | None = None
    day: Key | None = None    # (w14) "my day"

    @property
    def mine(self) -> bool:
        return self.ask is not None or self.item is not None or self.mark is not None or self.day is not None

    @property
    def bid(self) -> bool:
        """(d1) A typed line holds more than its close form: it goes to the agent too."""
        return any(k is not None and k.bid for k in (self.ask, self.item, self.mark, self.day))


@dataclass(frozen=True)
class _Hit:
    kind: str
    start: int          # the key's first character
    end: int            # just past the key
    clause: int         # where its clause starts
    sentence: tuple[int, int]
    back: bool          # its lead looks back ("that's a feedback item")
    plural: bool = False   # (w12) "App requests" (`PLURAL`)
    form: bool = False     # (d1) a typed close form ("log that as feedback", "save this"): `FORMS`


def _plain(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _tidy(text: str) -> str:
    """Words as a key's own: no stops at the start, no comma at the end, no fillers at either end."""
    words = text.strip().lstrip(ENDS + " ").rstrip(CLOSERS + " ").split()
    while words and words[0].strip(STOPS + "\"'").lower() in FILLER_WORDS:
        words.pop(0)
    while words and words[-1].strip(STOPS + "\"'").lower() in FILLER_WORDS:
        words.pop()
    return " ".join(words).lstrip(ENDS + " ").rstrip(CLOSERS + " ")


def _plural_lead(text: str) -> bool:
    """(w12) Nothing in `text` but the fillers that may lead "App requests" ("So, ", "Okay, um, "), or nothing."""
    return PLURAL_LEAD.match("".join(f"{w.lower()} " for w in WORD.findall(text))) is not None


def _hit(text: str, kind: str, clause: tuple[int, int], sentence: tuple[int, int], typed: bool,
         head: int = 0) -> _Hit | None:
    """A key of `kind` that opens the clause text[clause] as a label (only the lead's words before it), or None.
    `head`: where the line's words begin for "App requests" (past the same label said just before it, `_again`)."""
    cs, ce = clause
    words = [(m.start() + cs, m.end() + cs, m.group().lower()) for m in WORD.finditer(text[cs:ce])]
    pairs = KEYS[kind]
    alts = SOUNDS_LIKE.get(kind, frozenset())
    for i, (a, b, w) in enumerate(words):
        if i > 7:
            return None
        lead = " ".join(x[2] for x in words[:i]) + (" " if i else "")
        nxt = words[i + 1][2] if i + 1 < len(words) else None
        if (w, nxt) in pairs or w in alts and any(nxt == second for _, second in pairs):
            end = words[i + 1][1]
            after = text[end:].lstrip(" ")
            if (w, nxt) not in pairs and (not FILLERS.match(lead) or (after and after[0] not in ENDS)):
                continue                                  # a sound-alike: its own label, punctuated, or nothing
        elif kind == ITEM and (w, nxt) in PLURAL:
            end = words[i + 1][1]
            after = text[end:].lstrip(" ")
            if (WORD.search(text[head:sentence[0]]) or not _plural_lead(text[sentence[0]:a])
                    or after and after[0] not in PLURAL_ENDS):
                continue                                  # (w12) "And app requests.", "App requests! So many."
        elif typed and kind == ITEM and w == "feedback" and text[b:b + 1] == ":":
            end, after = b + 1, ":"                       # typed: "feedback:" opens it too
        elif kind == DAY and w == DAY_ALONE:
            end, after = b, text[b:].lstrip(" ")          # (w14) "Mayday, skip dinner."
        elif typed and kind == DAY and w == "day" and i == 0 and text[b:b + 1] == ":":
            end, after = b + 1, ":"                       # (w14) typed: "day:" opens it too
        else:
            continue
        m = LEAD.match(lead)
        if m is None or kind in OWN_LABEL and not FILLERS.match(lead):
            return None                                   # "did you mark that down", "how was my day": the room's
        if (w, nxt) in NAMED and not NAMED_LEAD.match(lead):
            return None                                   # "a bug report", "I have a feature request.": the room's
        if kind == DAY and after and (after[0] not in ENDS or after[0] == "-" and after[1:2].isalnum()):
            return None                                   # (w14) "my day was long", "my day-to-day": the room's
        if kind == MARK and (nxt := WORD.match(after)) is not None and nxt.group().lower() in MARK_VERBS:
            return None
        if not FILLERS.match(lead) and after and after[0] not in ENDS:
            return None                                   # "I have an app question for the speaker": the room's
        return _Hit(kind, a, end, cs, sentence, bool(m.group("back")), (w, nxt) in PLURAL)
    return None


def _form(text: str, kind: str, sentence: tuple[int, int]) -> _Hit | None:
    """(d1) A typed close form of `kind` (`FORMS`) that opens the sentence text[sentence], after at most a greeting or
    a filler, and is followed by nothing, a stop, a comma, a colon or a dash (its object and a tail such as "as of
    note" or "for later" taken with it). None otherwise."""
    ss, se = sentence
    at = ss + len(text[ss:se]) - len(text[ss:se].lstrip())
    lead = FORM_LEAD.match(text, at, se)
    at = lead.end() if lead is not None else at
    for k, pattern in FORMS:
        m = pattern.match(text, at, se) if k == kind else None
        if m is None or (m.end() < len(text) and text[m.end()].isalnum()):
            continue                                      # "keep this short", "save thistle": not the form
        end = FORM_TAIL.match(text, m.end(), se).end()
        after = text[end:se].lstrip(" ")
        if after and after[0] not in ENDS:
            continue                                      # "That's feedback for the speaker.": the agent's
        return _Hit(kind, m.start(), end, ss, sentence, back=kind == ITEM, form=True)
    return None


def _asked(rest: str) -> bool:
    """(d1) Whether `rest`, what follows a close form in its sentence, only asks about the form: it ends in a question
    mark, with no colon or dash before its words and none but `TAG_WORDS`."""
    rest = rest.strip().rstrip(" \"'”)")
    return (rest.endswith("?") and not rest.startswith((":", "-", "–", "—"))
            and all(w.lower() in TAG_WORDS for w in WORD.findall(rest)))


def _bids(text: str) -> bool:
    """(d1) Whether the words after a close form ask something or bid the agent: a question mark, or a sentence that
    opens (after "and", "then", "please" and the like) with a question word, a request ("tell", "explain", ...), an
    agent's name, or a modal before its subject ("can you", "should I")."""
    if "?" in text:
        return True
    for m in SENTENCE.finditer(text):
        words = [w.lower() for w in WORD.findall(m.group())]
        while words and words[0] in BID_SKIP:
            words.pop(0)
        if not words:
            continue
        if words[0] in BID_ASKING or words[0] in BID_REQUESTS:
            return True
        if len(words) > 1 and words[0] in BID_MODALS and words[1] in BID_SUBJECTS:
            return True
    return False


def _says(text: str) -> bool:
    """(d1) Whether `text` holds anything but `ALONE_WORDS`, stops and spaces, in any script."""
    left = WORD.sub(lambda m: "" if m.group().lower() in ALONE_WORDS else m.group(), text)
    return any(c.isalnum() for c in left)


def _more_than(text: str, hits: list[_Hit]) -> bool:
    """(d1) Whether a typed line holds more than its keys: a question mark anywhere, or words outside the keys'."""
    rest, at = [], 0
    for h in hits:                                        # in the order they stand in the line
        rest.append(text[at:h.start])
        at = h.end
    return "?" in text or _says(" ".join([*rest, text[at:]]))


def read(text: str, typed: bool = False) -> Heard:
    """What `text` (one final transcript line, or one typed line) says to the app.

    A key counts as a label: it opens a clause, with only a lead such as "okay", "I have an" or "that's a" before it.
    Its words: the rest of its sentence, and what follows up to the next key's clause; with nothing after it in its
    sentence, what follows it when it opens its sentence (a heading: "Feedback item. The cards ..."), or what came
    before it, back to the previous key, when it closes its sentence after a comma or its lead looks back ("The photo
    never loaded, feedback item.", "That's a feedback item."); either way the other when that one is empty. A feedback
    item is never a sentence that asks with nothing after the key (`Feedback item?`), and never "feedback items";
    (w12) "app requests" only as Whisper writes his "app request" (`PLURAL`), and said again alone straight after it,
    or beside a bare item label ("App requests. App requests. Make it ...", "App requests. App request."), it is one
    label (`_again`)."""
    text = _plain(text or "")
    sentences = [(m.start(), m.end()) for m in SENTENCE.finditer(text) if m.group().strip()]
    hits: list[_Hit] = []
    for kind in (ASK, ITEM, MARK, DAY):
        for sentence in sentences:
            ss, se = sentence
            clauses = [(m.start() + ss, m.end() + ss) for m in CLAUSE.finditer(text[ss:se]) if m.group().strip()]
            hit = next((h for c in clauses if (h := _hit(text, kind, c, sentence, typed)) is not None), None)
            if hit is None and typed and kind in (ITEM, MARK):
                hit = _form(text, kind, sentence)         # (d1) "log that as feedback", "save this"
            if hit is None or hit.form and _asked(text[hit.end:se]):
                continue
            rest = WORD.search(text[hit.end:se])
            if kind == ITEM and not rest and text[ss:se].rstrip(" \"'\u201d)").endswith("?"):
                continue                                  # asking about it is not an item
            if kind == ITEM and not hit.form:
                hit = _again(text, hit, sentences, typed)
            hits.append(hit)
            break
    hits.sort(key=lambda h: h.start)
    hits = [h for h in hits if h.kind not in OWN_LABEL or not any(  # "Feedback item: mark that is ...": his item's
        o.kind not in OWN_LABEL and o.sentence == h.sentence and o.start < h.start for o in hits)]
    # (d1) Close forms only, in a line that holds more than them: the agent's too. A line with an older key in it
    # stays the app's, as before d1.
    shared = all(h.form for h in hits) and _more_than(text, hits)
    keys: dict[str, Key] = {}
    used = 0                                              # where the words of the key before end
    for n, h in enumerate(hits):
        ss, se = h.sentence
        limit = hits[n + 1].clause if n + 1 < len(hits) else len(text)
        after = _tidy(text[h.end:limit])
        before = _tidy(text[used:h.clause])
        used = h.end
        heading = text[h.end:se].lstrip().startswith((":", "-", "\u2013", "\u2014"))   # "...item: the cards ..."
        led = _tidy(text[ss:h.clause])                    # words before it in its sentence; fillers ("So, ") are none
        alt = ""
        if h.kind == DAY:                                 # (w14) everything after it, to the next key: "skip the 2
            end = _day_end(text, h, hits[n + 1] if n + 1 < len(hits) else None, sentences)   # p.m. Mira. Pick Ada."
            words = text[h.end:end].strip().lstrip(ENDS + " ").rstrip(CLOSERS + " ")
            keys[DAY], used = Key(DAY, words if WORD.search(words) else ""), end
            continue
        if h.form:                                        # (d1) a typed close form
            asking = _bids(text[h.end:limit])
            if h.kind == MARK:                            # its words as "mark that"'s; none before a bid
                words, used = ("", limit) if asking else _mark_words(text, h, sentences, limit)
                keys[MARK] = Key(MARK, words, bid=shared)
            else:                                         # after a colon or a dash: the item, whatever it says. Else
                after, before = (w if _says(w) else "" for w in (after, before))   # the words after it; before a bid
                if after and (heading or not asking):     # or with none, the words before it, else the bid. Only a
                    words = after                         # key with no words of its own on either side takes the
                else:                                     # line before.
                    words = before or after
                keys[ITEM] = Key(ITEM, words, back=not words, bid=shared)
            continue
        if h.kind in OWN_LABEL:                           # his words after it, if any; the moment is the time
            words, used = _mark_words(text, h, sentences, limit)
            keys[h.kind] = Key(h.kind, words)
            continue
        asks = [w for w in (before, after) if w and w.rstrip(" \"'\u201d)").endswith("?")]
        fallback = ""
        if heading:                                       # "App question: how ...", "Feedback item - the cards ..."
            words, back = (after, False) if after else (before, True)
        elif h.back:                                      # "that's a feedback item": what came before, if anything
            words, back, alt = before, True, ("" if before else after)
        elif h.kind == ASK and len(asks) == 1:            # an app question: the words that ask, before or after
            words, back = asks[0], asks[0] is before
        elif not after:                                   # it ends its line: his words may be the next line's
            words, back, fallback = "", False, before
        elif not WORD.search(text[h.end:se]) and led:
            words, back = before, True                    # "The cards are too small, feedback item. So ..."
        elif before and not led and not WORD.search(text[h.end:se]):
            # A sentence of its own between words: "The photo never loaded. Feedback item. So the next ..." and
            # "... three cohorts. Feedback item. The countdown is wrong." cannot be told apart, so an item keeps both
            # (his are among them); an app question (no single "?") the words first.
            words, back = (f"{before} {after}", True) if h.kind == ITEM else (before, True)
        else:
            words, back = (after, False) if after else (before, True)
        keys[h.kind] = Key(h.kind, words, back if words else h.back, alt, fallback, h.plural)
    return Heard(keys.get(ASK), keys.get(ITEM), keys.get(MARK), keys.get(DAY))


def _again(text: str, hit: _Hit, sentences: list[tuple[int, int]], typed: bool) -> _Hit:
    """(w12) Item labels said in a row as sentences of their own, before any words, when one is "App requests" and the
    others bare ("App requests. App requests. Make it so ...", "App requests. App request.", "Feedback item. App
    requests."): one label, which ends where the last one does. Two singulars, or any other key, read as on main."""
    if not hit.plural and not _plural_lead(text[:hit.start]):
        return hit                                        # a singular with words before it: as on main
    for ss, se in sentences:
        if ss < hit.end:
            continue
        if WORD.search(text[hit.end:ss]):
            break
        clauses = [(m.start() + ss, m.end() + ss) for m in CLAUSE.finditer(text[ss:se]) if m.group().strip()]
        again = next((h for c in clauses if (h := _hit(text, ITEM, c, (ss, se), typed, hit.end)) is not None), None)
        if (again is None or not (hit.plural or again.plural) or not _plural_lead(text[ss:again.start])
                or WORD.search(text[again.end:se])):
            break
        hit = replace(hit, end=again.end, plural=True)
    return hit


def _day_end(text: str, h: _Hit, nxt: _Hit | None, sentences: list[tuple[int, int]]) -> int:
    """(w14) Where "my day"'s words end: at the next key, except that an app question or a feedback item looking back
    for its words ("How do I end? App question.", "... the cards are small, feedback item.") keeps the sentence, or
    clause, before it. A mark never looks back ("... Pick Mira. Mark that.")."""
    if nxt is None:
        return len(text)
    if nxt.kind not in (ASK, ITEM) or not (nxt.back or not WORD.search(text[nxt.end:nxt.sentence[1]])):
        return nxt.clause
    ss, se = nxt.sentence
    if WORD.search(text[ss:nxt.clause]):                  # words before it in its own sentence: the clause before
        clauses = [m.start() + ss for m in CLAUSE.finditer(text[ss:se]) if m.group().strip()]
        before = [c for c in clauses if h.end <= c < nxt.clause]
    else:                                                 # it opens its sentence: the sentence before
        before = [a for a, _ in sentences if h.end <= a < ss]
    return before[-1] if before else nxt.clause


def _mark_words(text: str, h: _Hit, sentences: list[tuple[int, int]], limit: int) -> tuple[str, int]:
    """A mark's words: the rest of its sentence ("Mark that: ask her ..."), else the next sentence when that is not a
    key's ("Mark that. Ask her ..."); never further. Returns them, and where they end."""
    start = h.end
    if (spare := MARK_SPARE.match(text, start)) is not None:
        start = spare.end()                               # "mark that one.": straight after it only
    end = min(h.sentence[1], limit)
    if not WORD.search(text[start:end]):
        nxt = next(((a, b) for a, b in sentences if a >= h.sentence[1]), None)
        if nxt is None or nxt[0] >= limit or read(text[nxt[0]:nxt[1]]).mine:
            return "", h.end
        start, end = nxt[0], min(nxt[1], limit)
    return text[start:end].strip().lstrip(ENDS + " ").rstrip(CLOSERS + " "), end   # as he said them, fillers too


# --- one session's desk ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ask:
    """An app question to answer: the question, and the line(s) it came in, as said or typed."""

    question: str
    line: str
    typed: bool
    # (w13) The ids of its lines (a typed line's: its `say` event's), for the ref its answer carries; not its value.
    ids: tuple[str, ...] = field(default=(), compare=False)


@dataclass(frozen=True)
class Note:
    """A feedback item to log: his words, the lines it came from, the lines just before them, and how it came."""

    words: str
    lines: tuple[dict[str, Any], ...]
    before: tuple[dict[str, Any], ...]
    typed: bool


@dataclass(frozen=True)
class Mark:
    """A moment he marked: his words with it (if any), the line that said it, the lines of the 90 s before, and when
    it was said (`said`: seconds on the session's clock; typed: when it was typed) and where in the audio
    (`audio`: the line's `audio_end`, or the audio stored when typed), which the lines after it are found by."""

    words: str
    line: dict[str, Any]
    before: tuple[dict[str, Any], ...]
    typed: bool
    said: float = 0.0
    audio: float | None = None


@dataclass(frozen=True)
class Day:
    """(w14) His words about his day ("my day: Mira instead"); empty when he asks what it is. `waited`: the id of the
    line a "My day." said alone took as his words, which may be the room's."""

    words: str
    typed: bool
    waited: str | None = None
    # (w13) The ids of its lines (a typed line's: its `say` event's), for the ref its card or notice carries; not its
    # value.
    ids: tuple[str, ...] = field(default=(), compare=False)


@dataclass(frozen=True)
class Alone:
    """An app question said with no question, before or after, in time."""

    line: str
    id: str | None = field(default=None, compare=False)   # (w13) the line's id, for the ref its notice carries


@dataclass
class _Wait:
    kind: str
    line: dict[str, Any]
    back: bool
    fallback: str
    earlier: tuple[dict[str, Any], ...] = ()   # (w12) the bare labels said before it, one "App requests"
    plural: bool = False                        # (w12) "App requests" (`PLURAL`) is among its labels
    agent: str = ""                             # (w16) a wake word's: whose name was said

    @property
    def typed(self) -> bool:
        return self.line["source"] == "typed"


HISTORY = 60           # lines remembered
CATCH_UP_S = 12.0      # a line said is transcribed by the time this much more audio has come in (stt.MAX_CHUNK_S)


@dataclass
class Desk:
    """One session's words to the app. Each final line (`heard`) and typed line (`typed`) is read; what it asks for
    comes back as actions (`Ask`, `Note`, `Mark`, `Alone`, (w14) `Day`), with whether the line was the app's (so not
    the room's),
    and the lines heard that a label has claimed since they went to the room's listener (`claimed`: a line before
    "App question." or "That's a feedback item."), for the server to take out of every later request.

    Two clocks. `said`: when a line was said, in seconds on the session's clock (a line heard: its `audio_end` plus the
    seconds off the record before it; a typed line: when it was typed); what goes with what, and the windows of
    seconds, follow it, so a line transcribed late (the phone was out of reach) means what it meant when it was said.
    `now`: any monotonic clock, for a wait that runs out with no line. A key said alone waits for the next line said
    (typed alone: the next line typed) until `WAIT_S`; `due` ends what has run out, `close` everything (the end)."""

    wait_s: float = field(default_factory=lambda: WAIT_S)
    wake: bool = field(default_factory=fwake.on)        # (w16) wake words heard (FAMILIAR_WAKE, on unless `off`)
    history: deque = field(default_factory=lambda: deque(maxlen=HISTORY))   # every line, both kinds, in order
    waits: list[_Wait] = field(default_factory=list)
    asked: list[tuple[str, float]] = field(default_factory=list)            # questions asked, and when said
    claimed: list[dict[str, Any]] = field(default_factory=list)             # the room's lines claimed since

    # what the server calls
    def heard(self, text: str, line_id: str, at: str, said: float, now: float,
              audio: float | None = None) -> tuple[list[Any], bool, list[dict[str, Any]]]:
        return self._line({"id": line_id, "at": at, "text": text.strip(), "source": "spoken", "s": said, "t": now,
                           "a": audio})

    def holds_key(self, text: str) -> bool:
        """(w16) Whether a spoken line holds his words to the app or a wake word: one the other source already
        carried is still read when it does (the phone's line missed the key)."""
        return read(text).mine or (self.wake and fwake.read(text) is not None)

    def unhear(self, ids: set[str]) -> None:
        """(w16) Lines the other source's line carries again with a key they lacked ("feed back item" against Atlas's
        "Feedback item."): out of the history, so that key's look-back and wait never take its own garbled copy."""
        kept = [x for x in self.history if x.get("id") not in ids]
        self.history.clear()
        self.history.extend(kept)

    def typed(self, text: str, line_id: str | None, at: str, said: float, now: float,
              audio: float | None = None) -> tuple[list[Any], bool, list[dict[str, Any]]]:
        return self._line({"id": line_id, "at": at, "text": text.strip(), "source": "typed", "s": said, "t": now,
                           "a": audio})

    def due(self, now: float, heard_to: float | None = None) -> tuple[list[Any], list[dict[str, Any]]]:
        """Waits whose time is up end: an item takes the words before it, or the line before it, or none; a question
        is said alone. A key said waits `WAIT_S`, and until the audio heard (`heard_to`, on the said clock) is
        `CATCH_UP_S` past its window (none given: until a later line or `close`), so a line said in time but
        transcribed late (the phone was out of reach) still fills it."""
        out = self._ended(self._take(lambda w: self._over(w, now, heard_to)))
        return out, self._claimed()

    def next_due(self, now: float) -> float | None:
        """When `due` may next end a wait: its time, or (its time past, the audio behind) a second from now."""
        times = [w.line["t"] + self.wait_s for w in self.waits]
        return min((t if t > now else now + 1.0 for t in times), default=None)

    def close(self) -> tuple[list[Any], list[dict[str, Any]]]:
        out = self._ended(self._take(lambda w: True))
        return out, self._claimed()

    # one line
    def _line(self, line: dict[str, Any]) -> tuple[list[Any], bool, list[dict[str, Any]]]:
        typed = line["source"] == "typed"
        out = self._ended(self._take(        # waits said too long before it end first
            lambda w: w.typed == typed and line["s"] - w.line["s"] > self.wait_s))
        got = read(line["text"], typed)
        woke = None if typed or got.mine or not self.wake else fwake.read(line["text"])   # (w16) a key: the key's
        self.history.append(line)
        if woke is not None:
            line["mine"] = True
            out += self._ended(self._take(lambda w: w.line["s"] <= line["s"]))   # earlier waits end; (w16) only
            # those said before it, as for any key
            out += self._wake(woke, line)
        elif got.mine:
            line["mine"] = True
            # Keys of its own: earlier waits end, except that (w12) "App requests." and a bare item label said in a
            # row, either way round, are one label (two singulars: as on main). (w16) Only waits said before it: a
            # line brought late (Atlas's, a minute behind the phone's) never ends a wait said after it.
            waits = self._take(lambda w: w.line["s"] <= line["s"])
            k = got.item
            bare = k is not None and not (k.words or k.alt or k.fallback)
            again = next((w for w in waits if bare and w.kind == ITEM and w.typed == typed and not w.fallback
                          and (w.plural or k.plural)), None)
            out += self._ended([w for w in waits if w is not again])
            if got.ask is not None:
                out += self._ask(got.ask, line)
            if got.item is not None:
                out += self._item(got.item, line, again)
            if got.mark is not None:
                before = sorted((x for x in self._said(spoken=True)   # (w16) in the order said
                                 if x is not line and 0 <= line["s"] - x["s"] <= MARK_BEFORE_S), key=lambda x: x["s"])
                out.append(Mark(got.mark.words, _shown(line), tuple(_shown(x) for x in before), typed, line["s"],
                                line["a"]))
                line.setdefault("said", got.mark.words)
            if got.day is not None:
                out += self._day(got.day, line)
        else:
            waits = self._take(lambda w: w.typed == typed and w.line["s"] <= line["s"])   # (w16) said after it
            if waits:                                     # the words a key said alone waited for
                line["mine"] = True
                out += [self._filled(w, line) for w in waits]
            elif not typed and any(_words(q) == _words(line["text"]) and 0 <= line["s"] - s <= ASK_BACK_S
                                   for q, s in self.asked):
                line["mine"], line["said"] = True, line["text"]   # the question he just asked, said again: answered
            elif not typed:
                line["room"] = True                       # to the room's listener now; a label after it may claim it
        if got.bid:                                       # (d1) "Save this. What did she mean?": its key is kept,
            for k in ("mine", "said", "came"):            # and the line goes to the agent as any line typed to it
                line.pop(k, None)
        return out, bool(line.get("mine")), self._claimed()

    def give_back(self, line_id: str) -> None:
        """(w14) A line a "My day." said alone took, that its read found was not his: the room's again here too, so a
        label after it (a feedback item, an app question) claims it as it would any line of the room's, and says so
        (`claimed`)."""
        for line in self.history:
            if line.get("id") == line_id and line["source"] == "spoken":
                for key in ("mine", "said", "came"):
                    line.pop(key, None)
                line["room"] = True

    def _over(self, w: _Wait, now: float, heard_to: float | None) -> bool:
        if now - w.line["t"] < self.wait_s:
            return False
        return w.typed or heard_to is not None and heard_to - w.line["s"] >= self.wait_s + CATCH_UP_S

    def _claimed(self) -> list[dict[str, Any]]:
        out, self.claimed = self.claimed, []
        return out

    def _take(self, which: Any) -> list[_Wait]:
        took = [w for w in self.waits if which(w)]
        self.waits = [w for w in self.waits if w not in took]
        return took

    def _said(self, spoken: bool = False) -> list[dict[str, Any]]:
        return [x for x in self.history if not spoken or x["source"] == "spoken"]

    def _claim(self, line: dict[str, Any], said: str, lines: tuple[dict[str, Any], ...]) -> None:
        """A line his words to the app took: never the room's, and (the first time) what it said and the lines that
        said it, for a label after it ("That's a feedback item." after an app question)."""
        if line.get("room") and not line.get("mine"):
            self.claimed.append(_shown(line))             # gone to the room's listener: out of every later request
        line["mine"] = True
        if "said" not in line:
            line.update(said=said, came=lines)

    def _asking(self, question: str, lines: tuple[dict[str, Any], ...], key: dict[str, Any]) -> Ask:
        for x in lines:
            self._claim(x, question, lines)
        self.asked = [*self.asked[-4:], (question, key["s"])]
        return Ask(question, " ".join(x["text"] for x in lines), key["source"] == "typed", _ids(lines))

    def _ask(self, key: Key, line: dict[str, Any]) -> list[Any]:
        if key.words:
            return [self._asking(key.words, (line,), line)]
        took = self._previous(line, ASK_BACK_S)
        if took is not None:                              # "How do I end? ... App question." on lines of their own
            prev, words = took
            asked = words.rstrip(" \"'\u201d)").endswith("?")
            if asked or key.back and not key.alt:
                return [self._asking(words, (prev, line), line)]
        if key.alt:
            return [self._asking(key.alt, (line,), line)]
        self.waits.append(_Wait(ASK, line, key.back, key.fallback))
        return []

    def _item(self, key: Key, line: dict[str, Any], again: _Wait | None = None) -> list[Any]:
        """`again`: (w12) an item's bare wait still open when a bare item label is said, one of them "App requests"
        ("App requests." twice, then his words: Atin, Thu Dec 3, 10:02 AM): one wait, from the last, for one item from
        every line that said it. Any other label ends the wait before it, as on main (`_line`)."""
        if again is not None:
            self.waits.append(_Wait(ITEM, line, again.back, again.fallback, (*again.earlier, again.line), True))
            return []
        if key.words:
            return [self._note(key.words, (line,), line)]
        took = self._previous(line, BEFORE_S, own=True)
        if key.back and took is not None:
            prev, words = took
            return [self._note(words, (*prev.get("came", (prev,)), line), line)]
        if key.alt or key.bid:                            # (d1) a bid never waits: the line is the agent's too
            return [self._note(key.alt, (line,), line)]
        self.waits.append(_Wait(ITEM, line, key.back, key.fallback, plural=key.plural))
        return []

    def _day(self, key: Key, line: dict[str, Any]) -> list[Any]:
        """(w14) His words about his day. Said alone ("My day."), it waits for the next line said: Whisper often cuts
        "My day. Skip the 3 PM." in two; with none in time it asks what his day is. Asked ("My day?"), typed or said,
        it asks at once."""
        typed = line["source"] == "typed"
        line.setdefault("said", key.words)
        if key.words or typed or line["text"].rstrip(" \"'\u201d)").endswith("?"):
            return [Day(key.words, typed, ids=_ids((line,)))]
        self.waits.append(_Wait(DAY, line, False, ""))
        return []

    def _wake(self, woke: fwake.Wake, line: dict[str, Any]) -> list[Any]:
        """(w16) A wake word said as an address. To GregorOvich or Phosphor: a direct question (`wake.Direct`). To
        Familiar: his words to the app, an app question when they ask something, else a feedback item. His words are
        what he said with it; said alone ("Hey Phosphor."), the question just before it (ended in "?", within
        `ASK_BACK_S`), else the next line said, within `WAIT_S`; with none, nothing (a name said alone is no ask)."""
        if woke.words:
            return [self._woken(woke.agent, woke.words, (line,), line)]
        took = self._previous(line, ASK_BACK_S)
        if took is not None and took[1].rstrip(" \"'\u201d)").endswith("?"):
            return [self._woken(woke.agent, took[1], (took[0], line), line)]
        line.setdefault("said", "")
        self.waits.append(_Wait(WAKE, line, False, "", agent=woke.agent))
        return []

    def _woken(self, agent: str, words: str, lines: tuple[dict[str, Any], ...], key: dict[str, Any],
               alone: bool = False) -> Any:
        """(w16) What a wake word with its words asks for."""
        if agent == fwake.FAMILIAR:
            return self._asking(words, lines, key) if fwake.asks(words) else self._note(words, lines, key)
        for x in lines:
            self._claim(x, words, lines)
        return fwake.Direct(agent, words, " ".join(x["text"] for x in lines), _ids(lines), said=float(key["s"]),
                            alone=alone)

    def _ended(self, waits: list[_Wait]) -> list[Any]:
        """What waits that ended with no line ask for: a wake word said alone asks nothing (w16)."""
        return [a for a in map(self._unfilled, waits) if a is not None]

    def _filled(self, w: _Wait, line: dict[str, Any]) -> Any:
        if w.kind == WAKE:                                # (w16) "Hey Phosphor." then his question
            return self._woken(w.agent, line["text"], (w.line, line), w.line, alone=True)
        if w.kind == DAY:
            line.setdefault("said", line["text"])
            return Day(line["text"], line["source"] == "typed", line["id"], ids=_ids((w.line, line)))
        if w.kind == ASK:
            return self._asking(line["text"], (w.line, line), w.line)
        return self._note(line["text"], (*w.earlier, w.line, line), w.line)

    def _unfilled(self, w: _Wait) -> Any:
        if w.kind == WAKE:
            return None
        if w.kind == DAY:
            return Day("", w.typed, ids=_ids((w.line,)))
        if w.kind == ASK:
            if w.fallback:
                return self._asking(w.fallback, (w.line,), w.line)
            return Alone(w.line["text"], w.line.get("id"))
        said = (*w.earlier, w.line)
        if w.fallback:                                    # "... cohorts. Feedback item." and nothing after it
            return self._note(w.fallback, said, w.line)
        took = self._previous(said[0], BEFORE_S, own=True)
        if took is None:
            return self._note("", said, w.line)
        prev, words = took
        return self._note(words, (*prev.get("came", (prev,)), *said), w.line)

    def _previous(self, line: dict[str, Any], within: float, own: bool = False) -> tuple[dict[str, Any], str] | None:
        """The line said just before `line` (never one said after it), said within `within` s, that a label may take,
        and the words it gives: a line not his to the app (a typed key: only one typed), or one of his own to the app,
        with `own`, giving what it said (a feedback item about what he just asked). (w16) By the said clock, whatever
        order the lines came in (the phone's lines and Atlas's a minute behind them); of two said at once, the later
        to come."""
        lines = [x for x in reversed(self.history) if x is not line and x["s"] <= line["s"]]
        for prev in sorted(lines, key=lambda x: x["s"], reverse=True):
            if line["s"] - prev["s"] > within:
                return None
            if prev.get("mine"):
                said = prev.get("said") or ""
                return (prev, said) if own and said else None
            if prev["source"] != line["source"]:
                continue                                  # a typed key never takes the room's words, nor said one typed
            return prev, prev["text"]
        return None

    def _note(self, words: str, lines: tuple[dict[str, Any], ...], key: dict[str, Any]) -> Note:
        """An item from `key` (the line that said it) and `lines` (every line its words came from, in order)."""
        for x in lines:
            self._claim(x, words, lines)
        first = min(x["s"] for x in lines)
        ids = {id(x) for x in lines}
        before = sorted((x for x in self._said(spoken=True)          # (w16) in the order said
                         if id(x) not in ids and x["s"] <= first and first - x["s"] <= BEFORE_S), key=lambda x: x["s"])
        return Note(words, tuple(_shown(x) for x in lines), tuple(_shown(x) for x in before[-BEFORE_LINES:]),
                    key["source"] == "typed")


def _ids(lines: tuple[dict[str, Any], ...]) -> tuple[str, ...]:
    """(w13) The ids of the lines an action came from, for the refs of the typed ones."""
    return tuple(str(x["id"]) for x in lines if x.get("id") is not None)


def _words(text: str) -> str:
    return " ".join(WORD.findall(text.lower()))


def _shown(line: dict[str, Any]) -> dict[str, Any]:
    return {k: line[k] for k in ("id", "at", "text", "source") if k in line}


# --- the request, and the card -------------------------------------------------------------------------------------

def help_text() -> str:
    return HELP_FILE.read_text(encoding="utf-8")


FRAME = """[familiar: an app question]
Atin is asking about Familiar itself, the app you listen through, not about the room. Answer him from the help below \
and nothing else, as you would tell a friend where to tap: plain words, 30 words or fewer, each key named as the \
phone shows it. When the help does not answer his question, reply NOTHING: never guess at a key, a setting or a \
feature the help does not name.

<help>
{help}
</help>"""


def turn(question: str, line: str, typed: bool) -> list[dict[str, Any]]:
    """The user turn of an app question: the frame and the help (one block, cached for the hour), then his words."""
    how = "He typed" if typed else "He said, by speech-to-text (expect misheard words)"
    ask = (f'{how}: "{line.strip()}"\nHis question: "{question.strip()}"\n\n'
           'Reply with exactly one JSON object and nothing else: {"kind": "answer", "text": "30 words or fewer"}, '
           "or NOTHING.")
    return [{"type": "text", "text": FRAME.format(help=help_text().strip()), "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": ask}]


def noted(words: str) -> str:
    """A `feedback` card's text: his words, at most CARD_WORDS of them."""
    w = words.split()
    quote = " ".join(w[:CARD_WORDS]) + ("…" if len(w) > CARD_WORDS else "")
    return f"Noted for the Captain: {quote}" if quote else "Noted for the Captain (no words with it)."


ALONE_TEXT = ('Heard "app question" with no question. Say it with the question, as in "App question: how do I end '
              'a session?"')
NOT_LOGGED = "Could not log the feedback item: the server could not write it. Say it again in a moment."
NOT_MARKED = "Could not keep the mark: the server could not write it. Say it again in a moment."


def marked(words: str, at: str) -> str:
    """A `mark` card's text: the time he marked, and his words with it, at most CARD_WORDS of them."""
    when = _when(at)
    clock = f"{when:%I:%M %p}".lstrip("0") if when is not None else "now"
    w = words.split()
    quote = " ".join(w[:CARD_WORDS]) + ("…" if len(w) > CARD_WORDS else "")
    return f"Marked {clock}: {quote}" if quote else f"Marked {clock}"


def app_notice(text: str) -> bool:
    """A notice about his words to the app (it may quote them): never carried to the room's listener when rated."""
    return text.startswith('No answer to app question "') or text in (ALONE_TEXT, NOT_LOGGED, NOT_MARKED,
                                                                      DAY_PERSONAL)


# --- the log, and `familiar feedback` ----------------------------------------------------------------------------

def item_row(note: Note, at: str, source: str = "", about: dict[str, str] | None = None,
             ref: str | None = None) -> dict[str, Any]:
    """A feedback.jsonl row (PROTOCOL.md, w12). (w22 D3) `source`: how it came, when it was not said or typed
    (`KEY_SOURCE`); `about`: the card sent with it, `{id, kind, text}`; `ref`: the key's own id for it."""
    return {"at": at, "source": source or ("typed" if note.typed else "spoken"), "text": note.words,
            "lines": list(note.lines), "before": list(note.before),
            **({"about": about} if about else {}), **({"ref": ref} if ref else {})}


def key_item(words: str, before: list[dict[str, Any]]) -> Note:
    """(w22 D3) The item a FEEDBACK key press makes: his words, no line of the transcript's, and the room's lines just
    before it."""
    return Note(words, (), tuple(before), True)


def lines_before(session: Path, when: str) -> list[dict[str, Any]]:
    """(w22 D3) The session's final lines transcribed in the BEFORE_S before `when`, the last BEFORE_LINES of them,
    oldest first: what the room was saying when he wrote."""
    at = _when(when)
    if at is None:
        return []
    found = []
    for r in _heard(session):
        said = _when(r.get("emitted_at"))
        if said is not None and 0 <= (at - said).total_seconds() <= BEFORE_S:
            found.append({"id": r.get("id"), "at": r.get("emitted_at"), "text": r.get("text"), "source": "spoken"})
    return found[-BEFORE_LINES:]


def keep_item(path: Path, row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """(w22 D3) Writes a key's item to the feedback file `path` once per `ref`: returns the row kept and whether it
    was there already (a resend). Raises, with nothing written, when it cannot be."""
    with _KEEPING:
        for kept in read_jsonl(path):
            if kept.get("ref") == row["ref"]:
                return kept, True
        path.parent.mkdir(parents=True, exist_ok=True)
        append_jsonl(path, row)
        return row, False


def mark_row(mark: Mark, at: str) -> dict[str, Any]:
    """A marks.jsonl row (PROTOCOL.md, w12): `at` when it was said (local, from `said`), `said` (seconds on the
    session's clock) and `audio` (its place in the stored audio, which `familiar marks` finds the lines after it by)."""
    return {"at": at, "said": round(mark.said, 3),
            **({"audio": round(mark.audio, 3)} if mark.audio is not None else {}),
            "source": "typed" if mark.typed else "spoken",
            "text": mark.words, "line": mark.line, "before": list(mark.before)}


def _when(value: str) -> dt.datetime | None:
    try:
        when = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo is not None else when.astimezone()


def items(home: Path | None = None, since: dt.datetime | None = None,
          name: str = FEEDBACK_ITEMS) -> list[dict[str, Any]]:
    """Every feedback item (`name` MARKS: every mark) under FAMILIAR_HOME, both realms, newest first, each with its
    `realm` and `session_id`. A mark also gets `after`: the final lines heard in the MARK_AFTER_S after it. (w22 D3)
    An item the FEEDBACK key sent with no session is in the realm's own file: its `session_id` is None."""
    root = home or familiar_home()
    rows: list[tuple[dt.datetime, dict[str, Any]]] = []
    for realm in REALMS:
        paths = sorted((root / realm / "sessions").glob(f"*/*/{name}"))
        if name == FEEDBACK_ITEMS and (root / realm / name).is_file():
            paths.append(root / realm / name)             # (w22 D3)
        for path in paths:
            session = None if path.parent == root / realm else path.parent.name
            try:
                found = read_jsonl(path)
            except (OSError, ValueError) as e:
                print(f"familiar: skipped {path}: {e}", file=sys.stderr)
                continue
            heard = _heard(path.parent) if name == MARKS else []
            for row in found:
                when = _when(row.get("at"))
                if when is None or (since is not None and when < since):
                    continue
                more = {"after": _after(row, when, heard)} if name == MARKS else {}
                rows.append((when, {**row, **more, "realm": realm, "session_id": session}))
    rows.sort(key=lambda r: r[0], reverse=True)
    return [r for _, r in rows]


def _heard(session: Path) -> list[dict[str, Any]]:
    try:
        return [r for r in read_jsonl(session / TRANSCRIPT) if r.get("final", True)]
    except (OSError, ValueError):
        return []


def _after(row: dict[str, Any], when: dt.datetime, heard: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The final lines heard just after a mark, by where they end in the audio (`audio_end` against its `audio`):
    within MARK_AFTER_S, never its own line, at most three. A row with no `audio` goes by when they were transcribed."""
    mine = (row.get("line") or {}).get("id")
    audio = row.get("audio")
    out = []
    for r in heard:
        if r.get("id") == mine:
            continue
        if isinstance(audio, (int, float)):
            gap = float(r.get("audio_end") or 0.0) - audio
        else:
            at = _when(r.get("emitted_at"))
            gap = (at - when).total_seconds() if at is not None else -1.0
        if 0 < gap <= MARK_AFTER_S and len(out) < MARK_AFTER_LINES:
            out.append({"id": r.get("id"), "at": r.get("emitted_at"), "text": r.get("text"), "source": "spoken"})
    return out


def since_arg(value: str) -> dt.datetime:
    """`--since`: a local date (YYYY-MM-DD, from its start) or a time (ISO 8601; local when it has no offset)."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return dt.datetime.fromisoformat(value).astimezone()
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a date (YYYY-MM-DD) or a time (ISO 8601)") from None
    return when if when.tzinfo is not None else when.astimezone()


def _clock(value: str) -> str:
    when = _when(value)
    if when is None:
        return str(value)
    return f"{when:%a %b} {when.day}, {when:%I:%M:%S %p}".replace(", 0", ", ")


def show_marks(rows: list[dict[str, Any]], root: Path) -> str:
    if not rows:
        return f"No marks under {root}."
    out = [f"{len(rows)} mark{'s' if len(rows) != 1 else ''} under {root}, newest first:"]
    for r in rows:
        out.append("")
        out.append(f"{_clock(r.get('at'))} · {r.get('source')} · {r.get('realm')} {r.get('session_id')}")
        if r.get("source") == "tap":                      # (w22 H) a press of HIGHLIGHT: the stretch it kept
            span = r.get("span") or {}
            out.append(f"  HIGHLIGHT ({r.get('via') or 'phone'}), {_clock(span.get('from'))} to "
                       f"{_clock(span.get('to'))}")
            for line in r.get("lines") or []:
                out.append(f"  heard [{_clock(line.get('at'))}]: {line.get('text')}")
            if not r.get("lines"):
                out.append("  (nothing heard in it)")
            continue
        out.append(f"  {r.get('text') or '(no words with it)'}")
        for line in r.get("before") or []:
            out.append(f"  before [{_clock(line.get('at'))}]: {line.get('text')}")
        line = r.get("line") or {}
        out.append(f"  {'typed' if line.get('source') == 'typed' else 'said'} [{_clock(line.get('at'))}]: "
                   f"{line.get('text')}")
        for line in r.get("after") or []:
            out.append(f"  after [{_clock(line.get('at'))}]: {line.get('text')}")
    return "\n".join(out)


def show(rows: list[dict[str, Any]], root: Path) -> str:
    if not rows:
        return f"No feedback items under {root}."
    out = [f"{len(rows)} feedback item{'s' if len(rows) != 1 else ''} under {root}, newest first:"]
    for r in rows:
        out.append("")
        came = SOURCES.get(r.get("source"), r.get("source"))          # (w22 D3) where it came from
        out.append(f"{_clock(r.get('at'))} · {came} · {r.get('realm')} {r.get('session_id') or '(no session)'}")
        out.append(f"  {r.get('text') or '(no words with it)'}")
        if about := r.get("about"):                                   # (w22 D3) the card sent with it
            out.append(f"  on the {about.get('kind') or 'unnamed'} card {about.get('id')}: {about.get('text')}")
        for line in r.get("lines") or []:
            out.append(f"  {'typed' if line.get('source') == 'typed' else 'said'} [{_clock(line.get('at'))}]: "
                       f"{line.get('text')}")
        for line in r.get("before") or []:
            out.append(f"  before [{_clock(line.get('at'))}]: {line.get('text')}")
    return "\n".join(out)


def feedback_main(args: argparse.Namespace) -> int:
    return _list(args, FEEDBACK_ITEMS, show)


def marks_main(args: argparse.Namespace) -> int:
    return _list(args, MARKS, show_marks)


def _list(args: argparse.Namespace, name: str, shown: Any) -> int:
    root = familiar_home()
    try:
        rows = items(root, args.since, name)
    except OSError as e:
        print(f"familiar: {e}", file=sys.stderr)
        return EXIT_FAILED
    if args.json:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
    else:
        print(shown(rows, root))
    return EXIT_OK
