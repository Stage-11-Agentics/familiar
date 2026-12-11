"""Wave 7, the card he can open (Atin, Nov 30, 11:42 PM: "tap that and get way more details"; Like and a reason
"should mark the card as sent ... a one-time thing"): a `react` with a `ref` is recorded once and its event echoed as
the phone's acknowledgement; a person card carries what the full card shows; the dossier's opening is served."""
import asyncio
import errno
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import Script
from test_w5_server import START, barrier, next_of, rows
from test_w6_feedback import scripted_listener

from familiar import people as fp
from familiar import protocol, research, server, store

CARD = json.dumps({"kind": "question", "text": "Ask which tissue decided its own shape first."})


def test_a_ref_is_recorded_once_and_echoed_to_whoever_sends_it_again(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    script = Script("claude-haiku-5-5", [CARD])

    async def scenario() -> None:
        hub = server.Hub(None, scripted_listener(script))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            started = await next_of(ws, "started")
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": "a note"})
            card = await next_of(ws, "card", seen)
            react = {"type": "react", "id": card["id"], "verdict": "excellent", "via": "phone", "ref": "f-1"}
            await ws.send_json(react)
            first = await next_of(ws, "event", seen, kind="react")
            assert (first["target_id"], first["verdict"], first["via"], first["ref"]) == (card["id"], "excellent",
                                                                                          "phone", "f-1")
            await ws.send_json(react)                      # sent again: the same event, nothing recorded twice
            again = await next_of(ws, "event", seen, kind="react")
            assert again == first
            # A react without a ref is as before: no `ref` in its event.
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "like", "via": "g2"})
            plain = await next_of(ws, "event", seen, kind="react", verdict="like")
            assert "ref" not in plain
            # A bad ref is refused; an unknown id names the ref it answers.
            await ws.send_json({**react, "ref": "has space"})
            assert (await next_of(ws, "error", seen))["code"] == "bad_message"
            await ws.send_json({**react, "id": "c-none", "ref": "f-2"})
            err = await next_of(ws, "error", seen)
            assert (err["code"], err["ref"]) == ("unknown_id", "f-2")
            await barrier(ws, seen)
            reacts = [e for e in rows(tmp_path, "events.jsonl") if e["kind"] == "react"]
            assert [(e["verdict"], e.get("ref")) for e in reacts] == [("excellent", "f-1"), ("like", None)]
            await ws.close()

            # A server that revives the session from disk still knows the ref: a resend is answered, not recorded.
            hub2 = server.Hub(None, scripted_listener(script))
            async with TestClient(TestServer(server.build_app(hub2))) as client2:
                ws2 = await client2.ws_connect("/ws")
                await ws2.send_json({"type": "resume", "session_id": started["session_id"]})
                await next_of(ws2, "resumed")
                await ws2.send_json(react)
                echoed = await next_of(ws2, "event", None, kind="react", ref="f-1")
                assert echoed["id"] == first["id"]
                await barrier(ws2, [])
                reacts = [e for e in rows(tmp_path, "events.jsonl") if e["kind"] == "react"]
                assert len(reacts) == 2
                await hub2.shutdown()
        await hub.shutdown()

    asyncio.run(scenario())


def test_ref_valid():
    assert protocol.ref_valid("A-z_09") and protocol.ref_valid("x" * 64)
    assert not any(protocol.ref_valid(v) for v in ("", "x" * 65, "a b", "é", 7, None))


def full(**extra):
    return {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Runs a lab on shared memory.",
            "look_for": "Tall.", "openers": ["Hello?"], "photos": [], **extra}


def test_a_person_card_carries_what_the_full_card_shows(tmp_path):
    path = tmp_path / "people.json"
    entry = full(listed_as=" Director,  Shared Memory Lab ", track="Commons", handles="@mara (X)",
                 lately="Shipped a paper.",
                 talks=[{"date": "2026-12-05", "start": "11:10", "time": "11:10–11:40 AM", "stage": "Stage 2",
                         "title": "Shared memory", "description": "  What a team remembers. ",
                         "url": "https://example.org/schedule/1"},
                        {"date": "2026-12-06", "start": "10:00", "time": "10:00–10:30 AM", "description": ""}],
                 site_profile={"name_on_site": "Mara", "line": "Founder, Lab", "about": "First para.\n\nSecond  para.",
                               "links": ["https://example.org", 7, " "], "url": "https://example.org/people/1"})
    path.write_text(json.dumps({"people": [entry, full(slug="ines-okonkwo", name="Ines Okonkwo")]}))
    ppl = fp.load(path)
    person = ppl.card(ppl.by_slug["mara-quillfeather"])["person"]
    assert (person["listed_as"], person["track"], person["handles"], person["lately"]) == (
        "Director, Shared Memory Lab", "Commons", "@mara (X)", "Shipped a paper.")
    assert person["site_profile"] == {"line": "Founder, Lab", "about": "First para.\n\nSecond para.",
                                      "links": ["https://example.org"], "url": "https://example.org/people/1"}
    assert person["talks"] == [
        {"starts_at": "2026-12-05T11:10:00-08:00", "ends_at": "2026-12-05T11:40:00-08:00", "stage": "Stage 2",
         "title": "Shared memory", "description": "What a team remembers.", "url": "https://example.org/schedule/1"},
        {"starts_at": "2026-12-06T10:00:00-08:00", "ends_at": "2026-12-06T10:30:00-08:00", "stage": "", "title": ""}]
    assert (person["status"], person["status_note"]) == (None, "")
    bare = ppl.card(ppl.by_slug["ines-okonkwo"])["person"]
    assert (bare["listed_as"], bare["lately"], bare["site_profile"], bare["status"]) == ("", "", None, None)


def test_a_speaker_who_is_not_coming_says_so_and_nothing_breaks_without_it():
    note = 'Odalys Lisk, Tue Dec 1, 9:05 AM Pacific: "sadly Ronan Varga can no longer come"'
    cases = [({"status": "not coming", "status_note": note}, ("not coming", note)),
             ({"status": " Not  coming "}, ("Not coming", "")),     # shown as written, spaces collapsed
             ({"status": "", "status_note": note}, (None, note)), ({"status": 3}, (None, "")), ({}, (None, ""))]
    for extra, want in cases:
        assert fp.status(full(**extra)) == want, extra


def test_the_dossiers_opening(tmp_path):
    folder = tmp_path / "dossiers"
    folder.mkdir()
    (folder / "mara-quillfeather.md").write_text(
        "---\nname: Mara Quillfeather\nslug: mara-quillfeather\n---\n\n"
        "## Who\n**Not coming.** Said so on Nov 30 [17].\n\n"
        "She runs a [lab](https://example.org) on *shared* memory [3][r45] (Sources 1, 2).\n\n"
        "Third.\n\nFourth, never shown.\n\n## Lately\nPrivate notes.\n")
    (tmp_path / "secret.md").write_text("## Who\nOutside the folder.\n")
    got = research.dossier_opening(folder, "mara-quillfeather")
    # (w12) A web link is kept as `[text](url)` (the Captain, Dec 2: the phone shows it); citations still go.
    assert got == {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "section": "Who",
                   "paragraphs": ["Not coming. Said so on Nov 30.",
                                  "She runs a [lab](https://example.org) on shared memory.", "Third."]}
    for slug in ("../secret", "secret", "Mara", "", "a/b"):
        assert research.dossier_opening(folder, slug) is None, slug
    (folder / "long.md").write_text("## Who\n" + "word " * 2000)
    long = research.dossier_opening(folder, "long")
    assert len(long["paragraphs"]) == 1 and len(long["paragraphs"][0]) <= research.OPENING_CAP + 1
    assert long["paragraphs"][0].endswith("…")


def test_the_dossier_route(tmp_path, monkeypatch):
    folder = tmp_path / "dossiers"
    folder.mkdir()
    (folder / "mara-quillfeather.md").write_text("---\nname: Mara Quillfeather\n---\n## Who\nShe runs a lab.\n")

    async def scenario(with_folder: bool) -> tuple[int, dict | None, int]:
        if with_folder:
            monkeypatch.setenv("FAMILIAR_DOSSIERS", str(folder))
        else:
            monkeypatch.delenv("FAMILIAR_DOSSIERS", raising=False)
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            r = await client.get("/people/mara-quillfeather/dossier")
            body = await r.json() if r.status == 200 else None
            missing = await client.get("/people/nobody/dossier")
            return r.status, body, missing.status

    assert asyncio.run(scenario(False)) == (404, None, 404)
    status, body, missing = asyncio.run(scenario(True))
    assert (status, missing) == (200, 404)
    assert body == {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "section": "Who",
                    "paragraphs": ["She runs a lab."]}


@pytest.mark.parametrize("text, kept", [
    ("## Who\nFirst.\n\n# Private\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\n##\tPrivate\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\n  ## Private\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n### Private\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\nPrivate\n---\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\nPrivate\n===\nSecret.\n", ["First."]),
    ("## Who\nFirst. <!-- Secret.\n\nSecret. -->\n\nSecond.\n", ["First.", "Second."]),
    ("## Who\nFirst. <!-- never closed. Secret.\n", ["First."]),
    ("## Who\nSee [17](https://x.y), [a page](https://x.y/a_(b)) and [r5a, r6] (Sources 1, 2).\n",
     ["See, [a page](https://x.y/a_%28b%29) and."]),   # (w12) a web link is kept; a citation's number still goes
    ("## Who\n\n## Private\nSecret.\n", []), ("No heading. Secret.\n", []), ("", []),
])
def test_the_opening_never_goes_past_its_first_section(tmp_path, text, kept):
    (tmp_path / "x.md").write_text("---\nname: X\n---\n" + text)
    got = research.dossier_opening(tmp_path, "x")
    assert (got["name"], got["paragraphs"]) == ("X", kept)


def test_no_dossier_takes_long_to_open(tmp_path):
    for bad in ("[" + "1" * 19_000 + "!", "[" * 19_000, "[a](" * 4_000, "(Source " + "1, " * 6_000, "*" * 19_000,
                "<!--" * 4_500, "[1, " * 4_500, "[r" + "1a" * 9_000):
        (tmp_path / "x.md").write_text("## Who\n" + bad + "\n")
        start = time.monotonic()
        assert research.dossier_opening(tmp_path, "x") is not None
        assert time.monotonic() - start < 1.0, bad[:8]


@pytest.mark.parametrize("field, value", [
    ("site_profile", {"line": "L", "links": 3}), ("site_profile", {"line": "L", "links": True}),
    ("site_profile", {"about": 4, "links": "https://example.org"}), ("site_profile", [1]), ("talks", 5),
    ("talks", [{"date": 1, "start": 2, "description": 3, "url": []}]), ("openers", 7), ("openers", [1, "Why?"]),
    ("photos", 9), ("photos", {"src": "a.jpg"}), ("lately", ["x"]), ("status", ["x"]), ("status_note", 1)])
def test_a_field_of_the_wrong_type_never_costs_anyone_their_card(tmp_path, field, value):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [full(**{field: value})]}))
    ppl = fp.load(path)
    person = ppl.card(ppl.by_slug["mara-quillfeather"])["person"]
    assert person["name"] == "Mara Quillfeather"
    assert all(isinstance(o, str) for o in person["openers"])
    assert (person["site_profile"] or {"links": []})["links"] == []


def test_an_entry_that_cannot_be_carded_never_stops_the_transcript(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [full(), full(slug="ines-okonkwo", name="Ines Okonkwo")]}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    real = fp.People.card

    def card(self, person, *args):
        if person["slug"] == "mara-quillfeather":
            raise TypeError("a bad entry")
        return real(self, person, *args)

    monkeypatch.setattr(fp.People, "card", card)

    async def scenario() -> list[str]:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            for text in ("I'm Mara Quillfeather.", "I'm Ines Okonkwo."):
                await hub.live[sid].emit_line({"text": text, "audio_start": 0.0, "audio_end": 1.0})
            shown = await next_of(ws, "card")
            await hub.shutdown()
            return [shown["person"]["slug"], *(r["text"] for r in rows(tmp_path / "home", "transcript.jsonl"))]

    assert asyncio.run(scenario()) == ["ines-okonkwo", "I'm Mara Quillfeather.", "I'm Ines Okonkwo."]


def test_a_react_that_could_not_be_written_is_recorded_when_it_is_sent_again(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    script = Script("claude-haiku-5-5", [CARD])
    real, full_disk = store.append_jsonl, []

    def append(path, row):
        if full_disk and row.get("kind") == "react":
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, row)

    monkeypatch.setattr(store, "append_jsonl", append)

    async def scenario() -> None:
        hub = server.Hub(None, scripted_listener(script))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "a note"})
            card = await next_of(ws, "card")
            react = {"type": "react", "id": card["id"], "verdict": "useful", "via": "phone", "ref": "f-9"}
            full_disk.append(True)
            await ws.send_json(react)
            assert "ref" not in await next_of(ws, "error")     # no answer to it: its sender sends it again
            full_disk.clear()
            await ws.send_json(react)
            assert (await next_of(ws, "event", kind="react"))["ref"] == "f-9"
            await barrier(ws, [])
            assert [e.get("ref") for e in rows(tmp_path, "events.jsonl") if e["kind"] == "react"] == ["f-9"]
            # A react that is refused, whatever the reason, is answered by its ref.
            await ws.send_json({**react, "verdict": "splendid", "ref": "f-10"})
            assert (await next_of(ws, "error"))["ref"] == "f-10"
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            await ws.send_json({**react, "ref": "f-11"})
            assert (await next_of(ws, "error"))["ref"] == "f-11"
        await hub.shutdown()

    asyncio.run(scenario())


def test_a_failed_append_leaves_nothing_of_its_row(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    store.append_jsonl(path, {"n": 1, "text": "é"})
    real = open

    class Full:
        """A file on a disk with room for 5 more bytes."""

        def __init__(self, *args, **kwargs):
            self.f, self.room = real(*args, **kwargs), 5

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()

        def write(self, data):
            if not self.room:
                raise OSError(errno.ENOSPC, "No space left on device")
            n = self.f.write(data[:self.room])
            self.room -= n
            return n

        def fileno(self):
            return self.f.fileno()

        def truncate(self, size):
            return self.f.truncate(size)

    with monkeypatch.context() as m:
        m.setattr("builtins.open", Full)
        with pytest.raises(OSError):
            store.append_jsonl(path, {"n": 2})
    store.append_jsonl(path, {"n": 3})
    assert store.read_jsonl(path) == [{"n": 1, "text": "é"}, {"n": 3}]


# --- W9 review (Dec 1): what a bad people entry or an odd dossier could still cost ------------------------------------

def test_an_entry_without_a_name_costs_its_own_card_only(tmp_path):
    """A placeholder with no name, a stray value or a slug of the wrong type leaves everyone else's card."""
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [
        {"slug": "ghost", "status": "not coming"}, {"name": None}, {"name": "   "}, {"name": 7}, "stray", 7,
        full(), full(slug=["x"], name="Ines Okonkwo")]}))
    ppl = fp.load(path)
    assert sorted(ppl.by_slug) == ["ines-okonkwo", "mara-quillfeather"] and ppl.skipped == 6
    assert [(p["slug"], heard) for p, heard, _ in ppl.named_as("I'm Mara Quillfeather.")] == [
        ("mara-quillfeather", "introduced")]
    assert ppl.card(ppl.by_slug["ines-okonkwo"])["person"]["slug"] == "ines-okonkwo"
    for bad in ({"people": 3}, {"people": {"a": 1}}, [1, 2], {"people": [{"slug": "ghost"}]}):  # no one at all
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            fp.load(path)


def test_older_text_fields_of_the_wrong_type_count_as_missing(tmp_path):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [full(one_line=["a", "b"], look_for=3, shown_as=["M"], photos=[7],
                                                talks=[{"date": "2026-12-05", "start": "11:00", "stage": ["S"],
                                                        "title": {"t": 1}}]),
                                           full(slug="ines-okonkwo", name="Ines Okonkwo", photos=[{"src": 5}])]}))
    ppl = fp.load(path)
    card = ppl.card(ppl.by_slug["mara-quillfeather"])
    person = card["person"]
    assert card["text"] == "Mara Quillfeather."
    assert (person["name"], person["one_line"], person["look_for"], person["photo"]) == ("Mara Quillfeather", "", "",
                                                                                         None)
    assert (person["talks"][0]["stage"], person["talks"][0]["title"]) == ("", "")
    assert ppl.card(ppl.by_slug["ines-okonkwo"])["person"]["photo"] is None


def test_a_photo_whose_name_cannot_be_looked_up_leaves_the_card(tmp_path):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [full(photos=[{"src": "x" * 300 + ".jpg"}])]}))
    ppl = fp.load(path)
    card = ppl.card(ppl.by_slug["mara-quillfeather"])
    assert card["photo_url"] is None and ppl.photo_path("mara-quillfeather") is None


@pytest.mark.parametrize("text, kept", [
    ("## Who\nFirst.\n\n- ## Private\nSecret.\n", ["First."]),         # a heading in a list item
    ("## Who\nFirst.\n\n1. ## Private\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\n> ## Private\nSecret.\n", ["First."]),         # or a quote
    ("## Who\nFirst.\n10. item\n    ## Private\nSecret.\n", ["First. 10. item"]),
    ("## Who\nFirst.\n\n##Private\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\n***\nSecret.\n", ["First."]),                  # a rule of any kind
    ("## Who\nFirst.\n\n_ _ _\nSecret.\n", ["First."]),
    ("## Who\nFirst.\n\n## Private\nSecret.\n", []),              # a first heading not read as `## `: nothing,
    ("##\nFirst.\n\n## Private\nSecret.\n", []),                       # never the section after it
    ("### Who\nFirst.\n\n## Private\nSecret.\n", []),
    ("Intro\n---\nFirst.\n\n## Private\nSecret.\n", []),
    ("# Mara\nIntro.\n\n## Who\nFirst.\n", ["First."]),                # the dossier's own title stands before it
    ("## Who\nSee ![a cat](https://x.y/c.png) at https://x.y/z and <https://x.y>.\n\n[1]: https://x.y/1\n"
     "[^2]: A note.\n", ["See at [x.y/z](https://x.y/z) and [x.y](https://x.y)."]),   # (w12) addresses kept as links
])
def test_the_opening_never_goes_past_its_first_section_however_it_is_written(tmp_path, text, kept):
    (tmp_path / "x.md").write_text("---\nname: X\n---\n" + text)
    got = research.dossier_opening(tmp_path, "x")
    assert (got["name"], got["paragraphs"]) == ("X", kept)


@pytest.mark.parametrize("text, name, kept", [
    ("﻿## Who\nFirst.\n\n## Private\nSecret.\n", "x", ["First."]),                    # a byte order mark
    ("﻿---\nname: X\n---\n## Who\nFirst.\n\n## Private\nSecret.\n", "X", ["First."]),
    ("---\nname: X\n...\n## Who\nFirst.\n\nPrivate\n---\nSecret.\n## More\nMore.\n", "X", ["First."]),
    ("---\nname: X\n## Who\nFirst.\n\nPrivate\n---\nSecret.\n## More\nMore.\n", "x", ["First."]),   # never closed
    ("---\n\n## Who\nFirst.\n\n---\n\n## Private\nSecret.\n", "x", ["First."]),          # a rule, not front matter
])
def test_front_matter_never_hides_the_first_section(tmp_path, text, name, kept):
    (tmp_path / "x.md").write_text(text, encoding="utf-8")
    got = research.dossier_opening(tmp_path, "x")
    assert (got["name"], got["paragraphs"]) == (name, kept)


def test_the_cut_leaves_no_stub_paragraph(tmp_path):
    (tmp_path / "x.md").write_text("## Who\n" + "word " * 478 + "end\n\nsecond paragraph here\n")
    got = research.dossier_opening(tmp_path, "x")
    assert len(got["paragraphs"]) == 1 and sum(map(len, got["paragraphs"])) <= research.OPENING_CAP


def test_the_roster_reads_a_one_line_of_the_wrong_type_as_missing(tmp_path):
    from familiar import canon as fcanon
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": [full(one_line=["a", "b"])]}))
    assert "- Mara Quillfeather\n" in fcanon.room(fp.load(path)) + "\n" and "['a'" not in fcanon.room(fp.load(path))
