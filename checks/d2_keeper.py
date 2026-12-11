"""D2 The server keeps itself up *(w6)*: the keeper `scripts/deploy` installs brings the server back after a crash, a
kill or a login, within a minute and with no human, and never fights a deploy.

Runs on Atlas (`checks/on_atlas.sh d2_keeper.py`), on a scratch root under ~/swarm/familiar-d2 and a free port, with
FAMILIAR_STT and FAMILIAR_LISTENER `fake` set on the deploy, so every restart must carry them; never ~/familiar or port
8795. The working tree is committed as A; B marks the panel; S is A whose server waits 5 s before it starts (so a
restart of S is still running when a deploy arrives); E is A plus a file (a new app to sync); D is A whose server
exits at start. Asserts, in order:
1. A deployed: serving, its keeper installed, alive, current, `serving`, and its agent not persistent (a scratch root).
2. SIGKILL of the server: a new server serving A within 60 s, started by the keeper (one more `restarted` in
   keeper.log), with `--stt fake` and at priority 31 (not a background tier).
3. SIGTERM of the server (a clean exit, which `KeepAlive: SuccessfulExit false` would leave down): back again.
4. S deployed; its server killed; once the keeper has begun restarting it, a deploy of B: the deploy says it waits for
   the keeper, the keeper's restart finishes first, and then one server serves B.
5. A deploy of E with the running server killed while the deploy holds the root (during E's sync): one server serves
   E, and the keeper began no restart.
6. D: the deploy exits non-zero, its rollback serves E again, and the keeper began no restart.
7. Login: the agent booted out, the server still running after it (it outlives its keeper); the server then killed and
   nothing serving for 10 s; `launchctl bootstrap` of the agent's plist (what login does) serves E
   again within 60 s.
8. `--stop`: the agent is gone, no process names the root, no listener, and still none 10 s later.
The standing server's listener on 8795 is the same process before, during and after.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from d1_deploy import (
    STANDING_PORT,
    alive,
    atlas,
    cleanup,
    deploy,
    free_port,
    git,
    listener,
    serving,
    standing,
    status,
    strays,
)
from lib import REPO, fail, on_atlas, passed

BACK_WITHIN = 60
QUIET = 10
SLOW_START = 5
MARK = "<!-- d2: ref B -->\n"


def scratch_repo(tmp: Path) -> tuple[Path, dict[str, str]]:
    """A, B, S, E and D (above), each a commit on its own from A."""
    src = tmp / "src"
    shutil.copytree(REPO, src, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".ruff_cache", ".swarm",
                                                             "build", "DerivedData", "*.noindex"))
    git(src, "init", "-q", "-b", "main")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "d2: the working tree")
    shas = {"A": git(src, "rev-parse", "HEAD")}
    main_py = src / "familiar" / "__main__.py"
    original = main_py.read_text()
    variants = {
        "B": (src / "familiar" / "panel" / "index.html", None),
        "S": (main_py, f"import time\ntime.sleep({SLOW_START})\n" + original),
        "E": (src / "d2-mark.txt", "d2: a new app to sync\n"),
        "D": (main_py, 'raise SystemExit("d2: this ref cannot serve")\n'),
    }
    for name, (path, text) in variants.items():
        git(src, "checkout", "-q", shas["A"])
        path.write_text(path.read_text() + MARK if text is None else text)
        git(src, "add", "-A")
        git(src, "commit", "-q", "-m", f"d2: {name}")
        shas[name] = git(src, "rev-parse", "HEAD")
    git(src, "checkout", "-q", "main")
    return src, shas


def main() -> None:
    if not on_atlas():
        fail("run on Atlas, where the deploy sees FAMILIAR_STT: checks/on_atlas.sh d2_keeper.py")
    before = standing()
    home = atlas("echo $HOME").stdout.strip()
    root = f"{home}/swarm/familiar-d2/run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    if not home or not root.startswith(f"{home}/swarm/familiar-d2/run-"):
        fail(f"harness: refusing root {root!r}")
    port = free_port()
    env = {**os.environ, "FAMILIAR_HOME": f"{root}/home", "FAMILIAR_STT": "fake", "FAMILIAR_LISTENER": "fake"}
    tmp = Path(tempfile.mkdtemp(prefix="familiar-d2-"))
    took: dict[str, float] = {}

    def unchanged(step: str) -> None:
        if standing() != before:
            fail(f"{step}: the standing server on {STANDING_PORT} changed: {before} became {standing()}")

    def server_pid() -> int | None:
        text = atlas(f"cat {root}/server.pid 2>/dev/null").stdout.strip()
        return int(text) if text.isdigit() else None

    def events(name: str) -> int:
        """How many times keeper.log records `name`."""
        out = atlas(f"grep -c '\"event\": \"{name}\"' {root}/keeper.log").stdout.strip()
        return int(out) if out.isdigit() else 0

    def deployed(ref: str, name: str) -> subprocess.CompletedProcess:
        cp = deploy(src, env, "--ref", ref, "--root", root, "--port", str(port))
        if cp.returncode != 0:
            fail(f"deploying {name} ({ref}) exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
        return cp

    def serves(name: str) -> tuple[int, int]:
        return serving(src, env, root, port, name, shas[name], shas[name])

    def back(step: str, old: int, t0: float, name: str) -> tuple[int, int]:
        """A server other than `old` serves `name` within BACK_WITHIN of t0."""
        while time.monotonic() - t0 < BACK_WITHIN:
            new = server_pid()
            if new is not None and new != old and alive(new) and listener(port) == new:
                break
            time.sleep(0.5)
        else:
            fail(f"{step}: no server was back on {port} within {BACK_WITHIN} s | keeper.log: "
                 f"{atlas(f'tail -5 {root}/keeper.log').stdout}")
        took[step] = time.monotonic() - t0
        return serves(name)

    def kill(sig: str) -> tuple[int, float]:
        pid = server_pid()
        if pid is None:
            fail(f"harness: no server.pid to kill -{sig}")
        t0 = time.monotonic()
        atlas(f"kill -{sig} {pid}")
        return pid, t0

    def kept_up(step: str, sig: str, name: str) -> None:
        restarts = events("restarted")
        pid, t0 = kill(sig)
        server = back(step, pid, t0, name)[1]
        if events("restarted") != restarts + 1:
            fail(f"{step}: the server came back, but not by the keeper (restarted events {restarts} → "
                 f"{events('restarted')})")
        cmd = atlas(f"ps -o pri=,command= -p {server}").stdout.strip()
        if "--stt fake" not in cmd or not cmd.startswith("31 "):
            fail(f"{step}: the restarted server lost the deploy's settings or runs below priority 31: {cmd[:300]}")

    def keeper_settles() -> dict:
        """The keeper's status once it has looked after the deploy's lock was released."""
        deadline = time.monotonic() + QUIET
        while (keeper := status(src, env, root)["keeper"]).get("state") != "serving" and time.monotonic() < deadline:
            time.sleep(0.5)
        return keeper

    try:
        src, shas = scratch_repo(tmp)
        t_all = time.monotonic()

        deployed(shas["A"], "A")                                                                     # 1
        serves("A")
        keeper = keeper_settles()
        if keeper.get("persistent") or keeper.get("state") != "serving":
            fail(f"1: a scratch root's keeper must not persist and must be serving: {keeper}")
        unchanged("after A")

        kept_up("SIGKILL", "KILL", "A")                                                             # 2
        kept_up("SIGTERM", "TERM", "A")                                                             # 3
        unchanged("after the kills")

        deployed(shas["S"], "S")                                                                     # 4
        serves("S")
        keeper_settles()
        restarting, restarted = events("restarting"), events("restarted")
        kill("KILL")
        deadline = time.monotonic() + QUIET
        while events("restarting") == restarting and time.monotonic() < deadline:
            time.sleep(0.05)
        if events("restarting") == restarting:
            fail(f"4: the keeper did not begin restarting S within {QUIET} s of the kill")
        cp = deployed(shas["B"], "B")
        if "waiting for the keeper" not in cp.stderr or events("restarted") != restarted + 1:
            fail(f"4: the deploy of B did not wait for the keeper's restart of S to finish: {cp.stderr.strip()[-300:]}")
        serves("B")
        unchanged("after B")

        keeper_settles()                                                                             # 5
        restarting = events("restarting")
        old = server_pid()
        run = subprocess.Popen([str(src / "scripts" / "deploy"), "--ref", shas["E"], "--root", root, "--port",
                                str(port)], cwd=src, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True)
        deadline = time.monotonic() + 30
        while '"deploy"' not in atlas(f"cat {root}/.deploy.lock/owner.json 2>/dev/null").stdout:
            if time.monotonic() > deadline or run.poll() is not None:
                fail("5: the deploy of E never held the root's lock")
            time.sleep(0.05)
        if not os.path.isdir(f"{root}/app-{shas['B'][:12]}") or os.path.exists(f"{root}/app-{shas['E'][:12]}/.synced"):
            fail("harness: 5 needs B serving and E not yet synced when the server is killed")
        atlas(f"kill -KILL {old}")
        _, err = run.communicate(timeout=300)
        if run.returncode != 0:
            fail(f"5: the deploy of E with the server killed under it exited {run.returncode}: {err.strip()[-400:]}")
        serves("E")
        if events("restarting") != restarting:
            fail("5: the keeper began a restart while a deploy held the root")

        restarting = events("restarting")                                                            # 6
        cp = deploy(src, env, "--ref", shas["D"], "--root", root, "--port", str(port))
        if cp.returncode == 0:
            fail("6: deploying D (a server that exits at start) exited 0")
        serves("E")
        if events("restarting") != restarting:
            fail("6: the keeper began a restart during a failed deploy and its rollback")
        unchanged("after D")

        keeper = keeper_settles()                                                                    # 7
        server = server_pid()
        atlas(f"launchctl bootout gui/$(id -u)/{keeper['label']}")
        deadline = time.monotonic() + 15
        while alive(keeper["pid"]) and time.monotonic() < deadline:
            time.sleep(0.2)
        if alive(keeper["pid"]) or atlas(f"launchctl print gui/$(id -u)/{keeper['label']}").returncode == 0:
            fail(f"7: the keeper {keeper['label']} (pid {keeper['pid']}) is still there after bootout")
        if server is None or not alive(server) or listener(port) != server:
            fail(f"7: the server {server} did not outlive its keeper's bootout")
        pid, _ = kill("KILL")
        time.sleep(QUIET)
        if listener(port) is not None or alive(pid):
            fail(f"7: with the keeper unloaded, something still serves {port} (pid {listener(port)})")
        t0 = time.monotonic()
        cp = atlas(f"launchctl bootstrap gui/$(id -u) {keeper['plist']}")
        if cp.returncode != 0:
            fail(f"7: launchctl bootstrap {keeper['plist']} failed: {cp.stderr.strip()}")
        back("login", pid, t0, "E")

        cp = deploy(src, env, "--root", root, "--stop")                                              # 8
        if cp.returncode != 0:
            fail(f"8: `--stop` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-300:]}")
        time.sleep(QUIET)
        left = strays(root)
        if left or listener(port) is not None:
            fail(f"8: {QUIET} s after `--stop` processes {left} or a listener on {port} remain")
        keeper = status(src, env, root)["keeper"]
        if keeper.get("loaded") or keeper.get("installed"):
            fail(f"8: `--stop` left the keeper's agent: {keeper}")
        unchanged("after --stop")
        total = time.monotonic() - t_all
    finally:
        cleanup(root)
        shutil.rmtree(tmp, ignore_errors=True)
    passed(f"the keeper ({total:.0f} s): back after SIGKILL in {took['SIGKILL']:.1f} s and after SIGTERM in "
           f"{took['SIGTERM']:.1f} s with the deploy's settings at priority 31; a deploy waited for its restart and "
           f"left one server; it began no restart while a deploy held the root, synced, or rolled back; the server "
           f"outlived the agent's bootout, and after the agent was loaded again (as at login) it was back in "
           f"{took['login']:.1f} s; --stop removed it and nothing came back; port {STANDING_PORT} untouched")


if __name__ == "__main__":
    main()
