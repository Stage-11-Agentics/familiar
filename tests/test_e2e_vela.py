"""The decisions in scripts/e2e-vela that no run on Vela reaches on purpose: what counts as a verdict, and what the
scheduled job tells whom. Vela's half runs here with the cubesat, the forge and the notifier replaced by stand-ins;
nothing leaves this machine."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "e2e-vela"
SHA = "a" * 40
LOCK = b"version = 1\n"


@pytest.fixture
def ev(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """scripts/e2e-vela as a module, its folders under tmp_path and Incus answering yes to everything."""
    loader = importlib.machinery.SourceFileLoader("e2e_vela", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("e2e_vela", loader))
    loader.exec_module(module)
    for name in ("STATE", "SHARE", "CONFIG", "CACHE"):
        monkeypatch.setattr(module, name, tmp_path / name.lower())
    done = subprocess.CompletedProcess((), 0, b"", b"")
    monkeypatch.setattr(module, "incus", lambda *a, **k: done)
    monkeypatch.setattr(module, "instances", lambda role: [])
    monkeypatch.setattr(module, "gold_ready", lambda name: True)
    monkeypatch.setattr(module, "free_gb", lambda: 100.0)
    monkeypatch.setattr(module, "delete", lambda name: None)
    monkeypatch.setattr(module, "sweep", lambda: None)
    return module


def rows(**outcomes: str) -> list[dict[str, Any]]:
    return [{"id": f"e2e/test_x.py::test_{name}", "name": f"x · {name}", "outcome": outcome, "seconds": 0.1,
             "message": "" if outcome == "passed" else "assert 1 == 2"} for name, outcome in outcomes.items()]


class Cubesat:
    """What the runner sees of a cubesat: each pytest run in it exits with the next code and leaves the next rows."""

    def __init__(self, *runs: tuple[int, list[dict[str, Any]] | None]):
        self.runs, self.files, self.ran = list(runs), {}, 0

    def __call__(self, box: str, *argv: str, env: dict[str, str] | None = None, **kw: Any):
        if argv[:3] == ("python", "-m", "pytest"):
            code, scenarios = self.runs.pop(0)
            self.ran += 1
            if scenarios is not None:
                self.files[env["FAMILIAR_E2E_RESULTS"]] = json.dumps({
                    "version": 1, "wall_s": 1.0, "workers": 2, "scenario_s": 1.0, "scenarios": scenarios}).encode()
            return subprocess.CompletedProcess(argv, code, b"", b"")
        if argv[0] == "cat":
            data = self.files.get(argv[1])
            return subprocess.CompletedProcess(argv, 0 if data is not None else 1, data or b"", b"")
        return subprocess.CompletedProcess(argv, 0, b"", b"")


def suite(ev, monkeypatch: pytest.MonkeyPatch, *runs) -> tuple[dict[str, Any], Cubesat]:
    box = Cubesat(*runs)
    monkeypatch.setattr(ev, "box_exec", box)
    return ev.run_suite({"lock_sha": "c" * 64, "sha": SHA, "label": "a test"}, b""), box


# --- what counts as a verdict -----------------------------------------------------------------------------------------

def test_a_finished_run_with_nothing_failed_passes(ev, monkeypatch):
    rec, box = suite(ev, monkeypatch, (0, rows(a="passed", b="passed")))
    assert (rec["result"], ev.exit_code(rec), box.ran) == ("pass", 0, 1)


@pytest.mark.parametrize("code", [2, 3, 4, 137])
def test_passing_rows_from_a_run_pytest_did_not_finish_are_no_verdict(ev, monkeypatch, code):
    rec, _ = suite(ev, monkeypatch, (code, rows(a="passed", b="passed")))
    assert (rec["result"], ev.exit_code(rec)) == ("broke", ev.EXIT_BROKE)
    assert "did not finish" in rec["error"]


@pytest.mark.parametrize("code, outcomes", [(0, {"a": "failed", "b": "passed"}), (1, {"a": "passed", "b": "passed"})])
def test_rows_that_contradict_the_exit_code_are_no_verdict(ev, monkeypatch, code, outcomes):
    rec, _ = suite(ev, monkeypatch, (code, rows(**outcomes)))
    assert rec["result"] == "broke"


def test_a_failure_that_passes_a_finished_second_try_is_flaky(ev, monkeypatch):
    rec, box = suite(ev, monkeypatch, (1, rows(a="failed", b="passed")), (0, rows(a="passed")))
    assert (rec["result"], rec["reran"], box.ran) == ("pass", True, 2)
    assert {r["name"]: r["outcome"] for r in rec["scenarios"]} == {"x · a": "flaky", "x · b": "passed"}


@pytest.mark.parametrize("code", [2, 3])
def test_a_second_try_pytest_did_not_finish_clears_no_failure(ev, monkeypatch, code):
    rec, _ = suite(ev, monkeypatch, (1, rows(a="failed", b="passed")), (code, rows(a="passed")))
    assert (rec["result"], rec["reran"], ev.exit_code(rec)) == ("fail", False, ev.EXIT_FAILED)
    assert {r["name"]: r["outcome"] for r in rec["scenarios"]} == {"x · a": "failed", "x · b": "passed"}


def test_a_run_where_only_a_skipped_file_shows_is_no_verdict(ev, monkeypatch):
    rec, _ = suite(ev, monkeypatch, (5, rows(help="skipped")))
    assert rec["result"] == "broke" and "no scenario ran" in rec["error"]


def test_a_run_that_leaves_no_results_is_no_verdict(ev, monkeypatch):
    rec, _ = suite(ev, monkeypatch, (4, None))
    assert rec["result"] == "broke" and "left no results" in rec["error"]


# --- what the scheduled job tells whom --------------------------------------------------------------------------------

class Job:
    """The scheduled job with main at one commit, each run of the suite giving the next of `runs`, and what is sent
    kept."""

    def __init__(self, ev, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *runs: Any):
        self.ev, self.runs, self.ran, self.sent, self.sha = ev, list(runs), 0, [], SHA
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "forge_key").write_text("not a key")
        monkeypatch.setattr(ev, "head_of", lambda ref: self.sha)
        monkeypatch.setattr(ev, "fetch", lambda ref: (self.sha, (b"", LOCK, b"", "a commit")))
        monkeypatch.setattr(ev, "run_suite", self.run)
        monkeypatch.setattr(ev, "mail", lambda to, subject, body: self.sent.append((to, subject)) or True)
        monkeypatch.setattr(ev, "runner_version", lambda: {"sha256": None, "installed_at": None})

    def run(self, meta: dict[str, Any], tar: bytes) -> dict[str, Any]:
        self.ran += 1
        outcome = self.runs.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        rec = {"id": f"r{self.ran}", "at": self.ev.stamp(), "sha": meta["sha"], "seconds": {"total": 1.0},
               "log": str(self.ev.STATE / "runs" / f"r{self.ran}" / "pytest.log")}
        if outcome is None:
            return {**rec, "result": "broke", "error": "the suite was still running after 300 s"}
        scenarios = rows(**outcome)
        failed = any(r["outcome"] == "failed" for r in scenarios)
        return {**rec, "result": "fail" if failed else "pass", "scenarios": scenarios, "reran": failed}

    def tick(self) -> dict[str, Any]:
        self.ev.tick({})
        return self.ev.read_status()

    def subjects(self) -> list[str]:
        return [subject for _, subject in self.sent]


def test_a_commit_whose_run_gives_no_verdict_is_tried_again_until_it_does(ev, monkeypatch, tmp_path):
    job = Job(ev, monkeypatch, tmp_path, None, None, None, {"a": "passed"})
    assert job.tick().get("tested") is None and job.sent == []                # once may be Vela's own trouble
    status = job.tick()
    assert status.get("tested") is None and status.get("verdict") is None    # never red: there is no verdict
    assert job.subjects() == ["Familiar e2e on Vela cannot run"]
    job.tick()
    assert job.subjects() == ["Familiar e2e on Vela cannot run"]              # told once, and it keeps trying
    status = job.tick()
    assert (job.ran, status["verdict"], status["tested"], "blocked" in status) == (4, "green", SHA, False)
    assert job.subjects() == ["Familiar e2e on Vela cannot run", "Familiar e2e on Vela runs again"]
    job.tick()
    assert job.ran == 4, "a commit with a verdict is not run again"


def test_red_is_told_once_then_only_new_failures_then_green_once(ev, monkeypatch, tmp_path):
    job = Job(ev, monkeypatch, tmp_path, {"a": "failed", "b": "passed"}, {"a": "failed", "b": "passed"},
              {"a": "failed", "b": "failed"}, {"a": "passed", "b": "passed"})
    assert job.tick()["verdict"] == "red"
    assert job.subjects() == [f"Familiar e2e: 1 failing on main {SHA[:7]}"]
    assert job.sent[0][0] == ev.CAPTAIN
    job.tick()
    assert job.ran == 1, "main has not moved: nothing is run"
    job.sha = "d" * 40                                                         # the same failure on the next commit
    job.tick()
    assert len(job.sent) == 1
    job.sha = "e" * 40                                                         # one more starts to fail
    job.tick()
    assert job.subjects()[1:] == [f"Familiar e2e: 2 failing on main {'e' * 7}"]
    job.sha = "f" * 40
    status = job.tick()
    assert status["verdict"] == "green" and job.subjects()[2:] == [f"Familiar e2e: main is green again at {'f' * 7}"]


def test_the_status_never_shows_an_older_commits_colour_for_one_that_could_not_run(ev, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ev, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"active\n", b""))
    job = Job(ev, monkeypatch, tmp_path, {"a": "passed"}, None, {"a": "failed"})
    job.tick()
    ev.show_status()
    assert "main is GREEN since" in capsys.readouterr().out
    job.sha = "d" * 40
    job.tick()                                                                 # the new head gives no verdict
    ev.show_status()
    shown = capsys.readouterr().out
    assert f"main at {'d' * 7} has NO VERDICT" in shown and f"The last verdict was green, for {SHA[:7]}" in shown
    assert "main is GREEN" not in shown and "BLOCKED since" in shown
    job.tick()                                                                 # and then a real one
    ev.show_status()
    shown = capsys.readouterr().out
    assert "main is RED since" in shown and "NO VERDICT" not in shown and "  FAIL  x · a" in shown


def test_a_fault_of_the_runner_is_recorded_and_told_never_silent(ev, monkeypatch, tmp_path):
    job = Job(ev, monkeypatch, tmp_path, KeyError("wall_s"), KeyError("wall_s"))
    status = job.tick()
    assert status["blocked"]["ticks"] == 1 and "KeyError" in status["blocked"]["reason"]
    status = job.tick()
    assert status["blocked"]["told"] is True and job.subjects() == ["Familiar e2e on Vela cannot run"]


def test_mail_the_bus_cannot_take_waits_for_the_next_tick(ev, monkeypatch, tmp_path):
    job = Job(ev, monkeypatch, tmp_path, {"a": "failed"})
    monkeypatch.setattr(ev, "mail", lambda to, subject, body: False)
    assert len(job.tick()["outbox"]) == 1
    monkeypatch.setattr(ev, "mail", lambda to, subject, body: job.sent.append((to, subject)) or True)
    assert job.tick()["outbox"] == [] and job.subjects() == [f"Familiar e2e: 1 failing on main {SHA[:7]}"]


def test_a_scenario_flaky_three_runs_in_a_row_is_told_once(ev, monkeypatch, tmp_path):
    job = Job(ev, monkeypatch, tmp_path, *[{"a": "flaky", "b": "passed"}] * 4)
    for n in range(4):
        job.sha = f"{n}" * 40
        assert job.tick()["verdict"] == "green"
    assert job.subjects() == ["Familiar e2e: 1 flaky 3 runs in a row on main"]
