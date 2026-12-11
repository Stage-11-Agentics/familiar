"""H1 server hardening: a `spoken` receipt is taken only from the producer and only with both times; a bad
`--proposal-ttl` is refused at startup; TLS is checked before the model warms;
viewers' comings and goings are logged."""
import argparse
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import cli, engines, server

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}
T0, T1 = "2026-11-23T15:00:00.000-08:00", "2026-11-23T15:00:02.000-08:00"


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def spoken_events(home):
    (d,) = sorted((home / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines() if x.strip()]
    return [e for e in rows if e["kind"] == "spoken"]


def test_spoken_only_from_the_producer_with_both_times(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            producer = await client.ws_connect("/ws")
            await producer.send_json(START)
            sid = (await next_of(producer, "started"))["session_id"]
            hub.live[sid].spoken.add("p1")                     # as if the speak for proposal p1 went out
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": sid})
            await next_of(viewer, "status")

            await viewer.send_json({"type": "spoken", "id": "p1", "started_at": T0, "ended_at": T1})
            assert (await next_of(viewer, "error"))["code"] == "bad_message"
            for bad in ({}, {"started_at": T0}, {"ended_at": T1}, {"started_at": T0, "ended_at": None},
                        {"started_at": "soon", "ended_at": T1}, {"started_at": T1, "ended_at": T0}):
                await producer.send_json({"type": "spoken", "id": "p1", **bad})
                assert (await next_of(producer, "error"))["code"] == "bad_message", bad
            await producer.send_json({"type": "spoken", "id": "p1", "started_at": T0, "ended_at": T1})
            await producer.send_json({"type": "stop"})
            await next_of(producer, "stopped")

    asyncio.run(scenario())
    assert [(e["started_at"], e["ended_at"]) for e in spoken_events(tmp_path)] == [(T0, T1)]


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "-inf", "3601", "x"])
def test_cli_refuses_a_bad_proposal_ttl(value, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["serve", "--proposal-ttl", value])
    assert exc.value.code == 2


def test_cli_takes_a_good_proposal_ttl():
    assert cli.build_parser().parse_args(["serve", "--proposal-ttl", "0.5"]).proposal_ttl == 0.5
    assert cli.build_parser().parse_args(["serve"]).proposal_ttl == 20.0


@pytest.mark.parametrize("ttl", [0, -1.0, float("nan"), float("inf"), 3601.0])
def test_hub_and_serve_refuse_a_bad_proposal_ttl(ttl, tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    with pytest.raises(ValueError):
        server.Hub(None, None, proposal_ttl=ttl)
    args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=ttl, tls_cert=None, tls_key=None,
                              host="127.0.0.1", port=0, ready_file=tmp_path / "ready.json")
    assert asyncio.run(asyncio.wait_for(server.serve(args), 5)) == 2
    assert not (tmp_path / "ready.json").exists()


def test_tls_is_checked_before_the_model_warms(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    warmed = []
    monkeypatch.setattr(engines, "stt_warmer", lambda mode: lambda: warmed.append(mode) or 0.0)
    for cert, key in ((tmp_path / "missing.pem", tmp_path / "missing.key"), (tmp_path / "missing.pem", None)):
        args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=20.0, tls_cert=cert,
                                  tls_key=key, host="127.0.0.1", port=0, ready_file=None)
        assert asyncio.run(asyncio.wait_for(server.serve(args), 5)) == 2
    assert warmed == []


def test_viewer_connect_and_disconnect_are_logged(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> str:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            producer = await client.ws_connect("/ws")
            await producer.send_json(START)
            sid = (await next_of(producer, "started"))["session_id"]
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": sid})
            await next_of(viewer, "status")
            await viewer.close()
            for _ in range(100):
                await asyncio.sleep(0.02)
                if not hub.live[sid].viewers:
                    break
            await producer.send_json({"type": "stop"})
            await next_of(producer, "stopped")
            return sid

    sid = asyncio.run(scenario())
    rows = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    connects = [r for r in rows if r["event"] == "viewer_connect"]
    disconnects = [r for r in rows if r["event"] == "viewer_disconnect"]
    assert [(r["session"], r["viewers"]) for r in connects] == [(sid, 1)]
    assert [(r["session"], r["viewers"]) for r in disconnects] == [(sid, 0)]


def test_viewer_removed_by_a_failed_send_is_logged_once():
    import io
    from contextlib import redirect_stderr
    from types import SimpleNamespace

    async def scenario() -> None:
        hub = server.Hub(None, None)
        live = server.Live.__new__(server.Live)
        live.hub, live.meta, live.producer = hub, {"session_id": "sample"}, None
        viewer = server.Conn(SimpleNamespace(closed=True))
        viewer.live, viewer.role = live, "viewer"
        live.viewers = {viewer}
        out = io.StringIO()
        with redirect_stderr(out):
            await live.fan_out({"type": "status"})
            await hub.drop(viewer)
        rows = [json.loads(x) for x in out.getvalue().splitlines()]
        gone = [(r["session"], r["viewers"]) for r in rows if r["event"] == "viewer_disconnect"]
        assert gone == [("sample", 0)], rows

    asyncio.run(scenario())
