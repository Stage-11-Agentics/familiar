"""Wave 5, the server: every listener request is a `listener` thinking then done on the producer and every viewer;
each model call is its own row; only `keep` accepts a proposal (a rating or a stop never speaks it)."""
import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from familiar import engines, protocol, server
from familiar.store import Session

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}


async def next_of(ws, type_, seen=None, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if seen is not None:
            seen.append(msg)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


async def barrier(ws, seen):
    """Everything sent to `ws` before this point has arrived (a react on an unknown id answers on the same socket)."""
    await ws.send_json({"type": "react", "id": "barrier", "verdict": "keep"})
    await next_of(ws, "error", seen, code="unknown_id")


def rows(home, name):
    d = next((home / "personal" / "sessions").glob("*/*"))
    return [json.loads(x) for x in (d / name).read_text().splitlines() if x.strip()]


def test_listener_messages_rows_and_a_late_viewer(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            for _ in range(3):                                  # the fake cards on its third trigger
                await ws.send_json({"type": "say", "text": "a note"})
                await next_of(ws, "listener", seen, state="done")
            got = [m for m in seen if m["type"] in ("listener", "card")]
            assert [(m["type"], m.get("id"), m.get("state")) for m in got] == [
                ("listener", "r1", "thinking"), ("listener", "r1", "done"), ("listener", "r2", "thinking"),
                ("listener", "r2", "done"), ("listener", "r3", "thinking"), ("card", "c1", None),
                ("listener", "r3", "done")]
            thinking, done = got[0], got[1]
            assert thinking["trigger"] == "say" and protocol.now_local()[:10] == thinking["at"][:10]
            assert done["outcome"] == "pass" and done["held"] is None and done["card_id"] is None
            assert done["calls"] == [{"model": "fake", "usd": 0.0, "latency_s": 0.0, "tools": []}]
            assert done["spend_usd"] == 0.0
            assert (got[-1]["outcome"], got[-1]["card_id"], got[-1]["proposal_id"]) == ("card", "c1", None)
            viewer = await client.ws_connect("/ws")             # a late viewer is told the newest done after status
            await viewer.send_json({"type": "watch", "session_id": sid})
            await next_of(viewer, "status")
            assert (await next_of(viewer, "listener"))["id"] == "r3"
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert [(r["listener_id"], r["card_id"]) for r in rows(tmp_path, "requests.jsonl")] == [
        ("r1", None), ("r2", None), ("r3", "c1")]


class TwoCalls:
    """A listener whose one request is two model calls: a card from the composer (PROTOCOL.md w5)."""

    def __init__(self, info):
        pass

    @staticmethod
    def row(model, step, usd):
        return {"at": protocol.now_local(), "model": model, "trigger": "say", "step": step, "input_tokens": 1,
                "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "usd": usd,
                "latency_s": 1.5, "ok": True, "system_sha256": "x"}

    async def said(self, text, now):
        return [engines.Started(7, "say"),
                engines.Reply(self.row("claude-haiku-5-5", "decide", 0.0001), {"kind": "fact", "text": "composed"},
                              compose=self.row("claude-opus-5-5", "compose", 0.02), key=7)]

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []


def test_two_calls_two_rows_the_card_on_the_composers(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, TwoCalls)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "a note"})
            done = await next_of(ws, "listener", state="done")
            assert (done["id"], done["outcome"], done["card_id"]) == ("r1", "card", "c1")
            assert [c["model"] for c in done["calls"]] == ["claude-haiku-5-5", "claude-opus-5-5"]
            assert done["spend_usd"] == 0.0201
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert [(r["model"], r["listener_id"], r["card_id"]) for r in rows(tmp_path, "requests.jsonl")] == [
        ("claude-haiku-5-5", "r1", None), ("claude-opus-5-5", "r1", "c1")]


def test_nothing_a_card_is_rated_or_kept_with_ever_speaks(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "mode": "casual"})
            await next_of(ws, "started")
            seen: list[dict] = []
            for _ in range(4):                                  # the fake proposes on its fourth trigger
                await ws.send_json({"type": "say", "text": "a note"})
                await next_of(ws, "listener", seen, state="done")
            assert not [m for m in seen if m["type"] == "proposal"]    # (Dec 5) the fake's line is a card
            prop = next(m for m in seen if m["type"] == "card" and m.get("would_say"))
            assert prop["kind"] == "comment" and prop["text"].startswith("fake proposal")
            mark = len(seen)
            for verdict in (*protocol.FEEDBACK, "stop", "keep"):
                await ws.send_json({"type": "react", "id": prop["id"], "verdict": verdict, "via": "phone"})
                await next_of(ws, "event", seen, kind="react", verdict=verdict)
            await barrier(ws, seen)
            assert not [m for m in seen[mark:] if m["type"] == "speak" or m.get("kind") == "proposal_closed"]
            await ws.send_json({"type": "react", "id": prop["id"], "verdict": "maybe"})
            assert (await next_of(ws, "error", seen))["code"] == "bad_message"
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert not [e for e in rows(tmp_path, "events.jsonl") if e["kind"] in ("proposal_closed", "speak")]


def test_listener_count_survives_a_restart(tmp_path):
    s = Session(tmp_path, {"session_id": "x", "realm": "personal"})
    (tmp_path / "requests.jsonl").write_text("\n".join(json.dumps(r) for r in (
        {"usd": 0}, {"listener_id": "r2"}, {"listener_id": "r11"}, {"listener_id": "bad"})) + "\n")
    assert server.listener_count(s) == 11


# --- the w5 review ---------------------------------------------------------------------------------------------------

class Slow:
    """A deciding model that takes `seconds` to answer with a card, on its own thread like the live backend."""

    model, guarded = "claude-haiku-5-5", True

    def __init__(self, seconds: float):
        self.seconds = seconds

    def call(self, request):
        import time

        from familiar import listener as fl
        time.sleep(self.seconds)
        text = '{"kind": "comment", "text": "made before the pause"}'
        return fl.Answer(True, text=text, content=[{"type": "text", "text": text}],
                         usage={"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0,
                                "cache_creation_input_tokens": 0})


def slow_listener(info):
    from familiar import listener as fl
    return fl.SessionListener(fl.make_engine(info.realm, info.canon, info.agent, Slow(0.6), compose_for="proposals"))


def test_a_reply_that_ends_off_the_record_is_held_and_done_at_once(tmp_path, monkeypatch):
    """Review item 1: thinking, then off the record, then the request ends. Its `done` goes out while still off, held
    `off_record`, and its card never shows, then or after coming back on. (w8) The line was typed, so once he is back
    on, and not before, a notice says why it got no answer."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, slow_listener)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": "a note"})
            await next_of(ws, "listener", seen, state="thinking")
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", seen, kind="ai_out")
            done = await asyncio.wait_for(next_of(ws, "listener", seen, state="done"), 3)
            assert (done["outcome"], done["held"], done["card_id"]) == ("held", "off_record", None)
            assert not [m for m in seen if m["type"] == "card"]
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", seen, kind="ai_in")
            await asyncio.sleep(1.5)
            await barrier(ws, seen)
            assert [(m["kind"], m["text"]) for m in seen if m["type"] == "card"] == [
                ("notice", protocol.no_answer("a note", "off_record"))]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert [c["kind"] for c in rows(tmp_path, "cards.jsonl")] == ["notice"]
    assert [r["card_id"] for r in rows(tmp_path, "requests.jsonl")] == [None]


class Reacts:
    """A listener that keeps every react it is given."""

    seen: list = []

    def __init__(self, info):
        pass

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []

    async def said(self, text, now):
        row = TwoCalls.row("claude-haiku-5-5", "decide", 0.0)
        return [engines.Reply(row, {"kind": "fact", "text": "a fact worth a glance"})]

    async def react(self, target_id, verdict, via, now, about=None):
        Reacts.seen.append((target_id, verdict, about))
        return []


def test_a_react_says_what_it_was_about(tmp_path, monkeypatch):
    """Review item 5: the model never sees ids, so a rating carries the kind and text of what it rates."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    Reacts.seen = []

    async def scenario() -> None:
        hub = server.Hub(None, Reacts)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "say", "text": "a note"})
            card = await next_of(ws, "card")
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "too_basic", "via": "phone"})
            await next_of(ws, "event", kind="react")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    assert Reacts.seen == [("c1", "too_basic", {"kind": "fact", "text": "a fact worth a glance"})]


def test_listener_ids_survive_a_restart_with_no_request_rows(tmp_path, monkeypatch):
    """Review item 10: a request that wrote no row still used its id; the session keeps the highest id sent."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            for _ in range(2):
                await ws.send_json({"type": "say", "text": "a note"})
                await next_of(ws, "listener", state="done")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        d = next((tmp_path / "personal" / "sessions").glob("*/*"))
        meta = json.loads((d / "session.json").read_text())
        assert meta["listener_ids"] == 2
        (d / "requests.jsonl").write_text("")               # as if no request had written a row
        live = server.Hub(None, None).revive(Session(d, {**meta, "stopped_at": None}))
        assert live.new_id("r") == "r3"

    asyncio.run(scenario())
