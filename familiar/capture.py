"""(w14) When a line was heard: the time a position in a session's stored audio was captured, on the talk clock.

The phone writes every sample to its own file before it sends it and, after a dropout, re-sends what the server has not
acknowledged (PROTOCOL.md, "The phone's recording comes first"). So the stored audio is what was captured, in order,
less the stretches off the record (their samples are never stored) and any stretch the phone recorded nothing (an app
that was killed). A position's capture time is the session's start, plus the audio before it, plus the seconds off the
record before it, plus those stretches. Audio sent late after a dropout is so timed when it was heard, not when it
arrived, and a line is filed under the talk it was heard in.

A stretch the phone recorded nothing is found from how the audio arrives, all the time (a killed app, or a stall with
the socket kept: a phone call, the input engine restarting). Live, the stored audio's end lags the clock by under a
second or two. When the lag reaches GAP_MIN_S it is watched: a backlog arrives faster than real time, so its lag
shrinks, and one that falls below GAP_MIN_S again was only late; a lag that holds steady (live again) is time nothing
was recorded. Steady means the least lags of the two halves of the last STEADY_S differ by no more than STEADY_DRIFT_S,
so a backlog drained faster than about 1.01x real time is never steady; one barely faster (1.005x) can read as a gap.
The gap is placed where live audio began: the first chunk since the watch began whose lag is within LIVE_JITTER_S of
the steady lag (after a killed app's backlog, not at the resume). A watch with no verdict after WATCH_MAX_S of audio
arriving ends with no gap, and the lag it ended at is then accepted until it rises GAP_MIN_S above its least since.
While a watch runs (`unsettled`) a line's time may be early by the gap not yet found.

A gap is recorded once, as the session event `capture_gap` `{samples, seconds}` (in events.jsonl, sent to no client),
so a restart and every other reader time the same lines the same way.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from collections import deque
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from familiar import clock

GAP_EVENT = "capture_gap"
GAP_MIN_S = 20.0          # a lag this long is watched; held steady, it is a stretch the phone recorded nothing
STEADY_S = 30.0           # the lag is steady over this long, in two halves...
STEADY_DRIFT_S = 0.15     # ...when the two halves' least lags differ by no more than this (live again)
LIVE_JITTER_S = 1.0       # the gap is placed at the first chunk whose lag is this close to the steady lag
WATCH_MAX_S = 300.0       # a watch with no verdict after this long of audio arriving ends with no gap
WATCH_HARD_S = 600.0      # and any watch ends this long after it began, time across a reconnect aside (audio in bursts)
WATCH_KEEP = 20_000       # chunks kept for placing a gap


def wall_to_talk(emitted_at: Any) -> dt.datetime | None:
    """A file's wall time (`emitted_at`, `started_at`) on the talk clock."""
    try:
        wall = dt.datetime.fromisoformat(str(emitted_at)).timestamp()
    except (TypeError, ValueError):
        return None
    return dt.datetime.fromtimestamp(wall + clock.now().timestamp() - time.time()).astimezone()


def _wall(at: Any) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(at)).timestamp()
    except ValueError:
        return None


def off_record(events: Iterable[dict[str, Any]], samples: int
               ) -> tuple[list[tuple[int, float]], tuple[int, float | None] | None]:
    """A session's off-the-record spans from its events: each closed one as (samples stored before it, wall seconds
    out), and one still open as (samples stored before it, its start in epoch seconds), or None. An `ai_out` from
    before it carried `samples` counts the samples stored at the next known point (`samples`, for a span still open)."""
    closed: list[tuple[int, float]] = []
    out: tuple[int | None, float | None] | None = None
    for e in events:
        if e.get("kind") == "ai_out" and out is None:
            n = e.get("samples")
            out = (n if isinstance(n, int) else None, _wall(e.get("at")))
        elif e.get("kind") == "ai_in" and out is not None:
            began, ended = out[1], _wall(e.get("at"))
            before = out[0] if out[0] is not None else (closed[-1][0] if closed else 0)
            closed.append((before, max(0.0, ended - began) if began is not None and ended is not None else 0.0))
            out = None
    if out is None:
        return closed, None
    return closed, (out[0] if out[0] is not None else samples, out[1])


def gaps_of(events: Iterable[dict[str, Any]]) -> list[tuple[int, float]]:
    """The stretches the phone recorded nothing, from a session's `capture_gap` events: (where, seconds)."""
    out = []
    for e in events:
        if e.get("kind") == GAP_EVENT and isinstance(e.get("samples"), int) and isinstance(e.get("seconds"),
                                                                                           (int, float)):
            out.append((e["samples"], float(e["seconds"])))
    return out


class CaptureClock:
    """When each position of one session's stored audio was captured, on the talk clock (epoch seconds)."""

    def __init__(self, started_at: float, rate: int, pauses: Iterable[tuple[int, float]] = (),
                 gaps: Iterable[tuple[int, float]] = (), stored: int = 0) -> None:
        self.started_at, self.rate = started_at, rate
        self.pauses = list(pauses)                  # (samples stored before it, seconds off the record)
        self.gaps = list(gaps)                      # (samples stored before it, seconds nothing was recorded)
        self.end = stored                           # the stored audio's end: the next chunk's first sample
        self.floor = 0.0                            # a lag accepted unwatched: 0, or the least since a watch ended open
        self.last: float | None = None              # when the last chunk arrived
        self.cut = False                            # a resume since the last chunk
        self.watching = False
        self.since = 0.0                            # when the watch began, moved on by the time no audio arrived
        self.began = 0.0                            # when the watch began, moved on only across a reconnect
        self.window: deque[tuple[float, float]] = deque()                    # (now, lag) over the last STEADY_S
        self.history: deque[tuple[float, int]] = deque(maxlen=WATCH_KEEP)   # (lag, first sample) since the watch began

    @classmethod
    def of_session(cls, folder: Path) -> CaptureClock | None:
        """A session folder's clock, from session.json and its events; None when they cannot be read."""
        from familiar.store import AUDIO, EVENTS, SESSION_JSON, read_jsonl
        try:
            meta = json.loads((folder / SESSION_JSON).read_text())
            started = wall_to_talk(meta.get("started_at"))
            events = read_jsonl(folder / EVENTS) if (folder / EVENTS).exists() else []
            samples = (folder / AUDIO).stat().st_size // 2 if (folder / AUDIO).exists() else 0
        except (OSError, ValueError):
            return None
        if started is None:
            return None
        return cls(started.timestamp(), int(meta.get("sample_rate") or 16000), off_record(events, samples)[0],
                   gaps_of(events), stored=samples)

    def at(self, seconds: float) -> float:
        """The talk clock epoch the audio `seconds` into the stored audio was captured."""
        n = seconds * self.rate
        return (self.started_at + seconds + sum(s for before, s in self.pauses if before <= n)
                + sum(s for before, s in self.gaps if before <= n))

    def line(self, audio_end: float, emitted: float) -> float:
        """A line's time: when its last word was captured, never after it was emitted (`emitted`, talk clock)."""
        try:
            return min(self.at(float(audio_end)), emitted)
        except (TypeError, ValueError):
            return emitted

    # watching the audio arrive (the live session only) -------------------------------------------------------------
    def resumed(self, next_sample: int) -> None:
        """The phone resumed and sends from `next_sample`. A watch running goes on, its steadiness shown anew."""
        self.end, self.cut = next_sample, True

    def unsettled(self) -> bool:
        """True while a lag of GAP_MIN_S or more is watched with no verdict: a line heard now may be timed early."""
        return self.watching

    def received(self, end_sample: int, now: float) -> tuple[int, float] | None:
        """Audio is stored up to `end_sample` at `now` (talk clock). A lag behind the clock of GAP_MIN_S or more that
        holds steady (live again) is a stretch the phone recorded nothing, placed where live audio began: returned
        once, (where, seconds), for the caller to record as `capture_gap`, and counted from now on."""
        first, self.end = min(self.end, end_sample), end_sample
        lag = now - self.at(end_sample / self.rate)
        last, cut, self.last, self.cut = self.last, self.cut, now, False
        if not self.watching:
            self.floor = max(0.0, min(self.floor, lag))
            if lag < self.floor + GAP_MIN_S:
                return None
            self.watching, self.since, self.began = True, now, now
            self.window.clear()
            self.history.clear()
        elif lag < self.floor + GAP_MIN_S:          # caught up: a backlog, nothing missing
            self.watching = False
            return None
        elif last is not None and (cut or now - last >= GAP_MIN_S):    # no audio to judge by in between
            self.since += now - last
            self.began += now - last if cut else 0.0
            self.window.clear()
        self.history.append((lag, first))
        self.window.append((now, lag))
        while len(self.window) > 1 and self.window[1][0] <= now - STEADY_S:
            self.window.popleft()
        if now - self.window[0][0] >= STEADY_S:
            half = self.window[0][0] + (now - self.window[0][0]) / 2
            early = min(x for t, x in self.window if t <= half)
            late = min((x for t, x in self.window if t > half), default=early)
            if abs(early - late) <= STEADY_DRIFT_S:     # live again: a steady lag
                where = next((s for x, s in self.history if abs(x - late) <= LIVE_JITTER_S), first)
                gap = (where, round(late - self.floor, 3))  # beyond a lag accepted before (a watch gave up)
                self.gaps.append(gap)
                self.watching = False
                return gap
        if now - self.since >= WATCH_MAX_S or now - self.began >= WATCH_HARD_S:   # no verdict: the lag stands
            self.watching, self.floor = False, lag
        return None
