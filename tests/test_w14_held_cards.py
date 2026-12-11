"""W14: a card made while the phone is away reaches it when it comes back, until the phone reports it `rendered`."""
import asyncio
import datetime as dt
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import START, barrier, next_of
from test_w14_talks import PEOPLE, at

from familiar import clock, engines, server
from familiar.store import CARDS, Session


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK", "FAMILIAR_PEOPLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(server, "TICK_EVERY", 0.05)
    return tmp_path


class Clock:
    """The talk clock in a scenario: set to a time, it moves on in real time from there, as FAMILIAR_CLOCK and the
    real clock do. Never a frozen one: a file's wall time (a session's `started_at`, a line's `emitted_at`) is put on
    the talk clock by the clock's offset from the wall clock at that moment (`capture.wall_to_talk`). Frozen, that
    offset shrinks as real time passes, so a session's first line, converted a millisecond later after it was stamped
    than the session's start was (0.4 ms of margin in a quiet run), fell before the start: his visit never opened
    (`SessionTalks.arrival`), nothing was logged, and until() timed out (Dec 3: three reds in the Atlas gate)."""

    def __init__(self, at: dt.datetime):
        self.set(at)

    def set(self, at: dt.datetime) -> None:
        self.at, self.since = at, time.monotonic()

    def __call__(self) -> dt.datetime:
        return self.at + dt.timedelta(seconds=time.monotonic() - self.since)


async def until(done, limit=5.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + limit
    while not done():
        assert loop.time() < end, "timed out"
        await asyncio.sleep(0.01)


async def resume(client, sid):
    """A new socket that resumes the session: it and the card ids it was sent up to a barrier, in order."""
    ws = await client.ws_connect("/ws")
    await ws.send_json({"type": "resume", "session_id": sid})
    seen = []
    await next_of(ws, "resumed", seen)
    await barrier(ws, seen)
    return ws, [m["id"] for m in seen if m["type"] == "card"]


async def drop(ws, live):
    await ws.close()
    await until(lambda: live.producer is None)


def test_a_card_made_while_the_phone_is_away_reaches_it_until_it_renders_it(home, monkeypatch):
    people = home / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")             # W14 Day's day card comes on its own clock
    now = Clock(at(6, 14, 39, 50))                              # Odessa's keynote ends in 10 s
    monkeypatch.setattr(clock, "now", now)

    async def scenario():
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            sid = (await next_of(phone, "started"))["session_id"]
            live = hub.live[sid]
            panel, on_panel = await client.ws_connect("/ws"), []
            await panel.send_json({"type": "watch", "session_id": sid})
            await next_of(panel, "status", on_panel)
            await live.emit_line({"text": "and in closing", "audio_start": 0.0, "audio_end": 3.0, "final": True})
            await until(lambda: live.attendance is not None and live.attendance.current is not None)

            await drop(phone, live)                                 # the phone drops 2 s before the end
            now.set(at(6, 14, 40, 1))                               # the talk ends while it is away
            attended = (await next_of(panel, "card", on_panel, kind="attended"))["id"]
            answer = await live.show(server.ANSWER, "It was the simulator talk.")   # any card kind, the same
            await next_of(panel, "card", on_panel, id=answer)

            now.set(at(6, 14, 40, 6))                               # back 5 s later
            phone, cards = await resume(client, sid)
            assert cards == [attended, answer]                      # each once, in the order made
            for cid in cards:                                       # the panel draws them; the phone has not
                await panel.send_json({"type": "rendered", "id": cid})
            await barrier(panel, on_panel)

            await drop(phone, live)                                 # away again before it drew them
            phone, cards = await resume(client, sid)
            assert cards == [attended, answer]                      # a viewer's render is not the phone's
            await phone.send_json({"type": "rendered", "id": attended})
            await barrier(phone, [])

            await drop(phone, live)
            phone, cards = await resume(client, sid)
            assert cards == [answer]                                # what the phone drew is never sent again
            await phone.send_json({"type": "rendered", "id": answer})
            await barrier(phone, [])

            await drop(phone, live)
            phone, cards = await resume(client, sid)
            assert cards == []
            await barrier(panel, on_panel)
            assert [m["id"] for m in on_panel if m["type"] == "card"] == [attended, answer]   # the panel, as before
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
            return live.session

    session = asyncio.run(asyncio.wait_for(scenario(), 20))
    assert [c["kind"] for c in session.rows(CARDS)] == ["attended", "answer"]          # written once each


def test_his_first_line_opens_his_visit_however_late_it_is_filed(home, monkeypatch):
    """The Dec 3 flake, made certain: under load a first line was filed about a millisecond later than usual after it
    was stamped, and under a frozen test clock no visit ever opened (`Clock`). Its path is slowed by 30 ms here (a
    busy worker): with a clock that moves on, his visit opens on the next tick."""
    people = home / "people.json"
    people.write_text(json.dumps({"people": list(PEOPLE.people)}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.setenv("FAMILIAR_ATTENDED", "on")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    monkeypatch.setattr(clock, "now", Clock(at(6, 14, 30)))     # in Odessa's keynote, the only talk on
    names = server.Live.show_people

    async def show_people(self, text, span=None):                     # (d1) an Atlas line passes its span
        await asyncio.sleep(0.03)
        return await names(self, text, span)
    monkeypatch.setattr(server.Live, "show_people", show_people)

    async def scenario():
        hub = server.Hub(None, engines.listener_factory("off"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json(START)
            live = hub.live[(await next_of(phone, "started"))["session_id"]]
            await live.emit_line({"text": "and so the model", "audio_start": 0.0, "audio_end": 3.0, "final": True})
            await until(lambda: live.attendance is not None and live.attendance.current is not None)
            assert live.attendance.current[0].label == "Odessa"
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")

    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_a_card_the_producer_could_not_take_is_held_for_it():
    class Gone:
        async def send(self, msg):
            return False

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.producer = Gone()
        cid = await live.show(server.ANSWER, "Yes.")
        assert list(live.held_cards) == [cid]
        live.rendered(cid, live.producer)
        assert not live.held_cards

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_a_card_sent_into_a_link_that_died_unseen_is_sent_again_until_the_phone_draws_it():
    class Silent:                                 # a Wi-Fi handoff: the socket takes the card, the phone never gets it
        async def send(self, msg):
            return True

    class Phone:
        def __init__(self):
            self.got = []

        async def send(self, msg):
            self.got.append(msg.get("id"))
            return True

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.attached(Silent())
        cid = await live.show(server.ANSWER, "Yes.")
        phone = Phone()
        live.attached(phone)                      # it resumes on a new link
        await live.send_held(phone)
        assert phone.got == [cid]                 # the resumed phone gets it
        live.rendered(cid, phone)
        await live.send_held(phone)
        assert phone.got == [cid]                 # drawn: never again

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_a_card_made_while_the_phone_attaches_reaches_it_once():
    """The fresh review's finding 7: one published between the producer's attach and its catch-up went out twice."""
    class Phone:
        def __init__(self):
            self.got = []

        async def send(self, msg):
            self.got.append(msg.get("id"))
            return True

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        phone = Phone()
        live.attached(phone)                       # the producer is set; its catch-up has not run yet
        cid = await live.show(server.ANSWER, "Yes.")
        await live.send_held(phone)                # the catch-up
        assert phone.got == [cid]
        live.attached(phone)                       # attached again (a new link): owed again until it draws it
        await live.send_held(phone)
        assert phone.got == [cid, cid]

    asyncio.run(asyncio.wait_for(scenario(), 5))


def test_a_day_card_is_not_sent_again_once_its_part_of_the_day_is_over(monkeypatch):
    """W14 Day (Dec 3): a `day` card goes stale when its part of the day ends (its "Next:" names times in that part);
    held for the phone, it is sent again only while that part lasts, on the conference's clock."""
    class Phone:
        def __init__(self):
            self.got = []

        async def send(self, msg):
            self.got.append(msg)
            return True

    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.held_cards["c1"] = {"type": "card", "id": "c1", "kind": "day", "text": "Saturday evening.",
                                 "emitted_at": dt.datetime.now().astimezone().isoformat(),
                                 "day": {"at": "2026-12-05T23:30:00-08:00", "date": "2026-12-05", "part": "evening"}}
        got = []
        for when in ("2026-12-06T03:30:00-08:00", "2026-12-06T09:00:00-08:00", "2026-12-06T03:40:00-08:00"):
            monkeypatch.setattr(clock, "now", lambda when=when: dt.datetime.fromisoformat(when))
            phone = Phone()
            live.attached(phone)
            await live.send_held(phone)
            got.append([m["id"] for m in phone.got])
        return got

    assert asyncio.run(scenario()) == [["c1"], [], []]       # its evening (before 4 AM), then never again


def test_a_my_day_answer_after_midnight_is_still_that_evenings(monkeypatch):
    """W14 Day's correction: compare on day.at; a my-day answer's day.date is the calendar date, so at 0:30 it names
    the new day while the part of the day is still the evening before."""
    async def scenario():
        live = server.Live(server.Hub(None, None), Session.create("personal", "gregorovich", "private", "file"),
                           consented=True)
        live.held_cards["c1"] = {"type": "card", "id": "c1", "kind": "day", "text": "Added: coffee.",
                                 "emitted_at": dt.datetime.now().astimezone().isoformat(),
                                 "day": {"at": "2026-12-06T00:30:00-08:00", "date": "2026-12-06", "part": "evening"}}
        monkeypatch.setattr(clock, "now", lambda: dt.datetime.fromisoformat("2026-12-06T03:30:00-08:00"))
        sent = []

        class Phone:
            async def send(self, msg):
                sent.append(msg["id"])
                return True
        phone = Phone()
        live.attached(phone)
        await live.send_held(phone)
        return sent

    assert asyncio.run(scenario()) == ["c1"]
