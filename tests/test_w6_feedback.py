"""Wave 6, feedback (Atin, Nov 30: "be sure to have a general like and don't like", then why): every new verdict is
accepted, carried to the listener's next request in his words, and never accepts, speaks or closes a proposal; the
w5 phone's verdicts stay accepted."""
import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import Script, engine
from test_w5_server import START, barrier, next_of, rows

from familiar import canon as fcanon
from familiar import listener as fl
from familiar import protocol, server

W6 = ("like", "excellent", "right_time", "new_to_me", "right_level", "useful",
      "dislike", "not_great", "wrong_time", "too_basic", "too_technical", "miss")
W5 = ("decent",)
LINE = "Ask the panel which site they would build first."


def test_the_verdicts_by_side():
    assert set(protocol.FEEDBACK) == set(W6) | set(W5)
    assert set(protocol.LIKED) == {"like", "excellent", "right_time", "new_to_me", "right_level", "useful", "decent"}
    assert set(protocol.DISLIKED) == {"dislike", "not_great", "wrong_time", "too_basic", "too_technical", "miss"}
    assert not set(protocol.LIKED) & set(protocol.DISLIKED)
    assert {"keep", "dismiss", "stop", *W6, *W5} == set(protocol.VERDICTS)
    frame = fcanon.listening_frame("personal")
    assert all(words in frame for words in protocol.FEEDBACK.values())


def test_a_like_then_a_reason_carries_only_the_reason():
    e = engine(Script("claude-haiku-5-5", []))
    about = {"kind": "question", "text": "Ask how a cell would know the target shape was rewritten."}
    e.react("c1", "like", "phone", about)
    e.react("c1", "excellent", "phone", about)
    e.react("c2", "dislike", "phone")
    e.react("c2", "too_technical", "phone")
    e.react("c3", "like", "phone")
    assert e.reacts == [
        '<atin_reacted id="c1" kind="question" text="Ask how a cell would know the target shape was rewritten." '
        'verdict="excellent" via="phone">Excellent</atin_reacted>',
        '<atin_reacted id="c2" verdict="too_technical" via="phone">Too technical</atin_reacted>',
        '<atin_reacted id="c3" verdict="like" via="phone">Liked it</atin_reacted>']


def scripted_listener(script: Script):
    def make(info):
        return fl.SessionListener(fl.make_engine(info.realm, info.canon, info.agent, script))
    return make


def test_every_verdict_is_carried_and_none_speaks_or_closes_a_proposal(tmp_path, monkeypatch):
    """Through the server and the real listener engine: a proposal, then each verdict on it followed by a `say`; each
    request carries the verdict just given, in Atin's words, about the proposal's line. Only `keep` speaks it."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setattr(server, "TICK_EVERY", 0.02)      # a reply is collected at the next tick: 1 s a verdict else
    noted = json.dumps({"kind": "answer", "text": "Noted."})   # (w8) a typed line is always answered
    script = Script("claude-haiku-5-5", [json.dumps({"kind": "say", "text": LINE}), *[noted] * len((*W6, *W5))])

    async def scenario() -> None:
        hub = server.Hub(None, scripted_listener(script))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({**START, "mode": "casual"})
            await next_of(ws, "started")
            seen: list[dict] = []
            await ws.send_json({"type": "say", "text": "a note"})
            prop = await next_of(ws, "card", seen)             # (Dec 5) a line to say is an answer card he reads
            await next_of(ws, "listener", seen, state="done")
            mark = len(seen)
            for verdict in (*W6, *W5):
                await ws.send_json({"type": "react", "id": prop["id"], "verdict": verdict, "via": "phone"})
                event = await next_of(ws, "event", seen, kind="react", verdict=verdict)
                assert (event["target_id"], event["via"]) == (prop["id"], "phone")
                await ws.send_json({"type": "say", "text": f"after {verdict}"})
                await next_of(ws, "listener", seen, state="done")
                turn = json.dumps(script.requests[-1]["messages"][-1])
                words = protocol.FEEDBACK[verdict].replace('"', '\\"')
                assert f'verdict=\\"{verdict}\\" via=\\"phone\\">{words}</atin_reacted>' in turn, (verdict, turn)
                assert 'kind=\\"answer\\" text=\\"Ask the panel' in turn
            await barrier(ws, seen)
            assert not [m for m in seen[mark:] if m["type"] in ("speak", "proposal")
                        or m.get("kind") == "proposal_closed"]
            await ws.send_json({"type": "react", "id": prop["id"], "verdict": "keep", "via": "phone"})
            await next_of(ws, "event", seen, kind="react", verdict="keep")
            await barrier(ws, seen)
            assert not [m for m in seen if m["type"] == "speak"]
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped")

    asyncio.run(scenario())
    reacts = [e["verdict"] for e in rows(tmp_path, "events.jsonl") if e["kind"] == "react"]
    assert reacts == [*W6, *W5, "keep"]
    assert not [e for e in rows(tmp_path, "events.jsonl") if e["kind"] in ("proposal_closed", "speak")]
