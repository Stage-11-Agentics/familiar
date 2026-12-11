"""W16 Cellular: a phone that asks for Opus is heard whatever the server answers (PROTOCOL.md, `codec` on `start`,
"Audio frame"). Where the server can decode Opus (libopus loads, FAMILIAR_OPUS not off) the phone's frames go as
Opus; elsewhere (a cubesat without libopus) the server answers `pcm` and the phone sends PCM, as the 0.8 app does."""
import pytest
from harness import RATE, Room, pcm, turns

from familiar import opus

LINE = "The tide comes in at four."


@pytest.mark.room(stt=turns((0.5, 2.0, LINE)))
async def test_a_phone_that_asks_for_opus_is_heard(room: Room):
    async with room.phone() as phone:
        started = await phone.start(codec="opus")
        want = "opus" if opus.enabled() and opus.available() else "pcm"
        assert started["codec"] == want
        total, step = 3 * RATE, RATE // 2
        sound = pcm(0, total)
        for i in range(0, total, step):
            chunk = sound[2 * i: 2 * (i + step)]
            if want == "opus":
                await phone.ws.send_bytes(opus.pack(i, chunk))
            else:
                await phone.audio(i, chunk)
        phone.samples = total
        await phone.wait("ack", samples=total)
        await phone.heard(LINE)
