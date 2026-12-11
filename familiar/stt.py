"""Streaming speech-to-text over stored session audio (S2): `--stt whisper`.

The server (`familiar/engines.py`) calls `make_stt(sample_rate)` once per session and awaits
`feed(pcm, first_sample)` for every stored frame, in order, then `finish()` at stop. Each call returns the transcript
lines ready to emit, as dicts `{"text", "audio_start", "audio_end", "final"}` (seconds of stored session audio); the
server adds `type`, `id` and `emitted_at`.

Audio is buffered and cut at silences into chunks of roughly 4 to 12 s; each chunk goes through mlx-whisper
(large-v3 by default) on the process's one MLX thread (`MLX`, w6: one Metal command queue), so the event loop never
blocks. Lag is about one transcription (under a
second) behind the end of speech.

Prompts. The text heard so far: measured, it raised WER from 0.133 to 0.173 on the talk fixture, so it is never used.
The names prompt (w5) is a different thing, on only with FAMILIAR_STT_NAMES_PROMPT=1 and FAMILIAR_PEOPLE naming a
people file (the deploy sets both since w6): every chunk's `initial_prompt` is then the names of its speakable people
(`Marlow Prentice, Tobin Fairweather, ... .`), speakers before attendees, read once per session in `make_stt`, so
Whisper spells them as the file does. It is fitted to PROMPT_TOKENS by Whisper's own tokenizer, since mlx-whisper keeps
only a prompt's last 223 tokens and would otherwise drop the first names (PROMPT_CHARS where the tokenizer cannot load).
A file that fails to load means no prompt. On noise Whisper can repeat its prompt; with the prompt on, a segment that
reads as a list of its names (`echoes`) is dropped, since it would card people no one named. (d1) Day one showed
shorter echoes this rule keeps (two names, one name again and again), and Whisper's stock lines ("Thanks for
watching"): the server keeps both as transcript lines, marked `echo` (`words.echo`, the phone's words for the same
seconds holding none of the names) or `stock` (`words.stock`), and neither cards nor reads them (PROTOCOL.md).
`warm()` runs without a prompt. Measured with large-v3 on Atlas: in w5 on WER alone (talk fixture 0.132 without, 0.146
with 35 names), so it stayed off; in w6 on names (Nov 30, seat W6 Names): Atin's four names of Nov 30 0 of 5 spelled
right without, 4 of 5 with (only `Dunmore`, heard `NASA`, which `sounds_like` cards); a synthetic clip naming all 50
speakable people in three voices 26 to 32 of 50 without, 45 to 46 with 35 names, 48 to 49 with all 50; WER on the same
clips without the names 0.0035 in every case; the talk fixture 0.144 without, 0.148 with 35 names, 0.129 with 50 (one
run each; two runs of one setting differ by about 0.01); no echo in any run.

Speakers (w13). With FAMILIAR_VOICES naming a folder that holds the voice model (`familiar.voices`), every session
has a `Diarizer` (`familiar.diarize`): while Whisper transcribes a chunk on the MLX thread, the chunk is cut into
spans of one voice each on the voice thread (CPU), Whisper times its words (`word_timestamps`), and the chunk becomes
one line per stretch of words of one voice, each with `speaker` and `speaker_name`. A chunk one voice speaks is one
line, its text exactly what it was without speakers. A failure of the voice model costs the speakers of that chunk,
never its words.

Environment: `FAMILIAR_STT_MODEL` (default `mlx-community/whisper-large-v3-mlx`), `FAMILIAR_STT_LANGUAGE`
(default `en`; `auto` detects per chunk), `FAMILIAR_STT_NAMES_PROMPT` (`1`: the names prompt, from FAMILIAR_PEOPLE;
default off; the deploy's default `1` since w6), `FAMILIAR_VOICES` (w13: the voice model and the enrolled voices;
unset, no speakers). MLX runs on Apple silicon only; unit tests never import it.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import os
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from familiar import diarize as fdiarize
from familiar import people as fpeople
from familiar import speakers as fspeakers
from familiar import voices as fvoices

RATE = 16000
FRAME = 320  # 20 ms
MIN_CHUNK_S = 4.0  # never cut earlier than this
MAX_CHUNK_S = 12.0  # always cut by this
MIN_SILENCE_S = 0.25  # a silent run this long is a cut point
DEFAULT_MODEL = "mlx-community/whisper-large-v3-mlx"
# The names prompt's length cap. The conference file's 49 speakable names run 676 characters, 214 tokens on
# large-v3's tokenizer (Nov 30): about 3.2 characters a token. Its first 35 names, 500 characters, are 157 tokens,
# under the 223 mlx-whisper keeps even for names that take 40% more tokens a character.
PROMPT_CHARS = 500
# (w6) The names prompt is fitted to the tokens mlx-whisper keeps of a prompt, n_text_ctx // 2 - 1 (448 // 2 - 1 on
# large-v3), counted with Whisper's own tokenizer at the session's start, so no name is cut from its front; PROMPT_CHARS
# is the bound only where the tokenizer cannot be loaded. The conference file's 50 speakable names are 686 characters,
# 218 tokens (Nov 30).
PROMPT_TOKENS = 223
NAMES_CHARS_MAX = 2000  # a first, coarse cut before the tokens are counted
PROMPT_SEP, PROMPT_END = ", ", "."
NAMES_PROMPT_ENV = "FAMILIAR_STT_NAMES_PROMPT"  # "1" turns the names prompt on
ECHO_NAMES = 3  # a segment naming this many of the prompt's names, and little else, is the prompt repeated
SPANS_WAIT_S = 4.0  # (w13) how long a chunk's words wait for its voices before they go out without speakers
VOUCH_WAIT_S = 1.0  # (w13) what a line that may give a name waits to be heard again alone; past it, it names no one
VOICE_WARM_S = 120.0  # (w13) how long the server waits at start for the voice model's first run


@dataclass(frozen=True)
class Line:
    """One transcript line: seconds of stored session audio."""

    text: str
    audio_start: float
    audio_end: float
    speaker: str | None = None  # (w13) the voice's id in the session (`atin`, `s2` ...), when it was told
    own: bool = True            # (w13) ... and its words may say who that voice is: false where the stretch took
                                # its voice from the one beside it, or its "I'm ..." is not heard in that voice


@dataclass(frozen=True)
class Chunk:
    """Audio to transcribe: float32 samples in [-1, 1] and where they sit in the session stream."""

    samples: object  # numpy float32 array
    start_sample: int
    end_sample: int



def _frame_rms(samples) -> object:
    """RMS per 20 ms frame of a float32 array (a partial last frame is dropped)."""
    import numpy as np

    n = len(samples) // FRAME
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = samples[: n * FRAME].reshape(n, FRAME)
    return np.sqrt(np.mean(frames * frames, axis=1))


def find_cut(samples, *, final: bool = False) -> int | None:
    """Choose where to cut the buffered audio (a sample offset into it), or None to keep waiting.

    A cut is the middle of the latest silent run (at least `MIN_SILENCE_S`) that lies after `MIN_CHUNK_S`; at
    `MAX_CHUNK_S` with no such run, the quietest 100 ms window. With `final`, everything buffered is one chunk.
    """
    import numpy as np

    total = len(samples)
    if final:
        return total or None
    if total < MIN_CHUNK_S * RATE:
        return None
    rms = _frame_rms(samples)
    floor = min(0.015, max(0.003, float(np.percentile(rms, 10)) * 3.0))  # the noise floor, capped below speech
    silent = rms < floor
    lo = int(MIN_CHUNK_S * RATE) // FRAME
    hi = min(len(silent), int(MAX_CHUNK_S * RATE) // FRAME)
    need = int(MIN_SILENCE_S * RATE) // FRAME
    best: int | None = None
    run_start: int | None = None
    for i in range(0, hi + 1):
        is_silent = i < hi and bool(silent[i])
        if is_silent and run_start is None:
            run_start = i
        elif not is_silent and run_start is not None:
            if i - run_start >= need and i > lo:
                best = (max(run_start, lo) + i) // 2
            run_start = None
    if best is not None:
        return best * FRAME
    if total >= MAX_CHUNK_S * RATE:
        window = 5  # 100 ms
        seg = rms[lo:hi]
        if len(seg) > window:
            smooth = np.convolve(seg, np.ones(window) / window, mode="valid")
            return (lo + int(np.argmin(smooth)) + window // 2) * FRAME
        return hi * FRAME
    return None


def is_speech(samples) -> bool:
    """False for a chunk that is silence or room noise; whisper hallucinates on those."""
    import numpy as np

    rms = _frame_rms(samples)
    if len(rms) == 0:
        return False
    return float(np.mean(rms > 0.006)) > 0.04 and float(np.max(rms)) > 0.015


_HALLUCINATION = re.compile(r"^\W*(thanks? you( so much)?( for watching)?|thanks for watching|you|bye)\W*$", re.I)


def prompt_names(people: fpeople.People | None, limit: int = PROMPT_CHARS) -> list[str]:
    """The names the Whisper prompt holds: each speakable person's `name`, once each, speakers first ((w6) the lead,
    Nov 30: every entry without `"kind": "other"`), then the rest, each in the file's order, while the whole prompt
    stays within `limit` characters (the first name that does not fit ends it). (w12) Attendees are never in it."""
    out: list[str] = []
    seen: set[tuple[str, ...]] = set()
    size = len(PROMPT_END)
    everyone = people.people if people is not None else []
    for person in sorted(everyone, key=lambda p: p.get("kind") == "other"):
        if person.get("speakable") is False or fpeople.kept_apart(person):
            continue
        name = " ".join(str(person.get("name") or "").split())
        key = tuple(fpeople.words(name))
        if not key or key in seen:
            continue
        size += len(name) + (len(PROMPT_SEP) if out else 0)
        if size > limit:
            break
        seen.add(key)
        out.append(name)
    return out


def names_prompt(names: Sequence[str]) -> str | None:
    """The `initial_prompt` for these names (`A, B, C.`), or None when there are none."""
    return PROMPT_SEP.join(names) + PROMPT_END if names else None


def fit_names(names: Sequence[str], count: Callable[[str], int], limit: int) -> list[str]:
    """(w6) The longest leading run of `names` whose prompt `count` puts within `limit`."""
    out = list(names)
    while out and count(names_prompt(out) or "") > limit:
        out.pop()
    return out


@functools.cache
def _tokenizer():
    from mlx_whisper.tokenizer import get_tokenizer

    return get_tokenizer(True, num_languages=100, language="en", task="transcribe")


def whisper_tokens(prompt: str) -> int:
    """(w6) The tokens mlx-whisper makes of an `initial_prompt` (`encode(" " + prompt.strip())`)."""
    return len(_tokenizer().encode(" " + prompt.strip()))


def session_names() -> list[str]:
    """The names prompt's names for one session, from the people file FAMILIAR_PEOPLE names; none unless
    FAMILIAR_STT_NAMES_PROMPT is `1`, and none when the file is unset or fails to load (the server logs that file's
    failure when the session opens). (w6) Fitted to PROMPT_TOKENS by Whisper's tokenizer, or to PROMPT_CHARS where
    it cannot be loaded."""
    if os.environ.get(NAMES_PROMPT_ENV) != "1":
        return []
    try:
        names = prompt_names(fpeople.from_env(), limit=NAMES_CHARS_MAX)
    except Exception:  # a people file that fails to load means no prompt, never a failed session
        return []
    try:
        return fit_names(names, whisper_tokens, PROMPT_TOKENS)
    except Exception:  # no tokenizer (not Apple silicon, or mlx-whisper missing): characters bound it
        return fit_names(names, len, PROMPT_CHARS)


def echoes(text: str, names: Sequence[str]) -> bool:
    """Whether a segment reads as Whisper repeating its names prompt: ECHO_NAMES or more of its names said one after
    another in the prompt's own order, each the next of the prompt ((w6) the review: a list a person says, `Mira,
    Bastian and Saoirse Brennan`, is no echo), whose words are more than two thirds of the segment's words (case,
    accents and punctuation ignored). `I met Marlow Prentice, Petra J. Brandt and Bastian` is a sentence (6 of 10
    words); `Marlow Prentice, Petra J. Brandt, Bastian` is the prompt."""
    index: dict[tuple[str, ...], int] = {}
    for k, n in enumerate(names):
        index.setdefault(tuple(fpeople.words(n)), k)
    index.pop((), None)
    forms = sorted(index, key=len, reverse=True)
    said = fpeople.words(text)
    order: list[int] = []
    covered = i = 0
    while i < len(said):
        form = next((f for f in forms if tuple(said[i:i + len(f)]) == f), None)
        if form is None:
            i += 1
            continue
        order.append(index[form])
        covered += len(form)
        i += len(form)
    run = best = 1 if order else 0
    for a, b in zip(order, order[1:], strict=False):
        run = run + 1 if b == a + 1 else 1
        best = max(best, run)
    return best >= ECHO_NAMES and covered * 3 > len(said) * 2


def kept_segments(segments: list[dict]) -> list[dict]:
    """The usable segments of one whisper result: those with text that do not read as noise."""
    kept: list[dict] = []
    for seg in segments:
        if not str(seg.get("text", "")).strip():
            continue
        if seg.get("no_speech_prob", 0.0) > 0.6 and seg.get("avg_logprob", 0.0) < -1.0:
            continue
        if seg.get("compression_ratio", 0.0) > 2.4:
            continue
        kept.append(seg)
    return kept


def clean_segments(segments: list[dict]) -> str:
    """Join the usable segments of one whisper result into text; drop likely hallucinations."""
    text = " ".join(str(seg.get("text", "")).strip() for seg in kept_segments(segments))
    return "" if _HALLUCINATION.match(text) else text


class _BufferedEngine:
    """Holds the PCM not yet cut into chunks; subclasses decide where to cut and how to transcribe."""

    def __init__(self) -> None:
        self._pending: list[bytes] = []
        self._base = 0  # session sample index of the first buffered sample
        self._buf = None  # numpy float32 of buffered audio (merged from _pending lazily)

    @property
    def consumed_samples(self) -> int:
        return self._base

    def start_at(self, sample: int) -> None:
        """The session index of the first sample ever fed (0 unless the session resumed mid-stream)."""
        self._base = sample

    @property
    def buffered_samples(self) -> int:
        return (0 if self._buf is None else len(self._buf)) + sum(len(b) for b in self._pending) // 2

    def push(self, pcm: bytes) -> None:
        if pcm:
            self._pending.append(bytes(pcm[: len(pcm) // 2 * 2]))

    def _merge(self):
        import numpy as np

        if self._pending:
            new = np.frombuffer(b"".join(self._pending), dtype="<i2").astype(np.float32) / 32768.0
            self._pending.clear()
            self._buf = new if self._buf is None else np.concatenate([self._buf, new])
        elif self._buf is None:
            self._buf = np.zeros(0, dtype=np.float32)
        return self._buf

    def _cut_point(self, samples, final: bool) -> int | None:
        raise NotImplementedError

    def next_chunk(self, final: bool = False) -> Chunk | None:
        """The next chunk to transcribe, removed from the buffer, or None when more audio is needed."""
        buf = self._merge()
        cut = self._cut_point(buf, final)
        if not cut:
            return None
        chunk = Chunk(buf[:cut], self._base, self._base + cut)
        self._buf = buf[cut:]
        self._base += cut
        return chunk

    def transcribe(self, chunk: Chunk) -> list[Line]:
        raise NotImplementedError


class WhisperEngine(_BufferedEngine):
    """mlx-whisper over silence-cut chunks, each transcribed on its own."""

    def __init__(self, model: str | None = None, language: str | None = None, names: Sequence[str] = (),
                 diarizer: fdiarize.Diarizer | None = None) -> None:
        super().__init__()
        self.model = model or os.environ.get("FAMILIAR_STT_MODEL", DEFAULT_MODEL)
        lang = language or os.environ.get("FAMILIAR_STT_LANGUAGE", "en")
        self.language = None if lang == "auto" else lang
        self.names = list(names)  # the names prompt's names (w5); none: no prompt and no echo filter
        self.prompt = names_prompt(self.names)
        self.diarizer = diarizer  # (w13) the session's voices; None: lines carry no speaker and words are not timed
        self.missed: str | None = None  # (w13) why the last chunk's voices were not told: `late`, or the error

    def warm(self) -> None:
        """Load the model now (a second of silence through it) so the first real chunk is not slow."""
        import numpy as np

        self._run(np.zeros(RATE, dtype=np.float32))

    def _cut_point(self, samples, final: bool) -> int | None:
        return find_cut(samples, final=final)

    def _run(self, samples) -> list[dict]:
        import mlx_whisper

        result = mlx_whisper.transcribe(
            samples,
            path_or_hf_repo=self.model,
            verbose=None,
            language=self.language,
            temperature=(0.0, 0.2, 0.4),
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            initial_prompt=self.prompt,
            word_timestamps=self.diarizer is not None,
        )
        return list(result.get("segments", []))

    def spans(self, chunk: Chunk) -> list[fdiarize.Span]:
        """(w13) The chunk as spans of one voice each (on the voice thread); none without a diarizer or speech."""
        if self.diarizer is None or not is_speech(chunk.samples):
            return []
        return self.diarizer.spans(chunk.samples, chunk.start_sample / RATE)

    def _own(self, part: fdiarize.Piece, samples: Any, offset: float) -> bool:
        """(w13) Whether the words of `part` may say who its voice is: its stretch was given its voice by its own
        sound, and every sentence in which it may give a name (`speakers.naming`) is heard as that voice alone
        (`Diarizer.own_words`). Only a voice of the session is ever named, so only its lines are heard again."""
        if part.adopted:
            return False
        if self.diarizer is None or not fspeakers.SESSION_VOICE.fullmatch(part.speaker or ""):
            return True
        sentences = fspeakers.naming(part.text)
        if not sentences:
            return True
        if samples is None:                                 # no sound to hear it by: it names no one
            return False
        at = 0
        places: list[tuple[int, int]] = []                  # each timed word's place in the part's text
        for w in part.words:
            token = str(w.get("word", "")).strip()
            k = part.text.find(token, at) if token else -1
            start = at if k < 0 else k
            places.append((start, start + len(token)))
            at = start + len(token)
        line = (int((part.start - offset) * RATE), int((part.end - offset) * RATE))
        for c0, c1 in sentences:
            said = [w for w, (p0, p1) in zip(part.words, places, strict=True) if p0 < c1 and p1 > c0]
            if not said or any(w.get("untimed") for w in said):   # no telling where in the segment it was said
                return False
            stretch = (int((min(float(w["start"]) for w in said) - offset) * RATE),
                       int((max(float(w["end"]) for w in said) - offset) * RATE))
            if not self._vouched(samples, part.speaker or "", stretch, line):
                return False
        return True

    def _vouched(self, samples: Any, voice: str, stretch: tuple[int, int], line: tuple[int, int]) -> bool:
        """`Diarizer.own_words`, on the voice thread like every embedding of the process (this is the MLX thread).
        The chunk's own `spans` are done by now, and the session's next are not asked for until its lines are out,
        so the voices are still as that call left them. A voice thread busy with another session past VOUCH_WAIT_S,
        or one that fails, vouches for nothing: the line goes out on time and names no one."""
        asked = fvoices.VOICE.submit(self.diarizer.own_words, samples, voice, stretch, line)
        try:
            return bool(asked.result(timeout=VOUCH_WAIT_S))
        except Exception:                                   # late, or the model failed
            asked.cancel()
            return False

    def transcribe(self, chunk: Chunk, voices: concurrent.futures.Future | None = None) -> list[Line]:
        """The chunk's lines. (w13) With `voices`, the pending result of `spans` for the same chunk: one line per
        stretch of words of one voice."""
        self.missed = None
        if not is_speech(chunk.samples):
            return []
        segments = [s for s in self._run(chunk.samples) if not echoes(str(s.get("text", "")), self.names)]
        text = clean_segments(segments)
        if not text:
            if voices is not None:  # no line, but its voices finish first: the next chunk's are not turned away
                concurrent.futures.wait([voices], timeout=SPANS_WAIT_S)
            return []
        usable = [s for s in segments if str(s.get("text", "")).strip()]
        offset = chunk.start_sample / RATE
        limit = chunk.end_sample / RATE
        start = offset + float(usable[0]["start"]) if usable else offset
        end = offset + float(usable[-1]["end"]) if usable else limit
        end = min(max(end, start), limit)
        whole = Line(text, round(start, 3), round(end, 3))
        try:
            spans = voices.result(timeout=SPANS_WAIT_S) if voices is not None else []
        except concurrent.futures.TimeoutError:  # the voice model is too slow: the words go out without speakers
            self.missed, spans = "late", []
        except Exception as e:                   # or it failed
            self.missed, spans = repr(e), []
        if not spans:
            return [whole]
        try:
            return self._cut(whole, segments, spans, offset, limit, chunk.samples)
        except Exception as e:  # words Whisper timed oddly: the line as it is, and no guess at its voice
            self.missed = repr(e)
            return [whole]

    def _cut(self, whole: Line, segments: list[dict], spans: list[fdiarize.Span], offset: float,
             limit: float, samples: Any = None) -> list[Line]:
        """(w13) The line `whole` as one line per stretch of words of one voice, each with whether its words may say
        who that voice is (`_own`; with no `samples` to hear again, they may not where they could)."""
        words: list[dict[str, Any]] = []
        for seg in kept_segments(segments):
            timed = [w for w in seg.get("words") or [] if str(w.get("word", "")).strip()]
            untimed = not timed
            if untimed:    # Whisper timed no word of this segment: it is cut as one word, as long as the segment
                timed = [{"word": " " + str(seg.get("text", "")).strip(), "start": seg["start"], "end": seg["end"]}]
            words += [{"word": w["word"], "start": offset + float(w["start"]), "end": offset + float(w["end"])}
                      | ({"untimed": True} if untimed else {}) for w in timed]
        parts = fdiarize.pieces(words, spans)
        if "".join("".join(p.text.split()) for p in parts) != "".join(whole.text.split()):
            self.missed = "words"  # the timed words are not the line's words: the line as it is, and no guess
            return [whole]
        if len(parts) == 1:  # one voice: the line as it is without speakers
            return [replace(whole, speaker=parts[0].speaker, own=self._own(parts[0], samples, offset))]
        lines: list[Line] = []
        for part in parts:
            a = min(max(part.start, lines[-1].audio_start if lines else offset), limit)
            lines.append(Line(part.text, round(a, 3), round(min(max(part.end, a), limit), 3), part.speaker,
                              self._own(part, samples, offset)))
        return lines


# (w6, the lead, Nov 30 10:48 PM) Every MLX call of the process (each transcription, and the warm-up) runs on this one
# thread, so the server holds one Metal command queue, not one per thread that ever called MLX (about 29 before). Atlas
# has 512 across all processes; when another job took them, no new process could reach the GPU. One thread also keeps
# one transcription at a time, across sessions.
MLX_THREAD = "familiar-mlx"
MLX = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix=MLX_THREAD)


class WhisperStt:
    """The `Stt` the server awaits: buffers stored audio, transcribes silence-cut chunks off the event loop."""

    def __init__(self, engine: WhisperEngine | None = None, sample_rate: int = RATE) -> None:
        if sample_rate != RATE:
            raise ValueError(f"stt expects {RATE} Hz audio, got {sample_rate}")
        self.engine = engine or WhisperEngine()
        self._same: dict[str, str] = {}  # (w13) voices joined since the last line went out: {gone: stays}

    async def _transcribe(self, chunk: Chunk) -> list[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        diarizer = getattr(self.engine, "diarizer", None)
        if diarizer is None:
            lines = await loop.run_in_executor(MLX, self.engine.transcribe, chunk)
            return [{"text": ln.text, "audio_start": ln.audio_start, "audio_end": ln.audio_end, "final": True}
                    for ln in lines]
        # (w13) The voices are told on the voice thread (CPU) while Whisper has the MLX thread, which waits for them
        # (SPANS_WAIT_S at most) before it cuts the lines. Nothing here waits again: a chunk whose voices are late
        # goes out without them, and what they add to the session's voices is picked up with a later chunk. While
        # the voice thread is still on an earlier chunk (of any session), the next ones are not sent to it and do
        # not wait at all, so a slow voice model costs speakers, never the transcript's pace.
        voices = fvoices.ask(self.engine.spans, chunk)
        lines = await loop.run_in_executor(MLX, self.engine.transcribe, chunk, voices)
        missed = "busy" if voices is None else getattr(self.engine, "missed", None)
        self._same.update(diarizer.take_merged())
        out: list[dict[str, Any]] = []
        for ln in lines:
            row = {"text": ln.text, "audio_start": ln.audio_start, "audio_end": ln.audio_end, "final": True}
            speaker = self._same.get(ln.speaker or "", ln.speaker)
            if speaker is not None:
                row["speaker"], row["speaker_name"] = speaker, diarizer.roster.name(speaker)
                if not ln.own:
                    row["speaker_own"] = False  # the server shows the line under that label and reads no name from it
            out.append(row)
        if out and self._same:
            out[0]["same_names"] = {v: diarizer.roster.name(v) or v for v in self._same.values()}
            out[0]["same"], self._same = self._same, {}
        if out and missed:
            out[0]["voices_missed"] = missed  # for the server's log
        return out

    def resume_speakers(self, number: int) -> None:
        """(w13) A revived session whose transcript already names voices up to `s<number>`."""
        diarizer = getattr(self.engine, "diarizer", None)
        if diarizer is not None:
            diarizer.roster.resume(number)

    async def _drain(self, final: bool) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        while (chunk := self.engine.next_chunk(final)) is not None:
            out.extend(await self._transcribe(chunk))
        return out

    async def feed(self, pcm: bytes, first_sample: int) -> list[dict[str, Any]]:
        if self.engine.buffered_samples == 0 and self.engine.consumed_samples == 0:
            self.engine.start_at(first_sample)
        self.engine.push(pcm)
        return await self._drain(False)

    async def finish(self) -> list[dict[str, Any]]:
        return await self._drain(True)

    async def cut(self) -> list[dict[str, Any]]:
        """AI out: transcribe everything buffered now; the audio after the pause starts a chunk of its own."""
        return await self._drain(True)

    async def flush(self) -> list[dict[str, Any]]:
        """(w14) LEAVE was tapped: transcribe everything buffered now, as a cut does; the stream simply goes on."""
        return await self._drain(True)


_OFF: dict[str, str] = {}  # (w13) a voices folder -> why it gives no speakers


@functools.cache
def _embedder(root: str) -> fvoices.Embedder | None:
    """The process's voice model for the folder `root`, loaded once. None, with the reason in `_OFF`, when the
    folder has no weights or they cannot load."""
    try:
        embedder = fvoices.load_embedder(fvoices.Path(root))
    except Exception as e:  # no torch, or weights that do not fit: no speakers, never no transcript
        _OFF[root] = repr(e)
        return None
    if embedder is None:
        _OFF[root] = f"no {fvoices.WEIGHTS} there"
    return embedder


def session_diarizer() -> fdiarize.Diarizer | None:
    """(w13) A new session's `Diarizer`: the voice model of FAMILIAR_VOICES and the voices enrolled there, read when
    the session opens. None when the folder is unset, holds no model, or its model failed (`voices_state`)."""
    root = fvoices.folder()
    embedder = _embedder(str(root)) if root is not None else None
    if embedder is None or root is None or str(root) in _OFF:
        return None
    return fdiarize.Diarizer(embedder.embed, fvoices.load_voices(root), embedder.embed_many)


def voices_state() -> dict[str, Any] | None:
    """(w13) For the server's log once warm: None with FAMILIAR_VOICES unset, else its folder, whether lines will
    carry speakers (`on`), the enrolled voices' ids when they will, and `why` when they will not."""
    root = fvoices.folder()
    if root is None:
        return None
    if session_diarizer() is None:
        return {"folder": str(root), "on": False, "why": _OFF.get(str(root), "")}
    return {"folder": str(root), "on": True, "enrolled": [v.slug for v in fvoices.load_voices(root)]}


def warm() -> float:
    """Load and warm the model before the server reports ready (mlx-whisper keeps it loaded for the process, so
    every session's engine finds it warm), on the MLX thread whatever thread calls it. (w13) With FAMILIAR_VOICES
    set, the voice model too, and Whisper's word timing. Returns the seconds spent."""
    t0 = time.monotonic()
    diarizer = session_diarizer()
    if diarizer is not None:
        import numpy as np

        try:
            fvoices.VOICE.submit(diarizer.embed, np.zeros(RATE, dtype=np.float32)).result(timeout=VOICE_WARM_S)
        except Exception as e:  # a voice model that loads and cannot run, or hangs: no speakers, never no server
            _OFF[str(fvoices.folder())] = repr(e)
            diarizer = None
    MLX.submit(WhisperEngine(diarizer=diarizer).warm).result()
    return round(time.monotonic() - t0, 3)


def make_stt(sample_rate: int = RATE) -> WhisperStt:
    """The factory `engines.stt_factory("whisper")` returns: one per session, with that session's names prompt and,
    (w13) with FAMILIAR_VOICES set, its voices."""
    return WhisperStt(WhisperEngine(names=session_names(), diarizer=session_diarizer()), sample_rate=sample_rate)
