"""W20 Mixer, the phone's side against a server without the Mixer (main at 62022da2, and any server with FAMILIAR_MIXER
off): the phone sends its live lever set whole, `prefs` with `spacing`, `writer`, `angle` and `spoken` beside `cards`
and `deep`, and the gate as `decide`, at each link and each change. Such a server takes `cards` and `deep` as before,
leaves the rest out of its events and session.json, answers no error, and its `status` carries no `spend`. Every
conversation here is synthetic, and no test calls a model."""
import json

from test_w5_server import START, barrier, next_of, rows
from test_w16_wake import serve
from test_w18_deep import deep_engine

from familiar import listener as fl
from familiar import server

MIXER_KEYS = ("spacing", "writer", "angle", "spoken")
PHONE = {"type": "prefs", "cards": "more", "deep": "fewer", "spacing": 40, "writer": "haiku",
         "angle": {"facts": 20, "insight": 50, "disagree": 30}, "spoken": "never"}


def test_the_mixers_prefs_and_decide_leave_a_server_without_the_mixer_as_it_was(tmp_path, monkeypatch):
    monkeypatch.delenv("FAMILIAR_MIXER", raising=False)
    monkeypatch.setattr(server, "GRACE", 0.2)
    made: list[fl.Engine] = []

    def factory(info):
        e, _ = deep_engine()
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(PHONE)                                         # before the start: kept on the link
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list = []
        await barrier(ws, seen)
        assert (made[0].cards_pref, made[0].deep_pref) == ("more", "fewer")
        await ws.send_json({"type": "decide", "by": "both"})              # the gate, as the phone sends it
        # END: the conversation's set, HUSH with a Haiku writer and Spoken lines ASK FIRST.
        await ws.send_json({**PHONE, "cards": "fewer", "deep": "off", "spacing": 240, "writer": "opus",
                            "spoken": "ask"})
        await ws.send_json({"type": "decide", "by": "model"})
        await barrier(ws, seen)
        assert (made[0].cards_pref, made[0].deep_pref) == ("fewer", "off")
        assert [m for m in seen if m["type"] == "error" and "barrier" not in m.get("message", "")] == []
        statuses = [m for m in seen if m["type"] == "status"]
        assert statuses and not [m for m in statuses if "spend" in m], "a server without the Mixer sent `spend`"
        assert statuses[-1]["decide_by"] == "model"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    prefs = [e for e in rows(tmp_path, "events.jsonl") if e["kind"] == "prefs"]
    assert [{k: e[k] for k in ("cards", "deep") if k in e} for e in prefs] == [
        {"cards": "more", "deep": "fewer"}, {"cards": "fewer", "deep": "off"}]
    assert not [e for e in prefs if set(MIXER_KEYS) & set(e)], f"a Mixer key reached an event: {prefs}"
    folder = next((tmp_path / "personal" / "sessions").glob("*/*"))
    meta = json.loads((folder / "session.json").read_text())
    assert (meta["cards"], meta["deep"]) == ("fewer", "off")
    assert not set(MIXER_KEYS) & set(meta), f"a Mixer key reached session.json: {sorted(meta)}"
