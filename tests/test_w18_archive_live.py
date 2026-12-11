"""(w18) Each session to the archive at its stop and every 90 minutes while it is open (Atin, Dec 3: "when a session
ends, that's really when I want to start uploading it. What I want to avoid is running a recorder for 10 hours."):
`familiar archive --session`, the nightly run's own verified path, run by the server off its live loop. Every
destination here is a local folder."""
import asyncio
import hashlib
import json
import shutil
import sys
import time
from argparse import Namespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import archive, archive_live, protocol, server

pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync not installed")

SILENCE = bytes(16000)    # half a second
START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 10)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def archive_root(path):
    """A destination root as it is made once, by hand: the folder and its marker."""
    path.mkdir(parents=True)
    (path / archive.MARKER).write_text(archive.MARKER_TEXT)
    return path


def live_archive(monkeypatch, home, dest) -> None:
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv(archive_live.SWITCH, "on")
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", str(dest))


def lines(capsys) -> list[dict]:
    """The server's `archive_live` log lines so far (its log is JSON lines on stderr)."""
    out = []
    for line in capsys.readouterr().err.splitlines():
        if line.startswith("{") and '"archive_live"' in line:
            out.append(json.loads(line))
    return out


def digests(folder) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()}


def recorded(home, dest) -> dict:
    state = json.loads((home / archive.STATE_DIR / "state.json").read_text())
    return state["dests"][str(dest)]


def serve(home, scenario) -> None:
    async def go() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            await scenario(hub, client)
    asyncio.run(go())


async def recording(client, frames: int = 2):
    ws = await client.ws_connect("/ws")
    await ws.send_json(START)
    sid = (await next_of(ws, "started"))["session_id"]
    for i in range(frames):
        await ws.send_bytes(protocol.pack_frame(i * 8000, SILENCE))
    await next_of(ws, "ack", samples=frames * 8000)
    return ws, sid


def test_a_session_goes_to_the_archive_at_its_stop(tmp_path, monkeypatch, capsys):
    """At his End the session is copied whole, verified by sha256 and recorded as ended; the nightly run then finds it
    settled. Its start and result are JSON lines in the server's log."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    live_archive(monkeypatch, home, dest)
    got: dict = {}

    async def scenario(hub, client) -> None:
        ws, sid = await recording(client)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        got["sid"] = sid
        got["records"] = await asyncio.gather(*hub.archive.tasks)

    serve(home, scenario)
    folder = next((home / "personal" / "sessions").glob(f"*/{got['sid']}"))
    unit = str(folder.relative_to(home))
    copy = dest / unit
    assert digests(copy) == digests(folder) and (copy / "audio.pcm").stat().st_size == 2 * len(SILENCE)
    assert recorded(home, dest)[unit]["ended"] is True
    said = lines(capsys)
    assert [(x["step"], x["why"], x["unit"]) for x in said] == [("start", "stopped", unit), ("copied", "stopped", unit)]
    assert said[1]["result"]["verified"] is True and said[1]["exit"] == 0 and said[1]["session"] == got["sid"]
    # the nightly run, which still runs, finds it there as it is
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    assert archive.archive_main(Namespace(day=None, due=True, until=unit.split("/")[2], verify=False)) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["settled"] == 1


def test_an_open_session_goes_every_period_and_its_stop_sends_the_last(tmp_path, monkeypatch, capsys):
    """While the session records, a copy goes every EVERY_S of wall time (90 minutes; a fraction of a second here),
    recorded as open; the stop sends the last one, whole and ended."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    live_archive(monkeypatch, home, dest)
    monkeypatch.setattr(archive_live, "EVERY_S", 0.3)
    monkeypatch.setattr(archive_live, "LOOK_S", 0.05)
    got: dict = {}

    async def scenario(hub, client) -> None:
        ws, sid = await recording(client)
        folder = next((home / "personal" / "sessions").glob(f"*/{sid}"))
        unit = str(folder.relative_to(home))
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            state = home / archive.STATE_DIR / "state.json"
            if state.exists() and unit in recorded(home, dest):
                break
            await asyncio.sleep(0.05)
        got["open"] = dict(recorded(home, dest)[unit])
        got["open copy"] = json.loads((dest / unit / "session.json").read_text())["stopped_at"]
        await ws.send_bytes(protocol.pack_frame(16000, SILENCE))
        await next_of(ws, "ack", samples=24000)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        await asyncio.gather(*hub.archive.tasks)
        got["unit"], got["folder"] = unit, folder

    serve(home, scenario)
    unit, folder = got["unit"], got["folder"]
    assert got["open"]["ended"] is False and got["open copy"] is None
    assert recorded(home, dest)[unit]["ended"] is True
    there = digests(dest / unit)                            # (and the hold the open session had: nothing is deleted)
    assert {name: there.get(name) for name in digests(folder)} == digests(folder)
    assert (dest / unit / "audio.pcm").stat().st_size == 3 * len(SILENCE)
    said = [(x["step"], x["why"]) for x in lines(capsys) if x["step"] != "start"]
    # the stop's copy is settled when an open one that began just before the stop cloned the stopped files
    assert ("copied", "open") in said and said[-1] in (("copied", "stopped"), ("settled", "stopped"))


# A copy that runs long, as `familiar archive` does with its rsync and ssh: a command with a child of its own, which
# writes the child's PID where the test can read it and then waits.
SLEEPER = ("import subprocess, sys, time\n"
           "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
           "with open(sys.argv[1], 'w') as f:\n"
           "    f.write(str(child.pid))\n"
           "time.sleep(60)\n")


def sleeper(monkeypatch, pidfile) -> None:
    monkeypatch.setattr(archive_live.Shipper, "argv", lambda self, unit: [sys.executable, "-c", SLEEPER, str(pidfile)])


async def child_of_the_copy(pidfile) -> int:
    for _ in range(500):
        if pidfile.exists() and pidfile.read_text():
            return int(pidfile.read_text())
        await asyncio.sleep(0.02)
    raise AssertionError("the copy never started its child")


def gone(pid: int, within_s: float = 5.0) -> bool:
    """Whether `pid` is gone (killed and reaped, by its parent or by launchd once orphaned) within `within_s`."""
    import os
    deadline = time.monotonic() + within_s
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def end_test_process(pid: int | None) -> None:
    """A child the copy left running (the bug this guards) is the test's own: ended by its PID, never left behind."""
    import os
    import signal
    if pid is not None:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_the_servers_stop_cuts_a_copy_at_once_and_ends_its_whole_group(tmp_path, monkeypatch, capsys, caplog):
    """The Merge Captain on 63f9cf40, items 1 and 2. A copy that takes long never holds his End (`stopped` comes at
    once), and never holds the server's stop: with a session open and a copy under way, Hub.shutdown, with the real
    wait (CLOSE_WAIT_S), returns at once and the copy is cut, logged "left; the nightly run takes it". It is ended
    whole: the command's own child (rsync and ssh, in `familiar archive`) is gone with it, so no transfer outlives
    the run lock. And reaped before the server's loop closes (the verifier, item (c)): nothing of it is left for the
    closed loop, so the stop never logs "Event loop is closed"."""
    import gc
    import os

    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    live_archive(monkeypatch, home, dest)
    pidfile = tmp_path / "child.pid"
    sleeper(monkeypatch, pidfile)
    unraised: list[str] = []                                # what a transport's __del__ raises after the loop closed
    monkeypatch.setattr(sys, "unraisablehook", lambda u: unraised.append(f"{u.exc_value!r} in {u.object!r}"))
    got: dict = {"child": None}

    async def scenario(hub, client) -> None:
        ws, _ = await recording(client)
        t0 = time.monotonic()
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        got["stop_s"] = time.monotonic() - t0
        got["child"] = await child_of_the_copy(pidfile)    # the copy under way, with its child
        proc = hub.archive.proc
        got["own group"] = os.getpgid(proc.pid) == proc.pid != os.getpgid(0)
        await recording(client)                             # a session open at the server's stop
        t0 = time.monotonic()
        await hub.shutdown()                                # the server's stop, with its real wait
        got["shutdown_s"] = time.monotonic() - t0
        got["leader"] = proc.returncode
        got["after"] = (hub.archive.proc, hub.archive.tasks)

    try:
        serve(home, scenario)
        assert got["stop_s"] < 3
        assert got["shutdown_s"] < 3                        # not CLOSE_WAIT_S of 20 s on top of the finalize
        assert got["own group"] is True
        assert got["leader"] is not None                    # ended and reaped, not left running
        assert gone(got["child"])                           # its child too: the whole group is ended
        assert got["after"] == (None, set())
        gc.collect()                                        # the loop is closed: whatever held the copy goes now
        err = capsys.readouterr().err
        said = [json.loads(x) for x in err.splitlines() if x.startswith("{") and '"archive_live"' in x]
        assert [x["step"] for x in said] == ["start", "cut"]
        assert said[1]["error"] == "left at the server's stop; the nightly run takes it"
        assert unraised == [] and "Event loop is closed" not in err
        assert not [r.getMessage() for r in caplog.records if r.name == "asyncio" and "closed" in r.getMessage()]
    finally:
        end_test_process(got["child"])


def test_a_copy_past_its_timeout_is_ended_whole_and_a_failure_is_logged_and_left(tmp_path, monkeypatch, capsys):
    """A copy with no result in TIMEOUT_S (3 hours; a moment here) is ended with its whole group, its child included,
    and logged as failed (the nightly run takes it). A destination with no marker fails the copy, logged with why,
    and nothing is written there."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    live_archive(monkeypatch, home, dest)
    real = archive_live.Shipper.argv
    pidfile = tmp_path / "child.pid"
    sleeper(monkeypatch, pidfile)
    monkeypatch.setattr(archive_live, "TIMEOUT_S", 2.0)
    got: dict = {"child": None}

    async def timed_out(hub, client) -> None:
        ws, _ = await recording(client)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        got["child"] = await child_of_the_copy(pidfile)
        got["records"] = await asyncio.wait_for(asyncio.gather(*hub.archive.tasks), 10)

    try:
        serve(home, timed_out)
        assert gone(got["child"])
        said = lines(capsys)
        assert [x["step"] for x in said] == ["start", "failed"]
        assert said[1]["error"] == "no result in 2 s; ended" and said[1]["exit"] is None
    finally:
        end_test_process(got["child"])

    # no marker at the destination: the copy fails, is logged, and leaves nothing there
    monkeypatch.setattr(archive_live.Shipper, "argv", real)
    unmarked = tmp_path / "unmarked"
    unmarked.mkdir()
    live_archive(monkeypatch, tmp_path / "home2", unmarked)

    async def failing(hub, client) -> None:
        ws, _ = await recording(client)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        await asyncio.gather(*hub.archive.tasks)

    serve(tmp_path / "home2", failing)
    said = lines(capsys)
    assert [x["step"] for x in said] == ["start", "failed"]
    assert said[1]["exit"] == 1 and "not an archive root" in said[1]["error"]
    assert list(unmarked.iterdir()) == []


def a_session(home, sid: str):
    d = home / "personal" / "sessions" / "2026-12-04" / sid
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({"session_id": sid, "canon": "private",
                                                "stopped_at": "2026-12-04T03:40:00.000-08:00"}))
    (d / "audio.pcm").write_bytes(b"\x01\x02" * 500)
    return d


def test_a_live_copy_waits_for_the_nightly_runs_lock_and_the_nightly_fails_at_once_as_before(tmp_path, monkeypatch,
                                                                                             capsys):
    """The verifier of 63f9cf40, item (a). A session stopped while the nightly run holds the archive's lock: its copy
    (`familiar archive --session`) tries the lock every LOCK_POLL_S and goes once the nightly run is done, rather than
    failing and waiting a day for the next night; one held past SESSION_LOCK_WAIT_S (30 minutes) fails it, for the
    nightly run. The nightly run is as it was: while a copy holds the lock it fails at once. And the server's live
    copy, a subprocess off the live loop with the real wait, goes the same way."""
    import threading

    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    a_session(home, "a")
    unit = "personal/sessions/2026-12-04/a"
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", str(dest))
    monkeypatch.setattr(archive, "LOCK_POLL_S", 0.05, raising=False)

    def nightly(hold_s: float) -> threading.Thread:
        """The nightly run under way: the archive's lock, held `hold_s` from the moment this returns."""
        held = threading.Event()

        def hold() -> None:
            with archive.locked(home):
                held.set()
                time.sleep(hold_s)

        night = threading.Thread(target=hold)
        night.start()
        assert held.wait(5)
        return night

    def session_copy():
        t0 = time.monotonic()
        code = archive.archive_main(Namespace(day=None, due=False, until=None, verify=False, session=unit))
        out = capsys.readouterr()
        lines_out = out.out.strip().splitlines()
        return code, time.monotonic() - t0, json.loads(lines_out[-1]) if lines_out else None, out.err

    night = nightly(0.6)
    code, took, summary, err = session_copy()
    night.join()
    assert code == 0 and took >= 0.4, err                   # it waited for the nightly run, then went
    assert (summary["copied"], summary["verified"]) == (1, True) and summary["waited_s"] >= 0.4
    assert digests(dest / unit) == digests(home / unit)

    # held past its wait: the copy fails, for the nightly run
    monkeypatch.setattr(archive, "SESSION_LOCK_WAIT_S", 0.3, raising=False)
    with archive.locked(home):
        code, took, summary, err = session_copy()
    assert code == 1 and 0.3 <= took < 3 and summary is None
    assert "another archive run holds" in err and "(waited 0.3 s)" in err

    # the nightly run as it was: it never waits, and fails at once while a copy holds the lock
    with archive.locked(home):
        t0 = time.monotonic()
        code = archive.archive_main(Namespace(day=None, due=True, until="2026-12-04", verify=False))
        took = time.monotonic() - t0
    assert code == 1 and took < 0.25 and "another archive run holds" in capsys.readouterr().err

    # the server's live copy, a subprocess with the real wait and poll: it goes once the nightly run is done
    folder = a_session(home, "b")
    logged: list[dict] = []
    shipper = archive_live.Shipper(home, str(dest), lambda *a, **k: logged.append(k))

    async def go() -> dict:
        night = nightly(1.5)
        record = await asyncio.wait_for(shipper.ship(folder, "b", "stopped"), 30)
        night.join()
        return record

    record = asyncio.run(go())
    assert record["step"] == "copied" and record["result"]["verified"] is True, record
    assert isinstance(record["result"]["waited_s"], float)
    assert digests(dest / "personal" / "sessions" / "2026-12-04" / "b") == digests(folder)


def test_off_or_with_no_destination_nothing_is_copied(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    assert server.Hub(None, None).archive is None                          # off unless on
    monkeypatch.setenv(archive_live.SWITCH, "on")
    assert server.Hub(None, None).archive is None                          # on, with nowhere to copy to
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", "relative/path")
    assert server.Hub(None, None).archive is None                          # a destination that does not read
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", str(tmp_path / "dest"))
    assert server.Hub(None, None).archive is not None
    for value, want in (("on", True), ("1", True), ("true", True), ("off", False), ("", False), ("no", False)):
        monkeypatch.setenv(archive_live.SWITCH, value)
        assert archive_live.on() is want


def test_the_deploy_turns_it_on_and_gives_the_default_roots_server_the_nightly_destination(tmp_path, monkeypatch):
    """serve.sh turns FAMILIAR_ARCHIVE_LIVE on; the default root's server copies where its nightly run does (Vela, as
    root) unless the deploy named another; a scratch root's server has no destination, so it copies nothing."""
    import importlib.machinery
    import importlib.util
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parent.parent / "scripts" / "deploy"
    loader = importlib.machinery.SourceFileLoader("deploy_w18", str(script))
    deploy = importlib.util.module_from_spec(importlib.util.spec_from_loader("deploy_w18", loader))
    loader.exec_module(deploy)
    assert 'export FAMILIAR_ARCHIVE_LIVE="${FAMILIAR_ARCHIVE_LIVE:-on}"' in deploy.SERVE_SH
    seen: list[dict] = []

    def serve_sh(argv, env=None, **kw):                     # serve.sh is never run: its environment is what counts
        seen.append(dict(env))
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(deploy.subprocess, "run", serve_sh)
    main, scratch = (tmp_path / "familiar").resolve(), (tmp_path / "scratch").resolve()
    for root in (main, scratch):
        root.mkdir()
    monkeypatch.setattr(deploy, "default_root", lambda: main)
    for root, settings in ((main, {}), (scratch, {}), (main, {"FAMILIAR_ARCHIVE_DEST": "/elsewhere"})):
        with pytest.raises(deploy.Failed):
            deploy.start_server(root, 1, str(tmp_path / "home"), settings)
    got = [(env.get("FAMILIAR_ARCHIVE_DEST"), env.get("FAMILIAR_ARCHIVE_SUDO")) for env in seen]
    assert got == [(deploy.ARCHIVE_DEST, "1"), (None, None), ("/elsewhere", "1")]


def test_the_command_copies_one_session_and_refuses_anything_else(tmp_path, monkeypatch, capsys):
    """`familiar archive --session` copies that session alone, verified and recorded; again, unchanged, it is settled;
    a path that is not a session folder under FAMILIAR_HOME is refused."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    for sid in ("a", "b"):
        d = home / "personal" / "sessions" / "2026-12-04" / sid
        d.mkdir(parents=True)
        (d / "session.json").write_text(json.dumps({"session_id": sid, "canon": "private", "stopped_at": None}))
        (d / "audio.pcm").write_bytes(b"\x01\x02" * 500)
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", str(dest))

    def run(given):
        code = archive.archive_main(Namespace(day=None, due=False, until=None, verify=False, session=given))
        out = capsys.readouterr().out.strip().splitlines()
        return code, json.loads(out[-1]) if out else None

    code, first = run("personal/sessions/2026-12-04/a")
    assert code == 0 and (first["copied"], first["settled"], first["open"], first["verified"]) == (1, 0, 1, True)
    assert (dest / "personal" / "sessions" / "2026-12-04" / "a" / "audio.pcm").exists()
    assert not (dest / "personal" / "sessions" / "2026-12-04" / "b").exists()
    code, again = run(str(home / "personal" / "sessions" / "2026-12-04" / "a"))     # absolute, inside the home
    assert code == 0 and (again["copied"], again["settled"]) == (0, 1)
    for bad in ("personal/sessions/2026-12-04/../2026-12-04/a", "personal/days/2026-12-04", "/etc",
                "personal/sessions/2026-12-04/missing", "company/sessions/2026-12-04/a"):
        assert run(bad) == (1, None), bad
