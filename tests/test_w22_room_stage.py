"""(w22 T1, on train 59's d1 stage rule) A START made on the room's own card keeps the talk it named on stage, so
its speaker is never carded in her own talk when it runs past its slot. Every name here is made up."""
from __future__ import annotations

import dataclasses
import datetime as dt

from familiar import programme as fp
from familiar import room_talk as rt
from familiar import talk_signal as ts


def at(hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2031, 3, 7, hour, minute, tzinfo=fp.ZONE)


PROGRAMME = dataclasses.replace(fp.Programme(), sessions=(
    fp.Session(id="7", starts_at=at(16, 0), ends_at=at(16, 30), title="The Shape of Tides", stage="Stage 1",
               kind="talk", speakers=(fp.Speaker(name="Juno Marsh", slug="juno-marsh"),)),
))


def test_a_start_on_the_rooms_card_keeps_its_talks_speaker_on_stage_past_the_slot(tmp_path, monkeypatch) -> None:
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 50))   # 20 minutes past its slot
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_shown = {"room-1": "7"}                 # the room's card for her talk, his START on it
        live.mode, live.talk_said = "talk", "room-1"
        got["on"] = live.on_stage()
        live.room_shown = {"room-1": None}                # a room card that named no talk: no one
        got["unnamed"] = live.on_stage()
        live.mode, live.talk_said = "casual", None
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["on"] == {"juno-marsh"} and got["unnamed"] == set()
