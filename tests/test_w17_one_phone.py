"""W17 one phone at a time (the Captain, Dec 3, 11:35 AM; Atin's Pixel beside his iPhone; the review of 4ccb68f): with
FAMILIAR_ONE_PHONE on, a start while another phone records is refused with words naming it. A phone counts as gone
only after PHONE_GONE_S away (or, after a restart, its audio that old), so a link blip, a reconnect or a restart never
hands its session to the phone that keeps trying; a start admitted marks the others before anything else runs; the
newest session wins whenever a phone comes back; an ended recording's upload (`ended`) is never refused and never takes
over; a hand-over keeps an old session's stop time and skips what it cannot read."""
import asyncio
import json
import os
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import protocol, server

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000, "accepts_end": True}
PIXEL = {"id": "pixel-0f3a", "name": "Pixel"}
SERVER_STOP = "stopped from the server"
SECOND = b"\x01\x00" * 16000


@pytest.fixture(autouse=True)
def one_phone(monkeypatch, tmp_path):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_ONE_PHONE", "on")


async def answer(ws, *types, wait=5):
    """The next message of one of `types` (an `error` included), skipping the rest."""
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), wait)
        if msg.get("type") in (*types, "error"):
            return msg


async def drain(ws, wait=0.8):
    """Every message type that arrives until `wait` s pass with none."""
    seen = []
    try:
        while True:
            seen.append((await asyncio.wait_for(ws.receive_json(), wait))["type"])
    except (asyncio.TimeoutError, TypeError):
        pass
    return seen


async def start(client, **fields):
    ws = await client.ws_connect("/ws")
    await ws.send_json({**START, **fields})
    return ws, await answer(ws, "started")


async def gone(hub, sid):
    for _ in range(500):
        if hub.live[sid].producer is None:
            return
        await asyncio.sleep(0.005)
    raise AssertionError("the producer never left")


async def away(hub, sid, seconds=61.0):
    """The phone of `sid` left and has been away `seconds` (its away clock set back)."""
    await gone(hub, sid)
    hub.live[sid].away_since -= seconds


async def until(check):
    for _ in range(250):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("never came to pass")


def folder(home, sid):
    (d,) = (home / "personal" / "sessions").glob(f"*/{sid}")
    return d


def meta_of(home, sid):
    return json.loads((folder(home, sid) / "session.json").read_text())


def logged(err, event):
    return [r for r in (json.loads(x) for x in err.splitlines() if x.startswith("{")) if r.get("event") == event]


def crash(hub):
    """The server dies: the kernel lets its holds go, nothing is finalized."""
    for live in hub.live.values():
        server.fsessions.release(live.hold)
        live.hold = None


def age(home, sid, seconds=61):
    """Its audio last written `seconds` ago."""
    old = time.time() - seconds
    os.utime(folder(home, sid) / "audio.pcm", (old, old))


def recording(hub):
    """The sessions that record now: live, a producer attached, not asked to end, not an upload."""
    return sorted(x.sid for x in hub.live.values() if x.producer is not None and not (
        x.stopping or x.stopped or x.meta.get("end_asked") or x.meta.get("ended")))


def run(scenario):
    async def main():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            return await scenario(hub, client)
    return asyncio.run(main())


@pytest.mark.parametrize("first, second, name", [({}, {"phone": PIXEL}, "iPhone"), ({"phone": PIXEL}, {}, "Pixel")])
def test_a_start_while_another_phone_records_is_refused_naming_it(first, second, name, capsys):
    async def scenario(hub, client):
        ws1, started = await start(client, **first)
        ws2, refused = await start(client, **second)
        closed = await ws2.receive()
        await ws1.close()
        return started["session_id"], refused, closed.type, len(hub.live)

    sid, refused, closed, live = run(scenario)
    other = PIXEL if name == "Pixel" else protocol.IPHONE
    assert refused == {"type": "error", "code": "phone_busy", "phone": other, "session_id": sid,
                       "message": f"Your {name} is recording. End it there first."}
    assert closed.name == "CLOSE" and live == 1
    (row,) = logged(capsys.readouterr().err, "phone_busy")
    assert (row["session"], row["other_phone"], row["refused"]) == (sid, other["id"], 1)


def test_a_phone_that_keeps_trying_is_logged_at_its_first_refusal_and_every_60th(capsys):
    link = {"since_start_ms": 900, "attempt_ms": 40}
    async def scenario(hub, client):
        ws1, a = await start(client, phone=PIXEL, link=link)
        for _ in range(server.BUSY_LOG_EVERY):
            ws, refused = await start(client, link=link)
            assert refused["code"] == "phone_busy"
            await ws.close()
        await ws1.close()

    run(scenario)
    err = capsys.readouterr().err
    assert [r["refused"] for r in logged(err, "phone_busy")] == [1, server.BUSY_LOG_EVERY]
    assert len(logged(err, "producer_link")) == 1, "a refused start logs no producer_link"


def test_a_phone_never_blocks_itself_and_the_switch_off_blocks_nobody(tmp_path):
    async def scenario(hub, client):
        ws1, a = await start(client, phone=PIXEL)
        ws2, b = await start(client, phone=PIXEL)                 # its End not yet through: the same phone again
        ws3, c = await start(client)                              # the Pixel records: the iPhone waits
        hub.one_phone = False
        ws4, d = await start(client, phone={"id": "pixel-other", "name": "Pixel 6"})
        for ws in (ws1, ws2, ws3, ws4):
            await ws.close()
        return a, b, c, d

    a, b, c, d = run(scenario)
    assert [x["type"] for x in (a, b)] == ["started", "started"]
    assert c["code"] == "phone_busy" and d["type"] == "started"
    assert meta_of(tmp_path, a["session_id"])["phone"] == PIXEL


def test_R1_a_blip_never_hands_the_session_to_the_phone_that_keeps_trying():
    """Fable's R1: the iPhone's link drops and is back in 0.3 s; the refused Pixel's retry lands in between."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        ws2, refused = await start(client, phone=PIXEL, start_id="pixel-1")
        await ws1.close()                                         # the blip begins
        await gone(hub, a["session_id"])
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")   # the Pixel's next try, inside the blip
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": a["session_id"], "accepts_end": True})
        return refused, b, await drain(back), hub.live[a["session_id"]].meta.get("end_asked")

    refused, b, seen, asked = run(scenario)
    assert refused["code"] == "phone_busy" and b["code"] == "phone_busy"
    assert "resumed" in seen and "end" not in seen and not asked


def test_R3_a_phone_swapping_links_is_not_away():
    """Fable's R3: the iPhone reconnects while the server still closes its old link (`producer` is None meanwhile)."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        live = hub.live[a["session_id"]]
        gate = asyncio.Event()
        old_close = live.producer.close

        async def slow_close(code=1000):                          # a dead link: its close is never answered
            await gate.wait()
            await old_close(code=code)
        live.producer.close = slow_close
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": a["session_id"], "accepts_end": True})
        await until(lambda: live.producer is None)
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")
        gate.set()
        return b, await drain(back)

    b, seen = run(scenario)
    assert b["code"] == "phone_busy" and "end" not in seen


def test_R4_after_a_restart_the_phone_that_records_keeps_its_session_and_60_s_on_the_other_takes_over(tmp_path):
    """Fable's R4: the keeper restarts the server and the refused Pixel's retry reaches it before the iPhone's resume.
    Its audio is fresh: refused. With the iPhone's audio a minute old the Pixel goes ahead, the session is sealed, and
    the iPhone's return sends the rest and ends."""
    async def before(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        crash(hub)
        return a["session_id"]

    sid = run(before)

    async def after(hub, client):
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid, "accepts_end": True})
        seen = await drain(back)
        crash(hub)
        return b, seen

    b, seen = run(after)
    assert b["code"] == "phone_busy" and b["session_id"] == sid
    assert "resumed" in seen and "end" not in seen
    age(tmp_path, sid)                                            # the iPhone left a minute ago, then a restart
    audio = folder(tmp_path, sid) / "audio.pcm"

    async def later(hub, client):
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-2")
        sealed = meta_of(tmp_path, sid)
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid, "accepts_end": True})
        resumed = await answer(back, "resumed")
        end = await answer(back, "end")
        await back.send_bytes(protocol.pack_frame(resumed["next_sample"], SECOND))
        await answer(back, "ack")
        await back.send_json({"type": "stop"})
        stopped = await answer(back, "stopped")
        return b, sealed, end, stopped, recording(hub)

    b, sealed, end, stopped, still = run(later)
    assert b["type"] == "started" and sealed["end_asked"]["reason"] == SERVER_STOP
    assert end["session_id"] == sid and stopped["reason"] == SERVER_STOP
    assert audio.stat().st_size == 4 * 16000 and still == [b["session_id"]]


def test_a_phone_gone_60_s_is_asked_to_end_before_the_new_start_is_answered_and_still_sends_its_tail(tmp_path, capsys):
    async def scenario(hub, client):
        ws1, a = await start(client)                              # the iPhone records ...
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        await ws1.close()                                         # ... and walks out of range, recording on
        await away(hub, a["session_id"], 59)
        ws2, early = await start(client, phone=PIXEL)             # 59 s: still its phone's
        hub.live[a["session_id"]].away_since -= 2
        ws2, b = await start(client, phone=PIXEL)                 # 61 s: gone
        asked_at_answer = bool(hub.live[a["session_id"]].meta.get("end_asked"))
        back = await client.ws_connect("/ws")                     # the iPhone returns with what it recorded
        await back.send_json({"type": "resume", "session_id": a["session_id"], "accepts_end": True})
        resumed = await answer(back, "resumed")
        end = await answer(back, "end")
        await back.send_bytes(protocol.pack_frame(16000, b"\x02\x00" * 16000))
        await answer(back, "ack")
        await back.send_json({"type": "stop"})
        stopped = await answer(back, "stopped")
        await ws2.close()
        return a["session_id"], early, b, asked_at_answer, resumed, end, stopped

    sid, early, b, asked, resumed, end, stopped = run(scenario)
    assert early["code"] == "phone_busy" and b["type"] == "started" and asked
    assert resumed["next_sample"] == 16000
    assert end == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
    assert stopped == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
    assert (folder(tmp_path, sid) / "audio.pcm").stat().st_size == 2 * 32000   # nothing it recorded was lost
    (row,) = logged(capsys.readouterr().err, "phone_took_over")
    assert (row["session"], row["by"], row["state"]) == (sid, b["session_id"], "asked")


@pytest.mark.parametrize("stop", ["crash", "shutdown"])
def test_V1_after_a_graceful_restart_the_refused_phone_saying_hello_first_is_still_refused(stop, tmp_path):
    """The verifier's V1: the iPhone records, the Pixel is refused, and the server restarts, by a crash or as a deploy
    or the keeper stops it (SIGTERM: `Hub.shutdown` finalizes the session, `stopped_at` set). The Pixel's retry reaches
    the new server first: the iPhone's audio is seconds old, so it still records, and its resume is never ended."""
    async def first(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        ws2, refused = await start(client, phone=PIXEL, start_id="pixel-1")
        assert refused["code"] == "phone_busy"
        if stop == "shutdown":
            await hub.shutdown()                          # what serve() does on SIGTERM
        else:
            crash(hub)
        return a["session_id"]

    sid = run(first)
    assert (meta_of(tmp_path, sid).get("stopped_at") is not None) == (stop == "shutdown")

    async def second(hub, client):
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid, "accepts_end": True})
        return b, await drain(back)

    b, seen = run(second)
    assert b["code"] == "phone_busy" and b["session_id"] == sid
    assert "resumed" in seen and "end" not in seen and not meta_of(tmp_path, sid).get("end_asked")


def test_V5_an_ended_upload_reattached_by_its_start_id_from_disk_keeps_ended(tmp_path):
    """The verifier's V5: the iPhone's `started` was lost, the server crashed, and the recording was ended offline; its
    upload's start (`start_id`, `ended`) revives the session from disk. It stays an upload: the Pixel's start goes
    ahead and the upload is not asked to end."""
    async def first(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        crash(hub)
        return a["session_id"]

    sid = run(first)

    async def second(hub, client):
        up = await client.ws_connect("/ws")
        await up.send_json({**START, "start_id": "iphone-1", "ended": True})
        st = await answer(up, "started")
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")
        return st, b, hub.live[sid].meta.get("ended"), await drain(up, 0.5)

    st, b, kept, seen = run(second)
    assert st["session_id"] == sid and kept is True
    assert b["type"] == "started" and "end" not in seen


@pytest.mark.parametrize("how", ["resume", "start_id"])
def test_R2_a_return_racing_a_start_never_leaves_two_phones_recording(how):
    """Fable's R2 and Astra's first interleaving: the iPhone (gone a minute) comes back at the moment the Pixel starts,
    by `resume` or by its start repeated with its start_id. Whichever lands first, one phone records."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.close()
        await away(hub, a["session_id"])
        pixel = await client.ws_connect("/ws")
        back = await client.ws_connect("/ws")
        hello = ({"type": "resume", "session_id": a["session_id"], "accepts_end": True} if how == "resume"
                 else {**START, "start_id": "iphone-1"})
        await asyncio.gather(pixel.send_json({**START, "phone": PIXEL, "start_id": "pixel-1"}), back.send_json(hello))
        b = await answer(pixel, "started")
        seen = await drain(back)
        return b, seen, recording(hub)

    b, seen, still = run(scenario)
    assert len(still) == 1, still
    if b["type"] == "started":
        assert "end" in seen and still == [b["session_id"]]
    else:
        assert b["code"] == "phone_busy" and "end" not in seen


@pytest.mark.parametrize("how", ["resume", "start_id"])
def test_a_session_revived_from_disk_during_the_start_is_weighed_after_it(how, tmp_path):
    """Astra's second interleaving: after a restart, the iPhone's return revives its session from disk while the
    Pixel's start reads the disk; the start decides after that read, so one phone records."""
    async def before(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(ws1, "ack")
        crash(hub)
        return a["session_id"]

    sid = run(before)
    age(tmp_path, sid)

    async def after(hub, client):
        reading = asyncio.Event()
        real = server.fsessions.recent_open
        loop = asyncio.get_running_loop()

        def slow_read(*args):
            rows = real(*args)
            loop.call_soon_threadsafe(reading.set)
            time.sleep(0.3)                                       # the iPhone's return is taken meanwhile
            return rows
        server.fsessions.recent_open = slow_read
        try:
            pixel = await client.ws_connect("/ws")
            await pixel.send_json({**START, "phone": PIXEL, "start_id": "pixel-1"})
            await reading.wait()
            back = await client.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": sid, "accepts_end": True} if how == "resume"
                                 else {**START, "start_id": "iphone-1"})
            b = await answer(pixel, "started")
            seen = await drain(back)
        finally:
            server.fsessions.recent_open = real
        return b, seen, recording(hub)

    b, seen, still = run(after)
    assert len(still) == 1, still
    assert b["code"] == "phone_busy" and "end" not in seen       # its phone came back first: it keeps recording


def test_a_session_finalizing_as_the_start_comes_is_asked_to_end_when_its_phone_returns(tmp_path):
    """Astra's third interleaving: the grace period ends the iPhone's session as the Pixel starts; reopened by its
    phone's return, it is asked to end, since the Pixel's newer session records."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.close()
        await away(hub, a["session_id"], 1800)
        age(tmp_path, a["session_id"], 1800)
        finalizing = asyncio.ensure_future(hub.live[a["session_id"]].finalize(server.GRACE_REASON))
        await asyncio.sleep(0)
        ws2, b = await start(client, phone=PIXEL)
        await finalizing
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": a["session_id"], "accepts_end": True})
        seen = await drain(back)
        return b, seen, recording(hub)

    b, seen, still = run(scenario)
    assert b["type"] == "started" and seen[:2] == ["resumed", "end"] and still == [b["session_id"]]


def test_an_ended_recordings_upload_is_never_refused_never_takes_over_and_never_blocks(tmp_path):
    """Astra's ended upload (End, or a relaunch, before the server named the recording): the Pixel records; the
    iPhone's upload comes in a Pixel blip a minute long; the Pixel is not asked to end, and both keep all their audio.
    While the upload sends, the Pixel's own start is not refused."""
    async def scenario(hub, client):
        ws1, p = await start(client, phone=PIXEL, start_id="pixel-1")
        await ws1.close()
        await away(hub, p["session_id"])
        up, u = await start(client, start_id="iphone-ended", ended=True)
        back = await client.ws_connect("/ws")                     # the Pixel's link is back
        await back.send_json({"type": "resume", "session_id": p["session_id"], "accepts_end": True})
        pixel_seen = await drain(back)
        ws3, mine = await start(client, phone={"id": "pixel-2", "name": "Pixel 6"})   # the upload blocks no one
        await ws3.close()
        await up.send_bytes(protocol.pack_frame(0, SECOND))
        await answer(up, "ack")
        await up.send_json({"type": "stop"})
        done = await answer(up, "stopped")
        return u, pixel_seen, mine, done, meta_of(tmp_path, p["session_id"]), meta_of(tmp_path, u["session_id"])

    u, pixel_seen, mine, done, pixel_meta, upload_meta = run(scenario)
    assert u["type"] == "started" and "end" not in pixel_seen and not pixel_meta.get("end_asked")
    assert mine["code"] == "phone_busy"                           # the Pixel records: only the upload went ahead
    assert done["type"] == "stopped" and upload_meta["ended"] is True


def test_a_session_ended_on_its_phone_and_resumed_to_send_the_rest_never_blocks_a_start(tmp_path):
    """Astra's normal End: the iPhone ends offline, then resumes with `ended` to send the rest; the Pixel starting
    meanwhile goes ahead and is never asked to end."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.close()
        await gone(hub, a["session_id"])
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": a["session_id"], "accepts_end": True, "ended": True})
        resumed = await answer(back, "resumed")
        ws2, b = await start(client, phone=PIXEL, start_id="pixel-1")
        await back.send_bytes(protocol.pack_frame(resumed["next_sample"], SECOND))
        await answer(back, "ack")
        await back.send_json({"type": "stop"})
        done = await answer(back, "stopped")
        return b, done, await drain(ws2, 0.5), meta_of(tmp_path, a["session_id"])

    b, done, pixel_seen, kept = run(scenario)
    assert b["type"] == "started" and done["type"] == "stopped" and "end" not in pixel_seen
    assert kept["ended"] is True


def test_R5_a_hand_over_keeps_an_old_sessions_stop_time(tmp_path):
    """Fable's R5: an iPhone session the grace period closed is sealed by the Pixel's start, its stop time kept."""
    async def scenario(hub, client):
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.close()
        await gone(hub, a["session_id"])
        await hub.live[a["session_id"]].finalize(server.GRACE_REASON)
        before = meta_of(tmp_path, a["session_id"])
        await asyncio.sleep(1.1)
        ws2, b = await start(client, phone=PIXEL)
        return a["session_id"], before, meta_of(tmp_path, a["session_id"])

    sid, before, after = run(scenario)
    assert after["stopped_at"] == before["stopped_at"] and after["spend"] == before["spend"]
    assert after["end_asked"]["reason"] == SERVER_STOP
    stops = [e for e in map(json.loads, (folder(tmp_path, sid) / "events.jsonl").read_text().splitlines())
             if e.get("kind") == "stopped"]
    assert stops[-1]["at"] == before["stopped_at"]                     # the seal's row says the same stop time


def test_a_session_that_cannot_be_read_is_skipped_and_named_and_the_others_still_handed_over(tmp_path, capsys):
    """Fable's 5: one unreadable events.jsonl stopped the whole hand-over, silently."""
    async def scenario(hub, client):
        ws0, bad = await start(client, start_id="iphone-0")
        await ws0.close()
        await gone(hub, bad["session_id"])
        await hub.live[bad["session_id"]].finalize(server.GRACE_REASON)
        with open(folder(tmp_path, bad["session_id"]) / "events.jsonl", "a") as f:
            f.write("{not json\n")
        ws1, a = await start(client, start_id="iphone-1")
        await ws1.close()
        await away(hub, a["session_id"])
        ws2, b = await start(client, phone=PIXEL)
        return bad["session_id"], a["session_id"], b, hub.live[a["session_id"]].meta.get("end_asked")

    bad, sid, b, asked = run(scenario)
    assert b["type"] == "started" and asked
    err = capsys.readouterr().err
    assert [r["session"] for r in logged(err, "phone_scan_skipped")] == [bad]
    assert not meta_of(tmp_path, bad).get("end_asked")


@pytest.mark.parametrize("phone", [None, "Pixel", {"id": "pixel"}, {"id": "", "name": "Pixel"},
                                   {"id": "a b", "name": "Pixel"}, {"id": "p", "name": "  "},
                                   {"id": "p", "name": "x" * 41}, {"id": 7, "name": "Pixel"}])
def test_a_phone_that_is_not_id_and_name_is_a_bad_message(phone):
    refused = protocol.validate_start({**START, "phone": phone})
    assert refused["code"] == "bad_message" and "phone" in refused["message"]


def test_ended_is_true_or_false_and_a_phone_is_kept_as_named_trimmed_and_the_old_app_is_the_iphone():
    assert protocol.validate_start({**START, "ended": "yes"})["code"] == "bad_message"
    assert protocol.validate_start({**START, "ended": False}) is None
    assert protocol.validate_start({**START, "phone": {"id": "p-1", "name": " Pixel ", "extra": 1}}) is None
    assert protocol.phone_of({"phone": {"id": "p-1", "name": " Pixel ", "extra": 1}}) == {"id": "p-1", "name": "Pixel"}
    assert protocol.phone_of({}) == {"id": "iphone", "name": "iPhone"}


@pytest.mark.parametrize("value, on", [("on", True), ("off", False), ("", False), ("ON", True)])
def test_the_switch_reads_on_and_off_and_stops_serve_on_anything_else(value, on, monkeypatch):
    monkeypatch.setenv("FAMILIAR_ONE_PHONE", value)
    assert server.one_phone_on() is on
    monkeypatch.setenv("FAMILIAR_ONE_PHONE", "sometimes")
    with pytest.raises(ValueError, match="FAMILIAR_ONE_PHONE"):
        server.one_phone_on()
