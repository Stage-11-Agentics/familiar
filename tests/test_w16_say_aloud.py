"""(w16, F61) SAY OUT LOUD on any card: his press sends `say_aloud` with the card's id; the server sends its own text
as a `speak` of its own (FAMILIAR_SAY_CARDS on), and nothing is ever said without that press."""
import asyncio
import re

import pytest
from test_w5_server import barrier, next_of
from test_w8_answers import open_session, run

from familiar import engines, server
from familiar.protocol import ALOUD_KINDS, ALOUD_REFUSED, NOTICE
from familiar.store import Session


def spoken_at(phone_said: dict) -> dict:
    return {"type": "spoken", "id": phone_said["id"], "started_at": phone_said["emitted_at"],
            "ended_at": phone_said["emitted_at"]}


def test_a_card_is_said_aloud_on_his_press_only_and_again_on_the_next(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_SAY_CARDS", "on")
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        seen: list[dict] = []
        got["status"] = live.status_msg()["say_cards"]
        cid = await live.show("fact", "The ferry leaves [the north pier](https://example.org/pier) at noon.")
        await next_of(phone, "card", seen, id=cid)
        await asyncio.sleep(0.3)
        await barrier(phone, seen)
        got["unpressed"] = [m for m in seen if m.get("type") == "speak"]
        await phone.send_json({"type": "say_aloud", "id": cid, "ref": "p1"})
        got["first"] = await next_of(phone, "speak", seen, ref="p1")
        await phone.send_json(spoken_at(got["first"]))
        await phone.send_json({"type": "say_aloud", "id": cid, "ref": "p2"})
        got["second"] = await next_of(phone, "speak", seen, ref="p2")
        await barrier(phone, seen)
        got["errors"] = [m for m in seen if m.get("type") == "error" and m.get("code") != "unknown_id"
                         or m.get("type") == "say_aloud"]
        got["events"] = [e for e in live.session.rows(server.EVENTS) if e["kind"] in ("speak", "spoken")]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    first, second = got["first"], got["second"]
    assert got["status"] is True
    assert got["unpressed"] == [], "a card was said aloud without his press"
    assert (first["id"], first["card"], first["agent"]) == ("a1", "c1", "gregorovich")
    assert first["text"] == "The ferry leaves the north pier at noon."     # a link's words, never its URL
    assert (second["id"], second["card"]) == ("a2", "c1")       # said again: a line of its own each time
    assert got["errors"] == []
    assert [(e["kind"], e.get("card_id"), e.get("line_id"), "proposal_id" in e) for e in got["events"]] == [
        ("speak", "c1", "a1", False), ("spoken", "c1", "a1", False), ("speak", "c1", "a2", False)]


@pytest.mark.parametrize("case", ["off", "notice", "unknown", "viewer", "off_record", "no_words"])
def test_a_say_aloud_that_may_not_be_said_is_refused_to_its_sender_and_nothing_is_said(case, tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_SAY_CARDS", "off" if case == "off" else "on")
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        seen: list[dict] = []
        text = "https://example.org/tide [r5] (Source 2)" if case == "no_words" else "Ask her about the tide."
        cid = await live.show(NOTICE if case == "notice" else "comment", text)
        await next_of(phone, "card", seen, id=cid)
        asker = phone
        if case == "viewer":
            asker = await client.ws_connect("/ws")
            await asker.send_json({"type": "watch", "session_id": sid})
        elif case == "off_record":
            await phone.send_json({"type": "ai_out"})
            await next_of(phone, "event", seen, kind="ai_out")
        await asker.send_json({"type": "say_aloud", "id": "c99" if case == "unknown" else cid, "ref": "p1"})
        got["refused"] = await next_of(asker, "say_aloud", None, ref="p1")
        got["status"] = live.status_msg()["say_cards"]
        await barrier(phone, seen)
        got["speak"] = [m for m in seen if m.get("type") == "speak"]
        got["events"] = [e for e in live.session.rows(server.EVENTS) if e["kind"] == "speak"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    reason = {"off": "off", "notice": "not_aloud", "unknown": "unknown_id", "viewer": "producer",
              "off_record": "off_record", "no_words": "not_aloud"}[case]
    assert got["refused"]["error"] == reason and got["refused"]["id"] in ("c1", "c99")
    assert reason in ALOUD_REFUSED or reason == "off_record"
    assert got["status"] is (case != "off")
    assert got["speak"] == [] and got["events"] == []


# (SA6) What is said is what RichText (ios/Familiar/RichText.swift) shows, never a URL and never a hidden citation:
# (written, what RichText shows, what is said). RichText shows a markdown link as its name (a title, spaces around
# the destination, `<...>`, a `(...)` inside the destination and one level of brackets in the name are all links), a
# bare address as itself (tappable; its sentence's punctuation after it), and drops `[r5, r6]`, `[3]` and
# `(Source 2)`. Speech drops a bare address too, and the space or empty brackets a removal leaves.
SPOKEN = [
    ("The ferry leaves at noon.", "The ferry leaves at noon.", "The ferry leaves at noon."),
    ("Meet [the north pier](https://example.org/pier) at noon.", "Meet the north pier at noon.",
     "Meet the north pier at noon."),
    ('Read [the paper](https://example.org/p "A title") now.', "Read the paper now.", "Read the paper now."),
    ("Read [the paper]( https://example.org/p ) now.", "Read the paper now.", "Read the paper now."),
    ('Read [the paper]( https://example.org/p   "A title" ) now.', "Read the paper now.", "Read the paper now."),
    ("Read [the paper](<https://example.org/p>) now.", "Read the paper now.", "Read the paper now."),
    ("See [[PDF] A short paper](https://example.org/p.pdf) now.", "See PDF A short paper now.",
     "See PDF A short paper now."),
    ("See [Foo](https://en.wikipedia.org/wiki/Foo_(bar)) now.", "See Foo now.", "See Foo now."),
    ("It is [3](https://example.org/three) here.", "It is 3 here.", "It is 3 here."),
    ("Details at https://example.org/a, then go.", "Details at https://example.org/a, then go.",
     "Details at, then go."),
    ("Her site is www.example.org/me.", "Her site is www.example.org/me.", "Her site is."),
    ("The talk (https://example.org/t) is good.", "The talk (https://example.org/t) is good.",
     "The talk is good."),
    ("Slides (see https://example.org/s).", "Slides (see https://example.org/s).", "Slides (see)."),
    ("Sleep matters [r5, r6].", "Sleep matters.", "Sleep matters."),
    ("Sleep matters [r5,r6c] and more [3].", "Sleep matters and more.", "Sleep matters and more."),
    ("A fact (Source 2). Another (Sources 1, 3).", "A fact. Another.", "A fact. Another."),
    ('See [the paper](https://example.org/p "T") [r2] and https://example.org/y (Source 1).',
     "See the paper and https://example.org/y.", "See the paper and."),
    ("Two  spaces   here.", "Two  spaces   here.", "Two spaces here."),
]


@pytest.mark.parametrize(("written", "shown", "said"), SPOKEN)
def test_what_is_said_is_what_the_card_shows_and_never_a_url_or_a_citation(written, shown, said):
    assert server.spoken_text(written) == said
    assert all(word in shown for word in re.findall(r"\w+", said)), "said a word the card does not show"
    assert "http" not in said and "www." not in said and "[r" not in said and "Source" not in said


def test_a_text_of_only_a_url_and_citations_has_nothing_to_say():
    assert server.spoken_text("https://example.org/x [r5] (Source 2)") == ""


def test_a_press_in_talk_mode_is_said_too(tmp_path, monkeypatch):
    """(F63, the Captain, Dec 3, 2:05 PM) Spoken lines at NEVER (talk mode) offers nothing, but a press is an ask."""
    monkeypatch.setenv("FAMILIAR_SAY_CARDS", "on")
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="talk")
        cid = await hub.live[sid].show("answer", "Lucan Thornbury spoke on alignment.")
        await next_of(phone, "card", None, id=cid)
        await phone.send_json({"type": "say_aloud", "id": cid, "ref": "p1"})
        got["speak"] = await next_of(phone, "speak", None, ref="p1")
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert (got["speak"]["card"], got["speak"]["text"]) == ("c1", "Lucan Thornbury spoke on alignment.")


def test_only_a_sentence_for_the_room_is_said_aloud():
    assert ALOUD_KINDS == ("fact", "question", "comment", "remember", "answer")


def test_a_revived_session_takes_its_lines_receipt_and_never_reuses_a_line_id(tmp_path, monkeypatch):
    """A restart between the speak and its receipt: the line is still known, and the next line is a3, not a1."""
    monkeypatch.setenv("FAMILIAR_SAY_CARDS", "on")
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    session = Session.create("personal", "gregorovich", "private", "file")
    for n, at in ((1, "2026-12-03T13:00:00-08:00"), (2, "2026-12-03T13:01:00-08:00")):
        session.append(server.EVENTS, {"id": f"e{n}", "kind": "speak", "card_id": "c1", "line_id": f"a{n}", "at": at})

    async def scenario():
        hub = server.Hub(None, None)
        live = hub.revive(session)
        live.restore_proposals()
        return live.aloud, "a2" in live.spoken, live.new_id("a")

    aloud, taken, next_id = asyncio.run(scenario())
    assert aloud == {"a1": "c1", "a2": "c1"} and taken and next_id == "a3"
