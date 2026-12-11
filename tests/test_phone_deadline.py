"""checks/ios.py: a phone check's deadline covers its own work, not the harness's queue. Both waits a run makes
before it works, the simulator slot and the build workspace, come before start_clock(), and a caller has a workspace
for every lane so the second wait is nothing in practice (train 39, Dec 3, 1:02 PM: a3 spent 154 s of its 270 s
waiting for one of two workspaces while the train ran four checks at once, and its last UI test ran out). Read from
the source: nothing here touches Atlas or a simulator."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "checks"))
import ios  # noqa: E402


def test_a_caller_has_a_build_workspace_for_every_simulator_lane():
    assert ios.WORKSPACES_PER_CALLER >= ios.SIM_SLOTS


def test_the_deadline_starts_after_the_simulator_slot_and_the_build_workspace_are_taken():
    src = inspect.getsource(ios.IosRun.__enter__)
    slot, workspace, clock = src.index("simulator_slot("), src.index("ws-{key}-{i}"), src.index("start_clock()")
    assert slot < workspace < clock, (slot, workspace, clock)
