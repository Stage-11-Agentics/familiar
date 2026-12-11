"""No phone check or probe reaches the standing server on Atlas (:8795) unless the check runs its own: the
environments the two launchers build always name a server, and the default is one where nothing listens (Dec 3,
8:49 AM: a probe's model composed a leave card on Atin's ended session there). Nothing here runs xcodebuild."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "checks"), str(ROOT / "ios")]
ios = importlib.import_module("ios")
probe = importlib.import_module("probe")

STANDING = "atlas.example.ts.net"


def unroutable(url: str) -> bool:
    u = urlparse(url)
    return u.hostname == "127.0.0.1" and u.port == 9


def test_the_two_launchers_agree_on_where_nothing_listens():
    assert ios.UNROUTABLE_SERVER == probe.UNROUTABLE_SERVER and unroutable(ios.UNROUTABLE_SERVER)


def test_a_ui_test_whose_check_names_no_server_gets_the_unroutable_one():
    env = ios.runner_env({"FAMILIAR_INPUT_FILE": "/tmp/x.wav"}, base={"PATH": "/usr/bin"})
    assert unroutable(env["TEST_RUNNER_FAMILIAR_SERVER"]) and env["TEST_RUNNER_FAMILIAR_INPUT_FILE"] == "/tmp/x.wav"
    assert env["PATH"] == "/usr/bin"


def test_a_ui_test_whose_check_runs_its_own_server_keeps_it():
    env = ios.runner_env(ios.app_env("ws://127.0.0.1:4321/ws", Path("/tmp/x.wav")), base={})
    assert env["TEST_RUNNER_FAMILIAR_SERVER"] == "ws://127.0.0.1:4321/ws"


def test_the_probes_run_with_the_unroutable_server_named_for_host_and_child():
    env = probe.runner_env(base={"HOME": "/nowhere"})
    assert unroutable(env["TEST_RUNNER_FAMILIAR_SERVER"]) and unroutable(env["SIMCTL_CHILD_FAMILIAR_SERVER"])
    assert env["TEST_RUNNER_FAMILIAR_SPEECH"] == "silent" and env["HOME"] == "/nowhere"
    assert STANDING not in " ".join(env.values())


def test_the_app_itself_defaults_away_from_the_standing_server_under_xctest():
    """The Swift guard, by its text: the probe LiveGuardProbes proves it on a simulator."""
    swift = (ROOT / "ios" / "Familiar" / "LaunchConfig.swift").read_text()
    assert 'environment["XCTestConfigurationFilePath"] != nil' in swift
    assert "var server: URL = defaultServer" in swift and "underTest ? unroutableServer : standingServer" in swift
    check = (ROOT / "checks" / "ios" / "FamiliarCheck.swift").read_text()
    assert f'if given["FAMILIAR_SERVER"] == nil {{ given["FAMILIAR_SERVER"] = "{ios.UNROUTABLE_SERVER}" }}' in check
