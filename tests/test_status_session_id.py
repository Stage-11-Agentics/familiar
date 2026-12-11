from familiar.server import Hub, Live, disk_status
from familiar.store import Session


def test_status_carries_session_id(tmp_path):
    session = Session.create("personal", "gregorovich", "private", "file", home=tmp_path, mode="casual")
    live = Live(Hub(None, None), session, consented=True)
    assert live.status_msg()["session_id"] == session.session_id
    assert disk_status(session)["session_id"] == session.session_id
