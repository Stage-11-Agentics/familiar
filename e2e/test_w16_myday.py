"""His day over HTTP (PROTOCOL.md, "The programme", w16): the phone reads his day with `GET /myday` and changes it
with `POST /myday`, picking by the ids of the copy `GET /schedule` gave it, under the `myday` message's rules."""
import json

import aiohttp
import pytest
from harness import Room

PEOPLE = [
    {"name": "Ada Quill", "slug": "ada-quill",
     "talks": [{"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Stage 1", "kind": "talk",
                "title": "", "url": "https://tickets.example/schedule/132"}]},
    {"name": "Bram Ostrow", "slug": "bram-ostrow",
     "talks": [{"date": "2026-12-06", "start": "14:10", "time": "2:10–2:40 PM", "stage": "Stage 2", "kind": "talk",
                "title": "", "url": "https://tickets.example/schedule/133"}]},
]
ON = {"FAMILIAR_CLOCK": "2026-12-06T13:00:00-08:00", "FAMILIAR_SCHEDULE_PHONE": "on", "FAMILIAR_MYDAY_PHONE": "on"}


@pytest.mark.room(people=PEOPLE, env=ON)
async def test_the_phone_reads_and_changes_his_day_over_http(room: Room):
    async with aiohttp.ClientSession() as http:
        async with http.get(room.url + "/schedule") as r:
            ids = {s["label"]: s["id"] for day in (await r.json())["days"] for s in day["sessions"]}
        async with http.get(room.url + "/myday") as r:
            before, cache = await r.json(), r.headers.get("Cache-Control")
        async with http.post(room.url + "/myday", json={"pick": [ids["Ada Quill"]]}) as r:
            ada = r.status, await r.json()
        async with http.post(room.url + "/myday", json={"pick": [ids["Bram Ostrow"]]}) as r:
            bram = r.status, await r.json()           # the same hour on the other stage: he is in one place at a time
        async with http.get(room.url + "/myday") as r:
            after = r.status, await r.json()
    assert cache == "no-store" and before["at"].startswith("2026-12-06T13:") and before["picks"] == []
    assert ada[0] == 200 and [p["label"] for p in ada[1]["picks"]] == ["Ada Quill"]
    assert bram[0] == 200 and [a["label"] for a in bram[1]["added"]] == ["Bram Ostrow"]
    assert [r["label"] for r in bram[1]["removed"]] == ["Ada Quill"]
    assert after[0] == 200 and [p["label"] for p in after[1]["picks"]] == ["Bram Ostrow"]
    assert after[1]["added"] == after[1]["removed"] == [] and "programme" not in after[1]
    shown = json.loads(room.familiar("myday", "--json", "show").stdout)    # the one file every reader reads
    assert [p["label"] for p in shown] == ["Bram Ostrow"] and shown[0]["via"] == "phone"
