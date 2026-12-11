"""(w17) One phone at a time (FAMILIAR_ONE_PHONE, on in serve.sh): Atin's Pixel beside his iPhone. A start while the
other phone records is refused with words naming it, and still is through a link blip; once that phone has been away
PHONE_GONE_S (60 s; 2 s here), the new start goes ahead, the old session is asked to end before it is answered, and
still takes everything its phone recorded when it comes back. An ended recording's upload (`ended`) is never refused
and never ends the phone that records (PROTOCOL.md, "One phone at a time")."""
import asyncio
import json

import pytest
from harness import RATE, Room, pcm

SERVER_STOP = "stopped from the server"
PIXEL = {"id": "pixel-e2e", "name": "Pixel"}
ON = {"FAMILIAR_ONE_PHONE": "on"}
GONE = 2.0


async def states(room: Room) -> dict[str, str]:
    done = await asyncio.to_thread(room.familiar, "sessions", "--json")
    assert done.returncode == 0, done.stderr
    return {r["session_id"]: r["state"] for r in map(json.loads, done.stdout.splitlines())}


def audio_of(room: Room, sid: str) -> bytes:
    (folder,) = (room.home / "personal" / "sessions").glob(f"*/{sid}")
    return (folder / "audio.pcm").read_bytes()


async def refused(room: Room, sid: str, name: str = "iPhone", **fields) -> None:
    async with room.phone(raw=True) as other:
        await other.send(type="start", realm="personal", mode="casual", input="e2e", sample_rate=RATE,
                         accepts_end=True, **fields)
        said = await other.expect("error")
        assert (said["code"], said["session_id"]) == ("phone_busy", sid)
        assert said["message"] == f"Your {name} is recording. End it there first."
        assert (await other.next())["type"] == "__closed__"


@pytest.mark.room(env=ON, phone_gone=GONE)
async def test_a_second_phone_waits_through_a_blip_and_takes_over_once_the_first_is_gone(room: Room):
    async with room.phone() as iphone:                       # the iPhone app as it is (0.8): it names no phone
        sid = (await iphone.start(accepts_end=True))["session_id"]
        await iphone.hear(1.0)
        await refused(room, sid, phone=PIXEL)
        away = pcm(iphone.samples, RATE)                    # it walks out of range, recording on
        await iphone.drop()
    await refused(room, sid, phone=PIXEL)                    # the Pixel's next try, in the blip: still the iPhone's
    await asyncio.sleep(GONE + 0.2)

    async with room.phone() as pixel:
        mine = (await pixel.start(accepts_end=True, phone=PIXEL))["session_id"]
        assert (await states(room))[sid] == "end asked"     # asked before the Pixel was answered
        await pixel.hear(1.0)

        async with room.phone() as iphone:                   # the iPhone finds signal: it is asked to end at once
            await iphone.send(type="resume", session_id=sid, accepts_end=True)
            resumed = await iphone.wait("resumed")
            assert await iphone.wait("end") == {"type": "end", "session_id": sid, "reason": SERVER_STOP}
            await iphone.audio(resumed["next_sample"], away)
            await iphone.wait("ack", samples=2 * RATE)
            assert (await iphone.stop())["reason"] == SERVER_STOP
        await pixel.never("end")
        assert (await pixel.stop())["session_id"] == mine

    assert audio_of(room, sid) == pcm(0, 2 * RATE)          # nothing the iPhone recorded was lost
    assert audio_of(room, mine) == pcm(0, RATE)
    assert await states(room) == {}
    assert '"phone_busy"' in room.log() and '"phone_took_over"' in room.log()


@pytest.mark.room(env=ON, phone_gone=GONE)
async def test_an_ended_recordings_upload_never_ends_the_phone_that_records(room: Room):
    """Astra's ended upload: the iPhone recorded and ended offline; the Pixel records; the Pixel's link drops past
    PHONE_GONE_S while the iPhone's upload goes through; the Pixel comes back recording, and both keep all their
    audio."""
    async with room.phone() as pixel:
        mine = (await pixel.start(accepts_end=True, phone=PIXEL))["session_id"]
        await pixel.hear(1.0)
        await pixel.drop()
    await asyncio.sleep(GONE + 0.2)

    async with room.phone() as upload:                       # the iPhone's ended recording, sent at last
        ended = (await upload.start(accepts_end=True, ended=True))["session_id"]
        await upload.hear(2.0)
        assert (await upload.stop())["session_id"] == ended

    async with room.phone() as pixel:                        # the Pixel's link is back: it records on
        resumed = await pixel.resume(mine)
        assert resumed["next_sample"] == RATE
        await pixel.hear(1.0)
        await pixel.never("end", seconds=0.5)
        assert (await pixel.stop())["session_id"] == mine

    assert audio_of(room, ended) == pcm(0, 2 * RATE)
    assert audio_of(room, mine) == pcm(0, 2 * RATE)
    assert '"phone_took_over"' not in room.log()
