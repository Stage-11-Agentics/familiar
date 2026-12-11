"""W12 one session (Dec 3: a session streamed for two hours after its End): `familiar sessions` lists the open ones,
`familiar stop` ends one from the server, a `start` may carry the phone's `began_at`, and two starts within 10 s of
each other are logged `two_starts`."""
import argparse
import asyncio
import datetime as dt
import fcntl
import json
import os
import shutil
import signal
import socket
import ssl
import subprocess
import time
from array import array
from types import SimpleNamespace
from unittest import mock

import pytest
from aiohttp import ClientConnectorError, ClientSession, WSMsgType, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

from familiar import cli, protocol, server
from familiar import sessions as fsessions

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}
BEGAN = "2026-12-02T23:33:10.120-08:00"


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def folder(home, sid):
    (d,) = (home / "personal" / "sessions").glob(f"*/{sid}")
    return d


def meta_of(home, sid):
    return json.loads((folder(home, sid) / "session.json").read_text())


def events_of(home, sid):
    return [json.loads(x) for x in (folder(home, sid) / "events.jsonl").read_text().splitlines() if x.strip()]


def logged(err, event):
    return [r for r in (json.loads(x) for x in err.splitlines() if x.startswith("{")) if r.get("event") == event]


async def cli_main(*argv):
    """The CLI as a person runs it, from another thread: it blocks on the server this loop serves."""
    return await asyncio.to_thread(cli.main, list(argv))


def test_familiar_stop_ends_a_live_session_from_the_server(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> str:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json({**START, "began_at": BEGAN})
            sid = (await next_of(phone, "started"))["session_id"]
            await phone.send_bytes(protocol.pack_frame(0, b"\x01\x00" * 16000 * 3))
            await next_of(phone, "ack", samples=48000)

            assert await cli_main("sessions", "--json") == 0
            (row,) = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
            assert (row["session_id"], row["realm"], row["agent"], row["began_at"]) == (
                sid, "personal", "gregorovich", BEGAN)
            assert (row["audio_s"], row["live"]) == (3.0, True)
            assert row["audio_written_at"][:10] == protocol.local_date()
            assert await cli_main("sessions") == 0
            out = capsys.readouterr().out
            assert "1 open session under" in out and f"{sid} · personal · gregorovich · recording" in out
            assert "the phone began Wed Dec 2, 11:33:10 PM" in out and "audio 0:00:03 (3.0 s)" in out

            assert await cli_main("stop", sid, "--port", str(client.port)) == 0
            assert await next_of(phone, "stopped") == {"type": "stopped", "session_id": sid,
                                                       "reason": "stopped from the server"}
            out, err = capsys.readouterr()
            assert f"Stopped {sid} at " in out and "its phone was told `stopped`" in out   # 0.7: no accepts_end
            assert "stays on the phone" in out
            (log,) = logged(err, "stop_from_server")
            assert (log["session"], log["state"], log["producer"]) == (sid, "stopping", True)
            assert sid not in hub.live
            await phone.send_bytes(protocol.pack_frame(48000, b"\x01\x00" * 16000))   # the mic runs on: not taken
            await phone.send_json({"type": "say", "text": "after the end"})
            assert (await next_of(phone, "error"))["code"] == "bad_message"           # the frame came before it

            assert await cli_main("stop", sid, "--port", str(client.port)) == 1         # nothing to stop: unchanged
            out, err = capsys.readouterr()
            assert "already stopped at" in out and logged(err, "stop_from_server")[0]["state"] == "stopped"
            assert await cli_main("stop", "20991231-000000-ffffff", "--port", str(client.port)) == 1
            assert "knows no session" in capsys.readouterr().out
            await phone.close()
            return sid

    sid = asyncio.run(scenario())
    meta = meta_of(tmp_path, sid)
    assert meta["stopped_at"] is not None and meta["began_at"] == BEGAN and "spend" in meta
    stops = [e for e in events_of(tmp_path, sid) if e["kind"] == "stopped"]
    assert [e.get("reason") for e in stops] == ["stopped from the server"]
    assert (folder(tmp_path, sid) / "audio.pcm").stat().st_size == 48000 * 2
    assert cli.main(["sessions"]) == 0
    assert "No open sessions under" in capsys.readouterr().out


def self_signed(tmp_path):
    if shutil.which("openssl") is None:
        pytest.skip("no openssl to make a certificate")
    cert, key = tmp_path / "c.pem", tmp_path / "k.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=familiar.test", "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    return ctx


def test_over_tls_on_familiar_port_a_phone_away_is_told_when_it_comes_back(tmp_path, monkeypatch, capsys):
    """The deployed server speaks TLS with the tailnet host's certificate, on FAMILIAR_PORT."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    tls = self_signed(tmp_path)

    async def scenario() -> None:
        hub = server.Hub(None, None)
        runner = web.AppRunner(server.build_app(hub), access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        monkeypatch.setenv("FAMILIAR_PORT", str(port))
        try:
            async with ClientSession() as http:
                url = f"wss://127.0.0.1:{port}/ws"
                phone = await http.ws_connect(url, ssl=False)
                await phone.send_json(START)
                sid = (await next_of(phone, "started"))["session_id"]
                await phone.close()                                     # a dropout: the session waits for it
                for _ in range(250):
                    if hub.live[sid].producer is None:
                        break
                    await asyncio.sleep(0.02)
                assert await cli_main("stop", sid) == 0
                assert f"Asked {sid} to end" in capsys.readouterr().out   # (w12) asked, not ended, while away
                phone = await http.ws_connect(url, ssl=False)
                await phone.send_json({"type": "resume", "session_id": sid})
                assert (await next_of(phone, "resumed"))["session_id"] == sid
                await next_of(phone, "stopped", session_id=sid, reason="stopped from the server")   # 0.7: as before
                assert sid not in hub.live
                await phone.close()
        finally:
            await hub.shutdown()
            await runner.cleanup()

    asyncio.run(scenario())


def test_no_server_or_one_without_the_route_is_unreachable(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert cli.main(["stop", "20261203-000626-c0ffee", "--port", str(free)]) == 2
    assert f"no server answers on 127.0.0.1:{free}" in capsys.readouterr().err

    async def scenario() -> None:
        async with TestClient(TestServer(web.Application())) as client:   # a server from before w12
            assert await cli_main("stop", "20261203-000626-c0ffee", "--port", str(client.port)) == 2
    asyncio.run(scenario())
    assert "does not take stops" in capsys.readouterr().err
    monkeypatch.setenv("FAMILIAR_PORT", "atlas")
    assert cli.main(["stop", "20261203-000626-c0ffee"]) == 2


def test_the_stop_route_takes_only_this_machine(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> str:
        hub = server.Hub(None, None)
        app = server.build_app(hub)
        async with TestClient(TestServer(app)) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            for header in ("Origin", "Forwarded", "X-Forwarded-For"):     # a browser's page, or through a proxy
                r = await client.post(f"/sessions/{sid}/stop", headers={header: "https://example.com"})
                assert r.status == 403 and (await r.json())["state"] == "refused"
            transport = mock.Mock()
            transport.get_extra_info.side_effect = lambda k, d=None: ("100.64.0.7", 50000) if k == "peername" else d
            request = make_mocked_request("POST", f"/sessions/{sid}/stop", app=app, transport=transport,
                                          match_info={"sid": sid})
            assert request.remote == "100.64.0.7"
            assert (await server.stop_handler(request)).status == 403   # the tailnet, not this machine
            assert sid in hub.live and not hub.live[sid].stopping
            await phone.send_json({"type": "stop"})                    # the phone's own End: no reason
            assert await next_of(phone, "stopped") == {"type": "stopped", "session_id": sid}
            return sid

    sid = asyncio.run(scenario())
    assert [e.get("reason") for e in events_of(tmp_path, sid) if e["kind"] == "stopped"] == [None]


@pytest.mark.parametrize("value", [1733211190, None, "yesterday", "2026-12-02T23:33:10", {"at": BEGAN}, "x" * 65])
def test_began_at_of_the_wrong_kind_is_ignored_never_refused(value, tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> str:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json({**START, "began_at": value})
            sid = (await next_of(phone, "started"))["session_id"]
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return sid

    sid = asyncio.run(scenario())
    assert "began_at" not in meta_of(tmp_path, sid)
    started = next(e for e in events_of(tmp_path, sid) if e["kind"] == "started")
    assert "began_at" not in started


def test_began_at_is_kept_and_two_starts_are_logged(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> tuple[str, str, str]:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            a, b, c = [await client.ws_connect("/ws") for _ in range(3)]
            await a.send_json({**START, "began_at": BEGAN, "start_id": "phone-a"})
            sid_a = (await next_of(a, "started"))["session_id"]
            await b.send_json({**START, "start_id": "phone-b"})
            sid_b = (await next_of(b, "started"))["session_id"]
            await a.send_json({"type": "stop"})
            await next_of(a, "stopped")
            hub.live[sid_b].begun -= server.TWO_STARTS_S + 1             # as if B started 11 s ago
            await c.send_json(START)
            sid_c = (await next_of(c, "started"))["session_id"]
            for ws in (b, c):
                await ws.send_json({"type": "stop"})
                await next_of(ws, "stopped")
            return sid_a, sid_b, sid_c

    sid_a, sid_b, sid_c = asyncio.run(scenario())
    meta = meta_of(tmp_path, sid_a)
    assert (meta["began_at"], meta["start_id"]) == (BEGAN, "phone-a")
    started = next(e for e in events_of(tmp_path, sid_a) if e["kind"] == "started")
    assert started["began_at"] == BEGAN
    err = capsys.readouterr().err
    (two,) = logged(err, "two_starts")                                   # C came 11 s after B, and A had stopped
    assert (two["session"], two["other"]) == (sid_b, sid_a) and 0 <= two["gap_s"] < 2
    assert set(two) == {"at", "event", "session", "other", "gap_s"}
    assert next(r for r in logged(err, "event") if r["kind"] == "started" and r["session"] == sid_a)[
        "began_at"] == BEGAN


def write_session(home, realm, sid, started, *, stopped=None, began=None, seconds=0.0, written=None):
    d = home / realm / "sessions" / started[:10] / sid
    d.mkdir(parents=True)
    meta = {"session_id": sid, "realm": realm, "agent": "gregorovich", "canon": "private", "mode": "talk",
            "input": "mic", "sample_rate": 16000, "started_at": started, "stopped_at": stopped}
    if began:
        meta["began_at"] = began
    (d / "session.json").write_text(json.dumps(meta))
    (d / "audio.pcm").write_bytes(b"\0\0" * int(seconds * 16000))
    if written is not None:
        os.utime(d / "audio.pcm", (written, written))


def test_familiar_sessions_reads_the_files_alone(tmp_path, monkeypatch, capsys):
    """No server runs: the Dec 3 pair as the files left them, A ended and B streaming, and an older one left open."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    now = time.time()
    monkeypatch.setattr(fsessions, "time", SimpleNamespace(time=lambda: now))   # the listing's clock is this test's:
    # "(2 s ago)" and "(3 h 0 min ago)" below are exact, however long a loaded gate takes to reach the listing
    # (W16 Chat Offer saw "(3 s ago)", Dec 3, 12:55 PM; the `familiar sessions` CLI reads only time.time()).
    write_session(tmp_path, "personal", "20261203-000626-beef01", "2026-12-03T00:06:26.366-08:00",
                  stopped="2026-12-03T00:06:28.864-08:00", seconds=18.7, written=now - 6000)
    write_session(tmp_path, "personal", "20261203-000626-c0ffee", "2026-12-03T00:06:26.578-08:00",
                  began="2026-12-02T23:33:10.120-08:00", seconds=8464.0, written=now - 2)
    write_session(tmp_path, "company", "20261202-221500-0a0b0c", "2026-12-02T22:15:00.000-08:00",
                  seconds=60.0, written=now - 3 * 3600)
    held = fsessions.hold(tmp_path / "personal" / "sessions" / "2026-12-03" / "20261203-000626-c0ffee" / "audio.pcm")
    assert held is not None                                               # as a running server holds B
    os.utime(held.audio.name, (now - 2, now - 2))
    assert cli.main(["sessions", "--json"]) == 0
    rows = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(r["session_id"], r["realm"], r["live"], r["audio_s"]) for r in rows] == [
        ("20261203-000626-c0ffee", "personal", True, 8464.0), ("20261202-221500-0a0b0c", "company", False, 60.0)]
    assert rows[0]["began_at"] == "2026-12-02T23:33:10.120-08:00" and rows[1]["began_at"] is None
    assert rows[0]["audio_written_at"] == dt.datetime.fromtimestamp(now - 2).astimezone().isoformat(
        timespec="milliseconds")
    assert cli.main(["sessions"]) == 0
    out = capsys.readouterr().out
    assert out.index("c0ffee") < out.index("0a0b0c") and "beef01" not in out
    assert "20261203-000626-c0ffee · personal · gregorovich · recording" in out
    assert "started Thu Dec 3, 12:06:26 AM; the phone began Wed Dec 2, 11:33:10 PM" in out
    assert "audio 2:21:04 (8464.0 s), last written" in out and "(2 s ago)" in out
    assert "20261202-221500-0a0b0c · company · gregorovich · open on disk; no server holds it" in out
    assert "(3 h 0 min ago)" in out and "familiar stop <session_id>" in out
    assert [r["state"] for r in rows] == ["recording", "open on disk; no server holds it"]
    fsessions.release(held)


# --- (w12) the server's End: `familiar stop` asks the phone to end, and takes everything it recorded ----------------

SERVER_STOP = "stopped from the server"
GRACE_CLOSED = "closed by the server; reopens if its phone returns"
RATE = 16000


def pcm(first, count):
    """`count` samples from sample `first`, none repeating within minutes: stored audio equals pcm(0, n) only when
    every sample the phone recorded is there once, in order."""
    return array("h", [(i * i // 89 + 37 * i) % 24001 - 12000 for i in range(first, first + count)]).tobytes()


class Phone:
    """A scripted producer that records ahead of what it sends, as the app does with no link: `recorded` samples on
    the phone, `acked` of them acknowledged by the server. After `end` it records nothing more."""

    def __init__(self, client):
        self.client, self.ws, self.recorded, self.acked = client, None, 0, 0

    async def connect(self):
        self.ws = await self.client.ws_connect("/ws")
        return self

    async def start(self, start_id, accepts_end=True):
        await self.ws.send_json({**START, "start_id": start_id, **({"accepts_end": True} if accepts_end else {})})
        started = await next_of(self.ws, "started")
        self.acked = started["next_sample"]
        return started["session_id"]

    async def resume(self, sid, accepts_end=True):
        """The `resume`, and the message right after its `resumed`."""
        await self.ws.send_json({"type": "resume", "session_id": sid, **({"accepts_end": True} if accepts_end else {})})
        resumed = await next_of(self.ws, "resumed")
        self.acked = resumed["next_sample"]
        return resumed, await asyncio.wait_for(self.ws.receive_json(), 5)

    def record(self, seconds):
        self.recorded += int(seconds * RATE)

    async def send_rest(self):
        if self.recorded > self.acked:
            await self.ws.send_bytes(protocol.pack_frame(self.acked, pcm(self.acked, self.recorded - self.acked)))
            await next_of(self.ws, "ack", samples=self.recorded)
            self.acked = self.recorded

    async def stop(self, gate=None):
        """`stop` once all is sent; the stalled finalize worker let go; its `stopped`."""
        await self.ws.send_json({"type": "stop"})
        if gate is not None:
            gate.set()
        return await next_of(self.ws, "stopped")


def stall_finalize(monkeypatch):
    """A finalize worker that waits for the gate: nothing the server's End sends may wait on a finalize."""
    gate = asyncio.Event()
    real = server.Live.day_settle

    async def stalled(self):
        await gate.wait()
        await real(self)
    monkeypatch.setattr(server.Live, "day_settle", stalled)
    return gate


async def gone(hub, sid):
    for _ in range(250):
        if hub.live[sid].producer is None:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the producer never left")


def crash(hub):
    """As a killed server: nothing finalized, each session left open on disk and held by no server."""
    for live in hub.live.values():
        for handle in (live.grace_handle, live.ack_handle):
            if handle is not None:
                handle.cancel()
        for task in (*live.tasks, live.stt_task, live.lis_task):
            if task is not None:
                task.cancel()
        fsessions.release(getattr(live, "hold", None))
    hub.live.clear()


def state_of(home, sid):
    return {r["session_id"]: r["state"] for r in fsessions.open_sessions(home)}.get(sid)


def kept_end(home, sid):
    meta = meta_of(home, sid)
    asked = [e for e in events_of(home, sid) if e["kind"] == "end_asked"]
    return meta.get("end_asked"), [{k: e[k] for k in e if k not in ("type", "id", "at")} for e in asked]


def assert_ended_with_all(home, sid, phone):
    assert (folder(home, sid) / "audio.pcm").read_bytes() == pcm(0, phone.recorded)
    stops = [e.get("reason") for e in events_of(home, sid) if e["kind"] == "stopped"]
    assert stops[-1] == SERVER_STOP and meta_of(home, sid)["stopped_at"] is not None
    assert state_of(home, sid) is None                                   # finally stopped: not listed


def test_server_stop_asks_a_connected_phone_to_end_and_takes_all_it_recorded(tmp_path, monkeypatch, capsys):
    """Astra's repair check 1, connected: unsent audio on the phone, a stalled finalize worker."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "STOP_WAIT", 1.0)

    async def scenario():
        gate = stall_finalize(monkeypatch)
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            try:
                sid = await phone.start("connected")
                phone.record(1.0)
                await phone.send_rest()
                phone.record(2.0)                                        # no link: on the phone, not sent
                stop = asyncio.create_task(cli_main("stop", sid, "--port", str(client.port)))
                end = await asyncio.wait_for(next_of(phone.ws, "end"), 2.0)
                assert end == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
                asked, events = kept_end(tmp_path, sid)
                assert asked["reason"] == SERVER_STOP and asked["at"][:10] == protocol.local_date()
                assert events == [{"kind": "end_asked", "reason": SERVER_STOP}]
                assert state_of(tmp_path, sid) == "finishing"
                await phone.send_rest()
                await phone.ws.send_json({"type": "stop"})
                assert await stop == 0                                   # its files wait on the stalled worker
                out = capsys.readouterr().out
                assert f"Ending {sid}" in out
                gate.set()
                stopped = await next_of(phone.ws, "stopped")
                assert stopped == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
                return sid, phone
            finally:
                gate.set()

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)
    assert phone.recorded == 3 * RATE


def test_server_stop_while_the_phone_is_away_is_kept_and_sent_when_it_resumes(tmp_path, monkeypatch, capsys):
    """Astra's repair check 1, a phone away that resumes: asked at once, and `end` follows its `resumed`."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        gate = stall_finalize(monkeypatch)
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            try:
                sid = await phone.start("away")
                phone.record(1.0)
                await phone.send_rest()
                await phone.ws.close()                                   # out of range, recording on
                await gone(hub, sid)
                phone.record(2.0)
                assert await asyncio.wait_for(cli_main("stop", sid, "--port", str(client.port)), 2.0) == 0
                assert f"Asked {sid} to end" in capsys.readouterr().out
                assert kept_end(tmp_path, sid)[1] == [{"kind": "end_asked", "reason": SERVER_STOP}]
                assert sid in hub.live and not hub.live[sid].stopping   # nothing ends before the phone has sent all
                assert state_of(tmp_path, sid) == "end asked"
                await phone.connect()
                resumed, after = await phone.resume(sid)
                assert resumed["next_sample"] == RATE
                assert after == {"type": "end", "session_id": sid, "reason": SERVER_STOP}   # first, before all else
                assert state_of(tmp_path, sid) == "finishing"
                await phone.send_rest()
                assert (await phone.stop(gate))["reason"] == SERVER_STOP
                return sid, phone
            finally:
                gate.set()

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)


def test_server_stop_after_a_lost_started_is_sent_after_each_retried_start(tmp_path, monkeypatch, capsys):
    """Astra's repair check 1, a lost `started`: each retry of the start_id is answered `started`, then `end`."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        gate = stall_finalize(monkeypatch)
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            try:
                sid = await phone.start("lost-started")
                await phone.ws.close()                                   # `started` never reached the phone
                await gone(hub, sid)
                phone.record(2.0)
                assert await asyncio.wait_for(cli_main("stop", sid, "--port", str(client.port)), 2.0) == 0
                assert f"Asked {sid} to end" in capsys.readouterr().out
                for _ in range(2):                                       # the retry's link dies too: asked again
                    await phone.connect()
                    await phone.ws.send_json({**START, "start_id": "lost-started", "accepts_end": True})
                    started = await next_of(phone.ws, "started")
                    assert (started["session_id"], started["next_sample"]) == (sid, 0)
                    after = await asyncio.wait_for(phone.ws.receive_json(), 5)
                    assert after == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
                    if _ == 0:
                        await phone.ws.close()
                        await gone(hub, sid)
                await phone.send_rest()
                await phone.stop(gate)
                return sid, phone
            finally:
                gate.set()

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)
    assert len(list((tmp_path / "personal" / "sessions").glob("*/*"))) == 1


def test_server_stop_survives_a_relaunch_and_a_server_restart(tmp_path, monkeypatch, capsys):
    """Astra's repair check 1, relaunch: the phone took `end` and died before sending; the server restarted; the
    relaunched app resumes on a new connection and is sent `end` again from session.json."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "STOP_WAIT", 1.0)

    async def scenario():
        gate = stall_finalize(monkeypatch)
        try:
            hub = server.Hub(None, None)
            async with TestClient(TestServer(server.build_app(hub))) as client:
                phone = await Phone(client).connect()
                sid = await phone.start("relaunch")
                phone.record(1.0)
                await phone.send_rest()
                phone.record(2.0)
                stop = asyncio.create_task(cli_main("stop", sid, "--port", str(client.port)))
                await asyncio.wait_for(next_of(phone.ws, "end"), 2.0)
                await phone.ws.close()                                   # killed before it sent the rest
                await gone(hub, sid)
                assert await stop == 0 and f"Ending {sid}" in capsys.readouterr().out
                crash(hub)
            assert state_of(tmp_path, sid) == "end asked"
            hub = server.Hub(None, None)                                 # the server is back, the session on disk
            async with TestClient(TestServer(server.build_app(hub))) as client:
                phone.client = client
                await phone.connect()
                resumed, after = await phone.resume(sid)
                assert resumed["next_sample"] == RATE
                assert after == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
                await phone.send_rest()
                await phone.stop(gate)
                return sid, phone
        finally:
            gate.set()

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)


def test_a_phone_that_cannot_end_when_asked_is_stopped_as_before_and_told_audio_stays_on_it(tmp_path, monkeypatch,
                                                                                              capsys):
    """0.7 sends no `accepts_end`: connected, it is finalized at once (`stopped` with the reason, no `end`); away, it is
    asked, and its `resume` is answered `resumed` then `stopped`, never reopened."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("old-app", accepts_end=False)
            phone.record(1.0)
            await phone.send_rest()
            r = await client.post(f"/sessions/{sid}/stop")
            body = await r.json()
            assert (r.status, body["state"], body["audio_left_on_phone"]) == (200, "stopped", True)
            seen = []
            while (msg := await asyncio.wait_for(phone.ws.receive_json(), 5))["type"] != "stopped":
                seen.append(msg["type"])
            assert "end" not in seen and msg["reason"] == SERVER_STOP and sid not in hub.live
            assert "end_asked" not in meta_of(tmp_path, sid)

            away = await Phone(client).connect()
            sid2 = await away.start("old-app-away", accepts_end=False)
            await away.ws.close()
            await gone(hub, sid2)
            assert await cli_main("stop", sid2, "--port", str(client.port)) == 0
            assert f"Asked {sid2} to end" in capsys.readouterr().out
            await away.connect()
            await away.ws.send_json({"type": "resume", "session_id": sid2})
            await next_of(away.ws, "resumed")
            seen = []
            while (msg := await asyncio.wait_for(away.ws.receive_json(), 5))["type"] != "stopped":
                seen.append(msg["type"])
            assert "end" not in seen and msg == {"type": "stopped", "session_id": sid2, "reason": SERVER_STOP}
            assert sid2 not in hub.live
            assert await cli_main("stop", sid, "--port", str(client.port)) == 1
            assert "already stopped" in capsys.readouterr().out
            return sid2

    sid2 = asyncio.run(scenario())
    assert [e.get("reason") for e in events_of(tmp_path, sid2) if e["kind"] == "stopped"] == [SERVER_STOP]


def test_familiar_stop_says_what_an_old_app_has_not_sent_stays_on_the_phone(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("cli-old", accepts_end=False)
            assert await cli_main("stop", sid, "--port", str(client.port)) == 0
            out = capsys.readouterr().out
            assert f"Stopped {sid} at " in out and "stays on the phone" in out
            return sid

    asyncio.run(scenario())


# --- (w12) a session the server closed, or one left open on disk: seen, sealed, and its phone answered ---------------

def test_a_grace_closed_session_is_listed_sealed_by_stop_and_never_reopened_for_an_old_app(tmp_path, monkeypatch,
                                                                                            capsys):
    """Fable's review test, right side up."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json({**START, "start_id": "runaway"})
            sid = (await next_of(phone, "started"))["session_id"]
            await phone.close()
            await gone(hub, sid)
            await hub.live[sid].finalize(server.GRACE_REASON)      # the 30 min grace ran out; the phone still records
            capsys.readouterr()
            assert await cli_main("sessions") == 0
            listed = capsys.readouterr().out
            assert f"{sid} · personal · gregorovich · {GRACE_CLOSED}" in listed
            assert await cli_main("stop", sid, "--port", str(client.port)) == 0
            said = capsys.readouterr().out
            assert f"Sealed {sid}" in said and "already stopped" not in said
            assert await cli_main("sessions") == 0
            assert "No open sessions" in capsys.readouterr().out
            assert await cli_main("stop", sid, "--port", str(client.port)) == 1      # sealed: nothing more to do
            phone = await client.ws_connect("/ws")                  # the old app finds signal again
            await phone.send_json({"type": "resume", "session_id": sid})
            resumed = await next_of(phone, "resumed")
            after = await asyncio.wait_for(phone.receive_json(), 5)
            return sid, resumed, after, sid in hub.live

    sid, resumed, after, live_again = asyncio.run(scenario())
    assert resumed["next_sample"] == 0 and not live_again
    assert after == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
    meta = meta_of(tmp_path, sid)
    assert meta["end_asked"]["reason"] == SERVER_STOP and meta["stopped_at"] is not None
    kinds = [(e["kind"], e.get("reason")) for e in events_of(tmp_path, sid)]
    assert kinds[-3:] == [("stopped", server.GRACE_REASON), ("end_asked", SERVER_STOP), ("stopped", SERVER_STOP)]


def test_a_sealed_session_reopens_for_a_phone_that_ends_when_asked_and_takes_its_tail(tmp_path, monkeypatch,
                                                                                       capsys):
    """Sealed after the grace period (and one sealed after a crash), the phone that ends when asked comes back:
    reopened, `resumed` then `end`, and once it sends the rest and `stop`, the session ends with all its audio."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        gate = stall_finalize(monkeypatch)
        out = []
        try:
            for how in ("grace", "crash"):
                hub = server.Hub(None, None)
                async with TestClient(TestServer(server.build_app(hub))) as client:
                    phone = await Phone(client).connect()
                    sid = await phone.start(f"sealed-{how}")
                    phone.record(1.0)
                    await phone.send_rest()
                    await phone.ws.close()
                    await gone(hub, sid)
                    phone.record(2.0)
                    if how == "grace":
                        gate.set()                                       # the stall is for the stop to come
                        await hub.live[sid].finalize(server.GRACE_REASON)
                        gate.clear()
                        assert state_of(tmp_path, sid) == GRACE_CLOSED
                    else:
                        crash(hub)
                        assert state_of(tmp_path, sid) == "open on disk; no server holds it"
                    r = await client.post(f"/sessions/{sid}/stop")
                    assert (r.status, (await r.json())["state"]) == (200, "sealed")
                    assert state_of(tmp_path, sid) is None
                    await phone.connect()
                    resumed, after = await phone.resume(sid)
                    assert resumed["next_sample"] == RATE and sid in hub.live
                    assert after == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
                    assert state_of(tmp_path, sid) == "finishing"
                    await phone.send_rest()
                    gate.set()
                    assert (await phone.stop())["reason"] == SERVER_STOP
                    gate.clear()
                    out.append((sid, phone))
            return out
        finally:
            gate.set()

    for sid, phone in asyncio.run(scenario()):
        assert_ended_with_all(tmp_path, sid, phone)
        assert meta_of(tmp_path, sid)["end_asked"]["reason"] == SERVER_STOP


def test_a_session_closed_by_grace_is_listed_as_resumable_and_is_when_its_phone_returns(tmp_path, monkeypatch,
                                                                                         capsys):
    """Astra's repair check 2: the sole session finalized by the grace period is listed as one that reopens, and
    `familiar stop` would not call it ended; its phone returns, and the listing then says what is true."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("grace-only", accepts_end=False)
            phone.record(1.0)
            await phone.send_rest()
            await phone.ws.close()
            await gone(hub, sid)
            await hub.live[sid].finalize(server.GRACE_REASON)
            assert cli.main(["sessions", "--json"]) == 0
            (row,) = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
            assert (row["session_id"], row["state"]) == (sid, GRACE_CLOSED)
            phone.record(2.0)
            await phone.connect()
            await phone.ws.send_json({"type": "resume", "session_id": sid})
            assert (await next_of(phone.ws, "resumed"))["next_sample"] == RATE
            assert sid in hub.live and not hub.live[sid].stopping                    # reopened, as listed
            await phone.send_rest()
            assert state_of(tmp_path, sid) == "recording"
            stopped = await phone.stop()
            assert "reason" not in stopped
            return sid, phone

    sid, phone = asyncio.run(scenario())
    assert (folder(tmp_path, sid) / "audio.pcm").read_bytes() == pcm(0, phone.recorded)
    assert state_of(tmp_path, sid) is None


def test_a_session_a_shutdown_closed_while_its_phone_was_away_reopens_and_takes_its_tail(tmp_path, monkeypatch, capsys):
    """(w12) A deploy is not an operator's stop: a session the server finalized as it shut down (its phone away, as
    every phone is by then) is listed as one that reopens, and its phone's return reopens it and takes the tail."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("deploy-away", accepts_end=False)
            phone.record(1.0)
            await phone.send_rest()
            await phone.ws.close()
            await gone(hub, sid)
            await hub.shutdown()
            assert sid not in hub.live
            assert cli.main(["sessions", "--json"]) == 0
            (row,) = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
            assert (row["session_id"], row["state"]) == (sid, GRACE_CLOSED)
        hub = server.Hub(None, None)                      # the next server, after the deploy
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone.client = client
            phone.record(2.0)
            await phone.connect()
            await phone.ws.send_json({"type": "resume", "session_id": sid})
            assert (await next_of(phone.ws, "resumed"))["next_sample"] == RATE
            assert sid in hub.live and not hub.live[sid].stopping                    # reopened
            await phone.send_rest()
            await phone.stop()
        return sid, phone

    sid, phone = asyncio.run(scenario())
    assert (folder(tmp_path, sid) / "audio.pcm").read_bytes() == pcm(0, phone.recorded)
    assert state_of(tmp_path, sid) is None


def write_events(home, realm, sid, started, *kinds, stopped=None, end_asked=None, written=None):
    """A session folder whose events.jsonl holds `kinds` (a kind, or (kind, reason)) in order."""
    write_session(home, realm, sid, started, stopped=stopped, seconds=1.0, written=written)
    d = home / realm / "sessions" / started[:10] / sid
    if end_asked:
        meta = json.loads((d / "session.json").read_text())
        meta["end_asked"] = {"at": started, "reason": SERVER_STOP}
        (d / "session.json").write_text(json.dumps(meta))
    rows = []
    for n, k in enumerate(kinds, 1):
        kind, reason = (k, None) if isinstance(k, str) else k
        rows.append({"type": "event", "id": f"e{n}", "kind": kind, "at": started,
                     **({"reason": reason} if reason else {})})
    (d / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return d


def test_familiar_sessions_reads_each_state_from_the_files(tmp_path, monkeypatch, capsys):
    """Paused and phone away come from events.jsonl, held-or-not from the server's hold on audio.pcm; sealed and
    stopped sessions are not listed."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    now = time.time()
    day = "2026-12-03T09:"
    s = {
        "recording": write_events(tmp_path, "personal", "20261203-090100-000001", day + "01:00.000-08:00", "started",
                                  written=now - 2),
        "paused": write_events(tmp_path, "personal", "20261203-090200-000002", day + "02:00.000-08:00", "started",
                               "ai_out", written=now - 2),
        "phone away": write_events(tmp_path, "personal", "20261203-090300-000003", day + "03:00.000-08:00", "started",
                                   "ai_out", "ai_in", written=now - 300),
        "end asked": write_events(tmp_path, "personal", "20261203-090400-000004", day + "04:00.000-08:00", "started",
                                  "disconnect", "end_asked", end_asked=True, written=now - 300),
        "finishing": write_events(tmp_path, "personal", "20261203-090500-000005", day + "05:00.000-08:00", "started",
                                  "disconnect", "end_asked", "reconnect", end_asked=True, written=now - 1),
        "open on disk; no server holds it": write_events(tmp_path, "company", "20261203-090600-000006",
                                                         day + "06:00.000-08:00", "started", written=now - 2),
        GRACE_CLOSED: write_events(tmp_path, "personal", "20261203-090700-000007", day + "07:00.000-08:00", "started",
                                   "disconnect", ("stopped", "producer never returned"),
                                   stopped=day + "37:00.000-08:00", written=now - 2000),
    }
    write_events(tmp_path, "personal", "20261203-090800-000008", day + "08:00.000-08:00", "started", "disconnect",
                 ("stopped", "producer never returned"), "end_asked", ("stopped", SERVER_STOP),
                 stopped=day + "40:00.000-08:00", end_asked=True)                      # sealed
    write_events(tmp_path, "personal", "20261203-090900-000009", day + "09:00.000-08:00", "started", "stopped",
                 stopped=day + "10:00.000-08:00")                                      # stopped by its phone
    holds = [fsessions.hold(d / "audio.pcm") for st, d in s.items()
             if st not in ("open on disk; no server holds it", GRACE_CLOSED)]
    try:
        assert all(holds)
        rows = fsessions.open_sessions(tmp_path, now)
        assert {r["state"]: r["path"] for r in rows} == {st: str(d) for st, d in s.items()}
        assert cli.main(["sessions"]) == 0
        out = capsys.readouterr().out
        assert "7 open sessions under" in out and "000008" not in out and "000009" not in out
        assert "20261203-090500-000005 · personal · gregorovich · finishing" in out
        assert "  end asked Thu Dec 3, 9:04:00 AM" in out
    finally:
        for h in holds:
            fsessions.release(h)


# --- (w12) after the merge: the Merge Captain's five, each from the reviewer's probe of 3ab36e0 -----------------------

def test_a_phone_back_while_its_session_finalizes_waits_and_the_session_takes_its_tail(tmp_path, monkeypatch, capsys):
    """Item 1 (on main before w12 too): the grace period ran out and the finalize is slow; the phone comes back in that
    window with what it recorded meanwhile. Its `resume` (or repeated `start`) is answered only once the files are
    written, then the session reopens and takes the tail: nothing is dropped, and no `stopped` strands it on the phone.
    One asked to end is sent `end` after the reopen."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        gate = stall_finalize(monkeypatch)
        out = []
        try:
            for how in ("resume", "start", "asked"):
                gate.clear()
                hub = server.Hub(None, None)
                async with TestClient(TestServer(server.build_app(hub))) as client:
                    phone = await Phone(client).connect()
                    sid = await phone.start(f"window-{how}")
                    phone.record(1.0)
                    await phone.send_rest()
                    await phone.ws.close()
                    await gone(hub, sid)
                    phone.record(2.0)                                    # on the phone, not sent
                    if how == "asked":
                        assert await cli_main("stop", sid, "--port", str(client.port)) == 0
                    fin = asyncio.create_task(hub.live[sid].finalize(server.GRACE_REASON))   # the grace ran out
                    await asyncio.sleep(0.1)
                    await phone.connect()
                    hello = {**START, "start_id": f"window-{how}"} if how == "start" else {"type": "resume",
                                                                                            "session_id": sid}
                    await phone.ws.send_json({**hello, "accepts_end": True})
                    with pytest.raises(asyncio.TimeoutError):            # nothing while its files are written
                        await asyncio.wait_for(phone.ws.receive_json(), 0.3)
                    gate.set()
                    await fin
                    answer = await next_of(phone.ws, "started" if how == "start" else "resumed")
                    assert (answer["session_id"], answer["next_sample"]) == (sid, RATE)
                    phone.acked = answer["next_sample"]
                    if how == "asked":
                        assert await asyncio.wait_for(phone.ws.receive_json(), 5) == {
                            "type": "end", "session_id": sid, "reason": SERVER_STOP}
                    assert sid in hub.live and not hub.live[sid].stopping
                    await phone.send_rest()
                    out.append((how, sid, phone, await phone.stop()))
            return out
        finally:
            gate.set()

    for how, sid, phone, stopped in asyncio.run(scenario()):
        assert (folder(tmp_path, sid) / "audio.pcm").read_bytes() == pcm(0, phone.recorded) == pcm(0, 3 * RATE), how
        assert stopped.get("reason") == (SERVER_STOP if how == "asked" else None), how
        assert state_of(tmp_path, sid) is None
    assert len(logged(capsys.readouterr().err, "resume_while_stopping")) == 3


def test_a_server_told_to_stop_takes_no_connection_before_it_finalizes(tmp_path, monkeypatch, capsys):
    """Item 1, a deploy: asked to end and the phone about to send its tail when the server is told to stop (SIGTERM).
    Its port closes before it finalizes, so the phone's quick reconnect is refused, never attached to a session being
    finalized (its tail dropped, then `stopped`); the next server reopens the session for it and takes the rest."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "STOP_WAIT", 0.2)
    ready = tmp_path / "ready.json"
    args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=20.0, tls_cert=None, tls_key=None,
                              host="127.0.0.1", port=0, ready_file=ready)

    async def scenario():
        gate = stall_finalize(monkeypatch)
        serving = asyncio.create_task(server.serve(args))
        try:
            for _ in range(500):
                if ready.exists() or serving.done():
                    break
                await asyncio.sleep(0.02)
            assert ready.exists(), "the server never said it was ready"
            url = json.loads(ready.read_text())["url"]
            async with ClientSession() as http:
                phone = await Phone(SimpleNamespace(ws_connect=lambda _: http.ws_connect(url + "/ws"))).connect()
                sid = await phone.start("deploy-mid-end")
                phone.record(1.0)
                await phone.send_rest()
                phone.record(2.0)
                r = await http.post(f"{url}/sessions/{sid}/stop")
                assert (r.status, (await r.json())["state"]) == (202, "ending")
                await next_of(phone.ws, "end")
                os.kill(os.getpid(), signal.SIGTERM)                     # the deploy's stop
                while (await asyncio.wait_for(phone.ws.receive(), 5)).type == WSMsgType.TEXT:
                    pass                                                 # until the server closes the link
                async with ClientSession() as fresh:                    # a new link, as the phone's is
                    with pytest.raises(ClientConnectorError):          # finalizing: the port is closed already
                        await fresh.ws_connect(url + "/ws")
                with pytest.raises(WSServerHandshakeError):            # a link made before: refused too (503)
                    await http.ws_connect(url + "/ws")
                gate.set()
                assert await asyncio.wait_for(serving, 10) == 0
            hub = server.Hub(None, None)                                 # the next server, on the same home
            async with TestClient(TestServer(server.build_app(hub))) as client:
                phone.client = client
                await phone.connect()
                resumed, after = await phone.resume(sid)
                assert resumed["next_sample"] == RATE
                assert after == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
                await phone.send_rest()
                assert (await phone.stop())["reason"] == SERVER_STOP
                return sid, phone
        finally:
            gate.set()
            if not serving.done():
                serving.cancel()

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)


def test_familiar_stop_never_seals_a_session_another_server_holds(tmp_path, monkeypatch, capsys):
    """Item 2: server A records a session; `familiar stop` reaches server B on the same FAMILIAR_HOME (another port).
    A holds it: B answers 409 `held` and changes nothing, it is listed as held by a server, and A records on."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        a, b = server.Hub(None, None), server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(a))) as ca, \
                TestClient(TestServer(server.build_app(b))) as cb:
            phone = await Phone(ca).connect()
            sid = await phone.start("two-servers")
            phone.record(1.0)
            await phone.send_rest()
            r = await cb.post(f"/sessions/{sid}/stop")
            assert (r.status, (await r.json())["state"]) == (409, "held")
            meta = meta_of(tmp_path, sid)
            assert meta["stopped_at"] is None and "end_asked" not in meta
            assert [e["kind"] for e in events_of(tmp_path, sid) if e["kind"] in ("end_asked", "stopped")] == []
            assert state_of(tmp_path, sid) == "recording"
            assert logged(capsys.readouterr().err, "stop_from_server")[-1]["state"] == "held"
            assert await cli_main("stop", sid, "--port", str(cb.port)) == 1
            assert f"Session {sid} is held open by another server" in capsys.readouterr().out
            assert sid in a.live and not a.live[sid].stopping
            phone.record(1.0)
            await phone.send_rest()                                      # A still takes audio
            await phone.ws.send_json({"type": "stop"})
            assert "reason" not in await next_of(phone.ws, "stopped")
            return sid, phone

    sid, phone = asyncio.run(scenario())
    assert (folder(tmp_path, sid) / "audio.pcm").read_bytes() == pcm(0, phone.recorded)
    assert [e.get("reason") for e in events_of(tmp_path, sid) if e["kind"] == "stopped"] == [None]


def test_a_look_never_costs_a_server_its_hold_nor_finds_a_held_session_unheld(tmp_path):
    """Item 3 (the reviewer's flock probe, check 5): `familiar sessions` looks at the very moment a server takes its
    hold (the look's lock is held while the server takes it). The server holds the session all the same, and every
    look while it does finds it held."""
    audio = tmp_path / "audio.pcm"
    audio.write_bytes(b"\0\0" * 160)
    crashed = fsessions.hold(audio)                       # a server that crashed: its locks gone, its files left
    for f in (getattr(crashed, "sign", None), getattr(crashed, "audio", crashed)):
        if f is not None:
            f.close()
    assert not fsessions.held_by_server(audio)
    real, taken = fcntl.flock, []

    def flock(fd, op):
        real(fd, op)
        if op & fcntl.LOCK_SH and not taken:              # the look holds its lock: a server takes its hold now
            taken.append(fsessions.hold(audio))
    with mock.patch.object(fcntl, "flock", flock):
        fsessions.held_by_server(audio)
    assert taken and taken[0] is not None, "a look made the server fail to take its hold"
    try:
        assert all(fsessions.held_by_server(audio) for _ in range(200)), "a look found a held session unheld"
        assert fsessions.hold(audio) is None              # and a second server is still refused
    finally:
        fsessions.release(taken[0])
    assert not fsessions.held_by_server(audio)


def test_a_lost_stopped_after_the_phones_own_stop_never_reopens_the_session(tmp_path, monkeypatch, capsys):
    """Item 4: asked to end, the phone sent all it recorded and its `stop`, and its `stopped` was lost. It comes back:
    answered `resumed` (or `started`), then `stopped`; the session is not reopened and not finalized again."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("lost-stopped")
            phone.record(1.0)
            await phone.send_rest()
            stop = asyncio.create_task(cli_main("stop", sid, "--port", str(client.port)))
            await next_of(phone.ws, "end")
            await phone.ws.send_json({"type": "stop"})
            await next_of(phone.ws, "stopped")
            assert await stop == 0
            events = events_of(tmp_path, sid)
            await phone.connect()                                        # its `stopped` was lost: back, all acked
            resumed, after = await phone.resume(sid)
            assert resumed["next_sample"] == RATE
            assert after == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
            assert sid not in hub.live
            await phone.connect()
            await phone.ws.send_json({**START, "start_id": "lost-stopped", "accepts_end": True})
            assert (await next_of(phone.ws, "started"))["session_id"] == sid
            assert await asyncio.wait_for(phone.ws.receive_json(), 5) == {
                "type": "stopped", "session_id": sid, "reason": SERVER_STOP}
            assert sid not in hub.live and events_of(tmp_path, sid) == events
            return sid, phone

    sid, phone = asyncio.run(scenario())
    assert_ended_with_all(tmp_path, sid, phone)
    assert [e.get("reason") for e in events_of(tmp_path, sid) if e["kind"] == "stopped"] == [SERVER_STOP]


def test_familiar_stop_on_a_phone_away_says_what_each_app_does(tmp_path, monkeypatch, capsys):
    """Item 5: asked while its phone is away, `familiar stop` says what each app does when it comes back: one that
    ends when asked sends what it recorded and stops the session; the 0.7 app is told `stopped`, and what it had not
    sent stays on it."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await Phone(client).connect()
            sid = await phone.start("away-says", accepts_end=False)
            await phone.ws.close()
            await gone(hub, sid)
            assert await cli_main("stop", sid, "--port", str(client.port)) == 0
            return sid, capsys.readouterr().out

    sid, out = asyncio.run(scenario())
    assert out.startswith(f"Asked {sid} to end (stopped from the server): its phone is away.")
    assert "an app that ends when asked sends what it recorded and stops the session" in out
    assert "the 0.7 app is told `stopped`, and what it had not sent stays on the phone" in out
