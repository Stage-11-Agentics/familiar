"""(Captain 2:49 PM, from the My day verifier) A page in a browser on a tailnet device never reaches his server: with
FAMILIAR_ORIGIN_CHECK on (serve.sh), a WebSocket or a POST from another site's page is refused at the door, and the
POSTs that read a body take JSON alone, so a plain cross-site form never publishes a talk page or keeps a line. The
apps (no Origin), the panel (the server's own origin) and the e2e clients still connect. Everything here is invented."""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w14_pages import home, record  # noqa: F401  (the fixture: an empty home; an invented talk's record)

from familiar import pages, server

REPO = Path(__file__).resolve().parent.parent
STRANGER = "https://stranger.example"
START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000, "mode": "casual"}
# What <form method=post enctype=text/plain><input name='{"reason":"' value='x"}'> submits: valid JSON.
FORM = b'{"reason":"x=", "session_id": "latest", "line": "a line he never chose"}'


def run(go):
    async def wrap():
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            return await go(client)
    return asyncio.run(wrap())


async def opens(client: TestClient, origin: str | None) -> int:
    """The status of a WebSocket upgrade with this Origin (101 when it opened and a session started)."""
    try:
        ws = await client.ws_connect("/ws", headers={"Origin": origin} if origin is not None else {})
    except aiohttp.WSServerHandshakeError as e:
        return e.status
    await ws.send_json(START)
    while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
        pass
    await ws.close()
    return 101


def test_a_page_from_another_site_never_opens_the_socket(home, monkeypatch):  # noqa: F811
    """Before: any page could watch his live session (every line, card and event), pause or stop it, type a line into
    it, start one, and read or change his day. Now refused at the upgrade, the apps and his own pages let in."""
    monkeypatch.setenv("FAMILIAR_ORIGIN_CHECK", "on")
    monkeypatch.setenv("FAMILIAR_ORIGINS", "https://lens.example, https://other.example/")

    async def go(client):
        own = f"http://{client.host}:{client.port}"
        return [await opens(client, o) for o in (
            STRANGER, "null", f"http://{client.host}:1", "https://lens.example.evil", "not a url",   # refused
            None, own, own.upper(), "https://lens.example", "https://other.example")]              # let in
    assert run(go) == [403] * 5 + [101] * 5


def test_unset_the_check_is_off_and_a_foreign_page_is_logged(home, monkeypatch, capsys):  # noqa: F811
    """Off (unset, or turned off on Atlas if a phone is ever refused), every socket opens as before; one from another
    site is logged with its origin, so a client to let in (a glasses lens) can be named in FAMILIAR_ORIGINS first."""
    monkeypatch.delenv("FAMILIAR_ORIGIN_CHECK", raising=False)

    async def go(client):
        return await opens(client, STRANGER)
    assert run(go) == 101
    err = capsys.readouterr().err
    assert "origin_foreign" in err and STRANGER in err


@pytest.mark.parametrize("content_type", ["text/plain;charset=UTF-8", "application/x-www-form-urlencoded",
                                          "multipart/form-data; boundary=x", None, "multipart/form-data;json*",
                                          "application/json;x*"])
def test_a_cross_site_form_never_publishes_a_page_nor_keeps_a_line(home, monkeypatch, content_type):  # noqa: F811
    """Whatever the switch, POST /pages/{id}/{what}, /leave and /leave/shown read JSON alone (415 otherwise, a type
    aiohttp cannot parse included): a form's text/plain body that is valid JSON changes nothing."""
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    rid = pages.make(record(), model_name="fake")["id"]

    async def go(client):
        headers = {"Content-Type": content_type} if content_type else {}
        paths = [f"/pages/{rid}/{what}" for what in ("share", "down", "seen")] + ["/leave", "/leave/shown"]
        out = []
        for path in paths:
            r = await client.post(path, data=FORM, headers=headers)
            out.append((r.status, r.headers.get("Cache-Control"), "application/json" in (await r.json())["error"]))
        return out
    assert run(go) == [(415, "no-store", True)] * 5
    assert pages.read_state(rid)["state"] == "made"


def test_the_apps_json_posts_still_work_and_a_foreign_one_is_refused_when_on(home, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_ORIGIN_CHECK", "on")
    rid = pages.make(record(), model_name="fake")["id"]

    async def go(client):
        foreign = await client.post(f"/pages/{rid}/down", json={"reason": "x"}, headers={"Origin": STRANGER})
        share = await client.post(f"/pages/{rid}/share", json={})          # PageKeys: application/json, no Origin
        own = await client.post(f"/pages/{rid}/down", json={"reason": "asked"},
                                headers={"Origin": f"http://{client.host}:{client.port}"})
        return foreign.status, share.status, (await share.json())["reason"], own.status
    assert run(go) == (403, 409, "no_host", 200)
    assert pages.read_state(rid)["state"] == "down"


# --- (the cross-site verifier of 165ceee0, follow-ups) ----------------------------------------------------------------

def test_a_rebound_name_is_never_the_servers_own(home, monkeypatch):  # noqa: F811
    """(1) DNS rebinding: a page at evil.example whose name now points at the server sends Origin and Host
    evil.example, so "the same as Host" let it in. With the check on, a request's Host must be one of the server's own
    names (localhost, 127.0.0.1, ::1, FAMILIAR_TAILNET_HOST, FAMILIAR_HOSTS) and an Origin must name one of them too:
    the rebound socket and POST are refused, and so is a plain GET (his talk page, his contact card)."""
    monkeypatch.setenv("FAMILIAR_ORIGIN_CHECK", "on")
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_TAILNET_HOST", "atlas.tail.example")
    monkeypatch.setenv("FAMILIAR_HOSTS", "atlas, 100.64.0.7")
    rid = pages.make(record(), model_name="fake")["id"]

    async def go(client):
        p = client.port
        evil = {"Origin": f"http://evil.example:{p}", "Host": f"evil.example:{p}"}
        out = [await opens_with(client, evil),
               (await client.post(f"/pages/{rid}/down", json={"reason": "x"}, headers=evil)).status,
               (await client.get("/leave", headers={"Host": f"evil.example:{p}"})).status,
               (await client.get("/", headers={"Host": f"evil.example:{p}"})).status,
               await opens_with(client, {"Origin": f"http://evil.example:{p}"})]       # Host ours, Origin not
        for host in (f"127.0.0.1:{p}", f"localhost:{p}", f"[::1]:{p}", f"ATLAS.tail.example:{p}", f"atlas:{p}",
                     f"100.64.0.7:{p}", "atlas.tail.example"):
            out.append(await opens_with(client, {"Host": host, "Origin": f"http://{host}"}))
        return out
    assert run(go) == [403] * 5 + [101] * 7
    assert pages.read_state(rid)["state"] == "made"


async def opens_with(client: TestClient, headers: dict) -> int:
    try:
        ws = await client.ws_connect("/ws", headers=headers)
    except aiohttp.WSServerHandshakeError as e:
        return e.status
    await ws.send_json(START)
    while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
        pass
    await ws.close()
    return 101


def test_off_any_host_is_let_in_and_a_strange_one_is_logged(home, monkeypatch, capsys):  # noqa: F811
    monkeypatch.delenv("FAMILIAR_ORIGIN_CHECK", raising=False)

    async def go(client):
        return (await client.get("/healthz", headers={"Host": "evil.example"})).status
    assert run(go) == 200
    assert "host_foreign" in capsys.readouterr().err


def test_no_page_of_the_server_can_be_framed_nor_its_photos_taken(home, monkeypatch, tmp_path):  # noqa: F811
    """(2) A stranger's page framing the panel lets a decoy over OFF THE RECORD turn his AI back on with one click:
    every answer says no framing (X-Frame-Options DENY, frame-ancestors 'none', kept beside a policy a page has).
    (3) A photo is no image for another site's page (Cross-Origin-Resource-Policy same-origin). Whatever the switch."""
    monkeypatch.delenv("FAMILIAR_ORIGIN_CHECK", raising=False)
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    (tmp_path / "people" / "photos").mkdir(parents=True)
    (tmp_path / "people" / "photos" / "a.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "people" / "people.json").write_text(
        '{"people": [{"name": "Ada One", "photos": [{"src": "photos/a.jpg"}]}]}')
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people" / "people.json"))
    state = pages.make(record(), model_name="fake")

    async def go(client):
        out = []
        for path in ("/", "/compare", f"/pages/{state['token']}", "/people/ada-one/photo", "/healthz", "/nowhere"):
            r = await client.get(path)
            out.append((path, r.status, r.headers.get("X-Frame-Options"),
                        "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", ""),
                        r.headers.get("Cross-Origin-Resource-Policy")))
        return out
    for path, status, xfo, ancestors, corp in run(go):
        assert (xfo, ancestors, corp) == ("DENY", True, "same-origin"), (path, status)


def test_an_origin_may_name_another_of_its_own_names_on_the_same_port(home, monkeypatch):  # noqa: F811
    """(The verifier of a23dd534) By design: a page at localhost:p opening the socket of 127.0.0.1:p is the same
    server, so an Origin naming any of its own names on the request's port is its own; another port is not."""
    monkeypatch.setenv("FAMILIAR_ORIGIN_CHECK", "on")
    monkeypatch.setenv("FAMILIAR_TAILNET_HOST", "atlas.tail.example")
    monkeypatch.setenv("FAMILIAR_HOSTS", "atlas")

    async def go(client):
        p = client.port
        return [await opens_with(client, {"Host": f"127.0.0.1:{p}", "Origin": f"http://localhost:{p}"}),
                await opens_with(client, {"Host": f"atlas.tail.example:{p}", "Origin": f"https://atlas:{p}"}),
                await opens_with(client, {"Host": f"127.0.0.1:{p}", "Origin": f"http://localhost:{p + 1}"}),
                await opens_with(client, {"Host": f"atlas:{p}", "Origin": f"https://atlas.tail.example:{p + 1}"})]
    assert run(go) == [101, 101, 403, 403]


def started_log(tmp_path, **env: str) -> list[dict]:
    """The JSON lines `familiar serve` logs up to `serving`, with these settings."""
    ready = tmp_path / "ready.json"
    base = {k: v for k, v in os.environ.items() if not k.startswith("FAMILIAR_")}
    proc = subprocess.Popen([sys.executable, "-m", "familiar", "serve", "--port", "0", "--ready-file", str(ready),
                             "--stt", "off", "--listener", "off"],
                            env={**base, "FAMILIAR_HOME": str(tmp_path / "home"), **env}, cwd=REPO,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        end = time.monotonic() + 60
        while not ready.exists() and time.monotonic() < end and proc.poll() is None:
            time.sleep(0.05)
    finally:
        proc.terminate()
        err = proc.communicate(timeout=20)[1]
    return [json.loads(line) for line in err.splitlines() if line.startswith("{")]


def test_it_logs_its_own_names_at_start_and_warns_when_the_tailnet_name_is_unset(tmp_path):
    """(The verifier of a23dd534) The names it answers to are in its log from the start (`names`), and with no
    FAMILIAR_TAILNET_HOST it says so (`tailnet_host_unset`): with the check on, a phone using the tailnet name is
    refused, and the log says why before the first refusal."""
    unset = {e["event"]: e for e in started_log(tmp_path / "a", FAMILIAR_ORIGIN_CHECK="on", FAMILIAR_HOSTS="atlas")}
    assert unset["names"]["names"] == ["127.0.0.1", "::1", "atlas", "localhost"]
    assert unset["names"]["origin_check"] is True
    assert "unknown_host" in unset["tailnet_host_unset"]["warning"]
    named = {e["event"]: e for e in started_log(tmp_path / "b", FAMILIAR_TAILNET_HOST="Atlas.Tail.Example.",
                                                FAMILIAR_ORIGINS="https://lens.example")}
    assert named["names"]["names"] == ["127.0.0.1", "::1", "atlas.tail.example", "localhost"]
    assert named["names"]["origin_check"] is False and named["names"]["origins"] == ["https://lens.example"]
    assert "tailnet_host_unset" not in named
