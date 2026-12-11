"""Time-marked audio and the phone's own file, for the app checks (A1, A2). Owned by the swarm lead.

A marked clip is a 16 kHz mono s16le WAV of 0.5 s blocks, block `i` a pure tone at `300 + 50 * (i % 120)` Hz. The
code survives any resampling the app's audio engine does, so a recording can be decoded back into the sequence of
source blocks it holds: which blocks, in what order, none twice, no silence in between. A clip time is a block's
index times 0.5 s.

`PhoneWatch` samples the size of the app's local `audio.pcm` (in its data container) while a UI test runs, and copies
the file at a chosen moment, so a check can see what the phone holds before consent, while off the record and while
disconnected.
"""
from __future__ import annotations

import contextlib
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lib import RATE

BLOCK_S = 0.5
BLOCK = int(RATE * BLOCK_S)
SLOTS = 120
BASE_HZ, STEP_HZ = 300, 50
AMPLITUDE = 9000


def tone_hz(block: int) -> int:
    return BASE_HZ + STEP_HZ * (block % SLOTS)


def write_marked(path: Path, seconds: float) -> bytes:
    """Writes a marked clip of whole blocks; returns its PCM."""
    import numpy as np

    blocks = int(round(seconds / BLOCK_S))
    if blocks > SLOTS:
        raise ValueError(f"a marked clip holds at most {SLOTS * BLOCK_S:.0f} s")
    t = np.arange(BLOCK) / RATE
    fade = np.minimum(1.0, np.minimum(np.arange(BLOCK), np.arange(BLOCK)[::-1]) / (0.004 * RATE))
    pcm = np.concatenate([AMPLITUDE * fade * np.sin(2 * np.pi * tone_hz(i) * t) for i in range(blocks)])
    data = pcm.astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data)
    return data


@dataclass
class Run:
    """A stretch of a recording that holds one source block (or silence, block None), in seconds of the recording."""
    block: int | None
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


def decode(pcm: bytes) -> list[Run]:
    """The recording as runs of source blocks: the strongest tone slot every 25 ms over a 0.1 s window."""
    import numpy as np

    x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32)
    win, hop = 1600, 400
    if len(x) < win:
        return []
    n = 1 + (len(x) - win) // hop
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop][:n] * np.hanning(win)
    spec = np.abs(np.fft.rfft(frames, axis=1))
    bins = np.array([tone_hz(i) * win // RATE for i in range(SLOTS)])
    mag = spec[:, bins]
    best = mag.argmax(axis=1)
    loud = (np.sqrt((frames ** 2).mean(axis=1)) > 300) & (mag.max(axis=1) >= 0.5 * spec[:, 10:].max(axis=1))
    runs: list[Run] = []
    for k in range(n):
        label = int(best[k]) if loud[k] else None
        centre = (k * hop + win / 2) / RATE
        if runs and runs[-1].block == label:
            runs[-1].end = centre + hop / RATE
        else:
            runs.append(Run(label, centre, centre + hop / RATE))
    return runs


def blocks(runs: list[Run], min_silence: float = 0.1) -> tuple[list[int], list[Run]]:
    """The source blocks a recording holds, in order, and its silent stretches longer than `min_silence` s.

    Block numbers are slots, so a clip of up to SLOTS blocks decodes to its own indices."""
    held = [r.block for r in runs if r.block is not None]
    silences = [r for r in runs if r.block is None and r.length > min_silence and 0 < r.start and r is not runs[-1]]
    return held, silences


def describe(held: list[int]) -> str:
    """`0-41, 54-89` for a list of block numbers."""
    if not held:
        return "nothing"
    spans, start = [], held[0]
    for prev, cur in zip(held, held[1:] + [None], strict=True):
        if cur != prev + 1:
            spans.append(f"{start}-{prev}" if start != prev else f"{start}")
            start = cur
    return ", ".join(spans)


def segments(held: list[int]) -> list[tuple[int, int]]:
    """Contiguous ascending stretches of block numbers, as (first, last)."""
    out: list[tuple[int, int]] = []
    for b in held:
        if out and b == out[-1][1] + 1:
            out[-1] = (out[-1][0], b)
        else:
            out.append((b, b))
    return out


def t0_bound(rows: list[tuple[float, int]], clip_at: Callable[[int], float | None]) -> float | None:
    """An upper bound on the wall time the input's first block played: a stored sample can only exist once played,
    so for every observation (t, n) with n samples held, t0 <= t - clip time of sample n. `clip_at(n)` gives that
    clip time (None where unknown)."""
    best = None
    for t, n in rows:
        if n <= 0:
            continue
        c = clip_at(n)
        if c is not None:
            best = t - c if best is None else min(best, t - c)
    return best


class PhoneWatch:
    """Samples the app's local audio.pcm for the session that appears under `home` (the server's FAMILIAR_HOME) every
    `every` s, as (unix time, samples), and copies the file once when `copy_when(now)` first holds."""

    def __init__(self, run, home: Path, every: float = 0.25, copy_when: Callable[[float], bool] | None = None):
        self.run = run
        self.home = home
        self.every = every
        self.copy_when = copy_when
        self.rows: list[tuple[float, int]] = []
        self.copy: tuple[float, bytes] | None = None
        self.path: Path | None = None
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> PhoneWatch:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(10)

    def _locate(self) -> Path | None:
        """The app's file for the server's session, found under this run's own simulator's data folder (simctl can
        block while xcodebuild drives the device, so it is not asked)."""
        from ios import LOCAL_SESSIONS, find_session, session_meta

        d = find_session(self.home)
        if d is None or not self.run.sim.udid:
            return None
        with contextlib.suppress(OSError, ValueError, KeyError):
            sid = session_meta(d)["session_id"]
            apps = Path("~/Library/Developer/CoreSimulator/Devices").expanduser() / self.run.sim.udid / "data" / \
                "Containers" / "Data" / "Application"
            for found in apps.glob(f"*/{LOCAL_SESSIONS}/{sid}/audio.pcm"):
                return found
        return None

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                if self.path is None:
                    self.path = self._locate()
                n = 0
                if self.path is not None:
                    with contextlib.suppress(OSError):
                        n = self.path.stat().st_size // 2
                now = time.time()
                self.rows.append((now, n))
                if self.copy is None and self.path is not None and self.copy_when and self.copy_when(now):
                    with contextlib.suppress(OSError):
                        self.copy = (now, self.path.read_bytes())
                self._stop.wait(self.every)
        except BaseException as e:  # a watcher must never take the check down silently
            self.error = repr(e)

    def at(self, t: float) -> int:
        n = 0
        for when, value in self.rows:
            if when > t:
                break
            n = value
        return n

    def between(self, a: float, b: float) -> list[tuple[float, int]]:
        return [(t, n) for t, n in self.rows if a <= t <= b]


def wav_pcm(path: Path) -> bytes:
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes())
