import asyncio

import pytest

from familiar import cli, protocol, store
from familiar.engines import FakeListener, FakeStt


def test_frame_roundtrip():
    data = protocol.pack_frame(123456789, b"\x01\x00\x02\x00")
    assert protocol.unpack_frame(data) == (123456789, b"\x01\x00\x02\x00")
    with pytest.raises(ValueError):
        protocol.unpack_frame(b"\x00" * 9)


def test_validate_start():
    assert protocol.validate_start({})["code"] == protocol.REALM_REQUIRED
    assert protocol.validate_start({"realm": "work"})["code"] == protocol.REALM_INVALID
    assert protocol.validate_start({"realm": "company", "canon": "public"})["code"] == protocol.CANON_REFUSED
    assert protocol.validate_start({"realm": "company", "canon": "private", "sample_rate": 16000}) is None
    assert protocol.validate_start({"realm": "personal", "canon": "private", "sample_rate": 16000}) is None


def test_session_folder(tmp_path):
    s = store.Session.create("company", "gregorovich", "private", "file", home=tmp_path)
    assert s.path.relative_to(tmp_path).parts[:2] == ("company", "sessions")
    assert s.append_audio(b"\x00\x00" * 10) == 10
    assert store.Session.find(s.session_id, home=tmp_path).path == s.path
    assert store.Session.find("../x", home=tmp_path) is None
    assert store.Session.latest(home=tmp_path).session_id == s.session_id


def test_fakes():
    stt, lis = FakeStt(), FakeListener()
    lines = asyncio.run(stt.feed(b"\x00\x00" * 70000, 0))
    assert [ln["text"] for ln in lines] == ["fake words 1", "fake words 2"]
    replies = [asyncio.run(lis.said("x", 0))[0] for _ in range(3)]
    assert [r.card is not None for r in replies] == [False, False, True]


def test_cli_declares_every_subcommand(capsys):
    for cmd in ("serve", "replay", "listen", "request", "digest", "archive", "rehearse"):
        with pytest.raises(SystemExit) as e:
            cli.main([cmd, "--help"])
        assert e.value.code == 0
    assert cli.percent("10%") == pytest.approx(0.1)
