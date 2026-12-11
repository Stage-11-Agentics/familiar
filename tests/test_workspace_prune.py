"""checks/ios.py prunes build workspaces: those unused for two hours, and past the size budget the least recently
used first, never one whose lock is held. On a temporary root; nothing here touches Atlas or a simulator."""
from __future__ import annotations

import fcntl
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "checks"))
import ios  # noqa: E402


def workspace(root: Path, name: str, used_ago_s: float, mb: int) -> Path:
    ws = root / "ws" / name
    ws.mkdir(parents=True)
    (ws / "dd").write_bytes(b"x" * (mb << 20))
    (ws / "last-used").touch()
    os.utime(ws / "last-used", (time.time() - used_ago_s, time.time() - used_ago_s))
    return ws


def test_idle_workspaces_go_and_then_the_least_recently_used_past_the_budget(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(ios, "ROOT", tmp_path)
    monkeypatch.setattr(ios, "WORKSPACE_BUDGET_BYTES", 5 << 20)
    (tmp_path / "locks").mkdir()
    stale = workspace(tmp_path, "a-0", 3 * 3600, 1)         # unused for three hours
    older = workspace(tmp_path, "b-0", 50 * 60, 2)          # used fifty minutes ago
    newer = workspace(tmp_path, "c-0", 40 * 60, 2)          # used forty minutes ago
    newest = workspace(tmp_path, "d-0", 10, 2)              # the budget is met once older is gone
    assert ios.prune_workspaces() == 2
    assert not stale.exists() and not older.exists() and newer.exists() and newest.exists()


def test_a_warm_workspace_stays_even_over_budget(tmp_path: Path, monkeypatch):
    """10:26 to 10:57 AM, Dec 3: a build's own workspace, held and large, put the folder over budget and the budget
    pass took every free one, 19 of 21, so every seat built cold. Warm ones stay; the idle rule takes them later."""
    monkeypatch.setattr(ios, "ROOT", tmp_path)
    monkeypatch.setattr(ios, "WORKSPACE_BUDGET_BYTES", 3 << 20)
    (tmp_path / "locks").mkdir()
    big = workspace(tmp_path, "a-0", 5, 4)                  # over budget by itself, in use
    warm = [workspace(tmp_path, f"{n}-0", 60 * m, 1) for n, m in (("b", 5), ("c", 12), ("d", 25))]
    with open(tmp_path / "locks" / "ws-a-0.lock", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert ios.prune_workspaces() == 0
    assert big.exists() and all(ws.exists() for ws in warm)


def test_a_workspace_whose_lock_is_held_stays(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(ios, "ROOT", tmp_path)
    (tmp_path / "locks").mkdir()
    held = workspace(tmp_path, "a-0", 3 * 3600, 1)
    with open(tmp_path / "locks" / "ws-a-0.lock", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert ios.prune_workspaces() == 0
    assert held.exists()
