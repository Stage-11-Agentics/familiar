"""AI out on the stub server: no audio stored and no model request while out; the gap is two local-time events."""
import asyncio
import datetime as dt
import json
import threading

from aiohttp.test_utils import TestClient, TestServer

from familiar import engines, protocol, server

TONE = b"\x10\x00" * 8000


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def test_ai_out_gap(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private",
                                "input": "file", "sample_rate": 16000})
            await next_of(ws, "started")
            for i in range(2):
                await ws.send_bytes(protocol.pack_frame(i * 8000, TONE))
            await next_of(ws, "ack", samples=16000)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            for i in range(2, 6):
                await ws.send_bytes(protocol.pack_frame(i * 8000, TONE))
            await ws.send_json({"type": "say", "text": "hello while out"})
            await asyncio.sleep(0.6)
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            await ws.send_bytes(protocol.pack_frame(16000, TONE))
            await next_of(ws, "ack", samples=24000)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await ws.close()

    asyncio.run(scenario())
    (d,) = list((tmp_path / "personal" / "sessions").glob("*/*"))
    assert (d / "audio.pcm").stat().st_size == 3 * 8000 * 2
    events = lines(d / "events.jsonl")
    out = [e for e in events if e["kind"] == "ai_out"]
    back = [e for e in events if e["kind"] == "ai_in"]
    assert len(out) == 1 and len(back) == 1
    t_out, t_in = dt.datetime.fromisoformat(out[0]["at"]), dt.datetime.fromisoformat(back[0]["at"])
    assert t_out.utcoffset() is not None and t_in > t_out
    reqs = lines(d / "requests.jsonl") if (d / "requests.jsonl").exists() else []
    for r in reqs:
        assert not t_out < dt.datetime.fromisoformat(r["at"]) < t_in




def test_backend_gives_up_retry_when_out():
    from types import SimpleNamespace

    from familiar.listener import LiveBackend

    class Overloaded(Exception):
        status_code = 529

    calls = []

    class Messages:
        def stream(self, **_request):
            calls.append(1)
            raise Overloaded()

    backend = LiveBackend(SimpleNamespace(messages=Messages()), "fake")
    backend.set_out(True)
    assert backend.call({}).reason == "ai_out" and calls == []
    backend.set_out(False)
    threading.Timer(0.2, lambda: backend.set_out(True)).start()
    assert backend.call({}).reason == "ai_out" and calls == [1]


def test_held_lines_and_says_reach_listener_once_in_order(tmp_path, monkeypatch):
    """Lines transcribed at the cut and says typed while out are delivered once, in order, after ai_in."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    seen: list[tuple[str, str]] = []

    class CutStt:
        async def feed(self, pcm, first):
            return []

        async def cut(self):
            return [{"text": "before the pause", "audio_start": 0.0, "audio_end": 1.0, "final": True}]

        async def finish(self):
            return []

    class Recorder:
        async def heard(self, line, now):
            seen.append(("heard", line["text"]))
            return []

        async def said(self, text, now):
            seen.append(("said", text))
            return []

        async def tick(self, now):
            seen.append(("tick", ""))
            return []

    async def scenario() -> None:
        hub = server.Hub(lambda rate: CutStt(), lambda info: Recorder())
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private",
                                "input": "file", "sample_rate": 16000})
            await next_of(ws, "started")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "transcript")
            await ws.send_json({"type": "say", "text": "typed while out"})
            await next_of(ws, "event", kind="say")
            await asyncio.sleep(0.3)
            assert [s for s in seen if s[0] != "tick"] == []
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            await asyncio.sleep(0.3)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await ws.close()

    asyncio.run(scenario())
    assert [s for s in seen if s[0] != "tick"] == [("heard", "before the pause"), ("said", "typed while out")]
