"""pytest's side of the end-to-end suite: the `room` fixture, async scenarios, and the result every run prints.

A scenario is an `async def test_...(room)` in `e2e/test_*.py`. `@pytest.mark.room(...)` takes the arguments of
`harness.Room` (its script, people, model replies, settings); without it the room is a live listener with no speech.
Scenarios share nothing, so the suite runs with `-n <workers>` (pytest-xdist) and finishes in about the time of its
slowest scenario. With FAMILIAR_E2E_RESULTS set, the run also writes its results there as JSON.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import time
from pathlib import Path

import pytest
from harness import Room

# The conference's zone, for the suite and every server it starts: a people file's talk times are local to it.
os.environ["TZ"] = "America/Los_Angeles"
time.tzset()

LIMIT_S = 60.0          # a scenario that runs longer has hung: it fails rather than holds the run
LOG_TAIL = 40           # lines of a failed scenario's serve.log shown with it


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "room(**kwargs): the arguments of harness.Room for this scenario's `room`")
    config.addinivalue_line("markers", "limit(seconds): this scenario's time limit, in place of the suite's")
    if not hasattr(config, "workerinput"):               # the controller (or a run without xdist) keeps the results
        config.pluginmanager.register(Results(config), "familiar-e2e-results")


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Run an `async def` scenario on its own event loop, within its time limit."""
    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None
    marker = pyfuncitem.get_closest_marker("limit")
    limit = float(marker.args[0]) if marker else LIMIT_S
    kwargs = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}

    async def bounded() -> None:
        scenario = asyncio.ensure_future(pyfuncitem.obj(**kwargs))
        _, running = await asyncio.wait({scenario}, timeout=limit)
        if running:
            scenario.cancel()
            await asyncio.wait({scenario}, timeout=5)
            raise AssertionError(f"the scenario did not finish within {limit:.0f} s")
        scenario.result()

    asyncio.run(bounded())
    return True


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """A failed scenario's report carries the end of its server's log and what its model was asked."""
    report = yield
    room = getattr(item, "funcargs", {}).get("room")
    if report.when == "call" and report.failed and isinstance(room, Room):
        report.sections.append(("serve.log (tail)", "\n".join(room.log().splitlines()[-LOG_TAIL:])))
        report.sections.append(("model", f"{len(room.model.requests)} requests"))
    return report


@pytest.fixture
def room(request: pytest.FixtureRequest, tmp_path: Path):
    """This scenario's server, model and home (harness.Room), started before it and stopped after."""
    marker = request.node.get_closest_marker("room")
    r = Room(tmp_path, **(marker.kwargs if marker else {})).open()
    try:
        yield r
    finally:
        r.close()


def label(nodeid: str) -> str:
    """`e2e/test_typed.py::test_a_typed_line_is_answered` as `typed · a typed line is answered`."""
    path, _, name = nodeid.partition("::")
    group = Path(path).stem.removeprefix("test_").replace("_", " ")
    return f"{group} · {name.removeprefix('test_').replace('_', ' ')}"


class Results:
    """Each scenario's outcome and wall time (its room's start and stop included), printed as one screen."""

    def __init__(self, config: pytest.Config):
        self.config = config
        self.began = time.monotonic()
        self.rows: dict[str, dict] = {}

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        """A file that cannot be collected is one failed row, and a file skipped whole one skipped row: the rest of
        the suite still runs and is still shown."""
        if not report.nodeid.endswith(".py") or report.passed:
            return
        group = label(report.nodeid).partition(" · ")[0]
        if report.failed:
            text = str(report.longrepr)
            self.rows[report.nodeid] = {"id": report.nodeid, "name": f"{group} · the file could not be collected",
                                        "outcome": "failed", "seconds": 0.0, "detail": text[-6000:],
                                        "message": (text.strip().splitlines() or [""])[-1][:1200]}
        else:
            why = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
            self.rows[report.nodeid] = {"id": report.nodeid, "name": f"{group} · every scenario", "seconds": 0.0,
                                        "outcome": "skipped", "message": str(why).removeprefix("Skipped: ")[:300]}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        row = self.rows.setdefault(report.nodeid, {"id": report.nodeid, "name": label(report.nodeid),
                                                   "outcome": "passed", "seconds": 0.0, "message": ""})
        row["seconds"] = round(row["seconds"] + report.duration, 3)
        if report.failed:
            row["outcome"] = "failed"
            crash = getattr(report.longrepr, "reprcrash", None)
            row["message"] = (crash.message if crash is not None else str(report.longrepr)).strip()[:1200]
            row["detail"] = "\n".join([report.longreprtext[-6000:], *(f"--- {name} ---\n{text[-4000:]}"
                                                                      for name, text in report.sections)])
        elif report.skipped and row["outcome"] == "passed":
            row["outcome"] = "skipped"
            row["message"] = str(report.longrepr[2] if isinstance(report.longrepr, tuple) else report.longrepr)[:300]

    def summary(self) -> dict:
        rows = sorted(self.rows.values(), key=lambda r: r["id"])
        workers = os.environ.get("PYTEST_XDIST_WORKER_COUNT") or getattr(self.config.option, "numprocesses", None)
        return {"version": 1, "wall_s": round(time.monotonic() - self.began, 2), "workers": int(workers or 1),
                "scenario_s": round(sum(r["seconds"] for r in rows), 2),
                "counts": {k: sum(r["outcome"] == k for r in rows) for k in ("passed", "failed", "skipped")},
                "scenarios": rows}

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        out = os.environ.get("FAMILIAR_E2E_RESULTS")
        if out:
            tmp = Path(out + ".tmp")
            tmp.write_text(json.dumps(self.summary(), ensure_ascii=False))
            os.replace(tmp, out)

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        s = self.summary()
        if not s["scenarios"]:
            return
        write = terminalreporter.write_line
        write("")
        for r in s["scenarios"]:
            write(f"  {r['outcome'].upper()[:4]:<4} {r['seconds']:6.2f} s  {r['name']}")
        c = s["counts"]
        write(f"{c['passed']} passed, {c['failed']} failed, {c['skipped']} skipped in {s['wall_s']:.1f} s on "
              f"{s['workers']} worker{'s' if s['workers'] != 1 else ''} (scenarios sum {s['scenario_s']:.1f} s)")
