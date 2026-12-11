"""A1's server half: a start repeated with its start_id reattaches the session it opened (a lost `started` never makes
a second session), and a producer back after the grace period reopens its session for the tail it kept recording."""
import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from familiar import protocol, server

TONE = b"\x10\x00" * 8000
START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def sessions(home):
    return sorted((home / "personal" / "sessions").glob("*/*"))


def events(d):
    return [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines() if x.strip()]


def test_repeated_start_id_reattaches(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "start_id": "phone-a1"})
            first = await next_of(ws, "started")
            assert first["next_sample"] == 0
            await ws.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(ws, "ack", samples=8000)
            await ws.close()                                    # as if `started` had never reached the phone

            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "start_id": "phone-a1"})
            again = await next_of(ws, "started")
            assert again["session_id"] == first["session_id"]
            assert again["next_sample"] == 8000
            await ws.send_bytes(protocol.pack_frame(8000, TONE))
            await next_of(ws, "ack", samples=16000)

            other = await client.ws_connect("/ws")             # another start_id is another session
            await other.send_json({**START, "start_id": "phone-b"})
            assert (await next_of(other, "started"))["session_id"] != first["session_id"]
            await other.send_json({"type": "stop"})
            await next_of(other, "stopped")

            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

            ws = await client.ws_connect("/ws")                # a start repeated after the stop is told it ended
            await ws.send_json({**START, "start_id": "phone-a1"})
            late = await next_of(ws, "started")
            assert (late["session_id"], late["next_sample"]) == (first["session_id"], 16000)
            await next_of(ws, "stopped", session_id=first["session_id"])

            bad = await client.ws_connect("/ws")
            await bad.send_json({**START, "start_id": "not/an id"})
            assert (await next_of(bad, "error"))["code"] == "bad_message"

    asyncio.run(scenario())
    assert len(sessions(tmp_path)) == 2
    d = next(d for d in sessions(tmp_path) if json.loads((d / "session.json").read_text())["start_id"] == "phone-a1")
    assert (d / "audio.pcm").stat().st_size == 16000 * 2


def test_resume_after_grace_reopens_for_the_tail(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "GRACE", 0.2)

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(ws, "ack", samples=8000)
            await ws.close()
            for _ in range(100):                                # the grace period runs out: finalized
                await asyncio.sleep(0.05)
                if sid not in hub.live:
                    break
            assert sid not in hub.live

            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            resumed = await next_of(ws, "resumed")
            assert resumed["next_sample"] == 8000
            for i in (1, 2):
                await ws.send_bytes(protocol.pack_frame(i * 8000, TONE))
            await next_of(ws, "ack", samples=24000)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", session_id=sid)

            ws = await client.ws_connect("/ws")                # stopped by its producer: only acknowledged
            await ws.send_json({"type": "resume", "session_id": sid})
            assert (await next_of(ws, "resumed"))["next_sample"] == 24000
            await next_of(ws, "stopped", session_id=sid)

    asyncio.run(scenario())
    (d,) = sessions(tmp_path)
    assert (d / "audio.pcm").stat().st_size == 24000 * 2
    meta = json.loads((d / "session.json").read_text())
    assert meta["stopped_at"]
    reasons = [e.get("reason") for e in events(d) if e["kind"] == "stopped"]
    assert reasons == [server.GRACE_REASON, None]
