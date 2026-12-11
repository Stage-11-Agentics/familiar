"""checks/ios.py (keep): the kept lane simulators' names, health, reset and idle rules, on plain folders. Nothing here
touches Atlas or a simulator."""
from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "checks"))
import ios  # noqa: E402


def test_a_lane_is_named_by_its_slot_and_the_templates_key():
    name = ios.lane_name(2, "familiar-template-41a6911ea6 Slim")
    assert name == "familiar-lane-2-41a6911ea6"
    assert ios.lane_slot(name) == 2
    assert ios.lane_slot("familiar-lane-2-0123456789") == 2            # another key, the same slot: found and deleted
    assert ios.lane_slot("familiar-check-123-456-a0") is None and ios.lane_slot("familiar-template-41a6911ea6") is None
    assert not name.startswith(ios.SIM_PREFIX)                          # the leftover sweep never sees a lane


def test_only_a_simulator_up_or_shut_down_and_available_is_inherited():
    assert ios.lane_healthy({"state": "Booted"}) and ios.lane_healthy({"state": "Shutdown", "isAvailable": True})
    for bad in ({"state": "Booting"}, {"state": "Shutting Down"}, {"state": "Creating"},
                {"state": "Booted", "isAvailable": False}):
        assert not ios.lane_healthy(bad), bad


def test_the_reset_removes_the_app_its_grants_and_the_keychain():
    cmds = ios.reset_commands("UDID")
    assert [c[0] for c in cmds] == ["terminate", "uninstall", "privacy", "keychain"]
    assert all(c[1] == "UDID" for c in cmds)
    assert cmds[1][2] == ios.BUNDLE_ID and cmds[2][2:] == ["reset", "all"] and cmds[3][2] == "reset"


def test_a_lane_is_idle_after_thirty_minutes_without_a_check_and_when_never_used(tmp_path, monkeypatch):
    monkeypatch.setattr(ios, "ROOT", tmp_path)
    assert ios.lane_idle(0)
    ios.mark_lane_used(0)
    assert not ios.lane_idle(0)
    os.utime(ios.lane_mark(0), (time.time() - 29 * 60, time.time() - 29 * 60))
    assert not ios.lane_idle(0)
    os.utime(ios.lane_mark(0), (time.time() - 31 * 60, time.time() - 31 * 60))
    assert ios.lane_idle(0)


def test_the_flag_is_off_unless_named():
    assert ios.KEEP_SIMS is (os.environ.get("FAMILIAR_KEEP_SIMS") == "1")


def _probe_module():
    sys.path.insert(0, str(ROOT / "ios"))
    import probe  # noqa: E402
    return probe


class _FakeKept:
    """What probe.py asks of ios.Simulator for a kept lane: take it, boot it, and at the end decide its fate."""

    def __init__(self, label: str):
        self.name, self.udid, self.slim = "", "", False
        self.reused = self.was_booted = self.tainted = False
        self.reset_seconds = 0.0
        self.deletes: list[float] = []

    def take_kept(self, template, slot: int) -> None:
        self.name, self.udid, self.slim = ios.lane_name(slot, template.name), "UDID-LANE", True

    def wait_booted(self) -> None:
        pass

    def delete(self, budget: float = 20) -> bool:
        self.deletes.append(budget)
        return True


def test_a_probe_run_leaves_the_kept_lane_simulator_for_the_next_check(tmp_path, monkeypatch):
    """Dec 3, 2:17 PM: the first probe run with the flag on named the lane in _sim_name, and its exit cleanup deleted
    the lane a0 had just made. The lane's fate is Simulator.delete's alone (kept, not tainted: it stays)."""
    probe = _probe_module()
    from contextlib import contextmanager
    from types import SimpleNamespace

    made: list[_FakeKept] = []

    def fake_sim(label):
        made.append(_FakeKept(label))
        return made[-1]

    def fake_run(cmd, log, cwd, env=None):
        log.parent.mkdir(parents=True, exist_ok=True)
        text = ("Test Case '-[FamiliarProbes.LiveGuardProbes testTheRunnerNamesTheUnroutableServer]' passed "
                "(0.001 seconds).\n") if "test-without-building" in cmd else ""
        log.write_text(text)
        return 0

    @contextmanager
    def fake_slot(_who):
        yield 0, 0.0

    def no_devices():
        raise AssertionError("cleanup looked at the simulators after a run that owned none")

    monkeypatch.setattr(probe, "KEEP_SIMS", True)
    monkeypatch.setattr(probe, "Simulator", fake_sim)
    monkeypatch.setattr(probe, "sweep", lambda: None)
    monkeypatch.setattr(probe, "WORK", tmp_path / "probes")
    monkeypatch.setattr(probe, "subprocess", SimpleNamespace(run=lambda *a, **k: SimpleNamespace(returncode=0)))
    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(probe, "run_tests", lambda cmd, log, cwd, env=None, **_: fake_run(cmd, log, cwd, env))
    monkeypatch.setattr(probe, "build_slot", fake_slot)
    monkeypatch.setattr(probe, "runner_env", lambda base=None: {})
    monkeypatch.setattr(probe, "devices", no_devices)
    monkeypatch.setattr(probe, "_sim_name", "")
    monkeypatch.setattr(probe, "_kept", None)
    (tmp_path / "probes").mkdir()

    template = SimpleNamespace(name="familiar-template-0123456789 Slim", slim=True)
    verdict = probe.probe(["LiveGuardProbes"], template, slot=2)
    signal.alarm(0)                                        # probe() arms the tests' backstop alarm


    assert verdict.startswith("PASS: LiveGuardProbes: 1 test cases passed")
    (kept,) = made
    assert kept.name == "familiar-lane-2-0123456789"
    assert kept.deletes == [30] and not kept.tainted      # asked once, at the run's end: kept and clean, it stays
    assert probe._sim_name == "" and probe._kept is None  # the run's own exit has nothing of the lane's
    assert probe.cleanup() == ""                           # and deletes nothing (devices() would have raised)
    assert kept.deletes == [30]


def test_a_probe_run_cut_short_taints_and_deletes_the_kept_simulator(monkeypatch):
    """A signal or the deadline reaches cleanup() while the run still holds the lane: no lane inherits a simulator a
    run was stopped on (ios.py's rule for a check)."""
    probe = _probe_module()
    kept = _FakeKept("probe")
    kept.name = "familiar-lane-1-0123456789"
    monkeypatch.setattr(probe, "_sim_name", "")
    monkeypatch.setattr(probe, "_kept", kept)
    assert probe.cleanup() == ""
    assert kept.tainted and kept.deletes == [20] and probe._kept is None
    survivor = _FakeKept("probe")
    survivor.name, survivor.delete = "familiar-lane-1-0123456789", lambda budget=20: False
    monkeypatch.setattr(probe, "_kept", survivor)
    assert "familiar-lane-1-0123456789 survived" in probe.cleanup() and probe._kept is None
