"""Wave 13, the server's side of Jev: `decide_by` at start, the `decide` message, `status.decide_by` and `status.jev`,
`Decision` items and `Reply.decision` written to decisions.jsonl (their calls to requests.jsonl), `GET /compare`,
and a revived session that keeps who decides. A listener that does not take the setting changes nothing else."""
import argparse
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import engines, protocol, server
from familiar.engines import Decision, Reply, Started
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


def call(model, step, usd, trigger="say", **more):
    return {"at": protocol.now_local(), "model": model, "trigger": trigger, "step": step, "input_tokens": 1,
            "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "usd": usd,
            "latency_s": 0.2, "ok": True, "system_sha256": "x", **more}


def part(by, role, trigger, choice, **more):
    """The listener's part of a decisions.jsonl row."""
    return {"by": by, "role": role, "trigger": trigger, "audio_end": 4.0, "pair": None,
            "model": "jev" if by == "jev" else "claude-haiku-5-5", "choice": choice, "text": None,
            "gate": None, "latency_s": 0.2, "usd": 0.00007, **more}


BARRIER = [Reply(call("barrier", "decide", 0.0))]   # a plain pass: its `done` says every earlier item was taken


class Scripted:
    """A listener that takes the w13 setting (Jev usable or not) and answers each `say` with the next scripted batch
    of `Started`, `Reply` and `Decision` items; once they run out, a plain pass."""

    def __init__(self, info, jev=True, batches=()):
        self.jev = jev
        self.by = "model"
        self.asked: list[str] = []
        self.batches = list(batches)
        self.pending: list = []                                 # replies that end while off the record

    def collect(self):
        out, self.pending = self.pending, []
        return out

    def set_decide(self, by):
        self.asked.append(by)
        self.by = by if self.jev else "model"
        return self.by

    def decide_state(self):
        return {"decide_by": self.by, "jev": self.jev}

    def set_out(self, out):
        pass

    def set_mode(self, mode):
        pass

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []

    async def said(self, text, now):
        return self.batches.pop(0) if self.batches else list(BARRIER)


def scripted(made, **kw):
    def make(info):
        made.append(Scripted(info, **kw))
        return made[-1]
    return make


def folder(sid):
    return Session.find(sid).path


def rows(sid, name):
    p = folder(sid) / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


async def say_done(ws, seen):
    """Type a line and wait for its request's `done` (and the status after it)."""
    await ws.send_json({"type": "say", "text": "a note"})
    done = await next_of(ws, "listener", seen, state="done")
    await next_of(ws, "status", seen)
    return done


def test_start_decide_by_reaches_the_listener_and_status_shows_what_is_in_force(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    made: list[Scripted] = []

    async def scenario() -> None:
        for jev, asked, in_force in ((True, "jev", "jev"), (True, "both", "both"), (False, "jev", "model")):
            hub = server.Hub(None, scripted(made, jev=jev))
            async with TestClient(TestServer(server.build_app(hub))) as client:
                ws = await client.ws_connect("/ws")
                await ws.send_json({**START, "decide_by": asked})
                started = await next_of(ws, "started")
                status = await next_of(ws, "status")
                assert (started["decide_by"], status["decide_by"], status["jev"]) == (in_force, in_force, jev)
                assert made[-1].asked == [asked]          # told once, at the start, what the session asks for
                assert json.loads((folder(started["session_id"]) / "session.json").read_text())["decide_by"] == asked
                await ws.send_json({"type": "stop"})
                await next_of(ws, "stopped")

    asyncio.run(scenario())


def test_the_default_comes_from_the_environment_and_a_bad_one_stops_serve(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_DECIDE_BY", "both")
    made: list[Scripted] = []

    async def scenario() -> None:
        hub = server.Hub(None, scripted(made))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            assert (await next_of(ws, "started"))["decide_by"] == "both"
            assert made[-1].asked == ["both"]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    monkeypatch.setenv("FAMILIAR_DECIDE_BY", "haiku")
    with pytest.raises(ValueError, match="FAMILIAR_DECIDE_BY"):
        server.Hub(None, None)
    args = argparse.Namespace(stub=True, stt="fake", listener="fake", proposal_ttl=None, tls_cert=None, tls_key=None,
                              host="127.0.0.1", port=0, ready_file=None)
    assert asyncio.run(server.serve(args)) == 2


def test_a_bad_decide_by_is_refused_like_a_bad_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, scripted([]))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            for bad in ("haiku", None, ""):
                ws = await client.ws_connect("/ws")
                await ws.send_json({**START, "decide_by": bad})
                err = await next_of(ws, "error")
                assert err["code"] == protocol.DECIDE_INVALID == "decide_invalid"
                assert (await ws.receive()).type.name in ("CLOSE", "CLOSED")

    asyncio.run(scenario())
    assert not (tmp_path / "personal" / "sessions").exists()


def test_a_switch_the_listener_could_not_make_is_reported_as_what_still_decides_and_never_retried(tmp_path,
                                                                                                 monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    made: list[Scripted] = []

    async def scenario() -> None:
        hub = server.Hub(None, scripted(made))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await next_of(ws, "started")
            await ws.send_json({"type": "decide", "by": "both"})
            await next_of(ws, "event", kind="decide", by="both")
            listener = made[-1]
            real = listener.set_decide

            def broken(by):
                raise RuntimeError("the shadow cannot be built")

            listener.set_decide = broken
            await ws.send_json({"type": "decide", "by": "jev"})
            event = await next_of(ws, "event", kind="decide")
            status = await next_of(ws, "status")
            assert (event["by"], status["decide_by"]) == ("both", "both")
            listener.set_decide = real                    # the server tells the listener its settings at every switch
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", kind="ai_out")
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", kind="ai_in")
            assert (listener.by, (await next_of(ws, "status"))["decide_by"]) == ("both", "both")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())


def test_decide_switches_records_the_event_and_broadcasts_status(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    made: list[Scripted] = []

    async def scenario() -> list[str]:
        sids = []
        for jev in (True, False):
            hub = server.Hub(None, scripted(made, jev=jev))
            async with TestClient(TestServer(server.build_app(hub))) as client:
                ws = await client.ws_connect("/ws")
                await ws.send_json({"type": "decide", "by": "jev"})          # no session yet
                assert (await next_of(ws, "error"))["code"] == "bad_message"
                await ws.send_json(START)
                sid = (await next_of(ws, "started"))["session_id"]
                sids.append(sid)
                viewer = await client.ws_connect("/ws")
                await viewer.send_json({"type": "watch", "session_id": sid})
                await next_of(viewer, "status")
                for by, conn in (("jev", ws), ("both", viewer), ("model", ws)):   # the producer or a viewer
                    await conn.send_json({"type": "decide", "by": by})
                    event = await next_of(ws, "event", kind="decide")
                    status = await next_of(ws, "status")
                    want = by if jev else "model"
                    assert (event["by"], status["decide_by"], status["jev"]) == (want, want, jev)
                assert made[-1].asked == ["model", "jev", "both", "model"]
                seen: list[dict] = []
                await ws.send_json({"type": "decide", "by": "model"})        # what it already asks for: nothing
                await ws.send_json({"type": "decide", "by": "haiku"})
                assert (await next_of(ws, "error", seen))["code"] == "decide_invalid"
                assert not [m for m in seen if m.get("kind") == "decide"]
                await ws.send_json({"type": "stop"})
                await next_of(ws, "stopped")
        return sids

    sids = asyncio.run(scenario())
    assert [e["by"] for e in rows(sids[0], "events.jsonl") if e["kind"] == "decide"] == ["jev", "both", "model"]
    assert [e["by"] for e in rows(sids[1], "events.jsonl") if e["kind"] == "decide"] == ["model", "model", "model"]


def test_a_decision_is_logged_with_its_calls_and_spend_and_shows_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    jev_call = call("jev", "gate", 0.00007, trigger="gate")
    shadow_call = call("claude-haiku-5-5", "decide", 0.0003, trigger="pause", shadow=True)
    batches = [
        [Started(5, "gate"), Decision(part("jev", "decide", "line", "fact"), (jev_call,), key=5)],   # under way
        [Reply(call("claude-opus-5-5", "compose", 0.01, trigger="gate"), key=5,
               decision=part("jev", "decide", "gate", "nothing", model="claude-opus-5-5")),
         Decision(part("model", "shadow", "pause", "nothing"), (shadow_call,), key=5),         # after it ended
         Decision(part("jev", "decide", "line", "nothing"), (jev_call,))],                       # no request
    ]

    async def scenario() -> str:
        hub = server.Hub(None, scripted([], batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            await next_of(ws, "status")
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": "a note"})
            assert (await next_of(ws, "listener", seen, state="thinking"))["id"] == "r1"
            assert (await say_done(ws, seen))["id"] == "r1"
            done = await say_done(ws, seen)                    # the barrier: everything before it was taken
            assert done["spend_usd"] == pytest.approx(0.00007 + 0.01 + 0.0003 + 0.00007)
            assert not [m for m in seen if m["type"] in ("card", "proposal")]
            assert sum(1 for m in seen if m["type"] == "status") == 2   # one per `done`, none per decision
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    reqs = [r for r in rows(sid, "requests.jsonl") if r["model"] != "barrier"]
    assert [(r["model"], r["listener_id"], r["card_id"], r["proposal_id"], r.get("shadow")) for r in reqs] == [
        ("jev", "r1", None, None, None), ("claude-opus-5-5", "r1", None, None, None),
        ("claude-haiku-5-5", "r1", None, None, True), ("jev", None, None, None, None)]
    decisions = rows(sid, "decisions.jsonl")
    assert [(d["by"], d["role"], d["trigger"], d["listener_id"], d["card_id"], d["proposal_id"], d.get("shown"))
            for d in decisions] == [
        ("jev", "decide", "line", "r1", None, None, None), ("jev", "decide", "gate", "r1", None, None, False),
        ("model", "shadow", "pause", "r1", None, None, None), ("jev", "decide", "line", None, None, None, None)]
    assert all(d["at"][:10] == protocol.now_local()[:10] and d["at"][-6] in "+-" for d in decisions)   # local
    meta = json.loads((folder(sid) / "session.json").read_text())
    assert meta["spend"]["usd"] == pytest.approx(0.01044)   # the session's spend is the sum of requests.jsonl


def test_a_reply_with_a_decision_writes_one_row_with_what_showed_or_why_not(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    writer = call("claude-opus-5-5", "compose", 0.01, trigger="gate")
    batches = [
        [Started(1, "gate"), Reply(writer, {"kind": "fact", "text": "It was 1997."}, key=1,
                                   decision=part("jev", "decide", "gate", "fact", text="It was 1997."))],
        [Reply(writer, proposal={"text": "Say this aloud."},                  # (Dec 5) a card he reads, even in talk
               decision=part("jev", "decide", "gate", "say", text="Say this aloud."))],
        [Reply(writer, held="card_gap", decision=part("model", "decide", "pause", "comment"))],   # the listener's
        [Reply(writer, reason="nothing", decision=part("jev", "decide", "gate", "nothing", held="superseded"))],
        [Reply(writer, reason="nothing", typed=("a note",),                    # a notice is never the row's card
               decision=part("model", "decide", "say", "nothing"))],
    ]

    async def scenario() -> str:
        hub = server.Hub(None, scripted([], batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)                          # talk mode, the default
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            dones = [await say_done(ws, seen) for _ in batches]
            assert [(d["outcome"], d["held"], d["card_id"], d["proposal_id"]) for d in dones] == [
                ("card", None, "c1", None), ("card", None, "c2", None), ("held", "card_gap", None, None),
                ("pass", None, None, None), ("pass", None, "c3", None)]
            assert [m["kind"] for m in seen if m["type"] == "card"] == ["fact", "comment", "notice"]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    got = [(d["listener_id"], d["choice"], d["shown"], d["held"], d["card_id"], d["proposal_id"])
           for d in rows(sid, "decisions.jsonl")]
    assert got == [("r1", "fact", True, None, "c1", None), ("r2", "say", True, None, "c2", None),
                   ("r3", "comment", False, "card_gap", None, None), ("r4", "nothing", False, "superseded", None, None),
                   ("r5", "nothing", False, None, None, None)]


def test_a_listener_without_the_setting_decides_by_model_and_writes_no_decisions(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> list[str]:
        sids = []
        for factory, start, switch in ((engines.listener_factory("fake"), START, "jev"),
                                       (engines.listener_factory("fake"), {**START, "decide_by": "jev"}, "both"),
                                       (None, {**START, "decide_by": "both"}, "jev")):
            hub = server.Hub(None, factory)
            async with TestClient(TestServer(server.build_app(hub))) as client:
                ws = await client.ws_connect("/ws")
                await ws.send_json(start)
                started = await next_of(ws, "started")
                sids.append(started["session_id"])
                status = await next_of(ws, "status")
                assert (started["decide_by"], status["decide_by"], status["jev"]) == ("model", "model", False)
                if factory is not None:
                    for _ in range(3):                         # the fake cards on its third
                        await ws.send_json({"type": "say", "text": "a note"})
                        await next_of(ws, "listener", state="done")
                await ws.send_json({"type": "decide", "by": switch})
                assert (await next_of(ws, "event", kind="decide"))["by"] == "model"
                assert (await next_of(ws, "status"))["decide_by"] == "model"
                await ws.send_json({"type": "stop"})
                await next_of(ws, "stopped")
        return sids

    sids = asyncio.run(scenario())
    for sid in sids:
        assert not (folder(sid) / "decisions.jsonl").exists()
    assert [c["kind"] for c in rows(sids[0], "cards.jsonl")] == ["comment"]


def test_compare_serves_the_page_of_a_session_with_decisions_and_404_otherwise(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    gate = {"choice": "unsure_fact", "kind": "fact", "p_open": 0.93, "worth_a_glance": 0.8, "mid_thought": 0.1,
            "covered": 0.05, "private": 0.02, "open": True, "hold": None}
    batches = [[Started(1, "pause"),
                Reply(call("claude-haiku-5-5", "decide", 0.0003, trigger="pause"),
                      {"kind": "fact", "text": "It was 1997."}, key=1,
                      decision=part("model", "decide", "pause", "fact", pair="a1", text="It was 1997.")),
                Decision(part("jev", "shadow", "pair", "fact", pair="a1", gate=gate),
                         (call("jev", "gate", 0.00007, trigger="pair", shadow=True),), key=1)]]

    async def scenario() -> None:
        sids = []
        for factory in (scripted([], batches=batches), engines.listener_factory("fake")):
            hub = server.Hub(None, factory)
            async with TestClient(TestServer(server.build_app(hub))) as client:
                ws = await client.ws_connect("/ws")
                await ws.send_json(START)
                sids.append((await next_of(ws, "started"))["session_id"])
                await say_done(ws, [])
                await say_done(ws, [])
                await ws.send_json({"type": "stop"})
                await next_of(ws, "stopped")
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            page = await client.get("/compare", params={"session": sids[0]})
            assert page.status == 200 and page.content_type == "text/html"
            assert sids[0] in await page.text()
            none = await client.get("/compare", params={"session": sids[1]})
            assert none.status == 404 and "no decisions" in await none.text()
            for sid in ("20260101-000000-abcdef", "*", "../personal", ""):
                missing = await client.get("/compare", params={"session": sid})
                assert missing.status == 404 and "no session" in await missing.text()

    asyncio.run(scenario())


def test_a_revived_session_keeps_who_decides(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    first: list[Scripted] = []
    second: list[Scripted] = []

    async def scenario() -> None:
        hub = server.Hub(None, scripted(first))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            await ws.send_json({"type": "decide", "by": "both"})
            await next_of(ws, "event", kind="decide")
            await ws.close()                                   # the server goes down with the session open
        assert server.session_decide_by(Session.find(sid), "model") == "both"
        hub = server.Hub(None, scripted(second))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            await next_of(ws, "resumed")
            status = await next_of(ws, "status")
            assert (status["decide_by"], status["jev"]) == ("both", True)
            assert second[-1].asked == ["both"]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
            viewer = await client.ws_connect("/ws")             # from disk: the last `decide`, and no Jev
            await viewer.send_json({"type": "watch", "session_id": sid})
            status = await next_of(viewer, "status")
            assert (status["decide_by"], status["jev"]) == ("both", False)
        meta = {"session_id": "x", "realm": "personal", "decide_by": "jev"}
        assert server.session_decide_by(Session(tmp_path, meta), "model") == "jev"   # no event: the start's

    asyncio.run(scenario())


# --- the quick card and its replacement, and the notice the listener asks for --------------------------------------

QUICK = {"kind": "fact", "text": "The paper is from 1997."}
WRITTEN = {"kind": "fact", "text": "The paper is from 1997, by Hochreiter and Schmidhuber."}
PRIVATE = "Someone asked to keep that off the record. Go off the record?"


def quick_reply(key, card=QUICK, **kw):
    return Reply(call("claude-haiku-5-5", "decide", 0.0003, trigger="gate"), card, key=key,
                 decision=part("jev", "decide", "gate", "fact" if card else "nothing", step="quick"), **kw)


def written_reply(replaces, card=WRITTEN):
    return Reply(call("claude-opus-5-5", "compose", 0.01, trigger="gate"), card, replaces=replaces,
                 decision=part("jev", "decide", "gate", "fact", step="write", model="claude-opus-5-5",
                               text=card["text"]))


def test_the_writers_card_takes_the_quick_cards_place(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    batches = [[Started(3, "gate"), quick_reply(3)], [written_reply(3)]]

    async def scenario() -> str:
        hub = server.Hub(None, scripted([], batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            first, second = await say_done(ws, seen), await say_done(ws, seen)
            assert [(c["id"], c.get("replaces"), c["text"]) for c in seen if c["type"] == "card"] == [
                ("c1", None, QUICK["text"]), ("c2", "c1", WRITTEN["text"])]
            assert [(d["id"], d["outcome"], d["card_id"]) for d in (first, second)] == [("r1", "card", "c1"),
                                                                                         ("r2", "card", "c2")]
            assert next(m for m in seen if m["type"] == "listener" and m["id"] == "r2")["trigger"] == "gate"
            viewer = await client.ws_connect("/ws")             # a late viewer: both cards, in order
            await viewer.send_json({"type": "watch", "session_id": sid})
            history: list[dict] = []
            await next_of(viewer, "status", history)
            assert [(m["id"], m.get("replaces")) for m in history if m["type"] == "card"] == [("c1", None),
                                                                                               ("c2", "c1")]
            for target in ("c1", "c2"):                         # the old card stays reactable
                await viewer.send_json({"type": "react", "id": target, "verdict": "like", "via": "phone"})
                assert (await next_of(viewer, "event", kind="react"))["target_id"] == target
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    assert [(c["id"], c.get("replaces")) for c in rows(sid, "cards.jsonl")] == [("c1", None), ("c2", "c1")]
    assert [(d["step"], d["listener_id"], d["card_id"], d["shown"], d.get("replaces"))
            for d in rows(sid, "decisions.jsonl")] == [("quick", "r1", "c1", True, None),
                                                       ("write", "r2", "c2", True, "c1")]


def test_a_writers_card_whose_quick_card_did_not_show_goes_out_as_any_card(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    batches = [[Started(4, "gate"), quick_reply(4, None, reason="nothing")],    # the quick reply showed nothing
               [written_reply(4)],
               [written_reply(99, {"kind": "fact", "text": "A reply to no request of this session."})]]

    async def scenario() -> str:
        hub = server.Hub(None, scripted([], batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            dones = [await say_done(ws, seen) for _ in batches]
            assert [(d["outcome"], d["card_id"]) for d in dones] == [("pass", None), ("card", "c1"), ("card", "c2")]
            assert [(c["id"], "replaces" in c) for c in seen if c["type"] == "card"] == [("c1", False), ("c2", False)]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    assert not [c for c in rows(sid, "cards.jsonl") if "replaces" in c]
    assert not [d for d in rows(sid, "decisions.jsonl") if "replaces" in d]


def test_a_notice_the_listener_asks_for_shows_unless_off_the_record_or_invalid(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    made: list[Scripted] = []

    def notice_reply(text, key=None):
        return Reply(call("jev", "gate", 0.00007, trigger="private"), notice=text, key=key,
                     decision=part("jev", "decide", "private", "notice", text=text))

    batches = [[Started(6, "private"), notice_reply(PRIVATE, key=6)], [notice_reply("   ")],
               [notice_reply(" ".join(["word"] * protocol.CARD_MAX_WORDS))]]

    async def scenario() -> str:
        hub = server.Hub(None, scripted(made, batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            dones = [await say_done(ws, seen) for _ in batches]
            made[-1].pending = [notice_reply(PRIVATE)]          # it ends while off the record
            await ws.send_json({"type": "ai_out"})
            dones.append(await next_of(ws, "listener", seen, state="done"))
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", seen, kind="ai_in")
            assert [(d["outcome"], d["held"], d["card_id"]) for d in dones] == [
                ("card", None, "c1"), ("held", "invalid", None), ("held", "invalid", None),
                ("held", "off_record", None)]
            assert next(m for m in seen if m["type"] == "listener" and m["id"] == "r1")["trigger"] == "private"
            assert [(c["id"], c["kind"], c["text"]) for c in seen if c["type"] == "card"] == [("c1", "notice", PRIVATE)]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    assert [(c["kind"], c["text"]) for c in rows(sid, "cards.jsonl")] == [("notice", PRIVATE)]
    assert [(d["choice"], d["card_id"], d["shown"], d["held"]) for d in rows(sid, "decisions.jsonl")] == [
        ("notice", "c1", True, None), ("notice", None, False, "invalid"), ("notice", None, False, "invalid"),
        ("notice", None, False, "off_record")]
    assert [r["card_id"] for r in rows(sid, "requests.jsonl")] == [None] * 4   # the server's card, on no call's row


# --- F60: a gate request's pending card -------------------------------------------------------------------------------

PENDING = {"moment": {"nothing": 0.08, "unsure_fact": 0.88, "open_question": 0.01, "invites_question": 0.01,
                      "worth_keeping": 0.01, "asked_assistant": 0.01}, "worth_a_glance": 0.88}


def card_reply(key, text, **kw):
    return Reply(call("claude-opus-5-5", "write", 0.01, trigger="gate"), {"kind": "fact", "text": text}, key=key,
                 decision=part("jev", "decide", "gate", "fact", step="write", text=text), **kw)


def test_the_card_that_ends_a_gate_request_takes_the_place_of_its_pending_card(tmp_path, monkeypatch):
    """A gate request's `thinking` carries Jev's moment, so the phone shows a pending card under its `r<n>`; a client
    that attaches while it is under way is sent that `thinking` too. The quick card takes the pending card's place
    and is marked `quick`; the writer's then takes the quick card's; a card that ends a gate request alone takes the
    pending card's place. The answer to his typed line, a request of the model's own and a gate request without `jev`
    never do, and decisions.jsonl names only cards."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    answer = Reply(call("claude-haiku-5-5", "decide", 0.0003, trigger="gate"), {"kind": "answer", "text": "1997."},
                   key=4, typed=("a note",))
    batches = [[Started(3, "gate", jev=PENDING)],                           # r1, under way
               [quick_reply(3, quick=True)],                                 # c1 ends r1
               [written_reply(3)],                                           # r2: c2 in c1's place
               [Started(4, "gate", jev=PENDING), answer],                    # r3: his line answered as the gate began
               [Started(5, "gate", jev=PENDING), card_reply(5, "Written first.")],   # r4
               [Started(6, "pause"), card_reply(6, "The model's own.")],    # r5
               [Started(7, "gate"), card_reply(7, "In talk mode.")],         # r6: the listener sent no `jev`
               [Started(8, "gate", jev=PENDING), quick_reply(8, None, reason="nothing")]]   # r7: nothing written

    async def scenario() -> str:
        hub = server.Hub(None, scripted([], batches=batches))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "decide_by": "jev"})
            sid = (await next_of(ws, "started"))["session_id"]
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": "a note"})
            thinking = await next_of(ws, "listener", seen, state="thinking")
            assert (thinking["id"], thinking["trigger"], thinking["jev"]) == ("r1", "gate", PENDING)
            viewer = await client.ws_connect("/ws")             # attaches while it is under way
            await viewer.send_json({"type": "watch", "session_id": sid})
            await next_of(viewer, "status")
            assert await next_of(viewer, "listener") == thinking
            dones = [await say_done(ws, seen) for _ in batches[1:]]
            assert [(d["id"], d["outcome"], d["card_id"]) for d in dones] == [
                ("r1", "card", "c1"), ("r2", "card", "c2"), ("r3", "card", "c3"), ("r4", "card", "c4"),
                ("r5", "card", "c5"), ("r6", "card", "c6"), ("r7", "pass", None)]
            cards = [m for m in seen if m["type"] == "card"]
            assert [(c["id"], c.get("replaces"), c.get("quick")) for c in cards] == [
                ("c1", "r1", True), ("c2", "c1", None), ("c3", None, None), ("c4", "r4", None), ("c5", None, None),
                ("c6", None, None)]
            assert seen.index(cards[0]) < seen.index(dones[0])  # the card, then the `done` of its request
            thinkings = {m["id"]: m for m in seen if m["type"] == "listener" and m["state"] == "thinking"}
            assert [(i, m["trigger"], m.get("jev")) for i, m in thinkings.items()] == [
                ("r1", "gate", PENDING), ("r2", "gate", None), ("r3", "gate", PENDING), ("r4", "gate", PENDING),
                ("r5", "pause", None), ("r6", "gate", None), ("r7", "gate", PENDING)]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")
        return sid

    sid = asyncio.run(scenario())
    assert [(c["id"], c.get("replaces"), c.get("quick")) for c in rows(sid, "cards.jsonl")] == [
        ("c1", "r1", True), ("c2", "c1", None), ("c3", None, None), ("c4", "r4", None), ("c5", None, None),
        ("c6", None, None)]
    assert [(d["listener_id"], d["card_id"], d.get("replaces")) for d in rows(sid, "decisions.jsonl")] == [
        ("r1", "c1", None), ("r2", "c2", "c1"), ("r4", "c4", None), ("r5", "c5", None), ("r6", "c6", None),
        ("r7", None, None)]
