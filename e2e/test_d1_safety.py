"""Day one's fix (Dec 5): a safety card the quick listener writes never reaches the phone by itself. The deeper writer
reads it with the last ten minutes of transcript and shows it only for a clear, present danger (PROTOCOL.md, Safety
cards). Every line here is made up."""
import json

import pytest
from harness import COMPOSER, DECIDER, Room, turns

CHECK = "[familiar: a safety check]"
CRISIS = json.dumps({"kind": "comment", "text": "Someone may be hurt: dial 911 and ask for an ambulance.",
                     "safety": True})
STORY = turns((0.5, 6.5, "Back in 2009 my brother crashed on the coast road."),
              (7.0, 12.5, "We sat up all night at the hospital, waiting for news."),
              (13.0, 19.0, "He was fine in the end, and we laugh about it now."))
DANGER = turns((0.5, 6.5, "Wait, Dana just fell off the stage."),
               (7.0, 12.5, "Call 911, she collapsed and she's not breathing."),
               (13.0, 19.0, "Somebody help, she is not moving at all."))


@pytest.mark.room(stt=STORY, replies={CHECK: json.dumps({"show": False, "why": "a story about the past"}),
                                      "coast road": CRISIS})
async def test_a_safety_card_over_a_story_about_the_past_is_never_shown(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        done = await phone.wait("listener", state="done")
        await phone.never("card", 0.5)
        await phone.stop()
    assert (done["outcome"], done["held"], done["card_id"]) == ("held", "safety", None)
    assert [(r["trigger"], r["step"], r["model"]) for r in room.rows("requests")] == [
        ("pause", "decide", DECIDER), ("pause", "safety", COMPOSER)]
    assert ("decide", "safety") in [(u["step"], u["reason"]) for u in room.rows("unshown")]
    assert room.rows("cards") == []
    check = room.model.asked(CHECK)
    assert len(check) == 1 and "coast road" in json.dumps(check[0]["messages"])


@pytest.mark.room(stt=DANGER, replies={CHECK: json.dumps({"show": True, "why": "she collapsed in the room now"}),
                                       "fell off the stage": CRISIS})
async def test_a_safety_card_over_a_clear_present_danger_shows_once_the_writer_says_yes(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(20.0)
        card = await phone.wait("card")
        await phone.stop()
    assert (card["kind"], card["text"]) == ("comment", "Someone may be hurt: dial 911 and ask for an ambulance.")
    assert [(r["step"], r["card_id"]) for r in room.rows("requests")] == [("decide", card["id"]), ("safety", None)]
