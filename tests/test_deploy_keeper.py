"""The keeper's decisions in scripts/deploy that no end-to-end check can reach without a reboot: who holds the root's
lock, a PID reused after a boot, backoff after a recovery, and the app a restart runs. Local processes and a temporary
root only."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deploy"
_loader = importlib.machinery.SourceFileLoader("deploy_script", str(SCRIPT))
_spec = importlib.util.spec_from_loader("deploy_script", _loader)
deploy = importlib.util.module_from_spec(_spec)
_loader.exec_module(deploy)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path.resolve()


def sleeper(*argv: str) -> subprocess.Popen:
    """A process whose command line carries `argv`, for the PID and command checks."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", *argv])


def dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def hold(root: Path, by: str, pid: int, at: str | None = None) -> Path:
    lock = root / ".deploy.lock"
    lock.mkdir()
    (lock / "owner.json").write_text(json.dumps({"by": by, "pid": pid, "at": at or deploy._now()}))
    return lock


def test_a_live_holder_keeps_the_lock_past_the_stale_age(root: Path) -> None:
    proc = sleeper()
    try:
        lock = hold(root, "deploy", proc.pid)
        old = time.time() - deploy.LOCK_STALE - 60
        os.utime(lock, (old, old))
        assert not deploy._lock_abandoned(lock, deploy._lock_owner(lock)), "a deploy with a rollback can run that long"
    finally:
        proc.kill()


def test_a_dead_or_reused_holder_or_a_lock_from_before_the_boot_is_abandoned(root: Path, monkeypatch) -> None:
    lock = hold(root, "keeper", dead_pid())
    assert deploy._lock_abandoned(lock, deploy._lock_owner(lock))
    (lock / "owner.json").write_text(json.dumps({"by": "deploy", "pid": os.getpid(),
                                                 "at": "2000-01-01T00:00:00.000+00:00"}))
    assert deploy._lock_abandoned(lock, deploy._lock_owner(lock)), "a PID that started after the lock is a reuse"
    (lock / "owner.json").write_text(json.dumps({"by": "deploy", "pid": os.getpid(), "at": deploy._now()}))
    assert not deploy._lock_abandoned(lock, deploy._lock_owner(lock))
    monkeypatch.setattr(deploy, "_boot_time", lambda: time.time() + 60)
    assert deploy._lock_abandoned(lock, deploy._lock_owner(lock)), "taken before this boot"


def test_a_lock_without_an_owner_goes_by_its_age(root: Path) -> None:
    lock = root / ".deploy.lock"
    lock.mkdir()
    assert not deploy._lock_abandoned(lock, {})
    old = time.time() - deploy.LOCK_STALE - 1
    os.utime(lock, (old, old))
    assert deploy._lock_abandoned(lock, {})


def test_an_abandoned_lock_is_cleared_and_taken(root: Path) -> None:
    hold(root, "deploy", dead_pid())
    assert deploy.take_lock(root, "keeper")
    owner = deploy._lock_owner(root / ".deploy.lock")
    assert (owner["by"], owner["pid"]) == ("keeper", os.getpid())
    assert [p.name for p in root.iterdir()] == [".deploy.lock"], "the moved-aside lock is gone"
    deploy.drop_lock(root)
    assert not (root / ".deploy.lock").exists()


def test_a_deploy_waits_for_the_keeper_and_refuses_another_deploy(root: Path) -> None:
    proc = sleeper()
    try:
        lock = hold(root, "keeper", proc.pid)
        threading.Timer(0.6, lambda: (Path(lock / "owner.json").unlink(), lock.rmdir())).start()
        started = time.monotonic()
        assert deploy.take_lock(root, "deploy", wait=5)
        assert time.monotonic() - started >= 0.5
        assert not deploy.take_lock(root, "keeper"), "the keeper never acts while a deploy holds the root"
        deploy.drop_lock(root)
        hold(root, "deploy", proc.pid)
        assert not deploy.take_lock(root, "deploy", wait=5), "a deploy is refused, not waited for"
        assert "a deploy" in deploy.lock_holder(root)
    finally:
        proc.kill()


def test_only_a_familiar_serve_process_naming_the_root_is_the_server(root: Path) -> None:
    server = sleeper("-m", "familiar", "serve", "--ready-file", f"{root}/ready.json")
    keeper = sleeper(f"{root}/keeper.py", "--keep", str(root))
    try:
        time.sleep(0.2)
        assert deploy._ours(server.pid, root)
        assert not deploy._ours(keeper.pid, root), "after a reboot the keeper may hold server.pid's old PID"
        assert not deploy._ours(server.pid, root / "elsewhere")
    finally:
        server.kill()
        keeper.kill()


def test_a_server_found_up_clears_the_backoff(root: Path) -> None:
    (root / "deploy.json").write_text(json.dumps({"sha": "a" * 40, "port": 1}))
    server = sleeper("-m", "familiar", "serve", f"{root}/ready.json")
    try:
        time.sleep(0.2)
        (root / "server.pid").write_text(f"{server.pid}\n")
        keeper = deploy.Keeper(root)
        keeper.backoff, keeper.next_try = deploy.KEEP_BACKOFF[1], time.monotonic() + 600
        keeper.tick()
        assert keeper.state == "serving" and keeper.next_try == 0 and keeper.backoff == deploy.KEEP_BACKOFF[0]
        assert json.loads((root / "keeper.json").read_text())["state"] == "serving"
    finally:
        server.kill()


def test_a_restart_runs_the_last_verified_app(root: Path) -> None:
    for sha in ("a" * 12, "b" * 12):
        app = root / f"app-{sha}"
        app.mkdir()
        (app / ".synced").write_text(app.name + "\n")
    deploy._repoint(root, "app-" + "b" * 12)                 # a deploy cut off after it repointed
    keeper = deploy.Keeper(root)
    keeper.verified_app({"sha": "a" * 40})
    assert os.readlink(root / "current") == "app-" + "a" * 12
    assert json.loads((root / "keeper.log").read_text().splitlines()[-1])["event"] == "repointed"


def test_the_recorded_settings_leave_out_secrets(monkeypatch) -> None:
    for name in [k for k in os.environ if k.startswith("FAMILIAR_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("FAMILIAR_STT", "fake")
    monkeypatch.setenv("FAMILIAR_KEY_FILE", "/k.env")
    monkeypatch.setenv("FAMILIAR_API_TOKEN", "x")
    monkeypatch.setenv("FAMILIAR_PORT", "1")
    assert deploy.serve_env() == {"FAMILIAR_STT": "fake", "FAMILIAR_KEY_FILE": "/k.env"}


def test_the_nightly_archive_runs_once_a_night_from_the_keeper_file(root: Path) -> None:
    plist = deploy.archive_plist(root, deploy.archive_label(root))
    assert plist["ProgramArguments"][-3:] == [str(root / "keeper.py"), "--archive", str(root)]
    assert plist["StartCalendarInterval"] == {"Hour": 3, "Minute": 30}
    assert "RunAtLoad" not in plist and "KeepAlive" not in plist, "a deploy or a login starts no copy"
    assert deploy.archive_label(root) != deploy.ARCHIVE_LABEL and deploy.archive_plist_path(root).parent == root


def test_only_the_default_root_copies_to_vela_unless_its_deploy_said(root: Path, monkeypatch) -> None:
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", "/from/the/caller")
    meta = {"home": "/h", "env": {"FAMILIAR_STT": "fake"}}
    assert "FAMILIAR_ARCHIVE_DEST" not in deploy.archive_settings(root, meta)
    assert deploy.archive_env(root, meta).get("FAMILIAR_ARCHIVE_DEST") is None, "only the deploy's settings count"
    live = deploy.archive_settings(deploy.default_root(), meta)
    assert (live["FAMILIAR_ARCHIVE_DEST"], live["FAMILIAR_ARCHIVE_SUDO"]) == (deploy.ARCHIVE_DEST, "1")
    assert live["FAMILIAR_HOME"] == "/h"
    said = deploy.archive_settings(root, {"env": {"FAMILIAR_ARCHIVE_DEST": "/d"}})
    assert said["FAMILIAR_ARCHIVE_DEST"] == "/d"


def test_a_failed_night_is_logged_and_shown_and_the_last_good_one_kept(root: Path, monkeypatch) -> None:
    monkeypatch.setattr(deploy, "_launchd", lambda label: {"loaded": False, "pid": None})
    good = {"ok": True, "finished_at": deploy._now()}
    (root / "archive.json").write_text(json.dumps({"last": good, "last_ok": good}))
    assert deploy.archive_main(str(root)) == 1               # nothing deployed under this root
    line = json.loads((root / "archive.log").read_text().splitlines()[-1])
    assert line["ok"] is False and "nothing deployed" in line["error"]
    shown = deploy.archive_status(root)
    assert shown["last"]["error"] == line["error"] and shown["last_ok_at"] == good["finished_at"]
    assert shown["overdue"] is False
    stale = {"ok": True, "finished_at": "2026-11-01T03:30:00-08:00"}
    (root / "archive.json").write_text(json.dumps({"last": line, "last_ok": stale}))
    assert deploy.archive_status(root)["overdue"] is True


def test_a_deploy_never_reloads_the_nightly_archive_while_it_copies(root: Path, monkeypatch) -> None:
    monkeypatch.setattr(deploy, "_launchd", lambda label: {"loaded": True, "pid": 4242})

    def no(*_):
        raise AssertionError("bootout or bootstrap while the copy runs")

    monkeypatch.setattr(deploy, "_bootout", no)
    monkeypatch.setattr(deploy, "_bootstrap", no)
    deploy.install_archive(root)
    assert not deploy.archive_plist_path(root).exists(), "the new plist waits for the next deploy"
