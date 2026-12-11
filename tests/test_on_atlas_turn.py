"""checks/on_atlas.sh runs phone checks one at a time and server checks at most six at once (Dec 1: ten started at
once and Atlas's load passed 340; the host operator's two lanes, Dec 2, 11:39 PM; six since Dec 3, 12:40 AM, pinned
lower with FAMILIAR_SERVER_LANES). The real script with stand-ins for ssh, rsync, uv, uname, top and xcrun, in a
temporary home: nothing here reaches Atlas or reads this machine's load."""
from __future__ import annotations

import itertools
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "checks" / "on_atlas.sh"
STEP = '#!/bin/bash\necho "$RUN_ID" >> "$STEPS"\nsleep 0.04\necho "$RUN_ID" >> "$STEPS"\n'
# A check whose launcher exits at once while the check itself goes on, as after a dropped connection.
UV = '#!/bin/bash\nif [ "$1" = run ]; then (sleep 0.15; echo "$RUN_ID" >> "$STEPS") & fi\necho "$RUN_ID" >> "$STEPS"\n'
TOP = '#!/bin/bash\necho "CPU usage: 3.00% user, 2.00% sys, 95.00% idle"\n'
PHONE = "from ios import IosRun\n"
SERVER = "from lib import passed\n"

pytestmark = pytest.mark.skipif(shutil.which("lockf") is None, reason="lockf is macOS's")


def steps(tmp_path: Path, node: str, body: str, runs: int = 4, lanes: str | None = None,
          phone_lanes: str | None = None, limit: str | None = None) -> list[str]:
    """Starts `runs` checks together on a machine named `node`; returns whose step each logged step was, in order.
    `lanes` and `phone_lanes` pin the lane counts (FAMILIAR_SERVER_LANES, FAMILIAR_PHONE_LANES) and `limit` the
    watchdog's seconds (FAMILIAR_CHECK_LIMIT); None takes the script's default."""
    (tmp_path / "checks").mkdir()
    shutil.copy(SCRIPT, tmp_path / "checks" / "on_atlas.sh")
    (tmp_path / "checks" / "x.py").write_text(body)
    tools = tmp_path / "bin"
    tools.mkdir()
    stand_ins = {"ssh": STEP, "rsync": STEP, "uv": UV, "uname": f"#!/bin/bash\necho {node}\n", "top": TOP,
                 "xcrun": "#!/bin/bash\n"}
    for name, text in stand_ins.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    log = tmp_path / "steps"
    env = {**os.environ, "HOME": str(tmp_path), "PATH": f"{tools}:/usr/bin:/bin", "STEPS": str(log),
           "FAMILIAR_TURN_POLL": "0.05", "FAMILIAR_START_SPACING": "0"}
    for var, value in (("FAMILIAR_SERVER_LANES", lanes), ("FAMILIAR_PHONE_LANES", phone_lanes),
                       ("FAMILIAR_CHECK_LIMIT", limit)):
        env.pop(var, None)
        if value is not None:
            env[var] = value
    procs = [subprocess.Popen([tmp_path / "checks" / "on_atlas.sh", "x.py"], env={**env, "RUN_ID": f"run{i}"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(runs)]
    for proc in procs:
        _, err = proc.communicate(timeout=20)   # stderr closes only once every child that inherited it has exited
        assert proc.returncode == 0, err.decode()
    return log.read_text().split()


def most_at_once(order: list[str]) -> int:
    """The most runs between their first and last logged step at any one point."""
    first = {run: order.index(run) for run in set(order)}
    last = {run: len(order) - 1 - order[::-1].index(run) for run in set(order)}
    return max(sum(first[run] <= i <= last[run] for run in first) for i in range(len(order)))


@pytest.mark.parametrize("node", ["hyperion.local", "studio.local"])
def test_phone_checks_started_together_run_one_after_another_when_pinned_to_one_lane(tmp_path: Path, node: str):
    order = steps(tmp_path, node, PHONE, phone_lanes="1")
    turns = [run for run, _ in itertools.groupby(order)]
    assert sorted(turns) == ["run0", "run1", "run2", "run3"], order   # four unbroken blocks, one a run


def test_phone_checks_run_four_at_once_by_default(tmp_path: Path):
    """Eight phone checks started together on Atlas: more than three run at once, never five."""
    order = steps(tmp_path, "studio.local", PHONE, runs=8)
    assert sorted(set(order)) == [f"run{i}" for i in range(8)], order
    assert 3 < most_at_once(order) <= 4, order


@pytest.mark.parametrize("node", ["hyperion.local", "studio.local"])
def test_server_checks_started_together_run_two_at_a_time_when_pinned_to_two_lanes(tmp_path: Path, node: str):
    order = steps(tmp_path, node, SERVER, lanes="2")
    assert sorted(set(order)) == ["run0", "run1", "run2", "run3"], order
    assert most_at_once(order) == 2, order


def test_server_checks_run_up_to_six_at_once_by_default(tmp_path: Path):
    """Eight server checks started together on Atlas: more than two run at once, never more than six."""
    order = steps(tmp_path, "studio.local", SERVER, runs=8)
    assert sorted(set(order)) == [f"run{i}" for i in range(8)], order
    assert 2 < most_at_once(order) <= 6, order


# A check that hangs: its launcher waits on a child that never ends.
HANG = '#!/bin/bash\nif [ "$1" = run ]; then sleep 60 & wait; fi\necho "$RUN_ID" >> "$STEPS"\n'


def test_a_check_past_its_limit_is_stopped_with_its_children(tmp_path: Path):
    (tmp_path / "checks").mkdir()
    shutil.copy(SCRIPT, tmp_path / "checks" / "on_atlas.sh")
    (tmp_path / "checks" / "x.py").write_text(SERVER)
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in {"uv": HANG, "uname": "#!/bin/bash\necho studio.local\n", "top": TOP,
                       "xcrun": "#!/bin/bash\n"}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    env = {**os.environ, "HOME": str(tmp_path), "PATH": f"{tools}:/usr/bin:/bin", "STEPS": str(tmp_path / "steps"),
           "RUN_ID": "run0", "FAMILIAR_TURN_POLL": "0.05", "FAMILIAR_START_SPACING": "0", "FAMILIAR_CHECK_LIMIT": "2"}
    proc = subprocess.run([tmp_path / "checks" / "on_atlas.sh", "x.py"], env=env, capture_output=True, timeout=20)
    assert proc.returncode == 124, proc.stderr.decode()
    assert b"ran past its limit of 2 s" in proc.stderr


# An Atlas with no idle CPU for its first 40 readings and plenty after: a phone check waits for room that long.
BUSY_THEN_IDLE = ('#!/bin/bash\nn=$(cat "$COUNT" 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > "$COUNT"\n'
                  'if [ "$n" -le 40 ]; then echo "CPU usage: 98.00% user, 2.00% sys, 0.00% idle"; '
                  'else echo "CPU usage: 3.00% user, 2.00% sys, 95.00% idle"; fi\n')


def nth(order: list[str], run: str, n: int) -> int:
    return [i for i, r in enumerate(order) if r == run][n]


def test_a_phone_check_waiting_for_room_does_not_hold_the_start_gate(tmp_path: Path):
    """A phone check started first on a busy Atlas and a server check 0.3 s after it: the server check starts while
    the phone check still waits for room (until Dec 3, 5:44 AM the phone check held the start gate while it waited,
    and every server check behind it waited with it)."""
    (tmp_path / "checks").mkdir()
    shutil.copy(SCRIPT, tmp_path / "checks" / "on_atlas.sh")
    (tmp_path / "checks" / "phone.py").write_text(PHONE)
    (tmp_path / "checks" / "server.py").write_text(SERVER)
    tools = tmp_path / "bin"
    tools.mkdir()
    # ps: nothing reniced on this Atlas (the real ps would count this machine's reniced load as room).
    for name, text in {"uv": STEP, "uname": "#!/bin/bash\necho studio.local\n", "top": BUSY_THEN_IDLE,
                       "xcrun": "#!/bin/bash\n", "ps": "#!/bin/bash\n"}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    log = tmp_path / "steps"
    env = {**os.environ, "HOME": str(tmp_path), "PATH": f"{tools}:/usr/bin:/bin", "STEPS": str(log),
           "COUNT": str(tmp_path / "readings"), "FAMILIAR_TURN_POLL": "0.05", "FAMILIAR_START_SPACING": "0",
           "FAMILIAR_ROOM_POLL": "0.05"}
    for var in ("FAMILIAR_SERVER_LANES", "FAMILIAR_PHONE_LANES", "FAMILIAR_PHONE_IDLE"):
        env.pop(var, None)
    phone = subprocess.Popen([tmp_path / "checks" / "on_atlas.sh", "phone.py"], env={**env, "RUN_ID": "phone"},
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(0.3)
    server = subprocess.Popen([tmp_path / "checks" / "on_atlas.sh", "server.py"], env={**env, "RUN_ID": "server"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for proc in (phone, server):
        _, err = proc.communicate(timeout=20)
        assert proc.returncode == 0, err.decode()
    order = log.read_text().split()
    # Each run logs two steps at its sync and two at its start: the server's start comes before the phone's.
    assert nth(order, "server", 2) < nth(order, "phone", 2), order
    assert int((tmp_path / "readings").read_text()) > 40, "the phone check never waited for room"


# A check that holds its slot for 0.8 s.
# A `uv run` that holds its lane until the test releases it (a file named for the run), so a test decides who holds
# the lane and who waits, and nothing depends on how fast a loaded machine starts a process (the first form of these
# tests started runs 0.2 s apart and lost that race in the loaded Atlas gate, Dec 3, 11:27 AM).
GATED = ('#!/bin/bash\necho "$RUN_ID" >> "$STEPS"\n'
         'if [ "$1" = run ]; then until [ -f "$RELEASE/$RUN_ID" ]; do sleep 0.02; done; fi\n'
         'echo "$RUN_ID" >> "$STEPS"\n')


def until(condition, what: str, timeout: float = 20.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, f"timed out waiting for {what}"
        time.sleep(0.02)


class Lane:
    """One phone lane in a temporary home, runs started one at a time: the first holds the lane until released, each
    later one is in the queue (its ticket on disk) before the next starts, and in a later second than the one
    before, so the queue's order is the start order and nothing else."""

    def __init__(self, tmp_path: Path):
        (tmp_path / "checks").mkdir()
        shutil.copy(SCRIPT, tmp_path / "checks" / "on_atlas.sh")
        (tmp_path / "checks" / "x.py").write_text(PHONE)
        tools = tmp_path / "bin"
        tools.mkdir()
        for name, text in {"uv": GATED, "uname": "#!/bin/bash\necho studio.local\n", "top": TOP,
                           "xcrun": "#!/bin/bash\n"}.items():
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.script = tmp_path / "checks" / "on_atlas.sh"
        self.log = tmp_path / "steps"
        self.release = tmp_path / "release"
        self.release.mkdir()
        self.queue = tmp_path / "swarm" / "familiar-ios" / "locks" / "queue-phone"
        self.env = {**os.environ, "HOME": str(tmp_path), "PATH": f"{tools}:/usr/bin:/bin", "STEPS": str(self.log),
                    "RELEASE": str(self.release), "FAMILIAR_TURN_POLL": "0.05", "FAMILIAR_START_SPACING": "0",
                    "FAMILIAR_PHONE_LANES": "1"}
        for var in ("FAMILIAR_PHONE_IDLE", "FAMILIAR_CHECK_PRIORITY"):
            self.env.pop(var, None)
        self.procs: list[subprocess.Popen] = []
        self.last_second = 0

    def tickets(self) -> set[str]:
        return {t.name for t in self.queue.iterdir()} if self.queue.is_dir() else set()

    def start(self, run: str, priority: bool = False) -> None:
        while int(time.time()) <= self.last_second:    # a ticket is named by its second
            time.sleep(0.02)
        env = {**self.env, "RUN_ID": run}
        if priority:
            env["FAMILIAR_CHECK_PRIORITY"] = "1"
        before = self.tickets()
        self.procs.append(subprocess.Popen([self.script, "x.py"], env=env, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.PIPE))
        if not self.procs[1:]:
            until(lambda: self.log.exists() and self.log.read_text().split().count(run) == 3, f"{run} holding the lane")
        else:
            until(lambda: len(self.tickets() - before) == 1, f"{run} in the queue")
            self.last_second = max(int(t.split("-")[-2]) for t in self.tickets() - before)
        self.last_second = max(self.last_second, int(time.time()))

    def release_all(self) -> list[str]:
        """Lets every run finish; the runs in the order they held the lane, and each run's stderr."""
        for i in range(len(self.procs)):
            (self.release / f"run{i}").touch()
        self.errs = []
        for proc in self.procs:
            _, err = proc.communicate(timeout=30)
            self.errs.append(err.decode())
            assert proc.returncode == 0, self.errs[-1]
        assert not self.tickets(), "tickets left behind"
        return [run for run, _ in itertools.groupby(self.log.read_text().split())]


def test_waiters_take_a_freed_slot_in_the_order_they_arrived(tmp_path: Path):
    """Four phone checks queued one after another on one phone lane run in that order (before Dec 3, 5:50 AM a freed
    slot went to whichever waiter polled first)."""
    lane = Lane(tmp_path)
    for i in range(4):
        lane.start(f"run{i}")
    assert lane.release_all() == ["run0", "run1", "run2", "run3"]


def test_a_priority_check_takes_the_next_freed_slot(tmp_path: Path):
    """Four phone checks queued one after another on one phone lane, the last with FAMILIAR_CHECK_PRIORITY=1: it runs
    right after the one holding the lane, ahead of the two queued before it (Crow's Nest, Dec 3, 11:07 AM: the one
    check that decides whether Familiar works in the room was 23 runs back)."""
    lane = Lane(tmp_path)
    for i in range(3):
        lane.start(f"run{i}")
    lane.start("run3", priority=True)
    assert lane.release_all() == ["run0", "run3", "run1", "run2"]
    assert "with priority" in lane.errs[3] and "with priority" not in lane.errs[1], lane.errs


LANES_UP = ('#!/bin/bash\nfor i in 0 1 2 3; do echo "    familiar-lane-$i-41a6911ea6 '
            '(0000000$i-0000-0000-0000-000000000000) (Booted)"; done\n'
            'echo "    iPhone 17 Pro (99999999-0000-0000-0000-000000000000) (Booted)"\n')


def test_with_the_kept_lanes_up_a_phone_check_starts_under_engine_rooms_cap(tmp_path: Path):
    """(keep) Four kept lane simulators up and one other booted: five in total, which the old rule (fewer than 5,
    counting this check's own boot) would refuse for ever; with FAMILIAR_KEEP_SIMS=1 the kept ones are outside the
    cap and this check boots nothing, so it starts."""
    (tmp_path / "checks").mkdir()
    shutil.copy(SCRIPT, tmp_path / "checks" / "on_atlas.sh")
    (tmp_path / "checks" / "x.py").write_text(PHONE)
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in {"uv": STEP, "uname": "#!/bin/bash\necho studio.local\n", "top": TOP,
                       "xcrun": LANES_UP}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    env = {**os.environ, "HOME": str(tmp_path), "PATH": f"{tools}:/usr/bin:/bin", "STEPS": str(tmp_path / "steps"),
           "RUN_ID": "run0", "FAMILIAR_TURN_POLL": "0.05", "FAMILIAR_START_SPACING": "0", "FAMILIAR_ROOM_POLL": "0.05",
           "FAMILIAR_KEEP_SIMS": "1"}
    for var in ("FAMILIAR_PHONE_LANES", "FAMILIAR_SIM_CAP", "FAMILIAR_PHONE_IDLE"):
        env.pop(var, None)
    proc = subprocess.run([tmp_path / "checks" / "on_atlas.sh", "x.py"], env=env, capture_output=True, timeout=20)
    assert proc.returncode == 0, proc.stderr.decode()
    assert (tmp_path / "steps").read_text().split() == ["run0", "run0", "run0", "run0"]


def test_a_run_leaves_no_watchdog_sleep_behind(tmp_path: Path):
    """The watchdog's sleep dies with it (until Dec 3, 9:10 AM the kill ended the subshell alone and every run left
    a sleep for the whole limit: 687 of them on Atlas at ppid 1). The limit is one no other process sleeps for, and one
    per test process, so a sleep an older run of this test left (on a script before the fix) is not this run's."""
    limit = str(2300 + os.getpid() % 97)
    steps(tmp_path, "studio.local", SERVER, runs=1, limit=limit)
    for _ in range(40):
        if f"sleep {limit}".encode() not in subprocess.run(["ps", "-axo", "command="], capture_output=True).stdout:
            return
        time.sleep(0.05)
    raise AssertionError(f"a watchdog's sleep {limit} outlived its run")
