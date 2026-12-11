"""(w16) The phone's own words (PROTOCOL.md, `words`): the lines its on-device recognizer finalized, sent as he speaks,
so the listener acts on them at once whatever the audio upload's lag. Atlas's lines for the same audio arrive later
and stay the record; `Match` keeps either source's line from being decided again once the other's carried the words.

Two lines carry the same words when they cover the same stretch of the session's audio and say much the same thing:
the lines the other source already decided cover at least `COVER` of this line's span (each widened by `EDGE_S` for
the two recognizers' cuts), and at least `OVERLAP` of this line's words are among theirs (a word matches its equal,
its own start of four letters or more, or, from five letters, a spelling a letter or so off: the phone writes names
its own way). A line that passes is seen: its words reach no decision again. A line that fails is new and is decided
as it is, whole: a line the phone missed, or one it heard only in part."""

from __future__ import annotations

import datetime as dt
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any

from familiar import people as fpeople
from familiar.protocol import ref_valid

SWITCH = "FAMILIAR_PHONE_WORDS"   # on: the phone's lines are decided on; off (the default): dropped unread, as before
PHONE, ATLAS = "phone", "atlas"
EDGE_S = 0.4          # each side of a decided line's span: the two recognizers cut the same speech a little apart
COVER = 0.5           # a line is seen when decided lines of the other source cover this share of its span
OVERLAP = 0.5         # ... and hold this share of its words
KEEP = 400            # decided lines kept per source (about half an hour of talk)
TEXT_MAX = 2000       # characters of one line
SPAN_MAX = 120.0      # seconds of one line
# (d1) Names Atlas heard, against the phone's words (the Captain, Dec 5: Whisper's names prompt echoed into six of day
# one's fifteen person cards, and the phone's own words for those seconds held none of the names).
MARGIN_S = 3.0        # the phone's words for "the same seconds" as an Atlas line: its span widened this much each side
CAUGHT_S = 1.0        # the phone has heard a stretch once its lines reach this close to the stretch's end
LIVE_S = 180.0        # the phone counts as sending words while its newest line came this recently (wall seconds)
WAIT_S = 120.0        # an Atlas line's names wait this long (wall seconds) for the phone's words; then they card no one
ECHO_MIN = 2          # an Atlas line is the names prompt again when this many of its words, or more, are prompt names
ECHO_SHARE = 0.5      # ... and they are over this share of its words

_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def enabled() -> bool:
    """FAMILIAR_PHONE_WORDS is on, 1 or true (the deploy's serve.sh sets it on). Off, a `words` message is dropped
    unread and unanswered, and the server decides on Atlas's lines alone, as before w16."""
    return os.environ.get(SWITCH, "").strip().lower() in ("on", "1", "true")


@dataclass(frozen=True)
class Words:
    """One `words` message, as read: its text trimmed, its span in seconds of the session's stored audio, its ref,
    and when the phone heard its last word (wall seconds), if it said. *(w15)* `came`: when the server took it in
    (wall seconds), set by the server, so a line held off the record is timed by its arrival, not its release."""
    text: str
    start: float
    end: float
    ref: str | None = None
    said: float | None = None
    came: float | None = None


def _seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def wall(value: Any) -> float | None:
    """An ISO 8601 time with its offset as wall seconds; anything else is None."""
    if not isinstance(value, str):
        return None
    try:
        at = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.timestamp() if at.tzinfo is not None else None


def read(msg: dict[str, Any]) -> Words | None:
    """A `words` message, or None when it is not one: `text` a string with words (at most `TEXT_MAX` characters),
    `audio_start` and `audio_end` seconds with 0 <= start <= end and at most `SPAN_MAX` apart, an optional `ref`
    (1 to 64 of A-Z, a-z, 0-9, _ and -). `said_at` is kept when it is a time with its offset, else ignored."""
    text, start, end, ref = msg.get("text"), _seconds(msg.get("audio_start")), _seconds(msg.get("audio_end")), \
        msg.get("ref")
    if not isinstance(text, str) or not any(c.isalnum() for c in text) or len(text) > TEXT_MAX or start is None \
            or end is None \
            or end < start or end - start > SPAN_MAX or (ref is not None and not ref_valid(ref)):
        return None
    return Words(" ".join(text.split()), start, end, ref, wall(msg.get("said_at")))


def words(text: str) -> list[str]:
    """A line's words, lower case, without punctuation."""
    return _WORD.findall(text.lower().replace("’", "'"))


def _distance(a: str, b: str, limit: int) -> int:
    """Edit distance, stopping once it passes `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        low = row[0]
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
            low = min(low, row[j])
        if low > limit:
            return limit + 1
    return row[-1]


def alike(a: str, b: str) -> bool:
    """The same word as two recognizers write it."""
    if a == b:
        return True
    short = min(len(a), len(b))
    if short >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    limit = max(1, max(len(a), len(b)) // 4)
    return short >= 5 and _distance(a, b, limit) <= limit


def name_alike(a: str, b: str) -> bool:
    """(d1) The same name as Atlas and the phone write it: `alike`, or one letter off once both have four letters or
    more (the phone's `orin` for Orrin; the Merge Captain's verifier, Dec 5: made-up short names lost 44 of 242 cards
    without it). Only for a name against the phone's words (`Heard.holds`); two lines are matched by `alike` alone."""
    return alike(a, b) or (min(len(a), len(b)) >= 4 and _distance(a, b, 1) <= 1)


def overlap(mine: list[str], theirs: list[str]) -> float:
    """The share of `mine` found in `theirs`, each of theirs matched once; (w16) none of no words."""
    if not mine:
        return 0.0
    left, found = list(theirs), 0
    for w in mine:
        for i, t in enumerate(left):
            if alike(w, t):
                found += 1
                del left[i]
                break
    return found / len(mine)


def carries(a_start: float, a_end: float, start: float, end: float) -> bool:
    """Whether two lines are the same speech, not two beside each other: they share at least half of the shorter's
    span, and more than the two recognizers' cut (`EDGE_S`) unless the shorter is that short itself. "Mark that."
    to 19.9 s and a room line from 19.6 s share 0.3 s: beside, not the same."""
    shared = min(a_end, end) - max(a_start, start)
    shorter = min(a_end - a_start, end - start)
    return shared > 0 and shared >= max(0.5 * shorter, min(EDGE_S, shorter))


def covered(start: float, end: float, spans: list[tuple[float, float]]) -> float:
    """The share of [start, end] inside the union of `spans`; a line with no length is covered when it lies in one."""
    if end - start <= 0.05:
        return 1.0 if any(a <= start <= b for a, b in spans) else 0.0
    cut = sorted((max(a, start), min(b, end)) for a, b in spans if b > start and a < end)
    total, reach = 0.0, start
    for a, b in cut:
        a = max(a, reach)
        if b > a:
            total += b - a
            reach = b
    return total / (end - start)


@dataclass
class Said:
    """A line one source carried to the decide path (or, `decided` false, one seen and kept for its links)."""
    source: str
    id: str
    start: float
    end: float
    text: str
    at: str = ""                      # when it was emitted or taken, local ISO 8601
    mine: bool = False                # his words to the app (the desk claimed it): never the room's
    inherited: bool = False           # mine only because it carried a line that was: it makes no other line his
    decided: bool = True
    links: list[str] = field(default_factory=list)   # the other source's lines it was matched with

    @property
    def words(self) -> list[str]:
        return words(self.text)


class Match:
    """What each source decided, and which lines carried the same words."""

    def __init__(self, keep: int = KEEP):
        self.keep = keep
        self.lines: dict[str, list[Said]] = {PHONE: [], ATLAS: []}
        self.by_id: dict[str, Said] = {}

    def seen(self, source: str, start: float, end: float, text: str) -> list[Said]:
        """The other source's decided lines that already carried these words (empty: they are new). The spans are
        widened by `EDGE_S` to judge the cover (the two clocks differ a little), but only lines that are the same
        speech (`carries`) are matched with it: a line beside it (his key ending 0.1 s into a room line) never is."""
        other = self.lines[ATLAS if source == PHONE else PHONE]
        near = [s for s in other if s.decided and s.start - EDGE_S < end + 0.05 and s.end + EDGE_S > start - 0.05]
        if not near:
            return []
        share = covered(start, end, [(s.start - EDGE_S, s.end + EDGE_S) for s in near])
        if share < COVER:
            return []
        theirs = [w for s in sorted(near, key=lambda s: s.start) for w in s.words]
        if overlap(words(text), theirs) < OVERLAP:
            return []
        return [s for s in near if carries(s.start, s.end, start, end)]

    def his(self, source: str, start: float, end: float) -> list[Said]:
        """The other source's lines his words to the app took that are the same speech as this span (`carries`): a
        line holding his words that the other source already acted on (its key is not acted on again). Only lines
        the desk took or a label claimed count, never one that was his only by carrying one of them: no chain."""
        other = self.lines[ATLAS if source == PHONE else PHONE]
        return [s for s in other if s.mine and not s.inherited and carries(s.start, s.end, start, end)]

    def add(self, source: str, line_id: str, start: float, end: float, text: str, *, at: str = "",
            mine: bool = False, inherited: bool = False, seen: list[Said] | None = None) -> Said:
        """A line of `source`: decided, or (`seen` given) matched with those lines and decided no more. `inherited`:
        it is his only because the lines it carried were."""
        said = Said(source, line_id, start, end, text, at, mine, inherited=mine and inherited, decided=not seen,
                    links=[s.id for s in seen or ()])
        for s in seen or ():
            s.links.append(line_id)
        kept = self.lines[source]
        kept.append(said)
        self.by_id[line_id] = said
        while len(kept) > self.keep:
            gone = kept.pop(0)
            self.by_id.pop(gone.id, None)
        return said

    def mine(self, seen: list[Said]) -> bool:
        """Whether lines a later line was matched with were his words to the app (taken or claimed, not inherited)."""
        return any(s.mine and not s.inherited for s in seen)

    def claim(self, ids: list[str]) -> list[Said]:
        """Lines his words to the app claimed (by id, of either source): theirs no more. Returns the other source's
        lines matched with them, claimed with them, that were not claimed already."""
        out: list[Said] = []
        for line_id in ids:
            said = self.by_id.get(line_id)
            if said is None:
                continue
            said.mine, said.inherited = True, False
            for link in said.links:
                other = self.by_id.get(link)
                if other is None:
                    continue
                if not other.mine:
                    out.append(other)
                other.mine, other.inherited = True, False     # the same words, claimed with them
        return out

    def ahead(self) -> list[Said]:
        """The phone's lines decided and the room's that no line of Atlas's carries yet, in order: the room's newest
        words while their audio is still on its way."""
        return [s for s in self.lines[PHONE] if s.decided and not s.mine and not s.links]

    def unclaim(self, line_id: str) -> None:
        """A line given back to the room ("My day." said alone took it, and it was not his)."""
        said = self.by_id.get(line_id)
        if said is not None:
            said.mine = False


def _span(row: dict[str, Any]) -> tuple[float, float] | None:
    start, end = _seconds(row.get("audio_start")), _seconds(row.get("audio_end"))
    return None if start is None or end is None else (start, end)


def restore(rows: list[dict[str, Any]], transcript: list[dict[str, Any]], mine: set[str],
            keep: int = KEEP, given_back: set[str] | None = None) -> Match:
    """A revived session's match, from its words.jsonl rows, its newest transcript lines and the ids of lines his
    words to the app took (session.json's `afterglow_left_out`): a phone line decided before a restart is not
    decided again when Atlas's line for it lands after. `given_back`: lines "My day." took that its read gave back
    (session.json's `given_back`): the room's, whatever else says."""
    given_back = given_back or set()
    match = Match(keep)
    seen_by = {str(r.get("line")): [str(i) for i in r.get("words") or []] for r in rows if r.get("row") == "seen"}
    phone = [r for r in rows if r.get("row") == "words" and r.get("taken") and r.get("id")]
    atlas = [r for r in transcript[-keep:] if r.get("id") and r.get("final", True) and not set_aside(r)]
    for r in sorted(phone + atlas, key=lambda r: str(r.get("at") or r.get("emitted_at") or "")):
        span = _span(r)
        if span is None:
            continue
        line_id = str(r["id"])
        source = PHONE if r.get("row") == "words" else ATLAS
        links = [match.by_id[i] for i in seen_by.get(line_id, []) if i in match.by_id]
        taken = line_id in mine or bool(r.get("mine"))
        match.add(source, line_id, span[0], span[1], str(r.get("text") or ""),
                  at=str(r.get("at") or r.get("emitted_at") or ""),
                  mine=line_id not in given_back and (taken or match.mine(links)),
                  inherited=not taken, seen=links or None)
    return match


class Heard:
    """(d1) What the phone heard: its lines on the record whose words the server kept (taken, or seen against Atlas's
    line for them), the newest `keep`; the furthest audio any of them reached (`reach`); the furthest audio of the
    lines let go to keep it at `keep` (`floor`); and when the newest came (wall seconds). Atlas's names are checked
    against it: one Whisper wrote and the phone did not is not carded."""

    def __init__(self, keep: int = KEEP) -> None:
        self.keep = keep
        self.lines: list[tuple[float, float, list[str]]] = []
        self.reach: float | None = None
        self.floor: float | None = None
        self.came: float | None = None

    def add(self, start: float, end: float, text: str, came: float) -> None:
        self.lines.append((start, end, fpeople.words(text)))
        if len(self.lines) > self.keep:
            gone = self.lines.pop(0)[1]
            self.floor = gone if self.floor is None else max(self.floor, gone)
        self.reach = end if self.reach is None else max(self.reach, end)
        self.came = came if self.came is None else max(self.came, came)

    def live(self, now: float) -> bool:
        """Whether the phone is sending its words: its newest line came within LIVE_S of `now`. Not (an older app,
        FAMILIAR_PHONE_WORDS off, a phone gone quiet): Atlas's names card as they did before d1."""
        return self.came is not None and now - self.came <= LIVE_S

    def judges(self, start: float, now: float) -> bool:
        """Whether the phone's words can judge an Atlas line from `start`: it is sending them (`live`), and none of
        its lines for those seconds was let go (a line Atlas sends long after, as audio held back by a gap comes in,
        that the phone's newer lines pushed past `keep`). Not: the line is read as it was before d1."""
        return self.live(now) and (self.floor is None or self.floor <= start - MARGIN_S)

    def caught(self, end: float) -> bool:
        """Whether the phone's lines have reached the end of a stretch (within CAUGHT_S): what it heard there, it has
        sent. Until then it may still be on a long sentence (it finalizes at a pause)."""
        return self.reach is not None and self.reach >= end - CAUGHT_S

    def said(self, start: float, end: float) -> list[str]:
        """The phone's words (folded, as `people.words`) of its lines that touch the stretch widened by MARGIN_S."""
        return [w for a, b, ws in self.lines if b > start - MARGIN_S and a < end + MARGIN_S for w in ws]

    def holds(self, start: float, end: float, forms: set[str]) -> bool:
        """Whether the phone's words for the stretch hold any of `forms` (`people.forms`: a first name or a surname is
        enough), each as the two recognizers may write a name (`name_alike`)."""
        said = self.said(start, end)
        return any(name_alike(f, w) for f in forms for w in said)

    @classmethod
    def restore(cls, rows: list[dict[str, Any]], keep: int = KEEP) -> Heard:
        """A revived session's, from its words.jsonl rows that kept their words (a row dropped off the record keeps
        none)."""
        heard = cls(keep)
        for r in rows:
            span = _span(r)
            if r.get("row") != "words" or not isinstance(r.get("text"), str) or span is None:
                continue
            heard.add(span[0], span[1], r["text"], wall(r.get("at")) or 0.0)
        return heard


def echo(text: str, names: list[str]) -> list[str]:
    """(d1) The words of an Atlas line that are words of the names prompt's names (`names`; single letters aside), when
    they are ECHO_MIN or more and over ECHO_SHARE of its words: the line reads as Whisper saying its prompt back on
    noise (two names, a name again and again, names and a stray word). Else none."""
    prompt = {w for n in names for w in fpeople.words(n) if len(w) > 1}
    said = fpeople.words(text)
    hits = [w for w in said if w in prompt]
    return hits if len(hits) >= ECHO_MIN and len(hits) > ECHO_SHARE * len(said) else []


# (d1) Whisper's stock lines: what it writes on noise or near silence, learned from the captions of online videos and
# never said in the room (day one of the event, Dec 4: a sponsor line, a subtitles credit, a thanks for watching and
# a welcome to the video reached the transcript). An Atlas line that is nothing but these (one or more, an opening
# `okay`, `so` or `and` aside) is `stock` (PROTOCOL.md, `transcript`): kept in the transcript as it was heard, marked,
# and neither carded nor read by the agents. A line that only holds one among other words is an ordinary line
# (`Please subscribe to our mailing list for the slides.`). The one list, for every line of Atlas's; each entry a
# pattern over the line folded (`stock_folded`: lower-case letters and digits, words one space apart).
STOCK_LINES = (
    r"(?:thanks|thank you)(?: so much| very much)?(?: all| everyone| everybody| guys)? for watching"
    r"(?: everyone| everybody| guys)?",
    r"(?:please )?(?:like and )?subscribe(?: to (?:my|the|our) channel)?",
    r"(?:don t forget|be sure|make sure) to (?:like and )?subscribe(?: to (?:my|the|our) channel)?",
    r"see you (?:in|on) the next (?:video|one|episode)",
    r"(?:subtitles|captions|transcription|subtitling)(?: [a-z]+)? by (?:the )?amara org(?: community)?",
    r"(?:subtitles|captions) by the(?: [a-z0-9]+){1,4} community",
    r"untertitel(?: [a-z0-9]+){1,8}",
    r"this video (?:was|is) (?:made possible|brought to you|sponsored) by(?: [a-z0-9]+){0,8}",
    r"(?:(?:hello|hi|hey)(?: everybody| everyone| guys| all)? (?:and )?)?welcome (?:back )?to (?:the|this|my|our)"
    r" (?:video|channel)",
)
_STOCK_ONE = "(?:" + "|".join(STOCK_LINES) + ")"
_STOCK_LINE = re.compile(rf"(?:(?:okay|ok|so|and) )?{_STOCK_ONE}(?: {_STOCK_ONE})*")


def stock_folded(text: str) -> str:
    """A line as STOCK_LINES reads it: lower-case letters and digits, every other run of characters one space."""
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def stock(text: str) -> bool:
    """(d1) Whether a line is nothing but Whisper's stock lines (STOCK_LINES), case and punctuation aside."""
    folded = stock_folded(text)
    return bool(folded) and _STOCK_LINE.fullmatch(folded) is not None


def set_aside(row: dict[str, Any]) -> bool:
    """(d1) Whether a transcript row is marked no one's speech (`echo` or `stock`): kept, never read or matched."""
    return bool(row.get("echo") or row.get("stock"))
