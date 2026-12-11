"""Wave 6, the composer's research: both models are handed the tools once, in a system message after the first user
turn; the deciding model may not call them; the composer's dossier reads run here and its reply's turns, tool calls and
results included, are what the conversation keeps; a composed reply past the deadline shows nothing."""
import asyncio
import copy
import json
import time
from pathlib import Path

import pytest

from familiar import canon as fcanon
from familiar import listener as fl
from familiar import protocol
from familiar import research as fr
from hearth import canon as hcanon

CANON = "---\ncanon: 1\nupdated: 2026-11-30\n---\n\n# I · the voice\n\nv.\n\n# II · the covenant\n\nc.\n\n" \
        "# III · the knowing\n\nk.\n"
DECIDE = fcanon.ListenerConfig(model="claude-haiku-5-5", effort="medium", max_output_tokens=1000)
COMPOSE = fcanon.ListenerConfig(model="claude-opus-5-5", effort="low", max_output_tokens=1000)
USAGE = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
SAY = '{"kind": "say", "text": "the composed line"}'


def dossiers(tmp_path):
    folder = tmp_path / "dossiers"
    folder.mkdir()
    (folder / "marlow-prentice.md").write_text(
        "---\nname: Marlow Prentice\nslug: marlow-prentice\n---\n\n## Who\nTides.\n")
    (folder / "bastian.md").write_text("no front matter\n")
    (tmp_path / "secret.md").write_text("outside the folder\n")
    return folder


def research(tmp_path, deadline: float = 15.0) -> fr.Research:
    return fr.Research(search="web_search_20260209", dossiers=fr.load_dossiers(dossiers(tmp_path)), deadline=deadline)


class Script:
    """A backend answering from a list of Answers or strings (a string is a final text reply with a thinking block)."""

    def __init__(self, model: str, replies: list, delay: float = 0.0):
        self.model, self.guarded, self.replies, self.requests, self.delay = model, False, list(replies), [], delay

    def call(self, request: dict) -> fl.Answer:
        self.requests.append(copy.deepcopy(request))
        time.sleep(self.delay)
        reply = self.replies.pop(0) if self.replies else "NOTHING"
        if isinstance(reply, fl.Answer):
            return reply
        content = [{"type": "thinking", "thinking": f"{self.model} thought", "signature": f"sig-{self.model}"},
                   {"type": "text", "text": reply}]
        return fl.Answer(True, text=reply, content=content, usage=dict(USAGE), stop="end_turn")


def reads(slug: str, call_id: str = "toolu_1") -> fl.Answer:
    content = [{"type": "thinking", "thinking": "read first", "signature": "sig-opus"},
               {"type": "tool_use", "id": call_id, "name": "read_dossier", "input": {"slug": slug}}]
    return fl.Answer(True, text="", content=content, usage=dict(USAGE), stop="tool_use")


def searched() -> fl.Answer:
    content = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search",
                "input": {"query": "conference keynote"}},
               {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
                "content": [{"type": "web_search_result", "url": "https://a", "title": "a"},
                            {"type": "web_search_result", "url": "https://b", "title": "b"}]},
               {"type": "text", "text": SAY}]
    return fl.Answer(True, text=SAY, content=content, usage={**USAGE, "web_search_requests": 1}, stop="end_turn")


def plain(messages: list[dict]) -> list[dict]:
    """Messages without the moving cache breakpoint (Hearth puts one on the newest user turn of each request)."""
    out = copy.deepcopy(messages)
    for m in out:
        if isinstance(m["content"], list):
            for b in m["content"]:
                b.pop("cache_control", None)
    return out


def text_of(message: dict) -> str:
    content = message["content"]
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


def engine(decide: Script, compose: Script, r: fr.Research | None) -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE, compose_for="proposals",
                     research=r)


def ask(e: fl.Engine, now: float, said: str = "a note"):
    """One request, started by 50 s of speech (w8: a typed line is always answered; tests/test_w8_answers.py)."""
    async def go():
        e.heard(now, now + 50.0, said, now)
        await e.poll(now)
        return e.take()
    return asyncio.run(go())[1]


def test_the_tools_come_once_after_the_first_turn_and_only_the_composer_may_call_them(tmp_path):
    r = research(tmp_path)
    decide = Script("claude-haiku-5-5", [SAY, "NOTHING"])
    compose = Script("claude-opus-5-5", [reads("marlow-prentice"), SAY])
    e = engine(decide, compose, r)
    reply = ask(e, 0.0)
    first = decide.requests[0]
    tools = first["messages"][1]
    assert [m["role"] for m in first["messages"]] == ["user", "system", "system"]
    assert first["messages"][2] == {"role": "system", "content": fr.DECIDE_NOTE}   # the deciding request only
    assert tools["content"][0]["type"] == "text" and "say aloud" in tools["content"][0]["text"]
    defs = [b["tool"]["definition"] for b in tools["content"][1:]]
    assert [b["type"] for b in tools["content"][1:]] == ["tool_addition", "tool_addition"]
    assert defs[0] == {"type": "web_search_20260209", "name": "web_search", "max_uses": 1}
    assert defs[1]["name"] == "read_dossier" and "marlow-prentice (Marlow Prentice)" in defs[1]["description"]
    assert "bastian (bastian)" in defs[1]["description"]
    for req in decide.requests + compose.requests:                 # never a `tools` key; the canon stays the system
        assert "tools" not in req and req["system"][0]["text"] == CANON
        assert req["extra_headers"] == {"anthropic-beta": fr.BETA}
    assert first["tool_choice"] == {"type": "none"}
    assert all("tool_choice" not in req for req in compose.requests)
    assert compose.requests[0]["messages"] == first["messages"][:-1]   # the same request, without the note
    # the dossier was read here and the composer asked again with it
    result = compose.requests[1]["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "toolu_1" and "## Who" in result["content"]
    assert reply.proposal == {"text": "the composed line"} and reply.held is None
    assert [(r["step"], r["tools"]) for r in reply.rows] == [
        ("decide", []), ("compose", [{"tool": "read_dossier", "slug": "marlow-prentice", "found": True}]),
        ("compose", [])]
    assert len(reply.steps) == 1 and reply.compose is reply.rows[-1]
    # a researched reply is kept as its line alone: the dossier never rides the later requests (review item 4)
    ask(e, 100.0)
    nxt = plain(decide.requests[1]["messages"])
    assert text_of(nxt[0]) == text_of(first["messages"][0]) and nxt[1] == first["messages"][1]   # append-only
    assert nxt[2] == {"role": "assistant", "content": [{"type": "text", "text": SAY}]}
    assert [m["role"] for m in nxt] == ["user", "system", "assistant", "user", "system"]
    assert "## Who" not in json.dumps(nxt)
    assert sum("tool_addition" in json.dumps(m) for m in nxt) == 1   # the tools are handed over once
    # the deciding reply of that second request was kept, so its note stays before it: append-only
    assert [m["role"] for m in e.messages][-2:] == ["system", "assistant"]
    assert e.messages[-2]["content"] == fr.DECIDE_NOTE


def test_a_web_search_is_recorded_with_its_query_and_results(tmp_path):
    e = engine(Script("claude-haiku-5-5", [SAY]), Script("claude-opus-5-5", [searched()]), research(tmp_path))
    reply = ask(e, 0.0)
    assert reply.proposal == {"text": "the composed line"}
    assert reply.compose["tools"] == [{"tool": "web_search", "query": "conference keynote", "results": 2}]
    assert reply.compose["web_search_requests"] == 1
    assert fr.searches([{"type": "server_tool_use", "id": "s", "name": "web_search", "input": {"query": "q"}},
                        {"type": "web_search_tool_result", "tool_use_id": "s",
                         "content": {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}}]) \
        == [{"tool": "web_search", "query": "q", "error": "max_uses_exceeded"}]


def test_a_dossier_read_never_leaves_the_folder(tmp_path):
    r = research(tmp_path)
    for slug in ("../secret", "secret", "/etc/passwd", ""):
        result, use = r.run({"type": "tool_use", "id": "t", "name": "read_dossier", "input": {"slug": slug}})
        assert result["is_error"] is True and use["found"] is False and "outside" not in result["content"]
    result, use = r.run({"type": "tool_use", "id": "t", "name": "read_dossier", "input": {"slug": "Bastian"}})
    assert use == {"tool": "read_dossier", "slug": "bastian", "found": True} and "is_error" not in result
    result, use = r.run({"type": "tool_use", "id": "t", "name": "rm", "input": {}})
    assert result["is_error"] is True and use == {"tool": "rm", "error": "unknown tool"}


def test_a_composed_reply_past_the_deadline_shows_nothing_and_the_next_turn_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(fr, "MIN_CALL_S", 0.05)
    decide = Script("claude-haiku-5-5", [SAY, "NOTHING"])
    e = engine(decide, Script("claude-opus-5-5", [SAY], delay=0.3), research(tmp_path, deadline=0.2))
    reply = ask(e, 0.0)
    assert reply.proposal is None and reply.card is None and reply.held == "late" and reply.shown is None
    assert e.messages[-1]["content"][-1]["text"] == SAY                # the composer's turn is kept all the same
    ask(e, 100.0)                                                       # review item 2: not read as already proposed
    assert fcanon.not_shown_line("late") in text_of(decide.requests[1]["messages"][-2])


def test_no_composer_call_begins_without_time_for_it(tmp_path):
    compose = Script("claude-opus-5-5", [SAY])
    e = engine(Script("claude-haiku-5-5", [SAY]), compose, research(tmp_path, deadline=fr.MIN_CALL_S - 0.5))
    reply = ask(e, 0.0)
    assert not compose.requests and reply.held == "late" and reply.proposal is None   # the first call is checked too


def test_a_compose_cut_off_mid_research_keeps_the_decision_and_no_tool_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(fr, "MIN_CALL_S", 0.05)
    e = engine(Script("claude-haiku-5-5", [SAY]), Script("claude-opus-5-5", [reads("bastian")], delay=0.3),
               research(tmp_path, deadline=0.2))
    reply = ask(e, 0.0)
    assert reply.held == "late" and reply.proposal is None and len(reply.rows) == 2
    assert [m["role"] for m in e.messages] == ["user", "system", "system", "assistant"]
    assert e.messages[-1]["content"][-1]["text"] == SAY                # the deciding reply, not a dangling tool call


def test_a_composer_out_of_calls_falls_back_to_the_deciding_line(tmp_path):
    compose = Script("claude-opus-5-5", [reads("bastian", f"t{i}") for i in range(fr.MAX_STEPS)])
    e = engine(Script("claude-haiku-5-5", [SAY]), compose, research(tmp_path))
    reply = ask(e, 0.0)
    assert len(compose.requests) == fr.MAX_STEPS and reply.held is None
    assert reply.proposal == {"text": "the composed line"} and reply.shown == 0   # Haiku's line, credited to Haiku
    assert [m["role"] for m in e.messages] == ["user", "system", "system", "assistant"]


def test_a_composer_reply_that_did_not_end_its_turn_is_not_kept(tmp_path):
    cut = fl.Answer(True, text="", content=reads("bastian").content, usage=dict(USAGE), stop="max_tokens")
    e = engine(Script("claude-haiku-5-5", ['{"kind": "say", "text": "the deciding line"}']),
               Script("claude-opus-5-5", [cut]), research(tmp_path))
    reply = ask(e, 0.0)                                                 # review item 1: no dangling tool call kept
    assert reply.proposal == {"text": "the deciding line"} and reply.shown == 0
    assert [m["role"] for m in e.messages] == ["user", "system", "system", "assistant"]
    assert e.messages[-1]["content"][-1]["text"] == '{"kind": "say", "text": "the deciding line"}'


def test_without_research_nothing_changes(tmp_path):
    decide = Script("claude-haiku-5-5", [SAY])
    e = engine(decide, Script("claude-opus-5-5", [SAY]), None)
    assert ask(e, 0.0).proposal == {"text": "the composed line"}
    assert [m["role"] for m in decide.requests[0]["messages"]] == ["user"]
    assert "tool_choice" not in decide.requests[0] and "extra_headers" not in decide.requests[0]


def test_config(monkeypatch, tmp_path):
    for k in ("FAMILIAR_COMPOSE_SEARCH", "FAMILIAR_DOSSIERS", "FAMILIAR_COMPOSE_DEADLINE", "FAMILIAR_COMPOSE_MODEL"):
        monkeypatch.delenv(k, raising=False)
    r = fr.config()
    assert (r.search, r.dossiers, r.deadline, r.on) == ("web_search_20260209", (), 20.0, True)
    monkeypatch.setenv("FAMILIAR_COMPOSE_SEARCH", "off")
    assert not fr.config().on
    monkeypatch.setenv("FAMILIAR_DOSSIERS", str(dossiers(tmp_path)))
    monkeypatch.setenv("FAMILIAR_COMPOSE_DEADLINE", "9.5")
    r = fr.config()
    assert [d.slug for d in r.dossiers] == ["bastian", "marlow-prentice"] and r.deadline == 9.5 and r.on
    monkeypatch.setenv("FAMILIAR_COMPOSE_MODEL", "off")
    assert fcanon.research_config(DECIDE) is None                   # no composer, no research
    for name, bad in (("FAMILIAR_COMPOSE_SEARCH", "web_search_1999"), ("FAMILIAR_COMPOSE_DEADLINE", "0"),
                      ("FAMILIAR_COMPOSE_DEADLINE", "soon"), ("FAMILIAR_DOSSIERS", str(tmp_path / "none"))):
        monkeypatch.setenv(name, bad)
        with pytest.raises(ValueError):
            fr.config()
        monkeypatch.delenv(name)


def wants_research() -> fl.Answer:
    """What the deciding model returns when it would have called a tool it may not call: thinking, no text."""
    content = [{"type": "thinking", "thinking": "I'll read the dossier first.", "signature": "sig-haiku"}]
    return fl.Answer(True, text="", content=content, usage=dict(USAGE), stop="end_turn")


def test_a_deciding_reply_that_wants_research_goes_to_the_composer(tmp_path):
    compose = Script("claude-opus-5-5", [reads("marlow-prentice"), SAY])
    e = engine(Script("claude-haiku-5-5", [wants_research()]), compose, research(tmp_path))
    reply = ask(e, 0.0)
    assert reply.proposal == {"text": "the composed line"} and len(compose.requests) == 2
    assert [m["role"] for m in e.messages] == ["user", "system", "assistant"]   # kept as its line
    # without research a text-less reply is nothing, and the composer is not asked
    compose = Script("claude-opus-5-5", [SAY])
    e = engine(Script("claude-haiku-5-5", [wants_research()]), compose, None)
    reply = ask(e, 0.0)
    assert reply.proposal is None and reply.card is None and not compose.requests


# --- the review (Mon Nov 30, 9:10 PM), one test or more per item --------------------------------------------------

def refused(status: int) -> fl.Answer:
    return fl.Answer(False, reason=f"error: the stone refused (HTTP {status})", status=status)


def test_a_refused_deciding_request_starts_a_fresh_conversation(tmp_path):
    """Item 1: a 400 never silences the session; a fresh conversation that is refused too drops what it carried."""
    decide = Script("claude-haiku-5-5", ["NOTHING", refused(400), "NOTHING", refused(400)])
    e = engine(decide, Script("claude-opus-5-5", []), research(tmp_path))
    ask(e, 0.0)
    e.heard(30.0, 34.0, "a line said before the refusal", 40.0)
    reply = ask(e, 40.0, said="second")
    assert reply.error and e.messages == [] and e.retry_at == 0.0        # reset, not a 10 s retry loop
    assert e.lines == [(30.0, "a line said before the refusal"), (40.0, "second")]
    ask(e, 41.0, said="third")                                          # the fresh conversation opens with the frame
    fresh = decide.requests[2]["messages"]
    assert "[familiar: the listening frame]" in text_of(fresh[0])
    assert "a line said before the refusal" in text_of(fresh[0])
    e.messages = []
    reply = ask(e, 42.0, said="fourth")                                 # refused with nothing before it: dropped
    assert reply.error and e.lines == [] and e.retry_at == 52.0


def test_the_http_status_is_carried_and_requeued_lines_are_capped(monkeypatch):
    def stone(client, request, on_text, *, sleep, **kw):
        cause = Exception("bad request")
        cause.status_code = 400
        raise fl.hclient.StoneError("the stone refused (HTTP 400)", "check config") from cause

    monkeypatch.setattr(fl.hclient, "run_turn", stone)
    answer = fl.LiveBackend(object(), "claude-haiku-5-5").call({"model": "claude-haiku-5-5"})
    assert (answer.ok, answer.status) == (False, 400)
    e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []), None)
    lines = [(float(i), f"line {i}") for i in range(300)]
    e._requeue((lines, ["s"] * 30, ["r"] * 60, 900.0), 0.0, retry=True)
    assert len(e.lines) == fl.REQUEUE_CAP["lines"] and e.lines[-1] == (299.0, "line 299")
    assert (len(e.says), len(e.reacts)) == (fl.REQUEUE_CAP["says"], fl.REQUEUE_CAP["reacts"])


class SlowStream:
    """A stream that keeps sending bytes (pings) for 5 s: the SDK's read timeout never fires on it."""

    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        self.closed = True

    def __iter__(self):
        for _ in range(100):
            if self.closed:
                raise RuntimeError("the stream was closed")
            time.sleep(0.05)
            yield type("Ping", (), {"type": "ping"})()

    def get_final_message(self):
        raise AssertionError("it never ends on its own")


class SlowClient:
    def __init__(self):
        self.messages, self.requests = self, []

    def stream(self, **request):
        self.requests.append(request)
        return SlowStream()


def test_a_composer_call_is_closed_at_its_deadline():
    """Item 2: the bound holds within a call, not only between calls."""
    client = SlowClient()
    t0 = time.monotonic()
    answer = fl.LiveBackend(client, "claude-opus-5-5", retry=False).call({"model": "claude-opus-5-5"}, within=0.2)
    assert (answer.ok, answer.reason) == (False, "late") and time.monotonic() - t0 < 1.5
    assert client.requests[0]["timeout"] == 0.2 + fl.STALL_S           # a stalled read gives up too


def test_a_sentence_before_a_search_does_not_spoil_the_line(tmp_path):
    """Item 3: only the text after the last tool block is the reply."""
    content = [{"type": "text", "text": "Let me check."}] + searched().content
    answer = fl.Answer(True, text="Let me check." + SAY, content=content, usage=dict(USAGE), stop="end_turn")
    assert fl.parse_reply(answer.text) is None and fl.reply_text(answer) == SAY
    e = engine(Script("claude-haiku-5-5", [SAY]), Script("claude-opus-5-5", [answer]), research(tmp_path))
    assert ask(e, 0.0).proposal == {"text": "the composed line"}
    assert e.messages[-1] == {"role": "assistant", "content": [{"type": "text", "text": SAY}]}


def test_a_large_conversation_starts_afresh(tmp_path):
    """Item 4: never near Haiku's 100K tier; the deciding row's prompt is what is measured."""
    decide = Script("claude-haiku-5-5", ["NOTHING", "NOTHING"])
    e = engine(decide, Script("claude-opus-5-5", []), research(tmp_path))
    ask(e, 0.0)
    assert e.prompt_tokens == USAGE["input_tokens"] and e.messages
    e.prompt_tokens = fl.PROMPT_LIMIT + 1
    ask(e, 100.0)
    assert "[familiar: the listening frame]" in text_of(decide.requests[1]["messages"][0])
    assert [m["role"] for m in e.messages] == ["user", "system", "system", "assistant"]


def test_a_search_query_never_carries_the_room():
    """Item 5."""
    text = fr.Research(search=fr.SEARCH_DEFAULT).message()["content"][0]["text"]
    assert "never words said in the room" in text and "nothing from a dossier that is not already public" in text
    only_dossiers = fr.Research(search=None, dossiers=(fr.Dossier("a", "A", Path("a.md")),))
    assert "never words said" not in only_dossiers.message()["content"][0]["text"]


def test_talk_mode_asks_the_composer_for_a_line_as_casual_does(tmp_path):
    """Item 6, since Dec 5: nothing is spoken and the server shows a line to say as a card in either mode, so talk
    mode composes it like casual."""
    tools = research(tmp_path)
    for mode in ("talk", "casual"):
        compose = Script("claude-opus-5-5", [SAY])
        e = engine(Script("claude-haiku-5-5", [SAY]), compose, tools)
        e.set_mode(mode)
        assert ask(e, 0.0).proposal == {"text": "the composed line"} and len(compose.requests) == 1


def test_a_search_result_after_a_pause_is_counted_on_its_search():
    """Item 7: results that come in a later call of the same reply are counted on the search that began them."""
    known: dict = {}
    begun = fr.searches([{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}}], known)
    assert begun == [{"tool": "web_search", "query": "q"}]
    later = fr.searches([{"type": "web_search_tool_result", "tool_use_id": "s1",
                          "content": [{"type": "web_search_result"}] * 3}], known)
    assert later == [] and begun == [{"tool": "web_search", "query": "q", "results": 3}]


def test_a_dossier_folder_gone_after_start_runs_the_session_without_research(tmp_path, monkeypatch):
    """Item 8: a bad research setting at a session's start never refuses the session."""
    key = tmp_path / "key.env"
    key.write_text("export ANTHROPIC_API_KEY=sk-ant-test-not-a-key\n")
    (tmp_path / "hearth").mkdir()
    for k, v in {"FAMILIAR_KEY_FILE": str(key), "HEARTH_HOME": str(tmp_path / "hearth"),
                 "FAMILIAR_MODEL": "claude-haiku-5-5", "FAMILIAR_EFFORT": "medium",
                 "FAMILIAR_DOSSIERS": str(tmp_path / "gone")}.items():
        monkeypatch.setenv(k, v)
    for k in ("FAMILIAR_COMPOSE_MODEL", "FAMILIAR_COMPOSE_SEARCH", "FAMILIAR_COMPOSE_DEADLINE"):
        monkeypatch.delenv(k, raising=False)
    info = fl.engines.SessionInfo("s", "personal", "gregorovich", "private", "file", 16000, tmp_path)
    listener = fl.make_listener(info)
    assert listener.engine.research is None and listener.engine.composer is not None


class ModeListener:
    """A listener that records the modes the server tells it, and answers each `say` with a card from the deciding
    call while a composer call failed after it (its row first, `shown` naming the deciding one)."""

    modes: list = []

    def __init__(self, info):
        ModeListener.modes = []

    def set_mode(self, mode):
        ModeListener.modes.append(mode)

    async def said(self, text, now):
        row = {"at": protocol.now_local(), "trigger": "say", "input_tokens": 1, "output_tokens": 1,
               "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "latency_s": 1.0, "ok": True,
               "system_sha256": "x", "tools": []}
        decide = {**row, "model": "claude-haiku-5-5", "step": "decide", "usd": 0.0001}
        step = {**row, "model": "claude-opus-5-5", "step": "compose", "usd": 0.01,
                "tools": [{"tool": "read_dossier", "slug": "bastian", "found": True}]}
        return [fl.engines.Started(3, "say"),
                fl.engines.Reply(decide, {"kind": "fact", "text": "the deciding card"}, steps=(step,), key=3, shown=0)]

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []


def test_the_server_tells_the_mode_and_credits_the_named_row(tmp_path, monkeypatch):
    """Items 6 and 7 at the server."""
    from aiohttp.test_utils import TestClient, TestServer

    from familiar import server
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, ModeListener)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file",
                                "sample_rate": 16000, "mode": "casual"})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            await ws.send_json({"type": "mode", "mode": "talk"})
            await ws.send_json({"type": "say", "text": "a note"})
            while True:
                msg = await asyncio.wait_for(ws.receive_json(), 5)
                if msg.get("type") == "listener" and msg.get("state") == "done":
                    break
            assert msg["calls"][1]["tools"] == [{"tool": "read_dossier", "slug": "bastian", "found": True}]
            await ws.send_json({"type": "stop"})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "stopped":
                pass

    asyncio.run(scenario())
    assert ModeListener.modes == ["casual", "talk"]
    d = next((tmp_path / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "requests.jsonl").read_text().splitlines()]
    assert [(r["step"], r["card_id"]) for r in rows] == [("decide", "c1"), ("compose", None)]


class BlockedStream(SlowStream):
    """A stream whose reader blocks on a socket that sends nothing: only shutting the socket wakes it."""

    def __init__(self):
        super().__init__()
        import socket
        self.sock, self.peer = socket.socketpair()
        network = type("Net", (), {"get_extra_info": lambda _self, key: self.sock if key == "socket" else None})()
        self.response = type("Resp", (), {"extensions": {"network_stream": network}})()

    def __iter__(self):
        if not self.sock.recv(1):                         # blocks until the socket is shut
            raise RuntimeError("the socket was shut")
        yield type("Ping", (), {"type": "ping"})()


class BlockedClient(SlowClient):
    def stream(self, **request):
        self.requests.append(request)
        self.last = BlockedStream()
        return self.last


def test_a_read_blocked_on_its_socket_is_woken_at_the_deadline():
    """Item 2: closing a stream does not wake a read blocked in another thread; shutting its socket does (on Atlas
    a 1 s bound ended after 5 s before, 1.01 s after)."""
    client = BlockedClient()
    t0 = time.monotonic()
    answer = fl.LiveBackend(client, "claude-opus-5-5", retry=False).call({"model": "claude-opus-5-5"}, within=0.2)
    assert (answer.ok, answer.reason) == (False, "late") and time.monotonic() - t0 < 1.0
    client.last.sock.close()
    client.last.peer.close()


def test_the_engine_never_waits_long_past_a_bounded_call(tmp_path, monkeypatch):
    """Item 2: whatever the transport does, the engine goes on `WAIT_PAST_S` after the bound."""
    class Stuck(fl.LiveBackend):
        def call(self, request, within=None):
            time.sleep(2.5)
            return fl.Answer(True, text=SAY, content=[{"type": "text", "text": SAY}], usage=dict(USAGE))

    monkeypatch.setattr(fl, "WAIT_PAST_S", 0.2)
    e = engine(Script("claude-haiku-5-5", []), Script("claude-opus-5-5", []), None)

    async def timed():
        t0 = time.monotonic()
        got = await e._call(Stuck(object(), "claude-opus-5-5"), {}, "say", "compose", within=0.1)
        return got, time.monotonic() - t0

    (answer, row), took = asyncio.run(timed())                         # (asyncio.run then waits for the thread)
    assert (answer.ok, answer.reason, row) == (False, "late", None) and took < 1.0
