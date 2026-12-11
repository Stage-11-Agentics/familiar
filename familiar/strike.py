"""(d3) Strike the last minute: at Atin's word, the last minute of the open session is removed everywhere Familiar
keeps it (PROTOCOL.md, "D3: strike the last minute").

A speaker may ask that something just said be cut, and the operator may want the last 60 seconds deleted; Familiar
could not do it. Now his ask, said to an agent by name or typed, is taken before the
desk and before any model: the span (`span`) goes from the session's files (`strike_folder`: its lines, its audio,
zeroed in place, and what the listener, the cards, MORE, the digest, the ledger and the marks drew from it), from the
server's memory and the phone's (the server's part), and from the live copy in the archive (the next copy rewrites
every file). Deletion at his word only, of that span only: nothing else is ever removed.

FAMILIAR_STRIKE: `on` (or `1`, `yes`, `true`); unset or anything else is off, and every line goes on as before.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from familiar import energy as fenergy
from familiar import wake as fwake
from familiar.store import (
    AUDIO,
    CARDS,
    DECISIONS,
    EVENTS,
    FEEDBACK_ITEMS,
    MARKS,
    MORE_ANSWERS,
    PHONE_WORDS,
    PROPOSALS,
    REQUESTS,
    TRANSCRIPT,
    UNSHOWN,
    folder_lock,
    rows_lock,
)

SWITCH = "FAMILIAR_STRIKE"
DEFAULT_S = 60.0          # "delete that", "strike the last minute"
MAX_S = 300.0             # the most one ask strikes: "the last ten minutes" strikes five, and the answer says so
AHEAD_S = 5.0             # (N2) a spoken ask the phone heard further than this past the audio stored waits for Atlas
RATE = 16000              # samples a second in audio.pcm (s16le mono)
EVENT = "strike"          # its event in events.jsonl, and its message to the phone
KEPT_KINDS = frozenset({"day"})   # cards that never read the room: his day's schedule
STRUCK_ROWS = "struck_rows"       # session.json: rows removed, by id kind, so a restarted server never reuses an id
STRIKES = "strikes"               # session.json: the spans struck, [start, end] in audio seconds

# Files of the session folder the strike reads beyond the store's own names.
MET, PROMISES, LEDGER = "met.jsonl", "promises.jsonl", "ledger.jsonl"
LEAVE, LEAVE_PENDING = "leave.jsonl", "leave_pending.jsonl"
CONVERSE, DIGEST, DIGEST_MD = "converse.jsonl", "digest.jsonl", "digest.md"
ENERGY = fenergy.ENERGY_FILE


def on() -> bool:
    """Whether FAMILIAR_STRIKE is on."""
    return (os.environ.get(SWITCH) or "").strip().lower() in ("on", "1", "yes", "true")


# --- the ask -------------------------------------------------------------------------------------------------------

VERB = r"(?:delete|strike|cut|erase|remove|scrub|scratch|wipe|forget|drop)"
NUMBER = {"a": 1.0, "an": 1.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0, "ten": 10.0,
          "fifteen": 15.0, "twenty": 20.0, "thirty": 30.0, "forty": 40.0, "forty-five": 45.0, "fifty": 50.0,
          "sixty": 60.0, "ninety": 90.0, "half a": 0.5, "a half": 0.5}
_COUNT = r"\d+(?:\.\d+)?|" + "|".join(sorted((re.escape(k) for k in NUMBER), key=len, reverse=True))
DURATION = (rf"(?:the\s+|that\s+)?(?:last|past|previous)\s+(?:(?P<n>{_COUNT})\s+)?"
            r"(?P<unit>seconds?|secs?|minutes?|mins?)")
THAT = (r"(?:that|this|it|all\s+(?:of\s+)?that|that\s+(?:story|bit|part|minute|last\s+bit)|"
        r"what\s+(?:he|she|they|i|we|you)\s+(?:just\s+)?said)")
POLITE = r"(?:(?:please|now|just|kindly)\s+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:please\s+)?"
TAIL = (r"(?:\s+(?:of\s+(?:audio|the\s+audio|the\s+recording|recording)|from\s+(?:the\s+)?(?:record|recording|"
        r"transcript|audio)|for\s+me|please|now|right\s+now|thanks|thank\s+you))*")
# The whole ask, as a line of its own (typed) or as his words to an agent by name (spoken).
ASK = re.compile(rf"^\s*{POLITE}(?P<verb>{VERB})\s+(?:{DURATION}|(?P<that>{THAT})){TAIL}\s*[.!?]*\s*$", re.I)
# An ask with an explicit span, anywhere in a line that names an agent, the name mid-sentence and no "hey": "Could
# you, Phosphor, go ahead and erase the last 45 seconds of the recording."
SPAN_ASK = re.compile(rf"\b(?P<verb>{VERB})\s+{DURATION}", re.I)
NEGATED = re.compile(r"\b(?:don't|do\s+not|never|not|no\s+need\s+to|won't|can't|cannot|shouldn't)\s+(?:\w+\s+){0,2}$",
                     re.I)
# (Merge, train 91, item 2) A question about deleting, not an ask to: "Hey Familiar, how do I delete the last minute?"
QUESTION = re.compile(r"\b(?:how|what|why|when|where|which)\s+(?:do|does|did|can|could|should|would|is|are|to)\b|"
                      r"\b(?:can|could|should|do|may|might)\s+i\b|\bis\s+(?:it|there)\s+(?:a\s+way|possible)\b", re.I)
LEAD = frozenset("oh okay ok so um uh hmm well yeah yes alright right now and also just hey hi hay please".split())
WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")
SENTENCE = re.compile(r"[^.!?…]+(?:[.!?…]+[\"'”’)]*|$)")


def _seconds(m: re.Match) -> float:
    if m.groupdict().get("that"):
        return DEFAULT_S
    unit = (m.group("unit") or "").lower()
    n_text = (m.group("n") or "").lower()
    try:
        n = float(n_text) if n_text and n_text[0].isdigit() else NUMBER.get(n_text, 1.0)
    except ValueError:
        n = 1.0
    s = n * (60.0 if unit.startswith("min") else 1.0)
    return s if s > 0 else DEFAULT_S


@dataclass(frozen=True)
class Ask:
    """His ask to strike: the seconds asked for (`DEFAULT_S` for "that"; at most `MAX_S` taken), and how it came."""

    seconds: float
    source: str           # `spoken` or `typed`

    @property
    def taken(self) -> float:
        return min(self.seconds, MAX_S)


def typed(text: str) -> Ask | None:
    """A typed line that is an ask to strike and nothing else ("delete that", "strike the last two minutes"), or
    None. A longer line is the agent's, as before."""
    m = ASK.match(_plain(text or ""))
    return Ask(_seconds(m), "typed") if m else None


def spoken(text: str) -> Ask | None:
    """A final line that asks an agent, by name, to strike, or None: his words to it are the whole ask ("Hey Familiar,
    delete that.", "GregorOvich, strike the last minute.", "Delete that, Familiar."), or the line names an agent and
    asks to delete an explicit span ("Could you, Phosphor, erase the last 45 seconds?"). A name that is
    talked about ("I said hey Familiar, delete that"), or an ask that is negated, is none."""
    text = _plain(text or "")
    names = _names(text)
    if not names:
        return None
    for start, end in names:
        sentence = next(((a, b) for a, b in _sentences(text) if a <= start < b), (0, len(text)))
        before, after = text[sentence[0]:start], text[end:sentence[1]]
        if _reported(text[:start]):
            continue
        clause = before[max(before.rfind(c) for c in ",;:–—") + 1:]
        lead = [w.lower() for w in WORD.findall(clause)]
        if all(w in LEAD for w in lead):                  # the name opens its clause: his words to it follow
            m = ASK.match(after.lstrip(" ,:;-–—"))
            if m:
                return Ask(_seconds(m), "spoken")
        if not after.strip(" .!?…"):                      # "Delete that, Familiar." : his words before the name
            m = ASK.match(before.rstrip(" ,:;-–—") + ".")
            if m:
                return Ask(_seconds(m), "spoken")
    for m in SPAN_ASK.finditer(text):                     # a span asked for, anywhere in a line naming an agent
        sentence = next((text[a:m.start()] for a, b in _sentences(text) if a <= m.start() < b), text[:m.start()])
        if not NEGATED.search(text[:m.start()]) and not _reported(text[:m.start()]) and not QUESTION.search(sentence):
            return Ask(_seconds(m), "spoken")
    return None


def _plain(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def _sentences(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in SENTENCE.finditer(text) if m.group().strip()]


def _names(text: str) -> list[tuple[int, int]]:
    """Where an agent's name stands in `text` (one word, or "Gregor Ovich" as two), as (start, end)."""
    words = list(WORD.finditer(text))
    out: list[tuple[int, int]] = []
    for i, w in enumerate(words):
        if fwake.name_of(w.group()) is not None:
            out.append((w.start(), w.end()))
        elif i + 1 < len(words) and not text[w.end():words[i + 1].start()].strip(" -") and fwake.name_of(
                w.group() + words[i + 1].group(), joined=True) is not None:
            out.append((w.start(), words[i + 1].end()))
    return out


def _reported(before: str) -> bool:
    """Whether what follows is reported speech or a mention: after a quotation mark or a word like "said"."""
    tail = before.rstrip()
    if tail.endswith(tuple(fwake.QUOTES)):
        return True
    words = [w.lower() for w in WORD.findall(before)][-3:]
    return any(w in fwake.REPORTING and not (w == "go" and words[i + 1:i + 2] == ["ahead"])   # "go ahead and"
               for i, w in enumerate(words))


# --- the span ------------------------------------------------------------------------------------------------------

def span(lines: Iterable[dict[str, Any]], back_from: float, stored_end: float, seconds: float) -> tuple[float, float]:
    """The span to strike, in seconds of stored audio: `seconds` back from `back_from` (the ask's start, or the audio
    stored when a typed ask came), through `stored_end`; widened to the start of any line it cuts, so a line goes
    whole with its audio, and *(the stack verifier, on 5a)* to the end of one its end cuts, so no line's text goes
    while the audio after its end stays."""
    end = max(stored_end, back_from)
    start = max(0.0, back_from - seconds)
    for r in lines:
        a, b = _f(r.get("audio_start")), _f(r.get("audio_end"))
        if a is not None and b is not None and a < start < b:
            start = a
        if a is not None and b is not None and a < end < b:
            end = b
    return start, end


def overlaps(row: dict[str, Any], start: float, end: float) -> bool:
    """Whether a row's audio (`audio_start`, `audio_end`) reaches into the span."""
    a, b = _f(row.get("audio_start")), _f(row.get("audio_end"))
    if a is None or b is None:
        return False
    return b > start and a < end


ARRIVALS_KEPT = 4000      # audio arrivals remembered (0.2 s frames: over ten minutes, twice the most one ask strikes)


def began(arrivals: Iterable[tuple[float, int]], start: float, rate: float, stored: float,
          lines: Iterable[dict[str, Any]], now: dt.datetime | None = None) -> dt.datetime:
    """When the span's first audio reached the server (wall time, aware): nothing shown before that can have been
    drawn from it, however fast the audio came (a phone's backlog). `arrivals`: (wall seconds, the sample each
    reached), oldest first. With none that reaches back to `start` (a revived session), the latest time it can have
    begun: now less the audio since, or a struck line's own time less its audio after `start`, whichever is earlier."""
    first, before = start * rate, False
    if first <= 0:                                        # from the session's first second: all it showed
        return dt.datetime.fromtimestamp(0).astimezone()
    for at, upto in arrivals:
        if upto > first:
            if before:                                    # the stretch that came just before ended at or before it
                return dt.datetime.fromtimestamp(at).astimezone()
            break
        before = True
    now = now or dt.datetime.now().astimezone()
    since = now - dt.timedelta(seconds=max(0.0, stored - start))
    for r in lines:
        t = wall(r.get("emitted_at"))
        if t is not None and overlaps(r, start, stored):
            since = min(since, t - dt.timedelta(seconds=max(0.0, float(r.get("audio_end") or 0) - start)))
    return since


def ended(arrivals: Iterable[tuple[float, int]], end: float, rate: float, stored: float,
          now: dt.datetime | None = None) -> dt.datetime:
    """*(Astra on 69f400eb, item 4)* When audio past the span's end first reached the server (wall time, aware). A
    line he typed reaches the server after the audio before it and before the audio after it (the phone's barrier),
    so one that came before then was typed inside the span, and one after it was not. None past the end yet (nothing
    recorded since): now. Not known (a revived session, or that stretch no longer kept): now less the audio since."""
    last, before = end * rate, False
    now = now or dt.datetime.now().astimezone()
    for at, upto in arrivals:
        if upto > last:
            if before:
                return dt.datetime.fromtimestamp(at).astimezone()
            break
        before = True
    else:
        if before:
            return now
    return now - dt.timedelta(seconds=max(0.0, stored - end))


def spans_of(meta: dict[str, Any]) -> list[tuple[float, float]]:
    """The spans session.json says were struck, as (start, end) in audio seconds."""
    out = []
    for x in meta.get(STRIKES) or []:
        a, b = (_f(x.get("from")), _f(x.get("to"))) if isinstance(x, dict) else (None, None)
        if a is not None and b is not None:
            out.append((a, b))
    return out


def within(spans: Iterable[Iterable[float]], a: float, b: float) -> bool:
    """Whether audio from `a` to `b` reaches into any struck span."""
    return any(b > s and a < e for s, e in spans)


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def wall(v: Any) -> dt.datetime | None:
    """A row's local ISO 8601 time, aware, or None."""
    if not isinstance(v, str) or not v:
        return None
    try:
        t = dt.datetime.fromisoformat(v)
    except ValueError:
        return None
    return t if t.tzinfo is not None else t.astimezone()


# --- the session's files ---------------------------------------------------------------------------------------------

@dataclass
class Struck:
    """What a strike removed: the span, the ids of the lines, phone lines and cards (the phone removes its copies of
    them), and the rows removed or cleared, by file. `ids` counts the rows removed by id kind (t, c, e, p, w)."""

    start: float
    end: float
    lines: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    cards: list[str] = field(default_factory=list)
    says: list[str] = field(default_factory=list)
    files: dict[str, int] = field(default_factory=dict)
    ids: dict[str, int] = field(default_factory=dict)
    refs: list[str] = field(default_factory=list)      # the phone's refs of the typed lines struck
    audio_s: float = 0.0
    gone: list[dict[str, Any]] = field(default_factory=list)   # in memory only: the transcript rows, to forget
    gone_at: list[str] = field(default_factory=list)   # the struck lines' `emitted_at` (a digest's `read` names them)
    marked: list[str] = field(default_factory=list)    # the HIGHLIGHT presses the strike changes, by `at`
    mores: list[str] = field(default_factory=list)     # (N3g) the cards kept whose MORE answers it takes, by card id

    def tally(self, name: str, n: int) -> None:
        if n:
            self.files[name] = self.files.get(name, 0) + n


def read_rows(path: Path) -> list[dict[str, Any]]:
    """A JSONL file's rows (a line that does not read is kept as it is, as a string)."""
    out: list[Any] = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    out.append(line.rstrip("\n"))
    except FileNotFoundError:
        return []
    return out


TAIL_WAIT_S = 0.02        # how long a last row without its line break is waited for (a writer midway through it)
STRIKE_LOCK_S = 1.0       # (Astra on 1a756d96, item 11) how long a rewrite waits for its file's lock, on the loop


def _rows_from(path: Path, offset: int, whole: bool = False) -> tuple[list[Any], int]:
    """A JSONL file's rows from byte `offset` on (as `read_rows` reads them), and the offset after them. A last row
    without its line break is waited for, TAIL_WAIT_S at most (another writer midway through it); then *(Astra on
    1a756d96, item 11)* with `whole` it is left for a later read (the offset stops before it: a writer paused midway
    is never copied as a fragment), else taken as it is (read under the file's locks, no writer is midway: a row torn
    by a crash)."""
    deadline = time.monotonic() + TAIL_WAIT_S
    while True:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read()
        if not data or data.endswith(b"\n") or time.monotonic() >= deadline:
            break
        time.sleep(0.002)
    if whole and data and not data.endswith(b"\n"):
        data = data[:data.rfind(b"\n") + 1]
    out: list[Any] = []
    for line in data.decode("utf-8").split("\n"):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append(line)
    return out, offset + len(data)


def rewrite(path: Path, edit: Callable[[dict[str, Any]], dict[str, Any] | None]) -> int:
    """Rewrite a JSONL file through `edit` (a row, the row changed, or None to remove it), whole and atomically
    (written beside it, fsynced, renamed over it); the file is left alone when nothing changes. Returns the rows
    removed or changed.

    *(Merge's verifier, train 91, item 7)* A row another writer appends meanwhile is not lost with the old file: the
    digest's clock appends to requests.jsonl on its own thread (`conversations.keep`, `Digests.failed`), and a hand-run
    `familiar conversations --write` is another process. Once the new file is written, the rows the old one gained
    since it was read go through `edit` and onto the new one, until it gains no more. *(Astra on 9ea22921, item 10)*
    The last look and the rename are under the file's `store.rows_lock`, which every append in this process takes
    (`store.append_jsonl`, `conversations._append`): a thread's row waits for the new file. Only another process's
    append in the microseconds between that last look and the rename stays open (the strike's own read and write of
    the file took up to 75 ms on Atlas at a full day's size: `scripts/strike-bench`). *(Astra on 1a756d96, item 11)*
    Every read before them takes whole rows only (a writer paused midway through one is read once it is whole), and
    the last look and the rename are also under its folder's `flock` (`store.folder_lock`), which every append takes
    in every process before it opens the file (`store.append_jsonl`): another process's row waits for the new file.
    That lock is waited for STRIKE_LOCK_S at most, never stalling the server's loop: OSError then, and the strike's
    retry writes it later."""
    try:
        rows, upto = _rows_from(path, 0, whole=True)
    except FileNotFoundError:
        return 0
    if not rows:
        return 0
    changed = 0

    def edited(rows: list[Any]) -> list[Any]:
        nonlocal changed
        out: list[Any] = []
        for r in rows:
            if not isinstance(r, dict):
                out.append(r)
                continue
            new = edit(r)
            if new is None or new != r:
                changed += 1
            if new is not None:
                out.append(new)
        return out

    def write(f: Any, rows: list[Any]) -> None:
        for r in rows:
            f.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n")
        f.flush()
        os.fsync(f.fileno())

    out = edited(rows)
    if not changed:
        return 0
    tmp = path.with_name(path.name + ".strike.tmp")

    def catch_up(f: Any, whole: bool = True) -> None:     # what was appended meanwhile, by the same rule
        nonlocal upto
        while True:
            more, upto_now = _rows_from(path, upto, whole)
            if upto_now == upto:
                return
            upto = upto_now
            write(f, edited(more))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            write(f, out)
            catch_up(f)
            with rows_lock(path), folder_lock(path, STRIKE_LOCK_S) as held:   # (items 10 and 11) no row of a
                if not held:                                  # thread's or another process's between the last look
                    raise OSError(f"{path.parent.name} is held by another writer")   # and the rename
                catch_up(f, whole=False)
                os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return changed


def zero_audio(path: Path, start: float, end: float, rate: int = RATE) -> float:
    """Overwrite the stored audio from `start` to `end` (seconds) with silence, in place: the file keeps its length,
    so every place in it, and the phone's clock, still hold. Returns the seconds zeroed."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return 0.0
    a = max(0, int(start * rate)) * 2
    b = min(size, int(-(-end * rate // 1)) * 2)
    if b <= a:
        return 0.0
    with open(path, "r+b") as f:
        f.seek(a)
        left = b - a
        chunk = b"\0" * min(left, 1 << 20)
        while left > 0:
            n = min(left, len(chunk))
            f.write(chunk[:n])
            left -= n
        f.flush()
        os.fsync(f.fileno())
    return (b - a) / 2 / rate


def zero_new(pcm: bytes, first_sample: int, spans: Iterable[Iterable[float]], rate: int = RATE) -> bytes:
    """Audio about to be stored from `first_sample` on, with any part inside a struck span made silence (audio the
    phone sends late, from inside a span already struck)."""
    n = len(pcm) // 2
    out: bytearray | None = None
    for s, e in spans:
        a = max(int(s * rate), first_sample)
        b = min(int(-(-e * rate // 1)), first_sample + n)
        if b > a:
            if out is None:
                out = bytearray(pcm)
            out[(a - first_sample) * 2:(b - first_sample) * 2] = bytes((b - a) * 2)
    return pcm if out is None else bytes(out)


def _ids(value: Any) -> set[str]:
    """The line ids a row's lists name: each `{id}` in a list, or each string of a list of ids."""
    out: set[str] = set()
    if isinstance(value, dict) and value.get("id") is not None:
        out.add(str(value["id"]))
    elif isinstance(value, list):
        for x in value:
            if isinstance(x, dict) and x.get("id") is not None:
                out.add(str(x["id"]))
            elif isinstance(x, str):
                out.add(x)
    return out


def strike_folder(folder: Path, start: float, end: float, since: dt.datetime, rate: int = RATE,
                  kept_cards: Iterable[str] = (), until: dt.datetime | None = None) -> Struck:
    """Strike the span from a session's folder: every row heard in it or drawn from it, and its audio
    (`plan_strike`, then `apply_strike`).

    - transcript.jsonl and words.jsonl: the rows whose audio reaches into the span.
    - decisions.jsonl: every look that read audio past the span's start; the cards those looks showed go too.
    - cards.jsonl: those cards, and every card shown since the span began (`since`, wall time) but the kinds that never
      read the room (his day); more.jsonl: their answers, and every answer written since the span began.
    - unshown and proposals: what a model wrote since the span began; requests.jsonl keeps its numbers and loses any
      web search the model wrote since then; events.jsonl: his typed lines since then (`say`) and *(Astra on 69f400eb,
      item 4)* before `until` (when audio past the span's end came, `ended`: one typed later was typed after it; *(Astra
      on 9ea22921, item 2)* never after the offer was made, and by its place in the recording when the phone gave
      it), the reactions to struck cards, and the words a pause or a no-AIs ask quoted since then.
    - marks, feedback, met, promises, ledger: the rows that rest on a struck line (a mark or an item keeps its other
      lines); leave: the rows since the span began (a line a model wrote from what was being said); converse: the
      model's answers since the span began, and *(the stack verifier, N1)* the guest's turns and the rest within the
      span only (before `until`).
    - digest.jsonl: a digest that read a struck line keeps only what stands without it (the digest's own rule for lines
      that are gone), written back, and digest.md is written again; its row stays, so its number is never reused.
    - audio.pcm: zeroed in place over the span.

    `kept_cards`: card ids that stay whatever their time (the strike's own answer is written after it)."""
    s = plan_strike(folder, start, end, since, rate, kept_cards, until)
    return apply_strike(folder, s, since, rate, kept_cards, until)


@dataclass
class _Rules:
    """The time rules of one strike: since the span began (`since`), before audio past its end came (`until`), and
    *(Astra on 9ea22921, item 11)* before the strike was taken (`taken`: a strike finished later never takes what was
    written after it)."""

    start: float
    end: float
    since: dt.datetime
    until: dt.datetime | None
    taken: dt.datetime | None
    rate: int

    def after(self, r: dict[str, Any], *keys: str) -> bool:
        for k in keys:
            t = wall(r.get(k))
            if t is not None:
                return t >= self.since and (self.taken is None or t < self.taken)
        return False

    def inside(self, r: dict[str, Any]) -> bool:
        """A row a person wrote (`at`) since the span began and *(Astra, item 4; the stack verifier, N1)* before audio
        past its end came: within the span, not after it while the offer waited for his tap."""
        return self.after(r, "at") and (self.until is None or (t := wall(r.get("at"))) is None or t < self.until)

    def typed_inside(self, r: dict[str, Any]) -> bool:
        """*(Astra on 9ea22921, item 2)* A line he typed, inside the span: by its place when the phone gave one
        (`sample`, where its recording stood as he typed: the span's own measure, however late the line came), else
        by `inside`. One placed at the span's very end (the recording paused there, or a typed ask's own place) is
        read by time: typed before the offer it is the span's, after it (while the offer waited) it stays."""
        place = _f(r.get("sample"))
        if place is None or abs(place - self.end * self.rate) < 1:
            return self.inside(r)
        return self.start * self.rate <= place < self.end * self.rate

    def mark(self, r: dict[str, Any], T: set[str]) -> tuple[bool, dict[str, Any] | None]:
        """A HIGHLIGHT press: whether the strike changes it, and the row it leaves (None: gone)."""
        place = _f(r.get("audio"))
        if (place is not None and self.start <= place <= self.end) or _ids(r.get("line")) & T:
            return True, None
        out, hit = dict(r), False
        for k in ("lines", "before", "after"):
            if isinstance(out.get(k), list) and _ids(out[k]) & T:
                out[k] = [x for x in out[k] if not (isinstance(x, dict) and str(x.get("id")) in T)]
                hit = True
        return hit, out


def plan_strike(folder: Path, start: float, end: float, since: dt.datetime, rate: int = RATE,
                kept_cards: Iterable[str] = (), until: dt.datetime | None = None) -> Struck:
    """*(Astra on 9ea22921, item 11)* What a strike takes from a session's folder, read and nothing written: the ids
    of its lines, phone lines, cards and typed lines (with their refs), the struck lines' times (a digest's `read`
    names them), the HIGHLIGHT presses it changes, and the rows it removes by id kind (`ids`). Kept with the strike
    in session.json (`pending`, ids and times, never words) before any file is touched, so `apply_strike` can be run
    again after a failure or a crash and take the same."""
    s, keep_ids = Struck(start, end), set(kept_cards)
    rules = _Rules(start, end, since, until, None, rate)
    gone_lines = [r for r in read_rows(folder / TRANSCRIPT) if isinstance(r, dict) and overlaps(r, start, end)]
    s.lines = [str(r["id"]) for r in gone_lines if r.get("id") is not None]
    s.gone = gone_lines
    s.gone_at = sorted({str(r.get("emitted_at")) for r in gone_lines if r.get("emitted_at")})
    s.ids["t"] = len(gone_lines)
    T = set(s.lines)
    s.words = [str(r.get("id")) for r in read_rows(folder / PHONE_WORDS)
               if isinstance(r, dict) and r.get("row") == "words" and overlaps(r, start, end)]
    s.ids["w"] = len(s.words)
    looked = {str(r["card_id"]) for r in read_rows(folder / DECISIONS)
              if isinstance(r, dict) and (ae := _f(r.get("audio_end"))) is not None and ae > start and r.get("card_id")}
    cards: set[str] = set()
    n = 0
    for r in read_rows(folder / CARDS):
        if not isinstance(r, dict) or str(r.get("id")) in keep_ids:
            continue
        cid = str(r.get("id"))
        if cid in looked or (rules.after(r, "emitted_at") and r.get("kind") not in KEPT_KINDS) or (
                r.get("replaces") and str(r["replaces"]) in cards):
            cards.add(cid)
            n += 1
    s.cards = sorted(cards, key=lambda x: (len(x), x))
    s.ids["c"] = n
    s.ids["p"] = sum(1 for r in read_rows(folder / PROPOSALS)
                     if isinstance(r, dict) and rules.after(r, "emitted_at", "at"))
    s.mores = sorted({str(r.get("id")) for r in read_rows(folder / MORE_ANSWERS)   # (Merge's verifier, N3g) the
                      if isinstance(r, dict) and r.get("id") is not None and str(r["id"]) not in cards   # phone drops
                      and rules.after(r, "at")}, key=lambda x: (len(x), x))       # its copies of their answers
    n = 0
    for r in read_rows(folder / EVENTS):
        if not isinstance(r, dict):
            continue
        if r.get("kind") == "say" and rules.typed_inside(r):
            s.says.append(str(r.get("id")))
            if r.get("ref"):
                s.refs.append(str(r["ref"]))
            n += 1
        elif r.get("kind") == "react" and str(r.get("target_id") or "") in cards:
            n += 1
    s.ids["e"] = n
    s.marked = sorted({str(r.get("at")) for r in read_rows(folder / MARKS)
                       if isinstance(r, dict) and rules.mark(r, T)[0]})
    return s


def apply_strike(folder: Path, s: Struck, since: dt.datetime, rate: int = RATE, kept_cards: Iterable[str] = (),
                 until: dt.datetime | None = None, taken: dt.datetime | None = None,
                 upto: float | None = None) -> Struck:
    """*(Astra on 9ea22921, item 11)* Write a planned strike (`plan_strike`) into a session's folder (the rules:
    `strike_folder`). Run again after a failure or a crash, it takes what is left and changes nothing else: what it
    removes is named by the plan's ids, or by time before the strike was taken (`taken`), or by audio before what was
    stored then (`upto`). Returns `s` with the rows changed by file and the audio zeroed. Raises OSError when a file
    cannot be written: the files written before it stay so, and running it again finishes them."""
    start, end = s.start, s.end
    rules = _Rules(start, end, since, until, taken, rate)
    T, cards, says, gone_at, marked = set(s.lines), set(s.cards), set(s.says), set(s.gone_at), set(s.marked)
    keep_ids = set(kept_cards)

    def words(r: dict[str, Any]) -> dict[str, Any] | None:
        if r.get("row") == "words" and overlaps(r, start, end):
            return None
        if r.get("row") == "seen" and str(r.get("line")) in T:
            return None
        return r
    s.tally(PHONE_WORDS, rewrite(folder / PHONE_WORDS, words))
    s.tally(DECISIONS, rewrite(folder / DECISIONS, lambda r: None if (
        (ae := _f(r.get("audio_end"))) is not None and ae > start and (upto is None or ae <= upto)) else r))
    s.tally(CARDS, rewrite(folder / CARDS, lambda r: None if str(r.get("id")) in cards - keep_ids else r))
    s.tally(MORE_ANSWERS, rewrite(folder / MORE_ANSWERS,
                                  lambda r: None if str(r.get("id")) in cards or rules.after(r, "at") else r))
    s.tally(UNSHOWN, rewrite(folder / UNSHOWN, lambda r: None if rules.after(r, "at", "emitted_at") else r))
    s.tally(PROPOSALS, rewrite(folder / PROPOSALS, lambda r: None if rules.after(r, "emitted_at", "at") else r))
    s.tally(REQUESTS, rewrite(folder / REQUESTS, lambda r: no_queries(r) if rules.after(r, "at") else r))
    # an energy reading since then keeps its level and numbers and loses the model's words, which may retell it
    s.tally(ENERGY, rewrite(folder / ENERGY,
                            lambda r: {k: v for k, v in r.items() if k != "text"} if rules.after(r, "at")
                            and "text" in r else r))

    def event(r: dict[str, Any]) -> dict[str, Any] | None:
        kind = r.get("kind")
        if kind == "say" and str(r.get("id")) in says:
            return None
        if kind == "react" and str(r.get("target_id") or "") in cards:
            return None
        if "heard" in r and rules.after(r, "at"):
            return {k: v for k, v in r.items() if k != "heard"}
        if kind == "speakers" and isinstance(r.get("lines"), dict) and T.intersection(r["lines"]):
            return {**r, "lines": {k: v for k, v in r["lines"].items() if k not in T}}
        return r
    s.tally(EVENTS, rewrite(folder / EVENTS, event))
    s.tally(MARKS, rewrite(folder / MARKS, lambda r: rules.mark(r, T)[1]))
    gone = T | says

    def item(r: dict[str, Any]) -> dict[str, Any] | None:
        own = _ids(r.get("lines"))
        if own and own <= gone:
            return None
        out = dict(r)
        for k in ("lines", "before"):
            if isinstance(out.get(k), list) and _ids(out[k]) & gone:
                out[k] = [x for x in out[k] if not (isinstance(x, dict) and str(x.get("id")) in gone)]
        about = out.get("about")                          # (Merge, train 91, item 10) the struck card sent with it
        if isinstance(about, dict) and str(about.get("id")) in cards and "text" in about:
            out["about"] = {k: v for k, v in about.items() if k != "text"} | {"struck": True}
        return out
    s.tally(FEEDBACK_ITEMS, rewrite(folder / FEEDBACK_ITEMS, item))

    for name in (MET, PROMISES):
        s.tally(name, rewrite(folder / name, lambda r: None if _ids(r.get("line_ids")) & T else r))
    s.tally(LEDGER, rewrite(folder / LEDGER, lambda r: None if (_ids(r.get("line_ids"))
                                                                 | _ids(r.get("earlier_ids"))) & T else r))
    lo, hi = start * rate, end * rate
    s.tally(LEAVE_PENDING, rewrite(folder / LEAVE_PENDING, lambda r: None if (
        (p := _f(r.get("place"))) is not None and lo <= p <= hi) else r))
    s.tally(LEAVE, rewrite(folder / LEAVE, lambda r: None if rules.after(r, "at") else r))
    # a guest's conversation: the model's words since the span began (as its cards), the guest's turns and its other
    # rows within the span (N1: not those after it, while the offer waited for his tap)
    s.tally(CONVERSE, rewrite(folder / CONVERSE, lambda r: None if (
        rules.after(r, "at") if r.get("what") in ("answer", "unshown") else rules.inside(r)) else r))
    s.tally(TRANSCRIPT, rewrite(folder / TRANSCRIPT, lambda r: None if overlaps(r, start, end) or str(r.get("id"))
                                in T else r))
    s.tally(DIGEST, strike_digest(folder, gone_at, marked))   # after the transcript (Astra's item 5, `strike_digest`)
    s.audio_s = zero_audio(folder / AUDIO, start, end, rate)
    return s


PENDING = "pending"       # (Astra on 9ea22921, item 11) on a strike in session.json until every file is written


def pending(s: Struck, since: dt.datetime, until: dt.datetime | None, taken: dt.datetime,
            upto: float) -> dict[str, Any]:
    """*(Astra on 9ea22921, item 11)* A planned strike as session.json keeps it until it is written: ids and times,
    never a word of what it strikes."""
    return {"since": since.isoformat(), "until": until.isoformat() if until is not None else None,
            "taken": taken.isoformat(), "upto": upto, "lines": s.lines, "words": s.words, "cards": s.cards,
            "says": s.says, "refs": s.refs, "gone_at": s.gone_at, "marked": s.marked, "mores": s.mores}


def planned(entry: dict[str, Any]) -> tuple[Struck, dt.datetime, dt.datetime | None, dt.datetime, float] | None:
    """A strike session.json keeps as not yet written (`pending`): its plan, since, until, taken and upto; or None."""
    p = entry.get(PENDING) if isinstance(entry, dict) else None
    a, b = (_f(entry.get("from")), _f(entry.get("to"))) if isinstance(entry, dict) else (None, None)
    if not isinstance(p, dict) or a is None or b is None:
        return None
    since, taken = wall(p.get("since")), wall(p.get("taken"))
    if since is None or taken is None:
        return None
    s = Struck(a, b, lines=[str(x) for x in p.get("lines") or []], words=[str(x) for x in p.get("words") or []],
               cards=[str(x) for x in p.get("cards") or []], says=[str(x) for x in p.get("says") or []],
               refs=[str(x) for x in p.get("refs") or []])
    s.gone_at = [str(x) for x in p.get("gone_at") or []]
    s.marked = [str(x) for x in p.get("marked") or []]
    s.mores = [str(x) for x in p.get("mores") or []]
    return s, since, wall(p.get("until")), taken, float(_f(p.get("upto")) or b)


def no_queries(row: dict[str, Any]) -> dict[str, Any]:
    """A requests.jsonl row without the web searches its model wrote (`tools[].query`): its numbers stay."""
    if not isinstance(row.get("tools"), list):
        return row
    return {**row, "tools": [{k: v for k, v in t.items() if k != "query"} if isinstance(t, dict) else t
                             for t in row["tools"]]}


def strike_kept(path: Path, session_id: str, cards: Iterable[str]) -> int:
    """An afterglow card struck that he had kept: out of its day's keeps (`afterglow.KEPT`, outside the session's
    folder). Returns the rows removed."""
    gone = set(cards)
    if not gone:
        return 0
    return rewrite(path, lambda r: None if r.get("session_id") == session_id and str(r.get("id")) in gone else r)


def strike_digest(folder: Path, gone_at: set[str], marked: set[str] | frozenset[str] = frozenset()) -> int:
    """A digest that read a struck line (`gone_at`, their `emitted_at`) or holds a HIGHLIGHT the strike changed
    (`marked`, the presses' `at`) keeps only what stands without it: its conversations and highlights as the digest's
    own reader keeps them once those lines and marks are gone (`conversations.views`), written back with the struck
    lines out of its `read`, and digest.md written again. Its row stays (its number and card id are never reused).
    Returns the rows changed.

    (Astra's review of the strike stack, item 5) Run after the transcript is rewritten (`strike_folder`), with every
    row read under digest.jsonl's lock, the lock `conversations.keep` checks the transcript and appends under: a digest
    kept checked the transcript before the strike's rewrite and is in the file by the time the lock is had here, so it
    is struck here; one checked after it finds its lines gone and is kept nowhere (`conversations.struck_under`).
    With no digest.jsonl yet, no digest has begun to be kept (`keep` makes the file as it takes the lock, before it
    reads the transcript), so every one to come reads the struck transcript: nothing to do, and no file made. The lock
    is not reentrant (a flock per open file): nothing called under it takes it."""
    if not (gone_at or marked) or not (folder / DIGEST).exists():
        return 0
    from familiar import conversations as fconv
    with fconv._locked(folder, DIGEST_WAIT_S):           # (Astra on 9ea22921, item 12) never every session's audio
        rows = read_rows(folder / DIGEST)                 # held for long: a lock held elsewhere fails it to its retry
        hit = {r.get("n") for r in rows if isinstance(r, dict) and r.get("row") == "digest"
               and (gone_at.intersection(str(x) for x in r.get("read") or [])
                    or marked.intersection(str(h.get("at")) for h in r.get("highlights") or []
                                           if isinstance(h, dict)))}
        if not hit:
            return 0
        views = {v.get("n"): v for v in fconv.views(folder) if v.get("row") == "digest" and v.get("n") in hit}

        def edit(r: dict[str, Any]) -> dict[str, Any]:
            if r.get("row") != "digest" or r.get("n") not in hit:
                return r
            v = views.get(r.get("n")) or {}
            out = {**r, "conversations": v.get("conversations") or [],
                   "read": [x for x in r.get("read") or [] if str(x) not in gone_at], EVENT: True}
            if "highlights" in r:                         # (Merge, train 91, item 11) their words, read again
                out["highlights"] = v.get("highlights") or []
            for k in ("reply", "raw", "text", "more"):
                out.pop(k, None)
            return out
        n = rewrite(folder / DIGEST, edit)
    fconv.write_markdown(folder)
    return n


def answer(s: Struck, at: Callable[[float], str], asked: float | None = None) -> str:
    """His one line: what was struck. `at` turns a place in the audio into a local clock time ("1:13:58 PM");
    `asked`: the seconds he asked for, when more than one ask strikes (the line says the most was taken). *(Merge's
    verifier at a1ea8994, item D)* It ends saying what a model was sent before his tap is beyond reach (`BEYOND`)."""
    parts = [_count(len(s.lines), "line"), f"{round(s.end - s.start)} s of audio"]
    if s.cards:
        parts.append(_count(len(s.cards), "card"))
    text = f"Struck {at(s.start)} to {at(s.end)}: " + ", ".join(parts) + "."
    if asked is not None and asked > MAX_S:
        text += f" {round(MAX_S / 60)} minutes is the most one ask strikes."
    return text + " " + BEYOND


OFFER_S = 600.0       # (d3; the Captain, Sun Dec 6, 1:26 AM) how long an offer waits for his tap
RETRY_S = 10.0        # (Astra on 9ea22921, item 11) how often a strike whose files could not all be written is tried
DIGEST_WAIT_S = 1.0   # (item 12) the most a strike waits on the server's loop for digest.jsonl's lock, then retries
UNWRITTEN = "The session's files could not all be written yet: they are tried again until they are."
# (d3; Merge's verifier at a1ea8994, item D, its proven words) the copies a model was sent are no copy a strike reaches
BEYOND = "What a model was sent before your tap is beyond reach."
# (d3; Astra on 1a756d96, items 9 and 13; the Captain's ruling, 10:46 AM: a notice never says gone while a copy remains)
UNREACHED = "Not reached, so still kept: {what}."   # a copy outside the session's files the strike could not change
UNREACHED_NAMES = {"ledger": "the people met and promises still to be read", "talks": "the talks' list of cards shown",
                   "attended": "your attended talks", "notes_read": "your notes", "notes": "your notes",
                   "day_digest": "the day's digest"}
ARCHIVED = "Vela's copy of {what} takes it at tonight's copy."   # the nightly archive, beside the session's own copy
KEPT_NAME = "your kept afterglows"   # (Astra on f5fcb1bc, item 7) the day folder's kept.jsonl, also copied nightly
PAGE_LEFT = "A talk page made from it could not be taken down: it may still show the struck lines."


def told(text: str, unreached: list[str], archived: list[str]) -> str:
    """(d3; Astra on 1a756d96, items 9 and 13) The done-notice with what it did not reach: the copies a step could
    not change (by name, `UNREACHED_NAMES`), and the realm's copies on Vela that change only at the nightly copy."""
    if unreached:
        text += " " + UNREACHED.format(what=_listed(unreached))
    if archived:
        text += " " + ARCHIVED.format(what=_listed(archived))
    return text


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
WRITTEN = "The strike of {start} to {end} is written to the session's files now."


def offer(start: float, end: float, at: Callable[[float], str], asked: float | None = None) -> str:
    """(d3) The one line an ask puts up (only his tap on STRIKE strikes): the span it would strike, by the clock, and
    *(the second verifier, item 5)* that the cards shown since it began go with it, whatever they were drawn from
    (programme cards stay). Said on every offer: cards may still come before his tap. *(Astra on 9ea22921, item 3;
    Merge's ruling, 9:37 AM, in its verifier's words)* That nothing goes until he taps (Atin's condition: no deletion
    without a UI confirmation), and that a line running past either end goes whole: its words cannot be cut (lines
    keep no word times; the audio past the ends stays), so the text he loses is the text he confirmed."""
    text = f"Strike {at(start)} to {at(end)}?"
    if asked is not None and asked > MAX_S:
        text += f" {round(MAX_S / 60)} minutes is the most one ask strikes."
    return text + (" Nothing goes until you tap STRIKE. A line running past either end goes whole, and so does every"
                   f" card shown since {at(start)}.")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")
