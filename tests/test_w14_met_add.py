"""(w14) `familiar met add`: someone Atin met, recorded by hand or by an agent, in the same met ledger."""
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest

from familiar import cli
from familiar import clock as fclock
from familiar import ledger as L
from familiar import people as fpeople
from familiar import promises as P

CLOCK = "2026-12-04T15:41:00-08:00"
PEOPLE = {"people": [
    {"slug": "mira", "name": "Mira", "one_line": "Writes about tide clocks."},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies shared memory."},
    {"slug": "zoe-angstrom", "name": "Zoë Ångström", "kind": "attendee"},
    {"slug": "halvard-ystad", "name": "Halvard Ystad (Hal)", "kind": "attendee"},
    {"slug": "pia-1", "name": "Pia Novak", "kind": "attendee"},
    {"slug": "pia-2", "name": "Pia Novak", "kind": "attendee"},
    {"slug": "agent-field-claude", "name": "Field Claude", "kind": "agent"},
]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "people.json"
    path.write_text(json.dumps(PEOPLE))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_CLOCK", CLOCK)
    monkeypatch.setenv("HOME", str(tmp_path / "user"))          # no serve.sh default people file under it
    monkeypatch.setattr(P, "DEPLOY_ROOT", tmp_path / "no-deploy")  # no deploy.json beside this checkout
    return tmp_path / "home"


def add(capsys, *argv) -> tuple[int, dict | None, str]:
    code = cli.main(["met", "add", *argv])
    out, err = capsys.readouterr()
    return code, (json.loads(out) if out.strip() else None), err


def manual(home) -> list[dict]:
    return [r for path in sorted((home / "personal" / "met").glob("*.jsonl")) for r in L.read_jsonl(path)]


def test_a_name_or_slug_resolves_against_the_whole_people_file(home, capsys):
    for typed, slug, name in [("mara QUILLFEATHER", "mara-quillfeather", "Mara Quillfeather"),
                              ("mira", "mira", "Mira"), ("zoe angstrom", "zoe-angstrom", "Zoë Ångström"),
                              ("Halvard Ystad", "halvard-ystad", "Halvard Ystad (Hal)"),
                              ("Field Claude", "agent-field-claude", "Field Claude"), ("pia-2", "pia-2", "Pia Novak")]:
        code, out, _ = add(capsys, typed)
        assert (code, out["action"], out["slug"], out["file"], out["name"]) == (0, "added", slug, True, name), typed
    assert [r["slug"] for r in manual(home)] == ["mara-quillfeather", "mira", "zoe-angstrom", "halvard-ystad",
                                                "agent-field-claude", "pia-2"]


def test_an_unknown_name_is_minted_and_a_second_add_that_day_updates_it(home, capsys):
    code, out, _ = add(capsys, "Rin  Sato", "--note", "builds kite sensors", "--by", "tracer-bullet", "--at", "3:50 PM")
    when = P.met_time("3:50 PM", fclock.now())
    day = when.date().isoformat()
    assert code == 0 and out == {"ok": True, "action": "added", "slug": "met-rin-sato", "file": False,
                                 "name": "Rin Sato", "day": day,
                                 "path": str(home / "personal" / "met" / f"{day}.jsonl")}
    [row] = manual(home)
    assert {k: v for k, v in row.items() if k != "at"} == {
        "when": when.isoformat(timespec="seconds"), "day": day, "name": "Rin Sato", "slug": "met-rin-sato",
        "file": False, "does": "builds kite sensors", "quote": "", "card_id": None, "held": None, "session_id": None,
        "line_ids": [], "source": "manual", "by": "tracer-bullet", "note": "builds kite sensors"}
    code, out, _ = add(capsys, "rin sato", "--note", "builds kite sensors for storm chasers")
    assert code == 0 and out["action"] == "updated"
    [again] = manual(home)                              # one row: the note new, `by` and `when` kept
    assert (again["note"], again["does"], again["by"], again["when"]) == (
        "builds kite sensors for storm chasers", "builds kite sensors for storm chasers", "tracer-bullet", row["when"])
    assert again["at"] >= row["at"]
    code, out, _ = add(capsys, "Rin Sato", "--at", (when + dt.timedelta(days=1)).isoformat())
    assert code == 0 and out["action"] == "added" and out["day"] != day
    assert [(r["day"], r["by"], r["note"]) for r in manual(home)] == [
        (day, "tracer-bullet", "builds kite sensors for storm chasers"), (out["day"], "manual", "")]


def test_ambiguous_names_and_bad_times_refuse(home, capsys):
    code, out, err = add(capsys, "Pia Novak", "--note", "x")
    assert code == 2 and out is None and "pia-1, pia-2" in err and "give the slug" in err
    for at in ("25:00", "13 PM", "tomorrow", "3:61 PM"):
        code, out, err = add(capsys, "Rin Sato", "--at", at)
        assert code == 2 and out is None and "--at" in err, at
    assert manual(home) == []


def test_met_json_lists_manual_rows_and_the_weekend_cards_them(home, capsys):
    add(capsys, "Rin Sato", "--note", "builds kite sensors", "--by", "tracer-bullet", "--at", "3:50 PM")
    add(capsys, "Mira", "--note", "talked about tide clocks")
    assert cli.main(["met", "--json"]) == 0
    rows = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(r["slug"], r["source"], r["by"], r["note"], r["realm"]) for r in rows] == [   # by `when`: 3:41, 3:50
        ("mira", "manual", "manual", "talked about tide clocks", "personal"),
        ("met-rin-sato", "manual", "tracer-bullet", "builds kite sensors", "personal")]
    assert cli.main(["met"]) == 0 and "(added by tracer-bullet)" in capsys.readouterr().out
    root, people = home / "personal", fpeople.from_env()
    label = L.day_label(P.met_time("3:50 PM", fclock.now()))
    [(entry, heard)] = L.Weekend.load(root, people).named("I saw Rin Sato at lunch.")
    assert (entry.slug, heard, entry.line()) == ("met-rin-sato", "mentioned", f"Met {label}: builds kite sensors.")
    add(capsys, "Rin Sato", "--note", "builds kite sensors for storm chasers")
    [(entry, _)] = L.Weekend.load(root, people).named("Rin Sato again")     # a later load: the note replaced
    assert entry.line() == f"Met {label}: builds kite sensors for storm chasers." and len(entry.notes) == 1


def test_met_add_finds_the_deploys_people_file_or_refuses(home, capsys, monkeypatch, tmp_path):
    monkeypatch.delenv("FAMILIAR_PEOPLE")
    code, out, err = add(capsys, "Zoë Ångström", "--note", "x")
    assert (code, out) == (2, None) and "people file" in err and "--stranger" in err
    code, out, _ = add(capsys, "Rin Sato", "--stranger")
    assert (code, out["slug"], out["file"]) == (0, "met-rin-sato", False)
    root = tmp_path / "deploy"                         # the deploy's own setting, beside its app
    root.mkdir()
    (root / "deploy.json").write_text(json.dumps({"env": {"FAMILIAR_PEOPLE": str(tmp_path / "people.json")}}))
    monkeypatch.setattr(P, "DEPLOY_ROOT", root)
    code, out, _ = add(capsys, "Zoë Ångström", "--note", "x")
    assert (code, out["slug"], out["file"]) == (0, "zoe-angstrom", True)
    (root / "deploy.json").write_text(json.dumps({"env": {}}))   # serve.sh's default, under $HOME
    fixture = tmp_path / "user" / "familiar-fixtures" / "people"
    fixture.mkdir(parents=True)
    (fixture / "people.json").write_text(json.dumps(PEOPLE))
    code, out, _ = add(capsys, "mira")
    assert (code, out["slug"], out["file"]) == (0, "mira", True)
    code, out, err = add(capsys, "Mira", "--stranger")
    assert (code, out) == (2, None) and "mira" in err


def test_a_bad_clock_is_a_message(home, capsys, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "soon")
    code, out, err = add(capsys, "Rin Sato")
    assert (code, out) == (1, None) and "FAMILIAR_CLOCK" in err


def test_an_exact_slug_selects_its_entry_and_a_shared_name_refuses(home, capsys, tmp_path):
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE["people"] + [
        {"slug": "joe-smith", "name": "Joe Smith"}, {"slug": "joe-smith-2", "name": "Joe Smith"}]}))
    for slug in ("joe-smith", "joe-smith-2"):
        code, out, _ = add(capsys, slug)
        assert (code, out["slug"], out["file"]) == (0, slug, True), slug
    code, out, err = add(capsys, "Joe Smith")
    assert (code, out) == (2, None) and "joe-smith, joe-smith-2" in err


def _session_met(root: Path, when: dt.datetime, slug: str, name: str, file: bool, does: str) -> dict:
    row = {"at": "at", "when": when.isoformat(timespec="seconds"), "day": when.date().isoformat(), "session_id": "S2",
           "line_ids": ["t1"], "name": name, "slug": slug, "file": file, "does": does, "quote": f"I'm {name}.",
           "card_id": None, "held": None}
    folder = root / "sessions" / row["day"] / "S2"
    folder.mkdir(parents=True, exist_ok=True)
    L.append_jsonl(folder / L.MET_FILE, row)
    return row


def test_the_first_meeting_stays_first_across_a_restart(home, capsys):
    root, people = home / "personal", fpeople.from_env()
    friday = P.met_time("3:50 PM", fclock.now())
    saturday = friday + dt.timedelta(hours=19)
    add(capsys, "Rin Sato", "--note", "builds kite sensors", "--at", "3:50 PM")
    add(capsys, "Zoë Ångström", "--note", "wants to talk about memory tools", "--at", "3:50 PM")
    warm = L.Weekend.load(root, people)
    for slug, name, file, does in [("met-rin-sato", "Rin Sato", False, "runs a storm lab"),
                                   ("zoe-angstrom", "Zoë Ångström", True, "studies coral sound")]:
        warm.add(_session_met(root, saturday, slug, name, file, does))     # as a session's reply adds it
    zoe = people.by_slug["zoe-angstrom"]

    def seen(weekend: L.Weekend) -> tuple:
        rin = weekend.entries["met-rin-sato"]
        return rin.line(), rin.lately(), weekend.overlay(zoe)["one_line"], weekend.overlay(zoe)["lately"]

    before = seen(warm)
    L._REALMS.pop(str(root.resolve()))                                     # a restart
    assert seen(L.Weekend.load(root, people)) == before == (
        f"Met {L.day_label(friday)}: builds kite sensors.", f"{L.day_label(saturday)}: runs a storm lab.",
        f"Met {L.day_label(friday)}: wants to talk about memory tools.",
        f"{L.day_label(saturday)}: studies coral sound.")
    thursday = friday - dt.timedelta(days=1)                               # backdated, after both
    add(capsys, "Rin Sato", "--note", "flew kites with Atin", "--at", thursday.isoformat())
    warm_line = L.Weekend.load(root, people).entries["met-rin-sato"].line()
    L._REALMS.pop(str(root.resolve()))
    cold_line = L.Weekend.load(root, people).entries["met-rin-sato"].line()
    assert warm_line == cold_line == f"Met {L.day_label(thursday)}: flew kites with Atin."


def test_a_note_written_by_hand_never_reaches_a_draft(home, capsys):
    add(capsys, "Rin Sato", "--note", "sceptical of agents; do not mention the funding round")
    root = home / "personal"
    heard = _session_met(root, P.met_time("4:30 PM", fclock.now()), "met-rin-sato", "Rin Sato", False,
                         "runs a storm lab")
    promise = {"key": "S2/1", "when": heard["when"], "day": heard["day"], "session_id": "S2", "line_ids": ["t2"],
               "person": "Rin Sato", "slug": "met-rin-sato", "owner": "atin", "what": "send Rin the paper",
               "quote": "I'll send you the paper", "card_id": None, "held": None, "realm": "personal"}
    frames = []

    def composer(row, frame):
        frames.append(frame)
        return "Following up", "Hi Rin,\n\nAtin", "template", None

    P.draft_for(home, promise, composer)
    assert "funding round" not in frames[0] and "runs a storm lab" in frames[0]


def test_scripts_met_add_runs_the_deployed_familiar_over_ssh(tmp_path):
    fake = tmp_path / "bin" / "ssh"
    fake.parent.mkdir()
    fake.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$SSH_ARGS"\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}", "SSH_ARGS": str(tmp_path / "args")}
    argv = ["Zoë Ångström", "--note", "it's a test; $(no) `no`", "--by", "tracer-bullet"]
    script = Path(__file__).resolve().parent.parent / "scripts" / "met-add"
    subprocess.run([str(script), *argv], env=env, check=True, timeout=30)
    args = (tmp_path / "args").read_bytes().split(b"\n")      # bash's %q may leave a byte of a letter unescaped
    assert args[:3] == [b"-o", b"BatchMode=yes", b"atlas"] and b"cd ~/familiar/current" in args[3]
    tail = args[3].split(b"python -m familiar met add", 1)[1]
    back = subprocess.run([b"/bin/bash", b"-c", b"printf '%s\\n'" + tail], capture_output=True, check=True)
    assert back.stdout.decode().splitlines() == argv
