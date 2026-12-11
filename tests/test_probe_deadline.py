"""ios/probe.py: the test phase is bounded by progress, not the fixed deadline (Dec 3, 4:13 PM: the whole bundle, 265
cases at about 2 s each, outgrew 540 s and a run cut by it had said nothing). Nothing here runs xcodebuild: a shell
script stands in for it and writes xcodebuild's test lines."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "checks"), str(ROOT / "ios")]
probe = importlib.import_module("probe")

STARTED = "Test Case '-[FamiliarProbes.{c} {m}]' started."
PASSED = "Test Case '-[FamiliarProbes.{c} {m}]' passed (0.012 seconds)."
FAILED = "Test Case '-[FamiliarProbes.{c} {m}]' failed (0.012 seconds)."


def test_progress_counts_the_cases_so_far_and_names_the_one_running(tmp_path):
    log = tmp_path / "test.log"
    assert probe.progress(log) == (0, 0, "")                       # not written yet
    lines = [STARTED.format(c="CardsProbes", m="testA"), PASSED.format(c="CardsProbes", m="testA"),
             STARTED.format(c="CardsProbes", m="testB"), FAILED.format(c="CardsProbes", m="testB"),
             "Test Case 'W13Probes.testNewer()' started.", "Test Case 'W13Probes.testNewer()' passed (1.5 seconds).",
             STARTED.format(c="W15Probes", m="testHangs")]
    log.write_text("\n".join(lines) + "\n")
    assert probe.progress(log) == (2, 1, "W15Probes.testHangs")
    log.write_text("\n".join(lines[:-1]) + "\n")
    assert probe.progress(log) == (2, 1, "")                       # between cases


def test_a_test_phase_that_keeps_finishing_cases_runs_to_its_end_past_the_old_deadline(tmp_path):
    """Six cases 0.1 s apart, a stall allowance of 0.5 s: no case is slow, so the phase ends with xcodebuild's code."""
    script = tmp_path / "xcodebuild.sh"
    script.write_text("#!/bin/bash\nfor i in 1 2 3 4 5 6; do echo \"Test Case '-[FamiliarProbes.P test$i]' started.\";"
                      " sleep 0.1; echo \"Test Case '-[FamiliarProbes.P test$i]' passed (0.1 seconds).\"; done\n"
                      "exit 3\n")
    script.chmod(0o755)
    log = tmp_path / "test.log"
    rc = probe.run_tests([str(script)], log, tmp_path, None, stall_s=3.0, max_s=60, poll_s=0.05)
    assert rc == 3 and probe.progress(log) == (6, 0, "")


def test_a_stalled_case_stops_the_run_and_is_named_with_the_count_so_far(tmp_path, capsys):
    script = tmp_path / "xcodebuild.sh"
    script.write_text("#!/bin/bash\necho \"Test Case '-[FamiliarProbes.P testQuick]' started.\"\n"
                      "echo \"Test Case '-[FamiliarProbes.P testQuick]' passed (0.001 seconds).\"\n"
                      "echo \"Test Case '-[FamiliarProbes.W13ChatProbes testHangs]' started.\"\nsleep 30\n")
    script.chmod(0o755)
    with pytest.raises(SystemExit):
        probe.run_tests([str(script)], tmp_path / "test.log", tmp_path, None, stall_s=2.0, max_s=60, poll_s=0.05)
    out = capsys.readouterr().out
    assert "FAIL: no test case finished for 2 s, in W13ChatProbes.testHangs (1 passed, 0 failed so far)" in out


def test_a_phase_past_its_ceiling_stops_even_while_cases_finish(tmp_path, capsys):
    script = tmp_path / "xcodebuild.sh"
    script.write_text("#!/bin/bash\nfor i in $(seq 1 200); do echo \"Test Case '-[FamiliarProbes.P test$i]' started.\";"
                      " sleep 0.05; echo \"Test Case '-[FamiliarProbes.P test$i]' passed (0.05 seconds).\"; done\n")
    script.chmod(0o755)
    with pytest.raises(SystemExit):
        probe.run_tests([str(script)], tmp_path / "test.log", tmp_path, None, stall_s=5, max_s=0.4, poll_s=0.05)
    assert "FAIL: the tests ran past 0 s, in " in capsys.readouterr().out


def test_the_bounds_fit_the_bundle_and_the_lane_watchdog():
    assert probe.TESTS_STALL_S > 68                                 # the slowest probe (Dec 3) takes 68 s
    assert probe.TESTS_MAX_S + 60 < 2400                            # checks/on_atlas.sh's limit on any check
    assert probe.DEADLINE_S <= probe.TESTS_MAX_S
