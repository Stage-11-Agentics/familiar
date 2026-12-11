"""(w20) The Mixer, end to end: the phone's `prefs` carry card spacing and spoken lines (PROTOCOL.md, `prefs`,
`status`), and the real listener, asking the fake model, keeps to them while the mode stays the conversation's."""
import json

import pytest
from harness import Room, reply, turns

LINE = "Ask her who pressed the first cider."
GARDEN = turns((0.5, 6.5, "My grandmother planted the garden on the hill."),
               (7.0, 12.5, "She kept bees between the old rows."),
               (13.0, 19.0, "Every autumn the whole street came to press cider."),
               (21.0, 67.0, "The lighthouse stands where the river meets the sea, and its lamp was lit by hand."))


@pytest.mark.room(stt=GARDEN, env={"FAMILIAR_MIXER": "on"},
                  replies={"press cider": reply("say", LINE),
                           "lighthouse stands": reply("comment", "Ask who tends the lamp now.")})
async def test_spoken_never_shows_a_line_to_say_as_a_card_and_his_spacing_holds_the_next_card(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="prefs", spacing=240, spoken="never")
        await phone.wait("event", kind="prefs", spacing=240, spoken="never")
        await phone.hear(20.0)
        said = await phone.wait("listener", state="done", outcome="card")   # (Dec 5) `never` keeps nothing back
        await phone.hear(48.0)
        held = await phone.wait("listener", state="done", held="card_gap")
        status = phone.all("status")[-1]
        await phone.stop()
    assert phone.all("proposal") == [] and [(c["kind"], c["text"], c["would_say"]) for c in phone.all("card")] == [
        ("comment", LINE, True)]
    assert said["card_id"] == phone.all("card")[0]["id"]
    assert [e for e in room.rows("events") if e["kind"] in ("proposal_closed", "speak")] == []
    assert room.rows("proposals") == []
    assert held["outcome"] == "held" and [(u["reason"], u["trigger"]) for u in room.rows("unshown")] == [
        ("card_gap", "interval")]
    logged = [json.loads(x) for x in room.log().splitlines() if x.startswith("{")]
    assert [x["gap_s"] for x in logged if x.get("event") == "reply" and x.get("held") == "card_gap"] == [240.0]
    assert status["mode"] == "casual" and set(status["spend"]) == {"usd", "usd_per_hour"}
    meta = room.meta()
    assert (meta["spacing"], meta["spoken"], meta["mode"]) == (240, "never", "casual")
