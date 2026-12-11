"""The routes the phone and the browser fetch besides the WebSocket: a person's photo and dossier, the health check and
the panel (PROTOCOL.md, `GET /people/<slug>/photo`, `GET /people/<slug>/dossier`, `GET /`)."""
import json

import pytest
from harness import Room, local_time, turns

JPEG, PNG = b"\xff\xd8\xff\xe0jpeg-bytes", b"\x89PNG\r\n\x1a\npng-bytes"
NAMED = turns((0.2, 1.8, "We start with Odile Marchetti."), (2.2, 3.8, "Then Piers Haldane will speak."))


@pytest.mark.room(listener="off", stt=NAMED, photos={"photos/odile.jpg": JPEG, "photos/piers.PNG": PNG}, people=[
    {"slug": "odile-marchetti", "name": "Odile Marchetti", "photos": [{"src": "photos/odile.jpg"}]},
    {"slug": "piers-haldane", "name": "Piers Haldane", "photos": [{"src": "photos/piers.PNG"}]}])
async def test_a_persons_photo_is_served_where_their_card_says(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(5.0)
        odile = await phone.wait("card", kind="person", heard="mentioned", text="Odile Marchetti.")
        piers = await phone.wait("card", kind="person", heard="mentioned", text="Piers Haldane.")
        await phone.stop()
    assert (odile["photo_url"], piers["photo_url"]) == ("/people/odile-marchetti/photo", "/people/piers-haldane/photo")
    assert await room.get(odile["photo_url"]) == (200, "image/jpeg", JPEG)
    assert await room.get(piers["photo_url"]) == (200, "image/png", PNG)


@pytest.mark.room(photos={"photos/odile.jpg": JPEG}, people=[
    {"slug": "zed-attendee", "name": "Zed Attendee", "kind": "attendee"},
    {"slug": "piers-haldane", "name": "Piers Haldane", "one_line": "Writes first drafts."},
    {"slug": "odile-marchetti", "name": "Odile Marchetti", "one_line": "Restores old orchards.",
     "photos": [{"src": "photos/odile.jpg"}]},
    {"slug": "abel-attendee", "name": "Abel Attendee", "kind": "attendee"}])
async def test_the_whole_people_file_is_listed_speakers_first_as_their_cards_carry_them(room: Room):
    status, content_type, body = await room.get("/people/all")
    assert status == 200 and content_type.startswith("application/json")
    rows = json.loads(body)["people"]
    assert [(r["group"], r["person"]["slug"]) for r in rows] == [
        ("speaker", "odile-marchetti"), ("speaker", "piers-haldane"),
        ("attendee", "abel-attendee"), ("attendee", "zed-attendee")]
    assert rows[0]["photo_url"] == "/people/odile-marchetti/photo" and rows[1]["photo_url"] is None
    assert rows[0]["person"]["one_line"] == "Restores old orchards." and rows[0]["person"]["links"] == []


@pytest.mark.room(photos={"photos/odile.jpg": JPEG, "photos/shape.gif": b"GIF89a"}, people=[
    {"slug": "odile-marchetti", "name": "Odile Marchetti", "photos": [{"src": "photos/odile.jpg"}]},
    {"slug": "no-photo", "name": "Nell Ostrander"},
    {"slug": "missing-file", "name": "Mick Sorley", "photos": [{"src": "photos/gone.jpg"}]},
    {"slug": "unknown-type", "name": "Una Brightwater", "photos": [{"src": "photos/shape.gif"}]},
    {"slug": "up-one", "name": "Ugo Pell", "photos": [{"src": "../outside.jpg"}]},
    {"slug": "up-and-back", "name": "Ula Vance", "photos": [{"src": "photos/../../outside.jpg"}]}])
async def test_a_photo_that_is_not_there_or_outside_the_people_folder_is_not_found(room: Room):
    (room.folder / "outside.jpg").write_bytes(b"\xff\xd8not for the phone")
    assert await room.get("/people/odile-marchetti/photo") == (200, "image/jpeg", JPEG)     # the route works
    for slug in ("no-photo", "missing-file", "unknown-type", "up-one", "up-and-back", "nobody-by-that-slug"):
        status, _, body = await room.get(f"/people/{slug}/photo")
        assert status == 404 and b"not for the phone" not in body, slug


DOSSIER = """---
name: Odile Marchetti
slug: odile-marchetti
---

# Odile Marchetti

## Who
Odile restores old orchards [3][r45]. She trained as a **pomologist** (Source 2) and writes at \
[the Orchard Notes](https://orchard.example/notes "a title").

Her *second* paragraph points to <https://orchard.example/trees/>.

## Lately
This section is never sent to the phone.
"""


@pytest.mark.room(dossiers={"odile-marchetti": DOSSIER})
async def test_a_dossier_is_served_as_its_opening_in_plain_words(room: Room):
    status, content_type, body = await room.get("/people/odile-marchetti/dossier")
    assert status == 200 and content_type.startswith("application/json")
    assert json.loads(body) == {
        "slug": "odile-marchetti", "name": "Odile Marchetti", "section": "Who", "paragraphs": [
            "Odile restores old orchards. She trained as a pomologist and writes at "
            "[the Orchard Notes](https://orchard.example/notes).",
            "Her second paragraph points to [orchard.example/trees](https://orchard.example/trees/)."]}
    assert b"never sent" not in body


@pytest.mark.room(dossiers={"odile-marchetti": DOSSIER})
async def test_a_dossier_that_is_not_there_or_outside_its_folder_is_not_found(room: Room):
    (room.folder / "secret.md").write_text("---\nname: Secret\n---\n\n## Who\nNot for the phone, and a good deal "
                                           "longer than eighty characters so that it would show if it were served.\n")
    assert (await room.get("/people/odile-marchetti/dossier"))[0] == 200                   # the route works
    for slug in ("nobody-by-that-slug", "Odile-Marchetti", "..%2Fsecret", "odile-marchetti.md"):
        status, _, body = await room.get(f"/people/{slug}/dossier")
        assert status == 404 and b"Not for the phone" not in body, slug


async def test_the_health_check_lists_a_live_session_until_it_ends(room: Room):
    async def listed() -> list[str]:
        status, content_type, body = await room.get("/healthz")
        assert status == 200 and content_type.startswith("application/json")
        health = json.loads(body)
        assert health["ok"] is True and local_time(health["at"])
        return health["sessions"]

    assert await listed() == []
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        assert await listed() == [sid]
        await phone.drop()                                          # the phone walks out of range: still live
    assert await listed() == [sid]
    async with room.phone() as phone:
        await phone.resume(sid)
        await phone.stop()
    assert await listed() == []


async def test_the_panel_is_served_at_the_root(room: Room):
    status, content_type, body = await room.get("/")
    assert status == 200 and content_type.startswith("text/html")
    assert body.lower().startswith(b"<!doctype html") and b"OFF THE RECORD" in body
