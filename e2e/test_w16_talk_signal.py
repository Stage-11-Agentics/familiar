"""Talk signals (w16; PROTOCOL.md, `FAMILIAR_TALK_SIGNAL`). Atin, Dec 3, 4:48 PM: "have a card pop up whenever it's
time for the talk to start and have me signal that the talk is starting, have me signal when the talk is ending as
well". A session opened while two talks run on two stages gets one card for each; his START on one of them (the
`mode` message with that card's `talk`) puts the session in talk mode until his END (w18: never the clock) and opens
his attended record of that talk at his tap, with nothing heard; his END returns to casual and closes it. Each tap
carries its own time and the `status` that answers it says so (`mode_at`); and a START made from the Menu's NEVER goes
back to NEVER at its END."""
import datetime as dt
import json
from pathlib import Path

import pytest
from harness import Room

PEOPLE = [
    {"name": "Bram Solheim", "slug": "bram-solheim", "one_line": "Studies estuaries."},
    {"name": "Osric Adeyemi", "slug": "osric-adeyemi", "one_line": "Builds paper batteries."},
]


def row(id_, start, end, kind, title, stage, slugs=()):
    return {"id": id_, "date": "2031-03-07", "start": start, "end": end, "kind": kind, "title": title, "stage": stage,
            "tags": [], "slugs": list(slugs), "people": [], "hosts": [],
            "url": f"https://tickets.example/schedule/{id_}"}


SESSIONS = [
    row(3, "16:00", "16:30", "talk", "Tidal Clocks", "Stage 1", ["bram-solheim"]),
    row(4, "16:00", "16:30", "talk", "Paper Batteries", "Stage 2", ["osric-adeyemi"]),
    row(5, "16:00", "16:30", "break", "Coffee", "Main hall"),
    row(6, "18:00", "19:00", "meal", "Dinner", "Main hall"),
]
TWO_MINUTES_IN = {"FAMILIAR_TALK_SIGNAL": "on", "FAMILIAR_ATTENDED": "on", "FAMILIAR_SCHEDULE_PHONE": "on",
                  "FAMILIAR_THRESHOLD": "off", "FAMILIAR_CLOCK": "2031-03-07T16:02:00-08:00"}
ENDS = "2031-03-07T16:30:00-08:00"


def tapped() -> str:
    """A tap's own time, as the phone sends it with a `mode` message (`at`)."""
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def push_schedule(room: Room) -> None:
    path = Path(room.settings["FAMILIAR_PEOPLE"]).parent / "schedule.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"crawled": "2031-03-05 21:40 PST", "sessions": SESSIONS}))
    tmp.replace(path)


@pytest.mark.room(people=PEOPLE, env=TWO_MINUTES_IN)
async def test_a_talk_gets_a_card_when_it_starts_and_his_start_and_end_reach_its_record(room: Room):
    push_schedule(room)
    async with room.phone() as phone:
        await phone.start()                                   # casual, as every session opens
        await phone.wait("card", kind="notice", text="Scheduled now · 4:00 PM · Stage 1 · Tidal Clocks · Bram Solheim")
        card = await phone.wait("card", kind="notice",
                                text="Scheduled now · 4:00 PM · Stage 2 · Paper Batteries · Osric Adeyemi")
        assert card["signal"] == {"talk": "4", "title": "Paper Batteries", "ends_at": ENDS}

        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="talk", talk="4", at=tap)  # START on Paper Batteries' card, and when
        said = await phone.wait("event", since=mark, kind="mode", mode="talk")
        assert (said["talk"], said["until"]) == ("4", ENDS)
        status = await phone.wait("status", since=mark, mode_at=tap)   # the report that says this tap was taken
        assert (status["mode"], status["talk"]) == ("talk", "4")
        record = json.loads(next((room.home / "personal" / "attended").glob("*.json")).read_text())
        assert record["talk"]["schedule_id"] == "4" and record["talk"]["title"] == "Paper Batteries"
        assert [(v["source"], v["left"]) for v in record["visits"]] == [("signal", None)]   # there by his word alone

        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="casual", talk="4", at=tap)  # END
        status = await phone.wait("status", since=mark, mode_at=tap)
        assert (status["mode"], status["talk"]) == ("casual", None)
        left = await phone.wait("card", since=mark, kind="attended")

        mark = phone.mark()
        await phone.send(type="mode", mode="talk")            # the Menu's Spoken lines NEVER names no talk:
        assert (await phone.wait("status", since=mark, mode="talk"))["talk"] is None   # no talk is started by it
        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="talk", talk="3", at=tap)    # START on the other card, from NEVER
        assert (await phone.wait("status", since=mark, mode_at=tap))["talk"] == "3"
        mark, tap = phone.mark(), tapped()
        await phone.send(type="mode", mode="casual", talk="3", at=tap)  # its END goes back to NEVER, not to casual
        status = await phone.wait("status", since=mark, mode_at=tap)
        assert (status["mode"], status["talk"]) == ("talk", None)
        await phone.stop()
    assert left["text"].startswith("Left Osric Adeyemi's talk at 4:0") and left["attended"]["left"] == "signal"
    records = [json.loads(p.read_text()) for p in (room.home / "personal" / "attended").glob("*.json")]
    assert sorted((r["talk"]["schedule_id"], [(v["source"], v["left"]) for v in r["visits"]]) for r in records) == [
        ("3", [("signal", "signal")]), ("4", [("signal", "signal")])]
    # one card a talk, and none for the coffee break
    assert sorted(c["signal"]["talk"] for c in room.rows("cards") if c.get("signal")) == ["3", "4"]
