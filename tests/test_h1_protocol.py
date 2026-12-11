import pytest

from familiar import canon, protocol

BASE = {"type": "start", "realm": "personal", "input": "file", "sample_rate": 16000}


def test_start_refuses_a_present_canon_that_is_not_private():
    assert protocol.validate_start(BASE) is None
    assert protocol.validate_start({**BASE, "canon": "private"}) is None
    for bad in (None, "", "public", "Private", 0, ["private"]):
        err = protocol.validate_start({**BASE, "canon": bad})
        assert err is not None and err["code"] == protocol.CANON_REFUSED, bad


def test_validator_and_canon_check_agree():
    for bad in (None, "", "public", 1):
        with pytest.raises(canon.Refused):
            canon.check_start_canon({**BASE, "canon": bad})
        assert protocol.validate_start({**BASE, "canon": bad})["code"] == "canon_refused"


def test_one_agent_list():
    assert canon.AGENTS is protocol.AGENTS
    assert canon.REALMS is protocol.REALMS
    assert canon.CANON == protocol.CANON and canon.CANONS is protocol.CANONS
