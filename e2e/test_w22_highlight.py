"""(w22 H1) HIGHLIGHT, the server (PROTOCOL.md, "Day 2 (w22)", H): one press keeps the minute before the tap, widened
back to the line under way then, plus the line under way at the tap. A quiet `mark` card confirms it at once, and the
deeper look's card follows, threaded under it by the press's id, with his deeper cards turned off. Off the record a
press keeps nothing, and its card says so once he is back."""
import datetime as dt
import json

import pytest
from harness import RATE, Room, turns

POINT = json.dumps({"facet": "point", "text": "Nobody has said who redraws the plot lines after a flood moves them."})
LINES = turns((5.0, 12.0, "Wren Ito: We started with the orchard data."),
              (25.0, 35.0, "Dana Reyes: The plots were never mapped twice."),      # under way a minute before the tap
              (40.0, 50.0, "Wren Ito: So the yields cannot be compared."),
              (86.0, 97.0, "Dana Reyes: Unless the river moved the boundary."),    # under way at the tap (90 s),
              (98.0, 100.0, "Wren Ito: It did, in 1911."))                         # 7 s on; and one after it
KEPT = ["Dana Reyes: The plots were never mapped twice.", "Wren Ito: So the yields cannot be compared.",
        "Dana Reyes: Unless the river moved the boundary."]


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


@pytest.mark.room(stt=LINES, replies={"<atin_highlighted": POINT}, env={"FAMILIAR_DEEP": "on"})
async def test_a_press_keeps_the_last_minute_and_the_deeper_look_writes_about_it_with_its_cards_off(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.send(type="prefs", deep="off")
        await phone.hear(90.0)
        await phone.heard("Wren Ito: So the yields cannot be compared.")
        mark = phone.mark()
        await phone.send(type="highlight", id="h1", at=now(), sample=90 * RATE, via="phone")
        confirmed = await phone.wait("card", kind="mark", since=mark)
        await phone.hear(11.0)                          # the phone records on: the line under way at the tap is final
        deeper = await phone.wait("card", deep=True, highlight="h1", since=mark)
        again = phone.mark()
        await phone.send(type="highlight", id="h1", at=now(), sample=90 * RATE)   # sent again: its card again
        repeat = await phone.wait("card", kind="mark", highlight="h1", since=again)
        await phone.stop()
    assert repeat == confirmed
    assert confirmed["text"].startswith("Highlighted ") and confirmed["text"].endswith(" · the last minute")
    assert confirmed["highlight"] == "h1" and set(confirmed["span"]) == {"from", "to"}
    assert deeper["facet"] == "point" and deeper["text"].startswith("Nobody has said who redraws")
    (row,) = room.rows("marks")
    assert (row["source"], row["via"], row["highlight"]) == ("tap", "phone", "h1")
    assert [x["text"] for x in row["lines"]] == KEPT
    (asked,) = room.model.asked("<atin_highlighted")
    stretch = json.dumps(asked["messages"][-1]).split("<atin_highlighted")[1].split("</atin_highlighted>")[0]
    assert all(x in stretch for x in KEPT) and "It did, in 1911." not in stretch
    listed = room.familiar("marks")
    assert listed.returncode == 0 and "· tap ·" in listed.stdout and "HIGHLIGHT (phone)" in listed.stdout


@pytest.mark.room(stt=LINES, replies={"<atin_highlighted": POINT}, env={"FAMILIAR_DEEP": "on"})
async def test_a_press_off_the_record_keeps_nothing_and_its_card_says_so_once_he_is_back(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(55.0)
        off = phone.mark()
        await phone.send(type="ai_out")
        await phone.send(type="highlight", id="h2", at=now(), sample=55 * RATE)
        await phone.never("card", 1.0, since=off, kind="mark")
        back = phone.mark()
        await phone.send(type="ai_in")
        card = await phone.wait("card", kind="mark", since=back)
        await phone.stop()
    assert card["highlight"] == "h2" and card["text"].endswith(" not kept: you were off the record.")
    assert room.rows("marks") == [] and room.model.asked("<atin_highlighted") == []
