import hashlib

import pytest

from familiar import canon

CANON = """---
canon: 3
updated: 2026-11-01
---

# I · the voice

a voice line.

# II · the covenant

a covenant line.

# III · the knowing

## page one — knowing-atin

- SECRET-KNOWING-LINE: kept verbatim.

# IV · the ledger

- SECRET-LEDGER-LINE: kept verbatim.
"""


def test_one_canon_in_both_realms(monkeypatch, tmp_path):
    monkeypatch.setenv("FAMILIAR_CANON_PRIVATE", str(tmp_path / "canon.md"))
    monkeypatch.setenv("FAMILIAR_CANON_PUBLIC", str(tmp_path / "public.md"))   # ignored
    for realm in ("personal", "company"):
        for name in (None, "private"):
            assert canon.resolve_canon(realm, name) == tmp_path / "canon.md"
        for name in ("", "public", "guest"):
            with pytest.raises(canon.Refused) as exc:
                canon.resolve_canon(realm, name)
            assert exc.value.code == "canon_refused"
    for realm, code in ((None, "realm_required"), ("", "realm_required"), ("guest", "realm_invalid")):
        with pytest.raises(canon.Refused) as exc:
            canon.resolve_canon(realm)
        assert exc.value.code == code


def test_missing_canon_is_refused(tmp_path):
    with pytest.raises(canon.Refused) as exc:
        canon.load(tmp_path / "absent.md")
    assert exc.value.code == "canon_refused"


def test_request_system_is_canon_verbatim(tmp_path):
    path = tmp_path / "canon.md"
    path.write_bytes(CANON.encode())
    private = canon.load(path)
    cfg = canon.ListenerConfig(model="claude-test", effort="low", max_output_tokens=1000)
    turn = canon.user_turn([(3.0, "hello there")], ["a note"], frame=canon.listening_frame("company"),
                           reacts=[canon.react_line("m2", "keep", "g2")])
    req = canon.build(private, [{"role": "user", "content": turn}], cfg)
    assert req["system"][0]["text"].encode() == CANON.encode()
    assert canon.system_sha256(private) == hashlib.sha256(CANON.encode()).hexdigest()
    assert "tools" not in req
    text = req["messages"][0]["content"][0]["text"]
    assert "[00:03] hello there" in text and "<atin_types>a note</atin_types>" in text
    assert '<atin_reacted id="m2" verdict="keep" via="g2"/>' in text and '"say"' in text


def test_start_canon_rule():
    from familiar.protocol import validate_start

    base = {"type": "start", "agent": "gregorovich", "input": "file", "sample_rate": 16000}
    for realm in ("personal", "company"):
        assert validate_start({**base, "realm": realm}) is None
        assert validate_start({**base, "realm": realm, "canon": "private"}) is None
        for other in ("public", "guest"):
            assert validate_start({**base, "realm": realm, "canon": other})["code"] == "canon_refused"


def test_a_present_canon_must_be_the_string_private():
    assert canon.check_canon(None) == canon.check_canon("private") == "private"
    for bad in ("", "public", "Private"):
        with pytest.raises(canon.Refused) as exc:
            canon.check_canon(bad)
        assert exc.value.code == "canon_refused"
    assert canon.check_start_canon({}) == "private"
    assert canon.check_start_canon({"canon": "private"}) == "private"
    for bad in (None, "", "public", 0, False, ["private"]):
        with pytest.raises(canon.Refused) as exc:
            canon.check_start_canon({"canon": bad})
        assert exc.value.code == "canon_refused"
