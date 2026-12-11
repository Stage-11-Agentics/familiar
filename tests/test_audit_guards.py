"""The audit's guards (code audit, Dec 3, T1 to T3): one failing per-line hook costs that line, never the session's
transcript or listener; one failing step of a stop never leaves the session stopping for ever; and `scripts/deploy`
never stops or replaces a server while `familiar sessions` would list a session, unless forced. Fake engines, a
temporary FAMILIAR_HOME and a temporary deploy root only."""
import asyncio
import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import engines, protocol, server
from familiar import sessions as fsessions

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000, "accepts_end": True}
TONE = b"\x10\x00" * 16000          # 1 s at 16 kHz

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deploy"
_loader = importlib.machinery.SourceFileLoader("deploy_script_guard", str(SCRIPT))
_spec = importlib.util.spec_from_loader("deploy_script_guard", _loader)
deploy = importlib.util.module_from_spec(_spec)
_loader.exec_module(deploy)


async def next_of(ws, type_, timeout=5.0, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), timeout)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def logged(err: str, event: str) -> list[dict]:
    return [r for r in (json.loads(x) for x in err.splitlines() if x.startswith("{")) if r.get("event") == event]


def rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


# --- T1: the workers outlive a failing hook --------------------------------------------------------------------------

def test_a_failing_per_line_hook_costs_one_line_and_the_transcript_goes_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    calls = {"n": 0}
    to_room = server.Live.to_room

    def boom(self, msg, line, named=None, decide=True):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("one feature's per-line hook")
        return to_room(self, msg, line, named, decide)

    monkeypatch.setattr(server.Live, "to_room", boom)

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            for i in range(20):                           # the fake makes a line per 2 s of audio: ten lines
                await ws.send_bytes(protocol.pack_frame(i * 16000, TONE))
            await next_of(ws, "ack", samples=20 * 16000)
            live = hub.live[sid]
            for _ in range(100):
                if len(rows(live.session.path / "transcript.jsonl")) == 10:
                    break
                await asyncio.sleep(0.05)
            assert len(rows(live.session.path / "transcript.jsonl")) == 10, "every line after the failing one"
            assert not live.stt_task.done(), "the transcript's worker is still running"
            assert calls["n"] == 10
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", timeout=10)

    asyncio.run(scenario())
    (row,) = logged(capsys.readouterr().err, "emit_line_error")
    assert "one feature's per-line hook" in row["error"] and row["where"]
    assert row["audio_start"] == 2.0


def test_a_failing_reply_costs_that_reply_and_the_listener_goes_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    calls = {"n": 0}
    take = server.Live.take_reply

    async def boom(self, reply):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("one reply's card")
        return await take(self, reply)

    monkeypatch.setattr(server.Live, "take_reply", boom)

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "say", "text": "the first note"})
            await ws.send_json({"type": "say", "text": "the second note"})
            await next_of(ws, "listener", state="done")   # the second's: the worker took it after the first failed
            assert not hub.live[sid].lis_task.done()
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", timeout=10)

    asyncio.run(scenario())
    (row,) = logged(capsys.readouterr().err, "take_reply_error")
    assert "one reply's card" in row["error"] and row["reply"] == "Reply"


def test_back_on_the_record_even_when_collecting_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def boom(self):
        raise RuntimeError("collect")

    monkeypatch.setattr(server.Live, "collect", boom)

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            assert hub.live[sid].ai_out is False
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", timeout=10)

    asyncio.run(scenario())
    assert logged(capsys.readouterr().err, "come_in_error")


# --- T2: a stop always ends ------------------------------------------------------------------------------------------

def test_a_failing_stop_step_still_ends_the_session(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    release = server.Live.desk_release

    async def boom(self):
        if self.stopping:
            raise OSError(28, "No space left on device")
        return await release(self)

    monkeypatch.setattr(server.Live, "desk_release", boom)

    async def scenario() -> Path:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_bytes(protocol.pack_frame(0, TONE))
            await next_of(ws, "ack", samples=16000)
            path = hub.live[sid].session.path
            await ws.send_json({"type": "stop"})
            assert (await next_of(ws, "stopped", timeout=10))["session_id"] == sid
            assert sid not in hub.live
            return path

    path = asyncio.run(scenario())
    meta = json.loads((path / "session.json").read_text())
    assert meta["stopped_at"] is not None
    assert [e["kind"] for e in rows(path / "events.jsonl")][-1] == "stopped"
    assert not fsessions.held_by_server(path / "audio.pcm")
    assert fsessions.open_sessions(tmp_path) == [], "familiar sessions no longer lists it"
    (row,) = logged(capsys.readouterr().err, "stop_step_error")
    assert row["step"] == "desk_release" and "No space left" in row["error"]


def test_a_spawned_task_that_fails_is_logged(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def fails() -> None:
        raise RuntimeError("a timer's close")

    async def scenario() -> None:
        hub = server.Hub(None, None)
        task = hub.spawn(fails())
        with pytest.raises(RuntimeError):
            await task
        cancelled = hub.spawn(asyncio.sleep(10))
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled

    asyncio.run(scenario())
    (row,) = logged(capsys.readouterr().err, "task_error")
    assert "a timer's close" in row["error"] and row["task"].endswith("fails")


# --- T3: the deploy refuses while a session is open ------------------------------------------------------------------

def a_session(home: Path, sid: str, *, stopped: str | None = None, reason: str | None = None, end_asked: bool = False,
              realm: str = "personal") -> Path:
    """A session's folder as a server leaves it: session.json, events.jsonl and audio.pcm."""
    folder = home / realm / "sessions" / "2026-12-03" / sid
    folder.mkdir(parents=True)
    meta = {"session_id": sid, "realm": realm, "agent": "gregorovich", "canon": "private",
            "started_at": "2026-12-03T18:01:00.000-08:00", "stopped_at": None, "sample_rate": 16000}
    events = [{"type": "event", "id": "e1", "kind": "started", "at": meta["started_at"]}]
    if end_asked:
        meta["end_asked"] = {"at": "2026-12-03T18:30:00.000-08:00", "reason": protocol.SERVER_STOP}
    if stopped is not None:
        meta["stopped_at"] = stopped
        events.append({"type": "event", "id": "e2", "kind": "stopped", "at": stopped, **({"reason": reason} if reason
                                                                                          else {})})
    (folder / "session.json").write_text(json.dumps(meta))
    (folder / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    (folder / "audio.pcm").write_bytes(b"\x00\x00" * 160)
    return folder


def test_the_deploy_reads_open_sessions_as_familiar_sessions_does(tmp_path):
    at = "2026-12-03T19:00:00.000-08:00"
    a_session(tmp_path, "open")
    a_session(tmp_path, "grace", stopped=at, reason=protocol.GRACE_REASON)
    a_session(tmp_path, "shutdown", stopped=at, reason=protocol.SHUTDOWN_REASON, realm="company")
    a_session(tmp_path, "asked", end_asked=True)
    a_session(tmp_path, "ended", stopped=at)
    a_session(tmp_path, "sealed", stopped=at, reason=protocol.SERVER_STOP, end_asked=True)
    a_session(tmp_path, "asked-then-grace", stopped=at, reason=protocol.GRACE_REASON, end_asked=True)
    a_session(tmp_path, "failed", stopped=at, reason="engines failed")
    want = {r["session_id"] for r in fsessions.open_sessions(tmp_path)}
    assert want == {"open", "grace", "shutdown", "asked"}
    assert {r["session_id"] for r in deploy.open_sessions(tmp_path)} == want
    assert set(deploy.REOPENS) == set(protocol.REOPENS) and deploy.SESSION_CANON == protocol.CANON
    assert deploy.SESSION_REALMS == protocol.REALMS


@pytest.fixture
def stubbed(tmp_path, monkeypatch):
    """A deploy root on disk whose server is the session home's, with every step that would run or stop a real
    server replaced by a note of the call. HOME is a temporary folder: a deploy.json with no home (one these tests'
    deploys write) is read as ~/.familiar, and on Atlas the real one holds Atin's sessions."""
    root, home = (tmp_path / "root").resolve(), (tmp_path / "home").resolve()
    root.mkdir()
    home.mkdir()
    monkeypatch.setenv("HOME", str((tmp_path / "user").resolve()))
    monkeypatch.delenv("FAMILIAR_HOME", raising=False)
    (root / "deploy.json").write_text(json.dumps({"ref": "origin/main", "sha": "a" * 40, "port": 1, "home": str(home)}))
    calls: list[str] = []
    monkeypatch.setattr(deploy, "sync_app", lambda root, app, tar: calls.append("sync"))
    monkeypatch.setattr(deploy, "stop_servers", lambda root: calls.append("stop_servers") or [])
    monkeypatch.setattr(deploy, "start_server", lambda *a, **k: calls.append("start_server") or 4242)
    monkeypatch.setattr(deploy, "verify", lambda app, port: calls.append("verify"))
    monkeypatch.setattr(deploy, "_listener", lambda port: None)
    monkeypatch.setattr(deploy, "prune", lambda root, keep: None)
    monkeypatch.setattr(deploy, "install_keeper", lambda root, source: calls.append("keeper") or {
        "label": "k", "pid": 1, "digest": "d" * 12, "persistent": False})
    monkeypatch.setattr(deploy, "install_archive", lambda root: {"label": "a", "at": "03:30", "dest": None})
    monkeypatch.setattr(deploy, "uninstall_keeper", lambda root: calls.append("uninstall_keeper"))
    monkeypatch.setattr(deploy, "uninstall_archive", lambda root: calls.append("uninstall_archive"))
    return root, home, calls


def params(root: Path, op: str = "deploy", **extra) -> dict:
    return {"op": op, "root": str(root), "port": 1, "ref": "origin/main", "sha": "b" * 40, "home": None, **extra}


def test_a_deploy_or_stop_refuses_while_a_session_is_open(stubbed, capsys):
    root, home, calls = stubbed
    a_session(home, "S-open")
    a_session(home, "S-grace", stopped="2026-12-03T19:00:00.000-08:00", reason=protocol.GRACE_REASON)
    for op in ("deploy", "stop"):
        with pytest.raises(deploy.Failed) as refused:
            deploy.remote_main(params(root, op), None)
        assert refused.value.code == deploy.EXIT_SESSIONS_OPEN
        said = str(refused.value)
        assert "S-open" in said and "S-grace" in said and "--force" in said and str(home) in said
        assert "closed by the server; reopens if its phone returns" in said
    assert "stop_servers" not in calls and "uninstall_keeper" not in calls
    assert not (root / "serve.sh").exists() and not (root / "current").exists(), "nothing was changed"
    assert not (root / ".deploy.lock").exists(), "the lock is let go"


def test_familiar_stop_is_offered_for_a_session_closed_by_the_server_alone(stubbed):
    root, home, _ = stubbed
    a_session(home, "S-rec")
    with pytest.raises(deploy.Failed) as refused:
        deploy.remote_main(params(root), None)
    assert "familiar stop" not in str(refused.value), "never offered while the only session is recording"
    a_session(home, "S-stale", stopped="2026-12-01T19:00:00.000-08:00", reason=protocol.SHUTDOWN_REASON)
    for op in ("deploy", "stop"):
        with pytest.raises(deploy.Failed) as refused:
            deploy.remote_main(params(root, op), None)
        (line,) = [x for x in str(refused.value).splitlines() if "familiar stop" in x]
        assert "S-stale" in line and "S-rec" not in line


def test_a_deploy_json_with_no_home_is_read_as_the_live_home_not_the_callers(stubbed, tmp_path, monkeypatch):
    root, _, _ = stubbed
    user = (tmp_path / "user").resolve()                # HOME, as the fixture set it
    scratch = (tmp_path / "scratch").resolve()
    monkeypatch.setenv("FAMILIAR_HOME", str(scratch))   # a caller's shell with a scratch home exported
    (root / "deploy.json").write_text(json.dumps({"ref": "origin/main", "sha": "a" * 40, "port": 1, "home": None}))
    a_session(user / ".familiar", "S-live")
    for named in (None, str(scratch)):                  # from Atlas's ssh (no home sent) and from that shell (sent)
        with pytest.raises(deploy.Failed, match="S-live") as refused:
            deploy.remote_main(params(root, home=named), None)
        assert refused.value.code == deploy.EXIT_SESSIONS_OPEN
    a_session(scratch, "S-scratch")                     # the home a call names is read as well, never instead
    with pytest.raises(deploy.Failed) as refused:
        deploy.remote_main(params(root, "stop", home=str(scratch)), None)
    assert "S-live" in str(refused.value) and "S-scratch" in str(refused.value)
    assert deploy.session_homes(root, str(scratch)) == [user / ".familiar", scratch]


def test_force_deploys_and_stops_with_sessions_open(stubbed, capsys):
    root, home, calls = stubbed
    a_session(home, "S-open")
    assert deploy.remote_main(params(root, force=True), None) == 0
    assert calls[:3] == ["sync", "stop_servers", "start_server"] and "keeper" in calls
    assert "S-open" in capsys.readouterr().err, "a forced deploy names what it cut"
    calls.clear()
    assert deploy.remote_main(params(root, "stop", force=True), None) == 0
    assert calls == ["uninstall_keeper", "uninstall_archive", "stop_servers"]


def test_with_no_session_open_a_deploy_and_a_stop_go_ahead(stubbed):
    root, home, calls = stubbed
    a_session(home, "S-ended", stopped="2026-12-03T19:00:00.000-08:00")
    assert deploy.remote_main(params(root), None) == 0
    assert "stop_servers" in calls and (root / "serve.sh").exists()
    calls.clear()
    assert deploy.remote_main(params(root, "stop"), None) == 0
    assert calls == ["uninstall_keeper", "uninstall_archive", "stop_servers"]


def test_the_home_a_deploy_names_is_read_too_and_force_rides_the_remote_params(stubbed, tmp_path, monkeypatch):
    root, _, calls = stubbed
    other = (tmp_path / "other-home").resolve()
    a_session(other, "S-there")
    with pytest.raises(deploy.Failed, match="S-there"):
        deploy.remote_main(params(root, home=str(other)), None)
    sent: list[dict] = []
    monkeypatch.setattr(deploy, "run_on_atlas", lambda p, tar: sent.append(p) or 0)
    assert deploy.main(["--stop", "--force"]) == 0 and sent[-1]["force"] is True
    assert deploy.main(["--stop"]) == 0 and sent[-1]["force"] is False


def test_no_test_reaches_the_real_familiar_home():
    """(Dec 6) The gate runs on Atlas as the live server's user: every module's familiar_home() is the test's own."""
    from familiar import archive, canon, store
    real = Path("~/.familiar").expanduser().resolve()
    for module in (store, canon, archive):
        home = module.familiar_home().resolve()
        assert home != real and real not in home.parents, f"{module.__name__}.familiar_home() is {home}"
