import asyncio
import io
import json
import math
from types import SimpleNamespace

import aiohttp
from aiohttp import test_utils

from familiar import engines, server
from familiar.replay import RATE, Replayer, make_plan


def plan(duration, **kw):
    args = dict(drop=0.0, consent_at=None, pause_at=None, resume_at=None, stop_after=None)
    return make_plan(duration, **{**args, **kw})


async def wait_acked(rp, task, samples, timeout):
    """Waits until `rp` has samples acked. A replay that ends first, or no ack within `timeout`, fails at once
    instead of hanging."""
    deadline = asyncio.get_running_loop().time() + timeout
    while rp.acked < samples:
        if task.done():  # the replay ended before the ack: surface why
            task.result()
            raise AssertionError(f"replay finished with only {rp.acked} samples acked")
        if asyncio.get_running_loop().time() > deadline:
            task.cancel()
            raise AssertionError(f"no ack for the first second within {timeout} s (acked {rp.acked})")
        await asyncio.sleep(0.02)


def test_ack_wait_early_exit_fails_fast():
    """A replay that exits before its first ack makes the wait fail, not hang (bounded by an outer timeout)."""
    async def scenario():
        rp = SimpleNamespace(acked=0)

        async def exits():
            return None

        task = asyncio.create_task(exits())
        await asyncio.wait_for(wait_acked(rp, task, RATE, 30), 2)

    try:
        asyncio.run(scenario())
    except AssertionError as e:
        assert "only 0 samples acked" in str(e)
    else:
        raise AssertionError("the wait returned for a replay that never acked")


def test_ack_wait_deadline_fails_a_stalled_replay():
    """A replay that stays up but never acks hits the wait's deadline well inside the outer timeout."""
    async def scenario():
        rp = SimpleNamespace(acked=0)
        task = asyncio.create_task(asyncio.sleep(60))
        try:
            await asyncio.wait_for(wait_acked(rp, task, RATE, 0.2), 2)
        finally:
            task.cancel()

    try:
        asyncio.run(scenario())
    except AssertionError as e:
        assert "no ack" in str(e)
    else:
        raise AssertionError("the wait returned for a replay that never acked")


def test_tail_samples_kept():
    n = 16002
    pcm = bytes(range(256)) * (n * 2 // 256 + 1)
    pcm = pcm[: n * 2]
    assert plan(n / RATE).stream(pcm) == pcm


def test_overlapping_gaps_merge_and_consent_zero_kept():
    p = plan(30, consent_at=10, pause_at=5, resume_at=15)
    assert p.skipped == [(0.0, 15.0)]
    assert p.stream_samples(30) == 15 * RATE
    assert plan(10, consent_at=0).consent_at == 0.0


class VirtualClock:
    """The replayer's capture clock and pacing sleep in the test's hands: a sleep advances the clock instead of
    waiting, and the clip may run only as far as `limit` (virtual seconds); at its next step past that the stream
    stands still until the test lets it run further. Before this (Dec 3, 2:09 PM) the clip ran on the wall clock,
    6 s at speed 12, and under a loaded gate it ended inside the pause: the replayer sent stop 2 ms after ai_out,
    and the test's ai_in met a stopped session."""

    def __init__(self, limit: float):
        self.now = 1000.0
        self.limit = self.now + limit
        self.changed = asyncio.Event()

    def __call__(self) -> float:
        return self.now

    def let_run(self, seconds: float = math.inf) -> None:
        self.limit = self.now + seconds
        self.changed.set()

    async def sleep(self, seconds: float) -> None:
        target = self.now + seconds
        while target > self.limit:
            self.changed.clear()
            await self.changed.wait()
        self.now = max(self.now, target)
        await asyncio.sleep(0)


def test_remote_pause_drops_paused_span_and_resumes_contiguous(tmp_path, monkeypatch):
    """A pause pressed in the panel during a replay: nothing from the paused span is stored or backfilled."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    pcm = b"".join((1000 + n).to_bytes(2, "little") * (RATE // 2) for n in range(12))

    async def expect(ws, type_, **fields):
        while True:
            row = await asyncio.wait_for(ws.receive_json(), 10)
            if row.get("type") == type_ and all(row.get(k) == v for k, v in fields.items()):
                return row

    async def scenario() -> bytes:
        hub = server.Hub(None, engines.FakeListener)
        clock = VirtualClock(1.5 / 12)                        # the clip may run to its 1.5th second, then stands
        async with test_utils.TestClient(test_utils.TestServer(server.build_app(hub))) as client:
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": "latest"})
            rp = Replayer(str(client.make_url("/ws")).replace("http:", "ws:"), pcm, plan(6.0),
                          {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private",
                           "input": "file", "sample_rate": RATE}, speed=12, log=io.StringIO(),
                          clock=clock, sleep=clock.sleep)
            task = asyncio.create_task(rp.run())
            await expect(viewer, "event", kind="started")
            await wait_acked(rp, task, RATE, 10)
            await viewer.send_json({"type": "ai_out"})
            await expect(viewer, "event", kind="ai_out")
            live = hub.live[rp.session_id]
            held = live.next_sample
            await asyncio.sleep(0.05)
            assert live.next_sample == held
            clock.now += 1.0 / 12                             # one clip second passes while he is off
            await viewer.send_json({"type": "ai_in"})
            await expect(viewer, "event", kind="ai_in")
            clock.let_run()                                   # and the stream goes on to the clip's end
            await asyncio.wait_for(task, 15)
            return (live.session.path / "audio.pcm").read_bytes()

    audio = asyncio.run(scenario())
    # the stored audio is a prefix of the clip followed by its tail: one contiguous span was dropped, none backfilled
    cut = next((i for i in range(0, len(audio), 2) if audio[i:i + 2] != pcm[i:i + 2]), len(audio))
    assert 0 < cut < len(audio) < len(pcm)
    assert audio[cut:] == pcm[len(pcm) - (len(audio) - cut):]


def _read_stopped(stop_sent, acked, seconds=6):
    """Feed one `stopped` to a replayer's reader; report whether it was an early (incomplete) stop."""
    class Ws:
        def __aiter__(self):
            return self._rows()

        async def _rows(self):
            yield SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data=json.dumps({"type": "stopped", "session_id": "s"}))

    pcm = bytes(seconds * RATE * 2)
    r = Replayer("ws://x", pcm, plan(seconds), {"type": "start"}, 1, log=io.StringIO())
    r.ws, r.stop_sent, r.acked = Ws(), stop_sent, acked
    asyncio.run(r.read())
    assert r.stopped.is_set()
    return r.early_stop


def test_stopped_after_our_stop_is_success_even_if_cut_spans_were_skipped():
    assert _read_stopped(stop_sent=True, acked=16000) is False


def test_stopped_with_every_permitted_sample_stored_is_success():
    assert _read_stopped(stop_sent=False, acked=6 * RATE) is False


def test_stopped_before_our_stop_with_audio_missing_is_early():
    assert _read_stopped(stop_sent=False, acked=RATE) is True
