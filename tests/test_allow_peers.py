"""(K5, Atin's approval, Dec 3) Tailnet nodes that are not his devices reached the port, and any of them could watch
his room (a viewer gets the whole history) or send `ai_in`, `consent` or `say`. With FAMILIAR_ALLOW_PEERS set
(serve.sh names his devices' tailnet addresses), a peer that is neither loopback nor on the list is refused before
anything else, on the socket and every HTTP route; unset, every peer as before. The peer address is set per request by
a stand-in in front of the server's own middlewares; nothing leaves loopback."""
import asyncio
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from familiar import server

HIS = "100.100.10.1,100.100.10.2, 100.100.10.4 ,fd7a:115c:a1e0::/48"
STRANGER = "100.101.102.103"      # a tailnet node that is not his
LOOPBACK = ("127.0.0.1", "127.8.0.1", "::1", "::ffff:127.0.0.1")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ORIGIN_CHECK", "FAMILIAR_PAGES", "FAMILIAR_PEOPLE", "FAMILIAR_CLOCK",
                 "FAMILIAR_TAILNET_HOST"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def seen_from(peer: str | None) -> web.Application:
    """The server's own app, every request arriving from `peer` (None: as it came, from loopback)."""
    app = server.build_app(server.Hub(None, None))

    @web.middleware
    async def from_peer(request: web.Request, handler):
        return await handler(request.clone(remote=peer) if peer is not None else request)

    app.middlewares.insert(0, from_peer)
    return app


def answers(peer: str | None) -> dict[str, int]:
    """The status of the socket's upgrade, a GET and a POST, from `peer`."""
    async def go():
        async with TestClient(TestServer(seen_from(peer))) as client:
            out = {}
            try:
                ws = await client.ws_connect("/ws")
            except aiohttp.WSServerHandshakeError as e:
                out["/ws"] = e.status
            else:
                await ws.close()
                out["/ws"] = 101
            for method, path in (("GET", "/healthz"), ("GET", "/"), ("POST", "/leave")):
                async with client.request(method, path) as r:
                    out[f"{method} {path}"] = r.status
                    if r.status == 403 and peer is not None:
                        body = await r.json()
                        assert body["reason"] == "peer_not_allowed", body
                        assert r.headers.get("Cache-Control") == "no-store"
            return out
    return asyncio.run(go())


def test_a_stranger_is_refused_on_the_socket_and_every_route_and_logged_by_address_and_path(home, monkeypatch, capsys):
    monkeypatch.setenv(server.ALLOW_PEERS, HIS)
    got = answers(STRANGER)
    assert set(got.values()) == {403}, got
    refused = [json.loads(line) for line in capsys.readouterr().err.splitlines()
               if line.startswith("{") and '"peer_refused"' in line]
    assert {r["path"] for r in refused} == {"/ws", "/healthz", "/", "/leave"}
    assert all(set(r) == {"at", "event", "remote", "path"} and r["remote"] == STRANGER for r in refused), refused


def test_his_devices_pass_and_loopback_always(home, monkeypatch, capsys):
    monkeypatch.setenv(server.ALLOW_PEERS, HIS)
    for peer in ("100.100.10.1", "fd7a:115c:a1e0::1", None):
        got = answers(peer)
        assert got == {"/ws": 101, "GET /healthz": 200, "GET /": 200, "POST /leave": 415}, (peer, got)  # 415: no JSON
    assert "peer_refused" not in capsys.readouterr().err
    nets = server.allowed_peers()
    assert all(server.peer_allowed(p, nets) for p in (*LOOPBACK, "100.100.10.4", "::ffff:100.100.10.2"))
    assert not any(server.peer_allowed(p, nets) for p in (STRANGER, "100.100.10.3", "10.0.0.23", "", None, "nope"))


def test_unset_empty_or_off_every_peer_is_let_in(home, monkeypatch):
    for value in (None, "", " , ", "off"):
        if value is None:
            monkeypatch.delenv(server.ALLOW_PEERS, raising=False)
        else:
            monkeypatch.setenv(server.ALLOW_PEERS, value)
        assert server.allowed_peers() is None, value
        assert server.peer_allowed(STRANGER, server.allowed_peers())
    assert answers(STRANGER)["GET /healthz"] == 200


@pytest.mark.parametrize("bad", ["100.100.10.1,hyperion", "100.100.10.1/24", "300.1.2.3"])
def test_a_malformed_entry_stops_serve_at_start(tmp_path, bad):
    ready = tmp_path / "ready.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("FAMILIAR_")}
    done = subprocess.run([sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready),
                           "--stt", "off", "--listener", "off"],
                          env={**env, "FAMILIAR_HOME": str(tmp_path / "home"), server.ALLOW_PEERS: bad},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and not ready.exists(), (done.returncode, done.stderr[-400:])
    assert server.ALLOW_PEERS in done.stderr and repr(bad.split(",")[-1]) in done.stderr, done.stderr[-400:]


def test_serve_sh_lets_in_his_five_devices_and_its_list_starts_the_server():
    """A typo in serve.sh's list would keep the standing server from starting on Atlas: the list parses, and it names
    hyperion, atlas, phone-1, phone-2 and phone-3 (`tailscale status`, Dec 3) and nothing else."""
    script = Path(__file__).resolve().parent.parent / "scripts" / "deploy"
    loader = importlib.machinery.SourceFileLoader("deploy_script_peers", str(script))
    deploy = importlib.util.module_from_spec(importlib.util.spec_from_loader("deploy_script_peers", loader))
    loader.exec_module(deploy)
    listed = re.search(r"^PEERS=(\S+)", deploy.SERVE_SH, re.M).group(1)
    assert 'export FAMILIAR_ALLOW_PEERS="${FAMILIAR_ALLOW_PEERS:-$PEERS}"' in deploy.SERVE_SH
    nets = server._peer_nets(listed)
    assert [str(n) for n in nets] == ["100.100.10.1/32", "100.100.10.2/32", "100.100.10.4/32", "100.100.10.6/32",
                                      "100.100.10.5/32"]
