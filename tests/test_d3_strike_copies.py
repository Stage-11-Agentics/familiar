"""(d3; Astra on 9ea22921, items 8 and 9) Copies of a struck span kept outside the session's own folder: a note he
typed in CHAT inside the span (the realm's notes.jsonl) and the day's digest (`<realm>/digests/<day>.md`). Every name
and line is made up; no model is asked."""
import asyncio
import fcntl
import json
import os
import threading
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_server import START, next_of

from familiar import notes as N
from familiar import server, store
from familiar import strike as fstrike

PEOPLE = [{"slug": "wren-ito", "name": "Wren Ito", "one_line": "Builds memory tools for agents."}]


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_NOTES", "on")
    monkeypatch.setenv("FAMILIAR_STRIKE", "on")
    N._STORES.clear()
    yield tmp_path / "home"
    N._STORES.clear()


def holding(root: Path, word: bytes) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and word in p.read_bytes())


def notes_rows(home: Path) -> list[dict]:
    path = home / "personal" / N.FILE
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


# --- item 8: a note typed in the span -------------------------------------------------------------------------------

def test_a_note_typed_as_a_line_the_strike_took_leaves_the_notes_and_his_others_stay(home):
    # (Astra on 9ea22921, item 8) typed in CHAT inside the span: its `say` goes, and the note it made goes with it;
    # one on the NOTE key stays (his own, no line of the session)
    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        await ws.send_json({"type": "note", "slug": "wren-ito", "name": "Wren Ito", "text": "Owes me the memory paper.",
                            "ref": "k1"})
        await next_of(ws, "card", ref="k1")
        await ws.send_json({"type": "say", "text": "Note on Wren Ito: her cousin smuggled a brass lamp", "ref": "s1"})
        assert (await next_of(ws, "card", ref="s1"))["person"]["notes_count"] == 2
        await ws.send_json({"type": "say", "text": "Note on Juno Vale: carried the brass lamp", "ref": "s2"})
        await next_of(ws, "card", ref="s2")
        assert {r["source"] for r in notes_rows(home)} == {"key", "chat"} and holding(home, b"brass")
        await ws.send_json({"type": "say", "text": "delete that", "ref": "q1"})
        offer = await next_of(ws, "card", kind="notice")
        await ws.send_json({"type": "strike", "id": offer["strike"]["id"]})
        struck = await next_of(ws, "event", kind="strike")
        assert {"s1", "s2"} <= set(struck["refs"])
        mine = await (await client.get("/people/wren-ito/notes")).json()
        assert [n["text"] for n in mine["notes"]] == ["Owes me the memory paper."]
        people = await (await client.get("/people")).json()
        assert [p["slug"] for p in people["people"]] == ["wren-ito"]          # nobody noted in the span alone
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    async def go() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            await scenario(client)
    asyncio.run(asyncio.wait_for(go(), 20))
    assert [(r["source"], r["text"]) for r in notes_rows(home)] == [("key", "Owes me the memory paper.")]
    assert holding(home, b"brass") == [] and holding(home, b"Juno") == []


def test_the_strike_event_names_the_notes_it_takes_for_the_phones_copy(home):
    # (Astra on 1a756d96, item 6) the phone keeps the notes its person cards carry (notes.json): the event names the
    # notes typed in the span by id (`notes`), never one from the NOTE key, and is sent again with them on a resume
    async def scenario(client) -> None:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        started = await next_of(ws, "started")
        await ws.send_json({"type": "note", "slug": "wren-ito", "name": "Wren Ito", "text": "Owes me the memory paper.",
                            "ref": "k1"})
        key = (await next_of(ws, "card", ref="k1"))["note_id"]
        await ws.send_json({"type": "say", "text": "Note on Wren Ito: her cousin smuggled a brass lamp", "ref": "s1"})
        await next_of(ws, "card", ref="s1")
        await ws.send_json({"type": "say", "text": "Note on Juno Vale: carried the brass lamp", "ref": "s2"})
        await next_of(ws, "card", ref="s2")
        typed = sorted(r["id"] for r in notes_rows(home) if r["source"] == "chat")
        assert len(typed) == 2 and key not in typed
        await ws.send_json({"type": "say", "text": "delete that", "ref": "q1"})
        offer = await next_of(ws, "card", kind="notice")
        await ws.send_json({"type": "strike", "id": offer["strike"]["id"]})
        assert (await next_of(ws, "event", kind="strike"))["notes"] == typed
        await ws.close()
        again = await client.ws_connect("/ws")
        await again.send_json({"type": "resume", "session_id": started["session_id"]})
        assert (await next_of(again, "event", kind="strike"))["notes"] == typed
        await again.send_json({"type": "stop"})
        await next_of(again, "stopped")

    async def go() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            await scenario(client)
    asyncio.run(asyncio.wait_for(go(), 20))


def test_a_strike_takes_only_the_chat_notes_of_its_says_in_its_session(home):
    s = N.store("personal")
    gone = s.add(slug="wren-ito", name="Wren Ito", text="a brass lamp", source="chat", session_id="s1", say_id="e3")
    s.remove(gone["id"])                                                    # taken back since: that row names her
    s.add(slug="wren-ito", name="Wren Ito", text="after the span", source="chat", session_id="s1", say_id="e9")
    s.add(slug="wren-ito", name="Wren Ito", text="another session's", source="chat", session_id="s2", say_id="e3")
    s.add(slug="wren-ito", name="Wren Ito", text="on the key", source="key", session_id="s1", ref="k1")
    s.add(slug="wren-ito", name="Wren Ito", text="by hand", source="cli")
    assert s.strike("s1", []) == 0
    assert s.strike("s1", {"e3"}) == 2
    assert gone["id"] not in {r["id"] for r in notes_rows(home)} and holding(home, b"brass") == []
    assert [r["text"] for r in s.notes("wren-ito")][::-1] == ["after the span", "another session's", "on the key",
                                                              "by hand"]
    assert s.strike("s1", {"e3"}) == 0                                       # a second time changes nothing
    assert N.Store(home / "personal" / "nowhere.jsonl").strike("s1", {"e3"}) == 0
    assert not (home / "personal" / "nowhere.jsonl").exists()


def test_an_append_waiting_on_the_lock_while_a_strike_replaces_the_file_lands_in_the_new_one(home, monkeypatch):
    # another process (`familiar note add`) opened notes.jsonl and waits for its lock while a strike replaces it
    s = N.store("personal")
    s.add(slug="wren-ito", name="Wren Ito", text="kept", source="cli")
    path = home / "personal" / N.FILE
    other = N.Store(path)                                                   # its own thread lock, as another process
    waiting = threading.Event()

    def flock(f, op):
        if op == fcntl.LOCK_EX:
            waiting.set()
        fcntl.flock(f, op)
    monkeypatch.setattr(N, "fcntl", SimpleNamespace(flock=flock, LOCK_EX=fcntl.LOCK_EX, LOCK_UN=fcntl.LOCK_UN))
    held = os.open(path, os.O_RDWR)
    fcntl.flock(held, fcntl.LOCK_EX)                                        # the strike holds the old file's lock
    t = threading.Thread(target=lambda: other.add(slug="wren-ito", name="Wren Ito", text="late", source="cli"))
    t.start()
    assert waiting.wait(5)
    tmp = path.with_name("swap.tmp")
    tmp.write_bytes(path.read_bytes())
    os.replace(tmp, path)                                                   # the strike's rename
    os.close(held)
    t.join(5)
    assert [r["text"] for r in notes_rows(home)] == ["kept", "late"]


def test_a_note_waiting_off_the_record_for_a_line_struck_is_never_answered(home):
    session = store.Session.create("personal", "gregorovich", "private", "file", home=home, mode="casual")
    live = server.Live(server.Hub(None, None), session, consented=True)
    typed = N.read_typed("Note on Wren Ito: her cousin smuggled a brass lamp")
    held, kept = server.TypedNote("e3", typed, []), server.TypedNote("e9", typed, [])
    live.app_held = [held, kept]
    live.strike_notes(fstrike.Struck(0.0, 60.0, says=["e3"]))
    assert live.app_held == [kept]


# --- item 9: the day's digest ----------------------------------------------------------------------------------------

CANON = ("---\ncanon: 1\nupdated: 2026-11-15\n---\n\n# I · the voice\n\nv\n\n# II · the covenant\n\nc\n\n"
         "# III · the knowing\n\nk\n")
STORY = "Her cousin smuggled a brass lamp over the border in his coat"


class Model:
    """The digest's model, made up: its answer retells whatever it was sent of the story; `during` runs as it writes."""
    model = "fake"

    def __init__(self, during=None):
        self.sent: list[str] = []
        self.during = during

    def call(self, request):
        from familiar.listener import Answer
        text = json.dumps(request)
        self.sent.append(text)
        if self.during is not None:
            self.during()
        said = "- A brass lamp, smuggled." if "brass" in text else "- A quiet day."
        return Answer(True, text=f"## What was said\n{said}\n", content=[{"type": "text", "text": said}], usage={})


@pytest.fixture
def canon(home, tmp_path, monkeypatch):
    path = tmp_path / "canon.md"
    path.write_text(CANON)
    monkeypatch.setenv("FAMILIAR_CANON_PRIVATE", str(path))
    monkeypatch.setenv("FAMILIAR_MODEL", "claude-fable-5-2")
    return path


def test_a_days_digest_made_before_the_strike_is_written_over_and_made_again_from_the_sessions_as_they_stand(
        home, canon):
    # (Astra on 9ea22921, item 9) `familiar digest` run mid-session read the line he typed; then the strike
    from familiar import digest as D
    day = None

    async def scenario(client) -> None:
        nonlocal day
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        await ws.send_json({"type": "say", "text": STORY, "ref": "s1"})
        await next_of(ws, "event", kind="say")
        day = next((home / "personal" / "sessions").iterdir()).name
        assert D.digest_main(Namespace(day=day), backend=Model()) == 0
        assert holding(home / "personal" / "digests", b"brass") == [f"{day}.md"]
        await ws.send_json({"type": "say", "text": "delete that", "ref": "q1"})
        offer = await next_of(ws, "card", kind="notice")
        await ws.send_json({"type": "strike", "id": offer["strike"]["id"]})
        await next_of(ws, "event", kind="strike")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    async def go() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            await scenario(client)
    asyncio.run(asyncio.wait_for(go(), 20))
    digests = home / "personal" / "digests"
    assert holding(home, b"brass") == [] and f"familiar digest --day {day}" in (digests / f"{day}.md").read_text()
    again = Model()
    assert D.digest_main(Namespace(day=day), backend=again) == 0              # made again: none of it is read
    assert "brass" not in again.sent[0] and holding(home, b"brass") == []
    assert len(D.read_jsonl(digests / "requests.jsonl")) == 2                 # every request's row stays


def test_a_digest_written_before_the_span_began_stands_and_none_is_made(home):
    from familiar import digest as D
    realm = home / "personal"
    (realm / "digests").mkdir(parents=True)
    path = realm / "digests" / "2026-12-05.md"
    path.write_text("# Digest\n\n- The ferry timetable.\n")
    import datetime as dt
    now = dt.datetime.now().astimezone()
    os.utime(path, (now.timestamp() - 600, now.timestamp() - 600))
    assert D.strike_day(realm, "2026-12-05", now - dt.timedelta(seconds=60)) is False
    assert path.read_text() == "# Digest\n\n- The ferry timetable.\n"
    assert D.strike_day(realm, "2026-12-06", now) is False and not (realm / "digests" / "2026-12-06.md").exists()


def test_a_digest_a_strike_took_from_while_its_model_wrote_is_kept_nowhere(home, canon, capsys):
    # the strike lands while the model writes: session.json says so (`strikes`, written before `strike_day` runs)
    from familiar import digest as D
    folder = store.Session.create("personal", "gregorovich", "private", "file", home=home, mode="casual").path
    (folder / "transcript.jsonl").write_text(json.dumps({"id": "t1", "text": STORY, "final": True,
                                                         "emitted_at": "2026-12-06T10:00:00.000-08:00"}) + "\n")
    day = folder.parent.name

    def strike() -> None:
        meta = json.loads((folder / "session.json").read_text())
        meta["strikes"] = [{"from": 0.0, "to": 60.0}]
        (folder / "session.json").write_text(json.dumps(meta))
        (folder / "transcript.jsonl").write_text("")
    assert D.digest_main(Namespace(day=day), backend=Model(during=strike)) == 1
    assert '"digest.struck_while_written"' in capsys.readouterr().err
    assert not (home / "personal" / "digests" / f"{day}.md").exists()
    assert len(D.read_jsonl(home / "personal" / "digests" / "requests.jsonl")) == 1   # its row stays, paid
    assert holding(home, b"brass") == []
    assert D.digest_main(Namespace(day=day), backend=Model()) == 0 and holding(home, b"brass") == []
