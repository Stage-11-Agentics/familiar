"""(w12) One session at a time, seen and ended from the server: `familiar sessions` and `familiar stop` against a live
session, the server's `end` reaching the phone, and the session ending with every sample the phone recorded
(PROTOCOL.md, "One session at a time")."""
import asyncio
import json
from urllib.parse import urlsplit

import pytest
from harness import RATE, Room, pcm

SERVER_STOP = "stopped from the server"
GRACE_CLOSED = "closed by the server; reopens if its phone returns"


async def states(room: Room) -> dict[str, str]:
    """`familiar sessions --json`, as run on the server's machine: each listed session's state."""
    done = await asyncio.to_thread(room.familiar, "sessions", "--json")
    assert done.returncode == 0, done.stderr
    return {r["session_id"]: r["state"] for r in map(json.loads, done.stdout.splitlines())}


async def familiar_stop(room: Room, sid: str):
    return await asyncio.to_thread(room.familiar, "stop", sid, "--port", str(urlsplit(room.url).port))


async def test_familiar_stop_asks_the_phone_to_end_and_the_session_keeps_all_it_recorded(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start(accepts_end=True))["session_id"]
        await phone.hear(1.0)
        assert (await states(room))[sid] == "recording"
        unsent = pcm(phone.samples, 2 * RATE)                 # recorded on the phone with no link, not yet sent
        stop = asyncio.ensure_future(familiar_stop(room, sid))
        end = await phone.wait("end")
        assert end == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
        assert room.meta()["end_asked"]["reason"] == SERVER_STOP
        assert (await states(room))[sid] == "finishing"
        await phone.audio(phone.samples, unsent)            # the phone ends: what it recorded goes up, then `stop`
        phone.samples += 2 * RATE
        await phone.wait("ack", samples=phone.samples)
        stopped = await phone.stop()
        assert stopped == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
        done = await stop
    assert done.returncode == 0 and f"Stopped {sid} at " in done.stdout and "sent all it recorded" in done.stdout
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 3 * RATE)
    events = [(e["kind"], e.get("reason")) for e in room.rows("events")]
    assert ("end_asked", SERVER_STOP) in events and events[-1] == ("stopped", SERVER_STOP)
    assert sid not in await states(room)

    async with room.phone() as phone:                        # (w12) its `stopped` was lost: the phone comes back
        await phone.send(type="resume", session_id=sid, accepts_end=True)
        resumed = await phone.wait("resumed")
        stopped = await phone.wait("stopped")
        assert phone.seen.index(stopped) == phone.seen.index(resumed) + 1, "it was reopened"
        assert stopped == {"type": "stopped", "session_id": sid, "reason": SERVER_STOP}
    assert len(room.rows("events")) == len(events) and sid not in await states(room)


@pytest.mark.room(grace=1.0)
async def test_a_session_whose_phone_never_returned_is_listed_sealed_and_takes_its_tail_later(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start(accepts_end=True))["session_id"]
        await phone.hear(1.0)
        await phone.drop()                                   # out of range, recording on
    for _ in range(100):                                     # the grace period runs out: the server closes it
        if room.meta().get("stopped_at"):
            break
        await asyncio.sleep(0.1)
    assert (await states(room))[sid] == GRACE_CLOSED
    done = await familiar_stop(room, sid)
    assert done.returncode == 0 and f"Sealed {sid}" in done.stdout
    assert sid not in await states(room)

    async with room.phone() as phone:                        # the phone finds signal: asked to end at once
        await phone.send(type="resume", session_id=sid, accepts_end=True)
        resumed = await phone.wait("resumed")
        end = await phone.wait("end")
        assert phone.seen.index(end) == phone.seen.index(resumed) + 1, "something came between `resumed` and `end`"
        assert (await states(room))[sid] == "finishing"
        phone.samples = resumed["next_sample"]
        await phone.hear(2.0)                                # what it recorded while away
        assert (await phone.stop())["reason"] == SERVER_STOP
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 3 * RATE)
    assert room.rows("events")[-1]["reason"] == SERVER_STOP and room.meta()["stopped_at"]
    assert sid not in await states(room)


async def test_a_session_a_crash_left_open_is_listed_as_held_by_no_server(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(1.0)
    room.kill()                                              # as a crash: nothing finalized
    assert (await states(room))[sid] == "open on disk; no server holds it"
    room.serve()
    async with room.phone() as phone:
        await phone.resume(sid)
        await phone.hear(1.0)
        assert (await states(room))[sid] == "recording"      # held by the server it came back to
        await phone.stop()
    assert sid not in await states(room)
