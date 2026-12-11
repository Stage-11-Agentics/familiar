"""The Mixer's phone (w20; PROTOCOL.md, "The iPhone app", the Mixer) against a server without FAMILIAR_MIXER, as the
live server was when the phone build shipped: the phone sends its live lever set whole (`prefs` with `spacing`,
`writer`, `angle` and `spoken` beside `cards` and `deep`, then `decide`) after the first `status` and at START TALK and
END. The server takes `cards` and `deep` as before, keeps none of the rest, answers no error, and the session goes on:
the room is heard, talk mode comes and goes, the session ends."""
import datetime as dt

import pytest
from harness import Room, turns

MIXER_KEYS = ("spacing", "writer", "angle", "spoken")
CONVERSATION = {"cards": "more", "deep": "fewer", "spacing": 40, "writer": "haiku", "spoken": "ask"}
TALK = {"cards": "fewer", "deep": "off", "spacing": 240, "writer": "opus", "spoken": "never",
        "angle": {"facts": 20, "insight": 50, "disagree": 30}}


def tapped() -> str:
    """A tap's own time, as the phone sends it with a `mode` message (`at`)."""
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


@pytest.mark.room(stt=turns((0.5, 2.0, "The orchard by the river was planted in 1911."),
                            (3.5, 5.0, "The speaker says the old trees still fruit every autumn.")))
async def test_the_mixers_whole_set_leaves_a_server_without_the_mixer_as_it_was(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.wait("status")
        mark = phone.mark()
        await phone.send(type="prefs", **CONVERSATION)
        await phone.send(type="decide", by="both")
        await phone.hear(2.5)
        await phone.heard("The orchard by the river was planted in 1911.")
        # START TALK: the talk set goes live, then the tap.
        await phone.send(type="prefs", **TALK)
        await phone.send(type="decide", by="model")
        await phone.send(type="mode", mode="talk", at=tapped())
        await phone.wait("event", since=mark, kind="mode", mode="talk")
        await phone.hear(3.0)
        await phone.heard("The speaker says the old trees still fruit every autumn.")
        # END: the conversation's set again.
        await phone.send(type="prefs", **CONVERSATION)
        await phone.send(type="decide", by="both")
        await phone.send(type="mode", mode="casual", at=tapped())
        await phone.wait("event", since=mark, kind="mode", mode="casual")
        statuses = phone.all("status", since=mark)
        await phone.never("error", since=mark)
        await phone.stop()
    assert statuses and not [s for s in statuses if "spend" in s], "a server without the Mixer sent `spend`"
    prefs = [e for e in room.rows("events") if e["kind"] == "prefs"]
    assert [{k: e[k] for k in ("cards", "deep") if k in e} for e in prefs] == [
        {"cards": "more", "deep": "fewer"}, {"cards": "fewer", "deep": "off"}, {"cards": "more", "deep": "fewer"}]
    assert not [e for e in prefs if set(MIXER_KEYS) & set(e)], f"a Mixer key reached an event: {prefs}"
    meta = room.meta()
    assert (meta["cards"], meta["deep"]) == ("more", "fewer")
    assert not set(MIXER_KEYS) & set(meta), f"a Mixer key reached session.json: {sorted(meta)}"
