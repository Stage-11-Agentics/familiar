"""A viewer that follows `latest` (the lens, the web panel) follows a session its phone reopens: after a restart (the
session closed by the server as it stopped) and after the grace period (closed because its phone never returned). A
viewer watching one session by its id, or already on a live session, is never moved."""
import asyncio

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


async def drain(ws, seconds=0.3):
    """Every message that comes within `seconds`."""
    out = []
    while True:
        try:
            out.append(await asyncio.wait_for(ws.receive_json(), seconds))
        except asyncio.TimeoutError:
            return out


def viewers_of(hub, sid):
    return len(hub.live[sid].viewers)


def test_latest_viewer_follows_a_session_reopened_after_a_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            await phone.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(phone, "ack", samples=8000)
            await hub.shutdown()                          # a deploy: closed by the server as it stopped

        hub2 = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub2))) as client2:
            lens = await client2.ws_connect("/ws")        # the lens is back first: `latest` is the session on disk
            await lens.send_json({"type": "watch", "session_id": "latest"})
            await next_of(lens, "event", kind="stopped", reason=protocol.SHUTDOWN_REASON)
            await next_of(lens, "status")
            pinned = await client2.ws_connect("/ws")      # a viewer of this one session, by its id: never moved
            await pinned.send_json({"type": "watch", "session_id": sid})
            await next_of(pinned, "status")

            phone = await client2.ws_connect("/ws")
            await phone.send_json({"type": "resume", "session_id": sid})
            assert (await next_of(phone, "resumed"))["next_sample"] == 8000
            await next_of(lens, "event", kind="reconnect")   # the lens follows the reopened session live
            assert viewers_of(hub2, sid) == 1
            await phone.send_bytes(protocol.pack_frame(8000, TONE))
            await next_of(phone, "ack", samples=16000)
            assert not [m for m in await drain(pinned) if m.get("kind") == "reconnect"]
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped", session_id=sid)
            await next_of(lens, "event", kind="stopped")
            await hub2.shutdown()

    asyncio.run(scenario())


def test_latest_viewer_follows_a_session_reopened_after_the_grace_period(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "GRACE", 0.2)

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            lens = await client.ws_connect("/ws")         # the lens follows the live session
            await lens.send_json({"type": "watch", "session_id": "latest"})
            await next_of(lens, "status")
            assert viewers_of(hub, sid) == 1
            await phone.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(phone, "ack", samples=8000)
            await phone.close()                           # the phone is away past the grace period
            await next_of(lens, "event", kind="stopped", reason=server.GRACE_REASON)
            for _ in range(100):
                if sid not in hub.live:
                    break
                await asyncio.sleep(0.02)
            assert sid not in hub.live

            phone = await client.ws_connect("/ws")
            await phone.send_json({"type": "resume", "session_id": sid})
            assert (await next_of(phone, "resumed"))["next_sample"] == 8000
            await next_of(lens, "event", kind="reconnect")   # the lens follows the reopened session live
            assert viewers_of(hub, sid) == 1
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped", session_id=sid)
            await next_of(lens, "event", kind="stopped")
            await hub.shutdown()

    asyncio.run(scenario())
