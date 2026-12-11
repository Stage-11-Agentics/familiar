"""(w22 CH) The free chat: POST /chat answers the whole conversation with the agent's canon as the system prompt, no
deadline, and keeps each exchange in the realm's chats folder. A fake model; everything here is invented."""
import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from familiar import chat as fchat
from familiar import server
from familiar.listener import Answer

CID = "c0123456789abcdef"


class Fake:
    model = "fake"
    guarded = False

    def __init__(self, reply: Answer):
        self.reply = reply
        self.requests: list[dict] = []

    def call(self, request: dict, within: float | None = None) -> Answer:
        assert within is None, "the chat sets no deadline"
        self.requests.append(request)
        return self.reply


def post(app: web.Application, body, content_type: str = "application/json"):
    async def go():
        async with TestClient(TestServer(app)) as client:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            r = await client.post("/chat", data=data, headers={"Content-Type": content_type})
            return r.status, await r.json() if r.content_type == "application/json" else None
    return asyncio.run(go())


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FAMILIAR_CHAT", "on")


def app_with(fake: Fake, home) -> web.Application:
    app = web.Application()
    fchat.add_routes(app, fchat.Chat(home=home, backend=fake))
    return app


def test_answers_the_conversation_with_the_canon_and_keeps_it(on, tmp_path, synthetic_canon):
    fake = Fake(Answer(True, text="A long answer.\n\nWith paragraphs.", usage={"output_tokens": 9}, stop="end_turn"))
    messages = [{"role": "user", "text": "first"}, {"role": "assistant", "text": "reply"},
                {"role": "user", "text": "x" * 20_000}]
    status, out = post(app_with(fake, tmp_path), {"id": CID, "agent": "gregorovich", "messages": messages})
    assert status == 200 and out["text"] == "A long answer.\n\nWith paragraphs."
    request = fake.requests[0]
    assert request["system"][0]["text"] == synthetic_canon.read_text()          # the canon verbatim, nothing added
    sent = request["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    first = sent[0]["content"] if isinstance(sent[0]["content"], str) else sent[0]["content"][0]["text"]
    assert first.startswith("[Atin is writing to you, GregorOvich") and first.endswith("first")
    rows = [json.loads(line) for line in (tmp_path / "personal" / "chats" / f"{CID}.jsonl").read_text().splitlines()]
    assert [r["role"] for r in rows] == ["user", "assistant"]
    assert rows[0]["text"] == "x" * 20_000 and rows[1]["text"].startswith("A long answer")


@pytest.mark.parametrize("body,why", [
    ({"id": "nope", "messages": [{"role": "user", "text": "hi"}]}, "id"),
    ({"id": CID, "messages": []}, "non-empty"),
    ({"id": CID, "messages": [{"role": "assistant", "text": "hi"}]}, "alternate"),
    ({"id": CID, "messages": [{"role": "user", "text": "a"}, {"role": "assistant", "text": "b"}]}, "last"),
    ({"id": CID, "agent": "someone", "messages": [{"role": "user", "text": "hi"}]}, "agent"),
    ({"id": CID, "messages": [{"role": "user", "text": "x" * 30_001}]}, "characters"),
])
def test_refuses_a_bad_body(on, tmp_path, body, why):
    fake = Fake(Answer(True, text="never"))
    status, out = post(app_with(fake, tmp_path), body)
    assert status == 400 and why in out["error"] and not fake.requests


def test_json_only_and_off_when_unset(on, tmp_path, monkeypatch):
    fake = Fake(Answer(True, text="never"))
    status, _ = post(app_with(fake, tmp_path), b'{"id":"' + CID.encode() + b'"}', "text/plain")
    assert status == 415
    monkeypatch.delenv("FAMILIAR_CHAT")
    status, _ = post(app_with(fake, tmp_path), {"id": CID, "messages": [{"role": "user", "text": "hi"}]})
    assert status == 404 and not fake.requests


def test_a_failed_call_says_why(on, tmp_path):
    fake = Fake(Answer(False, reason="overloaded"))
    status, out = post(app_with(fake, tmp_path), {"id": CID, "messages": [{"role": "user", "text": "hi"}]})
    assert status == 502 and "overloaded" in out["error"]


def test_the_server_serves_it(monkeypatch):
    monkeypatch.delenv("FAMILIAR_CHAT", raising=False)
    app = server.build_app(server.Hub(None, None))
    assert any(r.method == "POST" and r.resource.canonical == "/chat" for r in app.router.routes())
    assert "/chat" in server.JSON_POSTS


def test_a_retry_joins_the_call_under_way_and_a_later_one_takes_its_answer(on, tmp_path):
    import threading

    gate = threading.Event()

    class Slow(Fake):
        def call(self, request, within=None):
            self.requests.append(request)
            gate.wait(5)
            return Answer(True, text="once", usage={})

    fake = Slow(Answer(True))
    app = app_with(fake, tmp_path)
    body = {"id": CID, "messages": [{"role": "user", "text": "hi"}]}

    async def go():
        async with TestClient(TestServer(app)) as client:
            first = asyncio.ensure_future(client.post("/chat", json=body))
            await asyncio.sleep(0.3)
            second = asyncio.ensure_future(client.post("/chat", json=body))
            await asyncio.sleep(0.3)
            gate.set()
            a, b = await first, await second
            c = await client.post("/chat", json=body)
            return [(r.status, (await r.json())["text"]) for r in (a, b, c)]

    assert asyncio.run(go()) == [(200, "once")] * 3
    assert len(fake.requests) == 1, "a retry paid for a second call"


def test_the_frame_holds_all_day_so_the_cache_matches():
    import datetime as dt
    morning = fchat.frame("GregorOvich", dt.datetime(2026, 12, 5, 9, 1))
    evening = fchat.frame("GregorOvich", dt.datetime(2026, 12, 5, 21, 59))
    assert morning == evening and "Sat Dec 5, 2026" in morning


def test_an_id_with_a_trailing_newline_is_refused(on, tmp_path):
    fake = Fake(Answer(True, text="never"))
    status, out = post(app_with(fake, tmp_path), {"id": CID + "\n", "messages": [{"role": "user", "text": "hi"}]})
    assert status == 400 and not fake.requests
