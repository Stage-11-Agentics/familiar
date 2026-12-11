"""Every test runs against a small synthetic canon, never a real one (the fake listener loads the canon too), and with
Jev as a fresh checkout has it: off, whatever the shell or the machine holds."""
import os

import pytest

SYNTHETIC = ("---\ncanon: 1\nupdated: 2026-11-23\n---\n\n# I · the voice\n\nA test voice.\n\n"
             "# II · the covenant\n\nA test covenant.\n\n# III · the knowing\n\nA test page.\n")


@pytest.fixture(autouse=True)
def synthetic_canon(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.getbasetemp() / "synthetic-canon.md"
    if not path.exists():
        path.write_text(SYNTHETIC)
    monkeypatch.setenv("FAMILIAR_CANON_PRIVATE", str(path))
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(path))   # (Dec 6) was read from the machine's ~/.gregorovich
    monkeypatch.delenv("FAMILIAR_CANON_PUBLIC", raising=False)
    return path


@pytest.fixture(autouse=True)
def no_live_archive(monkeypatch):
    """(w18) No server a test starts copies its sessions anywhere unless the test says where: the shell's archive
    settings (a destination on Vela) never reach a test."""
    for name in ("FAMILIAR_ARCHIVE_LIVE", "FAMILIAR_ARCHIVE_DEST", "FAMILIAR_ARCHIVE_SUDO"):
        monkeypatch.delenv(name, raising=False)


JEV_SETTINGS = ("FAMILIAR_JEV", "FAMILIAR_DECIDE_BY", "FAMILIAR_SHADOW", "JEV_")


@pytest.fixture(autouse=True)
def jev_as_a_fresh_checkout_has_it(tmp_path_factory, monkeypatch):
    """(w13) No test reads the shell's Jev settings (the server's own are FAMILIAR_JEV=on and FAMILIAR_DECIDE_BY) or
    the machine's key file: a test that wants Jev sets what it needs itself."""
    for name in list(os.environ):
        if name.startswith(JEV_SETTINGS):
            monkeypatch.delenv(name)
    monkeypatch.setenv("FAMILIAR_JEV_KEY_FILE", str(tmp_path_factory.getbasetemp() / "no-jev-key.env"))


@pytest.fixture(autouse=True)
def talk_angle_as_in_code(monkeypatch):
    """(w19) No test reads the shell's FAMILIAR_TALK_ANGLE (the deploy's is on): requests are as the code's default
    has them unless a test sets it."""
    monkeypatch.delenv("FAMILIAR_TALK_ANGLE", raising=False)


@pytest.fixture(autouse=True)
def mixer_as_in_code(monkeypatch):
    """(w20) No test reads the shell's FAMILIAR_MIXER (the deploy's is on): the Mixer's four `prefs` are ignored and
    `status` has no `spend` unless a test sets it."""
    monkeypatch.delenv("FAMILIAR_MIXER", raising=False)


@pytest.fixture(autouse=True)
def familiar_home_is_the_tests_own(tmp_path_factory, monkeypatch):
    """(Dec 6) No test reaches the machine's real ~/.familiar: the gate runs on Atlas as the live server's user, where
    that folder holds Atin's sessions, notes and people. Each test gets a fresh, empty FAMILIAR_HOME; a test that wants
    another sets its own, and one that wants none deletes it (and sets HOME, as test_audit_guards' `stubbed` does)."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path_factory.mktemp("familiar-home")))
