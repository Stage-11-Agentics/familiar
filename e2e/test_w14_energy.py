"""W14 Energy: the room's energy, a level and a word every few minutes of talk, and his more or less (PROTOCOL.md,
"The room's energy"). Readings every 30 s of talk here, so a scenario streams a minute of room in a moment."""
import json

import pytest
from harness import Room, turns

TALK = turns(*[(float(t), t + 2.0, "and then we walked the whole orchard twice") for t in range(0, 120, 2)])
ENERGY = {"FAMILIAR_ENERGY": "live", "FAMILIAR_ENERGY_EVERY": "30", "FAMILIAR_ENERGY_WINDOW": "30",
          "FAMILIAR_ENERGY_SHADOW": "off"}
LIVELY_6 = {"You read the energy of a room": json.dumps({"level": 6, "word": "lively"})}


@pytest.mark.room(stt=TALK, listener="off", replies=LIVELY_6, env=ENERGY)
async def test_the_rooms_energy_comes_every_few_minutes_of_talk_never_as_a_card(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(31.0)
        first = await phone.wait("energy")
        await phone.hear(30.0)
        second = await phone.wait("energy", id="en2")
        await phone.stop()
    assert (first["id"], first["level"], first["word"], first["audio_end"]) == ("en1", 6, "lively", 30.0)
    assert second["audio_end"] - first["audio_end"] >= 30.0
    assert not room.rows("cards") and not room.rows("requests")
    assert len(room.model.asked("You read the energy of a room")) == 2


@pytest.mark.room(stt=TALK, listener="off", replies=LIVELY_6, env=ENERGY)
async def test_his_more_raises_the_next_reading(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(31.0)
        await phone.wait("energy", id="en1")
        await phone.send(type="energy_feedback", id="en1", feedback="more", ref="more-1")
        await phone.wait("event", kind="energy_feedback", ref="more-1")
        await phone.hear(30.0)
        second = await phone.wait("energy", id="en2")
        await phone.stop()
    assert (second["level"], second["raw_level"], second["offset"]) == (7, 6.0, 1.0)
