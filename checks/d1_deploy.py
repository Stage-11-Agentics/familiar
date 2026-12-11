"""D1 One-command deploy: `scripts/deploy [--ref REF] [--root DIR] [--port N] [--status | --stop]` puts a ref on Atlas
and serves it, replaces it, refuses a broken one without harm, reports it and stops it, touching nothing else.

Runs from Hyperion or on Atlas. The working tree is committed into a scratch repository (ref A), then B (A with a
mark in the panel) and C (B with a broken pyproject.toml); `scripts/deploy` from that repository deploys them to a
scratch root under ~/swarm on Atlas on a free port, with a scratch FAMILIAR_HOME, never ~/familiar or port 8795.
Asserts after A and after B: exit 0; `<root>/current` points at `app-<sha>`, synced; `<root>/serve.sh` exists;
`serve.pid` and `server.pid` name live processes and the port's listener is `server.pid`, *(Captain 3:20 PM)* on
127.0.0.1 and Atlas's tailnet address alone, every other address of Atlas's refusing; GET / over the tailnet's TLS
returns that ref's panel byte for byte; /ws answers a `watch`; `--status` prints one JSON object (ref, sha, pid,
port, url, started_at, healthy) and *(w6)* a `keeper` that is installed, alive and running this deploy's digest, its
agent outside ~/Library/LaunchAgents for a scratch root. B replaces A (A's processes gone) while A's keeper runs, and
leaves one server. C and a ref that does not exist exit non-zero and leave B up and unchanged. `--stop` leaves no
process (the keeper included) and no listener, and `--status` then reports unhealthy. The standing server's listener
on 8795 is the same process before, during and after.
"""
import asyncio
import json
import os
import random
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import REPO, fail, on_atlas, parse_local, passed

HOST = "atlas.example.ts.net"
STANDING_PORT = 8795
DEPLOY_TIMEOUT = 200
MARK = "<!-- d1: ref B -->\n"


def atlas(cmd: str, timeout: float = 60) -> subprocess.CompletedProcess:
    full = f"export PATH=$HOME/.local/bin:/opt/homebrew/bin:$PATH; {cmd}"
    argv = ["bash", "-c", full] if on_atlas() else ["ssh", "-o", "BatchMode=yes", "atlas", full]
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


def listener(port: int) -> int | None:
    out = atlas(f"lsof -nP -t -iTCP:{port} -sTCP:LISTEN").stdout.split()
    return int(out[0]) if out else None


def alive(pid: int) -> bool:
    return atlas(f"kill -0 {pid}").returncode == 0


def only_tailnet_and_loopback(name: str, port: int) -> None:
    """(Captain 3:20 PM) The server listens on 127.0.0.1 and Atlas's tailnet address alone: every other address of
    Atlas's (the local network) refuses a connection, and the tailnet name serves (GET / and /ws, below)."""
    ts = atlas("(command -v tailscale >/dev/null && tailscale ip -4 || /usr/local/bin/tailscale ip -4) | head -n 1"
               ).stdout.strip()
    bound = {line[1:] for line in atlas(f"lsof -nP -a -p $(lsof -nP -t -iTCP:{port} -sTCP:LISTEN | head -n 1) "
                                        f"-iTCP:{port} -sTCP:LISTEN -Fn").stdout.split() if line.startswith("n")}
    if not ts.startswith("100.") or bound != {f"127.0.0.1:{port}", f"{ts}:{port}"}:
        fail(f"{name}: the server listens on {sorted(bound)}, not 127.0.0.1 and the tailnet address {ts!r} alone")
    others = [a for a in atlas("ifconfig | awk '/inet / {print $2}'").stdout.split()
              if a != ts and not a.startswith("127.")]
    if not others:
        fail(f"{name}: Atlas shows no address besides loopback and the tailnet: nothing to prove refused")
    for address in others:
        if atlas(f"nc -z -G 3 {address} {port}").returncode == 0:
            fail(f"{name}: Atlas's address {address} (the local network) reached the server on port {port}")
    say_once(f"listening on 127.0.0.1 and {ts} only; refused on {', '.join(others)}")
    # A LAN host routing to the tailnet address through Atlas cannot be
    # played from Atlas itself: Tailscale drops a packet sourced from the LAN address at utun. The server's refusal of
    # any client off loopback and the tailnet is proven by tests/test_bind.py, which the gate runs on Atlas.


SAID: set[str] = set()


def say_once(text: str) -> None:
    if text not in SAID:
        SAID.add(text)
        print(f"  {text}", flush=True)


def free_port() -> int:
    for _ in range(50):
        port = random.randint(21000, 29999)
        if port != STANDING_PORT and listener(port) is None:
            return port
    fail("no free port found on Atlas")
    raise AssertionError


def git(repo: Path, *args: str) -> str:
    cp = subprocess.run(["git", "-c", "user.name=d1 check", "-c", "user.email=d1@check.invalid", *args], cwd=repo,
                        capture_output=True, text=True, check=False)
    if cp.returncode != 0:
        fail(f"harness: git {' '.join(args)}: {cp.stderr.strip()[-300:]}")
    return cp.stdout.strip()


def scratch_repo(tmp: Path) -> tuple[Path, dict[str, str]]:
    """The working tree as commit A; B marks the panel; C breaks pyproject.toml."""
    src = tmp / "src"
    shutil.copytree(REPO, src, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".ruff_cache", ".swarm",
                                                             "build", "DerivedData"))
    git(src, "init", "-q", "-b", "main")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "d1: the working tree")
    shas = {"A": git(src, "rev-parse", "HEAD")}
    panel = src / "familiar" / "panel" / "index.html"
    panel.write_text(panel.read_text() + MARK)
    git(src, "commit", "-q", "-am", "d1: B marks the panel")
    shas["B"] = git(src, "rev-parse", "HEAD")
    (src / "pyproject.toml").write_text("[project\nthis is not toml\n")
    git(src, "commit", "-q", "-am", "d1: C cannot be synced")
    shas["C"] = git(src, "rev-parse", "HEAD")
    return src, shas


def deploy(src: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([str(src / "scripts" / "deploy"), *args], cwd=src, env=env, capture_output=True,
                              text=True, timeout=DEPLOY_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        fail(f"`scripts/deploy {' '.join(args)}` did not finish in {DEPLOY_TIMEOUT} s")
        raise AssertionError from None


def status(src: Path, env: dict, root: str) -> dict:
    cp = deploy(src, env, "--root", root, "--status")
    try:
        out = json.loads(cp.stdout)
    except ValueError:
        fail(f"`scripts/deploy --status` printed no single JSON object: {cp.stdout.strip()[-300:]!r}")
        raise AssertionError from None
    missing = {"ref", "sha", "pid", "port", "url", "started_at", "healthy"} - set(out)
    if missing:
        fail(f"`--status` lacks {sorted(missing)}: {out}")
    return out


def https_get(port: int) -> bytes:
    cp = subprocess.run(["curl", "-sS", "--fail", "--max-time", "15", f"https://{HOST}:{port}/"], capture_output=True,
                        check=False)
    if cp.returncode != 0:
        fail(f"GET https://{HOST}:{port}/ failed: {cp.stderr.decode(errors='replace').strip()[-200:]}")
    return cp.stdout


async def watch(port: int) -> dict:
    import aiohttp
    import certifi
    ctx = ssl.create_default_context(cafile=certifi.where())
    async with aiohttp.ClientSession() as http:
        async with http.ws_connect(f"wss://{HOST}:{port}/ws", ssl=ctx, heartbeat=20) as ws:
            await ws.send_str(json.dumps({"type": "watch", "session_id": "d1-no-such-session"}))
            msg = await ws.receive(timeout=10)
            return json.loads(msg.data) if msg.type == aiohttp.WSMsgType.TEXT else {"type": str(msg.type)}


def serving(src: Path, env: dict, root: str, port: int, name: str, sha: str, ref: str) -> tuple[int, int]:
    """Ref `name` is deployed and serving; returns (serve.pid, server.pid)."""
    target = atlas(f"readlink {root}/current").stdout.strip().rstrip("/").split("/")[-1]
    if not target.startswith("app-") or len(target) < 11 or not sha.startswith(target[4:]):
        fail(f"{name}: {root}/current points at {target!r}, not app-<sha of {name}>")
    if atlas(f"test -x {root}/serve.sh && test -d {root}/current/.venv").returncode != 0:
        fail(f"{name}: {root}/serve.sh is missing or not executable, or the app was not synced (no .venv)")
    pids = []
    for f in ("serve.pid", "server.pid"):
        text = atlas(f"cat {root}/{f}").stdout.strip()
        if not text.isdigit() or not alive(int(text)):
            fail(f"{name}: {root}/{f} does not name a live process ({text!r})")
        pids.append(int(text))
    if listener(port) != pids[1]:
        fail(f"{name}: the listener on port {port} is pid {listener(port)}, not server.pid {pids[1]}")
    only_tailnet_and_loopback(name, port)
    panel = subprocess.run(["git", "show", f"{sha}:familiar/panel/index.html"], cwd=src, capture_output=True,
                           check=True).stdout
    if https_get(port) != panel:
        fail(f"{name}: GET / does not serve {name}'s panel")
    answer = asyncio.run(watch(port))
    if answer.get("type") != "error" or answer.get("code") != "unknown_session":
        fail(f"{name}: /ws did not answer a `watch` (got {answer})")
    st = status(src, env, root)
    want = {"ref": ref, "sha": sha, "pid": pids[1], "port": port, "healthy": True}
    got = {k: st.get(k) for k in want}
    if got != want or str(st.get("url")).rstrip("/") != f"https://{HOST}:{port}":
        fail(f"{name}: `--status` says {st}, expected {want} and url https://{HOST}:{port}/")
    parse_local(st["started_at"], "status started_at")
    keeper = st.get("keeper") or {}
    if not (keeper.get("installed") and keeper.get("alive") and keeper.get("current")) or keeper.get("persistent"):
        fail(f"{name}: the keeper is not installed, alive and current, or a scratch root's agent persists: {keeper}")
    if servers(root) != set(pids):
        fail(f"{name}: the servers under {root} are {sorted(servers(root))}, not serve.pid and server.pid {pids}")
    return pids[0], pids[1]


def servers(root: str) -> set[int]:
    """Every `familiar serve` process (the uv wrapper and the server) whose command line names the root."""
    return {pid for pid, cmd in processes(root) if "familiar serve" in cmd}


def processes(root: str) -> list[tuple[int, str]]:
    out = []
    for line in atlas("ps -axo pid=,command=").stdout.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if f"{root}/" in cmd and pid.isdigit():
            out.append((int(pid), cmd))
    return out


def strays(root: str) -> list[int]:
    """Every process whose command line names the scratch root (the root is unique to this run)."""
    return [pid for pid, _ in processes(root)]


def standing() -> tuple[int | None, str]:
    pid = listener(STANDING_PORT)
    return pid, (atlas(f"ps -o lstart= -p {pid}").stdout.strip() if pid else "")


def main() -> None:
    if not (REPO / "scripts" / "deploy").exists():
        fail("scripts/deploy is missing")
    before = standing()
    home = atlas("echo $HOME").stdout.strip()
    root = f"{home}/swarm/familiar-d1/run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    if not home or not root.startswith(f"{home}/swarm/familiar-d1/run-"):
        fail(f"harness: refusing root {root!r}")
    port = free_port()
    env = {**os.environ, "FAMILIAR_HOME": f"{root}/home"}
    tmp = Path(tempfile.mkdtemp(prefix="familiar-d1-"))

    def unchanged(step: str) -> None:
        if standing() != before:
            fail(f"{step}: the standing server on {STANDING_PORT} changed: {before} became {standing()}")

    def deployed(ref: str, name: str) -> None:
        cp = deploy(src, env, "--ref", ref, "--root", root, "--port", str(port))
        if cp.returncode != 0:
            fail(f"deploying {name} ({ref}) exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")

    try:
        src, shas = scratch_repo(tmp)
        git(src, "branch", "d1-b", shas["B"])
        t0 = time.monotonic()
        deployed(shas["A"], "A")
        a = serving(src, env, root, port, "A", shas["A"], shas["A"])
        unchanged("after A")
        deployed("d1-b", "B")
        b = serving(src, env, root, port, "B", shas["B"], "d1-b")
        if any(alive(pid) for pid in a) or set(a) & set(b):
            fail(f"B did not replace A: A's processes {a} are still running")
        unchanged("after B")
        for name, ref in (("C (unsyncable)", shas["C"]), ("a ref that does not exist", "d1-no-such-ref")):
            cp = deploy(src, env, "--ref", ref, "--root", root, "--port", str(port))
            if cp.returncode == 0:
                fail(f"deploying {name} exited 0")
            if serving(src, env, root, port, "B", shas["B"], "d1-b") != b:
                fail(f"deploying {name} replaced the running B")
            unchanged(f"after {name}")
        cp = deploy(src, env, "--root", root, "--stop")
        if cp.returncode != 0:
            fail(f"`--stop` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-300:]}")
        left = [pid for pid in b if alive(pid)] + strays(root)
        if left or listener(port) is not None:
            fail(f"`--stop` left processes {left} or a listener on {port} (pid {listener(port)})")
        if status(src, env, root).get("healthy") is not False:
            fail("`--status` after `--stop` does not report healthy false")
        unchanged("after --stop")
        took = time.monotonic() - t0
    finally:
        cleanup(root)
        shutil.rmtree(tmp, ignore_errors=True)
    passed(f"one-command deploy ({took:.0f} s): A deployed and serving; B replaced it; an unsyncable ref and a missing "
           f"ref left B up; --status reports it; --stop left no process or listener; port {STANDING_PORT} untouched")


def cleanup(root: str) -> None:
    """Whatever the deploy left under the scratch root: its keeper's agent (first, so nothing restarts what is
    stopped next), its processes (only those whose command names the root) and the root itself."""
    for plist in ("keeper.plist", "archive.plist"):                # (w11) the nightly archive's agent too
        atlas(f"L=$(plutil -extract Label raw {root}/{plist} 2>/dev/null) && launchctl bootout gui/$(id -u)/$L; true")
    pids = set(strays(root))
    for f in ("server.pid", "serve.pid"):
        pid = atlas(f"cat {root}/{f} 2>/dev/null").stdout.strip()
        if pid.isdigit() and root in atlas(f"ps -o command= -p {pid}; lsof -a -p {pid} -d cwd -Fn").stdout:
            pids.add(int(pid))
    for pid in pids:
        atlas(f"kill {pid}; sleep 1; kill -0 {pid} 2>/dev/null && kill -9 {pid}; true")
    atlas(f"/bin/rm -rf {root}")


if __name__ == "__main__":
    main()
