"""W14 Archive days: the nightly archive copies everything a realm keeps beside its sessions to Vela with them: each
day's own folder, `<realm>/days/<day>/` (the afterglows kept, and every other file a day keeps), every other top-level
folder whole (the talks attended with their kept flags, Morning Stars, digests, ...), and the realm's own files
(`my-day.json`); verified by sha256, and copied again when a file there changes after its day ended.

Runs on Atlas, as S8b does: `FAMILIAR_ARCHIVE_DEST=archive@backup.example.org:/srv/familiar-archive/familiar-check
FAMILIAR_ARCHIVE_SUDO=1 checks/on_atlas.sh w14_archive_days.py`. A scratch FAMILIAR_HOME of synthetic files; the
destination must name a `familiar-check` folder, and the check copies into a folder of its own below it,
`days-<stamp>` with its `.familiar-archive` marker, and removes it after. Each night is the nightly job's own command,
`familiar archive --due --until <yesterday>` (S8b proves the launchd agent that runs it). Asserts:
1. A night: a session, three day folders up to yesterday (two days ago in both realms, yesterday's in personal), the
   attended records, a Morning Star, a digest and `my-day.json` are copied and verified; today's day folder waits.
   Every file is re-hashed on the destination and matches.
2. A line added to two days ago's kept.jsonl (an afterglow liked after its day ended) and an attended talk kept: the
   next night copies those two folders again, alone; the destination's copies match.
3. A night with nothing new: nothing copied, every folder settled.
"""
import datetime as dt
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import fail, familiar, last_json, on_atlas, passed, temp_home


def as_root(cmd: str) -> str:
    return f"sudo -n sh -c {shlex.quote(cmd)}" if os.environ.get("FAMILIAR_ARCHIVE_SUDO") == "1" else cmd


def on_dest(host: str, cmd: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, as_root(cmd)], input=data, capture_output=True,
                          timeout=180, check=False)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def main() -> None:
    if not on_atlas():
        fail("run on Atlas, where the nightly archive runs: checks/on_atlas.sh w14_archive_days.py")
    base = os.environ.get("FAMILIAR_ARCHIVE_DEST", "")
    host, _, base_root = base.partition(":")
    if not host or not base_root.startswith("/") or "familiar-check" not in base_root:
        fail(f"set FAMILIAR_ARCHIVE_DEST to host:/path of a `familiar-check` folder (and FAMILIAR_ARCHIVE_SUDO=1 for "
             f"a folder only root may enter), not {base!r}")
    stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    dest_root = f"{base_root.rstrip('/')}/days-{stamp}"
    today = dt.date.today()
    yesterday, before = (today - dt.timedelta(days=1)).isoformat(), (today - dt.timedelta(days=2)).isoformat()

    def night(step: str) -> dict:
        cp = familiar(["archive", "--due", "--until", yesterday], env, timeout=600)
        if cp.returncode != 0:
            fail(f"{step}: `familiar archive --due` exited {cp.returncode}: {cp.stderr.strip()[-400:]}")
        return last_json(cp.stdout)

    def on_vela(home: Path, folders: list[Path], step: str) -> int:
        """Every file of `folders` re-hashed on the destination, as root when asked; returns how many."""
        local = {str(f.relative_to(home)): hashlib.sha256(f.read_bytes()).hexdigest()
                 for d in folders for f in ([d] if d.is_file() else sorted(d.rglob("*"))) if f.is_file()}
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

    made = False
    with temp_home("familiar-w14-archive-days-") as tmp:
        home = tmp / "home"
        env = {**os.environ, "FAMILIAR_HOME": str(home), "FAMILIAR_ARCHIVE_DEST": f"{host}:{dest_root}"}
        session = home / "personal" / "sessions" / before / "s1"
        write(session / "session.json", json.dumps({"session_id": "s1", "realm": "personal", "canon": "private",
                                                    "stopped_at": f"{before}T11:00:00-08:00"}))
        (session / "audio.pcm").write_bytes(os.urandom(32 * 1024))
        write(session / "events.jsonl", json.dumps({"type": "event", "kind": "stopped"}) + "\n")
        kept = write(home / "personal" / "days" / before / "kept.jsonl",
                     json.dumps({"id": "c1", "session_id": "s1", "kept": True, "glow": "a fixture glow"}) + "\n")
        write(home / "personal" / "days" / before / "night" / "morning-star.md", "a fixture morning\n")
        write(home / "company" / "days" / before / "people-met.json", "[]\n")
        write(home / "personal" / "days" / yesterday / "my-day.json", json.dumps({"day": yesterday}) + "\n")
        write(home / "personal" / "days" / today.isoformat() / "kept.jsonl", "today's, not yet ended\n")
        talk = write(home / "personal" / "attended" / f"{before}-1300-stage-1.json",
                     json.dumps({"id": f"{before}-1300-stage-1", "title": "a fixture talk", "kept": False}) + "\n")
        star = write(home / "personal" / "morning-star" / f"{yesterday}.json", json.dumps({"day": yesterday}) + "\n")
        digest = write(home / "personal" / "digests" / f"{before}.md", "# a fixture digest\n")
        my_day = write(home / "personal" / "my-day.json", json.dumps({"day": yesterday}) + "\n")
        folders = [home / "personal" / "days" / before, home / "company" / "days" / before,
                   home / "personal" / "days" / yesterday, talk.parent, star.parent, digest.parent, my_day]
        try:
            cp = on_dest(host, f"mkdir -m 700 {shlex.quote(dest_root)} && "
                               f"echo 'exec rsync \"$@\"' > {shlex.quote(dest_root + '/.familiar-archive')}")
            if cp.returncode != 0:
                fail(f"harness: cannot make {dest_root} on {host}: {cp.stderr.decode().strip()[-300:]}")
            made = True

            out = night("1")                                                                          # 1
            if (out.get("copied"), out.get("folders")) != (1, {"found": 7, "copied": 7, "failed": 0, "settled": 0}):
                fail(f"1: a night copied {out}; want the session, three day folders, the attended records, the Morning "
                     f"Stars, the digests and the realm's own files")
            n = on_vela(home, [session, *folders], "1")
            if not absent(f"personal/days/{today.isoformat()}"):
                fail("1: today's day folder was copied before its day ended")

            with open(kept, "a") as f:                                                                # 2
                f.write(json.dumps({"id": "c2", "session_id": "s1", "kept": True, "glow": "liked later"}) + "\n")
            talk.write_text(json.dumps({"id": f"{before}-1300-stage-1", "title": "a fixture talk", "kept": True})
                            + "\n")
            out = night("2")
            if (out.get("copied"), out.get("settled"), out.get("folders")) != (
                    0, 1, {"found": 7, "copied": 2, "failed": 0, "settled": 5}):
                fail(f"2: the folders changed after their day were not copied again, alone: {out}")
            on_vela(home, [kept.parent, talk.parent], "2")

            out = night("3")                                                                          # 3
            if (out.get("copied"), out.get("folders")) != (0, {"found": 7, "copied": 0, "failed": 0, "settled": 7}):
                fail(f"3: a night with nothing new copied something: {out}")
        finally:
            if made and "/familiar-check/days-" in dest_root:
                on_dest(host, f"rm -rf {shlex.quote(dest_root)}")
    passed(f"the nightly archive copies everything beside the sessions: three day folders, the attended records, a "
           f"Morning Star, a digest, my-day.json and a session up to yesterday copied to {host} and re-hashed there "
           f"({n} files, all matching), today's left; a "
           f"kept.jsonl grown and a talk kept after their day were copied again alone and matched; a quiet night "
           f"copied nothing")


if __name__ == "__main__":
    main()
