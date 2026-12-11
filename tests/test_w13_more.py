"""Wave 13, chat on a card's page: a `say` with a `ref` and the card it is `about`, the ref on whatever settles it, a
repeated ref never asked again, `more` about a card (once per ref, to its sender alone), and the fake listener's
answers (FAMILIAR_FAKE_ANSWER)."""
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import Script
from test_w5_server import barrier, next_of, rows
from test_w8_answers import ASK, GOOD, GOOD_TEXT, Slow, engine, open_session, run, say, scripted, text_of

from familiar import canon as fcanon
from familiar import engines, protocol, server
from familiar import listener as fl

PERSON = {"id": "c7", "kind": "person", "text": "Marlow Prentice: hydrologist, building \"tide\" gauges."}
FACT = {"id": "c3", "kind": "fact", "text": "Tide gauges can read a harbor without a single buoy."}
FAMOUS = "what was he most famous for"


def files(home, name):
    path = next((home / "personal" / "sessions").glob("*/*")) / name
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


# --- say: ref and about --------------------------------------------------------------------------------------------

def test_a_say_on_a_card_reaches_the_listener_with_the_card_as_its_subject_and_its_answer_carries_the_ref(
        tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", [GOOD])

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": FAMOUS, "ref": "s-1", "about": {**PERSON, "extra": 1}})
        event = await next_of(ws, "event", seen, kind="say")
        assert (event["ref"], event["about"]) == ("s-1", PERSON)              # only id, kind and text are kept
        card = await next_of(ws, "card", seen)
        assert (card["kind"], card["text"], card["ref"]) == ("answer", GOOD_TEXT, "s-1") and "refs" not in card
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(decide), scenario)
    turn = text_of(decide.requests[0]["messages"][-1])
    note = fcanon.subject_note(PERSON)
    assert f"<atin_types>{FAMOUS}</atin_types>\n{note}" in turn and turn.endswith(fcanon.TYPED_NOTE)
    assert "a person card: \"Marlow Prentice: hydrologist, building 'tide' gauges.\"" in note
    assert "Marlow" not in json.dumps(decide.requests[0]["system"])          # the user turn, never the system prompt
    assert files(tmp_path, "cards.jsonl")[0]["ref"] == "s-1"


def test_a_repeated_ref_is_never_asked_again_and_gets_its_answer(tmp_path, monkeypatch):
    decide = Script("claude-haiku-5-5", [GOOD, GOOD])
    line = {"type": "say", "text": ASK, "ref": "s-1"}

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        seen: list[dict] = []
        await ws.send_json(line)
        first = await next_of(ws, "event", seen, kind="say")
        card = await next_of(ws, "card", seen)
        await next_of(ws, "listener", seen, state="done")
        await ws.send_json(line)                                         # resent: the event and its answer, again
        assert await next_of(ws, "event", seen, kind="say") == first
        assert await next_of(ws, "card", seen) == card
        await barrier(ws, seen)
        assert len(decide.requests) == 1
        assert [e["ref"] for e in files(tmp_path, "events.jsonl") if e["kind"] == "say"] == ["s-1"]
        await ws.close()
        hub.live.pop(sid).lis_task.cancel()                              # the server goes away

        hub2 = server.Hub(None, scripted(decide))
        async with TestClient(TestServer(server.build_app(hub2))) as client2:
            back = await client2.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": sid})
            await next_of(back, "resumed")
            await back.send_json(line)                                   # known from the files
            assert (await next_of(back, "event", None, kind="say"))["id"] == first["id"]
            assert (await next_of(back, "card"))["id"] == card["id"]
            await barrier(back, [])
            assert len(decide.requests) == 1
            await hub2.shutdown()

    run(tmp_path, monkeypatch, scripted(decide), scenario)


def test_a_notice_carries_the_ref_and_one_reply_to_several_lines_carries_them_all(tmp_path, monkeypatch):
    slow = Slow(["NOTHING", "NOTHING", GOOD], 0.3)

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": ASK, "ref": "a"})
        await next_of(ws, "listener", seen, state="thinking")
        await ws.send_json({"type": "say", "text": "and this?", "ref": "b"})
        await ws.send_json({"type": "say", "text": "no ref here"})
        await ws.send_json({"type": "say", "text": "and that?", "ref": "c"})
        notice = await next_of(ws, "card", seen)
        assert (notice["kind"], notice["ref"]) == ("notice", "a") and "refs" not in notice
        answer = await next_of(ws, "card", seen)
        assert (answer["kind"], answer["ref"], answer["refs"]) == ("answer", "c", ["b", "c"])
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(slow), scenario)
    assert [(c.get("ref"), c.get("refs")) for c in files(tmp_path, "cards.jsonl")] == [("a", None), ("c", ["b", "c"])]


def test_a_notice_owed_off_the_record_carries_the_ref_when_it_is_paid(tmp_path, monkeypatch):
    slow = Slow([GOOD], 0.3)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": ASK, "ref": "s-9"})
        await next_of(ws, "listener", seen, state="thinking")
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "listener", seen, state="done")
        owed = json.loads((hub.live[sid].session.path / "session.json").read_text())["notices_owed"]
        assert owed == [{"typed": ASK, "earlier": 0, "reason": "off_record", "ref": "s-9"}]
        await ws.send_json({"type": "ai_in"})
        notice = await next_of(ws, "card", seen)
        assert (notice["kind"], notice["text"], notice["ref"]) == (
            "notice", protocol.no_answer(ASK, "off_record"), "s-9")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(slow), scenario)


def test_a_line_typed_while_the_session_stops_is_told_so_by_its_ref(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        hub.live[sid].stopping = True
        await ws.send_json({"type": "say", "text": ASK, "ref": "s-3"})
        notice = await next_of(ws, "card")
        assert (notice["kind"], notice["ref"]) == ("notice", "s-3")
        hub.live[sid].stopping = False
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", [])), scenario)


def test_a_bad_ref_or_about_is_a_bad_message_answered_by_its_ref(tmp_path, monkeypatch):
    long = {**PERSON, "text": "x" * (protocol.ABOUT_TEXT_MAX + 1)}

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        for msg, ref in (({"type": "say", "text": ASK, "ref": "has space"}, None),
                         ({"type": "say", "text": ASK, "ref": "s-1", "about": {"id": "", "kind": "", "text": ""}},
                          "s-1"),
                         ({"type": "say", "text": ASK, "ref": "s-2", "about": {"id": "c1", "text": "no kind"}},
                          "s-2"),
                         ({"type": "say", "text": ASK, "ref": "s-3", "about": long}, "s-3"),
                         ({"type": "say", "text": " ", "ref": "s-4"}, "s-4"),
                         ({"type": "say", "text": ASK, "ref": "s-5", "about": "c7"}, "s-5")):
            await ws.send_json(msg)
            err = await next_of(ws, "error")
            assert err["code"] == "bad_message" and err.get("ref") == ref, msg
        assert [e for e in files(tmp_path, "events.jsonl") if e["kind"] == "say"] == []
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", [])), scenario)
    assert protocol.read_about({"id": "c1", "kind": " person ", "text": "  " + "x" * 2000 + " "})["kind"] == "person"


# --- the fake listener ---------------------------------------------------------------------------------------------

def test_the_fake_answers_typed_lines_only_when_asked(tmp_path, monkeypatch):
    line = "one two three four five six seven eight nine ten"

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        assert (await say(ws, "a note", seen))["outcome"] == "pass"     # as before: a card on every third trigger
        monkeypatch.setenv("FAMILIAR_FAKE_ANSWER", "1")                  # read when a session opens
        ws2, _ = await open_session(client)
        await ws2.send_json({"type": "say", "text": line, "ref": "s-1"})
        card = await next_of(ws2, "card")
        assert (card["kind"], card["text"], card["ref"]) == ("answer", "fake answer: " + " ".join(line.split()[:8]),
                                                             "s-1")
        later: list[dict] = []
        for n in (2, 3):                                                 # the third trigger's comment, beside
            await ws2.send_json({"type": "say", "text": f"line {n}", "ref": f"s-{n}"})
            answer = await next_of(ws2, "card", later, kind="answer")
            assert answer["ref"] == f"s-{n}"
        comment = next((m for m in later if m["type"] == "card" and m["kind"] == "comment"), None) \
            or await next_of(ws2, "card", later, kind="comment")
        assert comment["text"] == "fake card 1" and "ref" not in comment and "refs" not in comment
        for w in (ws, ws2):
            await w.send_json({"type": "stop"})
            await next_of(w, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)


# --- more ----------------------------------------------------------------------------------------------------------

async def fake_card(ws, seen: list) -> dict:
    """The fake listener's first card, a `comment`, on its third trigger."""
    for _ in range(3):
        await say(ws, "a note", seen)
    return next(m for m in seen if m["type"] == "card")


def test_more_with_the_fake_answers_once_per_card_to_its_sender_and_from_its_file_after_a_restart(
        tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        card = await fake_card(ws, [])
        ask = {"type": "more", "id": card["id"]}
        viewer = await client.ws_connect("/ws")
        await viewer.send_json({"type": "watch", "session_id": sid})
        await next_of(viewer, "status")
        await ws.send_json(ask)
        got = await next_of(ws, "more")
        assert (got["id"], got["text"]) == (card["id"], "fake more: fake card 1") and "error" not in got
        assert got["emitted_at"][:10] == protocol.now_local()[:10]
        await ws.send_json(ask)
        assert await next_of(ws, "more") == got                           # the same answer, no second call
        await viewer.send_json(ask)                                        # a viewer may ask too, and is answered
        assert await next_of(viewer, "more") == got
        seen: list[dict] = []
        await barrier(ws, seen)
        assert not [m for m in seen if m["type"] == "more"]               # to its sender alone
        more_rows = [r for r in files(tmp_path, "requests.jsonl") if r["trigger"] == "more"]
        assert [(r["step"], r["more_id"], r["usd"], r["listener_id"], r["card_id"]) for r in more_rows] == [
            ("compose", card["id"], 0.0, None, None)]
        assert [(r["id"], r["text"]) for r in files(tmp_path, "more.jsonl")] == [(card["id"], got["text"])]
        await ws.close()
        live = hub.live.pop(sid)
        for task in (*live.tasks, live.lis_task):
            task.cancel()

        hub2 = server.Hub(None, engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub2))) as client2:
            back = await client2.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": sid})
            await next_of(back, "resumed")
            await back.send_json(ask)
            assert await next_of(back, "more") == got                     # from more.jsonl
            await barrier(back, [])
            assert len(files(tmp_path, "more.jsonl")) == 1
            assert len([r for r in files(tmp_path, "requests.jsonl") if r["trigger"] == "more"]) == 1
            await hub2.shutdown()

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)


def test_more_only_for_the_agents_own_words_and_only_for_a_card_of_the_session(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_FAKE_ANSWER", "1")

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        answer = await next_of(ws, "card", kind="answer")
        await ws.send_json({"type": "more", "id": answer["id"]})
        assert await next_of(ws, "more") == {"type": "more", "id": answer["id"], "error": "no_more"}
        await ws.send_json({"type": "more", "id": "c99"})
        assert await next_of(ws, "more") == {"type": "more", "id": "c99", "error": "unknown_id"}
        for bad in ({"type": "more"}, {"type": "more", "id": ""}, {"type": "more", "id": 7}):
            await ws.send_json(bad)
            assert (await next_of(ws, "error"))["code"] == "bad_message"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert files(tmp_path, "more.jsonl") == []
    assert set(protocol.MORE_KINDS) == {"comment", "question", "fact", "remember", "help"}


def test_more_off_the_record_asks_no_model_and_without_a_listener_says_so(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        card = await fake_card(ws, [])
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", kind="ai_out")
        await ws.send_json({"type": "more", "id": card["id"]})
        assert await next_of(ws, "more") == {"type": "more", "id": card["id"], "error": "off_record"}
        await ws.send_json({"type": "ai_in"})
        await next_of(ws, "event", kind="ai_in")
        await ws.send_json({"type": "more", "id": card["id"]})           # back on: asked now
        assert (await next_of(ws, "more"))["text"].startswith("fake more:")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert [r["id"] for r in files(tmp_path, "more.jsonl")] == ["c1"]
    assert len([r for r in files(tmp_path, "requests.jsonl") if r["trigger"] == "more"]) == 1

    async def off(hub, client) -> None:
        ws, sid = await open_session(client)
        card_id = await hub.live[sid].show("fact", "A fact the server holds.")
        await ws.send_json({"type": "more", "id": card_id})
        assert await next_of(ws, "more") == {"type": "more", "id": card_id, "error": "no_listener"}
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path / "off", monkeypatch, None, off)
    assert "no_listener" in protocol.MORE_REFUSED


class Hangs:
    """A listener that cards every typed line as a fact, and whose `more` never ends."""

    def __init__(self, info):
        self.asked = 0

    async def said(self, text, now):
        return [engines.Reply(None, {"kind": "fact", "text": "A fact."}, typed=(text,))]

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []

    async def more(self, about, lines):
        self.asked += 1
        await asyncio.sleep(3600)


def test_a_more_still_being_written_is_waited_for_once_and_answered_at_the_stop(tmp_path, monkeypatch):
    made: list[Hangs] = []

    def factory(info):
        made.append(Hangs(info))
        return made[-1]

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK, "ref": "s-1"})
        card = await next_of(ws, "card")
        assert card["ref"] == "s-1"
        ask = {"type": "more", "id": card["id"]}
        await ws.send_json(ask)
        await ws.send_json(ask)                                          # waits for the same one
        await barrier(ws, [])
        assert made[0].asked == 1
        seen: list[dict] = []
        await ws.send_json({"type": "stop"})
        assert await next_of(ws, "more", seen) == {"type": "more", "id": card["id"], "error": "stopped"}
        await next_of(ws, "stopped", seen)
        assert len([m for m in seen if m["type"] == "more"]) == 1

    run(tmp_path, monkeypatch, factory, scenario)
    assert files(tmp_path, "more.jsonl") == []


def test_a_hung_more_is_answered_late_and_asked_again_next_time(tmp_path, monkeypatch):
    # (w13, review of 05deec8, F4) `late` passes: it is not stored, so a later `more` asks again.
    monkeypatch.setattr(server, "MORE_SLACK", 0.0)
    monkeypatch.setenv("FAMILIAR_ANSWER_DEADLINE", "0.2")
    made: list[Hangs] = []

    def factory(info):
        made.append(Hangs(info))
        return made[-1]

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        card = await next_of(ws, "card")
        for asked in (1, 2):
            await ws.send_json({"type": "more", "id": card["id"]})
            assert await next_of(ws, "more") == {"type": "more", "id": card["id"], "error": "late"}
            assert made[0].asked == asked
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, factory, scenario)
    assert files(tmp_path, "more.jsonl") == []


class Answers:
    """A listener that cards every typed line as a fact, and answers each `more` from `script`, in order."""

    script: list[engines.More] = []

    def __init__(self, info):
        self.asked = 0

    async def said(self, text, now):
        return [engines.Reply(None, {"kind": "fact", "text": "A fact."}, typed=(text,))]

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []

    async def more(self, about, lines):
        self.asked += 1
        return self.script.pop(0)


@pytest.mark.parametrize("error", ["late", "error", "network", "overloaded", "off_record"])
def test_a_more_that_failed_in_passing_is_asked_again_and_its_answer_kept(tmp_path, monkeypatch, error):
    asked = ({"at": "", "model": "fake", "trigger": "more", "step": "compose", "usd": 0.0},)   # a model was asked
    monkeypatch.setattr(Answers, "script", [engines.More(error=error, rows=asked),
                                            engines.More(text="He built it in 2019.", rows=asked)])
    made: list[Answers] = []

    def factory(info):
        made.append(Answers(info))
        return made[-1]

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        card = await next_of(ws, "card")
        ask = {"type": "more", "id": card["id"]}
        await ws.send_json(ask)
        assert await next_of(ws, "more") == {"type": "more", "id": card["id"], "error": error}
        await ws.send_json(ask)                                          # asked again
        got = await next_of(ws, "more")
        assert got["text"] == "He built it in 2019."
        await ws.send_json(ask)                                          # kept: never a third call
        assert await next_of(ws, "more") == got
        assert made[0].asked == 2
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, factory, scenario)
    assert [(r["id"], r.get("text"), r.get("error")) for r in files(tmp_path, "more.jsonl")] == [
        ("c1", "He built it in 2019.", None)]


@pytest.mark.parametrize("error", ["refusal", "nothing", "empty"])
def test_a_more_the_model_itself_declined_is_kept(tmp_path, monkeypatch, error):
    monkeypatch.setattr(Answers, "script", [engines.More(error=error)])
    made: list[Answers] = []

    def factory(info):
        made.append(Answers(info))
        return made[-1]

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        await ws.send_json({"type": "say", "text": ASK})
        card = await next_of(ws, "card")
        for _ in range(2):
            await ws.send_json({"type": "more", "id": card["id"]})
            assert await next_of(ws, "more") == {"type": "more", "id": card["id"], "error": error}
        assert made[0].asked == 1
        await ws.close()
        live = hub.live.pop(sid)
        for task in (*live.tasks, live.lis_task):
            task.cancel()

        # A row an older server kept for a failure that passes is asked again after a restart; this one is not.
        path = live.session.path / "more.jsonl"
        path.write_text(path.read_text() + json.dumps({"at": "", "id": "c9", "error": "late"}) + "\n")
        hub2 = server.Hub(None, factory)
        async with TestClient(TestServer(server.build_app(hub2))) as client2:
            back = await client2.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": sid})
            await next_of(back, "resumed")
            await back.send_json({"type": "more", "id": card["id"]})
            assert await next_of(back, "more") == {"type": "more", "id": card["id"], "error": error}
            assert made[-1].asked == 0
            assert "c9" not in hub2.live[sid].more_answers
            await hub2.shutdown()

    run(tmp_path, monkeypatch, factory, scenario)


def test_more_through_the_engine_is_the_composers_own_request(monkeypatch):
    decide = Script("claude-haiku-5-5", [])
    compose = Script("claude-opus-5-5", ["He built the first acoustic tide gauge. The talk just now was his."])
    e = engine(decide, compose)
    lines = [(1.0, "Marlow's talk is next"), (9.0, "acoustic, not buoys")]
    got = asyncio.run(e.more(FACT, lines))
    assert got.text.startswith("He built") and got.error is None and decide.requests == []
    (row,) = got.rows
    assert (row["model"], row["trigger"], row["step"], row["ok"]) == ("claude-opus-5-5", "more", "compose", True)
    request = compose.requests[0]
    assert request["system"][0]["text"] == fcanon.canon_text(e.canon)        # the canon verbatim, nothing added
    (turn,) = request["messages"]
    body = text_of(turn)
    assert body.startswith(fcanon.MORE_INTRO.format(card=fcanon.card_named(FACT)))
    assert "[00:09] acoustic, not buoys" in body and body.endswith(fcanon.MORE_NOTE)
    assert e.messages == []                                                   # never the listener's conversation
    assert fl.read_more("NOTHING") == (None, "nothing") and fl.read_more(" ") == (None, "empty")
    assert fl.read_more('{"kind": "answer", "text": "In  short."}') == ("In short.", None)
    monkeypatch.setattr(fl, "WAIT_PAST_S", 0.05)
    slow = engine(decide, Slow(["late"], 0.5, "claude-opus-5-5"), rules=fl.Rules(answer_within=0.1))
    assert asyncio.run(slow.more(FACT, [])).error == "late"


def test_in_casual_mode_a_line_to_say_answering_a_typed_line_is_an_answer_card_with_its_ref(tmp_path, monkeypatch):
    line = '{"kind": "say", "text": "Ask her about the garden."}'

    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client, mode="casual")
        await ws.send_json({"type": "say", "text": "Give me a line.", "ref": "s-5"})
        card = await next_of(ws, "card")                      # (Dec 5) never a proposal: nothing is spoken
        assert (card["ref"], card["kind"], card["would_say"]) == ("s-5", "answer", True)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(Script("claude-haiku-5-5", [line])), scenario)
    assert files(tmp_path, "proposals.jsonl") == [] and rows(tmp_path, "cards.jsonl")[0]["ref"] == "s-5"


# --- (w13) one reply to lines typed on two pages settles both (review of 05deec8, A3) -------------------------------

TWO_PAGES = ({"type": "say", "text": "and this?", "ref": "b", "about": PERSON},
             {"type": "say", "text": "and that?", "ref": "c", "about": FACT})


@pytest.mark.parametrize("second, kind, mode", [
    ([GOOD], "card", "talk"),                                           # an answer
    (["NOTHING", "NOTHING"], "card", "talk"),                           # a notice
    (['{"kind": "say", "text": "Ask her about the garden."}'], "card", "casual"),   # (Dec 5) a line to say
])
def test_one_reply_to_lines_typed_on_two_pages_carries_both_refs_and_settles_each_once(
        tmp_path, monkeypatch, second, kind, mode):
    slow = Slow([GOOD, *second], 0.3)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client, mode=mode)
        seen: list[dict] = []
        await ws.send_json({"type": "say", "text": ASK, "ref": "a"})
        await next_of(ws, "listener", seen, state="thinking")          # the listener is busy: both lines queue
        for line in TWO_PAGES:
            await ws.send_json(line)
        first = await next_of(ws, "card", seen)
        both = await next_of(ws, kind, seen)
        assert (first["ref"], "refs" not in first) == ("a", True)
        assert (both["ref"], both["refs"]) == ("c", ["b", "c"])
        await barrier(ws, seen)
        for line in TWO_PAGES:                                           # either resent: that one message, again
            await ws.send_json(line)
            assert await next_of(ws, kind, seen, ref="c") == both
        await barrier(ws, seen)
        assert len(slow.requests) == 1 + len(second)                     # never asked again
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, scripted(slow), scenario)
    settled = [r for name in ("cards.jsonl", "proposals.jsonl") for row in files(tmp_path, name)
               for r in (row.get("refs") or ([row["ref"]] if row.get("ref") else []))]
    assert sorted(settled) == ["a", "b", "c"]                            # each ref settled once


# --- (w13) a resent say: asked once, answered, or told its answer was lost (review of 05deec8, A1, A4, F1) ----------
# Fable's probe `test_probe_link_drop.py` is the first test here: the phone resends what has no answer on each new link.

LINE = {"type": "say", "text": FAMOUS, "ref": "q1", "about": PERSON}


async def settled(live, ref: str) -> dict:
    for _ in range(100):
        if ref in live.settled_by_ref:
            return live.settled_by_ref[ref]
        await asyncio.sleep(0.05)
    raise AssertionError(f"{ref} never settled")


def test_a_say_sent_again_after_the_link_dropped_is_asked_once_and_answered(tmp_path, monkeypatch):
    decide = Slow([GOOD, GOOD], 0.6)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        await ws.send_json(LINE)
        first = await next_of(ws, "event", None, kind="say")
        await ws.close()                                   # the link drops while the model writes
        live = hub.live[sid]
        answer = await settled(live, "q1")                 # written and published to nobody
        back = await client.ws_connect("/ws")
        await back.send_json({"type": "resume", "session_id": sid})
        await next_of(back, "resumed")
        seen: list[dict] = []
        await back.send_json(LINE)                         # the phone sends it again on the new link
        assert await next_of(back, "event", seen, kind="say") == first
        card = await next_of(back, "card", seen)
        assert (card["id"], card["ref"], card["text"]) == (answer["id"], "q1", GOOD_TEXT)
        await back.send_json({"type": "rendered", "id": card["id"]})   # drawn, so no longer held for him (w14)
        await barrier(back, seen)
        assert len(decide.requests) == 1

        # Sent again while the answer is still being written: no second request, no notice, one answer.
        await back.send_json({**LINE, "ref": "q2"})
        await next_of(back, "event", seen, kind="say", ref="q2")
        await back.close()
        again = await client.ws_connect("/ws")
        await again.send_json({"type": "resume", "session_id": sid})
        await next_of(again, "resumed")
        seen = []
        await again.send_json({**LINE, "ref": "q2"})
        await next_of(again, "event", seen, kind="say", ref="q2")
        assert (await next_of(again, "card", seen))["ref"] == "q2"
        await barrier(again, seen)
        # One answer, though it may come twice: held for him until drawn (w14), and as what settled the line sent again.
        cards = {m["id"]: m["kind"] for m in seen if m["type"] == "card"}
        assert list(cards.values()) == ["answer"] and len(decide.requests) == 2
        await again.send_json({"type": "stop"})
        await next_of(again, "stopped")

    run(tmp_path, monkeypatch, scripted(decide), scenario)
    assert [c.get("ref") for c in files(tmp_path, "cards.jsonl")] == ["q1", "q2"]


class Stuck:
    """A listener whose every request is still under way when the server goes away."""

    def __init__(self, info):
        pass

    async def said(self, text, now):
        await asyncio.sleep(3600)

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []


def test_a_resent_say_whose_answer_a_restart_lost_is_told_so_once(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        await ws.send_json(LINE)
        said = await next_of(ws, "event", None, kind="say")
        await ws.send_json({"type": "say", "text": "App question.", "ref": "q2"})   # waits for its question
        await next_of(ws, "event", None, kind="say", ref="q2")
        await ws.close()
        live = hub.live.pop(sid)                           # the server goes away mid-request
        for task in (*live.tasks, live.lis_task, live.stt_task):
            if task is not None:
                task.cancel()
        if live.desk_handle is not None:
            live.desk_handle.cancel()

        hub2 = server.Hub(None, Stuck)
        async with TestClient(TestServer(server.build_app(hub2))) as client2:
            back = await client2.ws_connect("/ws")
            await back.send_json({"type": "resume", "session_id": sid})
            await next_of(back, "resumed")
            seen: list[dict] = []
            await back.send_json(LINE)
            assert (await next_of(back, "event", seen, kind="say"))["id"] == said["id"]
            notice = await next_of(back, "card", seen)
            assert (notice["kind"], notice["ref"], notice["text"]) == (
                "notice", "q1", protocol.no_answer(FAMOUS, "lost"))
            await back.send_json(LINE)                     # again: the same notice, never a second
            await next_of(back, "event", seen, kind="say", ref="q1")
            assert await next_of(back, "card", seen) == notice
            await back.send_json({"type": "say", "text": "App question.", "ref": "q2"})
            lost = await next_of(back, "card", seen, ref="q2")
            assert (lost["kind"], lost["text"]) == ("notice", protocol.no_answer("App question.", "lost"))
            await barrier(back, seen)
            assert [m["ref"] for m in seen if m["type"] == "card"] == ["q1", "q1", "q2"]
            await hub2.shutdown()

    run(tmp_path, monkeypatch, Stuck, scenario)
    notices = [c for c in files(tmp_path, "cards.jsonl") if c["kind"] == "notice"]
    assert [c["ref"] for c in notices] == ["q1", "q2"]


def test_a_resend_while_its_answer_is_still_owed_is_never_told_it_was_lost(tmp_path, monkeypatch):
    decide = Slow([GOOD, GOOD], 0.3)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        seen: list[dict] = []
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", seen, kind="ai_out")
        await ws.send_json({"type": "say", "text": ASK, "ref": "h1"})      # held until he is back
        await ws.send_json({"type": "say", "text": ASK, "ref": "h1"})
        await barrier(ws, seen)
        assert not [m for m in seen if m["type"] == "card"]
        await ws.send_json({"type": "ai_in"})
        assert (await next_of(ws, "card", seen))["ref"] == "h1"
        await next_of(ws, "listener", seen, state="done")
        await ws.send_json({"type": "say", "text": "and this?", "ref": "h3"})
        await next_of(ws, "listener", seen, state="thinking")
        await ws.send_json({"type": "ai_out"})                              # its answer comes while he is off
        await next_of(ws, "listener", seen, state="done")
        assert [o.get("ref") for o in hub.live[sid].meta["notices_owed"]] == ["h3"]
        await ws.send_json({"type": "say", "text": "and this?", "ref": "h3"})  # its notice is owed: not lost
        await barrier(ws, seen)
        await ws.send_json({"type": "ai_in"})
        await next_of(ws, "card", seen, ref="h3")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        refs = [m.get("ref") for m in seen if m["type"] == "card"]
        assert refs.count("h1") == 1 and refs.count("h3") == 1 and len(decide.requests) == 2
        assert not [m for m in seen if m["type"] == "card" and "lost" in m["text"]]

    run(tmp_path, monkeypatch, scripted(decide), scenario)


def test_with_no_listener_a_resent_line_to_the_agent_is_answered_as_before(tmp_path, monkeypatch):
    async def scenario(hub, client) -> None:
        ws, _ = await open_session(client)
        seen: list[dict] = []
        for line in (LINE, LINE, *[{"type": "say", "text": "App question.", "ref": "w1"}] * 2):
            await ws.send_json(line)                                        # the app question waits in the desk
            await next_of(ws, "event", seen, kind="say", ref=line["ref"])
        await barrier(ws, seen)
        assert not [m for m in seen if m["type"] == "card"]               # --listener off answers no typed line
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped", seen)
        alone, = [m for m in seen if m["type"] == "card"]                 # at the stop: no question came with it
        assert (alone["kind"], alone["ref"]) == ("notice", "w1")

    run(tmp_path, monkeypatch, None, scenario)


def test_an_error_that_refuses_a_say_carries_its_ref(tmp_path, monkeypatch):
    async def broken(self, *args, **kwargs):
        raise OSError("the disk is full")

    async def scenario(hub, client) -> None:
        early = await client.ws_connect("/ws")
        await early.send_json(LINE)                                         # no session yet
        assert (await next_of(early, "error"))["ref"] == "q1"
        ws, _ = await open_session(client)
        monkeypatch.setattr(server.Live, "say", broken)
        await ws.send_json(LINE)                                            # the server could not take it
        refused = await next_of(ws, "error")
        assert (refused["code"], refused.get("ref")) == ("bad_message", "q1")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    run(tmp_path, monkeypatch, None, scenario)


class _MoreReader:
    """Cards every typed line as a fact; records the transcript lines each `more` is given."""

    def __init__(self, info):
        self.more_lines: list = []

    async def said(self, text, now):
        return [engines.Reply(None, {"kind": "fact", "text": "A fact."}, typed=(text,))]

    async def heard(self, line, now):
        return []

    async def tick(self, now):
        return []

    async def more(self, about, lines):
        self.more_lines.append(list(lines))
        return engines.More(text="More words.")


def test_more_never_reads_his_spoken_words_to_the_app(tmp_path, monkeypatch):
    """(w12, w14) A line of his to the app (a feedback item, an app question, "my day") is never the room's: MORE's
    transcript window leaves it out, as Leave's does (the merge verifier at 7d51996)."""
    made: list[_MoreReader] = []

    def factory(info):
        made.append(_MoreReader(info))
        return made[-1]

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        live = hub.live[sid]
        await live.emit_line({"text": "The tide keeps a memory of the moon.", "audio_start": 0.0, "audio_end": 2.0,
                              "final": True})
        await live.emit_line({"text": "That's a feedback item: the transcript keeps calling Priya Pria.",
                              "audio_start": 2.5, "audio_end": 5.0, "final": True})
        card_id = await live.show("fact", "Tides follow the moon.")
        assert any(m.get("type") == "transcript" and m["id"] in live.not_room for m in live.history)
        await ws.send_json({"type": "more", "id": card_id})
        await next_of(ws, "more")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        texts = [t for _, t in made[0].more_lines[0]]
        assert texts == ["The tide keeps a memory of the moon."], f"MORE was given {texts}"

    run(tmp_path, monkeypatch, factory, scenario)


def test_a_question_sent_again_while_the_first_is_still_being_taken_is_settled_once(tmp_path, monkeypatch):
    """(w13) A question is kept by its ref before the server awaits anything (its event, the desk), and owed an answer
    only after. Sent again on another link in that gap, it is neither asked again nor told `lost`: it is on its way, so
    one card settles it (the merge verifier at 7d51996: a `lost` notice, then the answer too)."""
    made: list[_MoreReader] = []

    def factory(info):
        made.append(_MoreReader(info))
        return made[-1]

    real = server.Live.desk_act
    held = {"n": 0}

    async def slow_desk_act(self, actions):
        held["n"] += 1
        if held["n"] == 1:
            await asyncio.sleep(0.3)                      # the first is between being kept and being owed
        return await real(self, actions)

    monkeypatch.setattr(server.Live, "desk_act", slow_desk_act)

    async def scenario(hub, client) -> None:
        ws, sid = await open_session(client)
        other = await client.ws_connect("/ws")
        await other.send_json({"type": "watch", "session_id": sid})
        await next_of(other, "status")
        line = {"type": "say", "text": "who is she", "ref": "q1"}
        await ws.send_json(line)
        await next_of(other, "event", kind="say")
        await other.send_json(line)                       # sent again while the first is still with the desk
        settled = []
        for _ in range(2):
            try:
                settled.append(await asyncio.wait_for(next_of(ws, "card"), 2))
            except asyncio.TimeoutError:
                break
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        assert [(c["kind"], c.get("ref")) for c in settled if c.get("ref") == "q1"] == [("fact", "q1")], settled

    run(tmp_path, monkeypatch, factory, scenario)
