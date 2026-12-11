"""S8b The day's sessions copied to Vela every night *(w11)*: the nightly archive that `scripts/deploy` installs copies
every session up to the day just ended to FAMILIAR_ARCHIVE_DEST, verified by hash, copies a session again once it has
changed (one still open at that hour), records each run where `--status` shows it, and goes with `--stop`.

Runs on Atlas:
`FAMILIAR_ARCHIVE_DEST=archive@backup.example.org:/srv/familiar-archive/familiar-check FAMILIAR_ARCHIVE_SUDO=1
checks/on_atlas.sh s8b_nightly.py`. A scratch root under ~/swarm/familiar-s8b, a free port, fake STT and listener and a
scratch FAMILIAR_HOME; never ~/familiar or port 8795. The destination must name a `familiar-check` folder; the check
copies into a folder of its own below it, `s8b-<stamp>` with its `.familiar-archive` marker, and removes it after.
The agent's job is started as launchd starts it at 03:30 (`launchctl kickstart`), so it runs with launchd's
environment and no ssh agent. Asserts:
1. Deployed: `--status` shows `archive` installed and loaded at 03:30 with the deploy's destination and no run yet.
2. Three sessions: one ended two days ago, one still open yesterday (no `stopped_at`), one today. A night: the run is
   good, copied 2 (1 open), and the two are on the destination byte for byte (re-hashed there); today's is not.
3. The open session grows and ends; a night: 1 copied, 1 settled, 0 open; the copy matches the whole session.
4. A night with nothing new: nothing copied, 2 settled, good.
5. A destination root that is there but has no marker (deploy.json edited; as a sealed dataset's mountpoint is when
   it is not mounted): the run fails, archive.log and `--status` say why, the last good run is kept, and nothing is
   written there.
6. `--stop`: the archive's agent is unloaded and its plist gone.
The standing server's listener on 8795 is the same process before and after.
"""
import datetime as dt
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from d1_deploy import STANDING_PORT, atlas, cleanup, deploy, free_port, git, standing, status
from lib import REPO, fail, on_atlas, passed

NIGHT_TIMEOUT = 300


def as_root(cmd: str) -> str:
    return f"sudo -n sh -c {shlex.quote(cmd)}" if os.environ.get("FAMILIAR_ARCHIVE_SUDO") == "1" else cmd


def on_dest(host: str, cmd: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, as_root(cmd)], input=data, capture_output=True,
                          timeout=180, check=False)


def scratch_repo(tmp: Path) -> tuple[Path, str]:
    src = tmp / "src"
    shutil.copytree(REPO, src, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".ruff_cache", ".swarm",
                                                             "build", "DerivedData", "*.noindex"))
    git(src, "init", "-q", "-b", "main")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "s8b: the working tree")
    return src, git(src, "rev-parse", "HEAD")


def make_session(home: Path, day: dt.date, sid: str, ended: bool) -> Path:
    d = home / "personal" / "sessions" / day.isoformat() / sid
    d.mkdir(parents=True)
    start = dt.datetime.combine(day, dt.time(10)).astimezone()
    (d / "session.json").write_text(json.dumps({
        "session_id": sid, "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "phone",
        "sample_rate": 16000, "started_at": start.isoformat(),
        "stopped_at": (start + dt.timedelta(hours=1)).isoformat() if ended else None}))
    (d / "audio.pcm").write_bytes(os.urandom(64 * 1024))
    (d / "transcript.jsonl").write_text(json.dumps({"type": "transcript", "id": "t-0", "text": "a fixture line",
                                                    "final": True}) + "\n")
    (d / "events.jsonl").write_text(json.dumps({"type": "event", "kind": "stopped"}) + "\n" if ended else "")
    return d


def main() -> None:
    if not on_atlas():
        fail("run on Atlas, where the agent runs: checks/on_atlas.sh s8b_nightly.py")
    base = os.environ.get("FAMILIAR_ARCHIVE_DEST", "")
    host, _, base_root = base.partition(":")
    if not host or not base_root.startswith("/") or "familiar-check" not in base_root:
        fail(f"set FAMILIAR_ARCHIVE_DEST to host:/path of a `familiar-check` folder (and FAMILIAR_ARCHIVE_SUDO=1 for "
             f"a folder only root may enter), not {base!r}")
    stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    dest_root = f"{base_root.rstrip('/')}/s8b-{stamp}"
    dest = f"{host}:{dest_root}"
    before = standing()
    home_dir = atlas("echo $HOME").stdout.strip()
    root = f"{home_dir}/swarm/familiar-s8b/run-{stamp}"
    if not home_dir or not root.startswith(f"{home_dir}/swarm/familiar-s8b/run-"):
        fail(f"harness: refusing root {root!r}")
    port = free_port()
    env = {**os.environ, "FAMILIAR_HOME": f"{root}/home", "FAMILIAR_STT": "fake", "FAMILIAR_LISTENER": "fake",
           "FAMILIAR_ARCHIVE_DEST": dest}
    tmp = Path(tempfile.mkdtemp(prefix="familiar-s8b-"))
    made = False

    def night(step: str) -> dict:
        """Start the agent's job now, as launchd does at 03:30, and return the run it records."""
        prev = json.loads(Path(root, "archive.json").read_text()).get("last") if Path(root, "archive.json").exists() \
            else None
        cp = atlas(f"launchctl kickstart gui/$(id -u)/{label}")
        if cp.returncode != 0:
            fail(f"{step}: launchctl kickstart {label} failed: {cp.stderr.strip()}")
        deadline = time.monotonic() + NIGHT_TIMEOUT
        while time.monotonic() < deadline:
            try:
                last = json.loads(Path(root, "archive.json").read_text()).get("last")
            except (OSError, ValueError):
                last = None
            if last and last != prev:
                return last
            time.sleep(0.5)
        out = atlas(f"tail -5 {root}/archive.out").stdout
        fail(f"{step}: no run recorded in {NIGHT_TIMEOUT} s | archive.out: {out}")
        raise AssertionError

    def on_vela(sessions: list[Path], home: Path, step: str) -> int:
        """Every file of `sessions` re-hashed on the destination, as root when asked; returns how many."""
        local = {str(f.relative_to(home)): hashlib.sha256(f.read_bytes()).hexdigest()
                 for d in sessions for f in sorted(d.rglob("*")) if f.is_file()}
        cp = on_dest(host, f"cd {shlex.quote(dest_root)} && xargs -0 sha256sum", "\0".join(local).encode())
        theirs = {}
        for line in cp.stdout.decode().splitlines():
            digest, _, name = line.partition("  ")
            theirs[name.strip()] = digest.strip()
        for rel, digest in local.items():
            if theirs.get(rel) != digest:
                fail(f"{step}: the copy of {rel} does not match (local {digest[:12]}, destination "
                     f"{theirs.get(rel, 'missing')[:12]}) {cp.stderr.decode()[-200:]}")
        return len(local)

    def absent(rel: str) -> bool:
        return on_dest(host, f"test -e {shlex.quote(dest_root + '/' + rel)} && echo there || echo absent") \
            .stdout.decode().strip() == "absent"

    try:
        cp = on_dest(host, f"mkdir -m 700 {shlex.quote(dest_root)} {shlex.quote(dest_root + '/unmarked')} && "
                           f"echo 'exec rsync \"$@\"' > {shlex.quote(dest_root + '/.familiar-archive')}")
        if cp.returncode != 0:
            fail(f"harness: cannot make {dest_root} on {host}: {cp.stderr.decode().strip()[-300:]}")
        made = True
        src, sha = scratch_repo(tmp)

        cp = deploy(src, env, "--ref", sha, "--root", root, "--port", str(port))                     # 1
        if cp.returncode != 0:
            fail(f"1: the deploy exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-400:]}")
        shown = status(src, env, root).get("archive") or {}
        label = shown.get("label", "")
        if not (shown.get("installed") and shown.get("loaded") and shown.get("at") == "03:30"
                and shown.get("dest") == dest and shown.get("last") is None and label):
            fail(f"1: `--status` does not show the nightly archive installed, loaded, at 03:30 to {dest}: {shown}")
        plist = json.loads(atlas(f"plutil -convert json -o - {shown['plist']}").stdout or "{}")
        if plist.get("RunAtLoad") or plist.get("StartCalendarInterval") != {"Hour": 3, "Minute": 30} \
                or plist.get("ProgramArguments", [])[-2:] != ["--archive", root]:
            fail(f"1: the agent is not a 03:30 run of keeper.py --archive: {plist}")

        home = Path(root, "home")                                                                    # 2
        today = dt.date.today()
        done = make_session(home, today - dt.timedelta(days=2), "s8b-ended", ended=True)
        still = make_session(home, today - dt.timedelta(days=1), "s8b-open", ended=False)
        make_session(home, today, "s8b-today", ended=True)
        run = night("2")
        result = run.get("result") or {}
        if not run.get("ok") or (result.get("copied"), result.get("open"), result.get("failed")) != (2, 1, 0):
            fail(f"2: the first night did not copy the ended and the open session: {run}")
        n = on_vela([done, still], home, "2")
        if not absent(f"personal/sessions/{today.isoformat()}"):
            fail("2: today's session was copied before its day ended")

        with open(still / "audio.pcm", "ab") as f:                                                   # 3
            f.write(os.urandom(32 * 1024))
        meta = json.loads((still / "session.json").read_text())
        (still / "session.json").write_text(json.dumps({**meta, "stopped_at": dt.datetime.now().astimezone()
                                                        .isoformat()}))
        (still / "events.jsonl").write_text(json.dumps({"type": "event", "kind": "stopped"}) + "\n")
        run = night("3")
        result = run.get("result") or {}
        if not run.get("ok") or (result.get("copied"), result.get("settled"), result.get("open")) != (1, 1, 0):
            fail(f"3: the session that grew and ended was not copied again, alone: {run}")
        on_vela([still], home, "3")

        run = night("4")                                                                             # 4
        result = run.get("result") or {}
        if not run.get("ok") or (result.get("copied"), result.get("settled")) != (0, 2):
            fail(f"4: a night with nothing new copied something or failed: {run}")
        good_at = run["finished_at"]

        deploy_json = Path(root, "deploy.json")                                                      # 5
        meta = json.loads(deploy_json.read_text())
        meta["env"]["FAMILIAR_ARCHIVE_DEST"] = f"{dest}/unmarked"
        deploy_json.write_text(json.dumps(meta) + "\n")
        run = night("5")
        logged = json.loads(Path(root, "archive.log").read_text().splitlines()[-1])
        shown = status(src, env, root).get("archive") or {}
        if run.get("ok") or ".familiar-archive" not in str(run.get("error")) or logged != run \
                or shown.get("last") != run or shown.get("last_ok_at") != good_at:
            fail(f"5: an unmarked destination root was not a logged, shown failure with the good run kept: {shown}")
        if not absent("unmarked/personal"):
            fail("5: the run wrote into the unmarked destination root")

        cp = deploy(src, env, "--root", root, "--stop")                                              # 6
        if cp.returncode != 0:
            fail(f"6: `--stop` exited {cp.returncode}: {(cp.stderr or cp.stdout).strip()[-300:]}")
        shown = status(src, env, root).get("archive") or {}
        if shown.get("loaded") or shown.get("installed"):
            fail(f"6: `--stop` left the nightly archive's agent: {shown}")
        if standing() != before:
            fail(f"the standing server on {STANDING_PORT} changed: {before} became {standing()}")
    finally:
        cleanup(root)
        shutil.rmtree(tmp, ignore_errors=True)
        if made and "/familiar-check/s8b-" in dest_root:
            on_dest(host, f"rm -rf {shlex.quote(dest_root)}")
    passed(f"the nightly archive: installed at 03:30 by the deploy; run as launchd runs it, it copied an ended and an "
           f"open session ({n} files re-hashed on {host}) and left today's; the open one, grown and ended, was copied "
           f"again alone and matched; a quiet night copied nothing; an unmarked root failed, logged and shown, the "
           f"good run kept; --stop removed it; port {STANDING_PORT} untouched")


if __name__ == "__main__":
    main()
