"""Integration seams the rehearsal (S9) exercises: the server, its engines and a viewer together."""
import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from familiar import protocol, server

TONE = b"\x10\x00" * 8000


class TailStt:
    """Holds every line until the session stops, as a streaming engine does with its last buffered audio."""

    def __init__(self, sample_rate: int) -> None:
        self.samples = 0

    async def feed(self, pcm: bytes, first_sample: int) -> list[dict]:
        self.samples = first_sample + len(pcm) // 2
        return []

    async def finish(self) -> list[dict]:
        return [{"text": "last words", "audio_start": 0.0, "audio_end": self.samples / 16000, "final": True}]


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def test_render_after_stop_is_kept(tmp_path, monkeypatch):
    """A line emitted while the session finalizes is still recorded as rendered when the viewer reports it."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(TailStt, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": "latest"})
            producer = await client.ws_connect("/ws")
            await producer.send_json({"type": "start", "realm": "personal", "agent": "gregorovich",
                                      "canon": "private", "input": "file", "sample_rate": 16000})
            await next_of(producer, "started")
            await producer.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(producer, "ack", samples=8000)
            await producer.send_json({"type": "stop"})
            await next_of(producer, "stopped")
            line = await next_of(viewer, "transcript")
            await next_of(viewer, "event", kind="stopped")
            await viewer.send_json({"type": "rendered", "id": line["id"]})
            await viewer.send_json({"type": "say", "text": "after stop"})
            err = await next_of(viewer, "error")
            assert err["code"] == "bad_message"
            for ws in (viewer, producer):
                await ws.close()
            return line["id"]

    line_id = asyncio.run(scenario())
    (d,) = list((tmp_path / "personal" / "sessions").glob("*/*"))
    renders = [json.loads(x) for x in (d / "renders.jsonl").read_text().splitlines() if x.strip()]
    assert [r["id"] for r in renders] == [line_id]
    assert renders[0]["emitted_at"] and renders[0]["rendered_at"]


def test_replay_waits_out_the_servers_finalize():
    """The replay must not give up on `stopped` while the server still waits on a model request in flight."""
    from familiar import replay

    assert replay.STOP_WAIT > server.FINISH_TIMEOUT


class CutStt(TailStt):
    """Holds lines until a cut or the stop, and says which."""

    async def cut(self) -> list[dict]:
        return [{"text": "before the pause", "audio_start": 0.0, "audio_end": self.samples / 16000, "final": True}]


def test_ai_out_cuts_the_stt(tmp_path, monkeypatch):
    """At AI out the STT is cut: the words before the pause reach the viewer during the gap, not after it."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(CutStt, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private",
                                "input": "file", "sample_rate": 16000})
            await next_of(ws, "started")
            await ws.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(ws, "ack", samples=8000)
            await ws.send_json({"type": "ai_out"})
            line = await next_of(ws, "transcript")
            assert line["text"] == "before the pause" and line["audio_end"] == 0.5
            await ws.send_json({"type": "ai_in"})
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await ws.close()

    asyncio.run(scenario())
