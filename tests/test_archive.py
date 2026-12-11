"""archive: copy sessions to a directory destination, verify by hash, keep realms apart; *(w11)* `--due` copies what
changed since its last verified copy, and nothing else."""
import json
import os
import shutil
import threading
from argparse import Namespace

import pytest

from familiar import archive
from familiar.archive import archive_main, split_dest

pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync not installed")

DAY = "2026-11-14"


def session(home, realm, sid, day=DAY, stopped=True, reason=None):
    d = home / realm / "sessions" / day / sid
    d.mkdir(parents=True)
    meta = {"session_id": sid, "realm": realm, "canon": "private",
            "stopped_at": f"{day}T12:00:00-08:00" if stopped else None}
    (d / "session.json").write_text(json.dumps(meta))
    (d / "audio.pcm").write_bytes(b"\x01\x02" * 1000)
    stop = {"type": "event", "kind": "stopped", **({"reason": reason} if reason else {})}
    (d / "events.jsonl").write_text(json.dumps(stop) + "\n" if stopped else "")
    return d


def archive_root(path):
    """A destination root as it is made once, by hand: the folder and its marker."""
    path.mkdir(parents=True)
    (path / archive.MARKER).write_text(archive.MARKER_TEXT)
    return path


def run(monkeypatch, home, dest, **kw):
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv("FAMILIAR_ARCHIVE_DEST", str(dest))
    monkeypatch.delenv("FAMILIAR_ARCHIVE_SUDO", raising=False)
    return archive_main(Namespace(**{"day": DAY, "verify": True, "due": False, "until": None, **kw}))


def due(monkeypatch, home, dest, capsys, until=DAY):
    code = run(monkeypatch, home, dest, day=None, due=True, until=until)
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_archive_copies_and_verifies(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    session(home, "company", "b")
    session(home, "personal", "other-day", day="2026-11-13")
    assert run(monkeypatch, home, dest) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out == {"day": DAY, "sessions": 2, "folders": 0, "files": 6, "verified": True}
    assert (dest / "personal" / "sessions" / DAY / "a" / "audio.pcm").exists()
    assert (dest / "company" / "sessions" / DAY / "b" / "audio.pcm").exists()
    assert not (dest / "personal" / "sessions" / "2026-11-13").exists()
    assert not list((home / "archive").glob("clone-*")), "the clones are removed after the copy"


def test_verify_catches_a_corrupted_copy(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    real = archive.copy

    def copy_then_corrupt(*args):
        real(*args)
        (dest / "personal" / "sessions" / DAY / "a" / "audio.pcm").write_bytes(b"\x09\x09" * 1000)

    monkeypatch.setattr(archive, "copy", copy_then_corrupt)
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"], out["failed"]) == (1, 0, 1)
    assert not json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)], "nothing recorded"
    monkeypatch.setattr(archive, "copy", real)
    assert due(monkeypatch, home, dest, capsys)[:1] == (0,), "the next night copies it again, whole"


def test_a_root_without_its_marker_is_never_written(tmp_path, monkeypatch, capsys):
    """The dangerous case: the mountpoint's parent is there, the sealed folder is not (or is, unmarked)."""
    home, dest = tmp_path / "home", tmp_path / "private" / "familiar"
    dest.parent.mkdir()
    session(home, "personal", "a")
    assert run(monkeypatch, home, dest) == 1
    assert archive.MARKER in capsys.readouterr().err
    assert run(monkeypatch, home, dest, day=None, due=True, until=DAY) == 1
    assert archive.MARKER in capsys.readouterr().err
    assert not dest.exists()
    dest.mkdir()
    assert run(monkeypatch, home, dest, day=None, due=True, until=DAY) == 1
    assert list(dest.iterdir()) == [], "an unmarked folder gets nothing"


def test_a_missing_home_is_a_failure_not_an_empty_night(tmp_path, monkeypatch, capsys):
    dest = archive_root(tmp_path / "dest")
    assert run(monkeypatch, tmp_path / "nowhere", dest, day=None, due=True, until=DAY) == 1
    assert "does not exist" in capsys.readouterr().err
    assert not (tmp_path / "nowhere").exists()


def test_no_destination_is_a_failure(tmp_path, monkeypatch):
    monkeypatch.delenv("FAMILIAR_ARCHIVE_DEST", raising=False)
    assert archive_main(Namespace(day=DAY, verify=False)) == 1


def test_split_dest():
    assert split_dest("backup:/srv/archive/familiar") == ("backup", "/srv/archive/familiar")
    assert split_dest("archive@backup:/srv/archive/familiar/") == ("archive@backup", "/srv/archive/familiar")
    assert split_dest("/tmp/x") == (None, "/tmp/x")
    for bad in ("./x", "-oProxyCommand=x:/p", "backup:relative", "backup:/a b", "backup:/a;rm"):
        with pytest.raises(archive.ArchiveError):
            split_dest(bad)


def test_due_copies_each_session_until_it_stops_changing(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "old", day="2026-11-12")
    session(home, "company", "done")
    still = session(home, "personal", "still-open", stopped=False)
    session(home, "personal", "today", day="2026-11-15")

    size = sum(f.stat().st_size for f in home.rglob("*") if f.is_file() and "2026-11-15" not in str(f))
    code, out = due(monkeypatch, home, dest, capsys)
    assert code == 0
    assert out == {"until": DAY, "found": 3, "copied": 3, "failed": 0, "settled": 0, "open": 1, "files": 9,
                   "bytes": size, "days": ["2026-11-12", DAY],
                   "folders": {"found": 0, "copied": 0, "failed": 0, "settled": 0}}
    assert not (dest / "personal" / "sessions" / "2026-11-15").exists(), "a day not yet ended waits"

    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"], out["settled"]) == (0, 0, 3), "nothing changed, nothing copied"

    # The open session goes on and ends: copied again, whole, and then settled.
    with open(still / "audio.pcm", "ab") as f:
        f.write(b"\x03\x04" * 500)
    meta = json.loads((still / "session.json").read_text())
    (still / "session.json").write_text(json.dumps({**meta, "stopped_at": f"{DAY}T23:00:00-08:00"}))
    (still / "events.jsonl").write_text(json.dumps({"type": "event", "kind": "stopped"}) + "\n")
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"], out["settled"], out["open"]) == (0, 1, 2, 0)
    copy = dest / "personal" / "sessions" / DAY / "still-open"
    for name in ("audio.pcm", "session.json", "events.jsonl"):
        assert (copy / name).read_bytes() == (still / name).read_bytes()
    state = json.loads((home / "archive" / "state.json").read_text())
    assert state["dests"][str(dest)][f"personal/sessions/{DAY}/still-open"]["ended"] is True

    code, out = due(monkeypatch, home, dest, capsys, until="2026-11-15")
    assert (code, out["copied"], out["settled"]) == (0, 1, 3), "the next night copies the next day"


def test_a_session_the_server_stopped_for_want_of_its_producer_is_still_open(tmp_path):
    from familiar.server import GRACE_REASON
    assert archive.GRACE_REASON == GRACE_REASON
    assert archive.ended(session(tmp_path, "personal", "a"))
    assert not archive.ended(session(tmp_path, "personal", "b", reason=GRACE_REASON))
    assert not archive.ended(session(tmp_path, "personal", "c", stopped=False))


def test_one_run_at_a_time(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    held, release = threading.Event(), threading.Event()

    def holder():
        with archive.locked(home):
            held.set()
            release.wait(10)

    t = threading.Thread(target=holder)
    t.start()
    try:
        held.wait(10)
        assert run(monkeypatch, home, dest) == 1
        assert "another archive run" in capsys.readouterr().err
    finally:
        release.set()
        t.join()
    assert run(monkeypatch, home, dest) == 0


def test_a_write_during_the_copy_is_copied_the_next_night(tmp_path, monkeypatch, capsys):
    """The fingerprint is taken before the clone, so a write between the two is never taken for settled."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    d = session(home, "personal", "a", stopped=False)
    real = archive.clone

    def write_then_clone(h, sessions, into):
        with open(d / "audio.pcm", "ab") as f:
            f.write(b"\x05\x06" * 10)
        return real(h, sessions, into)

    monkeypatch.setattr(archive, "clone", write_then_clone)
    assert due(monkeypatch, home, dest, capsys)[1]["copied"] == 1
    monkeypatch.setattr(archive, "clone", real)
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"]) == (0, 1), "the session changed after its fingerprint: copied again"
    assert due(monkeypatch, home, dest, capsys)[1]["copied"] == 0


def test_a_session_copied_again_repairs_a_same_size_same_time_file(tmp_path, monkeypatch, capsys):
    """rsync's quick check would skip a file of the same length rewritten within the second; a session copied again
    is sent whole, so the next night repairs it instead of failing forever."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    d = session(home, "personal", "a")
    assert due(monkeypatch, home, dest, capsys)[0] == 0
    target = dest / "personal" / "sessions" / DAY / "a" / "audio.pcm"
    st = target.stat()
    target.write_bytes(b"\x09\x09" * 1000)
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
    (d / "cards.jsonl").write_text("{}\n")                      # the session changes: due again
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"], out["failed"]) == (0, 1, 0)
    assert target.read_bytes() == (d / "audio.pcm").read_bytes()


def test_a_file_mid_rename_is_left_out(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    d = session(home, "personal", "a")
    fp = archive.fingerprint(d)
    (d / "session.json.tmp").write_text("{}")
    assert archive.fingerprint(d) == fp
    assert due(monkeypatch, home, dest, capsys)[0] == 0
    assert not (dest / "personal" / "sessions" / DAY / "a" / "session.json.tmp").exists()


def day_file(home, realm, day, name, text):
    d = home / realm / "days" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text)
    return d / name


def test_day_folders_go_too_and_again_when_they_change(tmp_path, monkeypatch, capsys):
    """*(w14)* `<realm>/days/<day>/` (kept afterglows, and the rest a day keeps) is copied beside the sessions,
    verified, kept apart by realm, and copied again whenever a file in it changes, even days after the day ended."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    kept = day_file(home, "personal", DAY, "kept.jsonl", '{"id": "c1", "kept": true}\n')
    day_file(home, "company", DAY, "people-met.json", "[]\n")
    day_file(home, "personal", "2026-11-12", "my-day.md", "an older day\n")
    day_file(home, "personal", "2026-11-15", "kept.jsonl", "today's, not yet ended\n")
    day_file(home, "personal", DAY, "kept.jsonl.tmp", "mid-rename")
    (home / "personal" / "days" / "2026-11-13").mkdir()                       # an empty day folder: nothing to copy

    assert run(monkeypatch, home, dest) == 0                                  # --day
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out == {"day": DAY, "sessions": 1, "folders": 2, "files": 5, "verified": True}
    assert (dest / "personal" / "days" / DAY / "kept.jsonl").read_bytes() == kept.read_bytes()
    assert (dest / "company" / "days" / DAY / "people-met.json").exists()
    assert not (dest / "personal" / "days" / DAY / "kept.jsonl.tmp").exists()

    code, out = due(monkeypatch, home, dest, capsys)
    assert code == 0 and out["folders"] == {"found": 3, "copied": 1, "failed": 0, "settled": 2}   # --day kept
    assert (dest / "personal" / "days" / "2026-11-12" / "my-day.md").exists()
    assert not (dest / "personal" / "days" / "2026-11-15").exists(), "a day not yet ended waits"
    code, out = due(monkeypatch, home, dest, capsys)
    assert out["folders"] == {"found": 3, "copied": 0, "failed": 0, "settled": 3}, "nothing changed"

    with open(kept, "a") as f:                                                # liked again, after the day ended
        f.write('{"id": "c1", "kept": false}\n')
    code, out = due(monkeypatch, home, dest, capsys, until="2026-11-15")
    assert code == 0 and out["folders"] == {"found": 4, "copied": 2, "failed": 0, "settled": 2}
    assert out["copied"] == 0 and out["days"] == [DAY, "2026-11-15"]
    assert (dest / "personal" / "days" / DAY / "kept.jsonl").read_bytes() == kept.read_bytes()
    state = json.loads((home / "archive" / "state.json").read_text())
    assert state["dests"][str(dest)][f"personal/days/{DAY}"]["ended"] is True


def test_attended_records_go_whole_and_again_when_one_changes(tmp_path, monkeypatch, capsys):
    """*(w14)* `personal/attended/` (W14 Talks' records, kept flags included) is archived whole beside the sessions and
    copied again when a record changes, whatever its day."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    record = home / "personal" / "attended" / "2026-12-04-1300-stage-1.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"id": "2026-12-04-1300-stage-1", "kept": False}) + "\n")
    code, out = due(monkeypatch, home, dest, capsys)
    assert code == 0 and out["folders"] == {"found": 1, "copied": 1, "failed": 0, "settled": 0} and out["days"] == []
    record.write_text(json.dumps({"id": "2026-12-04-1300-stage-1", "kept": True}) + "\n")   # kept, days later
    code, out = due(monkeypatch, home, dest, capsys, until="2026-11-20")
    assert code == 0 and out["folders"]["copied"] == 1
    assert (dest / "personal" / "attended" / record.name).read_bytes() == record.read_bytes()
    code, out = due(monkeypatch, home, dest, capsys, until="2026-11-20")
    assert out["folders"] == {"found": 1, "copied": 0, "failed": 0, "settled": 1}


def test_a_day_folder_alone_is_archived(tmp_path, monkeypatch, capsys):
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    day_file(home, "personal", DAY, "kept.jsonl", "{}\n")
    assert run(monkeypatch, home, dest) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out == {"day": DAY, "sessions": 0, "folders": 1, "files": 1, "verified": True}


def test_the_rest_of_a_realm_goes_too(tmp_path, monkeypatch, capsys):
    """*(w14)* Everything a realm keeps beside its sessions is archived: each other top-level folder whole (a Morning
    Star, the digests, the pages, the energy scale) and the realm's own files (my-day.json), verified; a change to one
    copies that one again, alone."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    made = {}
    for rel, text in (("personal/morning-star/2026-11-14.json", '{"star": 1}\n'), ("personal/my-day.json", "{}\n"),
                      ("personal/digests/2026-11-14.md", "# the day\n"), ("personal/pages/p1/page.json", "{}\n"),
                      ("company/energy/scale.jsonl", "{}\n"), ("company/digests/2026-11-14.md", "# work\n")):
        made[rel] = home / rel
        made[rel].parent.mkdir(parents=True, exist_ok=True)
        made[rel].write_text(text)
    code, out = due(monkeypatch, home, dest, capsys)
    assert code == 0 and (out["copied"], out["folders"]) == (1, {"found": 6, "copied": 6, "failed": 0, "settled": 0})
    for rel, f in made.items():
        assert (dest / rel).read_bytes() == f.read_bytes(), rel
    assert out["days"] == [DAY]                                               # the session's; a whole folder has none
    made["personal/my-day.json"].write_text('{"changed": true}\n')
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["copied"], out["folders"]) == (0, 0, {"found": 6, "copied": 1, "failed": 0, "settled": 5})
    assert (dest / "personal" / "my-day.json").read_text() == '{"changed": true}\n'
    state = json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
    assert state["personal"]["files"] == 1 and "archive" not in {k.split("/")[0] for k in state}


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a mode-000 file")
def test_one_unreadable_file_fails_its_folder_not_the_night(tmp_path, monkeypatch, capsys):
    """*(w14)* A file the archive cannot read fails the folder it is in, never the night: the session beside it is
    copied and recorded, the folder is tried again the next night, and the night exits 1 so it is seen."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    locked = day_file(home, "personal", DAY, "kept.jsonl", "{}\n")
    day_file(home, "personal", DAY, "other.json", "{}\n")
    locked.chmod(0)
    try:
        code, out = due(monkeypatch, home, dest, capsys)
        assert (code, out["copied"], out["failed"]) == (1, 1, 0)
        assert out["folders"] == {"found": 1, "copied": 0, "failed": 1, "settled": 0}
        assert (dest / "personal" / "sessions" / DAY / "a" / "audio.pcm").exists()
        state = json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
        assert f"personal/sessions/{DAY}/a" in state and f"personal/days/{DAY}" not in state
    finally:
        locked.chmod(0o600)
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["folders"]["copied"]) == (0, 1), "readable again: copied the next night"


def files_on(dest):
    return sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file() and p.name != archive.MARKER)


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists and enters a folder whatever its mode")
@pytest.mark.parametrize("closed, mode", [("pages/p2", 0o000), ("pages/p2", 0o600), ("pages", 0o000)],
                         ids=["inner-cannot-list", "inner-cannot-enter", "unit-cannot-list"])
def test_a_folder_that_cannot_be_listed_fails_its_unit_not_the_night(tmp_path, monkeypatch, capsys, closed, mode):
    """*(w14)* A folder in a unit that the archive cannot list (mode 000) or enter (0600: its names, not their files)
    fails that unit as an unreadable file does: the night copies and records every other unit, names the folder, exits
    1, and tries the unit again the next night. Never the night failed, never the unit recorded short of its files."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    for rel in ("pages/p1/page.json", "pages/p2/page.json", "morning-star/2026-11-14.json"):
        (home / "personal" / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / "personal" / rel).write_text("{}\n")
    folder = home / "personal" / closed
    folder.chmod(mode)
    try:
        code = run(monkeypatch, home, dest, day=None, due=True, until=DAY)
        captured = capsys.readouterr()
        out = json.loads(captured.out.strip().splitlines()[-1])
        assert (code, out["copied"], out["failed"]) == (1, 1, 0)
        assert out["folders"] == {"found": 2, "copied": 1, "failed": 1, "settled": 0}
        assert f"cannot list personal/{closed}" in captured.err
        state = json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
        assert sorted(state) == ["personal/morning-star", f"personal/sessions/{DAY}/a"]
    finally:
        folder.chmod(0o700)
    code, out = due(monkeypatch, home, dest, capsys)
    assert (code, out["folders"]["copied"]) == (0, 1), "listable again: copied the next night"
    assert (dest / "personal" / "pages" / "p2" / "page.json").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a mode-000 file")
def test_an_unreadable_file_removed_before_the_count_fails_only_its_unit(tmp_path, monkeypatch, capsys):
    """*(w14)* A file that could not be read and is gone by the time the night counts its problems (its writer
    replaced it) still fails its own unit, and only that one."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    gone = home / "personal" / "pages" / "p1" / "page.json"
    gone.parent.mkdir(parents=True)
    gone.write_text("{}\n")
    (gone.parent / "other.json").write_text("{}\n")
    gone.chmod(0)
    real = archive.clone

    def clone_then_remove(h, units, into):
        problems = real(h, units, into)
        gone.unlink()
        return problems

    monkeypatch.setattr(archive, "clone", clone_then_remove)
    try:
        code, out = due(monkeypatch, home, dest, capsys)
    finally:
        if gone.exists():
            gone.chmod(0o600)
    assert (code, out["copied"], out["folders"]["failed"]) == (1, 1, 1)
    state = json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
    assert sorted(state) == [f"personal/sessions/{DAY}/a"]


def test_a_symlink_is_never_followed(tmp_path, monkeypatch, capsys):
    """*(w14)* Only files inside FAMILIAR_HOME are copied: a symlink in a unit, to a file or a folder, out of the home
    or in it, is left out, and so is a unit reached through one."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("not the home's\n")
    page = home / "personal" / "pages" / "p1" / "page.json"
    page.parent.mkdir(parents=True)
    page.write_text("{}\n")
    for rel, target in (("pages/p1/secret.txt", outside / "secret.txt"), ("pages/p1/outside", outside),
                        ("pages/p1/alias.json", page), ("link.json", outside / "secret.txt"), ("linked", outside),
                        (f"days/{DAY}", outside)):
        (home / "personal" / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / "personal" / rel).symlink_to(target)
    code, out = due(monkeypatch, home, dest, capsys)
    assert code == 0 and out["folders"] == {"found": 1, "copied": 1, "failed": 0, "settled": 0}
    assert files_on(dest) == ["personal/pages/p1/page.json"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists and enters a folder whatever its mode")
@pytest.mark.parametrize("closed, mode", [("personal", 0o000), ("personal", 0o600), ("personal/sessions", 0o000),
                                          (f"personal/sessions/{DAY}", 0o600), (f"personal/sessions/{DAY}/a", 0o000),
                                          (f"personal/sessions/{DAY}/a", 0o600), ("personal/days", 0o000)])
def test_a_folder_the_units_are_found_in_that_cannot_be_listed_fails_alone(tmp_path, monkeypatch, capsys, closed, mode):
    """*(w14)* A folder the units are found in (a realm, its `sessions/` or `days/`, a day of sessions, a session's own)
    that cannot be listed or entered is taken for a unit of its own: it fails, named, each night until it can be
    listed, and is never recorded nor taken for settled; every other unit is copied, verified and recorded."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    session(home, "company", "b")
    for realm in ("personal", "company"):
        day_file(home, realm, DAY, "kept.jsonl", "{}\n")
        (home / realm / "my-day.json").write_text("{}\n")
    (home / "personal" / "morning-star").mkdir()
    (home / "personal" / "morning-star" / "x.json").write_text("{}\n")
    units = ["company", f"company/days/{DAY}", f"company/sessions/{DAY}/b", "personal", f"personal/days/{DAY}",
             "personal/morning-star", f"personal/sessions/{DAY}/a"]
    folder = home / closed

    def night():
        code = run(monkeypatch, home, dest, day=None, due=True, until=DAY)
        captured = capsys.readouterr()
        out = json.loads(captured.out.strip().splitlines()[-1])
        state = json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
        return code, out, captured.err, sorted(state)

    folder.chmod(mode)
    try:
        code, out, err, state = night()
        assert code == 1 and f"verify: cannot list {closed}:" in err
        assert out["failed"] + out["folders"]["failed"] == 1, "one folder, named once"
        assert state == [u for u in units if u != closed and not u.startswith(closed + "/")]
    finally:
        folder.chmod(0o700)
    code, out, err, state = night()
    assert (code, state) == (0, units), "listable again: everything copied and recorded, the folder itself never"
    folder.chmod(mode)
    try:
        code, out, err, state = night()
        assert code == 1 and f"verify: cannot list {closed}:" in err, "closed again: never taken for settled"
    finally:
        folder.chmod(0o700)


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists a folder whatever its mode")
def test_a_folder_closed_when_the_night_looks_is_not_recorded_even_if_open_by_the_copy(tmp_path, monkeypatch, capsys):
    """*(w14)* A unit is recorded only when the night's look at it listed every folder, so a folder closed then and
    open by the time of the copy never leaves a record that a later closing would match."""
    home, dest = tmp_path / "home", archive_root(tmp_path / "dest")
    session(home, "personal", "a")
    folder = home / "personal" / "sessions"
    real = archive.clone

    def open_then_clone(h, units, into):
        folder.chmod(0o700)
        return real(h, units, into)

    folder.chmod(0)
    try:
        monkeypatch.setattr(archive, "clone", open_then_clone)
        due(monkeypatch, home, dest, capsys)
        assert "personal/sessions" not in json.loads((home / "archive" / "state.json").read_text())["dests"][str(dest)]
        monkeypatch.setattr(archive, "clone", real)
        folder.chmod(0)
        code = run(monkeypatch, home, dest, day=None, due=True, until=DAY)
        assert code == 1 and "verify: cannot list personal/sessions:" in capsys.readouterr().err
    finally:
        folder.chmod(0o700)
