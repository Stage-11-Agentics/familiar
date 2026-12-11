"""S8: the day, kept. `familiar digest --day` writes the day's digest with its four sections from the day's
sessions; `familiar archive --day --verify` copies the sessions to FAMILIAR_ARCHIVE_DEST (`host:/path`, a
backup host's folder), and this check re-hashes every copied file on the remote itself. *(w11)* With
FAMILIAR_ARCHIVE_SUDO=1 (for a folder only root may enter) the remote hashing and cleanup run as root too, and the
destination's root must already hold its `.familiar-archive` marker (`familiar archive` never makes either). For
example: `archive@backup.example.org:/srv/familiar-archive/familiar-check`.
"""
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import check_env, fail, familiar, fixture, passed, read_jsonl, sha, spend_guard, spend_record, temp_home

DAY = "2026-11-14"
SECTIONS = ["## What was said", "## People met", "## Questions worth chasing", "## Follow-ups"]


def make_session(home: Path, ref: Path, sid: str, hour: int) -> Path:
    base = dt.datetime.fromisoformat(f"{DAY}T{hour:02d}:00:00").astimezone()
    turns = json.loads(ref.read_text())["turns"]
    d = home / "personal" / "sessions" / DAY / sid
    d.mkdir(parents=True)
    end = base + dt.timedelta(seconds=turns[-1]["end"] if turns else 1)
    (d / "session.json").write_text(json.dumps({
        "session_id": sid, "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
        "sample_rate": 16000, "started_at": base.isoformat(), "stopped_at": end.isoformat(),
        "spend": {"usd": 0.0, "usd_per_hour": 0.0, "requests": 0}}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, t in enumerate(turns):
            f.write(json.dumps({"type": "transcript", "id": f"t-{i}", "text": t["text"], "audio_start": t["start"],
                                "audio_end": t["end"], "final": True,
                                "emitted_at": (base + dt.timedelta(seconds=t["end"])).isoformat()}) + "\n")
    for name in ("cards.jsonl", "events.jsonl", "requests.jsonl"):
        (d / name).write_text("")
    (d / "audio.pcm").write_bytes(bytes(2 * 16000))
    return d


def check_digest(home: Path) -> None:
    path = home / "personal" / "digests" / f"{DAY}.md"
    if not path.exists():
        fail(f"no digest at {path}")
    text = path.read_text()
    positions = [text.find(s) for s in SECTIONS]
    if -1 in positions:
        fail(f"digest lacks {[s for s, p in zip(SECTIONS, positions, strict=True) if p == -1]}")
    if positions != sorted(positions):
        fail("digest sections are out of order")
    for i, s in enumerate(SECTIONS):
        body = text[positions[i] + len(s): positions[i + 1] if i + 1 < len(SECTIONS) else len(text)]
        if not body.strip():
            fail(f"digest section {s!r} is empty")


def as_root(cmd: str) -> str:
    return f"sudo -n sh -c {shlex.quote(cmd)}" if os.environ.get("FAMILIAR_ARCHIVE_SUDO") == "1" else cmd


def verify_remote(dest: str, sessions: list[Path], home: Path) -> int:
    host, _, root = dest.partition(":")
    if not host or not root:
        fail(f"FAMILIAR_ARCHIVE_DEST must be host:/path, got {dest!r}")
    local = {}
    for d in sessions:
        for f in sorted(p for p in d.iterdir() if p.is_file()):
            local[str(f.relative_to(home))] = sha(f.read_bytes())
    files = " ".join(f"'{rel}'" for rel in local)
    cmd = (f"cd '{root}' && if command -v shasum >/dev/null; then shasum -a 256 {files}; "
           f"else sha256sum {files}; fi")
    cp = subprocess.run(["ssh", "-o", "BatchMode=yes", host, as_root(cmd)], capture_output=True, text=True,
                        timeout=120)
    if cp.returncode != 0:
        fail(f"remote hash failed ({cp.returncode}): {cp.stderr[-400:]}")
    remote = {}
    for line in cp.stdout.splitlines():
        digest, _, name = line.partition("  ")
        remote[name.strip()] = digest.strip()
    for rel, digest in local.items():
        if remote.get(rel) != digest:
            fail(f"remote copy of {rel} does not match (local {digest[:12]}, remote {remote.get(rel, 'missing')[:12]})")
    # Remove the test copies only from a destination named for checks, so a misconfigured dest pointing at the
    # real archive is never deleted from.
    if "familiar-check" in root:
        dirs = " ".join(f"'{d.relative_to(home)}'" for d in sessions)
        subprocess.run(["ssh", "-o", "BatchMode=yes", host, as_root(f"cd '{root}' && rm -rf {dirs}")], timeout=60)
    return len(local)


def main() -> None:
    with temp_home() as home:
        sessions = [make_session(home, fixture("conversation.ref.json"), f"{DAY}T10-00-00-check-conversation", 10),
                    make_session(home, fixture("talk-2min.ref.json"), f"{DAY}T14-00-00-check-talk", 14)]
        spend_guard()
        env = check_env(home, real_canon=True)
        try:
            cp = familiar(["digest", "--day", DAY], env, timeout=300)
            if cp.returncode != 0:
                fail(f"digest exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
            check_digest(home)
        finally:
            for rq in home.rglob("requests.jsonl"):
                if read_jsonl(rq):
                    spend_record("s8", rq.parent)
        if "--digest-only" in sys.argv:
            passed("S8 digest written from the day's sessions with its four sections")

        dest = os.environ.get("FAMILIAR_ARCHIVE_DEST")
        if not dest:
            fail("set FAMILIAR_ARCHIVE_DEST (Wave 2 infra): host:/path of the session archive, e.g. on Vela")
        env["FAMILIAR_ARCHIVE_DEST"] = dest
        cp = familiar(["archive", "--day", DAY, "--verify"], env, timeout=300)
        if cp.returncode != 0:
            fail(f"archive exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
        n = verify_remote(dest, sessions, home)
    passed(f"S8 digest with four sections; {n} session files archived and verified by hash")


if __name__ == "__main__":
    main()
