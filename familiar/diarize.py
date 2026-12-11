"""Who said what (w13): the speaker of every transcript line, as it is emitted.

Speech-to-text (`familiar.stt`) hands each chunk of audio it transcribes (4 to 12 s, cut at a silence) to the
session's `Diarizer` with the words Whisper timed in it, and gets the chunk back as spans of one voice each. A line
is then the words of one span, so a chunk two people speak in becomes two or more lines.

Inside a chunk. The chunk is embedded (`familiar.voices`) in windows of WIN_S every HOP_S. Windows are grouped by
voice (the two closest groups joined while they are LOCAL close); the voices the session already has that some
window is close to (HINT for an enrolled voice, SAME for one of this session) stand beside those groups, so a second
or two of Atin inside another's speech is found by his voice, not by its difference from theirs. The sequence of
windows is then read once more against all of them with a price on every change of voice (SWITCH), so one odd window
never makes a turn. A run of windows of one voice is a span; its edges fall midway between the windows on either side.

Across the session. Each span is embedded whole and given to the `Roster`: the voices heard so far, each the
seconds-weighted mean of its spans. A span KNOWN close to an enrolled voice (Atin's) is that voice; else SAME close to
a voice of this session, that one; else, when it holds NEW_S of speech, a new voice (`s2`, `s3` ...: Speaker 2, 3);
else it takes the voice it was read as or the voice of the span beside it when it is NEAR that voice, and is no
one's otherwise: a line with no name, never with the wrong one. Two voices that grow MERGE close are one, the later id
giving way.

The numbers are measured in `docs/research/w13-diarize.md` on Atin's own phone sessions and the two fixtures.
Everything here is numpy; the model is only ever reached through the `embed` callables.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from familiar.voices import Voice, unit

RATE = 16000
WIN_S = 1.25       # a window's length
HOP_S = 0.5        # from one window to the next
KNOWN = 0.38       # cosine to an enrolled voice at which a span is that voice
KNOWN_FLOOR = 0.25  # under this to its enrolled voice, a span is not that voice whatever this session's mean says
NEAR = 0.25        # a span too short to tell takes a voice it was read as, or the one beside it, only this close to it
SAME = 0.42        # cosine to a voice of this session at which a span is that voice
LOCAL = 0.40       # two groups of windows of one chunk this close are one voice
HINT = 0.30        # a window this close to an enrolled voice puts that voice among the chunk's candidates
SWITCH = 0.12      # what a change of voice between two windows costs, in cosine
NEW_S = 2.5        # seconds of speech a span needs to start a new voice
VOUCH_S = 1.0      # the shortest stretch whose sound can vouch for its words (`Diarizer.own_words`)
VOUCH = 0.50       # cosine to its voice, and to the rest of its line, at which a stretch's words are that voice's own
FOUNDED = SAME     # ... and the least it may be to the one span that first opened the voice (one span: a lower bar)
# ... and the least the same stretch, heard again without an edge (SLOP), may be to that span. Lower than FOUNDED:
# 1.1 s against one span reads lower than 1.5 s does. Sized on Atlas (`checks/w13_diarize.py edges`, Dec 3): another
# voice's cut stretch read 0.28 at most against the span that opened the neighbour (28 stretches); at 0.42 a voice's
# own second and a half vouched in 4 of 20, at 0.38 in 6, at 0.34 and with no such bar in 7.
FOUNDED_CUT = 0.38
EDGE = int(0.3 * RATE)  # how far a word's timing may run past the span that opened a voice and still be its words
SLOP = int(0.4 * RATE)  # how far speech-to-text may time a word off where the voice changes inside a line: with this
#                         much cut from each side its line has other sound on, a stretch must still be the voice (SAME)
MERGE = 0.55       # two voices of the session this close are one
MERGE_S = 4.0      # ... once each has this much speech
SNAP_S = 0.5       # an edge between two voices moves to the quietest moment this near it, when there is a clear one
SNAP_DIP = 0.35    # ... clear: its level under this share of the level around it
FRAME = 320        # 20 ms, for the speech test
VOICED = 0.3       # the share of a window's frames that must be speech for the window to count

Embed = Callable[[np.ndarray], "np.ndarray | None"]
EmbedMany = Callable[[list[np.ndarray]], list["np.ndarray | None"]]


@dataclass
class Speaker:
    """One voice of the session."""

    id: str                                # `atin` (an enrolled voice's slug) or `s<n>`
    name: str                              # Atin (an enrolled voice's name) or Speaker <n>
    enrolled: np.ndarray | None = None     # the enrolled centroid of a voice Familiar knew before the session
    total: np.ndarray | None = None        # the sum of this session's spans of the voice, each times its seconds
    seconds: float = 0.0                   # speech of this session given to the voice

    def centroid(self) -> np.ndarray | None:
        return unit(self.total) if self.total is not None and self.seconds > 0 else None


@dataclass(frozen=True)
class Span:
    """A stretch of one voice: seconds of stored session audio, and the voice's id (None when it could not be told).
    `adopted`: too short to tell, it took the voice it was read as or the voice beside it. It carries that voice's
    label; its words are no evidence of who that voice is, so they never name it."""

    start: float
    end: float
    speaker: str | None
    adopted: bool = False


class Roster:
    """The voices of one session."""

    def __init__(self, known: Sequence[Voice] = ()) -> None:
        self.speakers: dict[str, Speaker] = {v.slug: Speaker(v.slug, v.name, enrolled=unit(v.centroid)) for v in known}
        self.number = 1 if self.speakers else 0  # the last `s<n>` given: with Atin known, the next voice is Speaker 2
        self.gone: dict[str, str] = {}           # a merged id -> the id that took it

    def name(self, speaker: str | None) -> str | None:
        """The voice's own name: an enrolled voice's, else `Speaker <n>`. A person's name is the server's to give."""
        s = self.speakers.get(self.gone.get(speaker or "", speaker or ""))
        return s.name if s else None

    def resume(self, number: int) -> None:
        """A revived session: its transcript already uses `s2` to `s<number>`, so new voices are numbered after them
        (a voice heard before the restart comes back under a new number, never under someone else's)."""
        self.number = max(self.number, number)

    def heard(self) -> list[Speaker]:
        """The voices that have spoken this session, in the order they first did."""
        return [s for s in self.speakers.values() if s.seconds > 0]

    def match(self, vec: np.ndarray) -> tuple[str | None, float]:
        """The voice `vec` is, and how close: an enrolled voice at KNOWN, else a voice of this session at SAME."""
        v = unit(vec)
        best: tuple[str | None, float] = (None, -1.0)
        for s in self.speakers.values():
            if s.enrolled is not None and float(v @ s.enrolled) > best[1]:
                best = (s.id, float(v @ s.enrolled))
        if best[0] is not None and best[1] >= KNOWN:
            return best
        near: tuple[str | None, float] = (None, -1.0)
        for s in self.speakers.values():
            c = s.centroid()
            if c is None or (s.enrolled is not None and float(v @ s.enrolled) < KNOWN_FLOOR):
                continue
            if float(v @ c) > near[1]:
                near = (s.id, float(v @ c))
        return near if near[0] is not None and near[1] >= SAME else (None, max(best[1], near[1]))

    def hear(self, vec: np.ndarray, seconds: float, likely: str | None = None) -> str | None:
        """Give a span's vector (of `seconds` of speech) to its voice: the one it matches; else `likely`, the voice
        its windows were read as, when the span is too short to start a voice of its own; else a new one. Returns
        the voice's id, or None for a short span that is no one's."""
        sid, _ = self.match(vec)
        if sid is None and seconds < NEW_S:
            sid = likely if likely is not None and self.near(vec, likely) else None
            if sid is None:
                return None
        if sid is None:
            self.number += 1
            sid = f"s{self.number}"
            self.speakers[sid] = Speaker(sid, f"Speaker {self.number}")
        s = self.speakers[sid]
        add = unit(vec) * max(seconds, 0.1)
        s.total = add if s.total is None else s.total + add
        s.seconds += seconds
        return sid

    def near(self, vec: np.ndarray | None, speaker: str) -> bool:
        """Whether `vec` could be the voice `speaker` at all: NEAR to its enrolled centroid, or to its mean."""
        s = self.speakers.get(speaker)
        ref = None if s is None else s.enrolled if s.enrolled is not None else s.centroid()
        return vec is not None and ref is not None and float(unit(vec) @ ref) >= NEAR

    def candidates(self, vectors: Sequence[np.ndarray | None]) -> list[tuple[str, np.ndarray]]:
        """The voices the session has that some window of a chunk is close to, as (id, the vector to read windows
        against): an enrolled voice at HINT to its enrolled centroid, a voice of this session at SAME to its mean."""
        got = [v for v in vectors if v is not None]
        out: list[tuple[str, np.ndarray]] = []
        if not got:
            return out
        stack = np.stack(got)
        for s in self.speakers.values():
            ref, bar = (s.enrolled, HINT) if s.enrolled is not None else (s.centroid(), SAME)
            if ref is not None and float((stack @ ref).max()) >= bar:
                out.append((s.id, ref))
        return out

    def settle(self) -> list[tuple[str, str]]:
        """Join voices that have grown into one: each (id that goes, id that stays). An enrolled voice always stays;
        of two others the one heard first does."""
        merged: list[tuple[str, str]] = []
        again = True
        while again:
            again = False
            order = list(self.speakers.values())
            for i, a in enumerate(order):
                for b in order[i + 1:]:
                    if b.enrolled is not None or min(a.seconds, b.seconds) < MERGE_S:
                        continue
                    cb = b.centroid()
                    if a.enrolled is not None:
                        close = cb is not None and float(cb @ a.enrolled) >= KNOWN
                    else:
                        ca = a.centroid()
                        close = ca is not None and cb is not None and float(ca @ cb) >= MERGE
                    if not close:
                        continue
                    a.total = b.total if a.total is None else a.total + b.total
                    a.seconds += b.seconds
                    # `gone` first: a reader on another thread then never finds the voice in neither
                    self.gone = {k: (a.id if v == b.id else v) for k, v in self.gone.items()} | {b.id: a.id}
                    del self.speakers[b.id]
                    merged.append((b.id, a.id))
                    again = True
                    break
                if again:
                    break
        return merged


# --- inside one chunk --------------------------------------------------------------------------------------------

def voiced(samples: np.ndarray) -> float:
    """The share of 20 ms frames of `samples` that hold speech, by level against the stretch's own noise floor."""
    n = len(samples) // FRAME
    if n == 0:
        return 0.0
    rms = np.sqrt(np.mean(samples[: n * FRAME].reshape(n, FRAME) ** 2, axis=1))
    return float(np.mean(rms > 0.006))


def windows(count: int) -> list[tuple[int, int]]:
    """The windows of a chunk of `count` samples, as (first sample, end): WIN_S long every HOP_S, the last one
    ending with the chunk. A chunk shorter than a window is one window."""
    win, hop = int(WIN_S * RATE), int(HOP_S * RATE)
    if count <= win:
        return [(0, count)]
    starts = list(range(0, count - win + 1, hop))
    if starts[-1] + win < count:
        starts.append(count - win)
    return [(s, s + win) for s in starts]


def group(vectors: list[np.ndarray | None]) -> list[np.ndarray]:
    """The voices among a chunk's windows: each window its own group, then the two closest groups joined while their
    means are LOCAL close. Returns the groups' unit means, the largest group first."""
    sums = [np.array(v, dtype=np.float64) for v in vectors if v is not None]
    sizes = [1] * len(sums)
    while len(sums) > 1:
        means = np.stack([unit(s) for s in sums])
        sim = means @ means.T
        np.fill_diagonal(sim, -1.0)
        i, j = np.unravel_index(int(np.argmax(sim)), sim.shape)
        if sim[i, j] < LOCAL:
            break
        sums[i] = sums[i] + sums[j]
        sizes[i] += sizes[j]
        del sums[j], sizes[j]
    return [unit(sums[k]) for k in sorted(range(len(sums)), key=lambda k: -sizes[k])]


def decode(vectors: list[np.ndarray | None], groups: list[np.ndarray]) -> list[int]:
    """The group of every window, read as one sequence: the path that is closest to its windows in all, less SWITCH
    for every change of group. A window with no vector (no speech) favours no group."""
    n, k = len(vectors), len(groups)
    if k <= 1:
        return [0] * n
    means = np.stack(groups)
    emit = np.stack([means @ v if v is not None else np.zeros(k) for v in vectors])
    score = emit[0].copy()
    back = np.zeros((n, k), dtype=int)
    for t in range(1, n):
        stay = score
        move = score.max() - SWITCH
        back[t] = np.where(stay >= move, np.arange(k), int(score.argmax()))
        score = np.maximum(stay, move) + emit[t]
    path = [int(score.argmax())]
    for t in range(n - 1, 0, -1):
        path.append(int(back[t][path[-1]]))
    return path[::-1]


def runs(labels: list[int], bounds: list[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    """The stretches of one group in a chunk of `count` samples, as (first sample, end): a change of group between
    two windows falls midway between their middles."""
    out: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(labels)):
        if labels[i] != labels[i - 1]:
            edge = (sum(bounds[i - 1]) + sum(bounds[i])) // 4
            out.append((start, edge))
            start = edge
    out.append((start, count))
    return out


def snap(samples: np.ndarray, edges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """`runs`' stretches with each inner edge moved to the quietest 50 ms within SNAP_S of it, when that moment is
    clearly a pause (its level under SNAP_DIP of the middle level around the edge): a change of voice mostly falls in
    one, and a line is then cut between words."""
    if len(edges) < 2 or SNAP_S <= 0:
        return edges
    step = RATE // 100
    n = len(samples) // step
    level = np.sqrt(np.mean(samples[: n * step].reshape(n, step) ** 2, axis=1))
    smooth = np.convolve(level, np.ones(5) / 5, mode="same")
    reach = int(SNAP_S * 100)
    cuts = []
    for (_, edge), (_, nxt) in zip(edges, edges[1:], strict=False):
        k = edge // step
        lo, hi = max(0, k - reach), min(n, k + reach + 1)
        if hi - lo < 3:
            cuts.append(edge)
            continue
        quiet = lo + int(np.argmin(smooth[lo:hi]))
        moved = quiet * step if smooth[quiet] < SNAP_DIP * float(np.median(smooth[lo:hi])) else edge
        cuts.append(min(max(moved, (cuts[-1] if cuts else 0) + step), nxt - step))
    starts = [0] + cuts
    return [(a, b) for a, b in zip(starts, cuts + [edges[-1][1]], strict=True)]


def _firsts(labels: list[int]) -> list[int]:
    """The label of each run of `labels`, in order."""
    return [x for i, x in enumerate(labels) if i == 0 or x != labels[i - 1]]


class Diarizer:
    """One session's voices, and the spans of each chunk. `spans` blocks on the model: call it off the event loop."""

    def __init__(self, embed: Embed, known: Sequence[Voice] = (), embed_many: EmbedMany | None = None) -> None:
        self.embed = embed
        self.embed_many = embed_many or (lambda clips: [embed(c) for c in clips])
        self.roster = Roster(known)
        self.merged: list[tuple[str, str]] = []  # voices joined since the caller last took them: (gone, stays)
        self.founded: dict[str, np.ndarray] = {}  # each voice of the session as the span that first opened it sounded
        self.opened: dict[str, tuple[int, int]] = {}  # the voices the last chunk opened: that span's samples
        self.before: dict[str, np.ndarray] = {}  # each voice as it stood before the chunk `spans` read last

    def take_merged(self) -> dict[str, str]:
        """The voices joined since the last call, as {id that went: id that stays}, each resolved to the id that
        stands now."""
        taken: list[tuple[str, str]] = []
        while self.merged:                               # one at a time: `spans` may add from the voice thread
            taken.append(self.merged.pop(0))
        return {gone: self.roster.gone.get(stays, stays) for gone, stays in taken}

    def spans(self, samples: np.ndarray, start: float) -> list[Span]:
        """The chunk `samples` (float32, 16 kHz, beginning at `start` seconds of stored session audio) as spans of one
        voice each, in order, covering it whole. Adjacent spans share a voice only where one of them took it from
        the other (`Span.adopted`): that one stays a span of its own."""
        count = len(samples)
        if count == 0:
            return []
        self.before = {s.id: c for s in self.roster.speakers.values() if (c := s.centroid()) is not None}
        had = set(self.roster.speakers)
        self.opened = {}
        bounds = windows(count)
        clips = [samples[a:b] for a, b in bounds]
        speech = [voiced(c) >= VOICED for c in clips]
        got = iter(self.embed_many([c for c, ok in zip(clips, speech, strict=True) if ok]))
        vectors = [next(got) if ok else None for ok in speech]
        known = self.roster.candidates(vectors)
        states = [ref for _, ref in known] + [g for g in group(vectors)
                                              if all(float(g @ ref) < LOCAL for _, ref in known)]
        labels = decode(vectors, states)
        found: list[tuple[int, int, str | None, bool]] = []
        vecs: list[np.ndarray | None] = []
        for (a, b), label in zip(snap(samples, runs(labels, bounds, count)), _firsts(labels), strict=True):
            clip = samples[a:b]
            seconds = voiced(clip) * (b - a) / RATE
            vec = self.embed(clip) if seconds > 0 else None
            likely = known[label][0] if label < len(known) else None
            vecs.append(vec)
            # its own voice: it matches one, or holds enough speech to start one; else whatever it gets is taken
            own = vec is not None and (seconds >= NEW_S or self.roster.match(vec)[0] is not None)
            sid = self.roster.hear(vec, seconds, likely) if vec is not None else None
            if sid is not None and sid not in had and sid not in self.founded:
                self.founded[sid] = unit(vec)                # a new voice: this span is all that is known of it
                self.opened[sid] = (a, b)
            found.append((a, b, sid, sid is not None and not own))
        self.merged.extend(self.roster.settle())
        named = [(a, b, self.roster.gone.get(s, s) if s else None, taken) for a, b, s, taken in found]
        told = [s for _, _, s, _ in named]
        for i, (a, b, s, _) in enumerate(named):
            if s is not None:
                continue
            # A span too short to tell takes the voice beside it when it could be that voice (a stretch with no
            # speech takes it as it is); else it stays no one's: a line with no name, never with the wrong one.
            beside = [told[j] for j in (i - 1, i + 1) if 0 <= j < len(told) and told[j] is not None]
            voice = next((v for v in beside if vecs[i] is None or self.roster.near(vecs[i], v)), None)
            named[i] = (a, b, voice, voice is not None)
        out: list[Span] = []
        for a, b, s, taken in named:
            if out and out[-1].speaker == s and out[-1].adopted == taken:
                out[-1] = Span(out[-1].start, round(start + b / RATE, 3), s, taken)
            else:
                out.append(Span(round(start + a / RATE, 3), round(start + b / RATE, 3), s, taken))
        return out


    def own_words(self, samples: np.ndarray, voice: str, stretch: tuple[int, int], line: tuple[int, int]) -> bool:
        """Whether the `stretch` of the chunk `samples` (sample indices, inside its `line`) is heard as `voice` by
        its own sound: what lets the words in it say who the voice is. A span is given its voice whole, so a second
        of someone else at its edge goes with it; this hears that second alone. The stretch (VOUCH_S of sound at
        least) must be VOUCH close to the voice as it stood before this chunk and to the rest of its line (VOUCH_S
        at least), each where there is one, and never further than FOUNDED from the span that first opened the
        voice, which a newcomer taken into the voice since has not changed. A voice this chunk opened has nothing
        before it: only the span that opened it may speak for it (it is all the session has heard of the voice),
        never a later span the chunk gave it, and the rest of the line is then the rest of that span's sound,
        whether speech-to-text wrote words for it or not (another person's wordless seconds ahead of a newcomer's
        `Hi, I'm ...` make one span). A voice the session never opened is vouched for by nothing."""
        a, b = (max(0, min(len(samples), int(x))) for x in stretch)
        la, lb = (max(0, min(len(samples), int(x))) for x in line)
        la, lb = min(la, a), max(lb, b)
        if b - a < VOUCH_S * RATE:
            return False
        voice = self.roster.gone.get(voice, voice)        # of two voices joined, the one heard first stays
        refs: list[np.ndarray] = []
        if voice in self.before:
            refs.append(self.before[voice])
        elif voice in self.opened:
            first, last = self.opened[voice]
            if a < first - EDGE or b > last + EDGE:
                return False
            la, lb = min(la, first), max(lb, last)            # all of that span's sound, words in it or not
        else:
            return False
        if (a - la) + (lb - b) >= VOUCH_S * RATE:
            rest = self.embed(np.concatenate([samples[la:a], samples[b:lb]]))
            if rest is not None:
                refs.append(unit(rest))
        vec = self.embed(samples[a:b])
        if vec is None:
            return False
        vec = unit(vec)
        if voice in self.founded and float(vec @ self.founded[voice]) < FOUNDED:
            return False
        if any(float(vec @ ref) < VOUCH for ref in refs):
            return False
        # Speech-to-text times a word a few tenths of a second off where the voice changes, so the stretch may begin
        # in the last of the voice before it, or end in the first of the one after, and that much of the neighbour
        # could lift a newcomer's words over the bar. So it is heard again without each such edge, and what is left
        # must still be the voice by the bar a span is (SAME), which a voice the model can tell apart is not.
        # Measured on Atlas (`checks/w13_diarize.py`, and its `edges`): of the 9 own stretches in 20 that vouch whole,
        # the bar VOUCH on the cuts would leave 2 and SAME leaves 7; asking the cuts about the span that opened the
        # voice as well leaves 6 at its own bar (FOUNDED_CUT; 4 when that bar was SAME). The other voice's cut stretch
        # reads 0.24 at most to the voice and 0.28 at most to the span that opened it, and none of 28 vouches.
        for x, y in ([(a + SLOP, b)] if a > la else []) + ([(a, b - SLOP)] if b < lb else []):
            cut = self.embed(samples[x:y])
            if cut is None:
                return False
            cut = unit(cut)
            if voice in self.founded and float(cut @ self.founded[voice]) < FOUNDED_CUT:
                return False                              # a voice that took someone in: its first span still tells
            if any(float(cut @ ref) < SAME for ref in refs):
                return False
        return True


@dataclass
class Piece:
    """Words of one voice: what becomes one transcript line."""

    text: str
    start: float
    end: float
    speaker: str | None
    words: list[dict[str, Any]] = field(default_factory=list)
    adopted: bool = False                  # its span took its voice from a neighbour (`Span.adopted`)


def pieces(words: Sequence[dict[str, Any]], spans: Sequence[Span]) -> list[Piece]:
    """The words (`{"word", "start", "end"}`, seconds of stored session audio, in order) cut into pieces of one voice
    each: a word belongs to the span its middle falls in (the nearest span when it falls in none). Words of a span
    that took its voice from a neighbour are a piece of their own."""
    out: list[Piece] = []
    for w in words:
        text = str(w.get("word", ""))
        if not text.strip():
            continue
        a, b = float(w["start"]), float(w["end"])
        mid = (a + b) / 2
        span = next((s for s in spans if s.start <= mid < s.end), None)
        if span is None and spans:
            span = min(spans, key=lambda s: min(abs(mid - s.start), abs(mid - s.end)))
        speaker, taken = (span.speaker, span.adopted) if span else (None, False)
        if out and out[-1].speaker == speaker and out[-1].adopted == taken:
            out[-1].text += text
            out[-1].end = max(out[-1].end, b)
            out[-1].words.append(dict(w))
        else:
            out.append(Piece(text, a, b, speaker, [dict(w)], taken))
    for p in out:
        p.text = " ".join(p.text.split())
    return [p for p in out if p.text]
